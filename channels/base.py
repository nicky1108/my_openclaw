"""
channels/base.py — ChannelAdapter 抽象基类
Step 15：所有具体渠道（钉钉、微信、终端命令行……）都必须继承这个基类，
         实现三个抽象方法（start/stop/send），并在收到消息时调用 _dispatch()。

扩展新渠道的步骤：
    1. 在 channels/ 目录下新建一个文件，如 dingtalk.py
    2. 从本文件 import ChannelAdapter
    3. 继承 ChannelAdapter，实现 start()、stop()、send() 三个方法
    4. 在合适时机（收到消息时）调用 await self._dispatch(incoming_msg)
    5. 在 main.py 或 server.py 里注册：gateway.register_channel(DingTalkAdapter(...))
"""

from abc import ABC, abstractmethod            # ABC：抽象基类；abstractmethod：声明抽象方法（子类必须实现）
from typing import Callable, Awaitable, Optional  # 类型提示，让 IDE 能检查类型
from channels.types import IncomingMessage, OutgoingMessage  # 统一的消息格式


# ── 类型别名 ────────────────────────────────────────────────────────────────────
# 消息处理器类型：一个异步函数，接收 IncomingMessage，返回 OutgoingMessage
# 这个类型是 Gateway 传给 Adapter 的"处理函数"的类型签名
MessageHandler = Callable[[IncomingMessage], Awaitable[OutgoingMessage]]


class ChannelAdapter(ABC):
    """
    渠道适配器抽象基类。

    Gateway 只通过这个接口与渠道交互，不关心底层是 Telegram、微信还是命令行。
    每个具体渠道需要继承此类并实现 start()、stop()、send() 三个方法。

    工作流程：
        1. Gateway 调用 adapter.set_handler(handler) 注册消息处理器
        2. Gateway 调用 await adapter.start() 启动渠道
        3. Adapter 收到用户消息 → 构造 IncomingMessage → 调用 await self._dispatch(msg) 触发处理
        4. _dispatch() 调用 handler（即 Gateway 的 _handle_channel_message）返回 OutgoingMessage
        5. Adapter 调用 await self.send(outgoing_msg) 把回复发给用户
    """

    def __init__(self, channel_id: str):
        self.channel_id = channel_id                  # 渠道唯一标识，如 "telegram" / "terminal"
        self._handler: Optional[MessageHandler] = None  # 消息处理器，由 Gateway 通过 set_handler 注入

    def set_handler(self, handler: MessageHandler) -> None:
        """
        注册消息处理器（由 Gateway 在 register_channel 时调用）。
        Adapter 收到消息后，调用这个 handler 来处理消息并获取回复。

        参数：
            handler — 一个异步函数，签名为 async (IncomingMessage) -> OutgoingMessage
        """
        self._handler = handler   # 把 Gateway 传来的处理函数保存下来，收到消息时调用

    @abstractmethod
    async def start(self) -> None:
        """
        启动渠道监听（子类必须实现）。

        不同渠道的启动方式差异很大：
            钉钉：启动 HTTP Server 接收钉钉机器人 Webhook 推送（POST 请求）
            微信公众号：启动 HTTP Server 监听公众号推送
            终端命令行：启动 input() 读取循环
        """
        pass

    @abstractmethod
    async def stop(self) -> None:
        """
        停止渠道（子类必须实现）。
        关闭连接、停止轮询、释放资源等清理工作在这里做。
        """
        pass

    @abstractmethod
    async def send(self, message: OutgoingMessage) -> None:
        """
        发送消息给用户（子类必须实现）。

        不同渠道发送消息的方式不同：
            钉钉：调用钉钉机器人的 Webhook 接口发送消息（POST JSON 到钉钉服务器）
            微信：调用微信客服消息接口
            终端命令行：print() 到控制台
        """
        pass

    async def _dispatch(self, incoming: IncomingMessage) -> OutgoingMessage:
        """
        内部方法：把收到的入站消息分发给已注册的处理器（Gateway）。

        子类在收到用户消息时调用此方法：
            outgoing = await self._dispatch(incoming_msg)
        然后用 await self.send(outgoing) 把回复发给用户。

        如果还没有注册处理器（set_handler 没被调用），抛出 RuntimeError 提醒开发者。
        """
        if not self._handler:
            # 安全检查：防止忘记调用 set_handler 就收到消息时静默失败
            raise RuntimeError(
                f"[{self.channel_id}] 未设置消息处理器，请先调用 adapter.set_handler(handler)"
            )
        return await self._handler(incoming)   # 调用 Gateway 注册的处理函数，拿到回复