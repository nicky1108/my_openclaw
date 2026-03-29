"""
channels/dingtalk.py -- 钉钉渠道适配器（Upgrade 08 #29）
在 Step16 基础上升级：
  1. 实现 send()：调用钉钉 API 主动推送消息（支持 text / markdown / ActionCard）
  2. SQLite 缓存 user_id -> openConversationId（收到消息时存，send 时读）
  3. 群聊过滤：去掉消息开头的 "@机器人名" 前缀
  4. 状态机：CONNECTING / CONNECTED / RECONNECTING / DISCONNECTED
"""

import asyncio                             # 异步并发库（用于跨线程协程调度）
import logging                             # 日志模块（记录收发消息、错误信息）
import re                                  # 正则表达式（用于群聊 @前缀清理）
import sqlite3                             # SQLite 数据库（缓存 user 会话信息）
import os                                  # 文件路径操作（创建数据库目录）
import time                                # 时间戳（缓存更新时间、token 过期判断）
import json                                # JSON 序列化（构建钉钉 API 请求体）
from typing import Optional                # 类型提示：Optional 表示值可为 None

import httpx                               # 异步 HTTP 客户端（调用钉钉 REST API 发消息）
import dingtalk_stream                     # 钉钉 Stream SDK（pip install dingtalk-stream）
from dingtalk_stream import (
    AckMessage,                            # 处理完消息后返回给钉钉的确认信息
    ChatbotHandler,                        # 消息处理器基类，继承后实现 process() 方法
    ChatbotMessage,                        # 从回调数据中解析出的消息对象
    Credential,                            # 存储 client_id + client_secret 的认证对象
    DingTalkStreamClient,                  # 与钉钉 Stream 服务建立 WebSocket 长连接的主客户端
)

from channels.base import ChannelAdapter, AdapterState          # 渠道适配器基类 + 状态枚举
from channels.config import ChannelConfig, ChannelRegistry      # 配置数据类 + 注册中心
from channels.types import IncomingMessage, OutgoingMessage      # 统一消息格式
from core.config_loader import load_config                       # 加载 config.json（获取 identity 等配置）
from core.identity import resolve_ack_reaction, resolve_response_prefix  # 身份系统：解析 ack 表情和回复前缀

logger = logging.getLogger(__name__)       # 当前模块的 logger，日志带上模块名方便定位

# 钉钉主动发消息的 API 端点（单聊）
_DINGTALK_SEND_API = "https://api.dingtalk.com/v1.0/robot/oToMessages/batchSend"
# 钉钉主动发消息的 API 端点（群聊）
_DINGTALK_GROUP_SEND_API = "https://api.dingtalk.com/v1.0/robot/groupMessages/send"
# 钉钉获取 access_token 的端点
_DINGTALK_TOKEN_API = "https://api.dingtalk.com/v1.0/oauth2/accessToken"


# -- 内部 Handler（SDK 要求的格式）--------------------------------------------------

