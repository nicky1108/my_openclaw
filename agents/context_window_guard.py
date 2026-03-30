# agents/context_window_guard.py
# Context Window Guard：三级保护机制（警告 / Compaction / 截断）
# Step 65 新增：防止对话历史撑爆 token 上限

import logging                                   # 日志模块
from dataclasses import dataclass                # 数据类装饰器

logger = logging.getLogger(__name__)             # 获取当前模块的 logger


# ── 常见模型的 Context Window 大小（tokens）────────────────────────────────
# 不同模型有不同的上下文窗口大小，这里定义常见模型的值
# 未知模型使用 default 的保守估计
MODEL_CONTEXT_WINDOWS = {
    # Anthropic Claude 系列（200K context）
    "claude-opus-4-5": 200_000,                  # Claude 4 Opus
    "claude-opus-4": 200_000,                    # Claude 4 Opus（简写）
    "claude-3-5-sonnet-latest": 200_000,         # Claude 3.5 Sonnet
    "claude-3-5-sonnet-20241022": 200_000,       # Claude 3.5 Sonnet（带日期）
    "claude-3-haiku-20240307": 200_000,          # Claude 3 Haiku
    "claude-3-opus-20240229": 200_000,           # Claude 3 Opus

    # OpenAI GPT-4 系列（128K context）
    "gpt-4o": 128_000,                           # GPT-4o
    "gpt-4o-mini": 128_000,                      # GPT-4o Mini
    "gpt-4-turbo": 128_000,                      # GPT-4 Turbo
    "gpt-4": 128_000,                            # GPT-4
    "gpt-3.5-turbo": 16_000,                     # GPT-3.5 Turbo（较小窗口）

    # DeepSeek 系列
    "deepseek-chat": 64_000,                     # DeepSeek Chat
    "deepseek-reasoner": 64_000,                 # DeepSeek Reasoner

    # MiniMax 系列
    "MiniMax-M2.7": 128_000,                     # MiniMax M2.7

    # 智谱 GLM 系列
    "glm-4": 128_000,                            # GLM-4
    "glm-4-plus": 128_000,                       # GLM-4 Plus

    # 默认值（保守估计）
    "default": 128_000,                          # 未知模型的保守估计
}


def estimate_tokens(messages: list[dict]) -> int:
    """
    估算消息列表的 token 数。

    两种方案：
    1. 精确方案：用 tiktoken 库（如果已安装）
    2. 粗估方案：字符数 / 3（中英文混合的粗估）

    参数：
        messages: OpenAI 格式的消息列表

    返回：
        int: 估算的 token 数
    """
    try:
        # 尝试使用 tiktoken 进行精确计算
        import tiktoken                           # OpenAI 的 token 计数库
        enc = tiktoken.get_encoding("cl100k_base")  # 使用 cl100k 编码（GPT-4/3.5 通用）
        total = 0

        for msg in messages:
            content = msg.get("content", "")      # 获取消息内容

            # 处理多模态消息（内容是列表，可能包含图片）
            if isinstance(content, list):
                # 提取所有文本部分
                text_parts = [
                    p.get("text", "")             # 获取文本内容
                    for p in content
                    if isinstance(p, dict) and p.get("type") == "text"  # 只取文本类型
                ]
                content = " ".join(text_parts)    # 合并所有文本

            # 计算 token 数
            total += len(enc.encode(str(content)))  # 编码并计数
            total += 4                            # 每条消息的 role/format overhead

        return total

    except ImportError:
        # tiktoken 未安装，使用字符数粗估
        # 中文约 1.5 字/token，英文约 4 字/token，综合取 3
        total_chars = 0

        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, list):
                # 多模态消息，转为字符串
                content = str(content)
            total_chars += len(str(content))      # 累计字符数

        return total_chars // 3                   # 粗估：字符数除以 3


def get_model_context_window(model: str) -> int:
    """
    获取指定模型的上下文窗口大小。

    参数：
        model: 模型名称

    返回：
        int: 上下文窗口大小（tokens）
    """
    # 尝试精确匹配
    if model in MODEL_CONTEXT_WINDOWS:
        return MODEL_CONTEXT_WINDOWS[model]

    # 尝试部分匹配（模型名可能包含版本号或其他后缀）
    model_lower = model.lower()
    for key, value in MODEL_CONTEXT_WINDOWS.items():
        if key.lower() in model_lower or model_lower in key.lower():
            return value

    # 未匹配到，使用默认值
    logger.debug(f"[ContextGuard] 未知模型 {model}，使用默认上下文窗口 {MODEL_CONTEXT_WINDOWS['default']}")
    return MODEL_CONTEXT_WINDOWS["default"]


