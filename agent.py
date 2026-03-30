"""
agent.py — Agent 核心执行循环
Step 10：Agent 不再持有 messages 列表，改为接受外部传入的 messages（由 Session 管理）
         新增 run() 方法，作为单轮处理接口；保留 chat() 作为独立命令行兼容接口
Step 16：新增 _clean_thinking_tags() 函数，过滤 LLM 的思考过程标签（如 MiniMax 的 ∝...∏）
Step 65：集成 Context Window Guard，防止对话历史撑爆 token 上限
Upgrade 01：run() 改为 async def，工具调用使用 asyncio.gather() 并发执行
Upgrade 02：
  1. LLM 调用改为 async，支持原生 function calling（传入 tools 参数）
  2. 工具结果消息格式改为 {"role": "tool", "tool_call_id": "...", "content": "..."}
  3. 新增 stream_turn() 方法：流式版本的 run()，逐 token yield 给 Gateway/WebSocket
  4. 新增 PromptBuilder 依赖：用于构建 OpenAI function calling 格式的 tools 参数
Upgrade 03：
  1. 新增 _invoke_callback() 静态方法：统一处理同步和异步回调
  2. run_turn() 和 stream_turn() 的回调调用改为 await self._invoke_callback(...)
Upgrade 07：
  1. 新增 skill_loader 依赖：用于斜杠命令路由（/weather 北京 → 直接调用 Skill 工具）
  2. run() 方法开头新增斜杠命令识别逻辑
Upgrade 28：Context Engine 插件化
  1. __init__ 里注册 legacy / smart 两个引擎
  2. _run_impl 里替换 messages[-N:] 截取，改为通过 engine.assemble() 获取上下文
  3. compaction 触发点前先调用 engine.compact() 询问是否需要压缩
"""

import asyncio  # 并发执行多个工具调用；asyncio.gather / asyncio.Semaphore 均来自这里
import re       # 正则表达式，用于过滤思考标签
import inspect  # 运行时判断函数是否是 async 函数
import logging  # 标准日志库，用于并发工具执行的可观测性日志（Upgrade18 新增）
from typing import AsyncIterator, Optional  # AsyncIterator: stream_turn 返回类型；Optional: Upgrade28 assemble 参数类型

from core.tool_registry import ToolRegistry  # 工具注册表，执行工具并做循环检测
from core.llm_client import LLMClient        # LLM 客户端，向大模型发请求（Upgrade02 升级为 async）
from core.tool_parser import ToolParser      # 工具调用解析器（Upgrade02 升级为解析 tool_calls dict）
from core.prompt_builder import PromptBuilder  # Upgrade02 新增：构建 tools 参数
from core.compactor import compact_messages, needs_compaction  # Upgrade10 新增：对话历史压缩
from core.config_loader import load_config   # Upgrade18 新增：从 config.json 读取并发度配置
from core.queue_manager import queue_manager  # Upgrade23 新增：消息队列管理器
from core.hooks import hook_registry, HookEvent, HookContext  # Upgrade25：Hooks 事件体系
from agents.context_window_guard import ContextWindowGuard  # Step 65 新增：Context Window 保护
import time  # Step 74：用于计算工具执行延迟

# Step 74：结构化日志
from logging_ import get_logger  # 导入结构化日志获取函数

# 获取 Agent 模块的 logger
logger = get_logger("agent")


# 模块级 logger，用于记录工具并发执行的开始/完成日志
# 为什么用模块级：多个 Agent 实例共享同一 logger，避免每次创建实例都新建 logger
_logger = logging.getLogger(__name__)

# 最大执行轮数：一次用户消息最多触发 LLM 调用 10 轮
# 防止 LLM 一直输出工具调用但永不给出最终回复（行为异常）
MAX_LOOP_TURNS = 10


def _clean_thinking_tags(text: str) -> str:
    """
    清理 LLM 回复中的思考过程标签。

    MiniMax-M2.7 等模型会输出 ∝...∏（思考过程）标签，
    这些内容不应该展示给终端用户，需要在返回前过滤掉。

    支持的标签格式：
    - ∝...∏（MiniMax 思考标签）
    - udden_thought...udden_thought（部分模型的思考标签）
    - <thinking>...</thinking>（部分模型的思考标签）

    参数：
        text — 原始 LLM 回复文本

    返回：
        清理后的文本（移除思考标签及其内容）
    """
    # ∝ 思考标签的正则：匹配 ∝ 开头、∏ 结尾的任意内容（DOTALL 让 . 匹配换行）
    text = re.sub(r'∝.*?∏', '', text, flags=re.DOTALL)

    # <think>...</think> 标签（MiniMax 等模型的思考标签）
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)

    # <thinking>...</thinking> 标签（部分模型的思考标签）
    text = re.sub(r'<thinking>.*?</thinking>', '', text, flags=re.DOTALL)

    # 移除首尾空白（思考标签被删后可能留下空行）
    text = text.strip()

    return text


