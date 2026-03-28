"""
agent.py — Agent 核心执行循环
Step 10：Agent 不再持有 messages 列表，改为接受外部传入的 messages（由 Session 管理）
         新增 run() 方法，作为单轮处理接口；保留 chat() 作为独立命令行兼容接口
Step 16：新增 _clean_thinking_tags() 函数，过滤 LLM 的思考过程标签（如 MiniMax 的 ∝...∏）
"""

import re  # 正则表达式，用于过滤思考标签

from core.tool_registry import ToolRegistry  # 工具注册表，执行工具并做循环检测
from core.llm_client import LLMClient        # LLM 客户端，向大模型发请求
from core.tool_parser import ToolParser      # 工具调用解析器，从 LLM 文本中提取工具调用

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
    - <think>...</think>（部分模型的思考标签）
    - <thinking>...</thinking>（部分模型的思考标签）

    参数：
        text — 原始 LLM 回复文本

    返回：
        清理后的文本（移除思考标签及其内容）
    """
    # ∝ 思考标签的正则：匹配 ∝ 开头、∏ 结尾的任意内容（DOTALL 让 . 匹配换行）
    text = re.sub(r'∝.*?∏', '', text, flags=re.DOTALL)

    # <think>...</think> 标签
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)

    # <thinking>...</thinking> 标签
    text = re.sub(r'<thinking>.*?</thinking>', '', text, flags=re.DOTALL)

    # 移除首尾空白（思考标签被删后可能留下空行）
    text = text.strip()

    return text


class Agent:
    """
    Agent 核心类，串联所有模块，实现「思考 → 调用工具 → 再思考」循环。

    Step 10 变化：
    - 不再持有 self.messages 和 self.system_prompt
    - 新增 run(messages) 方法：接受完整 messages（含历史），返回最终回复文本
    - run() 内部产生的新消息（assistant 回复、tool 结果）通过回调写回 Session
    - 保留 chat() 方法用于简单的命令行场景（内部创建临时 messages 列表）

    和 Session 的分工：
    - Session：持有完整的对话历史，知道从头到尾说了什么
    - Agent：拿到历史做单轮处理，不关心历史从哪来、存到哪里
    """

    def __init__(
        self,
        registry: ToolRegistry,   # 工具注册表，执行所有工具
        llm_client: LLMClient,    # LLM 客户端，发 API 请求
        tool_parser: ToolParser,  # 解析 LLM 回复中的工具调用
    ):
        self.registry = registry
        self.llm_client = llm_client
        self.tool_parser = tool_parser
        # Step 10：不再持有 messages 和 system_prompt，它们归 Session 管理

    def run(
        self,
        messages: list[dict],
        on_assistant_message=None,
        on_tool_result=None,
    ) -> str:
        """
        处理单轮对话，返回 Agent 的最终文字回复。

        参数：
            messages:             完整消息历史（由 Session 提供），包含 system + 历史
                                  最后一条应该是用户刚发的 user 消息
            on_assistant_message: 可选回调，签名 fn(content: str)
                                  每当 Agent 产生 assistant 消息时调用（追加到 Session）
            on_tool_result:       可选回调，签名 fn(content: str)
                                  每当工具执行完毕时调用（把结果追加到 Session）

        返回：
            Agent 的最终文字回复（不含工具调用的那条 assistant 消息内容）

        设计说明：
        - 为什么用回调而不是直接返回新消息列表？
          → 回调让 Agent 和 Session 解耦：Agent 不需要知道 Session 的接口
          → 执行过程中途产生的消息（如多轮工具调用中间的 assistant 消息）可以实时写入 Session
          → 如果返回列表，调用方要等 run() 全部完成才能保存，中途崩溃会丢失部分历史
        """
        # 重置循环检测器，清除上一轮的调用计数，防止污染本轮
        self.registry.reset_loop_detector()

        # 在函数内部维护当前轮次的 messages 副本
        # 为什么用副本？→ 不修改 Session 传进来的原始 messages，只往副本追加
        # Session 通过回调来更新自己的 messages，而不是靠 Agent 直接修改
        current_messages = messages.copy()

        # ── 核心执行循环：最多跑 MAX_LOOP_TURNS 轮 ─────────────────────
        for turn in range(MAX_LOOP_TURNS):

            # 发送完整消息历史给 LLM，拿回文字回复
            llm_response = self.llm_client.chat(current_messages)

            # 清理思考标签（MiniMax-M2.7 等模型输出的 ∝...∏ 标签）
            # 在追加到 messages 之前清理，确保：
            # 1. Session 存储的消息干净
            # 2. 工具解析不受干扰
            # 3. 最终返回给用户的消息干净
            cleaned_response = _clean_thinking_tags(llm_response)

            # 把清理后的 LLM 回复追加到本地副本（让下一轮 LLM 能看到自己刚说的话）
            current_messages.append({
                "role": "assistant",
                "content": cleaned_response,
            })

            # 通过回调通知 Session：产生了一条 assistant 消息（存储清理后的内容）
            if on_assistant_message:
                on_assistant_message(cleaned_response)

            # 尝试解析 LLM 回复中的工具调用
            tool_calls = self.tool_parser.parse(cleaned_response)

            if not tool_calls:
                # 没有工具调用 → LLM 直接给出文字回复，本轮结束
                return cleaned_response

            # 有工具调用 → 依次执行，收集结果
            tool_results = []
            for tool_call in tool_calls:
                # registry.execute 内部已集成 loop_detector 检查
                result = self.registry.execute(tool_call.name, tool_call.args)
                tool_results.append(
                    f"工具 '{tool_call.name}' 执行结果：\n{result}"
                )

            # 把工具结果合并为一条 tool 消息
            tool_result_content = "\n\n".join(tool_results)

            # 追加到本地副本（供 LLM 下一轮读取）
            current_messages.append({
                "role": "tool",
                "content": tool_result_content,
            })

            # 通过回调通知 Session：产生了工具执行结果
            if on_tool_result:
                on_tool_result(tool_result_content)

            # 本轮结束，进入下一轮（LLM 看到工具结果后继续思考）

        # 超出最大轮数仍未得到纯文字回复
        # 返回错误提示，不包含原始回复（避免暴露未完成的思考过程）
        return (
            f"[超出最大循环轮数 {MAX_LOOP_TURNS}] "
            "Agent 未能在限制内完成任务，请重新描述需求或简化请求。"
        )
