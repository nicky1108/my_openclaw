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
        self._channel_prompt: str = ""     # 该渠道专属的 System Prompt 片段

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

    def set_channel_prompt(self, prompt: str) -> None:
        """设置该渠道专属的 System Prompt 补充说明（注入 Agent 上下文用）。"""
        self._channel_prompt = prompt      # 保存渠道专属提示词

    def get_channel_prompt(self) -> str:
        """获取渠道专属 System Prompt 片段（空字符串表示没有特殊说明）。"""
        return self._channel_prompt        # 返回已设置的提示词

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
        max_retries: int = 5,
        base_delay: float = 2.0,
    ) -> None:
        """
        带自动重连的启动方法。
        使用指数退避（2s, 4s, 8s, 16s, 32s），避免频繁重连轰炸服务器。
        超过 max_retries 次后进入 ERROR 状态，停止重试（需要人工干预）。
        """
        retries = 0                        # 已重试次数计数器
        while retries <= max_retries:      # 重试次数不超过上限
            try:
                await self.start(on_message)  # 尝试启动（阻塞直到连接断开）
                retries = 0                # 连接成功过后断开，重置重试计数
            except Exception as e:
                retries += 1               # 连接失败，重试计数 +1
                if retries > max_retries:  # 超过最大重试次数
                    self.set_state(AdapterState.ERROR)  # 进入 ERROR 状态
                    logger.error(
                        f"[{self.__class__.__name__}] 重连失败 {retries} 次，进入 ERROR 状态：{e}"
                    )
                    return                 # 放弃重试，返回
                delay = base_delay * (2 ** (retries - 1))  # 指数退避：2, 4, 8, 16, 32 秒
                self.set_state(AdapterState.RECONNECTING)  # 更新状态为重连中
                logger.warning(
                    f"[{self.__class__.__name__}] 连接断开，{delay:.0f}s 后第 {retries} 次重连..."
                )
                await asyncio.sleep(delay)  # 等待退避时间后重试
