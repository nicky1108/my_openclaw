"""
skills/obsidian/tools.py — Obsidian 本地笔记管理

操作 Obsidian vault 中的 Markdown 文件。
"""

import asyncio
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def _get_vault_path(params: dict) -> Optional[Path]:
    """获取 vault 路径"""
    # 优先从参数获取
    vault_path = params.get("vault_path")
    if vault_path:
        return Path(vault_path)

    # 从环境变量获取
    vault_path = os.environ.get("OBSIDIAN_VAULT_PATH")
    if vault_path:
        return Path(vault_path)

    # 尝试常见路径
    common_paths = [
        Path.home() / "Documents" / "Obsidian",
        Path.home() / "Library" / "Mobile Documents" / "iCloud~md~obsidian" / "Documents",
    ]

    for p in common_paths:
        if p.exists():
            # 查找第一个 vault
            for child in p.iterdir():
                if child.is_dir() and (child / ".obsidian").exists():
                    return child

    return None


def _safe_path(vault: Path, note_path: str) -> Optional[Path]:
    """安全地解析笔记路径，防止路径穿越"""
    try:
        # 清理路径
        note_path = note_path.lstrip("/")

        # 确保 .md 后缀
        if not note_path.endswith(".md"):
            note_path += ".md"

        full_path = vault / note_path

        # 解析并检查是否在 vault 内
        full_path = full_path.resolve()
        vault = vault.resolve()

        if str(full_path).startswith(str(vault)):
            return full_path
    except Exception:
        pass
    return None


