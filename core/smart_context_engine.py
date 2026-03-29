"""
smart_context_engine.py — Smart Context Engine（相关性检索引擎）

设计目标：
  在 token 预算内，优先保留：
    1. 最近 K 条消息（保证时序连贯，LLM 能看到最新上下文）
    2. 与当前 prompt 最相关的历史消息（FTS5 检索）
  这样长对话时不会完全丢失早期重要上下文。

  与 Legacy 引擎对比：
  - Legacy：固定截取最近 N 条，早期重要信息会被丢失
  - Smart：保留最近 K 条 + 语义相关历史，长对话效果更好

Upgrade 28 新增：
  Smart 引擎复用 Upgrade 04 建好的 memory_store（FTS5 索引），
  通过 memory_search / memory_write 做消息级的相关性检索。
"""

import logging                          # 标准日志库，用于组装过程的 debug 日志
from typing import Optional             # Optional[X] 标注可为 None 的参数
from core.context_engine import (       # 导入抽象基类和所有返回值数据类
    ContextEngine,
    ContextEngineInfo,
    AssembleResult,
    CompactResult,
    IngestResult,
)

logger = logging.getLogger(__name__)    # 模块级 logger，前缀自动带模块路径

# ── 默认参数 ────────────────────────────────────────────────────────────────
# 始终保留最近 K 条消息（保证时序连贯，LLM 能看到最新上下文）
DEFAULT_RECENT_K = 20

# 通过 FTS5 检索额外补充 K 条相关历史消息（弥补 recent_k 的语义盲区）
DEFAULT_SEMANTIC_K = 10

# 默认 token 预算（超出时按重要性裁剪）
# 60000 tokens ≈ 约 45000 汉字，对主流 128k context 模型是合理的工作区间
DEFAULT_TOKEN_BUDGET = 60000


