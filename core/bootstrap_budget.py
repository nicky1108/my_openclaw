"""
Bootstrap 注入预算管理模块
用于管理 System Prompt 中注入的身份文件的 token 预算，防止超出限制
"""

from dataclasses import dataclass
from typing import Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class InjectionResult:
    """单次文件注入的结果"""
    file_name: str                    # 文件名
    original_tokens: int              # 原始 token 数
    injected_tokens: int              # 实际注入 token 数（截断后）
    content: str                      # 实际注入内容
    was_truncated: bool               # 是否被截断


class BootstrapBudget:
    """Bootstrap 注入预算管理器"""

    def __init__(self, config: dict):
        """初始化预算管理器

        Args:
            config: 配置字典，包含 bootstrap_budget 配置块
        """
        # 读取 bootstrap_budget 配置，如果不存在则使用默认配置
        budget_config = config.get("bootstrap_budget", {})

        # 是否启用预算管理
        self.enabled = budget_config.get("enabled", True)
        # 所有文件加起来的最大 token 数
        self.total_limit = budget_config.get("total_limit", 4000)
        # 每个文件的单独上限
        self.per_file_limits = budget_config.get("per_file_limits", {})
        # tiktoken 编码名称
        encoding_name = budget_config.get("encoding", "cl100k_base")

        # 初始化 tiktoken 编码器
        self._encoder = None
        if self.enabled:
            try:
                import tiktoken
                self._encoder = tiktoken.get_encoding(encoding_name)
                logger.info(f"BootstrapBudget 使用 tiktoken 编码: {encoding_name}")
            except ImportError:
                logger.warning("tiktoken 未安装，退化为字符估算（4 字符 ≈ 1 token）")
            except Exception as e:
                logger.warning(f"初始化 tiktoken 失败: {e}，退化为字符估算")

    def count_tokens(self, text: str) -> int:
        """计算文本的 token 数

        Args:
            text: 待计算的文本

        Returns:
            token 数量
        """
        if not text:
            return 0
        # 如果有 tiktoken 编码器，使用它精确计算
        if self._encoder:
            return len(self._encoder.encode(text))
        # fallback：按字符估算（4 字符 ≈ 1 token）
        return len(text) // 4

    def truncate_to_tokens(self, text: str, max_tokens: int) -> str:
        """截断文本到指定 token 数以内

        Args:
            text: 原始文本
            max_tokens: 最大 token 数

        Returns:
            截断后的文本
        """
        if not text:
            return ""

        # 使用 tiktoken 编码后截断
        if self._encoder:
            tokens = self._encoder.encode(text)
            if len(tokens) <= max_tokens:
                return text
            # 截断 token 列表，再解码回文本
            return self._encoder.decode(tokens[:max_tokens])

        # fallback：按字符截断（假设 4 字符 = 1 token）
        max_chars = max_tokens * 4
        return text[:max_chars]

    def inject_file(self, file_name: str, content: str) -> InjectionResult:
        """处理单个文件的注入

        Args:
            file_name: 文件名
            content: 文件内容

        Returns:
            InjectionResult 包含注入结果
        """
        # 预算管理未启用，直接返回完整内容
        if not self.enabled:
            return InjectionResult(
                file_name=file_name,
                original_tokens=self.count_tokens(content),
                injected_tokens=self.count_tokens(content),
                content=content,
                was_truncated=False
            )

        # 获取该文件的 token 上限（没有则用总上限）
        max_tokens = self.per_file_limits.get(file_name, self.total_limit)

        # 计算原始 token 数
        original_tokens = self.count_tokens(content)

        # 如果超出上限，进行截断
        if original_tokens > max_tokens:
            truncated_content = self.truncate_to_tokens(content, max_tokens)
            injected_tokens = self.count_tokens(truncated_content)
            return InjectionResult(
                file_name=file_name,
                original_tokens=original_tokens,
                injected_tokens=injected_tokens,
                content=truncated_content,
                was_truncated=True
            )

        # 未超出上限，直接返回
        return InjectionResult(
            file_name=file_name,
            original_tokens=original_tokens,
            injected_tokens=original_tokens,
            content=content,
            was_truncated=False
        )

    def build_injection_block(self, files: dict[str, str]) -> tuple[str, list[str]]:
        """批量处理多个文件，生成注入文本和截断警告列表

        Args:
            files: {file_name: content} 字典

        Returns:
            (injection_text, warnings_list) 元组
        """
        # 预算管理未启用，直接拼接所有文件
        if not self.enabled:
            parts = []
            for file_name, content in files.items():
                if content:
                    parts.append(f"## {file_name}\n{content}\n")
            return "\n".join(parts), []

        results = []           # 存储每个文件的注入结果
        total_tokens_used = 0  # 已使用的总 token 数
        warnings = []          # 截断警告列表

        for file_name, content in files.items():
            if not content:
                continue

            # 先应用 per-file 预算
            result = self.inject_file(file_name, content)

            # 检查是否超出总预算
            if total_tokens_used + result.injected_tokens > self.total_limit:
                remaining = max(0, self.total_limit - total_tokens_used)

                # 剩余预算不足 100 tokens，跳过该文件
                if remaining < 100:
                    warnings.append(f"⚠️ {file_name} 因总预算不足被完全跳过，如需完整内容请使用工具查询")
                    continue

                # 重新截断到剩余预算
                truncated = self.truncate_to_tokens(content, remaining)
                result = InjectionResult(
                    file_name=file_name,
                    original_tokens=result.original_tokens,
                    injected_tokens=self.count_tokens(truncated),
                    content=truncated,
                    was_truncated=True
                )

            results.append(result)
            total_tokens_used += result.injected_tokens

            # 记录截断警告
            if result.was_truncated:
                warnings.append(
                    f"⚠️ {file_name} 已被截断（原文 {result.original_tokens} tokens，"
                    f"注入 {result.injected_tokens} tokens），如需完整内容请使用工具查询"
                )

        # 拼接注入文本
        parts = []

        # 如有截断，在开头加警告段落告知 LLM
        if warnings:
            parts.append(
                "\n## ⚠️ 以下文件因 token 预算限制被截断，如需完整内容请使用工具查询：\n"
                + "\n".join(f"  - {w}" for w in warnings) + "\n"
            )

        # 添加每个文件的内容
        for r in results:
            parts.append(f"## {r.file_name}\n{r.content}\n")

        return "\n".join(parts), warnings


# 全局预算管理器实例
bootstrap_budget: Optional[BootstrapBudget] = None


def init_bootstrap_budget(config: dict) -> BootstrapBudget:
    """初始化全局预算管理器

    Args:
        config: 配置字典

    Returns:
        BootstrapBudget 实例
    """
    global bootstrap_budget
    bootstrap_budget = BootstrapBudget(config)
    return bootstrap_budget
