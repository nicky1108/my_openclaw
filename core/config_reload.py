"""
core/config_reload.py - LLM 配置热重载管理器

当 WebUI 切换主模型时，通过 reload() 方法重新创建 LLMClient 并替换 Agent 上的引用，
使新配置立即生效，无需重启服务。
"""

import logging

logger = logging.getLogger(__name__)


class ConfigReloadManager:
    """
    配置热重载管理器。

    持有 Agent 实例的引用，reload() 时重新创建 LLMClient 并替换。
    """

    def __init__(self):
        self._agent = None

    def set_agent(self, agent):
        """在 server.py 启动时调用，注册 Agent 实例"""
        self._agent = agent

    async def reload(self):
        """
        重新加载 LLM 配置：从 config.json 创建新的 LLMClient，替换 Agent 上的旧实例。
        """
        if self._agent is None:
            logger.warning("[ConfigReload] Agent 未注册，跳过重载")
            return

        from core.config_loader import invalidate_cache
        from core.llm_client import LLMClient

        try:
            # 清除 config_loader 的单例缓存，确保 LLMClient 读到最新的 config.json
            invalidate_cache()

            new_client = LLMClient()
            self._agent.llm_client = new_client
            logger.info(
                f"[ConfigReload] LLM 配置热重载成功，"
                f"当前主模型: {new_client.model}"
            )
        except Exception as e:
            logger.error(f"[ConfigReload] 热重载失败: {e}")
            raise


# 单例，供 server.py 和 set_primary API 共用
config_reload_manager = ConfigReloadManager()