class Agent:
    """
    Agent 核心类，串联所有模块，实现「思考 -> 调用工具 -> 再思考」循环。

    Upgrade 03 变化：
    - 新增 _invoke_callback() 静态方法：统一处理同步和异步回调
    - run_turn() 和 stream_turn() 中所有 callback(...) 调用改为 await self._invoke_callback(...)

    Upgrade 02 变化：
    - 新增 prompt_builder 依赖：用于构建 OpenAI function calling 格式的 tools 参数
    - run() 改用原生 function calling：LLM 返回结构化 tool_calls，不再解析 XML
    - 工具结果消息格式改为 {"role": "tool", "tool_call_id": "..."}
    - 新增 stream_turn() 方法：流式版本，逐 token yield 文字，工具调用完后继续流式输出

    和 Session 的分工：
    - Session：持有完整的对话历史，知道从头到尾说了什么
    - Agent：拿到历史做单轮处理，不关心历史从哪来、存到哪里
    """

    def __init__(
        self,
        registry: ToolRegistry,         # 工具注册表，执行所有工具
        llm_client: LLMClient,          # LLM 客户端，发 API 请求（Upgrade02 改为 async）
        tool_parser: ToolParser,        # 解析 LLM 回复中的工具调用（Upgrade02 改为解析 dict）
        prompt_builder: PromptBuilder,  # Upgrade02 新增：构建 function calling 的 tools 参数
        skill_loader=None,              # Upgrade07 新增：SkillLoader 实例，用于斜杠命令路由（可选）
    ):
        self.registry = registry             # 存储工具注册表引用
        self.llm_client = llm_client         # 存储 LLM 客户端引用
        self.tool_parser = tool_parser       # 存储工具解析器引用
        self.prompt_builder = prompt_builder # Upgrade02 新增：存储 PromptBuilder 引用
        self._skill_loader = skill_loader    # Upgrade07 新增：存储 SkillLoader 引用（用于斜杠命令）

        # ── Upgrade18 新增：读取最大并发工具数量 ────────────────────────────
        # 从 config.json 读取 max_concurrent_tools，不存在时默认 5
        # 为什么在 __init__ 读取而不是每次调用时读：配置启动时固定，无需每次 I/O
        _cfg = load_config()  # config_loader 已是单例，多次调用不重复读磁盘
        _max_concurrent: int = _cfg.get("max_concurrent_tools", 5)  # 读取并发度，默认 5

        # asyncio.Semaphore：作为实例变量，跨多次工具调用共享同一个信号量
        # 为什么必须是实例变量而非局部变量：每次局部新建 Semaphore 等于每次都是新的"5通行证"
        # 计数不共享，并发限制形同虚设；实例变量才能在整个 Agent 生命周期内持续限流
        self._tool_sem = asyncio.Semaphore(_max_concurrent)

        # ── Upgrade25 新增：轮次计数器 ────────────────────────────────────────
        # 记录 Agent 执行的总轮次数，用于 AGENT_* 事件的 turn_index 字段
        self._turn_count = 0

        _logger.info(f"[agent] 并发工具执行初始化：max_concurrent_tools={_max_concurrent}")

        # ── Upgrade28 新增：启动时注册 Context Engine ───────────────────────────────
        # 从 config.json 读取各引擎的 options，带上配置参数注册
        # 为什么在 __init__ 里注册而不是模块顶层？
        # → 确保在 LLMClient / ToolRegistry 初始化完毕后再注册，避免依赖顺序问题
        _ctx_opts = _cfg.get("context_engine_options", {})  # 读取各引擎的配置选项

        # 注册 legacy 引擎（向后兼容引擎，始终注册）
        from core.legacy_context_engine import register_legacy_engine
        _legacy_opts = _ctx_opts.get("legacy", {})  # 读取 legacy 引擎专属配置
        register_legacy_engine(
            max_messages=_legacy_opts.get("max_messages", 50)  # 最大消息数，默认 50
        )

        # 注册 smart 引擎（FTS5 语义检索引擎）
        from core.smart_context_engine import register_smart_engine
        _smart_opts = _ctx_opts.get("smart", {})  # 读取 smart 引擎专属配置
        register_smart_engine(
            recent_k=_smart_opts.get("recent_k", 20),         # 始终保留最近几条，默认 20
            semantic_k=_smart_opts.get("semantic_k", 10),     # FTS5 检索补充条数，默认 10
            token_budget=_smart_opts.get("token_budget", 60000),  # token 预算，默认 60000
        )

        _logger.info("[agent] Context Engine 注册完成")

        # ── Step 65 新增：Context Window Guard 初始化 ─────────────────────────────
        # 三级保护：80% 警告 / 95% Compaction / 99% 截断
        # 从配置读取阈值，不存在时使用默认值
        _guard_cfg = _cfg.get("context_window_guard", {})  # 读取 guard 配置块
        self._context_guard = ContextWindowGuard(
            model=_cfg.get("llm", {}).get("primary", {}).get("model", "default"),  # 模型名
            warn_threshold=_guard_cfg.get("warn_threshold", 0.80),    # 警告阈值
            compact_threshold=_guard_cfg.get("compact_threshold", 0.95),  # Compaction 阈值
            truncate_threshold=_guard_cfg.get("truncate_threshold", 0.99),  # 截断阈值
        )
        # 如果配置中禁用了 guard，设置标志
        self._context_guard_enabled = _guard_cfg.get("enabled", True)  # 默认启用

        # ── Upgrade41 新增：向 Agent 注册中心注册自己 ─────────────────────────────
        # 让 agents_list 工具能查询到此 Agent 的存在
        from core.agent_registry import AgentRegistry  # 延迟导入，避免循环依赖
        _agent_name = _cfg.get("agent_name", "main")       # 从配置读取 Agent 名称，默认 main
        _agent_desc = _cfg.get("agent_description", "主 Agent")  # 从配置读取描述
        _model = _cfg.get("llm", {}).get("primary", {}).get("model", "")  # 从配置读取模型名
        AgentRegistry.get_instance().register(
            name=_agent_name,
            description=_agent_desc,
            model=_model,
        )
        _logger.info(f"[agent] 已注册到 AgentRegistry: name={_agent_name}")

    @staticmethod
    async def _invoke_callback(callback, *args) -> None:
        """
        统一执行回调，兼容同步和异步两种回调函数。

        为什么需要这个方法？
        → Upgrade02 的回调（如 session.add_assistant_message）是普通同步函数
        → Upgrade03 新增写盘回调（flush_session）是 async 函数
        → 调用方（Gateway）不需要关心回调是同步还是异步，统一用这个方法调用
        → inspect.iscoroutinefunction() 在运行时判断函数类型，自动选择调用方式

        参数：
            callback: 要调用的函数（同步或 async），传 None 时跳过
            *args:    传给 callback 的参数
        """
        if callback is None:
            return  # 没有回调，直接跳过，不报错
        if inspect.iscoroutinefunction(callback):
            await callback(*args)  # async 函数：await 等待完成
        else:
            callback(*args)        # 同步函数：直接调用

    async def run(
        self,
        messages: list[dict],
        on_assistant_message=None,
        on_tool_result=None,
        on_compaction=None,  # Upgrade10 新增：compaction 回调
        session_id: str = "default",  # [Upgrade22 新增] 透传给 llm_client，用于 thinking 日志文件命名
    ) -> str:
        """
        异步处理单轮对话，返回 Agent 的最终文字回复。

        Upgrade03 变化：
        - 所有 callback(...) 调用改为 await self._invoke_callback(callback, ...)
        - 支持传入 async 回调函数（如 flush_session）

        Upgrade02 变化：
        - LLM 调用改为 await self.llm_client.chat()（async，不再用 to_thread 包装）
        - 传入 tools 参数开启原生 function calling
        - 工具调用解析改为 self.tool_parser.parse(assistant_message)（传 dict 而非 str）
        - 工具结果消息格式改为 {"role": "tool", "tool_call_id": "..."}

        Upgrade23 变化：
        - 新增消息队列检查点（steer/interrupt）
        - 管理 agent_running 运行状态

        Upgrade25 变化：
        - 触发 AGENT_STARTED / AGENT_FINISHED / AGENT_ERROR 事件
        - 新增 turn_count 轮次计数

        参数：
            messages:             完整消息历史（由 Session 提供），包含 system + 历史
                                  最后一条应该是用户刚发的 user 消息
            on_assistant_message: 可选回调，签名 fn(content)
                                  每当 Agent 产生 assistant 消息时调用（追加到 Session）
                                  Upgrade02：传入 dict（含 tool_calls 字段）
            on_tool_result:       可选回调，签名 fn(content)
                                  每当工具执行完毕时调用（把结果追加到 Session）
                                  Upgrade02：传入 dict（含 tool_call_id 字段）
            on_compaction:        Upgrade10 新增：可选回调，签名 fn(messages)
                                  当对话历史被压缩时调用，传入压缩后的 messages 列表

        返回：
            Agent 的最终文字回复（不含工具调用的那条 assistant 消息内容）
        """
        # Upgrade23：获取会话实例并标记 agent 开始运行
        from core.session_manager import get_session_manager
        session_manager = get_session_manager()
        session = await session_manager.get_or_create(session_id)
        session.agent_running = True  # 标记 agent 开始运行

        # ── Upgrade25：触发 AGENT_STARTED ───────────────────────────────────────
        start_ctx = HookContext(
            event=HookEvent.AGENT_STARTED,
            session_id=session_id,
            turn_index=self._turn_count,  # 当前轮次
        )
        await hook_registry.emit(HookEvent.AGENT_STARTED, start_ctx)

        try:
            # 调用实际执行逻辑
            result = await self._run_impl(
                messages=messages,
                on_assistant_message=on_assistant_message,
                on_tool_result=on_tool_result,
                on_compaction=on_compaction,
                session_id=session_id,
                session=session,
            )

            # ── Upgrade25：触发 AGENT_FINISHED ───────────────────────────────────
            finish_ctx = HookContext(
                event=HookEvent.AGENT_FINISHED,
                session_id=session_id,
                turn_index=self._turn_count,  # 当前轮次
            )
            await hook_registry.emit(HookEvent.AGENT_FINISHED, finish_ctx)

            return result
        except Exception as e:
            # ── Upgrade25：触发 AGENT_ERROR ───────────────────────────────────────
            error_ctx = HookContext(
                event=HookEvent.AGENT_ERROR,
                session_id=session_id,
                turn_index=self._turn_count,  # 当前轮次
                agent_error=e,  # 异常对象
            )
            await hook_registry.emit(HookEvent.AGENT_ERROR, error_ctx)
            raise  # 继续抛出异常，不吃掉
        finally:
            # Upgrade23：无论正常/异常，清除运行标志
            session.agent_running = False
            _logger.info(f"[Agent] session {session_id} 运行结束，agent_running 已重置")

            # ── Upgrade25：轮次计数加 1 ─────────────────────────────────────────
            self._turn_count += 1

    async def _run_impl(
        self,
        messages: list[dict],
        on_assistant_message=None,
        on_tool_result=None,
        on_compaction=None,
        session_id: str = "default",
        session=None,  # Upgrade23 新增：传入 session 实例
    ) -> str:
        """
        Upgrade23 新增：run 的实际实现，被 run 包装以管理运行状态
        """
        # 重置循环检测器，清除上一轮的调用计数，防止污染本轮
        self.registry.reset_loop_detector()

        # ── Upgrade07 新增：斜杠命令识别（#25）──────────────────────────────
        # 检查最后一条消息是否是以 / 开头的斜杠命令
        if self._skill_loader and messages:
            last_msg = messages[-1]  # 取最后一条消息（应该是用户刚发的）
            user_text = ""  # 初始化用户文本
            # 从最后一条消息中提取用户文本（兼容 dict 和 str 两种格式）
            if isinstance(last_msg, dict) and last_msg.get("role") == "user":
                user_text = last_msg.get("content", "")  # dict 格式取 content 字段
            elif isinstance(last_msg, str):
                user_text = last_msg  # 字符串格式直接使用

            if user_text.startswith("/"):  # 检测到斜杠命令前缀
                # 解析命令：'/weather 北京' → command='weather', arg='北京'
                parts = user_text[1:].split(" ", 1)        # 去掉 / 前缀后按空格分割
                command = parts[0].strip()                  # 斜杠后第一个词是命令名
                arg = parts[1].strip() if len(parts) > 1 else ""  # 命令后的参数（可能为空）

                # 查找对应 user-invocable Skill
                skill = self._skill_loader.get_slash_skill(command)
                if skill and skill.meta.user_invocable:     # Skill 存在且标记为可直接调用
                    if skill.tool_schemas:                  # Skill 有注册工具
                        # 取 Skill 第一个工具的名称，构造工具调用
                        first_schema = skill.tool_schemas[0]
                        # 兼容两种 schema 格式：嵌套 function 格式和扁平格式
                        if "function" in first_schema:
                            first_tool = first_schema["function"]["name"]  # OpenAI function calling 格式
                        else:
                            first_tool = first_schema.get("name", "")      # 扁平格式
                        # 直接执行工具，不走 LLM（斜杠命令的核心价值：跳过 LLM 直接调用）
                        result = await self.registry.execute(first_tool, {"query": arg})
                        return str(result)                  # 直接返回工具结果字符串
                    else:
                        return f"Skill '{command}' 没有注册工具，无法执行"

        # ── 正常 LLM 多轮对话流程（原有逻辑，不变）───────────────────────────

        # ── Upgrade28 新增：通过 Context Engine 组装上下文（替换原来的 messages[-N:] 截取）──
        # 从 config.json 读取引擎 ID，通过注册表获取引擎实例
        _cfg_for_engine = load_config()  # 读取配置（config_loader 是单例，不重复 I/O）
        _engine_id = _cfg_for_engine.get("context_engine", "legacy")  # 默认 legacy 保持向后兼容

        # 提取当前用户 prompt（用于 smart 引擎的语义检索）
        # 取 messages 最后一条 user 消息的内容；找不到时传 None（引擎会跳过语义检索）
        _user_prompt: Optional[str] = None
        for _m in reversed(messages):  # 从末尾往前找，取最近一条 user 消息
            if _m.get("role") == "user":
                _user_prompt = _m.get("content") if isinstance(_m.get("content"), str) else None
                break

        from core.context_registry import get_context_registry  # 延迟导入，避免循环依赖
        _engine = get_context_registry().resolve(_engine_id)    # 获取引擎实例（带 fallback）

        # 调用 assemble：引擎根据策略选出要发给 LLM 的消息列表
        _assemble_result = await _engine.assemble(
            session_id=session_id,    # 当前会话 ID，smart 引擎用于 FTS5 查询
            messages=messages,        # 完整消息历史（由 SessionManager 提供）
            prompt=_user_prompt,      # 当前用户输入，smart 引擎用于语义检索
        )

        # 在函数内部维护当前轮次的 messages 副本
        # Upgrade28：current_messages 现在来自 engine.assemble，不再是 messages[-N:]
        # 为什么用副本（copy）？-> 后续会 append assistant/tool 消息，不能改 assemble 的结果
        current_messages = list(_assemble_result.messages)  # 转为新列表，保证是副本

        _logger.debug(
            f"[agent] Context Engine '{_engine_id}' 组装完成: "
            f"{len(messages)} 条历史 → {len(current_messages)} 条上下文"
        )

        # ── Step 65 新增：Context Window Guard 检查 ─────────────────────────────
        # 在调用 LLM 前检查 token 用量，防止对话历史撑爆上下文窗口
        if self._context_guard_enabled:
            guard_result = self._context_guard.check(current_messages)

            # 根据检查结果采取行动
            if guard_result.action == "compact":
                # 触发 Compaction（压缩对话历史）
                _logger.warning(f"[ContextGuard] {guard_result.ratio:.0%} 已用，触发 Compaction")
                try:
                    # 尝试使用已有的 compaction 功能压缩
                    if needs_compaction(current_messages):
                        current_messages = compact_messages(current_messages)
                        _logger.info("[ContextGuard] Compaction 完成")
                except Exception as e:
                    _logger.error(f"[ContextGuard] Compaction 失败: {e}，降级为截断")
                    current_messages = guard_result.messages  # 使用截断的消息

            elif guard_result.action == "truncate":
                # 紧急截断
                _logger.error(f"[ContextGuard] {guard_result.ratio:.0%} 已用，执行紧急截断")
                current_messages = guard_result.messages

            # 如果有警告，注入到最后一条 user 消息
            if guard_result.warning:
                # 找到最后一条 user 消息，追加警告提示
                for i in range(len(current_messages) - 1, -1, -1):
                    if current_messages[i].get("role") == "user":
                        # 复制消息避免修改原始引用
                        current_messages[i] = current_messages[i].copy()
                        content = current_messages[i].get("content", "")
                        if isinstance(content, str):
                            current_messages[i]["content"] = (
                                content + f"\n\n[系统提示] {guard_result.warning}"
                            )
                        break

            # 记录 token 使用情况
            if guard_result.action != "ok":
                _logger.info(
                    f"[ContextGuard] token 使用: {guard_result.current_tokens:,}/{guard_result.max_tokens:,} "
                    f"({guard_result.ratio:.0%}), action={guard_result.action}"
                )
        # ── Context Window Guard 检查结束 ───────────────────────────────────────

        # 构建 OpenAI function calling 格式的 tools 参数
        # 从注册表获取所有工具定义，由 PromptBuilder 转换为 API 格式
        tools = self.prompt_builder.build_tools(
            self.registry.get_definitions()   # 获取所有已注册工具的 ToolDefinition 列表
        )

        # ── 核心执行循环：最多跑 MAX_LOOP_TURNS 轮 ─────────────────────
        for turn in range(MAX_LOOP_TURNS):

            # Upgrade02：直接 await 异步 LLM 调用，传入 tools 参数开启 function calling
            # LLMClient.chat() 返回 dict：{"role": "assistant", "content": "...", "tool_calls": [...]}
            # [Upgrade22 修改] 传入 session_id，让 llm_client 能把 thinking 日志写到正确的文件
            # [Upgrade32 修改] 传入 session.fast_mode，让 llm_client 在 fast mode 生效时跳过 thinking
            assistant_message = await self.llm_client.chat(
                current_messages,
                tools=tools,          # 传入工具定义，让 LLM 知道有哪些工具可以调用
                session_id=session_id,  # [Upgrade22 新增] 透传 session_id，用于 thinking 日志命名
                session_fast_mode=session.fast_mode if session else None,  # [Upgrade32] 透传 session 级 fast_mode 开关
            )

            # [Upgrade22 新增] 如果 LLM 启用了 thinking，把推理内容前 200 字记录到 debug 日志
            # _last_thinking_buffer 由 llm_client 内部在流式路径设置；非流式路径 thinking 已写进日志
            # 这里用 getattr 安全读取，避免因属性不存在而崩溃
            _thinking_preview = getattr(self.llm_client, "_last_thinking_buffer", "")
            if not _thinking_preview:
                # 非流式路径 thinking 已在 llm_client.chat() 内部写日志，这里只记 content 级别的预览
                # 为了让 agent 层也能感知，从 response 里读不到 thinking（已被消费），改用 _thinking_provider 判断
                pass  # 非流式 thinking 日志已在 llm_client 内部处理，无需重复记录
            if self.llm_client._should_use_thinking():
                _logger.debug(
                    f"[Thinking] provider={self.llm_client._thinking_provider}，"
                    f"level={self.llm_client.thinking_level}，session={session_id}"
                )

            # 清理思考标签（MiniMax-M2.7 等模型输出的 ∝...∏ 标签）
            if assistant_message.get("content"):
                assistant_message["content"] = _clean_thinking_tags(
                    assistant_message["content"]
                )

            # 把 assistant 消息追加到本地副本（让下一轮 LLM 能看到自己刚说的话）
            current_messages.append(assistant_message)

            # 通过回调通知 Session：产生了一条 assistant 消息
            # Upgrade03：改为 await self._invoke_callback，支持 async 回调
            await self._invoke_callback(on_assistant_message, assistant_message)

            # Upgrade02：用新的 ToolParser 解析 assistant 消息 dict
            # 不再从文本中用正则提取，而是直接读取结构化的 tool_calls 字段
            parse_result = self.tool_parser.parse(assistant_message)

            if not parse_result.has_tool_calls:
                # 没有工具调用 -> LLM 直接给出文字回复，本轮结束
                result = assistant_message.get("content", "")

                # ── Upgrade23 新增：agent 结束后检查 followup 队列 ─────────────────────
                await self._process_followup_queue(session_id)

                return result

            # ── Upgrade23 新增：steer 检查点（每次工具执行前检查转向请求）────────────
            queue = queue_manager.get_or_create(session_id)
            steer_msg = queue.peek_steer()
            if steer_msg:
                # 消费 steer 消息，把新指令注入 messages
                consumed = queue.consume_steer()
                current_messages.append({
                    "role": "user",
                    "content": f"[用户新指令，请转向处理] {consumed.content}"
                })
                _logger.info(f"[Agent] session {session_id} 检测到 steer 请求，已转向处理")
                break  # 跳出工具循环，重新调 LLM（携带新指令）

            # ── Upgrade23 新增：interrupt 检查点（steer 之后检查中断请求）────────────
            if session and session.interrupt_requested:
                session.interrupt_requested = False  # 清除中断标志
                interrupt_msg = queue.consume_steer()
                _logger.info(f"[Agent] session {session_id} 检测到中断请求，终止当前任务")
                if interrupt_msg:
                    await self._handle_interrupt(session_id, interrupt_msg)
                return "[任务已中断] 用户请求中断当前任务"

            # ── Upgrade18：并发执行工具调用（带 Semaphore 限流 + 日志）───────────────

            async def _run_one_tool_run(tc) -> str:
                """
                执行单个工具调用（run() 方法专用），Semaphore 限流。
                async with self._tool_sem 表示：拿到信号量才能运行；
                信号量满了就等，有空位再继续，防止大批工具同时发请求。
                """
                tool_name = tc.name  # 工具名，用于日志记录
                async with self._tool_sem:   # 进入限流区：最多 max_concurrent_tools 个工具同时执行
                    _logger.debug(f"[tool_runner] 开始执行工具：{tool_name}")  # 工具开始时记录，可观察并发
                    start_time = asyncio.get_event_loop().time()  # 记录开始时间，计算耗时
                    
                    # Step 74：记录工具调用开始（结构化日志）
                    logger.info("tool_call_start", extra={
                        "event": "tool_call_start",
                        "log_module": "agent",
                        "tool_name": tool_name,
                        "session_id": session_id,
                    })
                    
                    # Upgrade21：注入 llm_client 和 tool_registry 到 context，供 spawn_agent 使用
                    context = self.registry.get_context()  # 获取当前 context（可能已有 channel_adapter 等）
                    context["llm_client"] = self.llm_client  # 注入 LLM 客户端，供子代理创建时使用
                    context["tool_registry"] = self.registry  # 注入工具注册表，供子代理共享工具
                    context["session_id"] = session_id  # [Upgrade32] 注入 session_id，供 set_fast_mode 工具获取当前会话
                    self.registry.set_context(context)  # 更新 context
                    
                    try:
                        result = await self.registry.execute(tc.name, tc.args)  # 调用注册表执行工具
                        _ok = True
                    except Exception as e:
                        result = str(e)
                        _ok = False
                    
                    elapsed = asyncio.get_event_loop().time() - start_time  # 计算执行耗时
                    _logger.debug(f"[tool_runner] 工具完成：{tool_name}，耗时 {elapsed:.2f}s")  # 完成时记录耗时
                    
                    # Step 74：记录工具调用完成（结构化日志）
                    logger.info("tool_call", extra={
                        "event": "tool_call",
                        "log_module": "agent",
                        "tool_name": tool_name,
                        "session_id": session_id,
                        "result_ok": _ok,
                        "latency_ms": int(elapsed * 1000),
                    })
                    
                    return result  # 返回工具结果字符串

            # asyncio.gather 并发提交所有工具任务
            # return_exceptions=True：某个工具出错不中断整体，异常对象作为结果返回
            # 这样 LLM 能看到哪个工具失败，可在下一轮重试，而不是整轮崩掉
            raw_results = await asyncio.gather(
                *[_run_one_tool_run(tc) for tc in parse_result.tool_calls],
                return_exceptions=True,  # 异常不中断整体，以异常对象形式出现在结果列表中
            )

            # 把异常结果转为可读错误字符串，正常结果直接保留
            results = []
            for i, r in enumerate(raw_results):
                if isinstance(r, BaseException):
                    # 工具出错：转成友好错误字符串，让 LLM 能理解哪个工具出错了
                    tc = parse_result.tool_calls[i]  # 取对应的 ToolCall 对象
                    error_msg = f"[{tc.name}] 执行异常：{type(r).__name__}: {r}"  # 构建错误消息
                    _logger.error(f"[tool_runner] {error_msg}")  # 记录到日志供排查
                    results.append(error_msg)  # 错误消息作为工具结果返回给 LLM
                else:
                    results.append(r)  # 正常结果直接追加

            # Upgrade02：工具结果消息改为标准 OpenAI tool role 格式
            # 每个工具调用对应一条 {"role": "tool", "tool_call_id": "...", "content": "..."}
            for tc, result in zip(parse_result.tool_calls, results):
                tool_msg = {
                    "role": "tool",              # 固定 role = "tool"（OpenAI 规定）
                    "tool_call_id": tc.call_id,  # 对应 LLM 发起的 tool_call 的 id
                    "content": str(result),      # 工具执行结果字符串
                }

                # 追加到本地副本（供 LLM 下一轮读取，关联 tool_call_id 与结果）
                current_messages.append(tool_msg)

                # 通过回调通知 Session：产生了工具执行结果
                # Upgrade03：改为 await self._invoke_callback，支持 async 回调
                await self._invoke_callback(on_tool_result, tool_msg)

            # ── Upgrade10 新增：Loop CRITICAL 联动 compaction ──────────────────────
            # 检查工具执行后是否触发 compaction（由 LoopDetector 在 CRITICAL/BREAKER 时设置）
            if self.registry.needs_compaction:
                import logging
                logging.getLogger(__name__).warning(
                    "Loop CRITICAL 触发 Compaction"
                )
                # ── Upgrade28 新增：先询问 Context Engine 是否需要压缩 ──────────────
                # _engine 和 _engine_id 在 assemble 阶段已初始化（本轮循环前已赋值）
                # 调用 compact() 让引擎判断是否需要自己处理压缩，还是委托给运行时
                _compact_result = await _engine.compact(
                    session_id=session_id,   # 当前会话 ID
                    force=True,              # Loop CRITICAL 触发，强制压缩
                )
                # 判断引擎是否委托给运行时（legacy/smart 都是 delegated_to_runtime）
                # 如果引擎自己处理了压缩（未来自定义引擎可能实现），则跳过原有逻辑
                if _compact_result.reason == "delegated_to_runtime":
                    # Legacy / Smart 引擎委托给 agent 原有 compaction 流程
                    # 继续执行原来的 compact_messages() 函数
                    compacted_messages, did_compact = await compact_messages(
                        current_messages,
                        self.llm_client,
                        reason="loop_critical"
                    )
                    if did_compact:
                        current_messages = compacted_messages
                        # 通知外部（Session/Gateway）更新 messages
                        await self._invoke_callback(on_compaction, compacted_messages)
                        logging.getLogger(__name__).info(
                            "对话历史已自动压缩（Loop CRITICAL 触发）"
                        )
                else:
                    # 引擎自己处理了压缩（未来自定义引擎使用），记录日志
                    logging.getLogger(__name__).info(
                        f"[agent] Context Engine '{_engine_id}' 自主完成压缩，"
                        f"compacted={_compact_result.compacted}"
                    )

            # 本轮结束，进入下一轮（LLM 看到工具结果后继续思考）

        # 超出最大轮数仍未得到纯文字回复
        result = (
            f"[超出最大循环轮数 {MAX_LOOP_TURNS}] "
            "Agent 未能在限制内完成任务，请重新描述需求或简化请求。"
        )

        # ── Upgrade23 新增：agent 结束后检查 followup 队列 ────────────────────────
        await self._process_followup_queue(session_id)

        return result

    async def _process_followup_queue(self, session_id: str) -> None:
        """
        Upgrade23 新增：检查并处理 followup 队列中的下一条消息
        如果队列中有待处理消息，自动调用 run_turn 处理
        """
        queue = queue_manager.get_or_create(session_id)
        next_msg = queue.dequeue_next()
        if next_msg:
            _logger.info(f"[Agent] session {session_id} 自动处理 followup 消息: {next_msg.message_id}")
            # 获取 session 实例
            from core.session_manager import get_session_manager
            session_manager = get_session_manager()
            session = await session_manager.get_or_create(session_id)
            # 追加消息到 session
            session.add_user_message(next_msg.content)
            await session_manager.flush_session(session)
            # 递归调用 run 处理下一条消息
            await self.run(
                messages=session.get_messages(),
                session_id=session_id
            )

    async def _handle_interrupt(self, session_id: str, interrupt_msg) -> None:
        """
        Upgrade23 新增：处理中断请求
        可以在这里添加中断后的清理逻辑
        """
        _logger.info(f"[Agent] session {session_id} 处理中断: {interrupt_msg.content[:50]}...")
        # 中断后的处理逻辑（如保存状态、发送通知等）
        # 目前只是记录日志，后续可扩展

    async def stream_turn(
        self,
        messages: list[dict],
        session_id: str = "default",  # [Upgrade22 新增] 透传给 llm_client，用于 thinking 日志命名
    ) -> AsyncIterator[dict]:
        """
        流式版本的 run：逐 token yield 文字内容，工具调用完成后继续 yield 后续文字。

        yield 格式：
          {"type": "text_delta",  "delta": "你好"}      <- 文字 token（实时推送给前端）
          {"type": "tool_start",  "tool_name": "echo"}  <- 工具开始执行（前端可以显示 loading）
          {"type": "tool_end",    "tool_name": "echo", "result": "..."} <- 工具完成
          {"type": "done"}                               <- 本轮全部完成

        为什么要单独写这个方法，而不是在 run 里加 stream 参数？
        -> run 是非流式的，一次性返回完整结果，用于 Channel 渠道（钉钉消息发完整回复）。
          stream_turn 是流式的，逐步 yield，用于 WebSocket 连接（Web UI 实时显示）。
          两种场景需求不同，分开方法更清晰，不互相干扰。
        """
        # 构建 OpenAI function calling 格式的 tools 参数
        tools = self.prompt_builder.build_tools(
            self.registry.get_definitions()   # 获取所有已注册工具的 ToolDefinition 列表
        )

        # [Upgrade32 新增] 获取 session 实例，读取 fast_mode 开关供 stream_chat 使用
        from core.session_manager import get_session_manager  # 延迟导入，避免循环依赖
        _stream_session_mgr = get_session_manager()           # 获取 SessionManager 单例
        _stream_session = _stream_session_mgr.get_session(session_id)  # 查找 session（可能为 None）
        _session_fast_mode = _stream_session.fast_mode if _stream_session else None  # 取 fast_mode 值

        # 流式调用 LLM
        full_content = ""             # 缓存完整文字内容
        pending_tool_calls = []       # 收集本轮所有工具调用，流结束后一并执行

        # thinking 标签过滤状态机：
        # 流式模式下 <think>...</think> 是逐 token 到达的，单个 delta 匹配不到完整标签。
        # 用状态机跟踪：遇到 < 开始缓冲，判断是否是 <think> 开头；
        # 在 <think> 和 </think> 之间的内容全部丢弃。
        in_think_block = False   # 当前是否在 <think>...</think> 块内
        tag_buffer = ""          # 缓冲区：暂存可能是标签的字符片段

        # [Upgrade22 修改] 传入 session_id，让 llm_client 能把 thinking 日志写到正确的文件
        # [Upgrade32 修改] 传入 session_fast_mode，让 llm_client 在 fast mode 生效时跳过 thinking
        async for event in self.llm_client.stream_chat(messages, tools=tools,
                                                       session_id=session_id,
                                                       session_fast_mode=_session_fast_mode):
            if event["type"] == "text_delta":
                delta = event["delta"]

                # 逐字符处理，过滤 <think>...</think> 块
                output = ""   # 本次 delta 最终要 yield 的文字
                for ch in delta:
                    if in_think_block:
                        # 在 think 块内：所有字符都丢弃，只监听 </think> 结束标签
                        tag_buffer += ch
                        if tag_buffer.endswith("</think>"):
                            # think 块结束，清空缓冲，切回正常模式
                            in_think_block = False
                            tag_buffer = ""
                    elif tag_buffer:
                        # 有缓冲（之前遇到了 < 字符，正在判断是否是 <think> 标签）
                        tag_buffer += ch
                        if tag_buffer == "<think>"[:len(tag_buffer)]:
                            # 目前还像是 <think> 标签的前缀，继续缓冲
                            if tag_buffer == "<think>":
                                # 确认是 <think> 标签，进入 think 块模式
                                in_think_block = True
                                tag_buffer = ""
                        else:
                            # 不是 <think> 标签（比如 <tool> 等其他内容），把缓冲内容全部输出
                            output += tag_buffer
                            tag_buffer = ""
                    elif ch == "<":
                        # 遇到 < 字符，开始缓冲，判断是否是 <think> 标签
                        tag_buffer = "<"
                    else:
                        # 普通字符，直接输出
                        output += ch

                if output:
                    yield {"type": "text_delta", "delta": output}

            elif event["type"] == "tool_call":
                # 工具调用：先通知前端（显示 loading），然后收集等待执行
                tc_dict = event["tool_call"]   # 完整的 tool_call dict
                yield {"type": "tool_start", "tool_name": tc_dict["function"]["name"]}
                pending_tool_calls.append(tc_dict)   # 存起来等流结束后执行

            elif event["type"] == "done":
                # 保存完整文字内容，并过滤 thinking 标签
                full_content = _clean_thinking_tags(event["full_content"])

        # 流结束，执行所有工具调用（如果有的话）
        if pending_tool_calls:
            # 把 assistant 消息（含 tool_calls）追加到 messages
            assistant_msg = {
                "role": "assistant",
                "content": full_content,              # 文字部分（可能为空）
                "tool_calls": pending_tool_calls,     # 工具调用列表
            }
            messages.append(assistant_msg)   # 追加到消息历史

            # 解析 tool_calls（统一用 ToolParser 解析，获取 ToolCall 对象列表）
            parse_result = self.tool_parser.parse(assistant_msg)

            # ── Upgrade18：并发执行所有工具（带 Semaphore 限流 + 日志）────────────────

            async def _run_one_tool_stream(tc) -> str:
                """
                执行单个工具调用（stream_turn 方法专用），Semaphore 限流。
                与 run() 里的 _run_one_tool_run 逻辑相同，单独定义避免闭包嵌套混乱。
                """
                tool_name = tc.name  # 工具名，用于日志记录
                async with self._tool_sem:   # 进入限流区：最多 max_concurrent_tools 个工具同时执行
                    _logger.debug(f"[tool_runner] 开始执行工具：{tool_name}")  # 工具开始时记录
                    start_time = asyncio.get_event_loop().time()  # 记录开始时间
                    # Upgrade21：注入 llm_client 和 tool_registry 到 context，供 spawn_agent 使用
                    context = self.registry.get_context()  # 获取当前 context
                    context["llm_client"] = self.llm_client  # 注入 LLM 客户端
                    context["tool_registry"] = self.registry  # 注入工具注册表
                    context["session_id"] = session_id  # [Upgrade32] 注入 session_id，供 set_fast_mode 工具获取当前会话
                    self.registry.set_context(context)  # 更新 context
                    result = await self.registry.execute(tc.name, tc.args)  # 调用注册表执行工具
                    elapsed = asyncio.get_event_loop().time() - start_time  # 计算执行耗时
                    _logger.debug(f"[tool_runner] 工具完成：{tool_name}，耗时 {elapsed:.2f}s")  # 完成时记录
                    return result  # 返回工具结果字符串

            # asyncio.gather 并发提交所有工具任务
            # return_exceptions=True：某个工具出错不中断整体，其他工具结果正常返回
            raw_results = await asyncio.gather(
                *[_run_one_tool_stream(tc) for tc in parse_result.tool_calls],
                return_exceptions=True,  # 异常不中断整体，以异常对象形式出现在结果列表中
            )

            # 把异常结果转为可读错误字符串，正常结果直接保留
            results = []
            for i, r in enumerate(raw_results):
                if isinstance(r, BaseException):
                    # 工具出错：转成友好错误字符串，让 LLM 理解哪个工具出错了
                    tc = parse_result.tool_calls[i]  # 取对应的 ToolCall 对象
                    error_msg = f"[{tc.name}] 执行异常：{type(r).__name__}: {r}"  # 构建错误消息
                    _logger.error(f"[tool_runner] {error_msg}")  # 记录到日志供排查
                    results.append(error_msg)  # 错误消息作为工具结果返回给 LLM
                else:
                    results.append(r)  # 正常结果直接追加

            # 把工具结果追加到 messages，通知前端工具完成
            for tc, result in zip(parse_result.tool_calls, results):
                messages.append({
                    "role": "tool",              # 标准 OpenAI tool role
                    "tool_call_id": tc.call_id,  # 关联工具调用 ID
                    "content": str(result),      # 工具执行结果
                })
                # yield 工具完成事件，前端可以隐藏 loading 并显示结果
                yield {"type": "tool_end", "tool_name": tc.name, "result": str(result)}

            # 工具执行完后，继续流式调用 LLM 获取最终回复（递归调用）
            # [Upgrade22 修改] 传入 session_id，保证递归调用的 thinking 日志文件名一致
            async for event in self.stream_turn(messages, session_id=session_id):
                yield event
            return   # 递归调用完后直接返回，不再 yield done

        yield {"type": "done"}   # 没有工具调用，直接结束
