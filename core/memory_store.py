"""
core/memory_store.py — 跨会话记忆存储（Upgrade04 升级版）

Upgrade04 相对 Step09 的三大变化：
1. 存储格式：单一 JSON 文件 → memory/YYYY-MM-DD.md（Markdown 按日期分文件，人工可读）
2. 检索方式：字符串包含 → FTS5 全文索引（SQLite 内置，无需安装额外依赖）
3. 新增 memory_flush()：接收对话历史，返回总结好的记忆条目列表（供自动 flush 使用）

Step 68 新增：
4. MMR 重排序：平衡相关性和多样性，去除重复召回
5. 时间衰减：新的记忆权重更高，半衰期可配置
6. 增强召回流程：FTS5 × 3 → 时间衰减 → MMR → Top-K

对工具层（tools/memory.py）的影响：
- memory_write(category, content) 接口不变
- memory_search(keyword) 接口不变，内部改为 FTS5 查询
- 新增 memory_flush_recent(messages, llm_client)（由 gateway 调用，工具层不暴露）

文件布局：
    memory/
    ├── YYYY-MM-DD.md      ← 每天的记忆（可能有多个日期文件）
    └── .memory_index.db   ← FTS5 全文检索索引（自动维护，勿手动编辑）
"""

import json              # 标准库：JSON 解析（用于 flush 返回值解析）
import sqlite3           # 标准库：SQLite 数据库（内置 FTS5 支持）
import datetime          # 标准库：获取今天日期，生成文件名
from pathlib import Path # 标准库：面向对象的路径操作

# Step 68 新增：导入 MMR 和时间衰减模块
from memory.mmr import MemoryItem, mmr_rerank
from memory.temporal_decay import apply_decay

# 记忆存储目录：memory/ 放在项目根目录，人工可以直接打开查看
MEMORY_DIR = Path("memory")

# FTS5 索引数据库文件路径（隐藏文件，不应手动编辑）
DB_PATH = MEMORY_DIR / ".memory_index.db"


# ── 内部辅助函数 ────────────────────────────────────────────────────────

def _ensure_dir() -> None:
    """
    确保 memory/ 目录存在，不存在时自动创建。
    为什么每次读写都调用？→ 目录可能被用户误删，自愈机制防止崩溃
    """
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)  # parents=True：连同父目录一起建；exist_ok=True：已存在不报错


def _today_file() -> Path:
    """
    返回今天的记忆文件路径（memory/YYYY-MM-DD.md）。
    每天产生一个文件，人工可按日期查阅，与 OpenClaw 官方格式对齐。
    """
    today = datetime.date.today().isoformat()  # 格式：'2026-03-27'
    return MEMORY_DIR / f"{today}.md"


