"""
legacy_context_engine.py — Legacy Context Engine（向后兼容引擎）

设计目标：
  把现有的 messages[-N:] 截取逻辑包装成 ContextEngine 接口，
  完全向后兼容，行为与 Upgrade 28 升级前一致。
  参考 openclaw src/context-engine/legacy.ts LegacyContextEngine

Upgrade 28 新增：
  Legacy 引擎是默认引擎（config.json context_engine="legacy"），
  切换到此引擎时行为与升级前 agent.py 完全一致，方便回滚验证。
"""

import logging                          # 标准日志库，用于截取消息时的 debug 日志
from typing import Optional             # Optional[X] 标注可为 None 的参数
from core.context_engine import (       # 导入抽象基类和所有返回值数据类
    ContextEngine,
    ContextEngineInfo,
    AssembleResult,
    CompactResult,
    IngestResult,
)

logger = logging.getLogger(__name__)    # 模块级 logger，前缀自动带模块路径

# 默认最多保留的消息条数（超出时截取最近的 N 条）
# 为什么是 50？→ 与 Upgrade 28 之前 agent.py 里硬编码的 messages[-50:] 保持一致
DEFAULT_MAX_MESSAGES = 50


class LegacyContextEngine(ContextEngine):
    """
    Legacy 引擎：完全复刻现有行为，保证向后兼容。

    核心策略：
    - ingest:    no-op（SessionManager 已经管了消息持久化，不需要额外存储）
    - assemble:  取最近 MAX_MESSAGES 条（与原来 messages[-N:] 完全一致）
    - compact:   委托给 agent.py 原有的 compaction 流程（reason="delegated_to_runtime"）

    使用场景：
    - config.json 里 context_engine="legacy"（默认值）
    - 线上回滚：出现问题时切回 legacy，行为与升级前完全一致
    """

    def __init__(self, max_messages: int = DEFAULT_MAX_MESSAGES):
        """
        初始化 Legacy 引擎。

        参数：
            max_messages: 最多保留多少条消息，默认 50（与升级前硬编码值一致）
                          config.json 里可通过 context_engine_options.legacy.max_messages 覆盖
        """
        self._max_messages = max_messages  # 存储最大消息数限制，assemble 时使用

    @property
    def info(self) -> ContextEngineInfo:
        """
        返回引擎元信息。
        id="legacy" 与 config.json 里 context_engine 字段的值对应。
        """
        return ContextEngineInfo(
            id="legacy",              # 引擎 ID，config.json 里用此 ID 选择引擎
            name="Legacy Context Engine",  # 人类可读名称，用于日志
            version="1.0.0",          # 版本号
        )

    async def ingest(self, session_id: str, message: dict) -> IngestResult:
        """
        Legacy 引擎的 ingest 是 no-op。

        为什么不入库？
        → Legacy 引擎的 assemble 策略是直接截取最近 N 条，
          不需要 FTS5 索引，所以 ingest 无需做任何事。
          SessionManager 已经负责了消息的持久化存储。

        参数：
            session_id: 当前会话 ID（此引擎不使用，仅为接口一致性）
            message:    新消息 dict（此引擎不处理，仅为接口一致性）
        """
        return IngestResult(ingested=False)  # 明确返回 False，表示未入库（不是错误）

    async def assemble(
        self,
        session_id: str,
        messages: list,
        token_budget: Optional[int] = None,
        prompt: Optional[str] = None,
        model: Optional[str] = None,
    ) -> AssembleResult:
        """
        Legacy 引擎的组装策略：直接截取最近 MAX_MESSAGES 条消息。

        这与 Upgrade 28 之前 agent.py 里的 messages[-50:] 完全等价。
        token_budget 和 prompt 参数被忽略（Legacy 引擎不做语义检索，不计算 token）。

        参数：
            session_id:   当前会话 ID（此引擎不使用）
            messages:     完整消息历史列表（由 SessionManager 提供）
            token_budget: 被忽略（Legacy 引擎不做 token 计算）
            prompt:       被忽略（Legacy 引擎不做语义检索）
            model:        被忽略（Legacy 引擎不针对模型调整策略）

        返回：
            AssembleResult，messages 字段为最近 MAX_MESSAGES 条消息的切片
        """
        # 判断是否需要截取：消息总数超出限制时截取最近 N 条
        if len(messages) > self._max_messages:
            # 截取最近 N 条：负数索引从末尾往前数，与原来 messages[-N:] 一致
            selected = messages[-self._max_messages:]
            logger.debug(
                f"[legacy_engine] 截取消息: {len(messages)} → {len(selected)} 条"
                f"（max_messages={self._max_messages}）"
            )
        else:
            # 消息总数未超限制，全部保留（浅拷贝，不修改原列表）
            selected = messages[:]

        return AssembleResult(
            messages=selected,       # 截取后的消息列表，直接传给 LLM
            estimated_tokens=0,      # Legacy 引擎不计算 token（由 llm_client 内部处理）
        )

    async def compact(
        self,
        session_id: str,
        token_budget: Optional[int] = None,
        force: bool = False,
        current_token_count: Optional[int] = None,
    ) -> CompactResult:
        """
        Legacy 引擎的压缩策略：委托给 agent.py 原有的 compaction 流程。

        Legacy 引擎本身不实现压缩逻辑，而是通过 reason="delegated_to_runtime"
        告知 agent.py："请继续执行原来的 compact_messages() 函数"。
        这保证了 Upgrade 28 升级后 compaction 行为与升级前完全一致。

        参数：
            session_id:          当前会话 ID（此引擎不使用）
            token_budget:        可选 token 预算（此引擎不使用）
            force:               是否强制压缩（此引擎不使用，始终委托给运行时）
            current_token_count: 当前 token 数（此引擎不使用）
        """
        logger.debug(
            f"[legacy_engine] compact 委托给 agent 原有 compaction 流程, "
            f"session={session_id}"
        )
        return CompactResult(
            ok=True,                            # 操作成功（不是真的执行了压缩）
            compacted=False,                    # Legacy 引擎本身没有做压缩
            reason="delegated_to_runtime",      # 告知调用方：由 agent.py 执行实际压缩
        )


def register_legacy_engine(max_messages: int = DEFAULT_MAX_MESSAGES) -> None:
    """
    在全局注册表里注册 legacy 引擎。

    应在服务启动时（server.py lifespan 或 agent.py __init__ 里）调用。
    注册后，config.json 里 context_engine="legacy" 时会使用此引擎。

    参数：
        max_messages: 覆盖默认的最大消息数（从 config.json options 传入）
    """
    from core.context_registry import get_context_registry  # 延迟导入，避免循环依赖
    registry = get_context_registry()  # 获取全局单例注册表
    # 用 lambda 包装构造函数：每次 resolve 时新建实例，隔离状态
    registry.register(
        "legacy",
        lambda: LegacyContextEngine(max_messages=max_messages)
    )
    logger.info(
        f"[context_registry] legacy 引擎注册完成（max_messages={max_messages}）"
    )