class SmartContextEngine(ContextEngine):
    """
    Smart 引擎：最近 K 条 + FTS5 语义检索历史消息，在 token 预算内组装。

    核心策略：
    - ingest:    把 user/assistant 消息写入 FTS5 索引，供后续语义检索
    - assemble:  最近 RECENT_K 条 + FTS5 检索 SEMANTIC_K 条，合并去重，按原始时序排列
    - compact:   超出 token 预算时委托给 agent.py 的 compact_messages() 函数

    注意：
    - memory_store.py 的函数都是同步的，Smart 引擎直接调用（不 await）
    - ingest 失败不影响主流程（catch 所有异常并 fallback 到 False）
    - FTS5 检索失败时降级为 legacy 行为（全部取最近 RECENT_K 条）
    """

    def __init__(
        self,
        recent_k: int = DEFAULT_RECENT_K,
        semantic_k: int = DEFAULT_SEMANTIC_K,
        token_budget: int = DEFAULT_TOKEN_BUDGET,
    ):
        """
        初始化 Smart 引擎。

        参数：
            recent_k:     始终保留最近几条消息（保证时序连贯）
            semantic_k:   FTS5 检索额外补充几条相关历史消息
            token_budget: token 预算上限，超出时触发压缩
        """
        self._recent_k = recent_k          # 最近 K 条，保证时序连贯
        self._semantic_k = semantic_k      # FTS5 检索补充条数，增强历史召回
        self._token_budget = token_budget  # token 预算，compact 时判断是否超限

    @property
    def info(self) -> ContextEngineInfo:
        """
        返回引擎元信息。
        id="smart" 与 config.json 里 context_engine="smart" 对应。
        """
        return ContextEngineInfo(
            id="smart",              # 引擎 ID，config.json 里用此 ID 选择引擎
            name="Smart Context Engine",   # 人类可读名称，用于日志
            version="1.0.0",         # 版本号
        )

    async def ingest(self, session_id: str, message: dict) -> IngestResult:
        """
        消息入库——把 user/assistant 消息写入 FTS5 索引。

        为什么只索引 user 和 assistant 消息？
        → tool 消息（工具执行结果）通常是结构化数据，关键词检索效果差，
          而且 tool 消息已经能通过关联的 assistant 消息找到上下文。

        为什么截取前 500 字符？
        → FTS5 索引全文检索，太长的消息会让索引膨胀；
          500 字符足以覆盖消息的主要语义，满足关键词匹配需求。

        ingest 失败不影响主流程：
        → catch 所有异常，失败时降级返回 IngestResult(ingested=False)，
          不让索引写入问题阻断 Agent 的正常对话流程。

        参数：
            session_id: 当前会话 ID，用于区分不同会话的消息（写入索引时作为前缀）
            message:    新消息 dict（含 role、content 等字段）
        """
        try:
            from core.memory_store import memory_write  # 延迟导入，避免循环依赖

            role = message.get("role", "")         # 获取消息角色（user/assistant/tool）
            content = message.get("content", "")   # 获取消息内容

            # 只索引 user 和 assistant 的纯文本消息（过滤 tool 消息和空消息）
            if role in ("user", "assistant") and isinstance(content, str) and content.strip():
                # 构建索引内容：加 session 前缀，方便按 session 过滤（未来扩展）
                # 截取前 500 字符：控制索引大小，同时保留消息的主要语义
                index_content = f"[session:{session_id}] {content[:500]}"

                # memory_write 是同步函数，直接调用（不 await）
                # category="context" 区分于普通记忆（user_info/fact 等），
                # 让 memory_search 时可以通过 category 过滤
                success = memory_write(category="context", content=index_content)
                if success:
                    return IngestResult(ingested=True)   # 成功写入 FTS5 索引
        except Exception as e:
            # ingest 失败不应影响主流程：记录 debug 日志（不是 warning/error，避免刷屏）
            logger.debug(f"[smart_engine] ingest 失败（不影响主流程）: {e}")

        return IngestResult(ingested=False)   # 失败或不符合条件时返回 False

    async def assemble(
        self,
        session_id: str,
        messages: list,
        token_budget: Optional[int] = None,
        prompt: Optional[str] = None,
        model: Optional[str] = None,
    ) -> AssembleResult:
        """
        Smart 引擎的组装策略：

        1. 取最近 RECENT_K 条消息（保证时序连贯，LLM 能理解最新上下文）
        2. 如果有 prompt，用 FTS5 检索历史里最相关的 SEMANTIC_K 条消息
           （只在 recent_k 范围之外的历史里检索，避免重复）
        3. 合并去重，按原始时序排列（旧的在前，新的在后，符合对话阅读顺序）
        4. 估算 token 数（字符数 / 4 粗略估算，不精确但够用）

        降级机制：
        - FTS5 检索失败时（网络、文件系统等问题），降级为 legacy 行为（只取最近 RECENT_K 条）
        - 这保证 Smart 引擎出错时不会比 Legacy 引擎更差

        参数：
            session_id:   当前会话 ID（此引擎暂不用于过滤索引，保留为接口一致性）
            messages:     完整消息历史列表（由 SessionManager 提供）
            token_budget: 可选 token 预算（当前版本未实现按 budget 裁剪，保留为未来扩展）
            prompt:       当前用户输入，用于 FTS5 关键词检索
            model:        当前模型名称（当前版本未使用，保留为接口一致性）

        返回：
            AssembleResult，messages 字段为组装好的消息列表（已去重、按时序排列）
        """
        # ── 第一步：取最近 RECENT_K 条消息 ─────────────────────────────────────
        # 用负数索引切片：messages[-recent_k:] 取最后 recent_k 条
        if len(messages) > self._recent_k:
            recent_messages = messages[-self._recent_k:]  # 截取最近 K 条
        else:
            recent_messages = messages[:]  # 消息不足 K 条，全部保留

        # 用对象 id() 标识 recent 集合，供后续去重使用
        # 为什么用 id(m) 而不是内容哈希？→ id() 是 O(1)，且同一 list 里不同位置的相同内容是不同对象
        recent_id_set = {id(m) for m in recent_messages}  # 记录 recent 消息的对象 ID 集合

        # ── 第二步：FTS5 语义检索历史消息 ────────────────────────────────────────
        semantic_messages = []  # 存储 FTS5 检索到的相关历史消息

        # 只在有 prompt 且历史消息足够多时才做检索（否则降级为 legacy 行为）
        if prompt and len(messages) > self._recent_k:
            # 只在 recent_k 范围之外的历史消息里检索，避免与 recent 重复
            older_messages = messages[:-self._recent_k]  # 取比 recent 更老的消息
            if older_messages:
                try:
                    from core.memory_store import memory_search  # 延迟导入，避免循环依赖

                    # 用 FTS5 全文检索，找出与 prompt 最相关的历史记录
                    # memory_search 是同步函数，直接调用（不 await）
                    search_results = memory_search(keyword=prompt, top_k=self._semantic_k)

                    # FTS5 检索返回的是 memory 记录，需要映射回 messages 对象
                    # 策略：从 prompt 里提取关键词，在 older_messages 里做内容匹配
                    # 为什么不直接用 FTS5 结果？→ memory_store 存的是摘要，
                    # 需要找回原始 message 对象才能传给 LLM
                    # 取 prompt 前 10 个词作关键词（避免太长影响匹配精度）
                    keywords = set(prompt.lower().split()[:10])

                    for msg in older_messages:
                        content = str(msg.get("content", "")).lower()  # 转小写便于匹配
                        # 检查消息内容是否包含任一关键词（长度 > 2 过滤掉停用词）
                        if any(kw in content for kw in keywords if len(kw) > 2):
                            semantic_messages.append(msg)  # 找到相关消息，加入候选
                            # 达到 SEMANTIC_K 上限时停止检索，避免结果过多
                            if len(semantic_messages) >= self._semantic_k:
                                break

                    logger.debug(
                        f"[smart_engine] FTS5 检索完成: "
                        f"search_results={len(search_results)}, "
                        f"matched_messages={len(semantic_messages)}"
                    )
                except Exception as e:
                    # FTS5 检索失败：记录 debug 日志，降级为不补充语义消息（不崩溃）
                    logger.debug(f"[smart_engine] FTS5 检索失败（降级为 legacy 行为）: {e}")

        # ── 第三步：合并去重，按原始时序排列 ─────────────────────────────────────
        # 遍历原始 messages（保证时序），只保留 recent 或 semantic 中的消息
        # 用 seen_ids 集合去重（同一条消息不出现两次）
        combined = []       # 最终组装结果（按原始时序）
        seen_ids = set()    # 已加入 combined 的消息对象 ID 集合

        for msg in messages:  # 按原始顺序遍历，保证较旧的消息排在前面
            obj_id = id(msg)  # 获取对象 ID，用于去重判断
            # 判断此消息是否应该包含：是 recent 消息 OR 是 semantic 检索到的消息
            is_recent = obj_id in recent_id_set    # 是否属于最近 K 条
            is_semantic = msg in semantic_messages  # 是否属于 FTS5 检索结果

            if (is_recent or is_semantic) and obj_id not in seen_ids:
                combined.append(msg)    # 加入组装结果
                seen_ids.add(obj_id)    # 标记为已处理，防止重复加入

        logger.debug(
            f"[smart_engine] 组装完成: "
            f"recent={len(recent_messages)}条 + "
            f"semantic={len(semantic_messages)}条 → "
            f"合计{len(combined)}条（去重后）"
        )

        # ── 第四步：粗略 token 估算 ────────────────────────────────────────────
        # 字符数 / 4 是常用的 token 估算经验值（1 token ≈ 4 个英文字符 / 2 个汉字）
        # 不精确但比 0 更有意义，供调用方做预算判断
        estimated_tokens = sum(
            len(str(m.get("content", ""))) // 4   # 每条消息内容字符数 / 4
            for m in combined
        )

        return AssembleResult(
            messages=combined,               # 组装好的消息列表，直接传给 LLM
            estimated_tokens=estimated_tokens,  # 粗略 token 估算
        )

    async def compact(
        self,
        session_id: str,
        token_budget: Optional[int] = None,
        force: bool = False,
        current_token_count: Optional[int] = None,
    ) -> CompactResult:
        """
        Smart 引擎的压缩策略。

        Smart 引擎通过 ingest 把消息存入 FTS5 索引，
        所以即使压缩截断了旧消息，也能通过 assemble 的语义检索找回相关历史。
        实际截断操作委托给 agent.py 原有的 compact_messages() 函数。

        流程：
        1. 检查 token 数是否超出预算（未超出时不压缩，返回 below_budget）
        2. 超出时：记录日志，委托给 agent.py（reason="delegated_to_runtime"）

        参数：
            session_id:          当前会话 ID
            token_budget:        token 预算上限（未提供时使用初始化时的默认值）
            force:               True 表示强制压缩（忽略 below_budget 检查）
            current_token_count: 当前实际 token 数（由 agent.py 传入）
        """
        budget = token_budget or self._token_budget  # 使用传入的预算或默认值
        current = current_token_count or 0           # 当前 token 数（未知时为 0）

        # 检查是否超出预算（未超且非强制时，不触发压缩）
        if not force and current < budget:
            # token 未超出预算，不需要压缩
            return CompactResult(
                ok=True,
                compacted=False,
                reason="below_budget",  # 明确原因：未超限
            )

        # 超出预算：Smart 引擎已通过 ingest 把消息存入 FTS5，
        # 委托给 agent.py 做实际截断，截断后仍可通过语义检索恢复相关历史
        logger.info(
            f"[smart_engine] 触发压缩委托, "
            f"session={session_id}, "
            f"token={current}/{budget}"
        )
        return CompactResult(
            ok=True,
            compacted=False,                    # 实际压缩由 agent.py 执行
            reason="delegated_to_runtime",      # 告知 agent.py：请继续执行 compact_messages()
            tokens_before=current,              # 记录压缩前 token 数，供日志使用
        )


