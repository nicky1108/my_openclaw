# core/prompt_builder.py
# Prompt 构建器：把工具列表转成 LLM 能理解的 System Prompt 文本
# 将工具的名称、描述、参数等元信息格式化为自然语言指令

from types_ import ToolDefinition  # 导入工具定义数据结构，用于类型标注


class PromptBuilder:
    """Prompt 构建器，负责把工具列表组装成 System Prompt"""

    def build_system_prompt(self, tools: list[ToolDefinition]) -> str:
        """
        根据已注册的工具列表，生成完整的 System Prompt 字符串
        tools: ToolDefinition 对象的列表
        返回: 格式化好的 System Prompt 字符串
        """
        # System Prompt 的开头：告诉 LLM 它的角色以及有哪些工具可用
        lines = ["你是一个智能助手，可以使用以下工具来帮助用户："]

        # 遍历每个工具，把元信息格式化成文字段落
        for tool in tools:
            # 添加空行和工具名称标题（Markdown 三级标题格式）
            lines.append(f"\n### {tool.name}")

            # 添加工具描述，让 LLM 了解这个工具的用途
            lines.append(tool.description)

            # 添加"参数："小节标题
            lines.append("参数：")

            # 遍历该工具的所有参数，逐一格式化
            for param_name, param_info in tool.parameters.properties.items():
                # 判断该参数是否在必填列表中，标注"必填"或"可选"
                required_label = "必填" if param_name in tool.parameters.required else "可选"

                # 拼成"  - 参数名（必填/可选）：参数描述"的格式，两个空格缩进
                lines.append(f"  - {param_name}（{required_label}）：{param_info.description}")

        # 添加空行后，附上工具调用格式说明，告诉 LLM 如何调用工具
        lines.append("\n调用工具时，使用以下格式：")
        lines.append("<function_calls>")                          # 调用块开始标签
        lines.append('<invoke name="工具名">')                    # 指定工具名的标签
        lines.append('<parameter name="参数名">参数值</parameter>')  # 填写参数的标签格式
        lines.append("</invoke>")                                 # 调用块内层结束标签
        lines.append("</function_calls>")                         # 调用块外层结束标签

        # 添加兜底说明：不需要工具时直接回答
        lines.append("\n如果不需要调用工具，直接回答即可。")

        # 用换行符把所有行拼接成一个完整字符串并返回
        return "\n".join(lines)
