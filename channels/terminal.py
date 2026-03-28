"""
channels/terminal.py -- TerminalAdapter（终端渠道）（Upgrade 08 适配版）
从 Step 15 升级：适配新的 ChannelAdapter 基类（状态机 + on_message 回调模式）。

特点：
    - start(on_message)：启动命令行输入循环，收到输入后回调 on_message
    - stop()：设置标志位，让循环在下一轮退出
    - send()：直接 print() 到终端
    - CHANNEL_TYPE = "terminal"：支持 auto_register_adapters 自动发现
"""

import asyncio                                     # 异步运行时，用于在 asyncio 事件循环中读取阻塞式 input()
import logging                                     # 日志模块
from channels.base import ChannelAdapter, AdapterState  # 继承抽象基类 + 状态枚举
from channels.config import ChannelConfig          # 配置数据类（from_config 参数类型）
from channels.types import IncomingMessage, OutgoingMessage  # 统一消息格式

logger = logging.getLogger(__name__)               # 当前模块的 logger


class TerminalAdapter(ChannelAdapter):
    """
    终端渠道适配器。
    在命令行里和 Agent 交互，用于测试 Channel 框架是否正常工作。
    """

    CHANNEL_TYPE = "terminal"                      # 渠道类型名，auto_register_adapters 会发现此值

    def __init__(self):
        """初始化终端适配器：调用基类 init + 设置运行标志。"""
        super().__init__()                         # 调用新基类 init（无参数，设置初始状态）
        self._running = False                      # 控制 start() 循环是否继续运行的标志位

    @classmethod
    def from_config(cls, config: ChannelConfig) -> "TerminalAdapter":
        """
        从 ChannelConfig 构造 TerminalAdapter 实例。
        终端渠道不需要额外参数，直接返回实例即可。
        """
        return cls()                               # 终端无需配置参数

    async def start(self, on_message) -> None:
        """
        启动命令行交互循环。
        循环内：读取用户输入 -> 构造 IncomingMessage -> 调用 on_message 回调 -> Gateway 处理后通过 send() 输出。
        输入 'quit' 或 Ctrl+C 退出循环。
        """
        self._running = True                       # 标记循环运行中
        self.set_state(AdapterState.CONNECTED)     # 终端直接就是"已连接"
        logger.info("[终端渠道] 启动，输入消息开始对话（输入 'quit' 退出）")

        user_id = "terminal_user"                  # 终端渠道的用户 ID 固定为 terminal_user（单用户场景）

        while self._running:
            try:
                # input() 是阻塞调用，必须用 run_in_executor 放到线程池执行
                # 这样不会阻塞 asyncio 事件循环，其他异步任务仍可继续运行
                user_input = await asyncio.get_event_loop().run_in_executor(
                    None,                          # None 表示使用默认线程池
                    input,                         # 要在线程中执行的函数
                    "\n你: "                        # input() 的提示符
                )
                user_input = user_input.strip()    # 去掉首尾空白和换行符

                if not user_input:
                    continue                       # 空输入：跳过，继续等待下一条

                if user_input.lower() == "quit":
                    break                          # 用户主动退出

                # 构造标准入站消息格式（IncomingMessage）
                incoming = IncomingMessage(
                    channel_id="terminal",         # 固定渠道标识
                    user_id=user_id,               # 固定用户 ID
                    text=user_input,               # 用户输入的文字
                )

                # 回调 Gateway 处理（Gateway 处理完会调用 adapter.send() 输出回复）
                await on_message(incoming)

            except (EOFError, KeyboardInterrupt):
                # EOFError：管道输入结束（非交互模式下）；KeyboardInterrupt：Ctrl+C
                break

        self.set_state(AdapterState.DISCONNECTED)  # 退出后更新状态
        logger.info("[终端渠道] 已退出")

    async def stop(self) -> None:
        """停止循环（设置标志位，当前轮 input() 结束后生效）。"""
        self._running = False                      # 设为 False 后，循环条件判断时退出
        self.set_state(AdapterState.DISCONNECTED)  # 更新状态

    async def send(self, message: OutgoingMessage) -> None:
        """
        直接把消息打印到终端。
        终端渠道不需要调用外部 API，直接 print 即可。
        """
        print(f"\nAgent: {message.text}")          # 输出 Agent 回复到控制台
