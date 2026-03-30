"""
core/session_store.py — Session 持久化存储层
职责：把 Session 数据序列化为 JSON 写入磁盘，从磁盘读取并反序列化恢复 Session
设计原则：纯 IO 层，不包含任何业务逻辑，只知道"读文件/写文件"
对比 memory_store.py：两者都是 JSON 持久化，memory_store 存记忆条目，session_store 存完整会话
"""

import json                   # 标准库：JSON 序列化和反序列化
import asyncio                # 标准库：提供 asyncio.to_thread，把同步 IO 放进线程池
from pathlib import Path      # 标准库：面向对象的路径操作

import aiofiles               # 异步文件读写库（Upgrade01 已安装）

# Session 文件存储目录：以 . 开头表示隐藏文件夹（类似 .git、.venv）
# 放在项目根目录，运行时自动创建，无需手动建目录
SESSIONS_DIR = Path(".openclaw-sessions")


async def _ensure_dir() -> None:
    """
    确保存储目录存在，不存在时自动创建。
    为什么每次读写都调用？→ 防止目录被手动删除后服务崩溃，实现自愈
    """
    # 直接同步创建目录（mkdir 非常快，不会阻塞事件循环）
    # 避免 asyncio.to_thread 在 uvloop executor shutdown 时出错
    try:
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass  # 目录已存在或其他错误，忽略


async def session_save(session_data: dict) -> None:
    """
    把一个 Session 的完整数据写入磁盘（Write-Through 策略）。

    参数：
        session_data: Session.to_full_dict() 的返回值，包含 session_id、messages 等全部字段

    写入路径：.openclaw-sessions/<session_id>.json
    每次调用都是覆盖写：最新状态替换旧状态，保证文件始终是最新版本
    """
    await _ensure_dir()  # 确保目录存在，自愈机制

    session_id = session_data["session_id"]           # 从数据中取 ID 构建文件名
    file_path = SESSIONS_DIR / f"{session_id}.json"   # 每个 Session 对应独立文件

    # 序列化为 JSON 字符串：ensure_ascii=False 保留中文原样，indent=2 方便人工查看
    content = json.dumps(session_data, ensure_ascii=False, indent=2)

    # 用 aiofiles 异步写入，await 期间事件循环可处理其他请求，不阻塞
    async with aiofiles.open(file_path, mode="w", encoding="utf-8") as f:
        await f.write(content)


async def session_load(session_id: str) -> dict | None:
    """
    从磁盘加载指定 session_id 的 Session 数据。

    参数：
        session_id: 要加载的会话 ID

    返回：
        dict  → 加载成功，包含完整 Session 数据
        None  → 文件不存在或内容损坏

    什么时候返回 None？
    - Session 文件被手动删除
    - 文件内容损坏（不合法 JSON）
    - 该 session_id 从未创建过（全新 Session）
    """
    file_path = SESSIONS_DIR / f"{session_id}.json"

    if not file_path.exists():
        return None  # 文件不存在，视为全新 Session

    try:
        async with aiofiles.open(file_path, mode="r", encoding="utf-8") as f:
            content = await f.read()
        return json.loads(content)  # 解析 JSON 为 Python dict
    except (json.JSONDecodeError, OSError):
        # json.JSONDecodeError：文件内容损坏，无法解析
        # OSError：文件读取失败（权限问题等）
        # 两种情况都返回 None，让调用方重建全新 Session
        return None


async def session_load_all() -> list[dict]:
    """
    从磁盘加载目录下所有 Session 文件，返回数据列表。
    服务启动时调用一次，一次性恢复所有历史 Session 到内存。

    返回：
        list[dict]，每项是一个 Session 的完整数据
        目录不存在或为空时返回空列表（首次启动的正常情况）
    """
    if not SESSIONS_DIR.exists():
        return []  # 目录不存在：首次启动，没有任何历史 Session

    results = []
    # glob("*.json") 匹配目录下所有 JSON 文件（即所有 Session 文件）
    for file_path in SESSIONS_DIR.glob("*.json"):
        try:
            async with aiofiles.open(file_path, mode="r", encoding="utf-8") as f:
                content = await f.read()
            data = json.loads(content)
            results.append(data)
        except (json.JSONDecodeError, OSError):
            # 某个文件损坏：跳过它，不影响其他 Session 的正常加载
            print(f"[SessionStore] 跳过损坏文件: {file_path.name}")
            continue

    print(f"[SessionStore] 从磁盘恢复 {len(results)} 个历史 Session")
    return results


async def session_delete(session_id: str) -> bool:
    """
    删除磁盘上指定 Session 的 JSON 文件（清理超时 Session 时调用）。

    参数：
        session_id: 要删除的会话 ID

    返回：
        True  → 删除成功
        False → 文件本不存在（无需处理，视为成功）
    """
    file_path = SESSIONS_DIR / f"{session_id}.json"
    if file_path.exists():
        # asyncio.to_thread：把同步的 Path.unlink 放进线程池，避免阻塞事件循环
        await asyncio.to_thread(file_path.unlink)
        return True
    return False