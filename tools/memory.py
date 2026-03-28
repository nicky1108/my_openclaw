"""
tools/memory.py — 记忆工具（memory_write / memory_search / memory_summary_update）

Upgrade04 修改：
- memory_search 的返回值新增了 "created"（写入日期）字段
- 工具的 input schema 和 handler 签名保持不变，对 Agent 和用户完全透明
- 内部调用 core/memory_store.py 的接口不变（两个函数名称和参数均未变）

Upgrade13 修改：
- 新增 memory_summary_update 工具：更新 memory/MEMORY.md 摘要层中指定段落的内容
"""

import pathlib                                             # 文件路径操作（MEMORY.md 读写）
from core.memory_store import memory_write, memory_search  # 存储层函数
import hashlib                                             # Upgrade 14：用于生成向量条目的唯一ID
import chromadb                                            # Upgrade 14：chromadb 向量搜索
from datetime import datetime                             # Upgrade 14：时间戳生成

# ── Upgrade 14：chromadb 向量搜索 ─────────────────────────────
_chroma_client = None      # chromadb 客户端（单例）
_chroma_collection = None  # chromadb collection（单例）
# ─────────────────────────────────────────────────────────────


# ── Upgrade 14：chromadb 初始化函数 ─────────────────────────────

def get_chroma_collection():
    """获取（或初始化）chromadb collection，单例模式，线程安全。"""
    global _chroma_client, _chroma_collection
    if _chroma_collection is not None:
        return _chroma_collection

    # 持久化路径：memory/.chroma/（和日期文件同目录）
    chroma_path = str(pathlib.Path("memory") / ".chroma")
    pathlib.Path(chroma_path).mkdir(parents=True, exist_ok=True)

    _chroma_client = chromadb.PersistentClient(path=chroma_path)

    # 使用余弦相似度，适合文本语义相似度计算
    # chromadb 默认 embedding：all-MiniLM-L6-v2（首次运行自动下载）
    _chroma_collection = _chroma_client.get_or_create_collection(
        name="memory",
        metadata={"hnsw:space": "cosine"}
    )
    return _chroma_collection

# ─────────────────────────────────────────────────────────────


# ── 工具 Schema（告诉 LLM 工具怎么用）─────────────────────────────────

MEMORY_WRITE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "memory_write",
        "description": (
            "把一条重要信息写入长期记忆。"
            "适用于用户告知的个人信息、偏好、重要事实、任务进展等值得跨会话记住的内容。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "记忆分类，只用以下几种：user_info（用户信息）、preference（偏好）、fact（事实）、task（任务/进展）",
                },
                "content": {
                    "type": "string",
                    "description": "记忆内容，一句话简洁描述，不超过 100 字",
                },
            },
            "required": ["category", "content"],
        },
    },
}

MEMORY_SEARCH_SCHEMA = {
    "type": "function",
    "function": {
        "name": "memory_search",
        "description": (
            "在长期记忆中搜索与关键词相关的信息。"
            "当用户询问「我之前说过…」「你还记得…」或需要历史背景时调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "搜索关键词，尽量具体（如人名、事件名、偏好描述）",
                },
            },
            "required": ["keyword"],
        },
    },
}

MEMORY_SUMMARY_UPDATE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "memory_summary_update",
        "description": (
            "更新长期记忆摘要（MEMORY.md）中指定段落的内容。"
            "用于记录用户身份、核心偏好、项目关键约定等「始终需要记住」的信息。"
            "与 memory_write（写日记）不同，这里的内容每次启动都会注入 System Prompt，无需搜索即可获取。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "description": "要更新的段落名称，如「用户信息」「核心偏好」「项目约定」",
                },
                "content": {
                    "type": "string",
                    "description": "该段落的新内容，会完全替换原有内容，请写完整",
                },
            },
            "required": ["section", "content"],
        },
    },
}


# ── 工具 Handler（实际执行逻辑）─────────────────────────────────────────

