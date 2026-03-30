# agents/api_key_rotation.py
# API Key 轮换：维护 KeyPool，429 时自动切换到下一个 Key
# Step 64 新增

import time                                      # 时间模块，用于限速计时
import logging                                   # 日志模块
from enum import Enum                            # 枚举类型
from dataclasses import dataclass, field         # 数据类

logger = logging.getLogger(__name__)             # 获取当前模块的 logger


class KeyStatus(Enum):
    """
    API Key 的状态枚举。

    HEALTHY: 正常可用
    RATE_LIMITED: 被限速（暂时不用，等待恢复）
    FAILED: 永久失效（认证错误，不再使用）
    """
    HEALTHY = "healthy"                          # 正常可用
    RATE_LIMITED = "rate_limited"                # 被限速（暂时不用）
    FAILED = "failed"                            # 永久失效（不再使用）


@dataclass
class KeyEntry:
    """
    单个 API Key 的状态记录。

    使用 dataclass 自动生成 __init__ 等方法，
    简化数据结构的定义。
    """
    key: str                                     # API Key 字符串
    status: KeyStatus = KeyStatus.HEALTHY        # 当前状态，默认健康
    rate_limit_until: float = 0.0                # 限速到期时间（epoch 秒），0 表示无限速
    fail_count: int = 0                          # 连续失败次数，用于统计


class KeyPool:
    """
    API Key 池，支持轮换策略。

    核心功能：
    - 维护多个 API Key 的状态
    - 自动轮换可用 Key
    - 处理限速（429）和认证失败（401）
    - 支持限速后自动恢复

    当前支持策略：
    - round_robin：轮流使用所有 HEALTHY Key（默认）
    """

    def __init__(self, keys: list[str], strategy: str = "round_robin"):
        """
        初始化 KeyPool。

        参数：
            keys: API Key 列表（至少 1 个）
            strategy: 轮换策略，目前仅支持 round_robin

        异常：
            ValueError: keys 为空时抛出
        """
        if not keys:
            raise ValueError("keys 不能为空")     # 必须至少有一个 Key

        # 去重，保持顺序
        # 使用 set 记录已见过的 Key，避免重复
        seen = set()                              # 已见过的 Key 集合
        unique_keys = []                          # 去重后的 Key 列表
        for k in keys:
            if k not in seen:                     # 如果没见过
                seen.add(k)                       # 标记为已见
                unique_keys.append(k)             # 加入列表

        # 为每个 Key 创建 KeyEntry 记录
        self.entries = [KeyEntry(k) for k in unique_keys]
        self.strategy = strategy                  # 保存策略（预留扩展）
        self._round_robin_index = 0               # round-robin 轮换索引

        logger.info(f"[KeyPool] 初始化 {len(self.entries)} 个 API Key，策略: {strategy}")

    def get_next_key(self) -> str | None:
        """
        返回下一个可用的 Key。

        Round-robin 策略：
        - 收集所有 HEALTHY 状态的 Key
        - 按顺序轮流返回

        返回：
            str: 下一个可用的 API Key
            None: 所有 Key 均不可用时返回 None
        """
        now = time.time()                         # 当前时间戳

        # 检查并恢复限速过期的 Key
        # 限速时间已过，自动恢复为 HEALTHY
        for entry in self.entries:
            if entry.status == KeyStatus.RATE_LIMITED and now > entry.rate_limit_until:
                entry.status = KeyStatus.HEALTHY  # 恢复为健康状态
                logger.info(f"[KeyPool] Key {entry.key[:8]}... 限速已解除，恢复 HEALTHY")

        # 收集所有可用 Key（HEALTHY 状态）
        healthy = [e for e in self.entries if e.status == KeyStatus.HEALTHY]

        if not healthy:
            # 没有 Key 可用，记录错误
            logger.error("[KeyPool] 所有 API Key 均不可用！")
            return None

        # Round-robin：轮流选择
        # 使用取模确保索引在范围内
        entry = healthy[self._round_robin_index % len(healthy)]
        self._round_robin_index += 1              # 递增索引，下次选下一个

        return entry.key

    def mark_rate_limited(self, key: str, retry_after_seconds: int = 60):
        """
        标记某个 Key 被限速，N 秒后自动恢复。

        当 API 返回 429（Too Many Requests）时调用。
        Key 会被标记为 RATE_LIMITED，在 retry_after_seconds 秒后自动恢复。

        参数：
            key: 被限速的 API Key
            retry_after_seconds: 限速时长（秒），默认 60 秒
        """
        for entry in self.entries:
            if entry.key == key:
                entry.status = KeyStatus.RATE_LIMITED  # 标记为限速状态
                entry.rate_limit_until = time.time() + retry_after_seconds  # 设置恢复时间
                logger.warning(f"[KeyPool] Key {key[:8]}... 被限速 {retry_after_seconds}s")
                break

    def mark_failed(self, key: str):
        """
        标记某个 Key 永久失效。

        当 API 返回 401（认证错误）时调用。
        Key 会被标记为 FAILED，不再使用，除非手动重置。

        参数：
            key: 失效的 API Key
        """
        for entry in self.entries:
            if entry.key == key:
                entry.status = KeyStatus.FAILED   # 标记为永久失效
                entry.fail_count += 1             # 增加失败计数
                logger.error(f"[KeyPool] Key {key[:8]}... 认证失败，标记为 FAILED")
                break

    def reset_failed(self):
        """
        重置所有 FAILED Key 为 HEALTHY。

        手动恢复接口，用于重置所有因认证失败被禁用的 Key。
        可能在用户更新配置后调用。
        """
        reset_count = 0                           # 重置计数
        for entry in self.entries:
            if entry.status == KeyStatus.FAILED:
                entry.status = KeyStatus.HEALTHY  # 恢复为健康状态
                entry.fail_count = 0              # 清零失败计数
                reset_count += 1

        if reset_count > 0:
            logger.info(f"[KeyPool] {reset_count} 个 FAILED Key 已重置为 HEALTHY")

    def status_summary(self) -> list[dict]:
        """
        返回所有 Key 的状态摘要（Key 脱敏）。

        用于 UI 展示或日志输出，Key 只显示前 8 位和后 4 位。

        返回：
            list[dict]: 每个 Key 的状态信息列表
        """
        now = time.time()                         # 当前时间戳
        result = []                               # 结果列表

        for entry in self.entries:
            # 构建状态信息
            info = {
                "key": f"{entry.key[:8]}...{entry.key[-4:]}",  # 脱敏显示
                "status": entry.status.value,     # 状态字符串
            }

            # 如果是限速状态，显示剩余时间
            if entry.status == KeyStatus.RATE_LIMITED:
                remaining = entry.rate_limit_until - now
                info["rate_limit_remaining_seconds"] = int(max(0, remaining))

            result.append(info)

        return result