def _get_db() -> sqlite3.Connection:
    """
    打开（或创建）FTS5 索引数据库，确保 fts_memories 虚表存在。

    为什么每次调用都 connect？→ SQLite 连接轻量级，每次调用新建连接更简单；
    生产级别会用连接池，但对 Agent 场景的访问频率，新建连接开销可以忽略。

    FTS5 虚表结构：
    - rowid：SQLite 自动分配的唯一行 ID（FTS5 必须有 rowid）
    - category：记忆分类（如 user_info / preference / fact）
    - content：记忆正文内容
    - created：创建日期字符串（YYYY-MM-DD），方便按日期过滤
    """
    conn = sqlite3.connect(str(DB_PATH))  # 连接数据库，文件不存在时自动创建
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS fts_memories
        USING fts5(
            category,       -- 记忆分类
            content,        -- 记忆内容正文（FTS5 对这个字段建全文索引）
            created,        -- 创建日期，字符串格式 YYYY-MM-DD
            tokenize='unicode61'  -- unicode61 分词器：支持中英文混合分词
        )
    """)
    conn.commit()
    return conn


def _fts_index_add(category: str, content: str) -> None:
    """
    把一条新记忆写入 FTS5 索引。
    每次 memory_write() 调用后同步调用，保持文件和索引一致。

    参数：
        category: 记忆分类（如 'user_info'、'preference'、'fact'）
        content:  记忆正文
    """
    _ensure_dir()  # 目录存在才能建数据库文件
    today = datetime.date.today().isoformat()  # 记录写入日期，方便按日期检索

    conn = _get_db()
    conn.execute(
        "INSERT INTO fts_memories(category, content, created) VALUES (?, ?, ?)",
        (category, content, today)  # 参数化查询，防止 SQL 注入
    )
    conn.commit()
    conn.close()  # 用完关闭，释放文件锁


def _fts_search(keyword: str, top_k: int = 5) -> list[dict]:
    """
    用 FTS5 全文检索搜索相关记忆，按 BM25 相关性排序。

    参数：
        keyword: 搜索关键词（支持中英文混合）
        top_k:   最多返回条数，默认 5 条

    返回：
        list of dict，每项含 {"id": ..., "category": ..., "content": ..., "created": ..., "rank": ...}
        按 BM25 相关性降序排列（rank 值越小（越负）表示越相关）

    当 FTS5 无结果时返回空列表，调用方需 fallback 到字符串包含搜索。

    BM25 相关性：
    - SQLite FTS5 内置 bm25() 函数，返回值越小（越负）表示越相关
    - ORDER BY bm25() ASC 即按相关性从高到低排
    
    Step 68 修改：
    - 返回值增加 id（rowid）和 rank（BM25 分数）
    - 用于后续 MMR 和时间衰减处理
    """
    if not DB_PATH.exists():
        return []  # 索引文件不存在（首次运行，还没写过记忆），直接返回空

    conn = _get_db()
    try:
        # MATCH 是 FTS5 的全文搜索语法；bm25() 计算相关性分数
        # Step 68: 同时返回 rowid 作为记忆 ID
        cursor = conn.execute(
            """
            SELECT rowid, category, content, created, bm25(fts_memories) as rank
            FROM fts_memories
            WHERE fts_memories MATCH ?
            ORDER BY bm25(fts_memories) ASC
            LIMIT ?
            """,
            (keyword, top_k)  # 参数化传入，防止注入
        )
        rows = cursor.fetchall()
    except sqlite3.OperationalError:
        # MATCH 表达式有时对特殊字符（如引号）报错，捕获后返回空，调用方 fallback
        rows = []
    finally:
        conn.close()

    # 转换为字典列表，包含 id 和 rank
    return [
        {
            "id": row[0],           # rowid，记忆唯一标识
            "category": row[1],      # 记忆分类
            "content": row[2],       # 记忆内容
            "created": row[3],       # 创建日期
            "rank": row[4],          # BM25 分数（越小越相关）
        }
        for row in rows
    ]


def _fallback_search(keyword: str, top_k: int = 5) -> list[dict]:
    """
    字符串包含 fallback 搜索：当 FTS5 无结果时使用。
    遍历所有 Markdown 文件，按行解析，查找包含关键词的条目。

    解析格式（与 memory_write 写入格式一致）：
        ## HH:MM [category] content

    为什么保留 fallback？
    → FTS5 对某些特殊字符（如 *、?、"）会报语法错误
    → fallback 确保搜索永远有兜底，不会因索引问题返回错误
    """
    if not MEMORY_DIR.exists():
        return []  # 目录不存在，没有任何记忆

    results = []
    keyword_lower = keyword.lower()  # 小写化，实现大小写不敏感搜索

    for md_file in sorted(MEMORY_DIR.glob("*.md"), reverse=True):
        # Upgrade16 修复：跳过 MEMORY.md（摘要文件，不是日记记忆文件）
        # MEMORY.md 的 "## 用户信息" 等标题行会被误解析为记忆条目
        if md_file.name == "MEMORY.md":
            continue
        # reverse=True：从最新日期的文件开始搜索，最相关的（最近的）优先
        for line in md_file.read_text(encoding="utf-8").splitlines():
            if not line.startswith("## "):
                continue  # 只处理以 "## " 开头的行（记忆条目行）
            if keyword_lower in line.lower():  # 大小写不敏感包含检查
                # 解析行格式：## HH:MM [category] content
                # 去掉 "## " 前缀后剩余部分
                rest = line[3:].strip()  # "HH:MM [category] content"
                # 找到 "[" 和 "]" 提取 category
                cat_start = rest.find("[")
                cat_end = rest.find("]")
                if cat_start != -1 and cat_end != -1:
                    category = rest[cat_start+1:cat_end]  # 提取 category
                    content = rest[cat_end+2:].strip()    # "]" 后面的内容
                else:
                    category = "unknown"
                    content = rest
                results.append({"category": category, "content": content, "created": md_file.stem})
                if len(results) >= top_k:
                    return results  # 已够 top_k 条，提前退出，避免扫描太多文件

    return results


# ── 公开接口（与 Step09 相同，工具层无需修改） ──────────────────────────

def memory_write(category: str, content: str) -> bool:
    """
    把一条记忆写入今天的 Markdown 文件，并同步更新 FTS5 索引。

    参数：
        category: 记忆分类（如 'user_info'、'preference'、'fact'、'task'）
        content:  记忆正文（一句话描述）

    返回：
        True → 写入成功

    写入格式（Markdown）：
        ## HH:MM [category] content

    示例行：
        ## 14:23 [user_info] 用户叫 Haixu，喜欢 Python

    为什么用 "## HH:MM" 格式？
    → 在 Markdown 里渲染为二级标题，带时间戳方便追溯
    → _fallback_search 按行解析时以 "## " 开头作为判断依据
    """
    _ensure_dir()  # 确保目录存在

    # 生成带时间戳的记忆行
    now_time = datetime.datetime.now().strftime("%H:%M")  # 只取时分，不要秒，保持简洁
    line = f"## {now_time} [{category}] {content}\n"

    # 追加写入今天的 Markdown 文件（不覆盖，只追加）
    with open(_today_file(), mode="a", encoding="utf-8") as f:
        f.write(line)

    # 同步更新 FTS5 索引，保持文件和索引一致
    _fts_index_add(category, content)

    return True


def memory_search(keyword: str, top_k: int = 5, config: dict = None) -> list[dict]:
    """
    搜索与关键词相关的记忆条目。
    
    Step 68 增强：FTS5 召回 → 时间衰减 → MMR 重排序
    
    召回流程：
    1. FTS5 召回 limit × 3 条候选（扩大召回范围）
    2. 时间衰减：新的记忆权重更高（半衰期可配置）
    3. MMR 重排序：去除重复内容，确保多样性
    4. 返回 top_k 条最相关且多样的记忆

    参数：
        keyword: 搜索关键词
        top_k:   最多返回条数，默认 5
        config:  配置字典（可选），支持以下配置项：
            - memory.mmr_enabled: 是否启用 MMR（默认 True）
            - memory.mmr_lambda: MMR 相关性权重（默认 0.5）
            - memory.temporal_decay_enabled: 是否启用时间衰减（默认 True）
            - memory.temporal_decay_half_life_days: 半衰期天数（默认 30）

    返回：
        list of dict，每项含 {"category": ..., "content": ..., "created": ...}
        按增强后的相关性排序

    接口与 Step09 完全一致，tools/memory.py 无需修改。
    """
    # Step 68：从配置中读取排序参数
    if config is None:
        config = {}
    
    memory_cfg = config.get("memory", {})
    
    # MMR 配置
    mmr_enabled = memory_cfg.get("mmr_enabled", True)      # 是否启用 MMR
    mmr_lambda = memory_cfg.get("mmr_lambda", 0.5)         # 相关性权重
    
    # 时间衰减配置
    decay_enabled = memory_cfg.get("temporal_decay_enabled", True)  # 是否启用衰减
    half_life_days = memory_cfg.get("temporal_decay_half_life_days", 30.0)  # 半衰期

    # 步骤 1：FTS5 召回 limit × 3 条候选（扩大召回范围，为 MMR 提供足够候选）
    # 为什么是 × 3？→ MMR 需要足够的候选来筛选多样性
    candidate_limit = top_k * 3
    raw_results = _fts_search(keyword, candidate_limit)

    if not raw_results:
        # FTS5 无结果（或索引不存在），fallback 到字符串包含
        raw_results = _fallback_search(keyword, candidate_limit)
        
        if not raw_results:
            return []  # 完全没有结果，直接返回空

    # 步骤 2：转换为 MemoryItem 格式
    # FTS5 BM25 分数是负数（越小越相关），需要归一化到 [0, 1]
    
    # 提取所有分数（取绝对值，因为 BM25 返回负数）
    scores = [abs(row.get("rank", 1.0)) for row in raw_results]
    max_score = max(scores) if scores else 1.0
    
    # 创建 MemoryItem 列表
    candidates = [
        MemoryItem(
            content=row["content"],
            score=abs(row.get("rank", 1.0)) / max_score,  # 归一化到 [0, 1]
            created_at=row.get("created", ""),              # 用于时间衰减
            category=row.get("category", ""),
            memory_id=row.get("id"),
        )
        for row in raw_results
    ]

    # 步骤 3：时间衰减（新记忆权重更高）
    if decay_enabled:
        candidates = apply_decay(candidates, half_life_days=half_life_days)

    # 步骤 4：MMR 重排序（去除重复，确保多样性）
    if mmr_enabled:
        candidates = mmr_rerank(candidates, k=top_k, lambda_=mmr_lambda)
    else:
        # 仅按衰减后的分数排序
        candidates = sorted(candidates, key=lambda x: x.score, reverse=True)[:top_k]

    # 步骤 5：转换回字典格式（与原有格式兼容）
    return [
        {
            "content": c.content,
            "created": c.created_at,      # 注意：字段名保持兼容
            "category": c.category,
            "id": c.memory_id,
        }
        for c in candidates
    ]


def memory_load_recent(limit: int = 10) -> list[dict]:
    """
    加载最近写入的记忆条目（按日期倒序，每天文件从末尾读）。
    SessionManager 创建新 Session 时调用，注入 System Prompt 背景知识。

    Upgrade04 说明：
    - 这个函数仍然保留（创建新 Session 时仍需基础的记忆注入）
    - 但 Upgrade04 的第三步会把「注入策略」改为相关性筛选
    - 届时 create_session 会传入上下文关键词，用 memory_search 替代 memory_load_recent
    - 现阶段：新 Session 创建时还没有用户消息，只能用最近 N 条作为初始背景

    参数：
        limit: 最多返回条数，默认 10

    返回：
        list of dict，最新的记忆在列表末尾（按时间升序）
    """
    if not MEMORY_DIR.exists():
        return []  # 目录不存在，没有任何记忆

    results = []

    # 按日期倒序遍历所有 Markdown 文件（最新的文件先处理）
    for md_file in sorted(MEMORY_DIR.glob("*.md"), reverse=True):
        # Upgrade16 修复：跳过 MEMORY.md（摘要文件，不是日记记忆文件）
        # MEMORY.md 的 "## 用户信息" 等标题行会被误解析为 [unknown] 垃圾记忆
        if md_file.name == "MEMORY.md":
            continue
        lines = md_file.read_text(encoding="utf-8").splitlines()
        # 只取以 "## " 开头的行（记忆条目行，跳过空行和其他 Markdown 内容）
        entries = [line for line in lines if line.startswith("## ")]
        # 从文件末尾往前读（文件内最新的记忆在最后）
        for entry in reversed(entries):
            rest = entry[3:].strip()  # 去掉 "## " 前缀
            cat_start = rest.find("[")
            cat_end = rest.find("]")
            if cat_start != -1 and cat_end != -1:
                category = rest[cat_start+1:cat_end]
                content = rest[cat_end+2:].strip()
            else:
                category = "unknown"
                content = rest
            results.append({"category": category, "content": content})
            if len(results) >= limit:
                return list(reversed(results))  # 反转：最旧的在前，符合时间顺序

    return list(reversed(results))


async def memory_flush_recent(messages: list[dict], llm_client) -> list[dict]:
    """
    自动 flush：用完整对话历史让 LLM 总结，生成记忆条目并写入磁盘。

    参数：
        messages:   当前 Session 的完整消息历史（来自 session.get_messages()）
        llm_client: LLMClient 实例（用于发一次单独的总结请求）

    返回：
        list[dict]，成功写入的记忆条目列表（每项含 category 和 content）
        解析失败或 LLM 无输出时返回空列表

    调用时机（由 gateway.py 在每轮完成后检查 token 数决定）：
        if total_tokens >= FLUSH_THRESHOLD:
            await memory_flush_recent(session.get_messages(), llm_client)

    为什么要独立 LLM 请求？
    → 主对话的 System Prompt 定义了 Agent 的角色和工具，让它在对话中途「转换角色整理记忆」会干扰上下文
    → 独立请求有专用 System Prompt："请将对话总结为若干条记忆条目，以 JSON 数组返回"，角色明确
    → 输出格式固定，解析可靠

    LLM 输出要求：
    [
      {"category": "user_info", "content": "用户叫 Haixu"},
      {"category": "preference", "content": "用户喜欢 Python"}
    ]
    """
    # 把对话历史格式化为易读的文本，方便 LLM 理解
    conversation_text = "\n".join(
        f"[{msg['role']}]: {msg.get('content', '')}"
        for msg in messages
        if msg.get("content")  # 跳过 content 为空的消息（如纯 tool_calls 的 assistant 消息）
    )

    # 专用的记忆整理 System Prompt（与主对话的 System Prompt 完全不同）
    flush_system_prompt = (
        "你是一个记忆整理助手。请分析下面的对话，提取值得长期记住的信息，"
        "以 JSON 数组格式返回，每条格式为：\n"
        '{"category": "分类名", "content": "一句话描述"}\n\n'
        "分类名只使用以下几种：user_info（用户信息）、preference（偏好）、"
        "fact（事实）、task（任务/进展）\n\n"
        "只返回 JSON 数组，不要其他内容。对话不值得记忆时返回空数组 []。"
    )

    # 构建发给 LLM 的消息（独立上下文，不使用主对话历史）
    flush_messages = [
        {"role": "system", "content": flush_system_prompt},
        {"role": "user",   "content": f"请整理以下对话中值得记忆的内容：\n\n{conversation_text}"},
    ]

    try:
        # 调用 LLM 做一次同步总结（不需要流式，等待完整返回）
        response = await llm_client.chat(flush_messages)
        response_text = response.get("content", "").strip()

        if not response_text:
            return []  # LLM 无输出，跳过

        # 解析 JSON 数组（LLM 有时会在 JSON 前后加 ```json``` 代码块，需要去掉）
        if "```" in response_text:
            # 提取 ``` 代码块里的内容
            start = response_text.find("[")
            end = response_text.rfind("]") + 1
            if start != -1 and end > start:
                response_text = response_text[start:end]

        entries = json.loads(response_text)  # 解析为 Python list

        if not isinstance(entries, list):
            return []  # 格式不对，跳过

        # 逐条写入记忆（和 memory_write 流程完全相同，同步更新 FTS5）
        written = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            category = entry.get("category", "fact")
            content = entry.get("content", "").strip()
            if content:
                memory_write(category, content)
                written.append({"category": category, "content": content})

        print(f"[MemoryStore] 自动 flush 完成，写入 {len(written)} 条记忆")
        return written

    except (json.JSONDecodeError, Exception) as e:
        # json.JSONDecodeError：LLM 输出格式不对，无法解析
        # Exception：LLM 请求失败等其他异常
        # 两种情况都安静失败，不影响主对话
        print(f"[MemoryStore] flush 解析失败，跳过: {e}")
        return []
