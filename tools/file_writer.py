"""
tools/file_writer.py — 文件写入工具
职责：向项目内的文件写入内容（覆盖写，不追加）
安全：使用 core.fs_safe 统一路径安全检查
异步（Upgrade 01）：使用 aiofiles 进行非阻塞文件写入
"""

import os        # 用于目录创建、路径操作等系统调用
import aiofiles  # 异步文件 IO 库：write 不阻塞 asyncio 事件循环
from core.fs_safe import safe_resolve_path  # 引用公共路径安全模块，复用安全检查逻辑


async def write_file_handler(args: dict, base_dir: str) -> str:
    """
    异步向文件写入内容（覆盖写，不追加）。

    为什么用 aiofiles？
    → 和 file_reader 同理，普通 open() 写入大文件时会阻塞事件循环。
      aiofiles 把写操作放到线程池，保持事件循环响应。

    参数（来自 LLM 的 args dict）：
        path:    要写入的文件路径（相对或绝对均可）
        content: 要写入的内容字符串

    返回：成功描述字符串，或以「错误：」开头的错误描述字符串
    """
    # 从 LLM 传来的 args 中取出 path 和 content 两个必要字段
    path = args.get("path", "")
    content = args.get("content", "")  # 允许写入空字符串（清空文件），所以不检查是否为空

    # path 是必须的，没有路径无法写入
    if not path:
        return "错误：缺少 path 参数"

    try:
        # 调用公共路径安全函数：解析路径 + 检查是否在 base_dir 内
        # 防止 LLM 写入 base_dir 之外的文件（如系统配置文件）
        resolved = safe_resolve_path(path, base_dir)
    except ValueError as e:
        # 路径越界，直接返回错误，不做任何写入操作
        return f"错误：{e}"

    # 取出目标文件所在的父目录路径
    # 例如：resolved = "/project/output/result.txt" → parent_dir = "/project/output"
    parent_dir = os.path.dirname(resolved)

    # 自动创建父目录（如果不存在）
    # exist_ok=True 表示目录已存在时不报错，等效于 mkdir -p
    os.makedirs(parent_dir, exist_ok=True)

    # 使用 aiofiles 异步覆盖写入文件，await 期间事件循环可以处理其他请求
    # 'w' 模式 = 覆盖写，不是追加
    async with aiofiles.open(resolved, "w", encoding="utf-8") as f:
        await f.write(content)

    # 返回成功信息，包含写入路径和字符数，方便 LLM 确认写入结果
    return f"成功：文件已写入 {resolved}（{len(content)} 字符）"
