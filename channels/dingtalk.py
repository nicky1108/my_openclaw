"""
channels/dingtalk.py — DingTalkAdapter（钉钉 Stream 模式渠道）
Step 16：实现 ChannelAdapter 接口，并遵守 ChannelRegistry 标准（CHANNEL_TYPE + from_config）。

接入方案：
    使用钉钉官方 Python SDK「dingtalk-stream」的 Stream 模式。
    Stream 模式 = 钉钉主动通过 WebSocket 长连接把消息推过来，不需要公网 IP 和域名。
    相比 Webhook 模式（需要公网服务器），Stream 模式在本地就能调通，非常适合开发阶段。

channels.yaml 配置示例：
    channels:
      - type: dingtalk
        name: 我的钉钉机器人
        params:
          client_id: YOUR_CLIENT_ID
          client_secret: YOUR_CLIENT_SECRET

如何获取凭证：
    1. 访问 https://open.dingtalk.com/，登录钉钉账号
    2. 进入「开发者后台」→「企业内部开发」→ 创建应用
    3. 添加「机器人」能力，消息接收模式选「Stream 模式」
    4. 复制应用的 Client ID 和 Client Secret 填入上方 channels.yaml
"""

import asyncio                            # 用于在线程与 asyncio 事件循环之间传递结果
import logging                            # 记录日志，方便排查问题
from typing import Optional               # 类型提示

import dingtalk_stream                    # 钉钉官方 Stream 模式 Python SDK
from dingtalk_stream import (
    AckMessage,                           # 处理完消息后返回给钉钉的确认信息
    ChatbotHandler,                       # 消息处理器基类，继承后实现 process() 方法
    ChatbotMessage,                       # 从回调数据中解析出的消息对象
    Credential,                           # 存储 client_id + client_secret 的认证对象
    DingTalkStreamClient,                 # 与钉钉 Stream 服务建立 WebSocket 长连接的主客户端
)

from channels.base import ChannelAdapter              # 我们自己的渠道适配器抽象基类
from channels.config import ChannelConfig, ChannelRegistry  # 配置标准 + 注册中心
from channels.types import IncomingMessage, OutgoingMessage  # 统一消息格式

logger = logging.getLogger(__name__)      # 当前模块的 logger，日志带上模块名方便定位


# ── 内部 Handler（SDK 要求的格式）──────────────────────────────────────────────────

class _DingTalkBotHandler(ChatbotHandler):
    """
    钉钉 SDK 的消息处理器（内部类，不对外暴露）。

    SDK 要求：继承 ChatbotHandler，实现 async process(callback) 方法。
    职责：
        1. 把钉钉消息解析成 IncomingMessage（翻译层）
        2. 调用 dispatch_fn(incoming) 让 Gateway 处理（转发层）
        3. 用 reply_text() 把 Gateway 的回复发回给钉钉用户（发送层）
    """

    def __init__(self, dispatch_fn, loop: asyncio.AbstractEventLoop):
        """
        参数：
            dispatch_fn — DingTalkAdapter._dispatch 方法（接收 IncomingMessage，返回 OutgoingMessage）
            loop        — 外层 asyncio 事件循环的引用
                          因为 SDK 在子线程里运行，需要通过 run_coroutine_threadsafe 把
                          协程提交到主事件循环里执行
        """
        super().__init__()                   # 调用父类 ChatbotHandler 的初始化
        self._dispatch_fn = dispatch_fn      # 保存 Gateway 传来的消息分发函数
        self._loop = loop                    # 保存主事件循环的引用，用于跨线程调用协程

    async def process(self, callback):
        """
        SDK 在收到钉钉消息时回调此方法。

        参数：
            callback — SDK 封装的回调消息对象，其 .data 字段是钉钉推送的原始 JSON 字典

        返回：
            (AckMessage.STATUS_OK, 'OK') — 告诉钉钉"已收到消息，处理成功"
        """
        incoming_msg = None   # 提前声明，方便 except 里用于错误回复
        try:
            # 第一步：用 SDK 提供的 ChatbotMessage.from_dict 把原始 dict 解析成消息对象
            incoming_msg = ChatbotMessage.from_dict(callback.data)

            # 第二步：提取关键字段，构造我们统一的 IncomingMessage 格式
            text = incoming_msg.text.content.strip()   # 用户发的文字，strip() 去掉首尾空白
            user_id = (
                incoming_msg.sender_staff_id           # 钉钉用户的工号（企业内唯一）
                or incoming_msg.sender_id              # 如果没有 staff_id，用 sender_id 兜底
                or "unknown"                           # 万一都没有，用 "unknown" 占位防止空值
            )
            username = incoming_msg.sender_nick        # 用户昵称，用于日志

            logger.info(f"[钉钉] 收到消息 | 用户: {username}({user_id}) | 内容: {text[:50]}")

            # 第三步：构造 IncomingMessage，channel_id 固定为 "dingtalk"
            incoming = IncomingMessage(
                text=text,
                user_id=user_id,
                channel_id="dingtalk",
                username=username,
                raw=callback.data,   # 保存原始 dict，方便调试
            )

            # 第四步：跨线程调协程
            # _dispatch_fn 是协程函数，但 process() 运行在 SDK 的子线程里（非主事件循环）
            # 必须用 run_coroutine_threadsafe 把协程提交到主事件循环执行
            future = asyncio.run_coroutine_threadsafe(
                self._dispatch_fn(incoming),   # 要执行的协程
                self._loop                     # 目标事件循环（主线程的）
            )
            outgoing: OutgoingMessage = future.result(timeout=60)  # 等待结果，超时 60 秒

            # 第五步：把 Agent 的回复通过 SDK 的 reply_text() 发回给钉钉用户
            self.reply_text(outgoing.text, incoming_msg)
            logger.info(f"[钉钉] 回复已发送 | 用户: {username} | 内容: {outgoing.text[:50]}")

        except TimeoutError:
            logger.error("[钉钉] Agent 处理超时（>60s）")
            if incoming_msg:
                self.reply_text("抱歉，处理超时，请稍后再试。", incoming_msg)

        except Exception as e:
            logger.error(f"[钉钉] 处理消息出错: {e}", exc_info=True)
            try:
                if incoming_msg:
                    self.reply_text(f"处理出错：{e}", incoming_msg)
            except Exception:
                pass   # reply_text 本身也失败了，不再尝试，避免二次异常

        return AckMessage.STATUS_OK, 'OK'   # 告诉钉钉"消息已处理"，钉钉不会重发


