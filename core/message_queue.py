"""
消息队列核心模块 - Upgrade 23
实现消息队列的基础数据结构和操作逻辑
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Optional


class QueueStrategy(Enum):
    """消息队列策略枚举"""
    STEER = "steer"       # 转向策略：覆盖当前 steer 消息
    FOLLOWUP = "followup" # 跟进策略：按优先级入队
    COLLECT = "collect"   # 收集策略：合并防抖缓冲
    INTERRUPT = "interrupt"  # 中断策略：高优先级中断当前任务


@dataclass
class QueuedMessage:
    """队列消息数据结构"""
    message_id: str                          # 消息唯一标识（uuid4 前 8 位）
    session_id: str                          # 所属会话 ID
    content: str                             # 消息内容
    strategy: QueueStrategy                  # 入队策略
    priority: int = 0                        # 优先级（INTERRUPT 会设为 999）
    arrived_at: datetime = field(default_factory=datetime.now)  # 到达时间
    metadata: dict = field(default_factory=dict)  # 附加元数据（渠道、用户 ID 等）


class MessageQueue:
    """
    会话级消息队列（每个 Session 对应一个实例）
    支持 steer/followup/collect/interrupt 四种策略的消息管理
    """

    def __init__(
        self,
        session_id: str,
        collect_window_ms: int = 2000,
        max_queue_size: int = 20
    ):
        # 会话标识
        self.session_id = session_id
        # collect 策略的防抖窗口（毫秒）
        self.collect_window_ms = collect_window_ms
        # followup 队列最大容量
        self.max_queue_size = max_queue_size

        # followup 队列：按优先级排序的消息列表
        self._queue: list[QueuedMessage] = []
        # steer 消息：同一时刻最多保留 1 条（最新转向意图）
        self._steer_message: Optional[QueuedMessage] = None
        # collect 缓冲：防抖窗口内收集的多条消息
        self._collect_buffer: list[str] = []
        # 并发锁：保护队列操作的原子性
        self._lock = asyncio.Lock()

    async def enqueue(self, message: QueuedMessage) -> str:
        """
        消息入队：根据策略分发到不同存储位置
        返回入队结果描述字符串（用于日志记录）
        """
        async with self._lock:  # 获取锁保证线程安全
            if message.strategy == QueueStrategy.STEER:
                # STEER 策略：覆盖旧的 steer 消息（只保留最新转向意图）
                old_id = self._steer_message.message_id if self._steer_message else None
                self._steer_message = message
                if old_id:
                    return f"消息 {message.message_id} 已覆盖旧 steer 消息 {old_id}"
                return f"消息 {message.message_id} 已入 steer 缓冲"

            elif message.strategy == QueueStrategy.FOLLOWUP:
                # FOLLOWUP 策略：按 priority 排序入队
                # 使用二分查找找到合适的插入位置（保持队列有序）
                insert_idx = 0
                for idx, msg in enumerate(self._queue):
                    if message.priority > msg.priority:
                        insert_idx = idx
                        break
                    insert_idx = idx + 1

                # 检查队列是否已满
                if len(self._queue) >= self.max_queue_size:
                    # 队列已满，丢弃优先级最低的消息（队尾）
                    if insert_idx < len(self._queue):
                        dropped = self._queue.pop()  # 移除最低优先级的
                        self._queue.insert(insert_idx, message)
                        return f"消息 {message.message_id} 已入队（优先级 {message.priority}），丢弃最低优先级消息 {dropped.message_id}"
                    else:
                        # 新消息优先级最低，直接丢弃
                        return f"消息 {message.message_id} 因队列已满且优先级最低被丢弃"
                else:
                    # 队列未满，正常插入
                    self._queue.insert(insert_idx, message)
                    return f"消息 {message.message_id} 已入队（优先级 {message.priority}），当前队列长度 {len(self._queue)}"

            elif message.strategy == QueueStrategy.COLLECT:
                # COLLECT 策略：追加到缓冲，等待防抖窗口结束
                self._collect_buffer.append(message.content)
                return f"消息 {message.message_id} 已加入 collect 缓冲（当前 {len(self._collect_buffer)} 条）"

            elif message.strategy == QueueStrategy.INTERRUPT:
                # INTERRUPT 策略：设为最高优先级并覆盖 steer
                message.priority = 999  # 设置最高优先级
                old_id = self._steer_message.message_id if self._steer_message else None
                self._steer_message = message
                if old_id:
                    return f"中断消息 {message.message_id} 已覆盖旧 steer 消息 {old_id}"
                return f"中断消息 {message.message_id} 已入 steer 缓冲"

            else:
                return f"未知策略 {message.strategy}，消息 {message.message_id} 未入队"

    def peek_steer(self) -> Optional[QueuedMessage]:
        """
        查看当前 steer 消息（不消费）
        用于 agent 每次工具调用前检查是否有转向请求
        """
        return self._steer_message

    def consume_steer(self) -> Optional[QueuedMessage]:
        """
        消费 steer 消息：取出并清空
        用于 agent 确认转向后清除 steer 状态
        """
        msg = self._steer_message
        self._steer_message = None  # 清空 steer 消息
        return msg

    def dequeue_next(self) -> Optional[QueuedMessage]:
        """
        从 followup 队列取下一条消息（按优先级）
        返回优先级最高的消息（队首），队列为空返回 None
        """
        if self._queue:
            return self._queue.pop(0)  # 取出队首（最高优先级）
        return None

    def flush_collect_buffer(self) -> Optional[str]:
        """
        合并 collect buffer 里的所有消息
        清空 buffer，返回拼接后的文本（多条用换行分隔）
        """
        if not self._collect_buffer:
            return None
        # 用换行符合并多条消息
        merged = "\n".join(self._collect_buffer)
        self._collect_buffer.clear()  # 清空缓冲
        return merged

    @property
    def has_pending(self) -> bool:
        """
        是否有待处理消息
        steer 或 followup 队列非空时返回 True
        """
        return self._steer_message is not None or len(self._queue) > 0

    def queue_size(self) -> int:
        """
        返回 followup 队列当前长度
        """
        return len(self._queue)

    def get_collect_buffer_size(self) -> int:
        """
        返回 collect 缓冲当前消息数
        """
        return len(self._collect_buffer)

    def __repr__(self) -> str:
        """调试信息"""
        return (
            f"MessageQueue(session={self.session_id}, "
            f"steer={'有' if self._steer_message else '无'}, "
            f"followup={len(self._queue)}, "
            f"collect={len(self._collect_buffer)})"
        )
