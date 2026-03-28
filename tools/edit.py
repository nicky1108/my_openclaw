"""
tools/edit.py — 精准字符串替换工具（Upgrade 17）

功能：在指定文件里，把某段精确的旧文本替换成新文本，不影响其他内容。
安全约束：old_str 必须在文件里唯一存在（只出现一次），否则报错。

为什么需要这个工具：
  file_writer 是整体覆写，LLM 要输出完整文件，成本高且容易出错。
  edit 只需说「把这段换成那段」，精确、省 token、不误伤其他内容。
"""

import logging   # 标准库：日志记录，统一输出工具运行日志
import pathlib   # 标准库：面向对象的文件路径操作，比 os.path 更简洁
from typing import Any  # 类型注解：Any 表示任意类型

logger = logging.getLogger(__name__)  # 创建与当前模块同名的 logger

# ── 工具 Schema 定义 ──────────────────────────────────────────────────────────

EDIT_SCHEMA = {
    "name": "edit",  # 工具名：LLM 调用时使用的唯一标识符
    "description": (
        "精准文件修改工具：把文件中某段精确的旧文本替换成新文本，不影响其他内容。"
        "比 write_file 更安全：不需要输出整个文件，只说「把这段换成那段」。"
        "注意：old_str 必须在文件中唯一存在（只出现一次），否则报错——"
        "如果出现多次，请提供更多上下文使其唯一。"
        "删除某段内容时，把 new_str 设为空字符串即可。"
    ),
    "parameters": {
        "type": "object",  # JSON Schema：参数是一个对象
        "properties": {
            "file_path": {
                "type": "string",  # 文件路径是字符串
                "description": "要修改的文件路径（相对项目根目录或绝对路径）",
            },
            "old_str": {
                "type": "string",  # 要替换的旧文本是字符串
                "description": "要替换的旧文本，必须与文件中的内容完全一致（包括空格和换行）",
            },
            "new_str": {
                "type": "string",  # 替换成的新文本是字符串
                "description": "替换成的新文本；传空字符串时表示删除 old_str",
            },
        },
        "required": ["file_path", "old_str", "new_str"],  # 三个参数都是必填
    },
}


# ── 工具函数实现 ───────────────────────────────────────────────────────────────

async def edit(
    args: dict,                          # ToolRegistry 传入的参数字典
    base_dir: str = "",                  # ToolRegistry 框架注入（本工具不使用路径安全边界）
    context: dict[str, Any] = None,      # Upgrade16 框架注入的会话上下文（本工具暂不使用）
) -> str:
    """
    在指定文件里，把 old_str 替换成 new_str。
    old_str 必须在文件里唯一存在（只出现一次）。
    """
    # 从 args 字典中提取三个必要参数
    file_path: str = args.get("file_path", "").strip()   # 目标文件路径
    old_str: str = args.get("old_str", "")               # 要替换的旧文本（不 strip，保留原始空白）
    new_str: str = args.get("new_str", "")               # 替换成的新文本（不 strip，保留原始空白）

    # 参数校验：file_path 不能为空
    if not file_path:
        return "[edit] 参数错误：file_path 不能为空"

    # 参数校验：old_str 为空没有意义（替换空字符串行为不确定，且结果无法预期）
    if not old_str:
        return "[edit] 参数错误：old_str 不能为空"

    # 把文件路径转成 pathlib.Path 对象，方便调用 exists/is_file/read_text 等方法
    path = pathlib.Path(file_path)

    # 检查文件是否存在：不存在时给出明确提示，让 LLM 能纠正路径
    if not path.exists():
        return f"[edit] 文件不存在：{file_path}"
    # 检查是否是文件（不是目录）
    if not path.is_file():
        return f"[edit] 路径不是文件：{file_path}"

    # 读取文件全部内容（UTF-8 编码，与项目其他工具保持一致）
    try:
        content = path.read_text(encoding="utf-8")
    except Exception as e:
        return f"[edit] 读取文件失败：{e}"

    # 计算 old_str 在文件中出现的次数（唯一性检查的核心）
    count = content.count(old_str)

    if count == 0:
        # old_str 不存在：可能是有多余空格、换行符，或路径错误
        return (
            f"[edit] 未找到要替换的内容。\n"
            f"old_str 在文件 {file_path} 中不存在，请检查：\n"
            f"1. 是否有多余空格或换行符\n"
            f"2. 是否是正确的文件\n"
            f"3. old_str 的前 50 个字符：{old_str[:50]!r}"
        )

    if count > 1:
        # old_str 出现多次：无法确定改哪一处，要求 LLM 提供更多上下文
        return (
            f"[edit] old_str 在文件中出现了 {count} 次，无法确定替换哪一处。\n"
            "请在 old_str 中加入更多上下文（如前后几行），使其在文件中唯一。"
        )

    # count == 1：唯一存在，执行精准替换
    # str.replace(old, new, 1)：只替换第一次出现（count 已确认是 1，效果与全局替换相同）
    new_content = content.replace(old_str, new_str, 1)

    # 写回文件（UTF-8 编码）
    try:
        path.write_text(new_content, encoding="utf-8")
    except Exception as e:
        return f"[edit] 写入文件失败：{e}"

    # 统计改动行数，供 LLM 确认改动规模
    old_line_count = content.count("\n") + 1    # 原文件行数（换行数 + 1）
    new_line_count = new_content.count("\n") + 1  # 新文件行数
    action = "删除" if not new_str else "替换"   # 根据 new_str 是否为空判断操作类型

    logger.info(
        f"[edit] {action}成功：{file_path}，"
        f"原 {old_line_count} 行 → 现 {new_line_count} 行"
    )
    return (
        f"[edit] {action}成功：{file_path}\n"
        f"原文件 {old_line_count} 行 → 修改后 {new_line_count} 行"
    )


# ── 注册入口 ──────────────────────────────────────────────────────────────────
# 与 send_card.py 保持相同的注册方式，server.py 统一用此格式导入

SKILL_HANDLERS = {
    "edit": edit,  # 工具名 → handler 函数映射
}

SKILL_TOOL_SCHEMAS = [EDIT_SCHEMA]  # Schema 列表，供 server.py 解析注册
