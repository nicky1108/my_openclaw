"""
context_engine.py — Context Engine 接口定义

设计目标：
  把「如何给 LLM 组装上下文」抽成可替换的 ABC 接口，
  让不同的引擎（Legacy / Smart / 自定义）都能插拔。
  参考 openclaw src/context-engine/types.ts

Upgrade 28 新增：
  引擎插件化核心抽象层，agent.py 只依赖此接口，不再硬编码截取逻辑。
"""

from abc import ABC, abstractmethod    # ABC = 抽象基类工具库，强制子类实现 abstractmethod
from dataclasses import dataclass, field  # dataclass 自动生成 __init__/__repr__，减少样板代码
from typing import Optional            # Optional[X] 等价于 Union[X, None]，标注可为 None 的字段


@dataclass
class ContextEngineInfo:
    """
    引擎元信息数据类。
    用于注册表展示、日志标识，以及将来可能的健康检查接口。
    """
    id: str          # 引擎唯一标识（如 "legacy" / "smart"），config.json 里用此 ID 切换
    name: str        # 引擎人类可读名称，用于日志和调试输出
    version: str = "1.0.0"        # 版本号，默认 1.0.0，方便多版本并存时区分
    owns_compaction: bool = False  # True 表示引擎自己管理压缩生命周期，agent.py 不再介入压缩


@dataclass
class AssembleResult:
    """
    assemble() 的返回值：组装好的消息列表 + token 估算。

    设计意图：
    - agent.py 直接把 messages 传给 LLM，不再自己做 messages[-N:] 截取
    - estimated_tokens 供调用方做 token 预算判断（引擎自己计算，0 表示未知）
    - system_prompt_addition 允许引擎向 system prompt 注入额外片段（如检索结果摘要）
    """
    messages: list           # 有序消息列表，直接发给 LLM，由引擎负责截取/排序
    estimated_tokens: int    # 估算 token 数，0 表示未知（Legacy 引擎不计算 token）
    system_prompt_addition: Optional[str] = None  # 引擎额外注入的 system prompt 片段（可选）


@dataclass
class CompactResult:
    """
    compact() 的返回值，描述本次压缩操作的结果。

    设计意图：
    - ok=False 表示压缩过程出错，调用方应记录日志并跳过本次压缩
    - compacted=False 且 ok=True 表示 token 未超限，本次是空操作
    - reason 区分不同情况：below_budget / delegated_to_runtime / error 等
    """
    ok: bool             # 是否成功执行（False 表示出错，不是"没有压缩"）
    compacted: bool      # 是否实际发生了压缩（token 未超限时为 False）
    reason: Optional[str] = None           # 未压缩原因或错误原因，供日志使用
    tokens_before: int = 0                 # 压缩前 token 数（可选，引擎提供时有意义）
    tokens_after: Optional[int] = None     # 压缩后 token 数（可选，部分引擎不计算）
    summary: Optional[str] = None         # 压缩摘要（LLM 生成的摘要字符串，可选）


@dataclass
class IngestResult:
    """
    ingest() 的返回值，描述消息入库结果。

    设计意图：
    - ingested=True 表示消息成功入库（写入 FTS5 等索引）
    - ingested=False 表示重复、无操作或引擎不支持（Legacy 引擎始终返回 False）
    """
    ingested: bool   # True 表示消息已入库，False 表示重复/无操作/不支持


class ContextEngine(ABC):
    """
    Context Engine 抽象基类。

    所有 Context Engine 实现必须继承此类并实现 assemble() 和 compact()。
    其他方法提供默认无操作实现，子类按需覆盖。

    生命周期：
    1. 启动时通过 register_*_engine() 注册到 ContextEngineRegistry
    2. 每次 agent.py 处理用户消息时，通过 registry.resolve() 获取引擎实例
    3. 调用 assemble() 获取要发给 LLM 的消息列表
    4. 调用 compact() 判断是否需要压缩上下文
    5. 服务关闭时调用 dispose() 释放资源
    """

    @property
    @abstractmethod
    def info(self) -> ContextEngineInfo:
        """
        引擎元信息（子类必须实现）。
        用于日志标识和注册表展示，让不同引擎可以自我描述。
        """
        ...  # 抽象属性，不提供默认实现，子类强制实现

    async def ingest(self, session_id: str, message: dict) -> IngestResult:
        """
        消息入库钩子——每条新消息追加到 session 时调用。

        默认 no-op：Legacy 引擎不需要额外存储，SessionManager 已经管了消息持久化。
        Smart 引擎覆盖此方法，把消息写入 FTS5 索引以便后续语义检索。

        参数：
            session_id: 当前会话 ID，用于隔离不同会话的索引
            message:    新消息 dict（含 role、content 等字段）
        """
        return IngestResult(ingested=False)  # 默认不入库，子类按需覆盖

    async def after_turn(
        self,
        session_id: str,
        messages: list,
        token_budget: Optional[int] = None,
    ) -> None:
        """
        每轮对话结束后的维护钩子。

        默认 no-op。可用于：
        - 触发后台压缩（如 token 接近预算时自动压缩）
        - 更新内部索引（如把本轮新消息写入 FTS5）
        - 清理临时状态

        参数：
            session_id:   当前会话 ID
            messages:     本轮结束后的完整消息列表
            token_budget: 可选 token 预算，超出时建议触发压缩
        """
        pass  # 默认无操作，不影响主流程

    @abstractmethod
    async def assemble(
        self,
        session_id: str,
        messages: list,
        token_budget: Optional[int] = None,
        prompt: Optional[str] = None,
        model: Optional[str] = None,
    ) -> AssembleResult:
        """
        核心方法：给定完整消息历史和 token 预算，返回要发给 LLM 的有序消息列表。

        这是替换 agent.py 里 messages[-N:] 截取的关键接口。
        不同引擎可以实现不同的截取/检索策略：
        - Legacy：直接 messages[-MAX_MESSAGES:]
        - Smart：最近 K 条 + FTS5 语义检索历史

        参数：
            session_id:   当前会话 ID（Smart 引擎用于查询该会话的 FTS5 索引）
            messages:     完整消息历史列表（由 SessionManager 提供）
            token_budget: 可选 token 预算，超出时引擎应裁剪消息
            prompt:       当前用户输入（Smart 引擎用于 FTS5 语义检索关键词）
            model:        当前模型名称（部分引擎可能针对模型调整策略，可选）

        返回：
            AssembleResult，其中 messages 字段直接传给 LLM
        """
        ...  # 抽象方法，子类强制实现

    @abstractmethod
    async def compact(
        self,
        session_id: str,
        token_budget: Optional[int] = None,
        force: bool = False,
        current_token_count: Optional[int] = None,
    ) -> CompactResult:
        """
        压缩上下文：减少 token 占用。

        可以通过创建摘要、截断旧轮次等方式减少 token 占用。
        Legacy 和 Smart 引擎都返回 reason="delegated_to_runtime"，
        表示实际压缩委托给 agent.py 里的 compact_messages() 函数。

        参数：
            session_id:          当前会话 ID
            token_budget:        可选 token 预算上限
            force:               True 表示强制压缩（忽略 token_budget 检查）
            current_token_count: 当前实际 token 数（由调用方提供）

        返回：
            CompactResult，描述压缩操作结果
        """
        ...  # 抽象方法，子类强制实现

    async def dispose(self) -> None:
        """
        释放引擎持有的资源（数据库连接、文件句柄等）。

        默认 no-op。服务关闭时应调用此方法。
        Smart 引擎如果持有数据库连接，应覆盖此方法关闭连接。
        """
        pass  # 默认无操作，不持有资源的引擎无需覆盖
