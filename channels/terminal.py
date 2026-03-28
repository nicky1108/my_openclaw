"""
channels/terminal.py — TerminalAdapter（终端渠道）
Step 15：最简单的 ChannelAdapter 实现，用于在本地命令行里测试 Channel 框架。

特点：
    - start()：启动一个 asyncio 的命令行输入循环
    - stop()：设置标志位，让循环在下一轮退出
    - send()：直接 print() 到终端

这个 Adapter 不依赖任何外部服务，是验证"Channel 框架是否正确搭建"的最简单方式。
"""

import asyncio                                     # 异步运行时，用于在 asyncio 事件循环中读取阻塞式 input()
from channels.base import ChannelAdapter           # 继承抽象基类，必须实现三个抽象方法
from channels.types import IncomingMessage, OutgoingMessage  # 统一消息格式


class TerminalAdapter(ChannelAdapter):
    """
    终端渠道适配器。
    在命令行里和 Agent 交互，用于测试 Channel 框架是否正常工作。
    """

    def __init__(self):
        super().__init__(channel_id="terminal")   # 渠道 ID 固定为 "terminal"
        self._running = False                      # 控制 start() 循环是否继续运行的标志位

    async def start(self) -> None:
        """
        启动命令行交互循环。
        循环内：读取用户输入 → 构造 IncomingMessage → 调用 _dispatch() → 打印回复。
        输入 'quit' 或 Ctrl+C 退出循环。
        """
        self._running = True
        print("[终端渠道] 启动，输入消息开始对话（输入 'quit' 退出）")

        user_id = "terminal_user"   # 终端渠道的用户 ID 固定为 terminal_user（单用户场景）

        while self._running:
            try:
                # input() 是阻塞调用，在 asyncio 中必须用 run_in_executor 放到线程池执行
                # 这样不会阻塞 asyncio 事件循环，其他异步任务仍可继续运行
                user_input = await asyncio.get_event_loop().run_in_executor(
                    None,       # None 表示使用默认线程池
                    input,      # 要在线程中执行的函数
                    "\n你: "    # input() 的提示符
                )
                user_input = user_input.strip()   # 去掉首尾空白和换行符

                if not user_input:
                    continue   # 空输入：跳过，继续等待下一条

                if user_input.lower() == "quit":
                    break      # 用户主动退出

                # 构造标准入站消息格式（IncomingMessage）
                incoming = IncomingMessage(
                    text=user_input,          # 用户输入的文字
                    user_id=user_id,          # 固定用户 ID
                    channel_id=self.channel_id  # "terminal"
                )

                # 把消息分发给 Gateway 处理，等待 Agent 回复
                outgoing = await self._dispatch(incoming)

                # 打印 Agent 的回复
                print(f"\nAgent: {outgoing.text}")

            except (EOFError, KeyboardInterrupt):
                # EOFError：管道输入结束（非交互模式下）；KeyboardInterrupt：Ctrl+C
                break

        print("[终端渠道] 已退出")

    async def stop(self) -> None:
        """停止循环（设置标志位，当前轮 input() 结束后生效）"""
        self._running = False   # 设为 False 后，循环 while self._running 会在下一轮条件判断时退出

    async def send(self, message: OutgoingMessage) -> None:
        """
        直接把消息打印到终端。
        终端渠道不需要调用外部 API，直接 print 即可。
        注意：start() 循环里已经在 _dispatch 返回后 print 了，
        这个 send() 是供 Gateway 主动推送消息时使用（例如 start_channels 并行模式）。
        """
        print(f"\nAgent: {message.text}")