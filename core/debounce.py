"""
debounce.py — 入站消息防抖模块

设计目标：
  对同一 peer_id 的连续消息，在 window_ms 时间窗口内合并，
  窗口结束后一次性触发处理，避免连发消息触发多次 LLM 调用。
  使用 asyncio.create_task 计时器方案（纯异步，无线程）。
  参考 openclaw src/auto-reply/debounce.ts
"""

import asyncio  # Python 异步并发库，用于 asyncio.Task 和 asyncio.sleep
import logging   # 日志模块，记录防抖事件
from typing import Callable, Dict, List, Optional  # 类型注解

logger = logging.getLogger(__name__)  # 当前模块的 logger

# 默认防抖窗口（毫秒），对应 openclaw 默认值
DEFAULT_WINDOW_MS = 300


class DebounceBuffer:
    """
    单个 peer_id 的防抖缓冲区。
    维护一个消息队列和一个延迟触发的 asyncio Task。
    """

    def __init__(self, peer_id: str, window_ms: int, handler: Callable):
        # 标识这个缓冲区属于哪个会话（用于日志）
        self.peer_id = peer_id
        # 防抖窗口（转换为秒，asyncio.sleep 使用秒）
        self.window_s = window_ms / 1000.0
        # 消息处理回调（合并后调用）
        self.handler = handler
        # 待合并的消息队列：每条消息是一个 dict
        self._messages: List[dict] = []
        # 当前计时器 Task（None 表示没有待触发的任务）
        self._timer_task: Optional[asyncio.Task] = None

    async def push(self, message: dict):
        """
        推入一条消息。
        - 追加到队列
        - 取消旧计时器
        - 重启计时器（window_ms 后触发）
        """
        # 追加消息到缓冲队列
        self._messages.append(message)

        # 取消旧计时器（如果存在），重置窗口
        if self._timer_task and not self._timer_task.done():
            self._timer_task.cancel()

        # 创建新计时器：window_ms 后触发 flush
        self._timer_task = asyncio.create_task(self._delayed_flush())

    async def _delayed_flush(self):
        """等待防抖窗口结束后，合并并触发处理"""
        try:
            # 等待防抖窗口（window_s 秒）
            await asyncio.sleep(self.window_s)
            # 窗口结束，执行合并触发
            await self._flush()
        except asyncio.CancelledError:
            # 被新消息取消，正常退出（不触发）
            pass

    async def _flush(self):
        """合并队列中所有消息，一次性交给 handler 处理"""
        # 如果队列为空，直接返回
        if not self._messages:
            return

        # 取出所有待处理消息，清空队列
        messages_to_process = self._messages[:]
        self._messages.clear()

        # 根据消息数量决定处理方式
        if len(messages_to_process) == 1:
            # 只有一条消息，直接处理，不需要合并
            merged = messages_to_process[0]
        else:
            # 多条消息合并：以最后一条消息为基础，把所有文本内容换行拼接
            texts = []
            for msg in messages_to_process:
                # 从消息中提取文本（可能是 text 或 content 字段）
                text = msg.get("text") or msg.get("content") or ""
                if text:
                    texts.append(text)

            # 用换行拼接所有消息文本
            merged_text = "\n".join(texts)
            # 以最后一条消息为模板（保留 peer_id、provider 等元数据）
            merged = messages_to_process[-1].copy()
            merged["text"] = merged_text
            merged["content"] = merged_text
            # 标记这是一条合并消息（用于调试日志）
            merged["_debounced_count"] = len(messages_to_process)

        # 记录日志：合并了多少条消息
        logger.info(
            f"[Debounce] peer_id={self.peer_id} "
            f"合并 {len(messages_to_process)} 条消息 → 触发处理"
        )

        # 调用处理器（通常是 gateway._dispatch_to_agent）
        await self.handler(merged)


class DebounceManager:
    """
    管理所有 peer_id 的 DebounceBuffer 实例。
    Gateway 持有单个 DebounceManager。
    """

    def __init__(self, window_ms: int = DEFAULT_WINDOW_MS, handler: Callable = None):
        # 防抖窗口（毫秒）
        self.window_ms = window_ms
        # 消息处理回调（合并后触发）
        self.handler = handler
        # per peer_id 的缓冲区字典：peer_id → DebounceBuffer
        self._buffers: Dict[str, DebounceBuffer] = {}

    def set_handler(self, handler: Callable):
        """设置消息处理回调（Gateway 初始化时注入）"""
        self.handler = handler

    async def push(self, message: dict):
        """
        推入一条消息。
        根据 peer_id 找到（或创建）对应的 DebounceBuffer，然后 push。
        """
        # 从消息中提取 peer_id（用户 ID 或会话 ID）
        peer_id = message.get("peer_id", "default")

        # 如果该 peer_id 没有缓冲区，创建一个
        if peer_id not in self._buffers:
            self._buffers[peer_id] = DebounceBuffer(
                peer_id=peer_id,
                window_ms=self.window_ms,
                handler=self.handler,
            )

        # 推入消息到该 peer 的缓冲区
        await self._buffers[peer_id].push(message)
