"""
channels/types.py -- 渠道统一消息格式（Upgrade 08 #30）
在 Step15 基础上扩展：
  IncomingMessage 新增：message_id、is_group、timestamp、user_name
  OutgoingMessage 新增：message_type（text/markdown/card）、reply_to_id
"""

from dataclasses import dataclass, field   # dataclass：自动生成 __init__/__repr__；field：设置默认值工厂
from typing import Optional, Any           # Optional 表示可选值；Any 表示任意类型
import time                                # 生成默认时间戳（Unix 秒）


# -- 入站消息（渠道 -> Agent）----------------------------------------------------

@dataclass
class IncomingMessage:
    """
    任何渠道收到的消息，统一转换为此格式后交给 Gateway 处理。
    统一格式的好处：Agent 不需要关心消息来自哪个渠道，只处理这个标准格式。
    """
    channel_id: str                      # 渠道标识符（如 "dingtalk"、"terminal"），路由用
    user_id: str                         # 发送者 ID（渠道内唯一，用于会话隔离）
    text: str                            # 消息正文（纯文本，群聊 @前缀已被 Adapter 清理）
    message_id: str = ""                 # 消息 ID（用于回复引用，渠道不提供时留空）
    user_name: str = ""                  # 发送者昵称（展示用，可选）
    is_group: bool = False               # 是否来自群聊（True=群聊，False=单聊/私信）
    timestamp: float = field(            # 消息时间戳（Unix 秒），默认为当前时间
        default_factory=time.time        # 用 default_factory 延迟求值，每次创建实例取当前时间
    )
    raw: Any = None                      # 原始消息对象（渠道 SDK 的原始数据，调试用）


# -- 出站消息（Agent -> 渠道）----------------------------------------------------

@dataclass
class OutgoingMessage:
    """
    Agent 要发给渠道的消息，渠道 Adapter 负责将此格式转换为渠道 API 调用。
    message_type 驱动 Adapter 选择发送方式（纯文本/Markdown/交互卡片）。
    """
    channel_id: str                      # 目标渠道标识符（路由到哪个 Adapter）
    user_id: str                         # 接收者 ID（渠道内唯一）
    text: str                            # 消息正文（Agent 的回复内容）
    message_type: str = "text"           # 消息类型：text / markdown / card（默认 text）
    reply_to_id: str = ""                # 引用回复的消息 ID（为空则不引用）
    card_actions: list = field(          # ActionCard 的按钮列表（message_type="card" 时有效）
        default_factory=list             # 每项格式：{"title": "按钮文字", "value": "回传值"}
    )
    metadata: dict = field(              # 渠道特定的扩展参数（如钉钉的 groupConversationId）
        default_factory=dict             # 默认空 dict，各 Adapter 按需填充
    )
