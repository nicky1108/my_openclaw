"""
fast_mode.py -- Fast Mode 快速响应状态解析

设计目标：
  提供一个"临时关闭 thinking"的会话级开关，
  对简单问题加速响应（跳过推理过程）。
  按 4 层优先级合并配置，source 字段用于调试日志。
  参考 openclaw src/agents/fast-mode.ts resolveFastModeState()
"""

import logging                          # 标准日志库，用于记录 fast mode 解析过程
from dataclasses import dataclass       # dataclass 装饰器，简化数据类定义
from typing import Optional             # Optional 类型注解，表示值可能为 None

logger = logging.getLogger(__name__)    # 模块级 logger，记录 fast mode 解析日志


@dataclass
class FastModeState:
    """Fast Mode 当前状态，由 resolve_fast_mode_state() 返回"""
    enabled: bool    # True 表示当前生效（强制关闭 thinking），False 表示不生效
    source: str      # 配置来源（用于调试日志）：session / config / default


def _normalize_fast_mode(value) -> Optional[bool]:
    """
    把各种格式的 fast_mode 值归一化为 bool 或 None。
    支持 bool（True/False）、字符串（"true"/"false"/"1"/"0"）、None（未配置）。
    为什么需要归一化？config.json 读入的值可能是字符串，LLM 工具调用传入的可能是 bool。
    """
    if value is None:                       # None 表示该层未配置，跳过
        return None
    if isinstance(value, bool):             # bool 类型直接返回，不需要转换
        return value
    if isinstance(value, str):              # 字符串类型需要解析
        v = value.strip().lower()           # 去空格转小写，统一比较
        if v in ("true", "1", "yes", "on"):     # 这些字符串都表示开启
            return True
        if v in ("false", "0", "no", "off"):    # 这些字符串都表示关闭
            return False
    return None                             # 无法识别的值视为未配置（返回 None）


def resolve_fast_mode_state(
    config: dict,                                   # 完整的 config.json 配置字典
    session_fast_mode: Optional[bool] = None,       # session 级 fast_mode（由 set_fast_mode 工具设置）
    model: Optional[str] = None,                    # 当前使用的模型名（用于 L2 模型级配置查找）
) -> FastModeState:
    """
    按 4 层优先级解析 Fast Mode 状态：
    L1: session 级（set_fast_mode 工具设置的）——优先级最高
    L2: config 里该模型的配置（agents.defaults.models.<model>.fast_mode）
    L3: config 全局 fast_mode
    L4: 默认值 false（不开启快速模式，保持 thinking 正常工作）

    参考 openclaw resolveFastModeState()
    """
    # L1：session 级——优先级最高，用户通过 set_fast_mode 工具实时切换
    if session_fast_mode is not None:                   # session 级有值时直接采用
        logger.debug(f"[fast_mode] 使用 session 级配置: {session_fast_mode}")  # 记录来源便于调试
        return FastModeState(enabled=session_fast_mode, source="session")      # 返回 session 来源的状态

    # L2：模型级配置（config.agents.defaults.models.<model>.fast_mode）
    if model:                                           # 有模型名时才查找模型级配置
        model_config = (                                # 逐层安全取值，任何一层不存在都返回空 dict
            config.get("agents", {})                    # 取 agents 块
            .get("defaults", {})                        # 取 defaults 块
            .get("models", {})                          # 取 models 块
            .get(model, {})                             # 取当前模型名对应的配置
        )
        model_fast_mode = _normalize_fast_mode(model_config.get("fast_mode"))  # 归一化模型级 fast_mode 值
        if model_fast_mode is not None:                 # 模型级有配置时采用
            logger.debug(f"[fast_mode] 使用模型级配置: model={model}, fast_mode={model_fast_mode}")
            return FastModeState(enabled=model_fast_mode, source="config")     # 返回 config 来源的状态

    # L3：全局 fast_mode 配置（config.json 顶层的 fast_mode 字段）
    global_fast_mode = _normalize_fast_mode(config.get("fast_mode"))  # 归一化全局 fast_mode 值
    if global_fast_mode is not None:                    # 全局有配置时采用
        logger.debug(f"[fast_mode] 使用全局配置: fast_mode={global_fast_mode}")
        return FastModeState(enabled=global_fast_mode, source="config")        # 返回 config 来源的状态

    # L4：默认 false（不开启快速模式，保持 thinking 正常工作）
    return FastModeState(enabled=False, source="default")  # 所有层都没配置时默认关闭
