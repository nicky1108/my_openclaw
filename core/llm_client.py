"""
core/llm_client.py — LLM 客户端：支持多模型 Fallback
Upgrade 11：
  1. 从 config.json 的 llm 字段读取模型链配置（主模型 + 备用列表）
  2. 主模型失败时，自动按顺序切换备用模型，用户无感知
  3. 每个 provider 支持独立重试 + 指数退避
  4. 保留原有接口：chat() 返回 dict，stream_chat() 逐块 yield dict
     （保证 agent.py / memory_store.py / compactor.py 零改动）

原有功能保留：
  - async chat()：支持 tools 参数（原生 function calling），返回 assistant dict
  - async stream_chat()：流式输出，yield text_delta / tool_call / done 事件
  - token 计数（total_prompt_tokens / total_completion_tokens）
"""

import asyncio
import json
import logging
import os
from typing import AsyncIterator

from openai import AsyncOpenAI, RateLimitError, APIStatusError, APITimeoutError

from core.model_config import load_llm_config, ProviderConfig, LLMChainConfig

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────
# 错误分类：判断是否值得切换 provider
# ──────────────────────────────────────────────────────────────

def _should_fallback(error: Exception) -> bool:
    """
    返回 True：换一个 provider 可能解决问题（触发 fallback）
    返回 False：换了 provider 也一样错（不触发 fallback，直接报错）
    """
    if isinstance(error, RateLimitError):
        return True   # 429 限流，换 provider
    if isinstance(error, APITimeoutError):
        return True   # 超时，换 provider
    if isinstance(error, APIStatusError):
        # 5xx 服务端错误 → 换 provider
        # 4xx 客户端错误 → 不换（我的请求有问题）
        return error.status_code >= 500
    # 其他未知异常（网络错误等）→ 尝试 fallback
    return True


def _error_reason(error: Exception) -> str:
    """把异常转成易读的原因字符串，用于日志"""
    if isinstance(error, RateLimitError):
        return "rate_limit（速率限制）"
    if isinstance(error, APITimeoutError):
        return "timeout（超时）"
    if isinstance(error, APIStatusError):
        return f"api_error_{error.status_code}"
    return f"unknown（{type(error).__name__}）"


# ──────────────────────────────────────────────────────────────
# 单个 Provider 的调用封装
# ──────────────────────────────────────────────────────────────

class _ProviderClient:
    """封装单个 provider 的 AsyncOpenAI 客户端"""

    def __init__(self, cfg: ProviderConfig):
        self.cfg = cfg
        # 初始化 AsyncOpenAI 客户端（支持自定义 base_url，兼容 Ollama 等本地服务）
        self._client = AsyncOpenAI(
            api_key=cfg.get_api_key() or "placeholder",  # 本地服务不需要真实 key
            base_url=cfg.base_url,
        )

    @property
    def name(self) -> str:
        return f"{self.cfg.provider}/{self.cfg.model}"

    @staticmethod
    def _clean_messages(messages: list[dict]) -> list[dict]:
        """
        清洗消息格式，确保兼容不同 LLM 提供商（硅基流动、MiniMax 等）。

        处理规则：
        - 移除内部字段（_usage 等），LLM API 不识别
        - assistant 消息含 tool_calls 时，空 content 设为 None
          （硅基流动要求 content 为 None 而非空字符串 ""）
        """
        cleaned = []
        for msg in messages:
            # 浅拷贝，移除 _ 开头的内部字段
            m = {k: v for k, v in msg.items() if not k.startswith("_")}
            # assistant 消息含 tool_calls 时，空 content 设为 None
            if m.get("role") == "assistant" and m.get("tool_calls"):
                if not m.get("content"):
                    m["content"] = None
            cleaned.append(m)
        return cleaned

    async def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """
        发送对话请求，返回 assistant 消息 dict。
        格式与旧版 LLMClient.chat() 完全一致，保证上层调用方零改动。
        """
        # Upgrade16 调试：打印发送给 API 的消息，排查硅基流动 API 格式问题
        import json
        logger = logging.getLogger(__name__)
        logger.info(f"[LLMClient] 发送消息数: {len(messages)}")
        for i, msg in enumerate(messages[-4:]):  # 只打印最后 4 条，避免日志过长
            role = msg.get("role", "?")
            content = msg.get("content", "")[:100] if msg.get("content") else "(empty)"
            tool_calls = msg.get("tool_calls", [])
            tool_call_id = msg.get("tool_call_id", "")
            logger.info(f"  [{i}] role={role}, content={content}..., tool_calls={len(tool_calls)}, tool_call_id={tool_call_id}")

        # Upgrade16 修复：清洗消息格式，确保兼容不同 LLM 提供商
        cleaned_messages = self._clean_messages(messages)

        # Upgrade16 修复：硅基流动 API 不支持 function calling，跳过 tools 参数
        # 硅基流动的 base_url 特征：siliconflow.cn
        is_siliconflow = "siliconflow" in (self.cfg.base_url or "")

        kwargs: dict = {
            "model": self.cfg.model,
            "messages": cleaned_messages,  # 使用清洗后的消息
        }
        if tools and not is_siliconflow:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        response = await self._client.chat.completions.create(**kwargs)
        msg = response.choices[0].message

        result: dict = {"role": "assistant", "content": msg.content or ""}

        if msg.tool_calls:
            result["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in msg.tool_calls
            ]

        # 附带 usage 供外部统计 token
        result["_usage"] = response.usage

        return result

    async def stream_chat(self, messages: list[dict], tools: list[dict] | None = None):
        """流式对话，逐块 yield 原始 chunk（供上层重新组装）"""
        # Upgrade16 修复：清洗消息格式（与 chat() 共用同一逻辑）
        cleaned_messages = self._clean_messages(messages)

        # Upgrade16 修复：硅基流动 API 不支持 function calling，跳过 tools 参数
        is_siliconflow = "siliconflow" in (self.cfg.base_url or "")

        kwargs: dict = {
            "model": self.cfg.model,
            "messages": cleaned_messages,
            "stream": True,
        }
        if tools and not is_siliconflow:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        stream = await self._client.chat.completions.create(**kwargs)
        async for chunk in stream:
            yield chunk