async def obsidian_search_handler(params: dict) -> dict:
    """搜索笔记内容"""
    query = params.get("query", "")
    vault_path = _get_vault_path(params)
    case_sensitive = params.get("case_sensitive", False)
    max_results = params.get("max_results", 20)

    if not query:
        return {"success": False, "error": "缺少搜索关键词 (query)"}

    if not vault_path or not vault_path.exists():
        return {"success": False, "error": "未找到 Obsidian vault，请设置 OBSIDIAN_VAULT_PATH 环境变量"}

    results = []
    query_lower = query.lower() if not case_sensitive else query

    # 遍历所有 .md 文件
    for md_file in vault_path.rglob("*.md"):
        try:
            # 跳过 .obsidian 目录
            if ".obsidian" in str(md_file):
                continue

            content = md_file.read_text(encoding="utf-8")
            search_content = content if case_sensitive else content.lower()

            if query_lower in search_content:
                rel_path = md_file.relative_to(vault_path)

                # 查找匹配行
                lines = content.split("\n")
                matches = []
                for i, line in enumerate(lines):
                    search_line = line if case_sensitive else line.lower()
                    if query_lower in search_line:
                        matches.append({
                            "line": i + 1,
                            "content": line.strip()[:200]
                        })
                        if len(matches) >= 3:
                            break

                # 提取标题
                title = md_file.stem
                for line in lines[:10]:
                    if line.startswith("# "):
                        title = line[2:].strip()
                        break

                results.append({
                    "path": str(rel_path),
                    "title": title,
                    "matches": matches,
                    "modified": datetime.fromtimestamp(md_file.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                })

                if len(results) >= max_results:
                    break

        except Exception as e:
            logger.debug(f"搜索文件失败 {md_file}: {e}")
            continue

    return {
        "success": True,
        "data": {
            "query": query,
            "results": results,
            "count": len(results),
            "vault": str(vault_path)
        }
    }


async def obsidian_read_handler(params: dict) -> dict:
    """读取笔记内容"""
    note_path = params.get("path")
    vault_path = _get_vault_path(params)

    if not note_path:
        return {"success": False, "error": "缺少笔记路径 (path)"}

    if not vault_path or not vault_path.exists():
        return {"success": False, "error": "未找到 Obsidian vault"}

    full_path = _safe_path(vault_path, note_path)
    if not full_path or not full_path.exists():
        return {"success": False, "error": f"笔记不存在: {note_path}"}

    try:
        content = full_path.read_text(encoding="utf-8")

        # 提取元数据
        lines = content.split("\n")
        title = full_path.stem
        tags = re.findall(r"#(\w+)", content)
        frontmatter = {}

        # 解析 YAML frontmatter
        if lines and lines[0].strip() == "---":
            end_idx = None
            for i, line in enumerate(lines[1:], 1):
                if line.strip() == "---":
                    end_idx = i
                    break
            if end_idx:
                fm_content = "\n".join(lines[1:end_idx])
                for line in fm_content.split("\n"):
                    if ":" in line:
                        key, val = line.split(":", 1)
                        frontmatter[key.strip()] = val.strip().strip('"')
                lines = lines[end_idx + 1:]
                content = "\n".join(lines)

        # 提取标题
        for line in lines[:10]:
            if line.startswith("# "):
                title = line[2:].strip()
                break

        return {
            "success": True,
            "data": {
                "path": note_path,
                "title": title,
                "content": content,
                "tags": list(set(tags)),
                "frontmatter": frontmatter,
                "word_count": len(content.split()),
                "modified": datetime.fromtimestamp(full_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            }
        }
    except Exception as e:
        return {"success": False, "error": f"读取失败: {e}"}


async def obsidian_create_handler(params: dict) -> dict:
    """创建新笔记"""
    note_path = params.get("path")
    content = params.get("content", "")
    vault_path = _get_vault_path(params)
    overwrite = params.get("overwrite", False)

    if not note_path:
        return {"success": False, "error": "缺少笔记路径 (path)"}

    if not vault_path or not vault_path.exists():
        return {"success": False, "error": "未找到 Obsidian vault"}

    full_path = _safe_path(vault_path, note_path)
    if not full_path:
        return {"success": False, "error": "无效的笔记路径"}

    if full_path.exists() and not overwrite:
        return {"success": False, "error": f"笔记已存在: {note_path}（设置 overwrite=true 覆盖）"}

    try:
        # 确保目录存在
        full_path.parent.mkdir(parents=True, exist_ok=True)

        # 添加创建时间
        created = datetime.now().strftime("%Y-%m-%d %H:%M")
        if not content.startswith("---"):
            full_content = f"---\ncreated: {created}\n---\n\n{content}"
        else:
            full_content = content

        full_path.write_text(full_content, encoding="utf-8")

        return {
            "success": True,
            "data": {
                "path": note_path,
                "created": True,
                "message": f"笔记已创建: {note_path}"
            }
        }
    except Exception as e:
        return {"success": False, "error": f"创建失败: {e}"}


async def obsidian_update_handler(params: dict) -> dict:
    """更新笔记内容"""
    note_path = params.get("path")
    content = params.get("content")
    append = params.get("append", False)
    vault_path = _get_vault_path(params)

    if not note_path:
        return {"success": False, "error": "缺少笔记路径 (path)"}
    if content is None:
        return {"success": False, "error": "缺少内容 (content)"}

    if not vault_path or not vault_path.exists():
        return {"success": False, "error": "未找到 Obsidian vault"}

    full_path = _safe_path(vault_path, note_path)
    if not full_path or not full_path.exists():
        return {"success": False, "error": f"笔记不存在: {note_path}"}

    try:
        existing = full_path.read_text(encoding="utf-8")

        if append:
            # 追加内容
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
            new_content = f"{existing.rstrip()}\n\n---\n{timestamp}\n\n{content}"
        else:
            new_content = content

        full_path.write_text(new_content, encoding="utf-8")

        return {
            "success": True,
            "data": {
                "path": note_path,
                "updated": True,
                "appended": append,
                "message": f"笔记已更新: {note_path}"
            }
        }
    except Exception as e:
        return {"success": False, "error": f"更新失败: {e}"}


async def obsidian_list_handler(params: dict) -> dict:
    """列出笔记文件"""
    folder = params.get("folder", "")
    vault_path = _get_vault_path(params)
    limit = params.get("limit", 50)

    if not vault_path or not vault_path.exists():
        return {"success": False, "error": "未找到 Obsidian vault"}

    search_dir = vault_path / folder if folder else vault_path

    if not search_dir.exists():
        return {"success": False, "error": f"目录不存在: {folder}"}

    notes = []
    for md_file in search_dir.rglob("*.md"):
        try:
            if ".obsidian" in str(md_file):
                continue

            rel_path = md_file.relative_to(vault_path)
            stat = md_file.stat()

            notes.append({
                "path": str(rel_path),
                "name": md_file.stem,
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
            })

            if len(notes) >= limit:
                break

        except Exception:
            continue

    # 按修改时间排序
    notes.sort(key=lambda x: x["modified"], reverse=True)

    return {
        "success": True,
        "data": {
            "folder": folder,
            "notes": notes,
            "count": len(notes),
            "vault": str(vault_path)
        }
    }


async def obsidian_tags_handler(params: dict) -> dict:
    """提取所有标签"""
    vault_path = _get_vault_path(params)

    if not vault_path or not vault_path.exists():
        return {"success": False, "error": "未找到 Obsidian vault"}

    tag_counts = {}
    tag_files = {}

    for md_file in vault_path.rglob("*.md"):
        try:
            if ".obsidian" in str(md_file):
                continue

            content = md_file.read_text(encoding="utf-8")
            tags = re.findall(r"#(\w+)", content)
            rel_path = str(md_file.relative_to(vault_path))

            for tag in tags:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
                if tag not in tag_files:
                    tag_files[tag] = []
                tag_files[tag].append(rel_path)

        except Exception:
            continue

    # 按使用次数排序
    sorted_tags = sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)

    return {
        "success": True,
        "data": {
            "tags": [{"tag": t, "count": c, "files": tag_files[t][:5]} for t, c in sorted_tags],
            "total_tags": len(sorted_tags),
            "vault": str(vault_path)
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "obsidian_search": obsidian_search_handler,
    "obsidian_read": obsidian_read_handler,
    "obsidian_create": obsidian_create_handler,
    "obsidian_update": obsidian_update_handler,
    "obsidian_list": obsidian_list_handler,
    "obsidian_tags": obsidian_tags_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "obsidian_search",
        "description": "在 Obsidian vault 中搜索笔记内容。",
        "parameters": {
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "vault_path": {"type": "string", "description": "vault 路径（可选，默认使用环境变量）"},
                "case_sensitive": {"type": "boolean", "description": "是否区分大小写（默认 false）"},
                "max_results": {"type": "integer", "description": "最大结果数（默认 20）"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "obsidian_read",
        "description": "读取指定笔记的内容。",
        "parameters": {
            "properties": {
                "path": {"type": "string", "description": "笔记路径（相对 vault 根目录）"},
                "vault_path": {"type": "string", "description": "vault 路径（可选）"}
            },
            "required": ["path"]
        }
    },
    {
        "name": "obsidian_create",
        "description": "创建新笔记。",
        "parameters": {
            "properties": {
                "path": {"type": "string", "description": "笔记路径"},
                "content": {"type": "string", "description": "笔记内容（Markdown）"},
                "vault_path": {"type": "string", "description": "vault 路径（可选）"},
                "overwrite": {"type": "boolean", "description": "是否覆盖已存在的笔记（默认 false）"}
            },
            "required": ["path"]
        }
    },
    {
        "name": "obsidian_update",
        "description": "更新笔记内容。",
        "parameters": {
            "properties": {
                "path": {"type": "string", "description": "笔记路径"},
                "content": {"type": "string", "description": "新内容"},
                "vault_path": {"type": "string", "description": "vault 路径（可选）"},
                "append": {"type": "boolean", "description": "是否追加内容（默认 false，替换）"}
            },
            "required": ["path", "content"]
        }
    },
    {
        "name": "obsidian_list",
        "description": "列出笔记文件。",
        "parameters": {
            "properties": {
                "folder": {"type": "string", "description": "子目录路径（可选）"},
                "vault_path": {"type": "string", "description": "vault 路径（可选）"},
                "limit": {"type": "integer", "description": "最大返回数（默认 50）"}
            },
            "required": []
        }
    },
    {
        "name": "obsidian_tags",
        "description": "提取所有标签及其使用统计。",
        "parameters": {
            "properties": {
                "vault_path": {"type": "string", "description": "vault 路径（可选）"}
            },
            "required": []
        }
    },
]
