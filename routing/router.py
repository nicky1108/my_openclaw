# routing/router.py
# 多 Agent 路由：根据消息内容自动分发到最合适的 Agent
# Step 72 新增：支持两种路由策略——关键词计分（KeywordRouter）和 LLM 意图分类（LLMRouter）
#
# 路由优先级（KeywordRouter）：
#   1. @agent-id  — 用户明确指定，最高优先级，直接路由
#   2. 关键词计分 — 统计每个 Agent 匹配的关键词数量，选最多的
#   3. default    — 无匹配时回退到默认 Agent
#
# 设计原则：
#   - KeywordRouter 无 LLM 调用，延迟 O(关键词数)，适合生产高频场景
#   - LLMRouter 消耗少量 token（haiku 最便宜），语义理解更准确，可选替代
#   - build_router() 工厂函数根据 config 自动选择策略，调用方无需关心实现细节

import logging                                       # 标准日志模块，记录路由决策
from typing import Optional                          # 类型注解

logger = logging.getLogger(__name__)                 # 本模块专属 logger


class KeywordRouter:
    """
    关键词匹配路由器（零 LLM 调用，纯文本匹配）。
    
    适用场景：对延迟敏感、关键词边界清晰（如「代码/编程」→ code-agent）。
    
    匹配优先级：
      1. @agent-id 明确指定（如消息含 "@code-agent"）→ 直接路由，不计分
      2. 关键词计分 → 选匹配数量最多的 Agent
      3. 无匹配 → 回退到 default_agent
    """

    def __init__(self, agents_config: dict, default_agent: str = "default"):
        """
        初始化路由器。
        
        参数：
            agents_config:  routing.agents 配置块，格式见 config.json 说明
            default_agent:  无匹配时使用的 Agent ID，默认 "default"
        """
        self.agents = agents_config              # 保存完整 Agent 配置，供 route() 方法读取
        self.default_agent = default_agent       # 无匹配时的兜底 Agent

        # 预处理：把每个 Agent 的 keywords 全部转为小写
        # 在 __init__ 时一次性转换，避免每次 route() 调用时重复 lower()
        self._keyword_map: dict[str, list[str]] = {}
        for agent_id, cfg in agents_config.items():
            kws = cfg.get("keywords", [])                         # 读取关键词列表（可能为空）
            self._keyword_map[agent_id] = [k.lower() for k in kws]  # 统一小写，便于不区分大小写匹配

        logger.info(
            f"[Router] KeywordRouter 初始化：{len(agents_config)} 个 Agent "
            f"{list(agents_config.keys())}"
        )

    def route(self, message: str) -> str:
        """
        根据消息内容返回应处理此消息的 agent_id。
        
        参数：
            message: 用户原始消息文本
        
        返回：
            str — agent_id（保证是 agents_config 中存在的 key，或 default_agent）
        """
        message_lower = message.lower()  # 消息转小写，实现大小写无关匹配

        # ── 优先级 1：@agent-id 明确指定 ──────────────────────────────────────
        # 用户在消息中写 "@code-agent" 这类显式标记，优先级最高
        # 先检查所有 Agent，找到第一个被 @ 指定的
        for agent_id in self.agents:
            if f"@{agent_id.lower()}" in message_lower:  # 在消息中查找 @前缀 的 agent_id
                logger.info(f"[Router] @指定路由 → {agent_id}")
                return agent_id

        # ── 优先级 2：关键词计分 ──────────────────────────────────────────────
        # 统计每个 Agent 有多少个关键词命中，选分最高的
        scores: dict[str, int] = {}
        for agent_id, keywords in self._keyword_map.items():
            if not keywords:
                continue  # 该 Agent 没有配置关键词，跳过（避免无关键词的 Agent 抢占路由）
            # 统计命中数：遍历所有关键词，逐一检查是否出现在消息中
            count = sum(1 for kw in keywords if kw in message_lower)
            if count > 0:
                scores[agent_id] = count  # 只记录有命中的 Agent

        if scores:
            # 选命中数最多的 Agent（多个并列时选字典序第一个，行为确定性强）
            best_agent = max(scores, key=scores.__getitem__)
            logger.info(
                f"[Router] 关键词路由 → {best_agent}"
                f"（匹配 {scores[best_agent]} 个关键词）"
            )
            return best_agent

        # ── 优先级 3：回退到 default ──────────────────────────────────────────
        # 没有任何关键词命中，使用默认 Agent（通用助手）
        logger.debug(f"[Router] 无关键词命中，使用 default → {self.default_agent}")
        return self.default_agent