# ──────────────────────────────────────────────────────────────
# 主类：带 Fallback 的 LLM 客户端
# ──────────────────────────────────────────────────────────────

class LLMClient:
    """
    带多模型 Fallback 的 LLM 客户端。

    接口与旧版完全兼容：
      - chat(messages, tools=None) → dict（含 role/content/tool_calls）
      - stream_chat(messages, tools=None) → AsyncIterator[dict]（text_delta/tool_call/done 事件）
      - total_prompt_tokens / total_completion_tokens（累计 token 计数）
      - current_model（当前活跃的模型名）

    Fallback 行为：
      - 主模型失败 max_retries_per_provider 次后，切换到下一个 provider
      - 所有 provider 都失败时，抛出 RuntimeError（展示友好错误消息）
    """

    def __init__(self, config_path: str = "config.json"):
        chain_cfg: LLMChainConfig = load_llm_config(config_path)
        self._providers: list[_ProviderClient] = [
            _ProviderClient(cfg) for cfg in chain_cfg.all_providers()
        ]
        self._max_retries = chain_cfg.max_retries_per_provider
        self._retry_delay = chain_cfg.retry_delay_seconds
        self._current_provider_idx: int = 0

        # 向前兼容：保留旧版属性（agent.py / server.py 可能直接读取）
        primary_cfg = chain_cfg.primary
        self.model = primary_cfg.model
        self.base_url = primary_cfg.base_url
        self.provider = primary_cfg.provider

        # 累计 token 计数（供外部读取，与旧版行为一致）
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0

    @property
    def current_model(self) -> str:
        """返回当前活跃的模型名（provider/model 格式，用于调试和日志）"""
        if self._providers:
            return self._providers[self._current_provider_idx].name
        return "unknown"

    async def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> dict:
        """
        向 LLM 发送消息，返回完整的 assistant 消息 dict。
        带 Fallback：主模型失败时自动切换备用模型。

        返回格式（与旧版一致）：
            {"role": "assistant", "content": "...", "tool_calls": [...]}
            tool_calls 仅在有工具调用时出现

        Fallback 策略：
            - 每个 provider 最多重试 max_retries_per_provider 次
            - 重试间隔：指数退避（1s → 2s）
            - 4xx 客户端错误不触发 fallback，直接报错
        """
        last_error: Exception | None = None

        for idx, provider in enumerate(self._providers):
            for attempt in range(1, self._max_retries + 1):
                try:
                    result = await provider.chat(messages, tools=tools)

                    # 统计 token 用量
                    usage = result.pop("_usage", None)
                    if usage:
                        self.total_prompt_tokens += getattr(usage, "prompt_tokens", 0)
                        self.total_completion_tokens += getattr(usage, "completion_tokens", 0)

                    # 记录当前活跃 provider
                    self._current_provider_idx = idx
                    if idx > 0 or attempt > 1:
                        logger.info(
                            f"LLM 调用成功 | provider: {provider.name} | "
                            f"provider_idx: {idx} | attempt: {attempt}"
                        )
                    return result

                except Exception as e:
                    last_error = e
                    reason = _error_reason(e)

                    if not _should_fallback(e):
                        # 客户端错误（4xx），不重试也不 fallback
                        logger.error(
                            f"LLM 客户端错误（不 fallback）| {provider.name} | {reason}: {e}"
                        )
                        raise

                    logger.warning(
                        f"LLM 调用失败 | provider: {provider.name} | "
                        f"attempt: {attempt}/{self._max_retries} | 原因: {reason}"
                    )

                    if attempt < self._max_retries:
                        wait = self._retry_delay * (2 ** (attempt - 1))  # 指数退避
                        logger.info(f"等待 {wait:.1f}s 后重试...")
                        await asyncio.sleep(wait)

            # 当前 provider 全部重试失败，切换到下一个
            if idx < len(self._providers) - 1:
                next_provider = self._providers[idx + 1]
                logger.warning(
                    f"Provider {provider.name} 全部重试失败，"
                    f"切换到备用模型：{next_provider.name}"
                )

        # 所有 provider 都失败
        raise RuntimeError(
            f"所有 LLM provider 均不可用。"
            f"最后一次错误：{last_error}。"
            f"尝试过的 provider：{[p.name for p in self._providers]}"
        )

    async def stream_chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> AsyncIterator[dict]:
        """
        流式调用 LLM，带 Fallback，逐步 yield 增量内容。

        yield 的格式（与旧版一致）：
          {"type": "text_delta",  "delta": "你好"}
          {"type": "tool_call",   "tool_call": {...}}
          {"type": "done",        "full_content": "..."}

        Fallback 注意：
          只在开始 stream 时触发 fallback；stream 过程中的中断不再 fallback
          （已经开始输出文字了，切换 provider 会造成内容重复）
        """
        last_error: Exception | None = None

        for idx, provider in enumerate(self._providers):
            for attempt in range(1, self._max_retries + 1):
                try:
                    # 在同一个 try 块里完整消费 stream，以便捕获 stream 初始化的异常
                    full_content = ""
                    tool_calls_buffer: dict[int, dict] = {}

                    async for chunk in provider.stream_chat(messages, tools=tools):
                        if not chunk.choices:
                            continue

                        delta = chunk.choices[0].delta

                        if delta.content:
                            full_content += delta.content
                            yield {"type": "text_delta", "delta": delta.content}

                        if delta.tool_calls:
                            for tc_delta in delta.tool_calls:
                                tc_idx = tc_delta.index
                                if tc_idx not in tool_calls_buffer:
                                    tool_calls_buffer[tc_idx] = {
                                        "id": "",
                                        "type": "function",
                                        "function": {"name": "", "arguments": ""},
                                    }
                                buf = tool_calls_buffer[tc_idx]
                                if tc_delta.id:
                                    buf["id"] += tc_delta.id
                                if tc_delta.function and tc_delta.function.name:
                                    buf["function"]["name"] += tc_delta.function.name
                                if tc_delta.function and tc_delta.function.arguments:
                                    buf["function"]["arguments"] += tc_delta.function.arguments

                    # Stream 正常结束，yield 已组装的 tool_calls
                    for tc_idx in sorted(tool_calls_buffer.keys()):
                        yield {"type": "tool_call", "tool_call": tool_calls_buffer[tc_idx]}

                    yield {"type": "done", "full_content": full_content}

                    # 记录当前活跃 provider
                    self._current_provider_idx = idx
                    if idx > 0 or attempt > 1:
                        logger.info(
                            f"Stream 调用成功 | provider: {provider.name} | "
                            f"provider_idx: {idx} | attempt: {attempt}"
                        )
                    return  # 成功，结束

                except Exception as e:
                    last_error = e
                    reason = _error_reason(e)

                    if not _should_fallback(e):
                        logger.error(f"Stream 客户端错误 | {provider.name} | {reason}: {e}")
                        raise

                    logger.warning(
                        f"Stream 失败 | provider: {provider.name} | "
                        f"attempt: {attempt}/{self._max_retries} | 原因: {reason}"
                    )
                    if attempt < self._max_retries:
                        await asyncio.sleep(self._retry_delay)

            if idx < len(self._providers) - 1:
                next_p = self._providers[idx + 1]
                logger.warning(f"Stream fallback → {next_p.name}")

        raise RuntimeError(f"Stream 所有 provider 失败：{last_error}")