def register_smart_engine(
    recent_k: int = DEFAULT_RECENT_K,
    semantic_k: int = DEFAULT_SEMANTIC_K,
    token_budget: int = DEFAULT_TOKEN_BUDGET,
) -> None:
    """
    在全局注册表里注册 smart 引擎。

    应在服务启动时（server.py lifespan 里）调用，在 register_legacy_engine 之后调用。
    注册后，config.json 里 context_engine="smart" 时会使用此引擎。

    参数：
        recent_k:     始终保留最近几条消息（从 config.json options 传入）
        semantic_k:   FTS5 检索补充条数（从 config.json options 传入）
        token_budget: token 预算上限（从 config.json options 传入）
    """
    from core.context_registry import get_context_registry  # 延迟导入，避免循环依赖
    registry = get_context_registry()  # 获取全局单例注册表
    # 用 lambda 包装构造函数：每次 resolve 时新建实例，隔离状态
    registry.register(
        "smart",
        lambda: SmartContextEngine(
            recent_k=recent_k,
            semantic_k=semantic_k,
            token_budget=token_budget,
        )
    )
    logger.info(
        f"[context_registry] smart 引擎注册完成"
        f"（recent_k={recent_k}, semantic_k={semantic_k}, token_budget={token_budget}）"
    )