class _DingTalkBotHandler(ChatbotHandler):
    """
    钉钉 SDK 的消息处理器（内部类，不对外暴露）。
    SDK 要求：继承 ChatbotHandler，实现 async process(callback) 方法。
    职责：把钉钉原始消息解析为 IncomingMessage，转交给 on_message 回调。
    """

    def __init__(self, adapter: "DingTalkAdapter", loop: asyncio.AbstractEventLoop):
        """
        参数：
            adapter — DingTalkAdapter 实例（访问 _save_session 等方法）
            loop    — 主 asyncio 事件循环（SDK 在子线程运行，需跨线程提交协程）
        """
        super().__init__()                   # 调用父类 ChatbotHandler 的初始化
        self._adapter = adapter              # 保存 Adapter 引用（访问会话存储和回调）
        self._loop = loop                    # 保存主事件循环（跨线程调协程用）

    async def process(self, callback):
        """
        SDK 在收到钉钉消息时回调此方法。
        解析消息 -> 存会话 -> 清理 @前缀 -> 构造 IncomingMessage -> 回调 Gateway
        """
        try:
            # 用 SDK 提供的 from_dict 把原始 dict 解析成消息对象
            incoming_msg = ChatbotMessage.from_dict(callback.data)

            # 提取发送者信息
            sender = (
                incoming_msg.sender_staff_id   # 钉钉用户工号（企业内唯一）
                or incoming_msg.sender_id      # 兜底用 sender_id
                or "unknown"                   # 万一都没有，用 "unknown" 防空值
            )
            user_name = incoming_msg.sender_nick    # 发送者昵称（展示用）
            raw_text = incoming_msg.text.content    # 原始消息文本（含群聊 @前缀）

            # 判断是群聊还是单聊（钉钉用 conversationType: 1=单聊, 2=群聊）
            is_group = incoming_msg.conversation_type == "2"

            # 获取会话 ID（单聊用 sender_id，群聊用 conversation_id）
            open_conv_id = incoming_msg.sender_id   # 单聊的 openConversationId
            group_conv_id = incoming_msg.conversation_id if is_group else ""  # 群聊 ID

            # 持久化会话信息到 SQLite（供 send() 主动推送时使用）
            self._adapter._save_session(sender, open_conv_id, group_conv_id, user_name)

            # 第一次收到消息，确认适配器已连接成功
            self._adapter.set_state(AdapterState.CONNECTED)

            # 群聊过滤：去掉 "@机器人名 " 前缀，得到干净的用户指令
            clean_text = re.sub(r"^@\S+\s*", "", raw_text).strip()
            if not clean_text:
                # 去掉 @ 后为空，忽略（可能是用户只 @ 没说话）
                return AckMessage.STATUS_OK, "OK"

            logger.info(f"[钉钉] 收到消息 | 用户: {user_name}({sender}) | 内容: {clean_text[:50]}")

            # 收到消息后，先发 emoji 表态（告知用户"我收到了"），再开始处理
            # 这样用户不需要等 agent 完整回复才知道消息被接收，体验更好
            ack_emoji = resolve_ack_reaction(
                config=self._adapter._config,  # 从 adapter 持有的配置中读取（包含 identity 和渠道配置）
                channel="dingtalk",            # 渠道标识符，用于查渠道级配置
                account_id=sender,             # 消息发送者 ID，用于查账号级配置（最高优先级）
            )
            # 获取消息 ID（表态需要知道对哪条消息表态）
            msg_id = incoming_msg.message_id if hasattr(incoming_msg, "message_id") else ""
            if msg_id:  # 只有有消息 ID 时才能发表态，没有则跳过
                # 跨线程提交 ack 表态协程：SDK 在子线程，ack 是 async 方法，需要跨线程调度
                ack_future = asyncio.run_coroutine_threadsafe(
                    self._adapter._send_ack_reaction(sender, msg_id, ack_emoji),  # 要执行的协程
                    self._loop  # 目标事件循环（主线程的 asyncio loop）
                )
                try:
                    ack_future.result(timeout=5)  # 等表态完成，超时 5 秒（表态失败不应阻塞主流程）
                except Exception as ack_err:
                    logger.warning(f"[钉钉] ack 表态等待失败（不影响后续处理）: {ack_err}")

            # 构建统一 IncomingMessage 格式，传给 Gateway 路由
            msg = IncomingMessage(
                channel_id="dingtalk",         # 固定渠道标识
                user_id=sender,                # 发送者 ID
                text=clean_text,               # 清理后的文本
                message_id=incoming_msg.message_id if hasattr(incoming_msg, "message_id") else "",
                user_name=user_name,           # 发送者昵称
                is_group=is_group,             # 是否群聊
                raw=callback.data,             # 原始数据（调试用）
            )

            # 跨线程调用 Gateway 的回调函数（SDK 的 process 运行在子线程）
            future = asyncio.run_coroutine_threadsafe(
                self._adapter._on_message_callback(msg),  # 要执行的协程
                self._loop                     # 目标事件循环（主线程的）
            )
            future.result(timeout=120)         # 等待结果，超时 120 秒

        except TimeoutError:
            logger.error("[钉钉] Agent 处理超时（>120s）")
        except Exception as e:
            logger.error(f"[钉钉] 处理消息出错: {e}", exc_info=True)

        return AckMessage.STATUS_OK, "OK"      # 告诉钉钉"消息已处理"，不会重发


