"""
typing_indicator.py — Typing 状态指示管理器

设计目标：
  Agent 处理消息期间，持续向渠道发送"正在输入"信号。
  由于渠道 Typing 状态有时效（Telegram 约 5 秒），
  用 keepalive 循环每隔 keepalive_s 重发一次。
  参考 openclaw src/auto-reply/typing.ts
"""

import asyncio
import logging
from typing import Callable, Awaitable, Optional

logger = logging.getLogger(__name__)

# keepalive 间隔（秒），略小于 Telegram 5 秒限制
DEFAULT_KEEPALIVE_S = 4


class TypingIndicator:
    """
    Typing 状态管理器：开始/停止 + keepalive 循环。
    每个 (peer_id, channel) 对应一个独立实例。
    """

    def __init__(
        self,
        peer_id: str,
        send_typing_fn: Callable[[], Awaitable[None]],
        keepalive_s: int = DEFAULT_KEEPALIVE_S,
    ):
        # 目标 peer_id（用于日志标识）
        self.peer_id = peer_id
        # 渠道提供的"发送 typing 信号"异步函数
        self.send_typing_fn = send_typing_fn
        # keepalive 间隔（秒）
        self.keepalive_s = keepalive_s
        # 后台 keepalive Task 句柄
        self._task: Optional[asyncio.Task] = None

    async def start(self):
        """开始 Typing 指示：立即发一次，然后启动 keepalive 循环"""
        # 立即发送第一次 typing 信号
        await self._send_once()
        # 启动 keepalive 后台循环
        self._task = asyncio.create_task(self._keepalive_loop())
        logger.debug(f"[Typing] 开始，peer_id={self.peer_id}")

    async def stop(self):
        """停止 Typing 指示：取消 keepalive 循环"""
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass  # 正常取消
        logger.debug(f"[Typing] 停止，peer_id={self.peer_id}")

    async def _keepalive_loop(self):
        """keepalive 循环：每隔 keepalive_s 秒重发一次 typing 信号"""
        try:
            while True:
                # 等待一个 keepalive 周期
                await asyncio.sleep(self.keepalive_s)
                # 重发 typing 信号（保持显示"正在输入"）
                await self._send_once()
        except asyncio.CancelledError:
            # 被 stop() 取消，正常退出
            pass

    async def _send_once(self):
        """发送一次 typing 信号，捕获异常避免影响主流程"""
        try:
            await self.send_typing_fn()
        except Exception as e:
            # Typing 失败不影响 Agent 处理，记录日志即可
            logger.debug(f"[Typing] 发送失败（忽略）: {e}")


class TypingManager:
    """
    全局 Typing 管理器：为每个 peer_id 管理 TypingIndicator 实例。
    Gateway 持有单个 TypingManager。
    """

    def __init__(self, enabled: bool = True, keepalive_s: int = DEFAULT_KEEPALIVE_S):
        # 是否启用 Typing 功能（某些渠道或测试场景可以关闭）
        self.enabled = enabled
        # keepalive 间隔（秒）
        self.keepalive_s = keepalive_s
        # 当前活跃的 TypingIndicator 字典，key = peer_id
        self._indicators: dict = {}

    async def start(self, peer_id: str, send_typing_fn: Callable):
        """为指定 peer_id 启动 Typing 指示"""
        if not self.enabled:
            return  # 功能关闭时跳过

        # 如果该 peer 已有 Typing 在运行，先停止旧的
        await self.stop(peer_id)

        # 创建并启动新的 TypingIndicator
        indicator = TypingIndicator(
            peer_id=peer_id,
            send_typing_fn=send_typing_fn,
            keepalive_s=self.keepalive_s,
        )
        self._indicators[peer_id] = indicator
        await indicator.start()

    async def stop(self, peer_id: str):
        """停止指定 peer_id 的 Typing 指示"""
        if peer_id in self._indicators:
            await self._indicators[peer_id].stop()
            del self._indicators[peer_id]  # 清理引用，防止内存泄漏