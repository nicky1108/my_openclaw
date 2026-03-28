# core/compactor.py
# 对话历史压缩模块
# 功能：当 messages 总 token 数接近 LLM 上限时，自动压缩成摘要，腾出空间

import logging
import json
import tiktoken
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────────────────────
# 配置常量
# ────────────────────────────────────────────────────────────────
COMPACT_THRESHOLD = 80_000   # 超过这个 token 数触发压缩（gpt-4o 上限 128K，留 48K 给回复）
COMPACT_TARGET    = 20_000   # 压缩后保留的目标 token 数（为后续对话留足空间）
ENCODING_NAME     = "cl100k_base"  # gpt-4o / gpt-4 / gpt-3.5-turbo 通用编码

# 发给 LLM 的压缩指令
COMPACTION_SYSTEM_PROMPT = """你是一个对话历史压缩助手。
你的任务是：把下面的对话历史浓缩成一段结构化摘要，要求：
1. 记录用户的主要目标和背景信息
2. 列出已完成的关键步骤和结论（特别是工具调用的结果）
3. 记录当前状态（正在做什么、下一步是什么）
4. 保留所有重要的数值、文件名、路径等具体信息

摘要格式：
【用户目标】...
【已完成事项】...
【当前状态】...
【重要信息】...

摘要要让接下来继续对话的助手能直接接上工作，不需要追问之前的细节。"""


def count_tokens(messages: list[dict]) -> int:
    """计算 messages 列表的总 token 数（近似值，不含 API overhead）"""
    try:
        enc = tiktoken.get_encoding(ENCODING_NAME)
        total = 0
        for msg in messages:
            # 每条消息有约 4 个 token 的固定开销（role 和格式符）
            total += 4
            for key, value in msg.items():
                if isinstance(value, str):
                    total += len(enc.encode(value))
                elif isinstance(value, list):
                    # function calling 中 content 可能是 list
                    for item in value:
                        if isinstance(item, dict) and "text" in item:
                            total += len(enc.encode(item["text"]))
        return total
    except Exception as e:
        # tiktoken 失败时 fallback：用字符数 / 3 近似（中文约 1 token/字，英文约 4 chars/token）
        logger.warning(f"tiktoken 计数失败，使用字符数估算：{e}")
        total_chars = sum(len(str(msg.get("content", ""))) for msg in messages)
        return total_chars // 3


async def compact_messages(
    messages: list[dict],
    llm_client,
    reason: str = "token_threshold",
) -> tuple[list[dict], bool]:
    """
    压缩 messages 列表。

    返回值：
        (新的 messages 列表, 是否发生了压缩)

    压缩策略：
        - 保留 messages[0]（System Prompt）不变
        - 用 LLM 把 messages[1:] 压缩成一段摘要
        - 返回 [System Prompt, 摘要消息]
    """
    total_tokens = count_tokens(messages)

    # 不需要压缩
    if total_tokens < COMPACT_THRESHOLD and reason != "force":
        return messages, False

    logger.info(
        f"触发 Compaction | 原因: {reason} | "
        f"当前 token 数: {total_tokens} | 阈值: {COMPACT_THRESHOLD}"
    )

    try:
        # 只压缩 System Prompt 之后的对话历史
        system_prompt = messages[0] if messages else {}
        history_to_compress = messages[1:] if len(messages) > 1 else []

        if not history_to_compress:
            return messages, False

        # 构建发给 LLM 的压缩请求（独立请求，不混入主对话）
        compress_messages = [
            {"role": "system", "content": COMPACTION_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"请压缩以下对话历史：\n\n{json.dumps(history_to_compress, ensure_ascii=False, indent=2)}"
            }
        ]

        # 发独立的 LLM 请求生成摘要
        summary_result = await llm_client.chat(compress_messages)
        # chat() 返回 dict（{"role": "assistant", "content": "..."}），取出文本内容
        summary = summary_result.get("content", "") if isinstance(summary_result, dict) else str(summary_result)

        # 构建压缩后的 messages
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        compacted_messages = [
            system_prompt,
            {
                "role": "assistant",
                "content": (
                    f"【对话历史摘要 - {timestamp}】\n"
                    f"（以下内容由系统自动压缩，原始对话共 {len(history_to_compress)} 条消息，"
                    f"约 {total_tokens} tokens）\n\n"
                    f"{summary}"
                )
            }
        ]

        new_tokens = count_tokens(compacted_messages)
        logger.info(
            f"Compaction 完成 | 压缩前: {total_tokens} tokens | "
            f"压缩后: {new_tokens} tokens | "
            f"节省: {total_tokens - new_tokens} tokens"
        )

        return compacted_messages, True

    except Exception as e:
        # 压缩失败时，不崩溃，返回原始 messages
        logger.error(f"Compaction 失败，保留原始 messages：{e}")
        return messages, False


def needs_compaction(messages: list[dict]) -> bool:
    """检查 messages 是否需要压缩（快速检查，不需要完整计数时用）"""
    return count_tokens(messages) >= COMPACT_THRESHOLD