# -- DingTalkAdapter（ChannelAdapter 的钉钉实现）------------------------------------

@ChannelRegistry.register                     # 装饰器：定义类的同时自动注册到 ChannelRegistry
class DingTalkAdapter(ChannelAdapter):
    """
    钉钉渠道适配器（完整双向版）。
    @ChannelRegistry.register 装饰器在定义类的同时自动注册到 ChannelRegistry，
    无需在 server.py 手动 import 或注册。
    """

    CHANNEL_TYPE = "dingtalk"                  # 渠道类型名，channels.yaml 里 type: dingtalk 对应此值

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        robot_code: str,
        db_path: str = "data/dingtalk_sessions.db",
    ):
        """
        参数：
            client_id     — 钉钉应用的 AppKey
            client_secret — 钉钉应用的 AppSecret
            robot_code    — 机器人 robotCode（发消息时必填）
            db_path       — SQLite 数据库路径（存 user 会话信息）
        """
        super().__init__()                     # 调用基类初始化（设置初始状态为 DISCONNECTED）
        self.client_id = client_id             # 保存钉钉应用凭证
        self.client_secret = client_secret     # 保存钉钉应用密钥
        self.robot_code = robot_code           # 机器人 robotCode，发消息时必填
        self.db_path = db_path                 # SQLite 数据库路径（存 user 会话信息）
        self._client: Optional[DingTalkStreamClient] = None  # SDK 客户端，start() 后创建
        self._access_token: Optional[str] = None  # 缓存 access_token，避免每次都获取
        self._token_expires_at: float = 0.0    # access_token 过期时间戳
        self._on_message_callback = None       # 消息回调函数（由 start() 注入）
        self._config: dict = load_config()     # 加载全局配置（包含 identity、messages、channels），供身份系统使用
        self._init_db()                        # 初始化 SQLite 数据库

    # -- 类方法：从配置构造实例 ----------------------------------------------------

    @classmethod
    def from_config(cls, config: ChannelConfig) -> "DingTalkAdapter":
        """
        从 ChannelConfig 构造 DingTalkAdapter 实例。
        channels.yaml 里的 params 字段会被解析成 config.params dict。
        """
        params = config.params                 # 取出渠道特定参数字典
        client_id = params.get("client_id", "")
        client_secret = params.get("client_secret", "")
        if not client_id or not client_secret:
            # 缺少必要参数时抛出明确错误，帮助用户定位问题
            raise ValueError(
                f"渠道 '{config.display_name}' 缺少必要参数。"
                f"请在 channels.yaml 的 params 里填写 client_id 和 client_secret。"
            )
        return cls(
            client_id=client_id,
            client_secret=client_secret,
            robot_code=params.get("robot_code", client_id),  # 默认用 client_id 作 robotCode
            db_path=params.get("db_path", "data/dingtalk_sessions.db"),
        )

    # -- SQLite 初始化 ------------------------------------------------------------

    def _init_db(self) -> None:
        """
        初始化 SQLite 数据库，创建用于存储会话信息的表。
        表结构：user_id -> openConversationId
        openConversationId 是钉钉单聊会话的唯一 ID，发消息时需要用到，
        只有在收到消息时才能获取，所以需要持久化缓存。
        """
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)  # 确保数据库目录存在
        conn = sqlite3.connect(self.db_path)   # 连接（不存在则自动创建）
        conn.execute("""
            CREATE TABLE IF NOT EXISTS dingtalk_sessions (
                user_id TEXT PRIMARY KEY,
                open_conversation_id TEXT NOT NULL,
                group_conversation_id TEXT DEFAULT '',
                user_name TEXT DEFAULT '',
                updated_at REAL NOT NULL
            )
        """)  # user_id 为主键，重复 INSERT 时通过 ON CONFLICT 自动覆盖（UPSERT 语义）
        conn.commit()                          # 提交建表语句
        conn.close()                           # 关闭连接（SQLite 不需要长连接池）
        logger.info(f"[DingTalk] SQLite 初始化完成：{self.db_path}")

    def _save_session(
        self,
        user_id: str,
        open_conversation_id: str,
        group_conversation_id: str = "",
        user_name: str = "",
    ) -> None:
        """收到消息时，把 openConversationId 存入 SQLite，供 send() 时读取。"""
        conn = sqlite3.connect(self.db_path)   # 每次操作单独开连接（SQLite 轻量，无需连接池）
        conn.execute("""
            INSERT INTO dingtalk_sessions
                (user_id, open_conversation_id, group_conversation_id, user_name, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                open_conversation_id=excluded.open_conversation_id,
                group_conversation_id=excluded.group_conversation_id,
                user_name=excluded.user_name,
                updated_at=excluded.updated_at
        """, (user_id, open_conversation_id, group_conversation_id, user_name, time.time()))
        conn.commit()                          # 提交 UPSERT 操作
        conn.close()                           # 关闭连接

    def _get_session(self, user_id: str) -> Optional[dict]:
        """根据 user_id 查询 SQLite，返回会话信息字典，没有则返回 None。"""
        conn = sqlite3.connect(self.db_path)   # 打开连接
        row = conn.execute(
            "SELECT open_conversation_id, group_conversation_id, user_name "
            "FROM dingtalk_sessions WHERE user_id=?",
            (user_id,),
        ).fetchone()                           # 查询一条记录
        conn.close()                           # 关闭连接
        if row:
            # 查到记录：返回字典格式
            return {
                "open_conversation_id": row[0],
                "group_conversation_id": row[1],
                "user_name": row[2],
            }
        return None                            # 没查到：返回 None

    # -- access_token 获取 --------------------------------------------------------

    async def _get_access_token(self) -> str:
        """
        获取钉钉 access_token，带缓存（有效期内直接返回缓存值）。
        access_token 有效期通常为 7200 秒（2小时），提前 60s 刷新以避免边界问题。
        """
        now = time.time()                      # 当前时间戳
        if self._access_token and now < self._token_expires_at - 60:
            return self._access_token          # 缓存未过期，直接返回

        # 缓存已过期或首次获取，调用钉钉 API 刷新
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                _DINGTALK_TOKEN_API,
                json={"appKey": self.client_id, "appSecret": self.client_secret},
                timeout=10,                    # 10 秒超时，防止网络问题卡死
            )
            resp.raise_for_status()            # 非 2xx 响应抛异常
            data = resp.json()                 # 解析 JSON 响应
            self._access_token = data["accessToken"]  # 缓存新 token
            self._token_expires_at = time.time() + data.get("expireIn", 7200)  # 记录过期时间
            logger.debug("[DingTalk] access_token 已刷新")
            return self._access_token          # 返回新 token

    # -- 启动 / 停止 --------------------------------------------------------------

    async def start(self, on_message) -> None:
        """
        启动钉钉 Stream 长连接，等待消息推送。
        on_message 是收到消息后的回调（由 Gateway 提供），签名：async def on_message(IncomingMessage)
        """
        self.set_state(AdapterState.CONNECTING)  # 进入连接中状态
        self._on_message_callback = on_message   # 保存回调函数

        loop = asyncio.get_event_loop()        # 获取当前 asyncio 事件循环（主循环）
        credential = Credential(self.client_id, self.client_secret)  # 创建认证对象
        self._client = DingTalkStreamClient(credential)               # 创建 Stream 客户端

        # 创建内部消息处理器，传入 adapter 引用和主事件循环
        handler = _DingTalkBotHandler(adapter=self, loop=loop)

        # 注册处理器：把 Handler 和钉钉机器人消息的 TOPIC 绑定
        self._client.register_callback_handler(ChatbotMessage.TOPIC, handler)

        logger.info(f"[DingTalk] 启动 Stream 连接 | client_id: {self.client_id[:8]}***")

        try:
            # 用 run_in_executor 把阻塞的 start_forever() 放到线程池执行
            # start_forever() 是阻塞方法，不能直接在 asyncio 事件循环中调用
            await loop.run_in_executor(None, self._client.start_forever)
        except Exception as e:
            self.set_state(AdapterState.DISCONNECTED)  # 连接异常，更新状态
            logger.error(f"[DingTalk] Stream 连接异常：{e}")
            raise                              # 抛出异常让 start_with_retry 捕获

    async def stop(self) -> None:
        """停止 Stream 连接，释放资源。"""
        self._client = None                    # 清空引用，让 GC 回收 SDK 客户端
        self.set_state(AdapterState.DISCONNECTED)  # 更新状态为已断开
        logger.info("[DingTalk] 已停止")

    # -- 发送消息 ------------------------------------------------------------------

    async def send(self, message: OutgoingMessage) -> None:
        """
        主动向用户发送消息（单聊）。
        支持三种消息类型：
          - text：纯文本
          - markdown：Markdown 格式（钉钉支持标准 Markdown 子集）
          - card：ActionCard 交互卡片（含按钮，点击后触发 Agent）
        """
        session = self._get_session(message.user_id)  # 从 SQLite 读取会话信息
        if not session:
            # 该用户从未发过消息，没有 openConversationId，无法主动推送
            logger.warning(
                f"[DingTalk] 找不到 user_id={message.user_id} 的会话，无法主动推送。"
                f"（该用户必须先发过消息才能被主动推送）"
            )
            return                             # 直接返回，不发送

        token = await self._get_access_token()  # 获取或刷新 access_token
        headers = {
            "x-acs-dingtalk-access-token": token,  # 钉钉 API 要求的认证头
            "Content-Type": "application/json",     # 请求体格式
        }

        # 解析回复前缀（按 4 层优先级：账号级 > 渠道级 > 全局 > 无前缀）
        # 账号级：channels.dingtalk.accounts.<user_id>.response_prefix（最高优先级）
        # 渠道级：channels.dingtalk.response_prefix
        # 全局：messages.response_prefix（"auto" 展开为 [Zillent]）
        prefix = resolve_response_prefix(
            config=self._config,           # 从持有的全局配置读取
            channel="dingtalk",            # 渠道标识，用于查渠道级和账号级配置
            account_id=message.user_id,    # 接收者 user_id，用于查账号级配置
        )
        reply_text = message.text          # 原始回复文本
        if prefix:
            reply_text = f"{prefix} {reply_text}"  # 前缀 + 空格 + 正文，拼接后再发送

        # 根据 message_type 构建钉钉 API 请求体
        # 注意：钉钉 batchSend API 的 msgParam 格式与 webhook 格式不同！
        # 参考文档：https://open.dingtalk.com/document/orgapp/types-of-messages-sent-by-robots
        if message.message_type == "markdown":
            # Markdown 消息：适合格式化输出（代码块、列表等）
            msg_body = {
                "title": reply_text.split("\n")[0][:20],  # 取第一行前 20 字作为 title（用带前缀的文本）
                "text": reply_text,        # 完整内容（已含前缀）
            }
            msg_key = "sampleMarkdown"
        elif message.message_type == "card" and message.card_actions:
            # ActionCard：带按钮列表的交互卡片（用户点击按钮可触发后续操作）
            msg_body = {
                "title": reply_text.split("\n")[0][:20],  # 卡片标题（用带前缀的文本）
                "text": reply_text,        # 卡片内容（已含前缀）
                "btnOrientation": "1",     # 按钮横向排列（1=横向，0=纵向）
                "btns": [
                    {"title": a["title"], "actionURL": a.get("value", a["title"])}
                    for a in message.card_actions  # 遍历按钮列表构建
                ],
            }
            msg_key = "sampleActionCard"
        else:
            # 默认：纯文本消息
            msg_body = {
                "content": reply_text,     # 发送带前缀的完整文本（已含 [Zillent] 等前缀）
            }
            msg_key = "sampleText"

        # 构建完整请求体（钉钉 oToMessages/batchSend API 格式）
        payload = {
            "robotCode": self.robot_code,      # 机器人 robotCode（必填）
            "userIds": [message.user_id],      # 接收者列表（单聊只有一个）
            "msgKey": msg_key,                 # 消息类型 key（根据消息类型动态设置）
            "msgParam": json.dumps(msg_body),  # msgParam 是 JSON 字符串（不是对象！）
        }

        # 发送 HTTP POST 请求到钉钉 API
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                _DINGTALK_SEND_API,
                json=payload,
                headers=headers,
                timeout=10,                    # 10 秒超时
            )
            if resp.status_code != 200:
                # 发送失败：记录错误日志（不抛异常，避免影响其他消息处理）
                logger.error(f"[DingTalk] 发送消息失败：{resp.status_code} {resp.text}")
            else:
                logger.debug(f"[DingTalk] 消息发送成功 -> user_id={message.user_id}")

    # -- 身份系统：ack 表态方法（Upgrade 30 新增）------------------------------------

    async def _send_ack_reaction(self, user_id: str, message_id: str, emoji: str) -> None:
        """
        给指定消息发 emoji 表态（使用钉钉互动 API）。
        表态让用户立即看到"已读"反馈，无需等待 Agent 完整回复。
        失败不影响主流程（只记录 warning 日志），因为表态是增强体验而非核心功能。
        """
        try:
            token = await self._get_access_token()  # 获取 access_token（带缓存，避免重复请求）
            headers = {
                "x-acs-dingtalk-access-token": token,  # 钉钉 API 认证头
                "Content-Type": "application/json",     # 请求体格式
            }
            # 钉钉消息互动 API：POST /v1.0/im/messages/reactions
            # 文档：https://open.dingtalk.com/document/orgapp/add-message-reactions
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    "https://api.dingtalk.com/v1.0/im/messages/reactions",  # 表态 API 端点
                    json={
                        "msgId": message_id,    # 要表态的消息 ID（从 IncomingMessage 获取）
                        "reactionType": emoji,  # 表态 emoji（如 👀），由 identity 系统解析
                        "userId": user_id,      # 发起表态的用户 ID（机器人代表自己）
                    },
                    headers=headers,
                    timeout=5,  # 5 秒超时，表态失败不值得长时间等待
                )
            if resp.status_code == 200:
                logger.debug(f"[钉钉] ack 表态成功: {emoji} → msgId={message_id}")
            else:
                # 非 200 记录警告，不抛异常（表态失败不影响后续回复）
                logger.warning(f"[钉钉] ack 表态返回非 200: {resp.status_code} {resp.text[:100]}")
        except Exception as e:
            # 网络异常等问题：只记录警告，不向上抛出，保证主流程不受影响
            logger.warning(f"[钉钉] ack 表态失败（不影响回复）: {e}")

    # -- Upgrade 37 新增：Typing 状态指示 ------------------------------------------

    async def send_typing(self, chat_id: str):
        """
        钉钉无原生 Typing API，此处为空实现（no-op）。
        未来可以改为发一条"[思考中...]"消息后替换。
        """
        pass  # 钉钉不支持 Typing 状态，静默跳过