# ── DingTalkAdapter（ChannelAdapter 的钉钉实现）────────────────────────────────────

@ChannelRegistry.register   # 装饰器：把 DingTalkAdapter 注册进注册中心，key = CHANNEL_TYPE
class DingTalkAdapter(ChannelAdapter):
    """
    钉钉 Stream 模式渠道适配器。

    遵守两个标准：
    1. ChannelAdapter 接口（start / stop / send）— 让 Gateway 能统一管理
    2. ChannelRegistry 标准（CHANNEL_TYPE + from_config）— 让注册中心能按配置实例化

    channels.yaml 配置方式：
        channels:
          - type: dingtalk
            name: 我的机器人
            params:
              client_id: YOUR_CLIENT_ID
              client_secret: YOUR_CLIENT_SECRET
    """

    CHANNEL_TYPE = "dingtalk"   # 渠道类型名，ChannelRegistry 用这个名字来查找这个类

    def __init__(self, client_id: str, client_secret: str):
        """
        参数：
            client_id     — 钉钉应用的 Client ID（App Key）
            client_secret — 钉钉应用的 Client Secret（App Secret）
        """
        super().__init__(channel_id="dingtalk")    # 渠道 ID 固定为 "dingtalk"
        self._client_id = client_id                # 保存认证信息，start() 时用
        self._client_secret = client_secret
        self._client: Optional[DingTalkStreamClient] = None  # SDK 客户端，start() 后创建

    @classmethod
    def from_config(cls, config: ChannelConfig) -> "DingTalkAdapter":
        """
        工厂方法：从 ChannelConfig 实例化 DingTalkAdapter。

        这是 ChannelRegistry 标准要求的方法。
        ChannelRegistry.create_from_config(config) 会调用这里。

        从 config.params 里读 client_id 和 client_secret：
            - 如果 channels.yaml 里没写，给出明确的错误提示
        """
        params = config.params   # 取出渠道特定参数字典
        client_id = params.get("client_id", "")
        client_secret = params.get("client_secret", "")

        if not client_id or not client_secret:
            raise ValueError(
                f"渠道 '{config.display_name}' 缺少必要参数。"
                f"请在 channels.yaml 的 params 里填写 client_id 和 client_secret。"
            )

        return cls(client_id=client_id, client_secret=client_secret)   # 调用 __init__ 创建实例

    async def start(self) -> None:
        """
        启动钉钉 Stream 长连接，进入消息监听循环。

        实现细节：
            SDK 的 start_forever() 是同步阻塞方法。
            我们的 Gateway 是 asyncio 的，不能在主事件循环里直接调用阻塞方法。
            解决方案：用 run_in_executor 把 start_forever() 放到线程池执行。
            同时把主事件循环引用传给 Handler，让 Handler 能跨线程提交协程。
        """
        logger.info(f"[钉钉] 启动 Stream 连接 | client_id: {self._client_id[:8]}***")

        loop = asyncio.get_event_loop()   # 获取当前运行的 asyncio 事件循环（主循环）

        credential = Credential(self._client_id, self._client_secret)   # 创建认证对象
        self._client = DingTalkStreamClient(credential)                  # 创建 Stream 客户端

        handler = _DingTalkBotHandler(
            dispatch_fn=self._dispatch,   # Gateway 的消息处理函数（ChannelAdapter 基类方法）
            loop=loop,                    # 主事件循环，供跨线程调用协程
        )

        # 注册处理器：把 Handler 和钉钉机器人消息的 TOPIC 绑定
        self._client.register_callback_handler(ChatbotMessage.TOPIC, handler)

        # 用 run_in_executor 把阻塞的 start_forever() 放到线程池执行
        # None 表示使用默认线程池（ThreadPoolExecutor），start_forever() 永不退出
        await loop.run_in_executor(None, self._client.start_forever)

    async def stop(self) -> None:
        """
        停止钉钉渠道。
        dingtalk-stream SDK 目前没有公开的优雅关闭 API，
        清空引用即可，进程退出时 SDK 会随线程结束自动关闭连接。
        """
        logger.info("[钉钉] 停止渠道")
        self._client = None   # 清空引用，让 GC 回收

    async def send(self, message: OutgoingMessage) -> None:
        """
        主动向钉钉用户发消息（满足 ChannelAdapter 接口完整性）。

        当前简化实现：打印日志，不实际发送。
        主动推送需要钉钉 IM v2 API 的 openConversationId，属于进阶功能。
        大多数情况下回复通过 _DingTalkBotHandler.process() 里的 reply_text() 发出。
        """
        logger.info(
            f"[钉钉] send() 被调用（主动推送占位）"
            f" | 用户: {message.user_id} | 内容: {message.text[:50]}"
        )
        # TODO：如需实现主动推送，使用钉钉 IM v2 API 的 sendMessage 接口
