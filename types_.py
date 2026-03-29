# types_.py
# 定义整个项目中"工具"的数据结构
# 所有工具都遵循这套结构，保证接口统一
# Upgrade02 变化：ToolParam 新增 name/required 字段，ToolParameters 改为 params 列表格式

from typing import Any, Callable, Awaitable  # 导入类型工具：Any表示任意类型，Callable表示可调用对象，Awaitable表示异步可等待对象
from dataclasses import dataclass, field      # 导入 dataclass，用来定义数据类（比普通类写法更简洁）


@dataclass  # 装饰器：自动生成 __init__、__repr__ 等方法，让这个类专注于存数据
class ToolParam:
    """
    描述工具的单个参数。
    Upgrade02 变化：新增 name 和 required 字段，以支持 OpenAI function calling 的 JSON Schema 格式。
    """
    name: str         # 参数名称（如 "message"、"path"），build_tools() 用它做 JSON Schema 的 property key
    type: str         # 参数的数据类型，例如 "string"、"integer"，告诉 LLM 该传什么类型的值
    description: str  # 参数的用途说明，告诉 LLM 这个参数是干什么用的
    required: bool = True  # 是否必填，默认 True；可选参数设为 False


@dataclass
class ToolParameters:
    """
    描述工具所有参数的集合。
    Upgrade02 变化：从 properties dict + required list 改为 params list 格式。
    好处：每个 ToolParam 自己携带 name 和 required，不需要在外层重复声明。
    """
    params: list[ToolParam] = field(default_factory=list)  # 参数列表，每项是一个 ToolParam 对象


@dataclass
class ToolResult:
    """工具执行后的返回结果，统一格式"""
    success: bool            # 执行是否成功：True 表示成功，False 表示失败
    data: Any = None         # 成功时返回的数据，类型不固定所以用 Any
    error: dict | None = None  # 失败时返回的错误信息，格式为 {"code": "错误码", "message": "错误描述"}


@dataclass
class ToolDefinition:
    """
    一个完整工具的定义：包含名字、描述、参数规格、执行函数。
    用于 PromptBuilder.build_tools() 生成 OpenAI function calling 格式的 tools 参数。
    """
    name: str                  # 工具名称，只允许字母/数字/下划线，LLM 通过这个名字来调用工具
    description: str           # 工具用途描述，LLM 读这段文字来判断什么时候该用这个工具
    parameters: ToolParameters # 参数规格，告诉 LLM 调用时需要传哪些参数
    handler: Callable[[dict[str, Any]], Awaitable[ToolResult]] | None = None  # 执行函数（可选，PromptBuilder 不需要它）


@dataclass
class LLMResponse:
    """
    LLM 响应数据结构，统一封装各 provider 的返回结果。
    Upgrade22 新增：加入 thinking 字段，用于存放推理过程（不发给用户，只记日志）。

    设计理由：Agent 层只需消费 text 和 tool_calls，
    thinking 字段透明存在，Agent 可选择性记日志，不影响现有逻辑。
    """
    text: str                    # 最终回答文本（用户可见），来自 message.content
    tool_calls: list             # 工具调用列表，每项是 dict（含 id/type/function）
    thinking: str = ""           # 推理过程，默认空字符串（不发给用户，只记日志）；provider 差异在 llm_client 内部抹平
    finish_reason: str = "stop"  # 结束原因，常见值：stop / tool_calls / length
