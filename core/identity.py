"""
identity.py — Agent 身份系统

实现 4 层优先级的 ackReaction 和 responsePrefix 解析。
参考 openclaw src/agents/identity.ts
"""

import logging  # 引入标准日志模块，用于记录调试和警告信息
from typing import Optional  # 用于类型注解中的可选类型

logger = logging.getLogger(__name__)  # 创建当前模块专属的 logger，便于日志过滤

DEFAULT_ACK_REACTION = "👀"  # 兜底 ack 表情：在配置完全缺失时保证一定有值


def resolve_ack_reaction(
    config: dict,
    channel: Optional[str] = None,
    account_id: Optional[str] = None,
) -> str:
    """
    按 4 层优先级解析 ackReaction（收到消息时的"已读表情"）。

    优先级（高→低）：
      L1: channels.<channel>.accounts.<account_id>.ack_reaction
      L2: channels.<channel>.ack_reaction
      L3: messages.ack_reaction
      L4: identity.emoji（兜底）
    """
    # L1：渠道账号级——最高优先级，针对特定账号的个性化配置
    # 只有同时提供 channel 和 account_id 才能查到账号级配置
    if channel and account_id:
        accounts = _get_channel_accounts(config, channel)  # 获取该渠道的 accounts 字典
        account_reaction = accounts.get(account_id, {}).get("ack_reaction")  # 查账号级 ack_reaction
        if account_reaction is not None:  # 找到则直接返回，不再向下查找
            return account_reaction.strip()  # strip() 去除意外的首尾空白

    # L2：渠道级——针对整个渠道（如钉钉）的配置，无需区分账号
    if channel:
        channel_cfg = _get_channel_config(config, channel)  # 获取渠道级配置字典
        channel_reaction = channel_cfg.get("ack_reaction") if channel_cfg else None  # 查渠道级 ack_reaction
        if channel_reaction is not None:  # 找到则返回，继续降级
            return channel_reaction.strip()

    # L3：全局消息配置——适用于所有渠道的统一默认值
    global_reaction = config.get("messages", {}).get("ack_reaction")  # 读取顶层 messages.ack_reaction
    if global_reaction is not None:  # 找到则返回
        return global_reaction.strip()

    # L4：identity.emoji 兜底——最后防线，确保始终返回有效 emoji
    emoji = config.get("identity", {}).get("emoji", "").strip()  # 读取 identity.emoji 字段
    return emoji or DEFAULT_ACK_REACTION  # 若 identity.emoji 也为空，使用硬编码默认值


def resolve_identity_name(config: dict) -> Optional[str]:
    """
    返回 agent 的名字（不带括号），如 'Zillent'。
    未配置时返回 None，调用方可据此决定是否显示名字。
    """
    return config.get("identity", {}).get("name", "").strip() or None  # 空字符串视为未配置，返回 None


def resolve_identity_name_prefix(config: dict) -> Optional[str]:
    """
    返回带方括号的名字前缀，如 '[Zillent]'。
    如果没有配置名字，返回 None（不加前缀），避免出现空括号 '[]'。
    """
    name = resolve_identity_name(config)  # 先拿到名字
    return f"[{name}]" if name else None  # 有名字才包裹方括号，否则返回 None


def resolve_response_prefix(
    config: dict,
    channel: Optional[str] = None,
    account_id: Optional[str] = None,
) -> Optional[str]:
    """
    按 4 层优先级解析回复前缀（responsePrefix）。

    "auto" 会被展开为 [identity.name]（如 [Zillent]），
    "" 或 None 表示不加前缀，
    其他字符串直接使用。
    """
    # L1：渠道账号级——同时有 channel 和 account_id 才查账号级
    if channel and account_id:
        accounts = _get_channel_accounts(config, channel)  # 获取该渠道的 accounts 字典
        account_prefix = accounts.get(account_id, {}).get("response_prefix")  # 查账号级前缀配置
        if account_prefix is not None:  # None 表示该账号未配置，需要继续降级
            return _expand_auto_prefix(account_prefix, config)  # "auto" 展开为名字前缀

    # L2：渠道级——针对整个渠道的统一前缀配置
    if channel:
        channel_cfg = _get_channel_config(config, channel)  # 获取渠道配置字典
        channel_prefix = channel_cfg.get("response_prefix") if channel_cfg else None  # 查渠道级前缀
        if channel_prefix is not None:  # 找到则展开并返回
            return _expand_auto_prefix(channel_prefix, config)

    # L3：全局消息配置——所有渠道共享的默认前缀
    global_prefix = config.get("messages", {}).get("response_prefix")  # 读取全局 response_prefix
    if global_prefix is not None:  # 找到则展开并返回
        return _expand_auto_prefix(global_prefix, config)

    # L4：无前缀——所有层级均未配置时，不加任何前缀
    return None


def _expand_auto_prefix(prefix: str, config: dict) -> Optional[str]:
    """
    把 "auto" 展开为 [identity.name]。
    空字符串或空白字符串返回 None（明确表示不加前缀）。
    其他非空字符串直接原样返回（支持自定义固定前缀）。
    """
    if prefix == "auto":  # "auto" 是约定的魔法值，表示使用 identity name 自动生成前缀
        return resolve_identity_name_prefix(config)  # 展开为 [Zillent] 形式
    return prefix.strip() if prefix else None  # 非 auto 时：空字符串→None，其他→原值


def _get_channel_config(config: dict, channel: str) -> Optional[dict]:
    """
    获取指定渠道的配置字典（如 config.channels.dingtalk）。
    若不存在或类型不对，返回 None，避免上层代码出现 KeyError / TypeError。
    """
    channels = config.get("channels", {})  # 先拿到顶层 channels 字典
    value = channels.get(channel)  # 取出对应渠道的值
    return value if isinstance(value, dict) else None  # 确保是 dict 才返回，防止配置错误


def _get_channel_accounts(config: dict, channel: str) -> dict:
    """
    获取指定渠道下的 accounts 配置（如 config.channels.dingtalk.accounts）。
    若不存在或类型不对，返回空字典，调用方可安全地继续操作。
    """
    channel_cfg = _get_channel_config(config, channel)  # 先拿到渠道配置
    if not channel_cfg:  # 渠道不存在时直接返回空字典
        return {}
    accounts = channel_cfg.get("accounts", {})  # 从渠道配置中取 accounts 字段
    return accounts if isinstance(accounts, dict) else {}  # 确保是 dict，防止配置格式错误
