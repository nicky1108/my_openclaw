# agents/model_catalog.py
# Model Catalog：维护所有模型的能力档案，支持按需筛选
# Step 72 新增：集中管理模型能力参数，供路由器和其他模块按需选择最合适的模型
#
# 使用场景：
#   - 路由器根据 Agent 的 "model" 配置选择调用哪个模型
#   - find_model(requirements) 动态筛选满足条件的最低价格模型
#   - list_models() 供 /api/models 接口返回可用模型列表
#
# 数据格式（每个模型条目）：
#   provider:                    模型提供商（anthropic/openai）
#   context_window:              最大上下文 token 数
#   supports_vision:             是否支持图片输入
#   supports_function_calling:   是否支持工具调用 / function calling
#   supports_thinking:           是否支持 Extended Thinking（深度推理）
#   cost_per_1k_input_tokens:    每 1000 输入 token 的价格（美元）
#   cost_per_1k_output_tokens:   每 1000 输出 token 的价格（美元）
#   strengths:                   擅长领域标签列表（用于 strengths_contains 过滤）
#   description:                 人类可读的一句话描述

from typing import Optional       # 类型注解，find_model 未找到时返回 None

# ── 内置模型能力目录 ────────────────────────────────────────────────────────
# 以模型 ID 为 key（与 API 调用时传入的 model 参数一致）
MODEL_CATALOG: dict[str, dict] = {

    # ===== Anthropic =====

    "claude-opus-4-5": {
        "provider": "anthropic",
        "context_window": 200_000,            # 200K token 超长上下文
        "supports_vision": True,              # 支持图片理解
        "supports_function_calling": True,    # 支持工具调用
        "supports_thinking": True,            # 支持 Extended Thinking（深度推理模式）
        "cost_per_1k_input_tokens": 0.015,    # 输入价格（美元/千 token）
        "cost_per_1k_output_tokens": 0.075,   # 输出价格（美元/千 token）
        "strengths": [                        # 擅长领域标签，供 find_model strengths_contains 过滤
            "reasoning",                      # 复杂推理
            "coding",                         # 代码编写调试
            "analysis",                       # 数据分析
            "complex_tasks",                  # 复杂多步骤任务
        ],
        "description": "最强推理，支持 Thinking，适合复杂任务",
    },

    "claude-3-5-sonnet-latest": {
        "provider": "anthropic",
        "context_window": 200_000,
        "supports_vision": True,
        "supports_function_calling": True,
        "supports_thinking": False,           # Sonnet 不支持 Extended Thinking
        "cost_per_1k_input_tokens": 0.003,
        "cost_per_1k_output_tokens": 0.015,
        "strengths": [
            "writing",                        # 文章写作
            "instruction_following",          # 指令遵从（格式、要求）
            "general",                        # 综合通用
        ],
        "description": "均衡性能，适合写作和日常任务",
    },

    "claude-3-5-haiku-latest": {
        "provider": "anthropic",
        "context_window": 200_000,
        "supports_vision": True,
        "supports_function_calling": True,
        "supports_thinking": False,
        "cost_per_1k_input_tokens": 0.0008,
        "cost_per_1k_output_tokens": 0.004,
        "strengths": [
            "speed",                          # 响应速度快
            "simple_tasks",                   # 简单任务处理
            "classification",                 # 文本分类（如路由分类）
        ],
        "description": "最快最便宜，适合简单任务和路由分类",
    },

    "claude-3-haiku-20240307": {
        "provider": "anthropic",
        "context_window": 200_000,
        "supports_vision": True,
        "supports_function_calling": True,
        "supports_thinking": False,
        "cost_per_1k_input_tokens": 0.00025,  # Anthropic 线上最低价
        "cost_per_1k_output_tokens": 0.00125,
        "strengths": [
            "speed",                          # 极速响应
            "simple_tasks",                   # 简单任务
        ],
        "description": "极速极省，最适合高频简单调用",
    },

    # ===== OpenAI =====

    "gpt-4o": {
        "provider": "openai",
        "context_window": 128_000,            # 128K token 上下文
        "supports_vision": True,
        "supports_function_calling": True,
        "supports_thinking": False,           # OpenAI o1 系列才支持 thinking，gpt-4o 不支持
        "cost_per_1k_input_tokens": 0.005,
        "cost_per_1k_output_tokens": 0.015,
        "strengths": [
            "general",                        # 通用能力强
            "coding",                         # 代码能力
            "vision",                         # 视觉理解
        ],
        "description": "OpenAI 旗舰，综合能力强",
    },

    "gpt-4o-mini": {
        "provider": "openai",
        "context_window": 128_000,
        "supports_vision": True,
        "supports_function_calling": True,
        "supports_thinking": False,
        "cost_per_1k_input_tokens": 0.00015,  # OpenAI 线上最低价之一
        "cost_per_1k_output_tokens": 0.0006,
        "strengths": [
            "speed",                          # 响应快
            "simple_tasks",                   # 简单任务
        ],
        "description": "OpenAI 轻量版，价格极低",
    },
}


