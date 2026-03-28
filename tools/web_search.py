"""
tools/web_search.py — 网络搜索工具（Upgrade 17）

功能：调用 DuckDuckGo 搜索引擎，返回结构化搜索结果。
不需要 API Key，直接安装 duckduckgo_search 库即可使用。

降级策略：如果 duckduckgo_search 未安装，返回提示信息，不抛异常。
"""

import logging  # 标准库：日志记录，统一输出工具运行日志
from typing import Any  # 类型注解：Any 表示可以是任意类型

logger = logging.getLogger(__name__)  # 创建与当前模块同名的 logger

# ── 工具 Schema 定义 ──────────────────────────────────────────────────────────
# Schema 是工具的「接口文档」，ToolRegistry 注册时解析它，LLM 靠它知道怎么调用工具

WEB_SEARCH_SCHEMA = {
    "name": "web_search",  # 工具名：LLM 调用时使用的唯一标识符
    "description": (
        "网络搜索工具，通过 DuckDuckGo 搜索引擎获取实时搜索结果。"
        "适用场景：需要最新信息、查阅某个话题、找文档链接。"
        "返回结果包含标题、URL、摘要，建议用 web_fetch 获取感兴趣的 URL 全文。"
        "每次最多返回 10 条结果。"
    ),
    "parameters": {
        "type": "object",  # JSON Schema 规定：参数是一个对象
        "properties": {
            "query": {
                "type": "string",  # 搜索词是字符串类型
                "description": "搜索关键词，支持自然语言和技术术语",
            },
            "max_results": {
                "type": "integer",  # 返回条数是整数
                "description": "最多返回几条结果（默认 5，最大 10）",
                "default": 5,     # 默认值：5 条，兼顾速度和信息量
                "minimum": 1,     # 最少 1 条，避免无效调用
                "maximum": 10,    # 最多 10 条，防止结果过多撑爆 context
            },
        },
        "required": ["query"],  # query 是必填字段，max_results 是可选的
    },
}


# ── 工具函数实现 ───────────────────────────────────────────────────────────────

async def web_search(
    args: dict,                          # ToolRegistry 传入的参数字典（框架约定格式）
    base_dir: str = "",                  # ToolRegistry 框架注入的基础目录（本工具不使用）
    context: dict[str, Any] = None,      # Upgrade16 框架注入的会话上下文（本工具暂不使用）
) -> str:
    """
    执行 DuckDuckGo 搜索，返回格式化的搜索结果字符串。

    参数说明（从 args 字典中提取）：
        query:       搜索关键词
        max_results: 最多返回几条结果（默认 5，最大 10）

    返回格式：
      搜索「xxx」的结果（共 N 条）：

      [1] 标题：xxx
          URL：https://...
          摘要：...

      [2] ...
    """
    # 从 args 字典中提取 query 参数，去除首尾空白
    query: str = args.get("query", "").strip()
    # 从 args 字典中提取 max_results，默认 5
    max_results: int = args.get("max_results", 5)

    # query 为空：无法搜索，直接返回错误提示
    if not query:
        return "[web_search] 参数错误：query 不能为空"

    # 限制 max_results 不超过 10，防止结果过多撑爆 context；
    # 不小于 1，避免零条无意义调用
    max_results = min(max(1, int(max_results)), 10)

    try:
        # duckduckgo_search 在 v9+ 改名为 ddgs，兼容新旧两种包名
        # 优先尝试新包名（ddgs），失败才 fallback 到旧包名
        try:
            from ddgs import DDGS  # 新包名（ddgs >= 9.x，pip install ddgs）
        except ImportError:
            from duckduckgo_search import DDGS  # 旧包名（兼容旧版安装）
    except ImportError:
        logger.warning("[web_search] 搜索库未安装，请执行 pip install ddgs")
        return (
            "[web_search] 搜索功能暂不可用：缺少 ddgs 库。\n"
            "请在项目根目录执行：pip install ddgs\n"
            "安装后重启 Agent 即可使用。"
        )

    try:
        # DDGS().text() 执行文本搜索，max_results 控制返回条数
        # 用 list() 把生成器立即消费完，方便后续统计长度
        results = list(DDGS().text(query, max_results=max_results))
    except Exception as e:
        # 捕获网络超时、被封锁等异常，返回友好提示，不让工具调用链崩溃
        logger.error(f"[web_search] 搜索请求失败：{e}", exc_info=True)
        return f"[web_search] 搜索失败（网络异常）：{e}"

    if not results:
        # 搜索引擎返回了空结果，可能是关键词过于冷僻或网络问题
        return f"[web_search] 未找到与「{query}」相关的结果，请尝试换用其他关键词。"

    # 把搜索结果格式化成易读的字符串，供 LLM 理解；
    # 用列表收集各行，最后 join，性能优于多次字符串拼接
    lines = [f"搜索「{query}」的结果（共 {len(results)} 条）：\n"]
    for i, r in enumerate(results, start=1):
        title = r.get("title", "（无标题）")    # 结果标题（部分条目可能缺失）
        url = r.get("href", "（无 URL）")        # 结果 URL
        body = r.get("body", "（无摘要）")       # 摘要正文
        # 摘要太长截断 200 字符，避免单条结果撑爆 context
        if len(body) > 200:
            body = body[:200] + "..."
        lines.append(f"[{i}] 标题：{title}")   # 序号 + 标题
        lines.append(f"    URL：{url}")          # 缩进对齐，视觉上归属于同一条结果
        lines.append(f"    摘要：{body}")        # 摘要内容
        lines.append("")   # 结果之间空一行，方便 LLM 分段理解

    logger.info(f"[web_search] query={query!r}，返回 {len(results)} 条结果")
    return "\n".join(lines)  # 把所有行用换行符拼接，返回给 LLM


# ── 注册入口 ──────────────────────────────────────────────────────────────────
# server.py 通过 SKILL_HANDLERS 和 SKILL_TOOL_SCHEMAS 导入并注册工具；
# 保持与 send_card.py 等同款 Upgrade16 注册方式一致

SKILL_HANDLERS = {
    "web_search": web_search,  # 工具名 → handler 函数映射
}

SKILL_TOOL_SCHEMAS = [WEB_SEARCH_SCHEMA]  # Schema 列表，供 server.py 解析注册
