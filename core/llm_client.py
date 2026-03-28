"""
core/llm_client.py — LLM 客户端
职责：封装大模型 API 调用，提供普通调用和流式调用两种接口
升级点（Upgrade02）：
  1. 全面 async（配合 Upgrade01 的 async 链路）
  2. 支持原生 function calling（tools 参数），不再用 XML 格式
  3. 支持 streaming（逐 token 流式输出）
  4. 指数退避重试（最多 3 次），应对网络抖动
  5. token 计数（为 Upgrade04 的记忆 flush 做准备）
"""

import asyncio   # 标准库：async/await 支持，用于重试时的异步等待
import json      # 标准库：解析 function calling 的 arguments（JSON 字符串）
import logging   # 标准库：记录重试等运行日志
import os        # 标准库：读取环境变量（LLM API Key 等配置）
from typing import AsyncIterator  # 类型注解：stream_chat 的返回类型

from openai import AsyncOpenAI    # OpenAI 官方异步客户端（同样兼容 DeepSeek 等兼容 API）

from core.key_manager import get_api_key          # Upgrade05：从密钥链/环境变量读取 API Key
from core.config_loader import get_default_provider  # Upgrade05：从 config.json 读取默认 provider

logger = logging.getLogger(__name__)   # 为本模块创建独立 logger，方便按模块过滤日志


# ── 重试配置 ──────────────────────────────────────────────────────────────────
MAX_RETRIES = 3           # 最大重试次数，失败后最多再试 2 次（总共 3 次）
RETRY_BASE_DELAY = 1.0    # 第一次重试等待 1 秒，指数退避：1s → 2s → 4s


