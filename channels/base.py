"""
channels/base.py -- ChannelAdapter 抽象基类（Upgrade 08 #26）
新增：AdapterState 状态机枚举 + set_state() / get_state() 方法
      start_with_retry() 带指数退避的自动重连方法
"""

import asyncio                             # 异步等待（sleep）用于重连退避
import logging                             # 日志输出（状态变化、重连信息）
from abc import ABC, abstractmethod        # ABC：抽象基类；abstractmethod：强制子类实现
from enum import Enum                      # 枚举类型，定义有限的状态集合
from typing import Callable, Optional      # 类型提示：Callable 表示可调用对象，Optional 表示可选

from channels.types import IncomingMessage, OutgoingMessage  # 统一消息格式（入站/出站）

logger = logging.getLogger(__name__)       # 当前模块的 logger，日志带模块名方便定位


class AdapterState(Enum):
    """
    渠道适配器状态机。
    状态转移：DISCONNECTED -> CONNECTING -> CONNECTED -> RECONNECTING -> CONNECTED / DISCONNECTED
    清晰的状态有三个好处：
      1. /admin/channels 接口可以展示每个渠道的真实连接状态
      2. RECONNECTING 状态下可以实现自动重连逻辑
      3. 调试时日志更清晰（而不是全都是 "连接中"）
    """
    DISCONNECTED = "disconnected"          # 已断开（初始状态，或主动停止后）
    CONNECTING = "connecting"              # 连接中（已发起连接请求，尚未收到确认）
    CONNECTED = "connected"                # 已连接（正常工作状态）
    RECONNECTING = "reconnecting"          # 重连中（断线后自动重连）
    ERROR = "error"                        # 错误状态（连接失败，需要人工干预）


