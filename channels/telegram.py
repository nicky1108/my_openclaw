"""
channels/telegram.py -- Telegram 渠道适配器

实现 Telegram Bot API 的双向通信：
  1. 通过 getUpdates 长轮询接收消息
  2. 通过 sendMessage 主动发送消息
  3. 通过 sendChatAction 发送 Typing 状态
"""

import asyncio
import logging
import httpx
from typing import Optional, Callable

from channels.base import ChannelAdapter, AdapterState
from channels.config import ChannelConfig, ChannelRegistry
from channels.types import IncomingMessage, OutgoingMessage
from core.config_loader import load_config
from core.identity import resolve_ack_reaction, resolve_response_prefix

logger = logging.getLogger(__name__)

# Telegram Bot API 基础 URL
TELEGRAM_API_BASE = "https://api.telegram.org/bot"


@ChannelRegistry.register
class TelegramAdapter(ChannelAdapter):
    """Telegram 渠道适配器"""

    CHANNEL_TYPE = "telegram"

    def __init__(
        self,
        token: str,
        polling_interval: float = 1.0,
        timeout: int = 30,
    ):
        """
        参数：
            token             — Telegram Bot Token
            polling_interval  — 轮询间隔（秒）
            timeout           — getUpdates 请求超时（秒）
        """
        super().__init__()
        self.token = token
        self.polling_interval = polling_interval
        self.timeout = timeout
        self._offset = 0  # getUpdates 的 offset 参数，用于获取新消息
        self._running = False
        self._on_message_callback: Optional[Callable] = None
        self._config: dict = load_config()
        self.http_client = httpx.AsyncClient(timeout=httpx.Timeout(timeout))

    @classmethod
    def from_config(cls, config: ChannelConfig) -> "TelegramAdapter":
        """从 ChannelConfig 构造实例"""
        params = config.params
        token = params.get("token", "")
        if not token:
            raise ValueError(f"渠道 '{config.display_name}' 缺少必要参数 token")
        return cls(
            token=token,
            polling_interval=params.get("polling_interval", 1.0),
            timeout=params.get("timeout", 30),
        )

    async def start(self, on_message) -> None:
        """启动 Telegram 轮询循环"""
        self.set_state(AdapterState.CONNECTING)
        self._on_message_callback = on_message
        self._running = True

        logger.info(f"[Telegram] 启动轮询 | token: {self.token[:8]}***")

        try:
            while self._running:
                await self._poll_updates()
                await asyncio.sleep(self.polling_interval)
        except Exception as e:
            self.set_state(AdapterState.DISCONNECTED)
            logger.error(f"[Telegram] 轮询异常：{e}")
            raise

    async def stop(self) -> None:
        """停止轮询"""
        self._running = False
        await self.http_client.aclose()
        self.set_state(AdapterState.DISCONNECTED)
        logger.info("[Telegram] 已停止")

    async def _poll_updates(self) -> None:
        """轮询 Telegram 更新"""
        try:
            url = f"{TELEGRAM_API_BASE}{self.token}/getUpdates"
            params = {
                "offset": self._offset,
                "timeout": self.timeout,
                "allowed_updates": ["message"],
            }
            resp = await self.http_client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()

            if not data.get("ok"):
                logger.warning(f"[Telegram] getUpdates 失败: {data}")
                return

            updates = data.get("result", [])
            for update in updates:
                await self._handle_update(update)
                self._offset = update["update_id"] + 1

        except Exception as e:
            logger.error(f"[Telegram] 轮询出错: {e}")

    async def _handle_update(self, update: dict) -> None:
        """处理单个更新"""
        message = update.get("message")
        if not message:
            return

        # 提取消息信息
        chat = message.get("chat", {})
        chat_id = str(chat.get("id", ""))
        user = message.get("from", {})
        user_id = str(user.get("id", ""))
        user_name = user.get("first_name", "") + " " + user.get("last_name", "").strip()
        text = message.get("text", "").strip()

        if not text:
            return

        logger.info(f"[Telegram] 收到消息 | 用户: {user_name}({user_id}) | 内容: {text[:50]}")

        # 发送 ack 表态
        ack_emoji = resolve_ack_reaction(
            config=self._config,
            channel="telegram",
            account_id=user_id,
        )
        if ack_emoji:
            await self._send_ack_reaction(chat_id, message["message_id"], ack_emoji)

        # 构建 IncomingMessage
        incoming = IncomingMessage(
            channel_id="telegram",
            user_id=user_id,
            text=text,
            message_id=str(message["message_id"]),
            user_name=user_name,
            is_group=chat.get("type") in ["group", "supergroup"],
            raw=update,
        )

        # 调用回调
        if self._on_message_callback:
            try:
                await self._on_message_callback(incoming)
            except Exception as e:
                logger.error(f"[Telegram] 处理回调出错: {e}")

    async def send(self, message: OutgoingMessage) -> None:
        """发送消息到 Telegram"""
        url = f"{TELEGRAM_API_BASE}{self.token}/sendMessage"
        chat_id = message.user_id

        # 解析回复前缀
        prefix = resolve_response_prefix(
            config=self._config,
            channel="telegram",
            account_id=message.user_id,
        )
        reply_text = message.text
        if prefix:
            reply_text = f"{prefix} {reply_text}"

        payload = {
            "chat_id": chat_id,
            "text": reply_text,
            "parse_mode": "Markdown" if message.message_type == "markdown" else "None",
        }

        try:
            resp = await self.http_client.post(url, json=payload)
            if resp.status_code != 200:
                logger.error(f"[Telegram] 发送失败: {resp.status_code} {resp.text}")
            else:
                logger.debug(f"[Telegram] 消息发送成功 -> chat_id={chat_id}")
        except Exception as e:
            logger.error(f"[Telegram] 发送异常: {e}")

    async def send_typing(self, chat_id: str):
        """
        向 Telegram 发送"正在输入"状态信号。
        sendChatAction 的 action=typing 会显示"正在输入..."约 5 秒。
        """
        url = f"{TELEGRAM_API_BASE}{self.token}/sendChatAction"
        payload = {
            "chat_id": chat_id,     # 目标会话 ID
            "action": "typing",     # 固定值，表示正在输入
        }
        try:
            async with self.http_client as client:
                resp = await client.post(url, json=payload)
                if resp.status != 200:
                    # 非 200 不抛出异常（typing 失败不影响消息处理）
                    logger.debug(f"[Telegram] send_typing 失败: status={resp.status}")
        except Exception as e:
            # 网络异常等错误只记录 debug 日志，不影响主流程
            logger.debug(f"[Telegram] send_typing 异常: {e}")

    async def _send_ack_reaction(self, chat_id: str, message_id: str, emoji: str) -> None:
        """发送 ack 表态（Telegram 通过编辑消息实现）"""
        # Telegram 无原生表态 API，此处留空或实现为编辑消息
        pass