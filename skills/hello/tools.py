"""
skills/hello/tools.py — Hello Skill 的工具实现
用于测试热加载功能。
"""

from types_ import ToolResult   # ToolResult 是项目统一的工具返回结构


async def say_hello_handler(params: dict) -> ToolResult:
    """
    简单的问候 handler。
    """
    name = params.get("name", "朋友")   # 从参数字典中取出名字，默认"朋友"
    result_text = f"你好，{name}！很高兴见到你！"
    return ToolResult(success=True, data=result_text)


SKILL_HANDLERS = {
    "say_hello": say_hello_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "say_hello",
        "description": "向用户发送问候语。",
        "parameters": {
            "name": {
                "type": "string",
                "description": "用户的名字",
                "required": False,
            }
        },
    }
]
