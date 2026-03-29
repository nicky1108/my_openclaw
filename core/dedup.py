"""
dedup.py — 入站消息去重模块

设计目标：
  用 TTL 缓存记录已处理过的消息 key，防止重复响应。
  key = provider:account_id:peer_id:message_id
  采用 lazy eviction 策略，每次 check 时清理过期 key。
  参考 openclaw src/auto-reply/dedup.ts
"""

import time
import logging
from typing import Dict, Tuple

logger = logging.getLogger(__name__)

# 默认 TTL（秒），对应 openclaw 的 20 分钟
DEFAULT_TTL_SECONDS = 20 * 60


class MessageDedup:
    """
    入站消息去重器：TTL 缓存 + lazy eviction。
    线程/协程安全（单进程 asyncio 环境，无需额外锁）。
    """

    def __init__(self, ttl_seconds: int = DEFAULT_TTL_SECONDS):
        # TTL 时间（秒）：超过这个时间的 key 视为过期可重新处理
        self.ttl = ttl_seconds
        # 已处理消息缓存：key → 首次处理时间戳（Unix time）
        self._seen: Dict[str, float] = {}

    def _make_key(self, provider: str, account_id: str, peer_id: str, message_id: str) -> str:
        """
        构造去重 key：4个字段用冒号拼接。
        各字段含义：
          provider   = 渠道名（telegram/dingtalk/cli）
          account_id = Bot 账号 ID（同渠道可能存在多个 Bot）
          peer_id    = 对话对象 ID（用户 ID 或群组 ID）
          message_id = 消息在渠道侧的唯一 ID
        """
        return f"{provider}:{account_id}:{peer_id}:{message_id}"

    def _evict_expired(self):
        """
        清理过期 key（lazy eviction）。
        每次 check 时调用，避免内存无限增长。
        不启动后台定时任务，保持简单。
        """
        now = time.time()
        # 找出所有已过期的 key
        expired = [k for k, ts in self._seen.items() if now - ts > self.ttl]
        for k in expired:
            # 删除过期记录，释放内存
            del self._seen[k]
        if expired:
            logger.debug(f"[Dedup] 清理过期 key {len(expired)} 个，当前缓存 {len(self._seen)} 个")

    def is_duplicate(
        self,
        provider: str,
        account_id: str,
        peer_id: str,
        message_id: str,
    ) -> bool:
        """
        检查消息是否为重复消息。
        如果是第一次见到，记录时间戳并返回 False（不是重复）。
        如果已经见过且未过期，返回 True（是重复，应丢弃）。
        """
        # 顺手清理过期 key，防止内存泄漏
        self._evict_expired()

        key = self._make_key(provider, account_id, peer_id, message_id)
        now = time.time()

        if key in self._seen:
            elapsed = now - self._seen[key]
            if elapsed <= self.ttl:
                # TTL 内再次出现，判定为重复消息
                logger.info(f"[Dedup] 重复消息（{elapsed:.1f}s 前已处理），key={key}")
                return True
            # 已过期，视为新消息（会在下面重新记录）

        # 第一次出现（或已过期后重新出现），记录时间戳
        self._seen[key] = now
        return False

    def stats(self) -> dict:
        """返回当前缓存统计（用于 session_status / 调试）"""
        return {
            "cached_keys": len(self._seen),
            "ttl_seconds": self.ttl,
        }