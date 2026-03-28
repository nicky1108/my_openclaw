"""
core/prompt_builder.py — Prompt 构建器
职责：
  1. 构建 system prompt（角色定义 + 记忆注入）
  2. 构建 tools 参数（OpenAI function calling 格式，供 LLMClient 传入 API）
升级点（Upgrade02）：
  - 原来：把工具列表格式化为 XML 文字描述，注入 System Prompt，"教" LLM 用 XML 格式调工具
  - 现在：工具描述改为标准 JSON tools 参数，System Prompt 里不再有 XML 格式说明
  - 好处：模型原生支持 function calling，不需要额外提示，调用稳定性大幅提升
"""

from types_ import ToolDefinition   # 工具定义数据结构，含 name/description/parameters


class PromptBuilder:
    """
    构建发给 LLM 的 system prompt 和 tools 参数。

    职责分离：
    - build_system_prompt()：只构建 system 消息的文字内容（角色定位 + 记忆）
    - build_tools()：构建 OpenAI function calling 格式的 tools 参数列表
    两者分开，因为 system prompt 是 messages 列表的第一条，tools 是 API 的独立参数。
    """

    def build_system_prompt(
        self,
        role_desc: str = "你是一个有用的 AI 助手。",
        memory_context: str = "",
        channel_id: str = "",  # Upgrade16 新增：渠道 ID，用于追加渠道专属工具说明
    ) -> str:
        """
        构建 system prompt 文字内容。

        参数：
            role_desc:      角色描述（Agent 的定位和性格）
            memory_context: 从记忆库检索到的相关记忆（Upgrade04 注入，现在传空字符串即可）
            channel_id:     当前会话的渠道 ID（Upgrade16 新增），用于追加渠道专属工具说明

        返回：
            system prompt 字符串，作为 messages 列表第一条消息的 content
        """
        parts = []   # 用列表拼接，最后 join，比直接 += 字符串更清晰

        # 角色描述：告诉 LLM 它是什么、应该怎么表现
        parts.append(role_desc)

        # 记忆上下文：如果有相关记忆，注入到 system prompt 尾部
        # 这样 LLM 在回复时能"想起"之前的相关信息
        if memory_context:
            parts.append(f"\n\n## 相关记忆\n{memory_context}")

        # Upgrade16 新增：钉钉渠道专属工具说明
        # 如果当前会话来自钉钉渠道，追加 send_card 工具使用指引
        if channel_id == "dingtalk":
            parts.append("""

## 钉钉渠道专属工具

你当前对话来自钉钉渠道，可以使用以下额外工具：

**`send_card` — 发送交互卡片**

适合以下场景：
- 任务完成后，给用户提供 2~4 个操作选项（如「查看详情 / 重新生成 / 忽略」）
- 需要用户做简单选择时（不超过 4 个选项）

使用约定：
- 卡片是对用户的「提问」，正文说明背景，按钮是可选项
- 用户点击按钮后，按钮文字会发回来，你正常理解并处理即可
- 不要滥用卡片——普通回答用文字，有明确选择操作时再用卡片
- user_id 从当前消息的发送者 ID 获取（已在上下文中）""")

        return "\n".join(parts)   # 用换行符拼接所有部分

    def build_tools(self, tool_definitions: list[ToolDefinition]) -> list[dict]:
        """
        将内部 ToolDefinition 列表转为 OpenAI function calling 格式的 tools 参数。

        参数：
            tool_definitions: ToolRegistry 中已注册的工具定义列表

        返回：
            list[dict]，每个 dict 是 OpenAI tools 参数格式的工具描述：
            [
              {
                "type": "function",
                "function": {
                  "name": "echo",
                  "description": "...",
                  "parameters": {
                    "type": "object",
                    "properties": {...},
                    "required": [...]
                  }
                }
              },
              ...
            ]

        为什么是这个格式？
        -> 这是 OpenAI API 规定的 function calling 格式。
          把工具定义传给 API 的 tools 参数，模型就知道有哪些工具可以调用，
          不再需要在 System Prompt 里用自然语言解释。
        """
        tools = []   # 收集所有工具的定义

        for tool_def in tool_definitions:
            # 构建每个工具的 function 描述
            function_spec = {
                "name": tool_def.name,           # 工具名，LLM 调用时用这个名字
                "description": tool_def.description,  # 工具描述，帮助 LLM 判断何时调用
            }

            # 构建 parameters（JSON Schema 格式）
            # 把 ToolDefinition 的 parameters 字段转为 JSON Schema
            if tool_def.parameters and tool_def.parameters.params:
                properties = {}   # JSON Schema properties
                required = []     # 必填参数列表

                for param in tool_def.parameters.params:
                    # 每个参数转为 JSON Schema property
                    prop = {"description": param.description}   # 参数描述

                    # 类型映射：ToolParam 的 type 字段 -> JSON Schema type
                    # JSON Schema 标准类型：string / number / integer / boolean / array / object
                    type_mapping = {
                        "str": "string",
                        "string": "string",
                        "int": "integer",
                        "integer": "integer",
                        "float": "number",
                        "number": "number",
                        "bool": "boolean",
                        "boolean": "boolean",
                    }
                    # 未知类型默认 string，不让类型映射失败卡住整个构建
                    prop["type"] = type_mapping.get(param.type, "string")

                    properties[param.name] = prop   # 以参数名为 key 存入 properties

                    # 必填参数列表：required 字段默认为 True，除非明确设置为 False
                    if getattr(param, "required", True):
                        required.append(param.name)

                function_spec["parameters"] = {
                    "type": "object",           # JSON Schema 规定顶层 type 为 object
                    "properties": properties,   # 各参数的 schema
                    "required": required,       # 必填参数名列表
                }
            else:
                # 没有参数的工具，给一个空的 parameters schema
                # 注意：不能省略 parameters 字段，否则部分 API 会报错
                function_spec["parameters"] = {
                    "type": "object",
                    "properties": {},
                    "required": [],
                }

            # 包装成 OpenAI tools 格式（type 固定为 "function"）
            tools.append({
                "type": "function",         # 固定值，当前 OpenAI 只支持 function 类型
                "function": function_spec,  # 包含 name/description/parameters
            })

        return tools   # 返回完整的 tools 参数列表
