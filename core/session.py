"""
core/session.py — 会话类
职责：管理一次对话的消息历史、元数据和超时状态
设计原则：Session 持有历史，Agent 只负责单轮处理逻辑
"""

import time   # 获取当前时间戳，用于记录创建时间和最后活跃时间
from typing import Optional  # Optional[str] 表示"字符串或 None"，用于可选字段


class Session:
    """
    一次对话会话。

    核心职责：
    1. 维护这次对话的完整消息历史（包含 system/user/assistant/tool 四种角色）
    2. 记录会话元数据（创建时间、最后活跃时间）
    3. 判断会话是否超时（超过 TTL 时间没有活动）
    4. 序列化自身状态（供 SessionManager 展示列表）

    和 Agent 的分工：
    - Session 说："这是我们从头到尾的完整聊天记录"
    - Agent 说："给我当前历史，我处理这一轮，返回回复"
    Session 把 messages 传给 Agent，Agent 返回结果，Session 追加到自己的 messages。
    """

    def __init__(self, session_id: str, system_prompt: str):
        """
        初始化一个新会话。

        参数：
            session_id:    会话唯一标识，由 SessionManager 生成并传入
            system_prompt: 这个会话使用的 System Prompt（已包含注入的记忆内容）
        """
        self.session_id = session_id          # 会话唯一 ID，全生命周期不变
        self.created_at = time.time()         # 创建时间（Unix 时间戳，浮点数）
        self.last_active_at = time.time()     # 最后活跃时间，每次 add_turn 时更新

        # 消息历史列表，格式与 LLM API 要求一致：[{"role": ..., "content": ...}]
        # 初始化时把 System Prompt 作为第一条消息插入
        # 为什么在这里插入？→ 确保每个 Session 都有自己的 System Prompt，互不干扰
        self.messages: list[dict] = [
            {"role": "system", "content": system_prompt}
        ]

        # 会话元数据：可以存任意附加信息（如用户名、语言偏好等）
        # 目前先留空，Step 12 Gateway 会用到
        self.metadata: dict = {}

    def add_user_message(self, content: str) -> None:
        """
        追加一条用户消息到历史。
        每次用户发消息时由 main.py（或后续的 Gateway）调用。
        """
        self.last_active_at = time.time()  # 更新活跃时间
        self.messages.append({
            "role": "user",
            "content": content,
        })

    def add_assistant_message(self, content: str) -> None:
        """
        追加一条 Agent 回复到历史。
        Agent 处理完一轮后，由调用方追加结果。
        """
        self.last_active_at = time.time()  # 更新活跃时间
        self.messages.append({
            "role": "assistant",
            "content": content,
        })

    def add_tool_result(self, content: str) -> None:
        """
        追加工具执行结果到历史。
        Agent 内部执行完工具后，把结果也存到 Session 的历史里。
        为什么需要这个？→ 工具结果也是对话上下文的一部分，下一轮 LLM 需要看到
        """
        self.messages.append({
            "role": "tool",
            "content": content,
        })

    def get_messages(self) -> list[dict]:
        """
        返回当前消息历史的副本（浅拷贝）。
        Agent 需要把完整 messages 发给 LLM，从这里取。
        返回副本而非原列表：防止外部代码意外修改 Session 内部状态。
        """
        return self.messages.copy()  # copy() 返回浅拷贝，足够防止直接赋值修改

    def get_message_count(self) -> int:
        """返回消息总条数（含 system 消息），方便 SessionManager 展示统计"""
        return len(self.messages)

    def is_expired(self, ttl_seconds: int = 3600) -> bool:
        """
        判断会话是否已超时。

        参数：
            ttl_seconds: 超时阈值（秒），默认 3600 秒（1 小时）

        返回：
            True  → 会话已超时，可以清理
            False → 会话仍有效

        逻辑：当前时间 - 最后活跃时间 > 阈值 → 超时
        """
        return (time.time() - self.last_active_at) > ttl_seconds

    def to_dict(self) -> dict:
        """
        把会话元数据序列化为 dict，供 SessionManager.list_sessions() 使用。
        只返回摘要信息，不返回完整 messages（避免数据过大）。
        """
        return {
            "session_id": self.session_id,
            "created_at": self.created_at,
            "last_active_at": self.last_active_at,
            "message_count": self.get_message_count(),
            "metadata": self.metadata,
        }
