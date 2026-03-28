"""
core/tool_registry.py — 工具注册表
职责：维护工具名称 -> handler 函数的映射，统一管理工具的注册与执行
升级（Step 08）：在 execute 方法中集成 LoopDetector，检测重复调用
升级（Upgrade 01）：execute 改为 async def，支持异步工具 handler
升级（Upgrade 02）：register() 新增 description/parameters 参数，新增 get_definitions() 方法
升级（Upgrade 12）：execute() 执行前加 JSON Schema 参数校验，校验失败返回中文错误消息
"""

import asyncio  # 标准库：提供 await / gather 等异步原语
import inspect  # Upgrade16：运行时检查函数签名，判断是否接受 context 参数
from typing import Callable                               # Callable 类型注解，表示「可调用对象（函数）」
from core.loop_detector import LoopDetector, LoopLevel   # 引入重复调用检测器和级别枚举
from types_ import ToolDefinition, ToolParameters, ToolParam  # Upgrade02：工具定义数据结构

# Upgrade 12 新增：JSON Schema 参数校验
import jsonschema
from jsonschema.exceptions import ValidationError as JSONSchemaValidationError


class ToolRegistry:
    """
    工具注册表。
    持有所有工具 handler 的字典，并作为工具执行的唯一入口。
    Upgrade02 新增：存储工具描述和参数信息，提供 get_definitions() 返回 ToolDefinition 列表。
    """

    def __init__(self):
        # 工具字典：工具名（str） -> handler 函数（Callable）
        # handler 签名为 handler(args: dict, base_dir: str) -> str
        self._tools: dict[str, Callable] = {}

        # base_dir 字典：工具名 -> 该工具绑定的工作目录
        # 文件/命令工具需要 base_dir 做路径安全检查，echo 等不需要传空字符串
        self._base_dirs: dict[str, str] = {}

        # Upgrade02 新增：工具描述字典，供 get_definitions() 构建 ToolDefinition
        self._descriptions: dict[str, str] = {}

        # Upgrade02 新增：工具参数信息字典，每个 value 是 ToolParam 列表
        self._param_defs: dict[str, list[ToolParam]] = {}

        # Upgrade21 新增：完整 JSON Schema 字典，用于复杂参数校验（如嵌套数组/对象）
        self._json_schemas: dict[str, dict | None] = {}

        # 重复调用检测器实例，随 ToolRegistry 存活
        # Agent 在每轮新对话开始时通过 reset_loop_detector() 清空其状态
        self._loop_detector = LoopDetector()

        # Upgrade10 新增：记录最近的检测结果中是否需要 compaction
        self._needs_compaction = False

        # Upgrade16 新增：当前会话的上下文信息（由 Gateway 设置，供 send_card 等工具使用）
        # context 包含：channel_adapter、channel_id、session_key 等
        self._context: dict = {}

    def register(
        self,
        name: str,
        handler: Callable,
        base_dir: str = "",
        description: str = "",
        parameters: list[dict] | None = None,
        json_schema: dict | None = None,  # Upgrade21 新增：完整的 JSON Schema 用于参数校验
    ) -> None:
        """
        注册一个工具到注册表。

        参数：
            name:        工具名称，必须与 LLM 调用时使用的名字完全一致
            handler:     工具处理函数，接收 (args: dict, base_dir: str)，返回结果字符串
            base_dir:    文件/命令工具的根目录，非文件工具传空字符串 ""
            description: 工具用途描述（Upgrade02 新增，供 function calling 使用）
            parameters:  参数定义列表（Upgrade02 新增），每项格式：
                         {"name": "...", "type": "string", "description": "...", "required": True}
            json_schema: Upgrade21 新增：完整的 JSON Schema 对象，用于复杂参数校验（如嵌套数组/对象）
        """
        self._tools[name] = handler       # 把 handler 存入工具字典
        self._base_dirs[name] = base_dir  # 记录该工具对应的 base_dir
        self._descriptions[name] = description  # 存储工具描述

        # Upgrade21：如果提供了完整的 json_schema，直接存储用于校验
        if json_schema:
            self._json_schemas[name] = json_schema
        else:
            self._json_schemas[name] = None  # 没有完整 schema，使用简化版校验

        # 解析 parameters 列表，转为 ToolParam 对象列表存储
        if parameters:
            self._param_defs[name] = [
                ToolParam(
                    name=p["name"],                           # 参数名
                    type=p.get("type", "string"),             # 参数类型，默认 string
                    description=p.get("description", ""),     # 参数描述
                    required=p.get("required", True),         # 是否必填，默认 True
                )
                for p in parameters
            ]
        else:
            self._param_defs[name] = []   # 没有参数时存空列表

    def get_definitions(self) -> list[ToolDefinition]:
        """
        Upgrade02 新增：返回所有已注册工具的 ToolDefinition 列表。
        供 PromptBuilder.build_tools() 使用，生成 OpenAI function calling 格式的 tools 参数。

        返回：
            list[ToolDefinition]，每个 ToolDefinition 包含工具名、描述、参数规格
        """
        definitions = []   # 收集所有工具的 ToolDefinition

        for name in self._tools:
            # 构建 ToolParameters（从存储的 ToolParam 列表）
            params = self._param_defs.get(name, [])        # 取该工具的参数定义列表
            tool_params = ToolParameters(params=params)     # 封装为 ToolParameters 对象

            # 构建 ToolDefinition（handler 传 None，PromptBuilder 不需要它）
            tool_def = ToolDefinition(
                name=name,                                  # 工具名
                description=self._descriptions.get(name, ""),  # 工具描述
                parameters=tool_params,                     # 参数规格
                handler=None,                               # PromptBuilder 不执行工具，不需要 handler
            )
            definitions.append(tool_def)

        return definitions

    async def execute(self, name: str, args: dict) -> str:
        """
        异步执行一次工具调用。执行前先通过 LoopDetector 检测是否有循环风险。

        为什么改为 async def？
        -> FastAPI 运行在 asyncio 事件循环上。如果 execute() 是同步函数，
          事件循环调用它时会阻塞，其他 WebSocket 连接的消息无法收发。
          改为 async def + await 后，执行期间事件循环可以切换到其他协程。

        参数：
            name: 工具名称（来自 ToolParser 解析出的 ToolCall.name）
            args: 工具参数 dict（来自 ToolParser 解析出的 ToolCall.args）

        返回：
            工具结果字符串（正常结果 / 带警告前缀的结果 / 错误字符串）
        """
        # ── Step 08 新增：执行前先做循环检测 ──────────────────────────────
        # 把本次调用信息交给检测器，得到检测结论（OK / WARNING / CRITICAL / BREAKER）
        detection = self._loop_detector.check(name, args)

        # Upgrade10：记录是否需要触发 compaction
        if detection.should_compact:
            self._needs_compaction = True

        # 全局熔断：总调用次数过多，直接返回熔断消息，不执行任何工具
        # LLM 读到熔断消息后会停止调用工具，告知用户
        if detection.level == LoopLevel.BREAKER:
            return detection.message

        # ── 工具存在性检查：防止 LLM 调用一个不存在的工具名 ────────────────
        if name not in self._tools:
            return f"错误：未知工具 '{name}'，已注册的工具：{list(self._tools.keys())}"

        # ── Upgrade 12 新增：参数校验 ─────────────────────────────────────────────
        # Upgrade21 修改：优先使用完整的 JSON Schema（如果注册时提供了），支持嵌套数组/对象
        full_schema = self._json_schemas.get(name)
        if full_schema:
            # 使用注册时提供的完整 JSON Schema 进行校验（支持嵌套结构）
            try:
                jsonschema.validate(instance=args, schema=full_schema)
            except JSONSchemaValidationError as e:
                field_path = " → ".join(str(p) for p in e.absolute_path) if e.absolute_path else "（根节点）"
                return (
                    f"工具 '{name}' 参数校验失败：\n"
                    f"  字段路径：{field_path}\n"
                    f"  错误原因：{e.message}\n"
                    f"\n请参考工具的参数说明，修正后重新调用。"
                )
        else:
            # 回退到简化版校验（从 _param_defs 动态构建 JSON Schema）
            params = self._param_defs.get(name, [])
            if params:
                # 把 ToolParam 列表转为标准 JSON Schema
                type_mapping = {
                    "str": "string", "string": "string",
                    "int": "integer", "integer": "integer",
                    "float": "number", "number": "number",
                    "bool": "boolean", "boolean": "boolean",
                }
                properties = {}
                required = []
                for p in params:
                    properties[p.name] = {
                        "type": type_mapping.get(p.type, "string"),
                        "description": p.description,
                    }
                    if getattr(p, "required", True):
                        required.append(p.name)

                schema = {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                }

                try:
                    jsonschema.validate(instance=args, schema=schema)
                except JSONSchemaValidationError as e:
                    # 把 jsonschema 的技术性错误转成对 LLM 友好的中文消息
                    field_path = " → ".join(str(p) for p in e.absolute_path) if e.absolute_path else "（根节点）"
                    return (
                        f"工具 '{name}' 参数校验失败：\n"
                        f"  字段路径：{field_path}\n"
                        f"  错误原因：{e.message}\n"
                        f"\n请参考工具的参数说明，修正后重新调用。"
                    )
        # ── 参数校验结束 ───────────────────────────────────────────────────────────

        # ── 取出 handler 和对应的 base_dir，准备执行 ────────────────────────
        handler = self._tools[name]                    # handler 是之前 register() 时存入的函数
        base_dir = self._base_dirs.get(name, "")       # 取 base_dir，不存在时默认空字符串

        try:
            # await：handler 是 async def，需要 await 才能真正执行
            # 如果 handler 是普通同步函数，需要用 asyncio.to_thread() 包装
            if asyncio.iscoroutinefunction(handler):
                # handler 是 async def，直接 await 执行
                # Upgrade16：检查 handler 是否接受 context 参数
                sig = inspect.signature(handler)
                params = list(sig.parameters.keys())
                # 如果 handler 签名包含 context 参数，传入当前会话的 context
                if "context" in params:
                    result = await handler(args, base_dir, context=self._context)
                else:
                    result = await handler(args, base_dir)
            else:
                # handler 是同步 def（兼容未来可能存在的第三方同步工具）
                # asyncio.to_thread 把同步函数放进线程池运行，不阻塞事件循环
                result = await asyncio.to_thread(handler, args, base_dir)
        except Exception as e:
            # 捕获 handler 内部未处理的异常，防止单个工具错误导致整个 Agent 崩溃
            result = f"工具 '{name}' 执行时发生内部错误：{e}"

        # ── 如果检测到警告，在结果前拼接警告信息 ──────────────────────────
        # WARNING 和 CRITICAL 不阻止执行，但要让 LLM 看到警告，调整行为
        if detection.level in (LoopLevel.WARNING, LoopLevel.CRITICAL):
            result = f"{detection.message}\n\n---\n工具执行结果：\n{result}"

        return result

    def get_tool_names(self) -> list[str]:
        """返回所有已注册工具的名称列表，供调试和日志使用"""
        return list(self._tools.keys())

    def reset_loop_detector(self):
        """
        重置检测器状态。
        在 Agent.chat() 每次处理新用户消息前调用，
        保证每轮对话的调用计数从零开始，不被上轮历史干扰。
        """
        self._loop_detector.reset()  # 委托给 LoopDetector 的 reset() 方法
        self._needs_compaction = False  # Upgrade10：重置 compaction 标记

    @property
    def needs_compaction(self) -> bool:
        """Upgrade10 新增：返回是否需要触发 compaction（由 Agent 检查）"""
        return self._needs_compaction

    # ── Upgrade16 新增：context 支持 ─────────────────────────────────────────────

    def set_context(self, context: dict) -> None:
        """
        设置当前会话的上下文信息。
        由 Gateway 在处理渠道消息时调用，供 send_card 等工具使用。

        context 字典包含：
          - channel_adapter: 当前渠道的 Adapter 实例
          - channel_id: 当前渠道标识符（如 "dingtalk"）
          - session_key: 当前会话 key（用于日志追踪）
        """
        self._context = context or {}  # 空 context 用空字典替代

    def get_context(self) -> dict:
        """获取当前会话的上下文信息。"""
        return self._context

    # ── Upgrade21 新增：获取所有工具 schema（供子代理使用）──────────────────────────

    def get_all_schemas(self) -> list[dict]:
        """
        返回所有已注册工具的 JSON Schema 格式定义列表。
        供子代理（SubAgentRunner）获取可用工具列表。

        返回格式为 OpenAI function calling 格式：
        [{"type": "function", "function": {"name": "...", "description": "...", "parameters": {...}}}]
        """
        schemas = []
        for name in self._tools:
            params = self._param_defs.get(name, [])
            # 构建 parameters 的 properties 和 required
            properties = {}
            required = []
            type_mapping = {
                "str": "string", "string": "string",
                "int": "integer", "integer": "integer",
                "float": "number", "number": "number",
                "bool": "boolean", "boolean": "boolean",
            }
            for p in params:
                properties[p.name] = {
                    "type": type_mapping.get(p.type, "string"),
                    "description": p.description,
                }
                if getattr(p, "required", True):
                    required.append(p.name)

            schema = {
                "type": "function",
                "function": {
                    "name": name,
                    "description": self._descriptions.get(name, ""),
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": required,
                    } if properties else {"type": "object", "properties": {}},
                },
            }
            schemas.append(schema)
        return schemas
