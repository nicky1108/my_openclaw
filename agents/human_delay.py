# agents/human_delay.py
# Human Delay：发送回复前的模拟打字延迟
# Step 66 新增：让 AI 回复看起来更自然（不是瞬间回复）

import asyncio                                   # 异步等待延迟
import logging                                   # 日志模块
from dataclasses import dataclass                # 数据类装饰器

logger = logging.getLogger(__name__)             # 获取当前模块的 logger


@dataclass
class HumanDelayConfig:
    """
    Human Delay 配置。

    控制 AI 回复前的模拟打字延迟行为。
    延迟时间根据回复文本长度动态计算。
    """
    enabled: bool = True                         # 是否启用延迟
    chars_per_second: float = 50.0               # 每秒打字字符数（默认 50 字/秒）
    min_delay_ms: int = 300                      # 最短延迟（毫秒），避免太快
    max_delay_ms: int = 5000                     # 最长延迟（毫秒），避免等太久

    @classmethod
    def from_config(cls, config: dict) -> "HumanDelayConfig":
        """
        从 config.json 读取配置。

        参数：
            config: 完整的配置字典

        返回：
            HumanDelayConfig 实例
        """
        hd = config.get("human_delay", {})       # 获取 human_delay 配置块
        return cls(
            enabled=hd.get("enabled", True),     # 默认启用
            chars_per_second=hd.get("chars_per_second", 50.0),  # 默认 50 字/秒
            min_delay_ms=hd.get("min_delay_ms", 300),          # 默认最短 300ms
            max_delay_ms=hd.get("max_delay_ms", 5000),        # 默认最长 5 秒
        )


def calculate_delay(response_text: str, cfg: HumanDelayConfig) -> float:
    """
    根据回复文本长度计算延迟时间（秒）。

    公式：
    - 延迟 = 字符数 / 打字速度（chars_per_second）
    - 截断到 [min_delay_ms, max_delay_ms] 范围内

    参数：
        response_text: 要发送的回复文本
        cfg: HumanDelayConfig 配置实例

    返回：
        float: 延迟时间（秒），0.0 表示不延迟
    """
    # 未启用或空文本时不延迟
    if not cfg.enabled or not response_text:
        return 0.0

    # 根据字符数和打字速度计算原始延迟（秒）
    raw_delay = len(response_text) / cfg.chars_per_second

    # 应用最短延迟（转换为秒）
    delay = max(cfg.min_delay_ms / 1000.0, raw_delay)

    # 应用最长延迟（转换为秒）
    delay = min(cfg.max_delay_ms / 1000.0, delay)

    return delay


async def apply_delay(response_text: str, cfg: HumanDelayConfig, send_typing=None):
    """
    等待计算好的延迟时间。

    如果提供了 send_typing 函数，延迟期间持续发送 typing 状态（每 3 秒一次），
    让用户在等待时看到"正在输入..."的提示。

    参数：
        response_text: 要发送的回复文本
        cfg: HumanDelayConfig 配置实例
        send_typing: 可选的异步函数，调用后发送 typing 状态
    """
    # 计算延迟时间
    delay = calculate_delay(response_text, cfg)
    if delay <= 0:
        return                                   # 无需延迟，直接返回

    logger.debug(f"[HumanDelay] 延迟 {delay:.1f}s（{len(response_text)} 字符）")

    if send_typing is None:
        # 没有 typing 函数，直接等待
        await asyncio.sleep(delay)
        return

    # 发送 typing 状态，每 3 秒 keepalive
    # 这样用户在等待时能看到"正在输入..."的提示
    elapsed = 0.0                                # 已等待时间
    while elapsed < delay:
        try:
            await send_typing()                  # 发送 typing 状态
        except Exception:
            pass                                 # typing 失败不影响主流程

        # 计算本次睡眠时间（最多 3 秒，或剩余时间）
        sleep_time = min(3.0, delay - elapsed)
        await asyncio.sleep(sleep_time)          # 等待
        elapsed += sleep_time                    # 累计已等待时间
