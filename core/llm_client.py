"""
core/llm_client.py — LLM 客户端：支持多模型 Fallback + API Key 轮换
Upgrade 11：
  1. 从 config.json 的 llm 字段读取模型链配置（主模型 + 备用列表）
  2. 主模型失败时，自动按顺序切换备用模型，用户无感知
  3. 每个 provider 支持独立重试 + 指数退避
  4. 保留原有接口：chat() 返回 dict，stream_chat() 逐块 yield dict
     （保证 agent.py / memory_store.py / compactor.py 零改动）

Step 64 新增：
  5. API Key 轮换：支持多 Key，429 时自动切换
  6. Auth Profiles：支持多账号配置切换

原有功能保留：
  - async chat()：支持 tools 参数（原生 function calling），返回 assistant dict
  - async stream_chat()：流式输出，yield text_delta / tool_call / done 事件
  - token 计数（total_prompt_tokens / total_completion_tokens）
"""

import asyncio
import json
import logging  # Python 标准日志库
import time  # 用于计算延迟（毫秒）

# Step 74：结构化日志
from logging_ import get_logger  # 导入结构化日志获取函数

# 获取 LLM 模块的 logger
logger = get_logger("llm")

import os
from datetime import datetime           # 用于 _log_thinking() 记录时间戳
from pathlib import Path                # 用于 _log_thinking() 构建日志目录路径
from typing import AsyncGenerator, AsyncIterator, Optional  # AsyncGenerator 用于 _stream_with_thinking 的返回类型注解；Optional 用于 Upgrade32 session_fast_mode 参数

from openai import AsyncOpenAI, RateLimitError, APIStatusError, APITimeoutError, AuthenticationError

from core.model_config import load_llm_config, ProviderConfig, LLMChainConfig
from core.config_loader import load_config  # 用于读取整个 config.json（thinking 配置块在顶层，不在 llm 子块里）

# Step 64 新增：导入 KeyPool
from agents.api_key_rotation import KeyPool, KeyStatus

logger = logging.getLogger(__name__)


# ── Thinking Provider 分类常量 ────────────────────────────────────────────────
# 每种 provider 的 thinking 参数格式完全不同，用字符串常量区分，避免写死魔法字符串
THINKING_PROVIDER_ANTHROPIC   = "anthropic"    # claude-* 系列，有 budget_tokens 精细控制
THINKING_PROVIDER_GLM         = "glm"          # 智谱 glm-5/4.7 等，只有开/关
THINKING_PROVIDER_MINIMAX     = "minimax"      # MiniMax-M2.7，只有开/关
THINKING_PROVIDER_SILICONFLOW = "siliconflow"  # SiliconFlow 上的推理模型，有 thinking_budget
THINKING_PROVIDER_NONE        = "none"         # 不支持 thinking，跳过不处理

