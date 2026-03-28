# types_.py
# 定义整个项目中"工具"的数据结构
# 所有工具都遵循这套结构，保证接口统一

from typing import Any, Callable, Awaitable  # 导入类型工具：Any表示任意类型，Callable表示可调用对象，Awaitable表示异步可等待对象
from dataclasses import dataclass, field      # 导入 dataclass，用来定义数据类（比普通类写法更简洁）


@dataclass  # 装饰器：自动生成 __init__、__repr__ 等方法，让这个类专注于存数据
class ToolParam:
    """描述工具的单个参数"""
    type: str         # 参数的数据类型，例如 "string"、"integer"，告诉 LLM 该传什么类型的值
    description: str  # 参数的用途说明，告诉 LLM 这个参数是干什么用的


@dataclass
class ToolParameters:
    """描述工具所有参数的集合"""
    properties: dict[str, ToolParam]              # 参数字典：key 是参数名，value 是参数的详细描述
    required: list[str] = field(default_factory=list)  # 必填参数列表，默认为空列表；field(default_factory=list) 避免多个实例共享同一个列表


@dataclass
class ToolResult:
    """工具执行后的返回结果，统一格式"""
    success: bool            # 执行是否成功：True 表示成功，False 表示失败
    data: Any = None         # 成功时返回的数据，类型不固定所以用 Any
    error: dict | None = None  # 失败时返回的错误信息，格式为 {"code": "错误码", "message": "错误描述"}


@dataclass
class ToolDefinition:
    """一个完整工具的定义：包含名字、描述、参数规格、执行函数"""
    name: str                  # 工具名称，只允许字母/数字/下划线，LLM 通过这个名字来调用工具
    description: str           # 工具用途描述，LLM 读这段文字来判断什么时候该用这个工具
    parameters: ToolParameters # 参数规格，告诉 LLM 调用时需要传哪些参数
    handler: Callable[[dict[str, Any]], Awaitable[ToolResult]]  # 执行函数：接收参数字典，返回异步 ToolResult
