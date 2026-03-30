# agents/auth_profiles.py
# Auth Profiles：多账号管理，支持 --profile 切换
# Step 64 新增

import logging                                   # 日志模块

logger = logging.getLogger(__name__)             # 获取当前模块的 logger


def load_profile(config: dict, profile_name: str = None) -> dict:
    """
    加载指定 profile 的 LLM 配置。

    支持两种配置格式：

    新格式（profiles）：
    {
      "llm": {
        "active_profile": "default",
        "profiles": {
          "default": {"api_key": "...", "model": "..."},
          "backup": {"api_key": "...", "model": "..."}
        }
      }
    }

    旧格式（直接在 llm 下）向后兼容：
    {"llm": {"api_key": "...", "model": "..."}}

    参数：
        config: 完整的配置字典
        profile_name: 要加载的 profile 名称，None 时使用 active_profile

    返回：
        dict: 该 profile 的配置字典

    异常：
        ValueError: profile 不存在时抛出
    """
    llm_config = config.get("llm", {})           # 获取 llm 配置节点

    # 旧格式兼容：没有 profiles 字段，直接返回 llm 配置
    if "profiles" not in llm_config:
        logger.debug("[AuthProfiles] 使用旧格式配置（无 profiles）")
        return llm_config

    # 确定要加载的 profile 名称
    # 优先级：传入参数 > active_profile > "default"
    name = profile_name or llm_config.get("active_profile", "default")
    profiles = llm_config["profiles"]            # 获取所有 profiles

    if name not in profiles:
        # profile 不存在，抛出错误并提示可用的 profiles
        available = list(profiles.keys())
        raise ValueError(
            f"Profile '{name}' 不存在。"
            f"可用 profiles: {available}"
        )

    # 复制 profile 配置（避免修改原配置）
    profile = profiles[name].copy()
    logger.info(f"[AuthProfiles] 使用 profile: {name}")

    return profile


def list_profiles(config: dict) -> list[str]:
    """
    列出所有可用 profile 名称。

    参数：
        config: 完整的配置字典

    返回：
        list[str]: profile 名称列表
    """
    profiles = config.get("llm", {}).get("profiles", {})

    if not profiles:
        # 旧格式，返回默认值
        return ["default"]

    return list(profiles.keys())


def get_keys_for_profile(config: dict, profile_name: str = None) -> list[str]:
    """
    获取指定 profile 下的所有 API Key。

    支持两种配置方式：
    - api_keys: 多 Key 列表（推荐）
    - api_key: 单个 Key（向后兼容）

    参数：
        config: 完整的配置字典
        profile_name: 要加载的 profile 名称

    返回：
        list[str]: API Key 列表

    异常：
        ValueError: 没有配置任何 Key 时抛出
    """
    # 加载 profile 配置
    profile = load_profile(config, profile_name)

    # 优先使用 api_keys 列表（多 Key 格式）
    if "api_keys" in profile:
        keys = profile["api_keys"]
        if isinstance(keys, list) and keys:
            logger.debug(f"[AuthProfiles] 从 api_keys 获取 {len(keys)} 个 Key")
            return keys

    # 回退到单个 api_key（向后兼容）
    single_key = profile.get("api_key", "")
    if single_key:
        logger.debug("[AuthProfiles] 从 api_key 获取单个 Key")
        return [single_key]

    # 没有配置任何 Key，抛出错误
    raise ValueError(f"Profile '{profile_name or 'default'}' 没有配置 api_key 或 api_keys")


def get_active_profile(config: dict) -> str:
    """
    获取当前激活的 profile 名称。

    参数：
        config: 完整的配置字典

    返回：
        str: 激活的 profile 名称，默认返回 "default"
    """
    llm_config = config.get("llm", {})

    # 如果没有 profiles，返回默认值
    if "profiles" not in llm_config:
        return "default"

    return llm_config.get("active_profile", "default")


def set_active_profile(config: dict, profile_name: str) -> dict:
    """
    设置激活的 profile（仅修改配置对象，不写入文件）。

    参数：
        config: 完整的配置字典
        profile_name: 要激活的 profile 名称

    返回：
        dict: 修改后的配置字典

    异常：
        ValueError: profile 不存在时抛出
    """
    llm_config = config.get("llm", {})
    profiles = llm_config.get("profiles", {})

    if profiles and profile_name not in profiles:
        available = list(profiles.keys())
        raise ValueError(
            f"Profile '{profile_name}' 不存在。"
            f"可用 profiles: {available}"
        )

    # 设置 active_profile
    if "llm" not in config:
        config["llm"] = {}
    config["llm"]["active_profile"] = profile_name

    logger.info(f"[AuthProfiles] 已切换到 profile: {profile_name}")

    return config
