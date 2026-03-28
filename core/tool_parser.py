"""
core/tool_parser.py — 工具调用解析器
职责：从 LLM 回复文本中提取 <function_calls> 块，解析为工具调用列表
"""

import re  # 正则表达式模块，用于从文本中提取 XML 标签内容
from dataclasses import dataclass  # dataclass 让类只需声明字段，自动生成 __init__


@dataclass
class ToolCall:
    """代表一次工具调用：工具名 + 参数字典"""
    name: str     # 工具名称，对应注册表里的 key
    args: dict    # 参数字典，key 是参数名，value 是已转换类型后的值


class ToolParser:
    """
    解析 LLM 回复中的工具调用标签。

    LLM 回复格式示例：
        我来帮你。
        <function_calls>
        <invoke name="echo">
        <parameter name="message">你好世界</parameter>
        </invoke>
        </function_calls>
    """

    def parse(self, content: str) -> list[ToolCall]:
        """
        从 LLM 回复文本中解析出工具调用列表。

        参数：
            content: LLM 回复的原始文本

        返回：
            工具调用列表（如果没有工具调用则返回空列表）
        """
        # 快速检查：如果回复里没有 <function_calls>，直接返回空列表
        if "<function_calls>" not in content:
            return []

        tool_calls = []

        # 用正则提取每一个 <invoke> 块，re.DOTALL 让 . 能匹配换行符
        invoke_pattern = re.compile(
            r'<invoke name="([^"]+)">(.*?)</invoke>',
            re.DOTALL
        )

        for match in invoke_pattern.finditer(content):
            name = match.group(1).strip()     # 工具名
            params_block = match.group(2)     # 整个参数块原文

            # 从参数块里提取每一个 <parameter>
            args = {}
            param_pattern = re.compile(
                r'<parameter name="([^"]+)">(.*?)</parameter>',
                re.DOTALL
            )
            for pm in param_pattern.finditer(params_block):
                key = pm.group(1).strip()
                value = pm.group(2).strip()
                args[key] = self._parse_value(value)  # 字符串转合适的 Python 类型

            tool_calls.append(ToolCall(name=name, args=args))

        return tool_calls

    def _parse_value(self, value: str):
        """
        把参数字符串尝试转换成合适的 Python 类型。
        LLM 输出全是字符串，这里做简单的类型推断：
        true/false → bool，null → None，纯数字 → int/float，其余保持 str。
        """
        if value == "true":
            return True
        if value == "false":
            return False
        if value == "null":
            return None
        try:
            # 有小数点就转 float，否则尝试 int
            if "." in value:
                return float(value)
            return int(value)
        except ValueError:
            return value  # 转换失败，保持原始字符串
