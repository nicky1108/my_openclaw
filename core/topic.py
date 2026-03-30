"""
topic.py — 会话话题标题生成器

设计目标：
  首轮对话完成后，用独立 LLM 调用生成简短话题标题。
  不写入会话历史，不影响主对话上下文。
  参考 openclaw src/auto-reply/topic.ts
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# 话题标题最大字符数（openclaw 默认 128）
MAX_TOPIC_LENGTH = 128


async def generate_topic(
    llm_client,
    user_message: str,
    assistant_reply: str,
) -> Optional[str]:
    """
    根据一轮对话（用户问题 + 助手回复）生成话题标题。
    返回标题字符串，生成失败时返回 None。

    参数：
      llm_client      - LLM 客户端（用于独立调用）
      user_message    - 用户的第一条消息文本
      assistant_reply - 助手的第一条回复文本
    """
    # 构造话题生成 Prompt（简洁指令，不要多余解释）
    # 放在 system role 里，确保 LLM 理解这是独立任务
    system_prompt = (
        "你是一个会话标题生成助手。"
        "根据下面的对话内容，生成一个简短的中文话题标题。"
        f"要求：不超过 {MAX_TOPIC_LENGTH} 个字，不加任何引号或标点符号，只输出标题本身。"
    )

    # 提供首轮对话作为上下文
    # 截取前 500 字防止 token 过多，节约成本
    user_content = (
        f"用户：{user_message[:500]}\n\n"
        f"助手：{assistant_reply[:500]}\n\n"
        "请生成一个简短的话题标题："
    )

    logger.info(f"[Topic] 开始生成话题，用户消息长度: {len(user_message)}, 助手回复长度: {len(assistant_reply)}")

    try:
        # 构造消息列表：system prompt 放第一条，user 内容放第二条
        # LLMClient.chat() 不支持 system_prompt 参数，需要通过 messages 传入
        messages = [
            {"role": "system", "content": system_prompt},  # 系统指令
            {"role": "user", "content": user_content},     # 用户输入
        ]

        # 独立 LLM 调用，不传 tools，不传 session_id，不影响任何会话历史
        response = await llm_client.chat(messages=messages)
        logger.info(f"[Topic] LLM 响应: {response}")

        # 从响应中提取文本内容
        # chat() 返回 dict: {"role": "assistant", "content": "...", ...}
        topic = response.get("content", "").strip()

        if topic:
            # 截断超长标题，保证不超过 MAX_TOPIC_LENGTH
            result = topic[:MAX_TOPIC_LENGTH]
            logger.info(f"[Topic] 生成成功: {result}")
            return result

        # LLM 返回空内容，记录警告
        logger.warning("[Topic] LLM 返回空标题")
        return None

    except Exception as e:
        # 话题生成失败不影响主流程，记录警告后返回 None
        logger.warning(f"[Topic] 生成失败（忽略）: {e}")
        return None