# ── 模型名 → Provider 的识别规则 ──────────────────────────────────────────────
# 每条规则：(关键词列表, provider 标签)
# 匹配方式：model.lower() 包含任意关键词即命中
# 顺序重要：更具体的规则放前面，防止误匹配（如先匹配 claude-3-7，再匹配 claude）
MODEL_THINKING_RULES: list[tuple[list[str], str]] = [
    # Anthropic Claude（含通过中转 API 调用的 claude 模型）
    (["claude-3-7", "claude-3-5", "claude-opus", "claude-sonnet", "claude-haiku"],
     THINKING_PROVIDER_ANTHROPIC),

    # 智谱 GLM（仅支持 thinking 的版本，glm-4 普通版不在这里）
    (["glm-5", "glm-4.7", "glm-4.5v", "glm-4.6"],
     THINKING_PROVIDER_GLM),

    # MiniMax（目前只有 M2.7 支持 thinking）
    (["minimax-m2", "minmax-m2"],
     THINKING_PROVIDER_MINIMAX),

    # SiliconFlow 上的推理模型（DeepSeek-R1 / QwQ 系列）
    # 注意：DeepSeek-V3 不是推理模型，不在这里
    (["deepseek-r1", "deepseek-r2", "qwq", "qwen-qwq"],
     THINKING_PROVIDER_SILICONFLOW),

    # 其他（gpt-*、deepseek-v*、qwen-* 等）不在这里，_resolve_thinking_provider() 返回 none
]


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
    """
    封装单个 provider 的 AsyncOpenAI 客户端。

    Step 64 新增：
    - 内置 KeyPool，支持多 Key 轮换
    - 429 时自动切换到下一个 Key
    - 401 时标记 Key 为失效
    """

    def __init__(self, cfg: ProviderConfig):
        self.cfg = cfg

        # Step 64：初始化 KeyPool
        keys = cfg.get_api_keys()                # 获取所有可用的 Key
        self.key_pool = KeyPool(keys)            # 创建 KeyPool 实例

        # 当前使用的 API Key（初始取第一个）
        self._current_key = self.key_pool.get_next_key() or ""

        # 初始化 AsyncOpenAI 客户端（支持自定义 base_url，兼容 Ollama 等本地服务）
        self._client = AsyncOpenAI(
            api_key=self._current_key or "placeholder",  # 本地服务不需要真实 key
            base_url=cfg.base_url,
        )

    @property
    def name(self) -> str:
        """返回 provider 名称（用于日志）"""
        return f"{self.cfg.provider}/{self.cfg.model}"

    def _refresh_client(self, key: str):
        """
        刷新 AsyncOpenAI 客户端（切换 API Key 时使用）。

        参数：
            key: 新的 API Key
        """
        self._current_key = key
        self._client = AsyncOpenAI(
            api_key=key or "placeholder",
            base_url=self.cfg.base_url,
        )
        logger.debug(f"[ProviderClient] 切换到新 Key: {key[:8]}...")

    def _rotate_key_on_error(self, error: Exception) -> bool:
        """
        遇到错误时尝试轮换 Key。

        参数：
            error: API 调用异常

        返回：
            bool: True 表示已轮换到新 Key，可以重试；False 表示无法轮换
        """
        error_str = str(error).lower()

        # 判断是 rate limit（429）
        if isinstance(error, RateLimitError) or "rate_limit" in error_str or "429" in error_str:
            # 标记当前 Key 为限速状态
            # 尝试从错误响应中获取 retry-after（默认 60 秒）
            retry_after = 60
            if hasattr(error, 'response') and error.response:
                retry_after_header = error.response.headers.get('retry-after')
                if retry_after_header:
                    try:
                        retry_after = int(retry_after_header)
                    except ValueError:
                        pass
            self.key_pool.mark_rate_limited(self._current_key, retry_after)
            logger.warning(f"[ProviderClient] Key 被限速，标记为受限 {retry_after}s")

        # 认证错误（401）
        elif isinstance(error, AuthenticationError) or "authentication" in error_str or "401" in error_str or "invalid" in error_str:
            self.key_pool.mark_failed(self._current_key)
            logger.error(f"[ProviderClient] Key 认证失败，标记为失效")

        else:
            # 其他错误，不轮换 Key
            return False

        # 尝试获取下一个可用 Key
        next_key = self.key_pool.get_next_key()
        if next_key:
            self._refresh_client(next_key)
            return True

        # 没有可用的 Key 了
        return False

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

    async def chat(self, messages: list[dict], tools: list[dict] | None = None,
                   thinking_params: dict | None = None) -> dict:
        """
        发送对话请求，返回 assistant 消息 dict。
        格式与旧版 LLMClient.chat() 完全一致，保证上层调用方零改动。
        Upgrade22 新增：接受 thinking_params 参数，注入各 provider 的 thinking 字段。
        Step 64 新增：支持 Key 轮换重试。
        """
        # Step 64：Key 轮换重试循环
        max_key_retries = len(self.key_pool.entries)  # 最多尝试所有 Key

        for key_attempt in range(max_key_retries):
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

            # [Upgrade22 新增] 注入 thinking 参数（各 provider 差异已由调用方 _inject_thinking_params 处理）
            # thinking_params 为 None 或空 dict 时跳过，不影响已有逻辑
            if thinking_params:
                kwargs.update(thinking_params)   # 把 thinking/betas/extra_body 等字段合并进 kwargs

            try:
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
                # [Upgrade22 新增] 附带 raw response 供上层 LLMClient 做 thinking 解析
                # _response 是内部字段（下划线前缀），会在 LLMClient.chat() 里消费后删除，不会泄漏给 Agent
                result["_response"] = response

                return result

            except (RateLimitError, AuthenticationError, APIStatusError) as e:
                # Step 64：尝试 Key 轮换
                if self._rotate_key_on_error(e):
                    logger.warning(f"[ProviderClient] Key 轮换重试 ({key_attempt + 1}/{max_key_retries})")
                    continue  # 用新 Key 重试
                else:
                    raise  # 无法轮换，抛出异常

    async def stream_chat(self, messages: list[dict], tools: list[dict] | None = None,
                          thinking_params: dict | None = None):
        """
        流式对话，逐块 yield 原始 chunk（供上层重新组装）。
        Upgrade22 新增：接受 thinking_params 参数，注入各 provider 的 thinking 字段。
        Step 64 新增：支持 Key 轮换重试。
        """
        # Step 64：Key 轮换重试循环
        max_key_retries = len(self.key_pool.entries)  # 最多尝试所有 Key

        for key_attempt in range(max_key_retries):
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

            # [Upgrade22 新增] 注入 thinking 参数（与 chat() 同逻辑，各 provider 差异已抹平）
            if thinking_params:
                kwargs.update(thinking_params)   # 把 thinking/betas/extra_body 等字段合并进 kwargs

            try:
                stream = await self._client.chat.completions.create(**kwargs)
                async for chunk in stream:
                    yield chunk
                return  # 成功完成，退出函数
            except (RateLimitError, AuthenticationError, APIStatusError) as e:
                # Step 64：尝试 Key 轮换
                if self._rotate_key_on_error(e):
                    logger.warning(f"[ProviderClient] Stream Key 轮换重试 ({key_attempt + 1}/{max_key_retries})")
                    continue  # 用新 Key 重试
                else:
                    raise  # 无法轮换，抛出异常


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

    Step 64 新增：
      - 支持 auth profiles 切换（通过参数或 OPENCLAW_PROFILE 环境变量）
      - 支持 API Key 轮换（429 自动切换）
    """

    def __init__(self, config_path: str = "config.json", profile_name: str = None):
        """
        初始化 LLM 客户端。

        参数：
            config_path: 配置文件路径
            profile_name: auth profile 名称（可选，优先级最高）
        """
        # Step 64：传递 profile_name 给 load_llm_config
        chain_cfg: LLMChainConfig = load_llm_config(config_path, profile_name=profile_name)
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

        # ── 读取 thinking 配置 ────────────────────────────────────────────────────────
        # thinking 配置块在 config.json 的 "thinking" 键下，默认全部关闭
        # 用 load_config()（单例）读取整个 config，与 agent.py 共享同一份配置，不重复 I/O
        _full_config          = load_config(config_path)           # 读取完整 config（含 thinking 块）
        self.config           = _full_config                       # [Upgrade31] 保存完整 config，供 create_tracer 读取 diagnostics 配置
        self.thinking_config  = _full_config.get("thinking", {})   # 取 thinking 子块，不存在时用空 dict
        self.thinking_enabled = self.thinking_config.get("enabled", False)   # 总开关，默认关闭
        self.thinking_level   = self.thinking_config.get("level", "off")     # 当前级别名，默认 off
        self.thinking_budget  = (                                             # 对应的 budget token 数
            self.thinking_config.get("levels", {}).get(self.thinking_level, 0)
        )

        # ── 根据模型名推断 thinking provider，缓存到实例变量 ──────────────────────────
        # 后续所有 thinking 相关方法都用 self._thinking_provider，不直接读 self.provider
        # 这样换模型只需改 config.json 的 model 字段，不需要额外配 provider 字段
        self._thinking_provider = self._resolve_thinking_provider()

        # 如果推断结果是 none 但 config 里写了 enabled=true，说明模型不支持，自动禁用
        if self._thinking_provider == THINKING_PROVIDER_NONE and self.thinking_enabled:
            logger.info(
                f"[Thinking] 模型 {self.model!r} 不支持 thinking，已自动禁用。"
                f"支持的模型：claude-* / glm-5/4.7 / MiniMax-M2.7 / DeepSeek-R1 等。"
                f"如需启用，请切换模型或在 MODEL_THINKING_RULES 里添加对应关键词。"
            )
            self.thinking_enabled = False   # 自动关闭，避免后续每次请求都尝试注入无效参数

    @property
    def current_model(self) -> str:
        """返回当前活跃的模型名（provider/model 格式，用于调试和日志）"""
        if self._providers:
            return self._providers[self._current_provider_idx].name
        return "unknown"

    # ── 第五步：thinking 核心辅助方法 ────────────────────────────────────────────

    def _resolve_thinking_provider(self) -> str:
        """
        根据当前 self.model 名称，推断应使用哪套 thinking 逻辑。

        三级推断：
          1. 用模型名在 MODEL_THINKING_RULES 里关键词匹配（最可靠）
          2. 匹配不到时，读 config 里手动配的 provider 字段做兜底
          3. 还匹配不到，返回 THINKING_PROVIDER_NONE（不支持 thinking）

        设计理由：用户只需配 model 名，不需要维护额外的 provider 字段。
        """
        model_lower = self.model.lower()   # 转小写，统一比较

        # 第一步：模型名关键词匹配（遍历规则表，命中即返回）
        for keywords, provider_tag in MODEL_THINKING_RULES:
            for kw in keywords:
                if kw in model_lower:
                    return provider_tag   # 命中，直接返回 provider 标签

        # 第二步：读 self.provider 字段兜底（用户在 config 里手动指定的情况）
        p = getattr(self, "provider", "").lower()
        if p in ("anthropic", "claude"):
            return THINKING_PROVIDER_ANTHROPIC
        if p in ("glm", "zhipu", "bigmodel"):
            return THINKING_PROVIDER_GLM
        if p in ("minimax",):
            return THINKING_PROVIDER_MINIMAX
        if p in ("siliconflow", "silicon"):
            return THINKING_PROVIDER_SILICONFLOW

        # 第三步：都没匹配到，返回 none（该模型不支持 thinking）
        return THINKING_PROVIDER_NONE

    def _should_use_thinking(self) -> bool:
        """
        判断本次请求是否应启用 thinking。
        条件全部满足才返回 True：
          1. 总开关 enabled=True
          2. level 不是 off（budget > 0）
          3. 模型被识别为支持 thinking 的 provider（不是 NONE）
        """
        if not self.thinking_enabled or self.thinking_budget == 0:
            # 总开关关闭，或 level=off（budget=0），不启用
            return False
        return self._thinking_provider != THINKING_PROVIDER_NONE   # NONE 表示不支持

    def _inject_thinking_params(self, params: dict) -> dict:
        """
        根据 self._thinking_provider，向 API 请求参数里注入 thinking 相关字段。

        不支持 thinking 的模型（THINKING_PROVIDER_NONE）原样返回 params，不做任何修改。
        这样保证：不支持的模型传了 thinking 参数不会报错（因为根本不传）。
        """
        if not self._should_use_thinking():
            return params   # 未启用或不支持，直接返回，不注入任何参数

        tp = self._thinking_provider   # 由模型名推断的 provider 类型

        if tp == THINKING_PROVIDER_ANTHROPIC:
            # Anthropic：加 thinking 对象 + beta feature 标志（两个都要加，缺一不可）
            params["thinking"] = {
                "type": "enabled",
                "budget_tokens": self.thinking_budget   # 5 档 budget 控制
            }
            params["betas"] = ["interleaved-thinking-2025-05-14"]   # 启用 extended thinking

        elif tp == THINKING_PROVIDER_GLM:
            # GLM（智谱）：只需加 thinking={"type":"enabled"}，无 budget 字段
            params["thinking"] = {"type": "enabled"}

        elif tp == THINKING_PROVIDER_MINIMAX:
            # MiniMax：通过 extra_body 透传 reasoning_split=True
            # extra_body 是 OpenAI SDK 的扩展字段，MiniMax 兼容这套格式
            extra = params.get("extra_body", {})
            extra["reasoning_split"] = True
            params["extra_body"] = extra

        elif tp == THINKING_PROVIDER_SILICONFLOW:
            # SiliconFlow：通过 extra_body 透传 thinking_budget（和 Anthropic 的 budget_tokens 语义相同）
            extra = params.get("extra_body", {})
            extra["thinking_budget"] = self.thinking_budget
            params["extra_body"] = extra

        return params

    # ── 第六步：非流式响应解析 ───────────────────────────────────────────────────

    def _parse_thinking_response(self, response) -> tuple[str, str]:
        """
        从 API 响应里提取 (thinking_text, reply_text)，屏蔽各 provider 的字段差异。

        对外统一返回 tuple[str, str]：
          - thinking_text：推理过程（不发给用户，只记日志）；不支持/未启用时为空字符串
          - reply_text：最终回答（发给用户）

        使用 self._thinking_provider（由模型名推断），不直接读 self.provider。
        """
        tp      = self._thinking_provider          # provider 类型，由模型名推断
        message = response.choices[0].message      # 取第一条响应消息

        if tp == THINKING_PROVIDER_ANTHROPIC:
            # Anthropic：response.content 是 block 列表，thinking block 和 text block 混合排列
            thinking_parts = []
            text_parts = []
            for block in response.content:
                if block.type == "thinking":
                    thinking_parts.append(block.thinking)   # 推理内容
                elif block.type == "text":
                    text_parts.append(block.text)           # 最终回答
            return "\n".join(thinking_parts), "\n".join(text_parts)

        elif tp == THINKING_PROVIDER_GLM:
            # GLM：reasoning_content 是推理，content 是最终回答（两个独立字段）
            thinking_text = getattr(message, "reasoning_content", None) or ""
            reply_text    = message.content or ""
            return thinking_text, reply_text

        elif tp == THINKING_PROVIDER_MINIMAX:
            # MiniMax：reasoning_details 是列表，第一个元素的 "text" 键是推理内容
            reasoning_details = getattr(message, "reasoning_details", None) or []
            if reasoning_details:
                thinking_text = reasoning_details[0].get("text", "")   # 取第一条推理
            else:
                thinking_text = ""   # 没有推理内容（模型没有 thinking）
            reply_text = message.content or ""
            return thinking_text, reply_text

        elif tp == THINKING_PROVIDER_SILICONFLOW:
            # SiliconFlow：reasoning_content 字段，和 GLM 字段名相同，但来自不同 provider
            thinking_text = getattr(message, "reasoning_content", None) or ""
            reply_text    = message.content or ""
            return thinking_text, reply_text

        else:
            # THINKING_PROVIDER_NONE：不支持 thinking，直接返回空推理 + 原始内容
            return "", message.content or ""

    # ── 第七步：流式输出过滤推理 token ──────────────────────────────────────────

    async def _stream_with_thinking(self, stream) -> AsyncGenerator[str, None]:
        """
        流式输出时，过滤掉推理 token，只把最终回答 token yield 给调用方（用户）。

        推理 token 缓存到 self._last_thinking_buffer，流结束后由 _log_thinking() 写日志。

        使用 self._thinking_provider（由模型名推断），不直接读 self.provider。
        """
        tp              = self._thinking_provider   # provider 类型
        thinking_buffer = []                        # 缓存本轮推理内容
        current_block_type = "text"                 # 仅 Anthropic 用，追踪当前 block 类型

        async for chunk in stream:
            if not chunk.choices:
                continue   # 跳过没有 choices 的 chunk（如心跳包）
            delta = chunk.choices[0].delta   # 每个 chunk 的增量内容

            if tp == THINKING_PROVIDER_ANTHROPIC:
                # Anthropic streaming：通过 content_block_start / content_block_delta 事件区分 block 类型
                event_type = getattr(chunk, "type", None)
                if event_type == "content_block_start":
                    # block 开始：记录是 thinking block 还是 text block
                    current_block_type = getattr(chunk.content_block, "type", "text")
                elif event_type == "content_block_delta":
                    if current_block_type == "thinking":
                        # 推理 token：缓存，不推给用户
                        thinking_buffer.append(getattr(delta, "thinking", ""))
                    elif current_block_type == "text":
                        # 回答 token：推给用户
                        text = getattr(delta, "text", "") or ""
                        if text:
                            yield text

            elif tp in (THINKING_PROVIDER_GLM, THINKING_PROVIDER_SILICONFLOW):
                # GLM / SiliconFlow：reasoning_content delta 是推理，content delta 是回答（同一字段不同时刻）
                reasoning = getattr(delta, "reasoning_content", None)
                content   = getattr(delta, "content", None)
                if reasoning:
                    # 推理 token：缓存，不推给用户
                    thinking_buffer.append(reasoning)
                elif content:
                    # 回答 token：推给用户（elif 保证推理阶段不会漏出 content）
                    yield content

            elif tp == THINKING_PROVIDER_MINIMAX:
                # MiniMax streaming：保守处理，以 reasoning_content 区分推理/回答
                # 实际格式以 MiniMax 官方 SDK 为准，此处做最小假设
                reasoning = getattr(delta, "reasoning_content", None)
                content   = getattr(delta, "content", None)
                if reasoning:
                    thinking_buffer.append(reasoning)   # 推理 token：缓存
                elif content:
                    yield content                       # 回答 token：推给用户

            else:
                # THINKING_PROVIDER_NONE：普通模型，直接 yield content token
                content = getattr(delta, "content", None)
                if content:
                    yield content

        # 流结束，把本轮推理内容存入实例变量，供 _log_thinking() 在外部调用
        self._last_thinking_buffer = "".join(thinking_buffer)

    # ── 第八步：推理日志记录 ─────────────────────────────────────────────────────

    def _log_thinking(self, session_id: str, thinking_text: str) -> None:
        """
        把本轮推理过程写入日志文件（只供调试用，不发给用户）。

        日志路径：data/thinking_logs/<session_id>.jsonl
        每条记录包含：时间戳、provider 名、thinking 级别、推理内容。
        追加写入，同一 session 的多轮推理记录在同一个文件里。
        """
        if not thinking_text:
            return   # 推理内容为空则跳过，不写空记录

        log_dir  = Path("data/thinking_logs")
        log_dir.mkdir(parents=True, exist_ok=True)   # 目录不存在时自动创建

        log_file = log_dir / f"{session_id}.jsonl"
        entry = {
            "timestamp": datetime.now().isoformat(),
            "provider":  self._thinking_provider,   # 记录 provider 类型，便于调试
            "level":     self.thinking_level,        # 记录推理级别（off/low/medium/high/xhigh）
            "thinking":  thinking_text,
        }

        # 追加写入（"a" 模式），不覆盖已有记录
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    async def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        session_id: str = "default",  # [Upgrade22 新增] 用于 thinking 日志文件命名，由 agent.py 传入
        session_fast_mode: Optional[bool] = None,  # [Upgrade32 新增] 从 Session 传入的 fast_mode 开关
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

        # [Upgrade31 新增] 创建追踪器（config.diagnostics.trace_enabled = false 时是 NoOpTracer，零开销）
        from core.trace import create_tracer, TraceStage  # 延迟导入，避免循环依赖
        tracer = create_tracer(                           # 根据 config 决定返回真实 Tracer 还是 NoOpTracer
            config=self.config,                           # 传入完整 config，由 create_tracer 读取 diagnostics 块
            session_id=session_id,                        # 传入 session 标识，区分不同会话的 trace
            model=self.model,                             # 传入模型名，记录到 trace 中
        )
        # [Upgrade31] Stage 1: prompt:before — 记录即将发送给 LLM 的消息快照（含消息指纹和 token 估算）
        tracer.record(TraceStage.PROMPT_BEFORE, messages=messages)

        # [Upgrade22 新增] 生成 thinking 参数（只计算一次，供所有 provider/重试共用）
        # _inject_thinking_params 根据 self._thinking_provider 决定注入什么字段，返回的 dict
        # 只包含 thinking 相关的增量字段（thinking/betas/extra_body），不含 model/messages 等基础字段

        # [Upgrade32 新增] 解析 Fast Mode 状态（4层优先级），生效时强制跳过 thinking
        from core.fast_mode import resolve_fast_mode_state  # 延迟导入，避免循环依赖
        fast_state = resolve_fast_mode_state(               # 按 L1-L4 优先级解析 fast mode 状态
            config=self.config,                             # 传入完整 config，供 L2/L3 查找
            session_fast_mode=session_fast_mode,            # L1：session 级开关（由 set_fast_mode 工具设置）
            model=self.model,                               # L2：模型名，用于查找模型级配置
        )

        if fast_state.enabled:
            # Fast Mode 生效：跳过 thinking 参数注入，传空 dict 使本次调用不带 thinking 参数
            logger.debug(f"[llm_client] Fast Mode 生效（source={fast_state.source}），thinking 强制关闭")
            thinking_params = {}   # 空 dict 表示不注入任何 thinking 参数
        else:
            # Fast Mode 未生效：正常使用全局 thinking 配置生成参数
            thinking_params = self._inject_thinking_params({})  # 传空 dict，只收集 thinking 相关字段

        for idx, provider in enumerate(self._providers):
            for attempt in range(1, self._max_retries + 1):
                try:
                    # [Upgrade22 修改] 传入 thinking_params，由 _ProviderClient.chat() 合并进 kwargs
                    # Step 74：记录 LLM 请求日志
                    logger.info("llm_request", extra={
                        "event": "llm_request",
                        "log_module": "llm",
                        "session_id": session_id,
                        "model": provider.cfg.model,
                    })
                    _t0 = time.time()  # 记录请求开始时间
                    result = await provider.chat(messages, tools=tools,
                                                 thinking_params=thinking_params if thinking_params else None)
                    _latency_ms = int((time.time() - _t0) * 1000)  # 计算延迟（毫秒）

                    # [Upgrade22 新增] 从 result 里取出 raw response，用 _parse_thinking_response 解析推理内容
                    # _response 是内部字段，消费后删除，不向上层 Agent 暴露
                    raw_response = result.pop("_response", None)

                    # 统计 token 用量
                    usage = result.pop("_usage", None)
                    if usage:
                        self.total_prompt_tokens += getattr(usage, "prompt_tokens", 0)
                        self.total_completion_tokens += getattr(usage, "completion_tokens", 0)
                    
                    # Step 74：记录 LLM 响应日志
                    logger.info("llm_response", extra={
                        "event": "llm_response",
                        "log_module": "llm",
                        "session_id": session_id,
                        "model": provider.cfg.model,
                        "latency_ms": _latency_ms,
                        "input_tokens": getattr(usage, "prompt_tokens", 0) if usage else 0,
                        "output_tokens": getattr(usage, "completion_tokens", 0) if usage else 0,
                    })

                    # [Upgrade22 新增] 解析 thinking 内容，用正确的 reply_text 替换 result["content"]
                    # 这样 GLM/MiniMax/SiliconFlow 的推理内容不会混入最终回答
                    if raw_response is not None and self._should_use_thinking():
                        thinking_text, reply_text = self._parse_thinking_response(raw_response)
                        result["content"] = reply_text        # 用解析后的纯回答替换原始 content
                        result["_thinking"] = thinking_text   # 把推理内容存在内部字段，供 LLMClient 记日志
                    else:
                        result["_thinking"] = ""   # 不支持 thinking 时给空字符串，保持结构统一

                    # [Upgrade22 新增] 把推理内容写入日志文件（不发给用户）
                    thinking_text_for_log = result.pop("_thinking", "")  # 消费后从 result 里删除
                    self._log_thinking(session_id, thinking_text_for_log)

                    # 记录当前活跃 provider
                    self._current_provider_idx = idx
                    if idx > 0 or attempt > 1:
                        logger.info(
                            f"LLM 调用成功 | provider: {provider.name} | "
                            f"provider_idx: {idx} | attempt: {attempt}"
                        )
                    # [Upgrade31] Stage 4: session:after — 非流式调用成功完成，记录 trace
                    # Upgrade45C：传入真实的 token usage 用于用量统计
                    usage_dict = None
                    if usage:
                        usage_dict = {
                            "prompt_tokens": getattr(usage, "prompt_tokens", 0),
                            "completion_tokens": getattr(usage, "completion_tokens", 0),
                            "total_tokens": getattr(usage, "total_tokens", 0),
                        }
                    tracer.record(TraceStage.SESSION_AFTER, messages=messages, note="ok", usage=usage_dict)
                    return result

                except Exception as e:
                    last_error = e
                    reason = _error_reason(e)

                    if not _should_fallback(e):
                        # 客户端错误（4xx），不重试也不 fallback
                        logger.error(
                            f"LLM 客户端错误（不 fallback）| {provider.name} | {reason}: {e}"
                        )
                        # [Upgrade31] 客户端错误也记录 trace，方便定位失败时的 context 状态
                        tracer.record(TraceStage.SESSION_AFTER, messages=messages, error=str(e))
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
        # [Upgrade31] 所有 provider 失败时记录 trace（方便事后诊断为什么全部失败）
        tracer.record(TraceStage.SESSION_AFTER, messages=messages, error=str(last_error))
        raise RuntimeError(
            f"所有 LLM provider 均不可用。"
            f"最后一次错误：{last_error}。"
            f"尝试过的 provider：{[p.name for p in self._providers]}"
        )

    async def stream_chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        session_id: str = "default",  # [Upgrade22 新增] 用于 thinking 日志文件命名
        session_fast_mode: Optional[bool] = None,  # [Upgrade32 新增] 从 Session 传入的 fast_mode 开关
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

        # [Upgrade31 新增] 创建追踪器（流式路径和非流式路径各自创建独立的 Tracer 实例）
        from core.trace import create_tracer, TraceStage  # 延迟导入，避免循环依赖
        tracer = create_tracer(                           # 根据 config 决定返回真实 Tracer 还是 NoOpTracer
            config=self.config,                           # 传入完整 config
            session_id=session_id,                        # 传入 session 标识
            model=self.model,                             # 传入模型名
        )
        # [Upgrade31] Stage 2: stream:start — 流式请求发出前，记录消息快照
        tracer.record(TraceStage.STREAM_START, messages=messages)

        # [Upgrade22 新增] 生成 thinking 参数（流式路径与非流式路径共用同一逻辑）

        # [Upgrade32 新增] 解析 Fast Mode 状态（4层优先级），生效时强制跳过 thinking
        from core.fast_mode import resolve_fast_mode_state  # 延迟导入，避免循环依赖
        fast_state = resolve_fast_mode_state(               # 按 L1-L4 优先级解析 fast mode 状态
            config=self.config,                             # 传入完整 config，供 L2/L3 查找
            session_fast_mode=session_fast_mode,            # L1：session 级开关
            model=self.model,                               # L2：模型名，用于查找模型级配置
        )

        if fast_state.enabled:
            # Fast Mode 生效：跳过 thinking 参数注入，传空 dict 使本次调用不带 thinking 参数
            logger.debug(f"[llm_client] Stream Fast Mode 生效（source={fast_state.source}），thinking 强制关闭")
            thinking_params = {}   # 空 dict 表示不注入任何 thinking 参数
        else:
            # Fast Mode 未生效：正常使用全局 thinking 配置生成参数
            thinking_params = self._inject_thinking_params({})  # 只包含 thinking 相关增量字段

        for idx, provider in enumerate(self._providers):
            for attempt in range(1, self._max_retries + 1):
                try:
                    # 在同一个 try 块里完整消费 stream，以便捕获 stream 初始化的异常
                    full_content = ""
                    tool_calls_buffer: dict[int, dict] = {}

                    # [Upgrade22 修改] 用 _stream_with_thinking 包裹原始 stream，自动过滤推理 token
                    # _stream_with_thinking 是 AsyncGenerator，yield 的都是最终回答 token（推理 token 被缓存）
                    raw_stream = provider.stream_chat(messages, tools=tools,
                                                     thinking_params=thinking_params if thinking_params else None)

                    # 在这里我们需要同时处理 text token 和 tool_calls，所以直接消费原始 stream
                    # 并在消费过程中过滤 thinking token（复用 _stream_with_thinking 的逻辑）
                    # 注意：_stream_with_thinking 只 yield text token，tool_calls 需要从原始 chunk 读
                    # 因此这里保留原有的 chunk 消费逻辑，只在 text_delta 路径过滤 thinking token

                    # 重新包装：直接使用 _stream_with_thinking 处理文字 token，
                    # 但 tool_calls 仍从原始 stream 解析。
                    # 为保持架构简洁，在这里直接内联 thinking 过滤逻辑（而不是调用 _stream_with_thinking）
                    tp = self._thinking_provider   # provider 类型，决定如何过滤 thinking token
                    thinking_buffer_stream: list[str] = []   # 缓存本次流式推理内容
                    current_block_type_stream = "text"       # 仅 Anthropic 用，追踪当前 block 类型

                    async for chunk in raw_stream:
                        if not chunk.choices:
                            continue   # 跳过无 choices 的心跳 chunk

                        delta = chunk.choices[0].delta   # 取本 chunk 的增量内容

                        # ── [Upgrade22] thinking 过滤：根据 provider 决定是否缓存/丢弃推理 token ──
                        if tp == THINKING_PROVIDER_ANTHROPIC:
                            # Anthropic streaming：通过 chunk.type 和 content_block 事件区分 thinking/text
                            event_type = getattr(chunk, "type", None)
                            if event_type == "content_block_start":
                                # 记录当前 block 类型（thinking 或 text）
                                current_block_type_stream = getattr(chunk.content_block, "type", "text")
                            elif event_type == "content_block_delta":
                                if current_block_type_stream == "thinking":
                                    # 推理 token：缓存，不 yield 给上层
                                    thinking_buffer_stream.append(getattr(delta, "thinking", ""))
                                elif current_block_type_stream == "text":
                                    # 回答 token：正常 yield
                                    text = getattr(delta, "text", "") or ""
                                    if text:
                                        full_content += text
                                        yield {"type": "text_delta", "delta": text}
                            # Anthropic streaming 不使用 delta.tool_calls，跳过下面的 tool_calls 处理

                        elif tp in (THINKING_PROVIDER_GLM, THINKING_PROVIDER_SILICONFLOW):
                            # GLM / SiliconFlow：reasoning_content 是推理，content 是回答（两者互斥）
                            reasoning = getattr(delta, "reasoning_content", None)
                            content   = getattr(delta, "content", None)
                            if reasoning:
                                thinking_buffer_stream.append(reasoning)   # 缓存推理 token，不 yield
                            elif content:
                                full_content += content
                                yield {"type": "text_delta", "delta": content}
                            # tool_calls 处理同下

                        elif tp == THINKING_PROVIDER_MINIMAX:
                            # MiniMax：reasoning_content 是推理，content 是回答
                            reasoning = getattr(delta, "reasoning_content", None)
                            content   = getattr(delta, "content", None)
                            if reasoning:
                                thinking_buffer_stream.append(reasoning)   # 缓存推理 token，不 yield
                            elif content:
                                full_content += content
                                yield {"type": "text_delta", "delta": content}

                        else:
                            # THINKING_PROVIDER_NONE：普通模型，直接处理 content
                            if delta.content:
                                full_content += delta.content
                                yield {"type": "text_delta", "delta": delta.content}

                        # tool_calls 不受 thinking 影响，统一在这里处理（Anthropic 除外，它不用 tool_calls delta）
                        if tp != THINKING_PROVIDER_ANTHROPIC and delta.tool_calls:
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

                    # Stream 正常结束，把本轮推理内容存入实例变量，供外部记日志
                    self._last_thinking_buffer = "".join(thinking_buffer_stream)

                    # [Upgrade22 新增] 把流式推理内容写入日志文件（不发给用户）
                    self._log_thinking(session_id, self._last_thinking_buffer)

                    # Stream 正常结束，yield 已组装的 tool_calls
                    for tc_idx in sorted(tool_calls_buffer.keys()):
                        yield {"type": "tool_call", "tool_call": tool_calls_buffer[tc_idx]}

                    yield {"type": "done", "full_content": full_content}

                    # [Upgrade31] Stage 3: stream:end — 流式响应接收完成，记录 trace
                    tracer.record(TraceStage.STREAM_END, note="stream_complete")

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
                        # [Upgrade31] 流式客户端错误也记录 trace
                        tracer.record(TraceStage.STREAM_END, error=str(e))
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

        # [Upgrade31] 所有 provider 流式调用失败时记录 trace
        tracer.record(TraceStage.STREAM_END, error=str(last_error))
        raise RuntimeError(f"Stream 所有 provider 失败：{last_error}")