@dataclass
class GuardResult:
    """
    Context Window Guard 检查结果。

    包含处理后的消息列表、警告信息、行动类型和 token 统计。
    """
    messages: list                               # 处理后的消息列表（可能被截断）
    warning: str | None                          # 需要注入 System Prompt 的警告（None 表示无）
    action: str                                  # "ok" / "warn" / "compact" / "truncate"
    current_tokens: int                          # 当前 token 估算
    max_tokens: int                              # 模型上限
    ratio: float = 0.0                           # 使用比例（Step 65 新增）


class ContextWindowGuard:
    """
    Context Window 三级保护机制。

    阈值和对应行动：
    - < 80%：正常，无操作（ok）
    - 80%~95%：警告，注入提示给 LLM（warn）
    - 95%~99%：触发 Compaction 压缩对话历史（compact）
    - > 99%：紧急截断最早消息（truncate）

    设计目的：
    - 防止对话历史撑爆 token 上限导致 API 报错
    - 给 LLM 主动提示，让其帮忙管理上下文
    - 在极端情况下自动截断，保证服务不中断
    """

    def __init__(
        self,
        model: str = "default",
        warn_threshold: float = 0.80,             # 警告阈值（80%）
        compact_threshold: float = 0.95,          # Compaction 阈值（95%）
        truncate_threshold: float = 0.99,         # 截断阈值（99%）
    ):
        """
        初始化 Context Window Guard。

        参数：
            model: 模型名称（用于获取上下文窗口大小）
            warn_threshold: 警告阈值（默认 80%）
            compact_threshold: Compaction 阈值（默认 95%）
            truncate_threshold: 截断阈值（默认 99%）
        """
        self.model = model
        self.max_tokens = get_model_context_window(model)  # 获取模型上下文窗口
        self.warn_threshold = warn_threshold      # 保存警告阈值
        self.compact_threshold = compact_threshold  # 保存 Compaction 阈值
        self.truncate_threshold = truncate_threshold  # 保存截断阈值

        logger.info(
            f"[ContextGuard] 初始化 | model={model} | "
            f"max_tokens={self.max_tokens:,} | "
            f"阈值: warn={warn_threshold:.0%}, compact={compact_threshold:.0%}, truncate={truncate_threshold:.0%}"
        )

    def check(self, messages: list[dict]) -> GuardResult:
        """
        检查 token 用量，返回处理后的消息和行动建议。

        参数：
            messages: 当前消息列表

        返回：
            GuardResult: 包含处理结果的数据对象
        """
        # 估算当前 token 用量
        current = estimate_tokens(messages)
        ratio = current / self.max_tokens         # 计算使用比例

        # ── 第一级：正常（< 80%）────────────────────────────────────
        if ratio < self.warn_threshold:
            return GuardResult(
                messages=messages,
                warning=None,
                action="ok",
                current_tokens=current,
                max_tokens=self.max_tokens,
                ratio=ratio,
            )

        # 构建基础警告信息
        pct = ratio * 100                          # 转换为百分比
        warning = (
            f"⚠️ 对话历史已使用 {pct:.0f}% 的上下文窗口"
            f"（约 {current:,}/{self.max_tokens:,} tokens）。"
            "重要信息请主动总结，避免上下文丢失。"
        )

        # ── 第二级：仅警告（80%~95%）────────────────────────────────
        if ratio < self.compact_threshold:
            logger.warning(f"[ContextGuard] {pct:.0f}% 已用，发出警告")
            return GuardResult(
                messages=messages,
                warning=warning,
                action="warn",
                current_tokens=current,
                max_tokens=self.max_tokens,
                ratio=ratio,
            )

        # ── 第三级：需要 Compaction（95%~99%）──────────────────────
        if ratio < self.truncate_threshold:
            logger.warning(f"[ContextGuard] {pct:.0f}% 已用，触发 Compaction")
            return GuardResult(
                messages=messages,
                warning=warning,
                action="compact",
                current_tokens=current,
                max_tokens=self.max_tokens,
                ratio=ratio,
            )

        # ── 第四级：紧急截断（> 99%）────────────────────────────────
        logger.error(f"[ContextGuard] {pct:.0f}% 已用，执行紧急截断")

        # 保留 system 消息 + 最近 20 条非 system 消息
        system_msgs = [m for m in messages if m.get("role") == "system"]
        non_system = [m for m in messages if m.get("role") != "system"]

        # 截断：保留最近的 20 条非 system 消息
        truncated = system_msgs + non_system[-20:]

        # 计算截断了多少条
        truncated_count = len(messages) - len(truncated)
        warning_truncate = warning + f"（已自动截断早期 {truncated_count} 条消息）"

        return GuardResult(
            messages=truncated,
            warning=warning_truncate,
            action="truncate",
            current_tokens=current,
            max_tokens=self.max_tokens,
            ratio=ratio,
        )

    def update_model(self, model: str):
        """
        更新模型（当切换模型时调用）。

        参数：
            model: 新的模型名称
        """
        if model != self.model:
            self.model = model
            self.max_tokens = get_model_context_window(model)
            logger.info(f"[ContextGuard] 更新模型 | model={model} | max_tokens={self.max_tokens:,}")