class LLMRouter:
    """
    LLM 意图分类路由器（消耗少量 token，语义理解更准确）。
    
    适用场景：关键词边界模糊、需要语义理解的场景。
    使用最廉价的模型（如 claude-3-haiku）做意图分类，token 消耗极低。
    
    作为 KeywordRouter 的可选替代，通过 config.routing.strategy="llm" 启用。
    """

    def __init__(self, agents_config: dict, llm_client, default_agent: str = "default"):
        """
        初始化 LLM 路由器。
        
        参数：
            agents_config:  routing.agents 配置块
            llm_client:     LLMClient 实例，用于调用轻量模型做分类
            default_agent:  分类失败时的兜底 Agent
        """
        self.agents = agents_config          # 保存 Agent 配置
        self.llm = llm_client                # LLM 客户端（仅调用廉价的分类模型）
        self.default_agent = default_agent   # 分类失败时的兜底

        logger.info(
            f"[Router] LLMRouter 初始化：{len(agents_config)} 个 Agent"
        )

    async def route(self, message: str) -> str:
        """
        用轻量模型做意图分类，返回最合适的 agent_id。
        
        若 LLM 调用失败（网络超时、API 错误等），自动降级到 default_agent，
        保证路由模块故障不影响消息处理。
        
        参数：
            message: 用户原始消息文本
        
        返回：
            str — agent_id
        """
        # 构建 Agent 列表文本，供 LLM 参考选择
        # 每行格式：- agent_id: 描述
        agent_list = "\n".join(
            f"- {aid}: {cfg.get('description', '通用助手')}"
            for aid, cfg in self.agents.items()
        )

        # 构建分类 prompt：要求 LLM 只输出 agent_id，不解释
        # 严格限制输出格式（"只输出 Agent ID（一个词）"）降低解析难度
        # 消息截断 [:200] 防止过长消息浪费 token（路由不需要理解完整内容）
        prompt = (
            f"根据用户消息，判断最适合处理的 Agent ID。\n"
            f"只输出 Agent ID（一个词），不要解释。\n\n"
            f"可用 Agents：\n{agent_list}\n\n"
            f"用户消息：{message[:200]}\n\n"
            f"Agent ID："
        )

        try:
            # 使用廉价的 haiku 模型做分类（最多 20 个 token 足够输出一个 agent_id）
            # max_tokens=20：严格限制输出长度，防止 LLM "多说"
            result = await self.llm.call_llm(
                messages=[{"role": "user", "content": prompt}],
                model="claude-3-haiku-20240307",  # 最廉价的 Anthropic 模型，适合路由分类
                max_tokens=20,                    # 只需要一个词，20 token 绰绰有余
            )

            agent_id = result.strip().lower()  # 去掉首尾空白，统一小写

            if agent_id in self.agents:
                # 返回值是有效的 agent_id
                logger.info(f"[LLMRouter] 意图分类 → {agent_id}")
                return agent_id

            # LLM 输出了无效的 agent_id（幻觉），记录警告后降级
            logger.warning(
                f"[LLMRouter] LLM 输出了无效的 agent_id: {repr(agent_id)}，降级到 default"
            )

        except Exception as e:
            # 网络超时、API 错误等，不应阻止消息处理
            logger.warning(f"[LLMRouter] 路由失败: {e}，降级到 default")

        return self.default_agent  # 兜底：返回默认 Agent


def build_router(config: dict, llm_client=None):
    """
    根据配置构建路由器实例（工厂函数）。
    
    路由逻辑：
      - routing.enabled=false → 返回 None（不启用路由）
      - strategy="llm" 且有 llm_client → 返回 LLMRouter
      - 其他情况 → 返回 KeywordRouter（默认且推荐）
    
    调用方（Gateway 初始化）只需调用此函数，
    无需关心路由器的具体实现类。
    
    参数：
        config:     完整的 config.json 配置字典
        llm_client: LLMClient 实例（LLMRouter 需要，KeywordRouter 不需要）
    
    返回：
        KeywordRouter 或 LLMRouter 实例；或 None（routing 未启用）
    """
    routing_cfg = config.get("routing", {})  # 读取 routing 配置块

    # routing.enabled=false 时返回 None，调用方无需路由处理
    if not routing_cfg.get("enabled", False):
        return None

    agents = routing_cfg.get("agents", {})                      # Agent 配置字典
    default = routing_cfg.get("default_agent", "default")       # 默认 Agent ID
    strategy = routing_cfg.get("strategy", "keyword")           # 路由策略（keyword/llm）

    # LLM 路由：需要显式配置 strategy="llm" 且传入了 llm_client
    if strategy == "llm" and llm_client is not None:
        return LLMRouter(agents, llm_client, default)

    # 默认使用 KeywordRouter（无 LLM 调用，延迟低，生产推荐）
    return KeywordRouter(agents, default)