async def handle_memory_write(args: dict, base_dir: str = "") -> str:
    """
    memory_write 工具执行函数（Upgrade01 已改为 async def）。
    
    Upgrade 14：同时写入 FTS5 和 chromadb 向量库
    
    参数：
        args: LLM 传来的参数字典，包含 category 和 content
        base_dir: 工具注册时指定的 base_dir（memory 工具不使用，保持接口统一）

    返回：
        执行结果字符串，直接作为工具结果返回给 LLM
    """
    category = args.get("category", "fact")           # 从 LLM 参数中取分类
    content  = args.get("content", "").strip()        # 从 LLM 参数中取内容，去首尾空白

    if not content:
        return "错误：content 不能为空"  # 空内容不写入，返回错误提示给 LLM

    success = memory_write(category, content)  # 调用存储层写入记忆

    if success:
        # ── Upgrade 14：同步写入 chromadb 向量库 ─────────────────────
        try:
            collection = get_chroma_collection()

            # 生成唯一 ID：时间戳 + content MD5 前 8 位
            content_hash = hashlib.md5(content.encode()).hexdigest()[:8]
            entry_id = f"{datetime.now().strftime('%Y%m%d%H%M%S%f')}_{content_hash}"

            collection.add(
                ids=[entry_id],
                documents=[content],      # chromadb 自动生成 embedding
                metadatas=[{
                    "category": category,   # 记忆分类
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "timestamp": datetime.now().strftime("%H:%M")
                }]
            )
        except Exception as e:
            # 向量写入失败不影响主流程，只记录日志
            print(f"[memory] chromadb 写入失败（不影响 FTS5）：{e}")
        # ─────────────────────────────────────────────────────────────
        
        return f"记忆已写入：[{category}] {content}"  # 成功提示，让 LLM 知道写入完成
    else:
        return "记忆写入失败，请稍后重试"


async def handle_memory_search(args: dict, base_dir: str = "") -> str:
    """
    memory_search 工具执行函数（Upgrade01 已改为 async def）。
    
    Upgrade 14：双路记忆搜索：FTS5 关键词 + chromadb 向量语义，结果合并去重

    参数：
        args: LLM 传来的参数字典，包含 keyword
        base_dir: 工具注册时指定的 base_dir（memory 工具不使用，保持接口统一）

    返回：
        执行结果字符串，包含所有匹配记忆的格式化列表
        无结果时返回「未找到相关记忆」提示，让 LLM 知道没有历史背景
    """
    keyword = args.get("keyword", "").strip()  # 从 LLM 参数中取关键词

    if not keyword:
        return "错误：keyword 不能为空"

    limit = 5  # 默认返回 5 条
    
    results = []
    seen_contents = set()   # 用于去重

    # ── 路径 A：FTS5 关键词搜索（现有逻辑保持不变）────────────────
    fts_results = memory_search(keyword, top_k=limit)   # 调用现有 FTS5 搜索函数
    for r in fts_results:
        content = r.get("content", "")
        if content and content not in seen_contents:
            results.append({
                "content": content,
                "category": r.get("category", ""),
                "date": r.get("created", ""),
                "source": "fts5",
                "score": None
            })
            seen_contents.add(content)
    # ─────────────────────────────────────────────────────────────

    # ── 路径 B：chromadb 向量语义搜索（新增）─────────────────────
    try:
        collection = get_chroma_collection()
        total_count = collection.count()

        if total_count > 0:
            # n_results 不能超过 collection 里的总条目数
            n = min(limit, total_count)
            chroma_result = collection.query(
                query_texts=[keyword],
                n_results=n,
                include=["documents", "metadatas", "distances"]
            )

            docs = chroma_result.get("documents", [[]])[0]
            metas = chroma_result.get("metadatas", [[]])[0]
            distances = chroma_result.get("distances", [[]])[0]

            for doc, meta, dist in zip(docs, metas, distances):
                if doc and doc not in seen_contents:
                    # 距离转相似度分数（余弦距离：0=完全相同，2=完全相反）
                    score = round(max(0.0, 1.0 - dist), 3)
                    results.append({
                        "content": doc,
                        "category": meta.get("category", ""),
                        "date": meta.get("date", ""),
                        "source": "vector",
                        "score": score
                    })
                    seen_contents.add(doc)

    except Exception as e:
        # 向量搜索失败不影响 FTS5 结果，只记录日志
        print(f"[memory] chromadb 搜索失败（已降级为纯 FTS5）：{e}")
    # ─────────────────────────────────────────────────────────────

    # ── 合并，取 Top-N ────────────────────────────────────────────
    # 按相关性排序：FTS5 结果优先，然后是向量搜索结果
    # （可以根据需要调整排序逻辑）
    results = results[:limit]

    if not results:
        return f"未找到与「{keyword}」相关的记忆。"  # 明确告知 LLM 没有历史记录

    # 格式化返回：每条记忆一行，格式 [分类] 内容（附写入日期和来源标记）
    lines = [f"找到 {len(results)} 条相关记忆：\n"]
    for i, r in enumerate(results, 1):
        category = r.get("category", "")
        content = r.get("content", "")
        date = r.get("date", "")
        source_tag = "（语义）" if r.get("source") == "vector" else ""
        score_info = f" (相似度: {r['score']})" if r.get("score") is not None else ""
        lines.append(f"{i}. [{category}]{source_tag}{score_info} {content}")
        if date:
            lines.append(f"   日期：{date}")

    return "\n".join(lines)


