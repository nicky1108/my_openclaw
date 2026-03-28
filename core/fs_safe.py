"""
core/fs_safe.py — 路径安全工具
职责：将用户传入的路径解析为绝对路径，并检查是否在项目根目录内
原则：拒绝一切试图访问项目根目录之外的路径（路径穿越攻击防御）
"""

import os  # os 模块提供路径操作函数（isabs / join / realpath / commonpath 等）


def safe_resolve_path(user_path: str, base_dir: str) -> str:
    """
    将 user_path 解析为绝对路径，并验证其在 base_dir 之内。

    参数：
        user_path: 用户（或 LLM）传入的路径字符串，可以是相对路径或绝对路径
        base_dir:  允许访问的根目录（通常是项目工作区根目录）

    返回：
        解析后的绝对路径字符串（已通过安全检查）

    异常：
        ValueError: 如果路径穿越到 base_dir 之外，则抛出异常，工具调用会返回错误信息

    设计说明：
        使用 os.path.realpath 解析符号链接和 '../' 序列
        再用 os.path.commonpath 检查是否仍在 base_dir 内
        这是防御路径穿越的标准做法
    """
    # 如果是相对路径（不以 / 开头），以 base_dir 为起点拼接成绝对路径
    # 例如：「notes/todo.txt」→「/project/notes/todo.txt」
    if not os.path.isabs(user_path):
        user_path = os.path.join(base_dir, user_path)

    # realpath 展开所有 '../' 跳转和符号链接，得到不含 '..' 的真实路径
    # 例如：「/project/tools/../../../etc/passwd」→「/etc/passwd」（会被后面的检查拦截）
    resolved = os.path.realpath(user_path)

    # base_dir 自身也要 realpath，防止 base_dir 本身含有符号链接
    base_real = os.path.realpath(base_dir)

    # commonpath 返回两个路径的最长公共前缀
    # 如果 resolved 在 base_real 之内，公共前缀一定等于 base_real
    # 如果 resolved 跳出了 base_real，公共前缀会比 base_real 短
    try:
        common = os.path.commonpath([resolved, base_real])
    except ValueError:
        # Windows 上两个路径在不同驱动器时（如 C:\ 和 D:\）会抛 ValueError
        # 跨驱动器必然越界，直接拒绝
        raise ValueError(f"路径越界（跨驱动器）：{user_path}")

    # 公共前缀不等于 base_real，说明 resolved 已经跳到 base_dir 外面了
    if common != base_real:
        raise ValueError(
            f"路径越界：'{user_path}' 解析后为 '{resolved}'，"
            f"超出允许范围 '{base_real}'"
        )

    # 通过所有检查，返回安全的绝对路径
    return resolved