class LLMClient:
    """
    封装大模型 API 调用。
    支持 OpenAI API 格式（包括 DeepSeek、Kimi、Qwen 等兼容接口）。
    """

    def __init__(
        self,
        api_key: str = "",             # 鉴权密钥，由各 LLM 服务商提供，默认空字符串
        base_url: str | None = None,   # LLM 服务地址，None 时使用默认地址
        model: str = "",               # 模型名称，默认空字符串
    ):
        """
        初始化 LLM 客户端。
        Upgrade05：API Key 读取优先级改为：传入参数 > key_manager 密钥链 > 环境变量

        参数：
            api_key:  API 密钥（从环境变量读取，不硬编码）
            base_url: API 端点（OpenAI 官方 / 自定义兼容端点均可）
            model:    模型名称（如 "gpt-4o"、"deepseek-chat" 等）
        """
        # Upgrade05：从 config.json 读取当前默认 provider
        provider = get_default_provider()  # 返回 "openai" / "anthropic" / "ollama"

        # Upgrade05：如果没有传入 api_key，优先从密钥链/环境变量读取
        if not api_key:
            api_key = get_api_key(provider)  # key_manager：密钥链 > 环境变量 > 空字符串

        # Upgrade05 兼容：如果 key_manager 也没拿到，尝试直接读 OPENAI_API_KEY 环境变量（向前兼容）
        if not api_key:
            api_key = os.environ.get("OPENAI_API_KEY", "")  # 最终 fallback：直接读环境变量

        # 如果没有传入 base_url，尝试从环境变量读取
        if base_url is None:
            base_url = os.environ.get("OPENAI_BASE_URL", None)  # 从环境变量获取 API 地址

        # 如果没有传入 model，尝试从环境变量读取
        if not model:
            model = os.environ.get("OPENAI_MODEL", "MiniMax-Text-01")  # 默认使用 MiniMax 模型

        # 保存模型名称为实例变量，chat() 方法发请求时需要用到
        self.model = model

        # 保存服务地址为实例变量，方便外部查看当前连接的是哪个 LLM 服务
        self.base_url = base_url

        # Upgrade05：记录当前 provider，方便日志/调试
        self.provider = provider

        # 创建 AsyncOpenAI 客户端实例
        # AsyncOpenAI 使用 httpx 底层，所有 IO 操作均为 async，不阻塞事件循环
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url)

        # 累计 token 使用量，供外部（如记忆 flush 触发）读取
        self.total_prompt_tokens = 0       # 本次会话累计输入 token 数
        self.total_completion_tokens = 0   # 本次会话累计输出 token 数

    async def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> dict:
        """
        向 LLM 发送消息，返回完整的 assistant 消息 dict。

        参数：
            messages: 对话历史列表，每条格式 {"role": "...", "content": "..."}
            tools:    工具定义列表（OpenAI function calling 格式），None 表示本次不使用工具

        返回：
            dict，格式为 {"role": "assistant", "content": "...", "tool_calls": [...]}
            其中 tool_calls 在有工具调用时才有值

        为什么要重试？
        → 生产环境中，LLM API 偶尔会因网络抖动、限流（429）、服务端抖动（503）返回错误。
          指数退避重试是行业标准做法：失败后等待 1s/2s/4s 再重试，避免立刻重试雪崩。
        """
        last_error = None   # 记录最后一次异常，用于重试全部失败后抛出

        for attempt in range(MAX_RETRIES):
            try:
                # 构建 API 请求参数
                kwargs = {
                    "model": self.model,       # 指定使用的模型名称
                    "messages": messages,       # 传入完整的对话消息列表
                }

                # 只有传入 tools 参数时才开启 function calling
                # 不传 tools 时走普通对话，避免不必要的 token 开销
                if tools:
                    kwargs["tools"] = tools          # 工具定义列表
                    # tool_choice="auto"：让模型自己决定是否调用工具
                    kwargs["tool_choice"] = "auto"

                # 发起异步 API 请求，await 期间事件循环可以处理其他连接
                response = await self.client.chat.completions.create(**kwargs)

                # 统计 token 用量（用于 Upgrade04 的记忆 flush 触发判断）
                if response.usage:
                    self.total_prompt_tokens += response.usage.prompt_tokens      # 累加输入 token
                    self.total_completion_tokens += response.usage.completion_tokens  # 累加输出 token

                # 取出 assistant 的回复消息
                msg = response.choices[0].message

                # 将 OpenAI SDK 的 Message 对象转为普通 dict，方便后续拼入 messages 列表
                result = {"role": "assistant"}

                # content 可能为 None（当 LLM 只输出 tool_calls 而无文字时）
                result["content"] = msg.content or ""

                # 处理 tool_calls（原生 function calling 的结果）
                if msg.tool_calls:
                    # 将 SDK 的 ToolCall 对象列表转为可序列化的 dict 列表
                    result["tool_calls"] = [
                        {
                            "id": tc.id,                          # 工具调用的唯一 ID（后续 tool role 消息要引用）
                            "type": "function",                   # 固定值，OpenAI 目前只支持 function 类型
                            "function": {
                                "name": tc.function.name,         # 工具名称（对应注册表里的 key）
                                "arguments": tc.function.arguments,  # 参数 JSON 字符串（需要 json.loads 解析）
                            },
                        }
                        for tc in msg.tool_calls
                    ]

                return result   # 成功，直接返回，不再重试

            except Exception as e:
                last_error = e   # 记录异常，供重试失败后抛出
                # 如果还有重试次数，等待后继续；否则跳出循环抛出异常
                if attempt < MAX_RETRIES - 1:
                    # 指数退避：第 1 次失败等 1s，第 2 次等 2s，第 3 次不再重试直接抛出
                    delay = RETRY_BASE_DELAY * (2 ** attempt)
                    logger.warning(
                        f"LLM 请求失败（第 {attempt + 1} 次），"
                        f"{delay:.1f}s 后重试：{e}"
                    )
                    await asyncio.sleep(delay)   # 异步等待，不阻塞事件循环

        # 所有重试均失败，抛出最后一次异常
        raise RuntimeError(f"LLM 请求在 {MAX_RETRIES} 次重试后仍然失败：{last_error}")

    async def stream_chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> AsyncIterator[dict]:
        """
        流式调用 LLM，逐步 yield 增量内容。

        yield 的格式（每次一个 dict）：
          {"type": "text_delta",  "delta": "你好"}         <- 文字 token
          {"type": "tool_call",   "tool_call": {...}}       <- 完整的工具调用（组装完毕后一次性 yield）
          {"type": "done",        "full_content": "..."}    <- 流结束，附带完整文字

        为什么 tool_call 不逐 token yield？
        -> tool_calls 的 arguments 是 JSON 字符串，流式传输时是碎片化的，
          必须等所有碎片拼完才能 json.loads 解析成合法 JSON。
          所以文字 delta 实时 yield，tool_call 等拼完后一次性 yield。
        """
        # 用于拼装流式响应的缓冲变量
        full_content = ""                       # 拼装完整的文字内容
        tool_calls_buffer: dict[int, dict] = {} # 按 index 拼装 tool_calls 的缓冲

        # 构建 API 请求参数
        kwargs = {
            "model": self.model,       # 指定模型
            "messages": messages,      # 完整对话历史
            "stream": True,            # 开启流式模式：API 返回 AsyncIterator
        }

        # 如果有工具定义，传入 tools 参数开启 function calling
        if tools:
            kwargs["tools"] = tools          # 工具定义列表
            kwargs["tool_choice"] = "auto"   # 让模型自己决定是否调用工具

        # stream=True 时，response 是一个 AsyncIterator，每次 yield 一个 chunk
        response = await self.client.chat.completions.create(**kwargs)

        async for chunk in response:
            # 每个 chunk 包含一个或多个 choices，通常只有 choices[0]
            if not chunk.choices:
                continue   # 空 chunk（如最后的 [DONE] 信号），跳过

            delta = chunk.choices[0].delta   # delta 是本次增量内容

            # ── 文字 token ─────────────────────────────────────────────────
            if delta.content:
                full_content += delta.content    # 拼接到完整文字缓冲
                yield {"type": "text_delta", "delta": delta.content}   # 实时推送给调用方

            # ── tool_calls 增量（按 index 拼装）────────────────────────────
            if delta.tool_calls:
                for tc_delta in delta.tool_calls:
                    idx = tc_delta.index   # tool_call 的序号（同一个 tool_call 的碎片共享 index）

                    # 首次见到这个 index，初始化缓冲槽
                    if idx not in tool_calls_buffer:
                        tool_calls_buffer[idx] = {
                            "id": "",
                            "type": "function",
                            "function": {"name": "", "arguments": ""},
                        }

                    buf = tool_calls_buffer[idx]   # 取出当前 tool_call 的缓冲

                    # 拼接 id（通常只在第一个 chunk 里出现）
                    if tc_delta.id:
                        buf["id"] += tc_delta.id

                    # 拼接 function name（通常只在第一个 chunk 里出现）
                    if tc_delta.function and tc_delta.function.name:
                        buf["function"]["name"] += tc_delta.function.name

                    # 拼接 arguments（可能分多个 chunk 传来，逐步拼接）
                    if tc_delta.function and tc_delta.function.arguments:
                        buf["function"]["arguments"] += tc_delta.function.arguments

        # 流结束后，yield 已组装完成的 tool_calls（按 index 排序保证顺序正确）
        for idx in sorted(tool_calls_buffer.keys()):
            yield {"type": "tool_call", "tool_call": tool_calls_buffer[idx]}

        # 最后 yield done 信号，附带完整文字内容（供调用方保存完整回复）
        yield {"type": "done", "full_content": full_content}
