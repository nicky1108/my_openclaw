"""
core/tool_parser.py — 工具调用解析器
职责：将 LLM 返回的 assistant 消息中的 tool_calls 字段，解析为内部 ToolCall 列表
升级点（Upgrade02）：
  - 原来：用正则解析 <function_calls> XML 标签（自制格式，脆弱）
  - 现在：解析原生 function calling 的 tool_calls 字段（结构化 JSON，稳定可靠）
"""

import json                               # 标准库：解析 arguments JSON 字符串
from dataclasses import dataclass, field  # 构建数据类，避免手写 __init__


@dataclass
class ToolCall:
    """代表一次工具调用，携带工具名、参数字典和工具调用 ID"""
    name: str        # 工具名称，对应注册表里的 key
    args: dict       # 参数字典（已从 JSON 字符串解析为 dict）
    call_id: str     # 工具调用 ID（原生 function calling 提供，工具结果消息需要引用）


@dataclass
class ParseResult:
    """解析结果：是否有工具调用 + 工具调用列表 + 纯文本部分"""
    has_tool_calls: bool                              # True 表示本轮有工具调用
    tool_calls: list[ToolCall] = field(default_factory=list)  # 工具调用列表（支持多个）
    text: str = ""                                    # assistant 的文字回复部分


class ToolParser:
    """
    解析 LLM assistant 消息中的工具调用。

    升级后的解析逻辑非常简单：
    1. 检查 message dict 里是否有 "tool_calls" 字段
    2. 有的话，遍历列表，把每个 tool_call 的 arguments（JSON 字符串）解析为 dict
    3. 构造内部的 ToolCall 对象列表

    为什么比原来简单？
    -> 原来需要用正则从文本里"挖出"工具调用，容易出错
    -> 现在 LLM 直接返回结构化数据，只需 json.loads 一下就行
    """

    def parse(self, message: dict) -> ParseResult:
        """
        解析 assistant 消息 dict，提取工具调用信息。

        参数：
            message: LLM 返回的 assistant 消息 dict，格式：
                     {"role": "assistant", "content": "...", "tool_calls": [...]}

        返回：
            ParseResult，包含 has_tool_calls、tool_calls 列表、文字内容
        """
        # 取出文字内容（可能为 None 或空字符串——当 LLM 只调用工具不说话时）
        text = message.get("content") or ""

        # 取出 tool_calls 列表（不存在则为空列表）
        raw_tool_calls = message.get("tool_calls") or []

        # 没有 tool_calls，直接返回普通文字回复
        if not raw_tool_calls:
            return ParseResult(has_tool_calls=False, text=text.strip())

        # 解析每个 tool_call
        tool_calls = []
        for tc in raw_tool_calls:
            name = tc["function"]["name"]           # 工具名（对应注册表里的 key）
            call_id = tc.get("id", "")              # 工具调用 ID（工具结果消息要引用它）
            arguments_str = tc["function"].get("arguments", "{}")  # arguments 是 JSON 字符串

            try:
                # json.loads：将 JSON 字符串转为 Python dict
                # 例如：'{"text": "hello"}' -> {"text": "hello"}
                args = json.loads(arguments_str)
            except json.JSONDecodeError:
                # LLM 偶尔会输出不合法的 JSON（如末尾有多余逗号）
                # 降级处理：把整个字符串当 _raw 参数传进去，不让解析失败卡住整个流程
                args = {"_raw": arguments_str}

            tool_calls.append(ToolCall(name=name, args=args, call_id=call_id))

        return ParseResult(
            has_tool_calls=True,
            tool_calls=tool_calls,
            text=text.strip(),   # 文字部分（工具调用时 content 通常为空）
        )
