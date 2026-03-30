"""
trace.py — LLM 调用诊断追踪模块

设计目标：
  在 LLM 调用的关键 stage 记录时间戳、消息指纹、token 估算，
  写入 data/logs/trace.jsonl，用于事后分析 token 消耗。
  默认关闭（config.diagnostics.trace_enabled = false），避免性能开销。
  参考 openclaw src/agents/cache-trace.ts
"""

import hashlib          # 用于计算消息内容的 MD5 指纹，检测重复 context
import json             # 用于序列化 trace 记录为 JSON 格式写入 JSONL
import logging          # 标准日志库，trace 写入失败时记录 warning 而不崩溃
import uuid             # 用于生成每次 LLM 调用的唯一 run_id
from dataclasses import dataclass, field, asdict  # dataclass 用于定义 TraceEvent 结构体，asdict 用于序列化
from datetime import datetime, timezone           # 用于生成 UTC 时间戳，跨时区一致
from enum import Enum                             # 用于定义 TraceStage 枚举，限制 stage 取值范围
from pathlib import Path                          # 用于创建日志目录和构建文件路径
from typing import Optional                       # 用于 record() 方法的 messages 可选参数类型注解

logger = logging.getLogger(__name__)  # 模块级 logger，trace 写入失败时用 warning 级别记录

# trace.jsonl 的默认存储路径（相对于项目根目录）
DEFAULT_TRACE_FILE = "data/logs/trace.jsonl"


class TraceStage(str, Enum):
    """
    LLM 调用的关键阶段枚举。
    参考 openclaw 的 7 个 stage，简化为 4 个核心 stage，覆盖完整调用链路。
    继承 str 使得 .value 直接返回字符串，方便 JSON 序列化。
    """
    PROMPT_BEFORE = "prompt:before"   # 构建消息列表完成，即将发送给 LLM（记录发送前的 context 快照）
    STREAM_START  = "stream:start"    # 流式请求发出（记录流式调用开始时刻的消息快照）
    STREAM_END    = "stream:end"      # 流式响应接收完成（记录流式调用结束，配合 start 可算耗时）
    SESSION_AFTER = "session:after"   # 本轮消息写入 session 完成（非流式调用的结束标记）


@dataclass
class TraceEvent:
    """
    单条 trace 记录的数据结构（写入 JSONL 的一行）。
    用 dataclass 定义，方便用 asdict() 转为 dict 再序列化为 JSON。
    """
    ts: str                           # ISO 8601 格式的 UTC 时间戳
    run_id: str                       # 同一次 LLM 调用的 UUID（每轮生成一个，关联同一调用的多条 trace）
    session_id: str                   # session 标识（区分不同会话的 trace 记录）
    stage: str                        # TraceStage 枚举值（标识当前处于哪个调用阶段）
    message_count: int = 0            # 发给 LLM 的消息条数（用于观察 context 膨胀趋势）
    message_roles: list = field(default_factory=list)   # 各条消息的 role 列表（不记录内容，保护隐私）
    messages_digest: str = ""         # 所有消息内容的 MD5 整体指纹（相同 digest = 重复 context）
    token_estimate: int = 0           # 粗略 token 估算值（字符数 / 4，用于趋势分析而非精确计费）
    # Upgrade45C 新增：真实 token 使用量（从 LLM API 响应中获取）
    prompt_tokens: int = 0            # 输入 token 数（真实值）
    completion_tokens: int = 0        # 输出 token 数（真实值）
    total_tokens: int = 0             # 总 token 数（真实值）
    model: str = ""                   # 使用的模型名（如 MiniMax-M2.7），便于按模型筛选 trace
    note: str = ""                    # 备注信息（如 "compaction_triggered"、"ok"）
    error: str = ""                   # 如果发生错误，记录错误信息（正常时为空字符串）


def _fingerprint_messages(messages: list) -> tuple[int, list, str, int]:
    """
    计算消息列表的统计信息，用于 trace 记录。
    返回 (消息条数, role列表, 整体MD5指纹, token估算)。
    不记录消息内容本身（保护隐私），只记录统计特征。
    """
    # 提取每条消息的 role（user/assistant/system/tool），用于分析消息组成结构
    roles = [m.get("role", "unknown") for m in messages]
    # 把所有消息内容串联成 JSON 字符串，计算 MD5 指纹
    # 相同 digest 表示完全相同的 context 被重复发给 LLM（可能是 bug 或无效重试）
    content_str = json.dumps(messages, ensure_ascii=False, sort_keys=True)
    # MD5 足够用于指纹比对（不需要 SHA 的安全性，这里只是去重检测）
    digest = hashlib.md5(content_str.encode()).hexdigest()
    # 粗略 token 估算：英文约 4 字符/token，中文约 1.5 字符/token，统一按 4 算
    # 不追求精确（精确需要 tokenizer），只需要看趋势和量级
    token_estimate = len(content_str) // 4
    return len(messages), roles, digest, token_estimate