def find_model(requirements: dict) -> Optional[str]:
    """
    根据需求筛选最合适的模型（返回满足所有条件中价格最低的模型 ID）。
    
    支持的 requirements 字段：
      provider             str   — 指定模型提供商（"anthropic"/"openai"）
      supports_vision      bool  — 是否必须支持视觉
      supports_thinking    bool  — 是否必须支持 Extended Thinking
      supports_function_calling bool — 是否必须支持工具调用
      context_window       int   — 最小上下文窗口大小（要求 >=）
      max_cost_per_1k      float — 输入 token 价格上限（美元/千 token）
      strengths_contains   str   — strengths 列表中必须包含的标签
    
    示例：
        find_model({"supports_thinking": True})
        → "claude-opus-4-5"  # 唯一支持 thinking 的模型
        
        find_model({"provider": "openai", "max_cost_per_1k": 0.001})
        → "gpt-4o-mini"
    
    返回：
        str  — 满足条件中价格最低的模型 ID
        None — 没有任何模型满足全部条件
    """
    candidates = []  # 存放所有满足条件的 (model_id, props) 元组

    for model_id, props in MODEL_CATALOG.items():
        match = True  # 假设匹配，逐项检查条件

        for key, required_value in requirements.items():

            if key == "max_cost_per_1k":
                # 价格上限过滤：输入 token 价格不能超过上限
                # 用 999 兜底，防止模型条目缺少 cost 字段时意外匹配
                if props.get("cost_per_1k_input_tokens", 999) > required_value:
                    match = False  # 价格超限，不满足
                    break

            elif key == "strengths_contains":
                # 能力标签过滤：strengths 列表中必须包含指定标签
                if required_value not in props.get("strengths", []):
                    match = False  # 不包含所需能力，不满足
                    break

            elif key == "context_window":
                # 上下文窗口下限过滤：模型的 context_window 必须 >= 要求值
                if props.get("context_window", 0) < required_value:
                    match = False  # 上下文窗口不够大，不满足
                    break

            else:
                # 通用字段精确匹配（provider/supports_vision/supports_thinking 等）
                if props.get(key) != required_value:
                    match = False  # 字段值不符，不满足
                    break

        if match:
            candidates.append((model_id, props))  # 满足所有条件，加入候选

    if not candidates:
        return None  # 没有任何模型满足全部条件

    # 按输入 token 价格升序排列，返回最便宜的（满足条件前提下优先省钱）
    candidates.sort(key=lambda x: x[1].get("cost_per_1k_input_tokens", 999))
    return candidates[0][0]  # 返回最便宜的模型 ID


def list_models(provider: str = None) -> list[dict]:
    """
    列出所有（或指定 provider 的）模型详情。
    
    供 /api/models 接口使用，展示可用模型列表。
    
    参数：
        provider: 过滤指定提供商（"anthropic"/"openai"），None 表示返回全部
    
    返回：
        list[dict] — 每项包含 id 字段和模型所有属性
    """
    result = []
    for model_id, props in MODEL_CATALOG.items():
        # 如果指定了 provider 且不匹配，跳过
        if provider and props.get("provider") != provider:
            continue  # 不符合 provider 过滤条件，跳过

        # 把 model_id 作为 "id" 字段加入，方便调用方识别
        result.append({"id": model_id, **props})

    return result  # 返回模型列表（保持 MODEL_CATALOG 中的声明顺序）


def get_model_info(model_id: str) -> Optional[dict]:
    """
    获取指定模型的详细信息。
    
    参数：
        model_id: 模型 ID（如 "claude-3-5-sonnet-latest"）
    
    返回：
        dict  — 模型属性字典（provider/context_window/strengths 等）
        None  — 模型 ID 不存在于 catalog
    """
    return MODEL_CATALOG.get(model_id)  # 不存在时 dict.get 返回 None
