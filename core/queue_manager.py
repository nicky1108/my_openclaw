"""
全局队列管理器 - Upgrade 23
维护 session_id → MessageQueue 的映射，提供工厂方法构建消息
"""

import uuid
from typing import Optional

from core.message_queue import MessageQueue, QueuedMessage, QueueStrategy


class QueueManager:
    """
    全局单例队列管理器
    负责管理所有会话的消息队列生命周期
    """

    def __init__(self):
        # session_id → MessageQueue 的映射字典
        self._queues: dict[str, MessageQueue] = {}

    def get_or_create(
        self,
        session_id: str,
        collect_window_ms: int = 2000,
        max_queue_size: int = 20
    ) -> MessageQueue:
        """
        获取或创建指定会话的消息队列
        如果队列已存在则返回现有实例，否则创建新实例
        """
        if session_id not in self._queues:
            # 队列不存在，创建新实例
            self._queues[session_id] = MessageQueue(
                session_id=session_id,
                collect_window_ms=collect_window_ms,
                max_queue_size=max_queue_size
            )
        return self._queues[session_id]

    def get(self, session_id: str) -> Optional[MessageQueue]:
        """
        获取指定会话的消息队列（如果不存在返回 None）
        """
        return self._queues.get(session_id)

    def remove(self, session_id: str) -> bool:
        """
        移除指定会话的消息队列（session 结束时清理）
        返回是否成功移除
        """
        if session_id in self._queues:
            del self._queues[session_id]  # 从字典中删除
            return True
        return False

    def build_message(
        self,
        session_id: str,
        content: str,
        strategy: QueueStrategy = QueueStrategy.FOLLOWUP,
        priority: int = 0,
        metadata: Optional[dict] = None
    ) -> QueuedMessage:
        """
        工厂方法：构建 QueuedMessage 对象
        message_id 使用 uuid4 前 8 位生成
        """
        # 生成唯一消息 ID（uuid4 前 8 位）
        message_id = str(uuid.uuid4())[:8]

        return QueuedMessage(
            message_id=message_id,
            session_id=session_id,
            content=content,
            strategy=strategy,
            priority=priority,
            metadata=metadata or {}  # 默认空字典
        )

    def list_sessions(self) -> list[str]:
        """
        列出所有有队列的 session_id（调试用）
        """
        return list(self._queues.keys())

    def clear_all(self) -> int:
        """
        清空所有队列（重置用）
        返回清空的队列数量
        """
        count = len(self._queues)
        self._queues.clear()  # 清空字典
        return count

    def __repr__(self) -> str:
        """调试信息"""
        return f"QueueManager(sessions={len(self._queues)})"


# 全局单例实例
queue_manager = QueueManager()
