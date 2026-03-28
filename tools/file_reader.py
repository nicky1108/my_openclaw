"""
tools/file_reader.py — 文件读取工具
职责：读取项目内的文件内容，返回字符串
安全：使用 core.fs_safe 统一路径安全检查
异步（Upgrade 01）：使用 aiofiles 进行非阻塞文件读取
"""

import os       # 用于文件存在性检查、大小检查等系统操作
import aiofiles  # 异步文件 IO 库：open/read 不阻塞 asyncio 事件循环
from core.fs_safe import safe_resolve_path  # 引用公共路径安全模块，不重复写路径检查逻辑

# 文件大小上限：超过此大小拒绝读取，防止把几十MB的大文件塞满 LLM 上下文窗口
MAX_FILE_SIZE_BYTES = 512 * 1024  # 512 KB（512 × 1024 字节）


async def read_file_handler(args: dict, base_dir: str) -> str:
    """
    异步读取文件内容并以字符串返回。

    为什么用 aiofiles？
    → 普通的 open() + f.read() 是同步阻塞调用，在 await 中执行会阻塞事件循环。
      aiofiles.open() 在底层把文件 IO 放到线程池，不阻塞事件循环。

    参数（来自 LLM 的 args dict）：
        path: 要读取的文件路径（相对或绝对均可）

    返回：文件内容字符串，或以「错误：」开头的错误描述字符串
    """
    # 从 LLM 传来的 args 中取出 path 字段，get() 的第二个参数是默认值
    path = args.get("path", "")

    # 如果 LLM 没传 path，提前返回错误，不做任何文件操作
    if not path:
        return "错误：缺少 path 参数"

    try:
        # 调用公共路径安全函数：解析路径 + 检查是否在 base_dir 内
        # 如果路径越界（如 ../../etc/passwd），这里会抛出 ValueError
        resolved = safe_resolve_path(path, base_dir)
    except ValueError as e:
        # 路径穿越攻击被拦截，返回错误描述，不执行任何后续文件操作
        return f"错误：{e}"

    # 检查文件是否存在于磁盘上
    if not os.path.exists(resolved):
        return f"错误：文件不存在：{resolved}"

    # 检查路径指向的是文件而非目录（不允许 cat 一个目录）
    if not os.path.isfile(resolved):
        return f"错误：路径指向的不是文件：{resolved}"

    # 获取文件字节大小，超出限制直接拒绝，避免 OOM 或 token 超限
    size = os.path.getsize(resolved)
    if size > MAX_FILE_SIZE_BYTES:
        return (
            f"错误：文件过大（{size // 1024} KB），"
            f"超过限制 {MAX_FILE_SIZE_BYTES // 1024} KB，拒绝读取"
        )

    # 使用 aiofiles 异步读取文件内容，await 期间事件循环可以处理其他请求
    # errors='replace' 表示遇到无法解码的字节时用 '?' 替代，而非报错崩溃
    async with aiofiles.open(resolved, "r", encoding="utf-8", errors="replace") as f:
        content = await f.read()

    # 返回完整文件内容字符串
    return content
