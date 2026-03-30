"""
heartbeat.py — Heartbeat 心跳任务模块

设计目标：
  定期读取 HEARTBEAT.md 文件，把内容作为 Prompt 发给 LLM 执行。
  LLM 完成后输出 HEARTBEAT_OK 静默标记，Gateway 不向用户推送。
  独立 LLM 调用，不写入任何会话历史。
  参考 openclaw src/auto-reply/heartbeat.ts

Step 69 新增：
  - 支持 channel_id 参数，执行心跳前检查渠道活跃状态
  - 渠道超过 idle_threshold_hours 未活跃时，跳过本次心跳
"""

import asyncio          # 异步事件循环，用于后台循环和非阻塞 sleep
import logging          # 标准日志模块，记录心跳状态
from pathlib import Path  # 路径对象，比 os.path 更方便
from typing import Optional  # 类型注解：可空类型
from datetime import datetime, timezone   # Step 69：用于计算渠道空闲时间

logger = logging.getLogger(__name__)  # 当前模块的 logger

# HEARTBEAT.md 文件路径（项目根目录），心跳任务从此文件读取描述
HEARTBEAT_FILE = Path("HEARTBEAT.md")

# 心跳完成时 LLM 应输出的静默标记，用于验证 LLM 是否正确执行了任务
HEARTBEAT_OK_TOKEN = "HEARTBEAT_OK"

# 默认心跳间隔（秒），若 config.json 未配置则使用此值
DEFAULT_INTERVAL = 60