class ChannelAdapter(ABC):
    """
    渠道适配器抽象基类（Upgrade 08 升级版）。
    所有渠道（Terminal、DingTalk、未来的 Telegram 等）都继承此类。
    """

    CHANNEL_TYPE: str = ""                 # 子类必须设置，用于 ChannelRegistry 查找

    def __init__(self):
        """初始化适配器的通用状态。"""
        self._state: AdapterState = AdapterState.DISCONNECTED  # 初始为断开状态
        self._on_message: Optional[Callable] = None            # 收到消息后的回调（由 Gateway 提供）
        self._channel_prompt: str = ""                         # 该渠道专属的 System Prompt 片段
        self._reconnect_count: int = 0                         # 累计重连次数（只增不减，供监控用）
        # ── Step 62：群聊相关配置 ────────────────────────────────────────────────
        self._is_group_chat: bool = False                      # 是否为群聊渠道
        self._require_mention: bool = False                    # 群聊是否需要 @机器人 才响应
        self._bot_name: str = "助手"                            # 机器人在群里的名字

    # -- 状态机接口 ---------------------------------------------------------------

    def set_state(self, state: AdapterState) -> None:
        """更新连接状态，同时打印日志（状态变化一目了然）。"""
        old = self._state                  # 记住旧状态，打日志用
        self._state = state                # 更新为新状态
        if old != state:                   # 只在状态真正变化时打印（避免刷屏）
            logger.info(f"[{self.__class__.__name__}] 状态变化：{old.value} -> {state.value}")

    def get_state(self) -> AdapterState:
        """获取当前连接状态（供 /admin/channels 接口读取）。"""
        return self._state                 # 直接返回当前状态枚举值

    def get_reconnect_count(self) -> int:
        """
        获取累计重连次数。
        不随连接成功重置，方便运维通过监控接口判断「这个渠道历史上有没有频繁断线」。
        """
        return self._reconnect_count

    def set_channel_prompt(self, prompt: str) -> None:
        """设置该渠道专属的 System Prompt 补充说明（注入 Agent 上下文用）。"""
        self._channel_prompt = prompt      # 保存渠道专属提示词

    def get_channel_prompt(self) -> str:
        """获取渠道专属 System Prompt 片段（空字符串表示没有特殊说明）。"""
        return self._channel_prompt        # 返回已设置的提示词

    # -- Step 62：群聊相关接口 ─────────────────────────────────────────────────────

    def set_group_chat_config(
        self,
        is_group_chat: bool = False,
        require_mention: bool = False,
        bot_name: str = "助手"
    ) -> None:
        """
        设置群聊相关配置。
        
        参数：
            is_group_chat: 是否为群聊渠道
            require_mention: 群聊是否需要 @机器人 才响应
            bot_name: 机器人在群里的名字（用于 @ 检测）
        """
        self._is_group_chat = is_group_chat      # 保存群聊标记
        self._require_mention = require_mention  # 保存 @ 检测要求
        self._bot_name = bot_name                # 保存机器人名字

    def is_group_chat(self) -> bool:
        """获取是否为群聊渠道。"""
        return self._is_group_chat               # 返回群聊标记

    def require_mention(self) -> bool:
        """获取群聊是否需要 @机器人 才响应。"""
        return self._require_mention             # 返回 @ 检测要求

    def get_bot_name(self) -> str:
        """获取机器人在群里的名字。"""
        return self._bot_name                    # 返回机器人名字

    # -- 抽象接口（子类必须实现）---------------------------------------------------

    @classmethod
    @abstractmethod
    def from_config(cls, config) -> "ChannelAdapter":
        """从 ChannelConfig 构造 Adapter 实例（工厂方法，ChannelRegistry 调用此方法）。"""
        ...                                # 子类实现：从 config.params 取参数并创建实例

    @abstractmethod
    async def start(self, on_message: Callable) -> None:
        """启动渠道连接，收到消息后调用 on_message(IncomingMessage)。"""
        ...                                # 子类实现：建立连接并注册消息回调

    @abstractmethod
    async def stop(self) -> None:
        """停止渠道连接，释放资源。"""
        ...                                # 子类实现：断开连接、清理资源

    @abstractmethod
    async def send(self, message: OutgoingMessage) -> None:
        """向该渠道的用户发送消息。"""
        ...                                # 子类实现：调用渠道 API 发送消息

    # -- 自动重连（可选覆盖）------------------------------------------------------

    async def start_with_retry(
        self,
        on_message: Callable,
        max_retries: int = 10,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
    ) -> None:
        """
        带自动重连的启动方法（Upgrade 15 补全版）。

        退避策略：指数退避 + 上限 cap
          第 1 次断线等 1s 重连，第 2 次等 2s，第 3 次等 4s ... 最长等 60s。
          cap 到 60s 的原因：不 cap 的话第 10 次要等 512s（8分钟），太长了。

        成功重连后 retries 重置为 0（下次断线重新从 1s 开始退避）。
        reconnect_count 不重置（累计记录，供监控接口展示）。

        超过 max_retries 次失败后进入 ERROR 状态，停止重试——
        原因：如果是配置错误，无限重连只会刷日志；人工修复后再调 /admin/channels/{id}/restart。
        """
        retries = 0                                          # 当前连续失败次数（连接成功后重置）
        import time

        while True:
            try:
                connect_start = time.time()                  # 记录连接开始时间，用于计算本次运行时长
                await self.start(on_message)                 # 阻塞运行，直到连接断开

                # 走到这里说明 start() 正常退出（不是异常），通常是主动 stop() 触发
                # 正常退出不需要重连，直接返回
                logger.info(f"[{self.__class__.__name__}] 连接正常退出，不触发重连")
                return

            except Exception as e:
                retries += 1                                 # 失败次数 +1
                self._reconnect_count += 1                   # 累计重连次数 +1（不重置）

                if retries > max_retries:
                    # 超过最大重试次数，进入 ERROR 状态，停止重试
                    self.set_state(AdapterState.ERROR)
                    logger.error(
                        f"[{self.__class__.__name__}] 重连失败 {retries - 1} 次，已进入 ERROR 状态，停止重试。"
                        f"请检查配置后调用 /admin/channels 接口手动重启。错误：{e}"
                    )
                    return

                # 计算退避延迟：base_delay * 2^(retries-1)，上限 max_delay（默认 60s）
                delay = min(base_delay * (2 ** (retries - 1)), max_delay)

                self.set_state(AdapterState.RECONNECTING)    # 进入重连中状态
                logger.warning(
                    f"[{self.__class__.__name__}] 连接断开（第 {retries} 次），"
                    f"{delay:.0f}s 后重连... 错误：{e}"
                )
                await asyncio.sleep(delay)                   # 等待退避时间

                self.set_state(AdapterState.CONNECTING)      # 进入连接中状态（即将发起重连）
                logger.info(
                    f"[{self.__class__.__name__}] 开始第 {retries} 次重连 "
                    f"（累计重连 {self._reconnect_count} 次）"
                )
                retries = 0                                  # 重连成功视为一次新开始，重置连续失败计数
                # 注意：retries 在 loop 顶部 start() 成功后自然继续，无需在这里改
