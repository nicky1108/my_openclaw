"""
btw.py — /btw 旁路问答模块

设计目标：
  agent 正在运行长任务时，用户发 /btw 侧问题 → 系统用当前对话作背景，
  另起一个独立 LLM 调用回答侧问题，不打断主任务，不写入主 session。
"""

import logging
from typing import Optional

# 导入 LLM 客户端，用于发起独立的旁路 LLM 调用
from core.llm_client import LLMClient

logger = logging.getLogger(__name__)


def build_btw_system_prompt() -> str:
    """
    构造旁路问答的系统提示词。
    核心原则：告诉 LLM 这是一个侧问题，只需回答侧问题，
    不要继续主任务，不要输出工具调用。
    参考 openclaw src/agents/btw.ts buildBtwSystemPrompt()
    """
    lines = [
        "You are answering an ephemeral /btw side question about the current conversation.",
        "Use the conversation only as background context.",  # 对话历史只作为背景，不要继续执行
        "Answer only the side question in the last user message.",  # 只回答侧问题
        "Do not continue, resume, or complete any unfinished task from the conversation.",  # 不要继续主任务
        "Do not emit tool calls, shell commands, file writes, or code unless the side question explicitly asks for them.",  # 不输出工具调用
        "Do not say you will continue the main task after answering.",  # 不要说"回答完我会继续……"
        "If the question can be answered briefly, answer briefly.",  # 能简短就简短
    ]
    return "\n".join(lines)


def build_btw_question_prompt(question: str, in_flight_prompt: Optional[str] = None) -> str:
    """
    构造旁路问答的用户消息。
    把 in_flight_prompt（主任务说明）包在 <in_flight_main_task> 标签里作背景，
    把侧问题包在 <btw_side_question> 里。
    参考 openclaw src/agents/btw.ts buildBtwQuestionPrompt()
    """
    lines = [
        "Answer this side question only.",
        "Ignore any unfinished task in the conversation while answering it.",  # 忽略主任务
    ]
    if in_flight_prompt and in_flight_prompt.strip():
        # 如果有正在执行的主任务，提供给 LLM 作背景（不要求它继续执行）
        lines += [
            "",
            "Current in-flight main task request for background context only:",
            "<in_flight_main_task>",
            in_flight_prompt.strip(),
            "</in_flight_main_task>",
            "Do not continue or complete that task while answering the side question.",
        ]
    lines += [
        "",
        "<btw_side_question>",
        question.strip(),
        "</btw_side_question>",
    ]
    return "\n".join(lines)


async def run_btw_side_question(
    session_messages: list,
    question: str,
    llm_client: LLMClient,
    in_flight_prompt: Optional[str] = None,
) -> str:
    """
    发起旁路 LLM 调用，回答 /btw 侧问题。

    参数：
      session_messages: 当前 session 的对话历史（只传 user/assistant 角色的消息，工具调用细节可省略）
      question: 侧问题文本（/btw 后面的内容）
      llm_client: LLM 客户端实例
      in_flight_prompt: 当前正在执行的主任务说明（可选，来自 agent 主循环的 in_flight_prompt 字段）

    返回：
      旁路回答的文本（不写入 session，只用于推送给用户）
    """
    logger.debug(f"[btw] 发起旁路问答，侧问题: {question[:50]}...")

    # 过滤对话历史：只保留 user/assistant 角色（去掉 tool call/result 细节）
    # 这样做是为了给 LLM 提供干净的对话背景，避免工具调用细节干扰侧问题的回答
    context_messages = [
        msg for msg in session_messages
        if msg.get("role") in ("user", "assistant")
        and isinstance(msg.get("content"), str)  # 排除含 tool_calls 的复杂消息结构
    ]

    # 构造旁路调用的消息列表：system prompt + 对话历史 + 旁路问题
    # system prompt 放在第一条，覆盖主 agent 的 system prompt
    btw_messages = [
        {"role": "system", "content": build_btw_system_prompt()}
    ] + context_messages + [
        {
            "role": "user",
            "content": build_btw_question_prompt(question, in_flight_prompt),
        }
    ]

    # 调用 LLM（不使用 tools 参数，旁路回答不需要工具）
    response = await llm_client.chat(
        messages=btw_messages,
        tools=None,  # 旁路调用明确不传 tools，防止 LLM 生成工具调用
    )

    # 从响应中提取回答内容（LLMClient.chat 返回的是 dict 格式）
    answer = response.get("content", "").strip() if response else ""
    if not answer:
        raise ValueError("旁路 LLM 调用未返回有效回答")

    logger.debug(f"[btw] 旁路回答完成，长度: {len(answer)} 字符")
    return answer