class HeartbeatTask:
    """
    Heartbeat 心跳任务：后台循环定期触发独立 LLM 调用。
    完成后 LLM 输出 HEARTBEAT_OK，不向用户发送任何消息。
    独立会话，不污染主对话历史。
    
    Step 69 增强：
    - 支持 channel_id 参数，执行心跳前检查渠道活跃状态
    - 渠道超过 idle_threshold_hours 未活跃时，跳过本次心跳
    """

    def __init__(
        self,
        llm_client,
        tool_registry,
        interval: int = DEFAULT_INTERVAL,
        channel_id: Optional[str] = None,    # Step 69：目标渠道 ID（用于活跃检查）
        idle_threshold_hours: int = 24,       # Step 69：空闲阈值（小时）
    ):
        # LLM 客户端（项目中的 LLMClient 实例），用于独立发起 LLM 调用
        self.llm = llm_client
        # 工具注册表（ToolRegistry 实例），心跳任务也可以调用工具
        self.tool_registry = tool_registry
        # 心跳间隔（秒），从 config.json 注入，控制触发频率
        self.interval = interval
        # Step 69：绑定的渠道 ID，None 表示不检查活跃状态
        self.channel_id = channel_id
        # Step 69：渠道空闲超过此小时数时跳过心跳
        self.idle_threshold_hours = idle_threshold_hours
        # 后台异步任务句柄，stop() 时用于取消
        self._task: Optional[asyncio.Task] = None
        # 运行标志，防止重复启动
        self.running = False

    async def start(self):
        """启动心跳后台循环（异步非阻塞，不影响主流程）"""
        if self.running:
            # 防止重复调用 start() 产生多个后台任务
            logger.warning("[Heartbeat] 已在运行，跳过重复启动")
            return
        self.running = True  # 设置运行标志
        # 使用 asyncio.create_task 创建后台任务，不阻塞当前协程
        self._task = asyncio.create_task(self._loop())
        logger.info(f"[Heartbeat] 已启动，间隔 {self.interval}s")

    async def stop(self):
        """停止心跳后台循环（在 Agent 退出时调用）"""
        self.running = False  # 清除运行标志，让 _loop 下一次检查时退出
        if self._task:
            # 取消后台任务，_loop 中的 asyncio.sleep 会抛 CancelledError
            self._task.cancel()
            try:
                await self._task  # 等待任务真正结束（处理 CancelledError）
            except asyncio.CancelledError:
                pass  # 正常取消，CancelledError 是预期行为，忽略即可
        logger.info("[Heartbeat] 已停止")

    async def _loop(self):
        """心跳主循环：等待 interval 秒后执行一次，循环往复直到 stop() 被调用"""
        while self.running:
            try:
                # 先等待一个完整的心跳周期，再执行任务（避免启动时立即执行）
                await asyncio.sleep(self.interval)
                # 执行一次心跳任务（读文件 → 调 LLM → 验证输出）
                await self._run_once()
            except asyncio.CancelledError:
                # stop() 调用了 _task.cancel()，收到 CancelledError 是正常退出信号
                break
            except Exception as e:
                # 心跳执行失败不应影响主流程，记录日志后继续下一轮
                logger.error(f"[Heartbeat] 执行出错: {e}", exc_info=True)

    async def _run_once(self):
        """
        执行一次心跳：
          1. Step 69 新增：检查渠道活跃状态，超过阈值时跳过
          2. 读取 HEARTBEAT.md
          3. 内容非空则调用 LLM
          4. 验证 LLM 输出是否为 HEARTBEAT_OK
        """
        # ── Step 69 新增：检查渠道活跃状态 ───────────────────────────────────────
        # 如果设置了 channel_id，检查渠道是否在活跃阈值内
        if self.channel_id:
            try:
                from infra.channel_activity import get_last_activity  # 延迟导入，避免循环依赖
                last_activity = get_last_activity(self.channel_id)
                if last_activity:
                    # 计算距上次活跃的小时数
                    hours_since = (
                        datetime.now(timezone.utc) - last_activity
                    ).total_seconds() / 3600
                    
                    if hours_since > self.idle_threshold_hours:
                        # 渠道已超过阈值时间未活跃，跳过本次心跳（避免向无人的渠道发消息）
                        logger.info(
                            f"[Heartbeat] {self.channel_id} 已 {hours_since:.1f} 小时未活跃"
                            f"（阈值 {self.idle_threshold_hours}h），跳过本次心跳"
                        )
                        return  # 跳过，不执行 LLM 调用
                    else:
                        logger.debug(
                            f"[Heartbeat] {self.channel_id} 活跃 {hours_since:.1f}h 前，正常执行"
                        )
            except Exception as e:
                # 活跃检查失败不应阻止心跳（降级处理：继续执行心跳）
                logger.warning(f"[Heartbeat] 活跃状态检查失败，继续执行: {e}")

        # 检查 HEARTBEAT.md 是否存在，不存在时静默跳过（文件可选）
        if not HEARTBEAT_FILE.exists():
            logger.debug("[Heartbeat] HEARTBEAT.md 不存在，跳过")
            return

        # 读取文件内容，strip 去掉首尾空白
        content = HEARTBEAT_FILE.read_text(encoding="utf-8").strip()
        if not content:
            # 文件为空时跳过，避免无意义 LLM 调用（空任务没有意义）
            logger.debug("[Heartbeat] HEARTBEAT.md 为空，跳过")
            return

        logger.info("[Heartbeat] 触发心跳任务")

        # 构造 System Prompt，明确要求 LLM 静默执行并只输出 HEARTBEAT_OK
        # 不解释行为、不输出多余内容，是心跳静默机制的关键约束
        system_prompt = (
            "你是一个自动化后台助手，负责执行心跳任务。\n"
            "静默完成下面描述的所有任务，不要解释你的行为。\n"
            f"全部完成后，只输出单词 {HEARTBEAT_OK_TOKEN}，不要输出任何其他内容。"
        )

        # 调用独立 LLM，不写入任何 session 历史，与主对话完全隔离
        try:
            response_text = await self._call_llm(
                system=system_prompt,
                user_message=f"心跳任务：\n\n{content}",
            )
        except Exception as e:
            # LLM 调用失败只记录日志，不影响主流程
            logger.error(f"[Heartbeat] LLM 调用失败: {e}")
            return

        # 验证 LLM 是否正确输出了 HEARTBEAT_OK（完整匹配，不含多余内容）
        if response_text.strip() == HEARTBEAT_OK_TOKEN:
            # 心跳任务成功完成，静默标记验证通过
            logger.info("[Heartbeat] 任务完成（HEARTBEAT_OK）")
        else:
            # LLM 输出了非预期内容，说明任务可能失败或 LLM 没有遵守约束
            # 记录前 200 字符用于排查，不向用户推送任何内容
            logger.warning(f"[Heartbeat] 非预期输出: {response_text[:200]}")

    async def _call_llm(self, system: str, user_message: str, max_rounds: int = 5) -> str:
        """
        独立 LLM 调用，支持工具调用循环（最多 max_rounds 轮）。
        返回最终文本输出。

        为什么自己实现而不复用 Agent.run()？
          -> Agent.run() 需要 Session、回调、SessionManager 等，会写入会话历史；
             心跳需要完全隔离的调用，不污染任何用户会话，所以独立实现。

        system prompt 嵌入 messages 第一条（role=system），与项目 LLMClient 接口一致。
        """
        # 把 system prompt 作为第一条 system 消息放入 messages（项目 LLM 接口约定）
        messages = [
            {"role": "system", "content": system},   # system 消息必须放在首位
            {"role": "user", "content": user_message},  # 用户消息（心跳任务描述）
        ]

        # 获取工具定义列表（OpenAI function calling 格式），供 LLM 调用
        # 若 tool_registry 未注入，则不传工具（心跳任务也可以不用工具）
        tools = self.tool_registry.get_all_schemas() if self.tool_registry else None

        for round_idx in range(max_rounds):
            # 调用 LLM，session_id 固定为 heartbeat，保证 thinking 日志不与用户会话混用
            response = await self.llm.chat(
                messages,
                tools=tools,
                session_id="heartbeat",  # 固定 session_id，隔离 thinking 日志文件
            )

            # 检查 LLM 是否请求工具调用（tool_use / tool_calls 触发工具循环）
            tool_calls = response.get("tool_calls", [])
            if tool_calls:
                # 把 assistant 消息（含 tool_calls）追加到对话历史，供下一轮 LLM 参考
                messages.append(response)
                # 执行每个工具调用，收集结果
                for tc in tool_calls:
                    # 兼容 OpenAI function calling 格式：function.name / function.arguments
                    func = tc.get("function", {})
                    tool_name = func.get("name", "")    # 工具名
                    tool_args_raw = func.get("arguments", "{}")  # 工具参数（JSON 字符串）

                    # 把 JSON 字符串解析为 dict（LLM 返回的 arguments 是字符串格式）
                    import json
                    try:
                        tool_args = json.loads(tool_args_raw)  # 解析参数 JSON
                    except Exception:
                        tool_args = {}  # 解析失败时传空 dict，工具内部会做参数校验

                    # 调用工具执行器，隔离异常，防止单个工具失败中断心跳
                    try:
                        result = await self.tool_registry.execute(tool_name, tool_args)
                    except Exception as e:
                        result = f"工具执行失败: {e}"  # 工具失败时返回错误字符串给 LLM

                    # 把工具结果以标准 tool role 格式追加到 messages（OpenAI 规范）
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.get("id", ""),  # 关联 tool_call 的 id
                        "content": str(result),             # 工具执行结果
                    })
                # 本轮工具调用完毕，继续下一轮 LLM 调用（LLM 根据工具结果继续推理）
            else:
                # LLM 没有请求工具调用，直接返回文本内容
                return response.get("content", "")

        # 超过最大轮数仍未获得纯文本输出（说明 LLM 一直在调工具），返回空字符串
        logger.warning("[Heartbeat] 工具调用超出最大轮数")
        return ""
