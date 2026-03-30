# core/model_config.py
# 模型链配置读取和校验模块
# Step 64 新增：支持多 API Key 轮换 + Auth Profiles

import os
import json
import logging
from dataclasses import dataclass, field                  # dataclass 用于配置类定义

logger = logging.getLogger(__name__)


@dataclass
class ProviderConfig:
    """
    单个 LLM provider 的配置。

    Step 64 新增：
    - api_keys_env: 支持多个环境变量名（Key 轮换）
    - api_keys: 直接指定 Key 列表（优先级高于 api_keys_env）
    """
    provider: str        # provider 类型，目前支持 "openai"（含兼容格式的服务）
    model: str           # 模型名，如 "gpt-4o"、"claude-3-opus"
    api_key_env: str     # 单个环境变量名（向后兼容）
    base_url: str | None = None  # API base URL，None = 使用 provider 默认地址

    # Step 64 新增：多 Key 支持
    api_keys_env: list[str] = field(default_factory=list)  # 多个环境变量名（Key 轮换）
    api_keys: list[str] = field(default_factory=list)      # 直接指定 Key 列表（最高优先级）

    def get_api_keys(self) -> list[str]:
        """
        获取所有可用的 API Key 列表。

        优先级：
        1. api_keys（直接指定的 Key 列表）
        2. api_keys_env（多个环境变量名）
        3. api_key_env（单个环境变量名，向后兼容）

        返回：
            list[str]: API Key 列表，至少包含一个元素（可能为空字符串）
        """
        # 优先级 1：直接指定的 Key 列表
        if self.api_keys:
            return self.api_keys

        # 优先级 2：多个环境变量名
        if self.api_keys_env:
            keys = []
            for env_name in self.api_keys_env:
                key = os.environ.get(env_name, "")
                if key:
                    keys.append(key)
            if keys:
                return keys

        # 优先级 3：单个环境变量名（向后兼容）
        single_key = os.environ.get(self.api_key_env, "")
        if single_key:
            return [single_key]

        # 没有找到任何 Key
        logger.warning(f"Provider {self.provider}/{self.model} 未配置有效的 API Key")
        return [""]  # 返回空字符串列表，避免后续代码崩溃

    def get_api_key(self) -> str:
        """
        获取单个 API Key（向后兼容方法）。

        返回第一个可用的 Key，用于不需要轮换的场景。
        """
        keys = self.get_api_keys()
        return keys[0] if keys else ""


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


def load_llm_config(config_path: str = "config.json", profile_name: str = None) -> LLMChainConfig:
    """
    从 config.json 读取 LLM 模型链配置。

    如果 config.json 里没有 llm 字段，返回默认配置（从环境变量读）。
    Step 64 新增：支持 profiles 切换。

    参数：
        config_path: 配置文件路径
        profile_name: 指定的 profile 名称（可选，优先级最高）
    """
    import os  # 用于读取环境变量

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

    # Step 64：支持 profiles 切换
    # 优先级：参数 > 环境变量 > active_profile > 旧格式
    if "profiles" in llm_cfg:
        # 新格式：有 profiles 字段
        name = profile_name  # 参数指定的 profile
        if not name:
            name = os.environ.get("OPENCLAW_PROFILE")  # 环境变量指定的 profile
        if not name:
            name = llm_cfg.get("active_profile", "default")  # 配置中的 active_profile

        profiles = llm_cfg["profiles"]
        if name in profiles:
            # 用 profile 配置覆盖 primary
            profile_cfg = profiles[name]
            logger.info(f"[model_config] 使用 profile: {name}")

            # 构建完整的 llm_cfg（profile 配置 + 全局 fallbacks）
            primary_cfg = {
                "provider": profile_cfg.get("provider", llm_cfg.get("provider", "openai")),
                "model": profile_cfg.get("model", "gpt-4o"),
                "api_key_env": profile_cfg.get("api_key_env", "OPENAI_API_KEY"),
                "base_url": profile_cfg.get("base_url"),
                "api_keys_env": profile_cfg.get("api_keys_env", []),
                "api_keys": profile_cfg.get("api_keys", []),
            }
        else:
            available = list(profiles.keys())
            logger.warning(f"Profile '{name}' 不存在，可用: {available}，使用 default")
            name = "default"
            if name in profiles:
                profile_cfg = profiles[name]
                primary_cfg = {
                    "provider": profile_cfg.get("provider", llm_cfg.get("provider", "openai")),
                    "model": profile_cfg.get("model", "gpt-4o"),
                    "api_key_env": profile_cfg.get("api_key_env", "OPENAI_API_KEY"),
                    "base_url": profile_cfg.get("base_url"),
                    "api_keys_env": profile_cfg.get("api_keys_env", []),
                    "api_keys": profile_cfg.get("api_keys", []),
                }
            else:
                # profiles 存在但没有 default，使用旧格式
                primary_cfg = llm_cfg.get("primary", {})
    else:
        # 旧格式：没有 profiles，直接使用 primary
        primary_cfg = llm_cfg.get("primary", {})

    # 解析主模型配置
    primary = _parse_provider_config(primary_cfg)

    # 解析备用模型列表（fallbacks 在 profiles 外部，所有 profile 共享）
    fallbacks = [_parse_provider_config(fb) for fb in llm_cfg.get("fallbacks", [])]

    return LLMChainConfig(
        primary=primary,
        fallbacks=fallbacks,
        max_retries_per_provider=llm_cfg.get("max_retries_per_provider", 2),
        retry_delay_seconds=llm_cfg.get("retry_delay_seconds", 1.0),
    )


def _parse_provider_config(cfg: dict) -> ProviderConfig:
    """
    解析单个 provider 配置。

    Step 64 新增：支持 api_keys_env / api_keys 字段。
    """
    return ProviderConfig(
        provider=cfg.get("provider", "openai"),
        model=cfg.get("model", "gpt-4o"),
        api_key_env=cfg.get("api_key_env", "OPENAI_API_KEY"),
        base_url=cfg.get("base_url"),
        api_keys_env=cfg.get("api_keys_env", []),  # Step 64：多环境变量名
        api_keys=cfg.get("api_keys", []),          # Step 64：直接 Key 列表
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