class Tracer:
    """
    LLM 调用追踪器（trace 启用时使用）。
    每个 LLM 请求创建一个 Tracer 实例，携带 run_id 和 session_id，
    在调用链路的各个 stage 调用 record() 写入 trace 记录。
    """

    def __init__(
        self,
        session_id: str,              # session 标识，由调用方传入（区分不同会话）
        model: str = "",              # 模型名，记录到 trace 中便于按模型筛选
        trace_file: str = DEFAULT_TRACE_FILE,  # trace 文件路径，可通过 config 自定义
        include_roles: bool = True,   # 是否记录 role 列表（默认记录，可关闭减少体积）
    ):
        self.session_id = session_id      # 保存 session 标识
        self.model = model                # 保存模型名
        self.trace_file = trace_file      # 保存 trace 文件路径
        self.include_roles = include_roles  # 保存是否记录 role 列表的开关
        self.run_id = str(uuid.uuid4())   # 每次 LLM 调用生成新的 run_id，关联同一调用的多条 trace

        # 确保日志目录存在（首次写入前自动创建，避免 FileNotFoundError）
        Path(trace_file).parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        stage: TraceStage,                    # 当前调用阶段（枚举值）
        messages: Optional[list] = None,      # 消息列表（可选，用于计算指纹和 token 估算）
        note: str = "",                       # 备注信息
        error: str = "",                      # 错误信息（正常调用时为空）
        usage: Optional[dict] = None,         # Upgrade45C 新增：LLM API 返回的真实 token usage
    ) -> None:
        """
        记录一个 trace 事件，追加写入 trace.jsonl。
        使用追加写（'a' mode）避免并发写入冲突（JSONL 格式天然支持追加）。
        trace 写入失败不会影响主流程（只记录 warning），保证 LLM 调用的可靠性。
        """
        # 构造 TraceEvent 实例，填充基础字段
        event = TraceEvent(
            ts=datetime.now(timezone.utc).isoformat(),  # 用 UTC 时间，跨时区一致
            run_id=self.run_id,                         # 关联同一调用的多条 trace
            session_id=self.session_id,                 # 区分不同会话
            stage=stage.value,                          # 枚举值转字符串（如 "prompt:before"）
            model=self.model,                           # 记录使用的模型名
            note=note,                                  # 备注（如 "ok"、"stream_complete"）
            error=error,                                # 错误信息（正常时为空）
        )

        # 如果传入了 messages，计算统计信息（指纹、token 估算等）
        if messages is not None:
            count, roles, digest, token_est = _fingerprint_messages(messages)
            event.message_count = count           # 记录消息条数
            event.messages_digest = digest        # 记录消息内容的 MD5 指纹
            event.token_estimate = token_est      # 记录粗略 token 估算值
            if self.include_roles:
                event.message_roles = roles       # 记录 role 列表（不记录内容，保护隐私）

        # Upgrade45C 新增：记录真实的 token usage（从 LLM API 响应中获取）
        if usage is not None:
            event.prompt_tokens = usage.get("prompt_tokens", 0)
            event.completion_tokens = usage.get("completion_tokens", 0)
            event.total_tokens = usage.get("total_tokens", 0) or (event.prompt_tokens + event.completion_tokens)

        try:
            # 追加写入 JSONL 文件（每行一个 JSON 对象，便于逐行解析和 tail -f 实时查看）
            with open(self.trace_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")
        except Exception as e:
            # trace 写入失败不应影响主流程，只记录 warning（主流程 = LLM 调用，不能因为日志崩了而中断）
            logger.warning(f"[trace] 写入失败（不影响主流程）: {e}")


class NoOpTracer:
    """
    空操作追踪器（trace 未启用时使用）。
    接口与 Tracer 完全一致，但所有操作都是 no-op（什么都不做）。
    这样 llm_client.py 里可以统一调用 tracer.record(...)，不需要写 if tracer: 判断。
    """

    def record(self, stage, messages=None, note="", error="") -> None:
        """空操作：trace 未启用时调用此方法，不执行任何逻辑，零性能开销"""
        pass


def create_tracer(
    config: dict,             # 完整的 config.json 字典（从中读取 diagnostics 配置块）
    session_id: str,          # session 标识
    model: str = "",          # 模型名
) -> "Tracer | NoOpTracer":
    """
    根据 config 创建追踪器实例。
    config.diagnostics.trace_enabled = true 时返回真实 Tracer，
    否则返回 NoOpTracer（zero overhead，不产生任何 I/O）。
    """
    # 从 config 中读取 diagnostics 配置块，不存在时用空 dict（默认全部关闭）
    diagnostics = config.get("diagnostics", {})
    # 读取 trace 总开关，默认 False（关闭），需要调试时手动改为 true
    enabled = diagnostics.get("trace_enabled", False)

    if not enabled:
        # trace 未启用，返回空操作追踪器，不产生任何文件 I/O
        return NoOpTracer()

    # 读取 trace 文件路径，支持自定义（默认 data/logs/trace.jsonl）
    trace_file = diagnostics.get("trace_file", DEFAULT_TRACE_FILE)
    # 读取是否记录 role 列表的开关（默认记录，关闭可减少 trace 文件体积）
    include_roles = diagnostics.get("trace_include_roles", True)

    # 记录 debug 日志，确认 trace 已启用及配置参数
    logger.debug(f"[trace] 追踪已启用, session={session_id}, file={trace_file}")
    return Tracer(
        session_id=session_id,        # 传入 session 标识
        model=model,                  # 传入模型名
        trace_file=trace_file,        # 传入自定义的 trace 文件路径
        include_roles=include_roles,  # 传入 role 列表记录开关
    )
