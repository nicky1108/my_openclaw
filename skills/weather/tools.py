"""
skills/weather/tools.py — Weather Skill 的工具实现
Step 14：示例 Skill，演示 Skill 插件系统的工具定义约定。

约定（SkillLoader 会按此约定读取）：
- SKILL_HANDLERS：dict，{ 工具名字符串: 对应的 async handler 函数 }
- SKILL_TOOL_SCHEMAS：list，每项是描述该工具的字典（注册到 ToolRegistry 时用）
"""

# 注意：不要 import types，要用 types_（带下划线），避免与 Python 内置 types 模块冲突
from types_ import ToolResult   # ToolResult 是项目统一的工具返回结构


# ── 工具实现 ──────────────────────────────────────────────────────────────────

async def get_weather_handler(params: dict) -> ToolResult:
    """
    查询城市天气的 handler。
    参数 params 由 ToolRegistry 从 LLM 解析的工具调用参数中传入。
    当前返回模拟数据；生产环境可替换为真实天气 API 调用。
    """
    city = params.get("city", "未知")   # 从参数字典中取出城市名，默认"未知"

    # 模拟天气数据（真实项目替换为 API 请求即可，handler 接口不变）
    mock_weather = {
        "city": city,
        "temperature": "18°C",
        "condition": "晴天",
        "humidity": "45%",
        "wind": "东北风 3 级",
    }

    # 格式化为可读文本，让 LLM 直接回复给用户
    result_text = (
        f"{city} 当前天气：\n"
        f"  温度：{mock_weather['temperature']}\n"
        f"  天气：{mock_weather['condition']}\n"
        f"  湿度：{mock_weather['humidity']}\n"
        f"  风力：{mock_weather['wind']}"
    )

    # ToolResult(success=True, data=...) 是项目统一的工具返回结构
    return ToolResult(success=True, data=result_text)


# ── 约定导出（SkillLoader 会读取这两个变量）────────────────────────────────────

# SKILL_HANDLERS：工具名 → handler 函数的映射
# SkillLoader 会把这个字典里的所有 handler 注册到 ToolRegistry
SKILL_HANDLERS = {
    "get_weather": get_weather_handler,  # 工具名必须与 SKILL_TOOL_SCHEMAS 里的 name 一致
}

# SKILL_TOOL_SCHEMAS：工具描述列表
# 每项是一个字典，描述工具的名称、用途和参数，LLM 会读这些内容来决定何时调用工具
SKILL_TOOL_SCHEMAS = [
    {
        "name": "get_weather",
        "description": (
            "查询指定城市的当前天气状况。"
            "使用场景：用户询问某个城市的天气时调用。"
            "示例：get_weather(city='北京')"
        ),
        "parameters": {
            "city": {
                "type": "string",
                "description": "要查询天气的城市名，如：北京、上海、广州、深圳",
                "required": True,
            }
        },
    }
]
