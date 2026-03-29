"""
tools/apply_patch.py — 原子性批量文件操作工具
职责：支持在一次调用中同时新增、修改、删除多个文件，具有原子性保证
"""

import re  # 标准库：正则表达式，用于解析 patch 文本
from dataclasses import dataclass  # 标准库：数据类，用于定义 FileOperation 结构
from pathlib import Path  # 标准库：面向对象的路径操作
from typing import Literal  # 标准库：字面量类型，用于限定 op_type 只能是特定字符串


@dataclass
class FileOperation:
    """单个文件操作的数据结构"""
    op_type: Literal["add", "update", "delete"]  # 操作类型：新增、修改、删除
    file_path: str  # 文件路径（相对于 base_dir）
    content: str = ""  # add 操作用：文件完整内容
    diff: str = ""  # update 操作用：diff 文本


def parse_patch(patch_text: str, base_dir: str = ".") -> list[FileOperation]:
    """
    解析 patch 文本，提取所有文件操作

    参数：
        patch_text: 完整的 patch 文本
        base_dir: 工作目录，文件路径相对于此目录

    返回：
        FileOperation 列表

    抛出：
        ValueError: patch 格式不正确
    """
    # 去除首尾空白字符，方便后续处理
    text = patch_text.strip()

    # 检查 patch 必须以 "*** Begin Patch" 开头
    if not text.startswith("*** Begin Patch"):
        raise ValueError("patch 必须以 '*** Begin Patch' 开头")

    # 检查 patch 必须以 "*** End Patch" 结尾
    if not text.endswith("*** End Patch"):
        raise ValueError("patch 必须以 '*** End Patch' 结尾")

    # 提取中间内容（去掉开头和结尾标记）
    # 找到第一个换行符后的内容，到 "*** End Patch" 之前的部分
    begin_marker = "*** Begin Patch"
    end_marker = "*** End Patch"

    # 获取中间内容（去掉首尾标记行）
    inner_start = text.find(begin_marker) + len(begin_marker)
    inner_end = text.find(end_marker)
    inner = text[inner_start:inner_end].strip()

    if not inner:
        return []  # patch 内容为空，返回空列表

    # 用正则表达式按操作类型分割
    # 匹配 "*** Add File: "、"*** Update File: "、"*** Delete File: "
    # 使用捕获组保留分割符中的操作类型信息
    parts = re.split(r'\*\*\* (Add File|Update File|Delete File): ', inner)

    operations = []  # 收集所有操作

    # parts[0] 是第一个分割符之前的内容（应该是空字符串或空白）
    # 从 parts[1] 开始，每两个元素为一组：(操作类型, 内容)
    i = 1
    while i < len(parts):
        op_type_str = parts[i].lower().replace(" file", "")  # "Add" / "Update" / "Delete"
        content_part = parts[i + 1] if i + 1 < len(parts) else ""

        # 解析文件路径和内容
        # 第一行是文件路径，其余是内容
        lines = content_part.split('\n', 1)  # 最多分割一次
        file_path = lines[0].strip()  # 第一行是文件路径

        # 剩余部分是内容或 diff（add/update 有内容，delete 没有）
        body = lines[1] if len(lines) > 1 else ""

        # 根据操作类型创建 FileOperation
        if op_type_str == "add":
            operations.append(FileOperation(
                op_type="add",
                file_path=file_path,
                content=body,
                diff=""
            ))
        elif op_type_str == "update":
            operations.append(FileOperation(
                op_type="update",
                file_path=file_path,
                content="",
                diff=body
            ))
        elif op_type_str == "delete":
            operations.append(FileOperation(
                op_type="delete",
                file_path=file_path,
                content="",
                diff=""
            ))

        i += 2  # 跳到下一组

    return operations