async def handle_memory_summary_update(args: dict, base_dir: str = "") -> str:
    """
    更新 memory/MEMORY.md 摘要层中指定段落的内容。

    参数：
        args: LLM 传来的参数字典，包含 section 和 content
            section: str — 段落名称（如「用户信息」「核心偏好」「项目约定」）
            content: str — 新的段落内容，会完全替换该段落原有内容
        base_dir: 工具注册时指定的 base_dir（memory 工具不使用，保持接口统一）

    返回：
        执行结果字符串，直接作为工具结果返回给 LLM
    """
    section = args.get("section", "").strip()
    content = args.get("content", "").strip()

    if not section:
        return "参数错误：section 不能为空（示例：「用户信息」「核心偏好」「项目约定」）"
    if not content:
        return "参数错误：content 不能为空"

    # 定位 MEMORY.md 文件（与 memory_write 写入的日期文件在同一 memory/ 目录下）
    memory_md_path = pathlib.Path("memory") / "MEMORY.md"

    # 如果 MEMORY.md 不存在，自动创建空模板
    if not memory_md_path.exists():
        memory_md_path.parent.mkdir(parents=True, exist_ok=True)
        memory_md_path.write_text(
            "# 长期记忆摘要\n\n"
            "> 由 LLM 调用 memory_summary_update 工具维护。\n\n",
            encoding="utf-8",
        )

    raw = memory_md_path.read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)

    # 找到 ## {section} 标题行
    target_heading = f"## {section}"
    start_idx = None
    for i, line in enumerate(lines):
        if line.strip() == target_heading:
            start_idx = i
            break

    if start_idx is None:
        # 段落不存在，追加新段落到文件末尾
        new_section = f"\n## {section}\n{content}\n"
        with open(memory_md_path, "a", encoding="utf-8") as f:
            f.write(new_section)
        return f"已在 MEMORY.md 新增段落「{section}」"

    # 找到下一个 ## 标题行（即本段落的结束位置）
    end_idx = len(lines)
    for i in range(start_idx + 1, len(lines)):
        if lines[i].startswith("## "):
            end_idx = i
            break

    # 替换 start_idx+1 到 end_idx 之间的内容
    new_lines = (
        lines[:start_idx + 1]       # 保留 ## {section} 标题行
        + [content + "\n"]          # 新内容
        + ["\n"]                     # 空行间隔
        + lines[end_idx:]           # 后续段落
    )
    memory_md_path.write_text("".join(new_lines), encoding="utf-8")
    return f"已更新 MEMORY.md 段落「{section}」"


# ── 工具注册信息（供 ToolRegistry 使用）────────────────────────────────

SKILL_TOOL_SCHEMAS = [MEMORY_WRITE_SCHEMA, MEMORY_SEARCH_SCHEMA, MEMORY_SUMMARY_UPDATE_SCHEMA]

SKILL_HANDLERS = {
    "memory_write":          handle_memory_write,
    "memory_search":         handle_memory_search,
    "memory_summary_update": handle_memory_summary_update,
}
