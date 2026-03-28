# core/model_config.py
# 模型链配置读取和校验模块

import os
import json
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class ProviderConfig:
    """单个 LLM provider 的配置"""
    provider: str        # 目前支持 "openai"（含兼容格式的服务）
    model: str           # 模型名，如 "gpt-4o"
    api_key_env: str     # 从哪个环境变量读取 API Key
    base_url: str | None = None  # None = 使用 provider 默认地址

    def get_api_key(self) -> str:
        """从环境变量读取 API Key"""
        key = os.environ.get(self.api_key_env, "")
        if not key:
            logger.warning(f"环境变量 {self.api_key_env} 未设置或为空")
        return key


@dataclass
class LLMChainConfig:
    """完整的模型链配置（主模型 + 备用列表）"""
    primary: ProviderConfig
    fallbacks: list[ProviderConfig] = field(default_factory=list)
    max_retries_per_provider: int = 2
    retry_delay_seconds: float = 1.0

    def all_providers(self) -> list[ProviderConfig]:
        """返回所有 provider，主模型在前"""
        return [self.primary] + self.fallbacks


def load_llm_config(config_path: str = "config.json") -> LLMChainConfig:
    """
    从 config.json 读取 LLM 模型链配置。
    如果 config.json 里没有 llm 字段，返回默认配置（从环境变量读）。
    """
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        logger.warning(f"config.json 不存在，使用默认 LLM 配置")
        return _default_config()
    except json.JSONDecodeError as e:
        logger.error(f"config.json 格式错误：{e}，使用默认配置")
        return _default_config()

    if "llm" not in cfg:
        logger.info("config.json 中无 llm 字段，使用默认配置")
        return _default_config()

    llm_cfg = cfg["llm"]

    # 解析主模型
    primary = ProviderConfig(**llm_cfg["primary"])

    # 解析备用模型列表
    fallbacks = [ProviderConfig(**fb) for fb in llm_cfg.get("fallbacks", [])]

    return LLMChainConfig(
        primary=primary,
        fallbacks=fallbacks,
        max_retries_per_provider=llm_cfg.get("max_retries_per_provider", 2),
        retry_delay_seconds=llm_cfg.get("retry_delay_seconds", 1.0),
    )


def _default_config() -> LLMChainConfig:
    """默认配置：从 OPENAI_API_KEY 环境变量读取，用 gpt-4o"""
    return LLMChainConfig(
        primary=ProviderConfig(
            provider="openai",
            model="gpt-4o",
            api_key_env="OPENAI_API_KEY",
        )
    )