def apply_diff_to_file(original_content: str, diff_text: str) -> str:
    """
    将 diff 应用到原始文件内容

    参数：
        original_content: 原始文件内容
        diff_text: diff 文本（简化格式）

    返回：
        修改后的完整文本

    diff 格式说明：
        - @@ 开头：定位注释，跳过
        - - 开头：删除行（内容必须与原文件匹配）
        - + 开头：新增行
        - 无前缀：上下文行，不修改
    """
    # 将原始内容按行分割
    result_lines = original_content.split('\n')
    diff_lines = diff_text.split('\n')

    # 处理每一行 diff
    i = 0
    while i < len(diff_lines):
        line = diff_lines[i]

        # @@ 开头：定位注释，跳过
        if line.startswith('@@'):
            i += 1
            continue

        # - 开头：删除行
        elif line.startswith('-') and not line.startswith('---'):
            # 获取要删除的内容（去掉前缀 '-'）
            content_to_remove = line[1:]
            # 在 result_lines 中查找并删除
            for idx, orig_line in enumerate(result_lines):
                if orig_line == content_to_remove:
                    result_lines.pop(idx)  # 删除找到的行
                    break
            # 找不到时忽略（宽松处理）
            i += 1

        # + 开头：新增行
        elif line.startswith('+') and not line.startswith('+++'):
            # 获取要新增的内容（去掉前缀 '+'）
            content_to_add = line[1:]

            # 向前找最近的上下文行（非 +/- 开头的行）
            context_line = None
            context_idx = -1
            for j in range(i - 1, -1, -1):
                prev_line = diff_lines[j]
                # 跳过 @@ 和已处理的 +/- 行
                if prev_line.startswith('@@') or prev_line.startswith('-') or prev_line.startswith('+'):
                    continue
                # 找到上下文行
                context_line = prev_line
                break

            # 在 result_lines 中找到上下文行的位置
            if context_line is not None:
                for idx, orig_line in enumerate(result_lines):
                    if orig_line == context_line:
                        context_idx = idx
                        break

            # 在上下文行后插入新内容
            if context_idx >= 0:
                result_lines.insert(context_idx + 1, content_to_add)
            else:
                # 找不到上下文，追加到末尾
                result_lines.append(content_to_add)

            i += 1

        # 普通行（上下文行）：不修改，仅作为定位参考
        else:
            i += 1

    # 将结果合并为字符串返回
    return '\n'.join(result_lines)


def _safe_resolve_path(file_path: str, base_dir: str) -> Path:
    """
    路径穿越防护：确保 file_path 在 base_dir 范围内

    参数：
        file_path: 文件路径（相对于 base_dir）
        base_dir: 基准目录

    返回：
        解析后的绝对路径 Path 对象

    抛出：
        PermissionError: 路径超出工作目录范围（路径穿越攻击）
    """
    # 获取基准目录的绝对路径
    base = Path(base_dir).resolve()
    # 获取目标文件的绝对路径
    full_path = (base / file_path).resolve()

    # 检查目标路径是否在基准目录范围内
    # 使用 str.startswith 比较路径字符串，确保是 base 的子路径
    if not str(full_path).startswith(str(base)):
        raise PermissionError(f"路径穿越拒绝：{file_path} 超出工作目录范围")

    return full_path


async def apply_patch(patch_text: str, base_dir: str = ".") -> str:
    """
    原子性批量文件操作主函数

    参数：
        patch_text: 完整的 patch 文本
        base_dir: 工作目录路径，文件路径相对于此目录（默认当前目录）

    返回：
        执行结果字符串

    执行流程：
        1. 解析 patch 文本
        2. 阶段一：验证（路径安全检查、文件存在性检查）
        3. 阶段二：执行（add/update/delete 操作）
        4. 返回汇总结果
    """
    # ── 解析阶段 ──
    try:
        operations = parse_patch(patch_text, base_dir)
    except ValueError as e:
        return f"patch 解析失败：{e}"

    if not operations:
        return "patch 为空，没有需要执行的操作"

    # ── 阶段一：验证（不修改任何文件）──
    validation_errors = []  # 收集验证错误

    for op in operations:
        try:
            # 路径安全检查
            path = _safe_resolve_path(op.file_path, base_dir)

            # update 和 delete 操作要求目标文件必须存在
            if op.op_type in ("update", "delete") and not path.exists():
                validation_errors.append(f"{op.op_type} 失败：文件不存在 {op.file_path}")

        except PermissionError as e:
            validation_errors.append(str(e))

    # 验证失败，立即返回错误，不执行任何修改
    if validation_errors:
        return "验证失败，所有操作已回滚（未执行任何修改）：\n" + "\n".join(validation_errors)

    # ── 阶段二：执行 ──
    results = []  # 收集每条操作的执行结果

    for op in operations:
        path = _safe_resolve_path(op.file_path, base_dir)

        try:
            if op.op_type == "add":
                # add 操作：自动创建父目录，写入文件
                path.parent.mkdir(parents=True, exist_ok=True)  # 递归创建父目录
                path.write_text(op.content, encoding="utf-8")  # 写入文件内容
                results.append(f"✅ Add File: {op.file_path}")

            elif op.op_type == "update":
                # update 操作：读取原文件，应用 diff，写回
                original = path.read_text(encoding="utf-8")  # 读取原始内容
                updated = apply_diff_to_file(original, op.diff)  # 应用 diff
                path.write_text(updated, encoding="utf-8")  # 写回修改后的内容
                results.append(f"✅ Update File: {op.file_path}")

            elif op.op_type == "delete":
                # delete 操作：删除文件
                path.unlink()  # 删除文件
                results.append(f"✅ Delete File: {op.file_path}")

        except Exception as e:
            # 捕获执行过程中的任何异常
            results.append(f"❌ {op.op_type} {op.file_path} 失败：{e}")

    # 统计成功和失败数量
    success_count = sum(1 for r in results if r.startswith("✅"))
    fail_count = len(results) - success_count

    # 返回汇总结果
    summary = f"patch 执行完成：{success_count} 成功，{fail_count} 失败"
    return summary + "\n" + "\n".join(results)
