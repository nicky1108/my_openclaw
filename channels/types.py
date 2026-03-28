"""
channels/types.py — 统一的渠道消息格式
Step 15：定义 IncomingMessage（入站）和 OutgoingMessage（出站）两个数据类。

设计原则：
    不管消息来自钉钉、微信还是终端命令行，最终都转换成 IncomingMessage。
    不管要发给哪个渠道，Gateway 统一生成 OutgoingMessage，由各 Adapter 转换成目标格式发出。
    这样 Gateway 只处理一种消息格式，不需要关心底层渠道的差异。
"""

from dataclasses import dataclass, field   # dataclass：自动生成 __init__/__repr__，省去手写；field：设置字段默认值工厂
from typing import Optional                # Optional[X] 表示值可以是 X 或 None
import time                                # 用于生成消息时间戳


@dataclass
class IncomingMessage:
    """
    统一的入站消息格式。

    无论来自钉钉、微信、Slack 还是命令行，所有渠道收到用户消息后，
    都必须把消息转换成这个格式，然后传给 Gateway 处理。
    这样 Gateway 只需要处理一种消息类型，不管来源是哪里。
    """

    # ── 必填字段 ────────────────────────────────────────────────────────────────
    text: str           # 用户发送的文字内容，例如："帮我查北京天气"
    user_id: str        # 用户在该渠道的唯一标识，例如钉钉的 sender.staffId 转成字符串
    channel_id: str     # 渠道 ID，格式约定：平台名+英文冒号+平台内ID，例如 "dingtalk:123456"
                        # 终端渠道固定用 "terminal"

    # ── 可选字段 ────────────────────────────────────────────────────────────────
    session_id: Optional[str] = None    # 会话 ID；不传时 Gateway 会用 channel_id:user_id 自动生成
    username: Optional[str] = None      # 用户显示名（用于日志和调试）
    timestamp: float = field(default_factory=time.time)  # 消息到达时间戳，默认取当前时间
    raw: Optional[dict] = None          # 原始消息对象（调试用），例如钉钉的原始 Webhook 字典


@dataclass
class OutgoingMessage:
    """
    统一的出站消息格式。

    Gateway 处理完用户消息后，把 Agent 的回复封装成 OutgoingMessage，
    再由对应渠道的 Adapter 把它转换成目标平台的格式（Telegram 消息、微信消息等）发出去。
    """

    # ── 必填字段 ────────────────────────────────────────────────────────────────
    text: str           # 要发送给用户的文字内容（Agent 的回复）
    channel_id: str     # 目标渠道 ID（和 IncomingMessage.channel_id 一致，用于找到对应 Adapter）
    user_id: str        # 目标用户 ID（Adapter 用它来找到要发给谁）
    session_id: str     # 对应的会话 ID（与处理这条入站消息的 Session 保持一致）

    # ── 可选字段（富文本支持，Adapter 按自身能力决定是否使用）──────────────────────
    markdown: bool = False              # 是否把 text 渲染为 Markdown 格式（不是所有渠道都支持）
    metadata: dict = field(default_factory=dict)  # 扩展字段，Adapter 可存放平台专属数据