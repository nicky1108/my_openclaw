"""
agent_registry.py — Agent 注册中心

设计目标：
  提供一个全局单例，供各 Agent 实例注册自己的名称和描述。
  agents_list 工具通过注册中心查询所有可用 Agent。
  参考 openclaw src/tools/agents.ts
"""

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class AgentInfo:
    """Agent 注册信息"""
    name: str              # Agent 唯一名称（spawn_agent 时使用）
    description: str       # Agent 功能描述（供 LLM 决策用）
    status: str = "idle"   # 当前状态：idle（空闲）/ busy（处理中）
    model: str = ""        # 使用的 LLM 模型（可选，供参考）


class AgentRegistry:
    """
    Agent 注册中心（全局单例）。
    提供 register / unregister / list_all / get 四个操作。
    """

    _instance: Optional["AgentRegistry"] = None  # 类变量：单例实例

    def __init__(self):
        # 注册表：agent_name → AgentInfo
        self._registry: Dict[str, AgentInfo] = {}

    @classmethod
    def get_instance(cls) -> "AgentRegistry":
        """获取全局单例（懒加载，首次调用时创建）"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def register(self, name: str, description: str, model: str = "") -> None:
        """
        注册一个 Agent。
        如果同名 Agent 已注册，更新描述（允许热更新）。

        参数：
            name: Agent 唯一名称（spawn_agent 时使用此名称）
            description: Agent 功能描述（帮助 LLM 决策何时使用此 Agent）
            model: 使用的 LLM 模型（可选，供参考）
        """
        self._registry[name] = AgentInfo(
            name=name,
            description=description,
            model=model,
            status="idle",  # 注册时默认空闲
        )
        logger.info(f"[AgentRegistry] 注册 Agent: name={name}")

    def unregister(self, name: str) -> None:
        """
        注销一个 Agent（Agent 退出时调用）。

        参数：
            name: 要注销的 Agent 名称
        """
        if name in self._registry:
            del self._registry[name]
            logger.info(f"[AgentRegistry] 注销 Agent: name={name}")

    def set_status(self, name: str, status: str) -> None:
        """
        更新 Agent 状态（idle / busy）。
        spawn_agent 时设为 busy，完成后设回 idle。

        参数：
            name: Agent 名称
            status: 新状态（"idle" 或 "busy"）
        """
        if name in self._registry:
            # 更新状态（spawn_agent 时设为 busy，完成后设回 idle）
            self._registry[name].status = status

    def get(self, name: str) -> Optional[AgentInfo]:
        """
        根据名称查询单个 Agent 信息。

        参数：
            name: Agent 名称

        返回：
            AgentInfo 或 None（不存在时）
        """
        return self._registry.get(name)

    def list_all(self) -> List[AgentInfo]:
        """
        返回所有已注册的 Agent 列表。

        返回：
            AgentInfo 列表
        """
        return list(self._registry.values())
