"""
skills/nano-pdf/tools.py — PDF 文件操作工具

读取、提取、合并、拆分 PDF 文件。
"""

import asyncio
import logging
import os
from typing import Optional, List

logger = logging.getLogger(__name__)


def _get_fitz():
    """获取 PyMuPDF 模块"""
    try:
        import fitz
        return fitz
    except ImportError:
        return None


async def pdf_read_handler(params: dict) -> dict:
    """读取 PDF 并提取文本"""
    file_path = params.get("file")
    start_page = params.get("start_page", 0)
    end_page = params.get("end_page")
    max_chars = params.get("max_chars", 50000)

    if not file_path:
        return {"success": False, "error": "缺少 PDF 文件路径 (file)"}

    if not os.path.exists(file_path):
        return {"success": False, "error": f"文件不存在: {file_path}"}

    fitz = _get_fitz()
    if fitz is None:
        return {"success": False, "error": "PyMuPDF 未安装，请运行: pip install pymupdf"}

    try:
        def _read():
            doc = fitz.open(file_path)
            total_pages = len(doc)

            # 确定页面范围
            start = max(0, start_page)
            end = min(total_pages, end_page) if end_page else total_pages

            text_parts = []
            for page_num in range(start, end):
                page = doc[page_num]
                text = page.get_text()
                text_parts.append(f"--- 第 {page_num + 1} 页 ---\n{text}")

            doc.close()

            full_text = "\n\n".join(text_parts)
            if len(full_text) > max_chars:
                full_text = full_text[:max_chars] + "\n\n... [内容已截断]"

            return {
                "text": full_text,
                "total_pages": total_pages,
                "extracted_pages": end - start,
                "char_count": len(full_text)
            }

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _read)

        return {
            "success": True,
            "data": {
                "file": file_path,
                **result
            }
        }
    except Exception as e:
        logger.error(f"PDF read error: {e}")
        return {"success": False, "error": str(e)}


async def pdf_info_handler(params: dict) -> dict:
    """获取 PDF 元信息"""
    file_path = params.get("file")

    if not file_path:
        return {"success": False, "error": "缺少 PDF 文件路径 (file)"}

    if not os.path.exists(file_path):
        return {"success": False, "error": f"文件不存在: {file_path}"}

    fitz = _get_fitz()
    if fitz is None:
        return {"success": False, "error": "PyMuPDF 未安装，请运行: pip install pymupdf"}

    try:
        def _info():
            doc = fitz.open(file_path)
            metadata = doc.metadata

            info = {
                "file": file_path,
                "file_size": os.path.getsize(file_path),
                "page_count": len(doc),
                "metadata": {
                    "title": metadata.get("title", ""),
                    "author": metadata.get("author", ""),
                    "subject": metadata.get("subject", ""),
                    "keywords": metadata.get("keywords", ""),
                    "creator": metadata.get("creator", ""),
                    "producer": metadata.get("producer", ""),
                    "creation_date": metadata.get("creationDate", ""),
                    "modification_date": metadata.get("modDate", ""),
                },
                "is_encrypted": doc.is_encrypted,
                "is_pdf": doc.is_pdf,
            }

            # 获取第一页尺寸
            if len(doc) > 0:
                page = doc[0]
                info["first_page_size"] = {
                    "width": page.rect.width,
                    "height": page.rect.height,
                }

            doc.close()
            return info

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _info)

        return {
            "success": True,
            "data": result
        }
    except Exception as e:
        logger.error(f"PDF info error: {e}")
        return {"success": False, "error": str(e)}


async def pdf_extract_pages_handler(params: dict) -> dict:
    """提取指定页面"""
    file_path = params.get("file")
    pages = params.get("pages")  # "1-5" 或 [1, 3, 5]
    output = params.get("output")

    if not file_path:
        return {"success": False, "error": "缺少 PDF 文件路径 (file)"}
    if not pages:
        return {"success": False, "error": "缺少页面范围 (pages)"}
    if not output:
        return {"success": False, "error": "缺少输出文件路径 (output)"}

    if not os.path.exists(file_path):
        return {"success": False, "error": f"文件不存在: {file_path}"}

    fitz = _get_fitz()
    if fitz is None:
        return {"success": False, "error": "PyMuPDF 未安装，请运行: pip install pymupdf"}

    try:
        def _extract():
            # 解析页面范围
            page_list = []
            if isinstance(pages, str):
                if "-" in pages:
                    start, end = map(int, pages.split("-"))
                    page_list = list(range(start - 1, end))
                else:
                    page_list = [int(p.strip()) - 1 for p in pages.split(",")]
            elif isinstance(pages, list):
                page_list = [p - 1 for p in pages]

            # 打开源文件
            src = fitz.open(file_path)

            # 创建新文档
            new_doc = fitz.open()
            for page_num in page_list:
                if 0 <= page_num < len(src):
                    new_doc.insert_pdf(src, from_page=page_num, to_page=page_num)

            # 保存
            os.makedirs(os.path.dirname(output) if os.path.dirname(output) else ".", exist_ok=True)
            new_doc.save(output)
            new_doc.close()
            src.close()

            return {
                "extracted_pages": len(page_list),
                "output_size": os.path.getsize(output)
            }

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _extract)

        return {
            "success": True,
            "data": {
                "file": file_path,
                "output": output,
                **result
            }
        }
    except Exception as e:
        logger.error(f"PDF extract error: {e}")
        return {"success": False, "error": str(e)}


async def pdf_merge_handler(params: dict) -> dict:
    """合并多个 PDF"""
    files = params.get("files", [])
    output = params.get("output")

    if not files:
        return {"success": False, "error": "缺少 PDF 文件列表 (files)"}
    if not output:
        return {"success": False, "error": "缺少输出文件路径 (output)"}

    fitz = _get_fitz()
    if fitz is None:
        return {"success": False, "error": "PyMuPDF 未安装，请运行: pip install pymupdf"}

    try:
        def _merge():
            merged = fitz.open()

            for f in files:
                if not os.path.exists(f):
                    raise ValueError(f"文件不存在: {f}")
                doc = fitz.open(f)
                merged.insert_pdf(doc)
                doc.close()

            os.makedirs(os.path.dirname(output) if os.path.dirname(output) else ".", exist_ok=True)
            merged.save(output)
            merged.close()

            return {
                "merged_files": len(files),
                "output_size": os.path.getsize(output)
            }

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _merge)

        return {
            "success": True,
            "data": {
                "output": output,
                **result
            }
        }
    except Exception as e:
        logger.error(f"PDF merge error: {e}")
        return {"success": False, "error": str(e)}


async def pdf_split_handler(params: dict) -> dict:
    """拆分 PDF 为单页"""
    file_path = params.get("file")
    output_dir = params.get("output_dir")

    if not file_path:
        return {"success": False, "error": "缺少 PDF 文件路径 (file)"}

    if not os.path.exists(file_path):
        return {"success": False, "error": f"文件不存在: {file_path}"}

    fitz = _get_fitz()
    if fitz is None:
        return {"success": False, "error": "PyMuPDF 未安装，请运行: pip install pymupdf"}

    try:
        def _split():
            doc = fitz.open(file_path)
            base_name = os.path.splitext(os.path.basename(file_path))[0]
            out_dir = output_dir or os.path.dirname(file_path) or "."

            os.makedirs(out_dir, exist_ok=True)

            output_files = []
            for i, page in enumerate(doc):
                new_doc = fitz.open()
                new_doc.insert_pdf(doc, from_page=i, to_page=i)
                output_path = os.path.join(out_dir, f"{base_name}_page_{i+1}.pdf")
                new_doc.save(output_path)
                new_doc.close()
                output_files.append(output_path)

            doc.close()
            return {
                "split_pages": len(output_files),
                "output_files": output_files
            }

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _split)

        return {
            "success": True,
            "data": {
                "file": file_path,
                **result
            }
        }
    except Exception as e:
        logger.error(f"PDF split error: {e}")
        return {"success": False, "error": str(e)}


async def pdf_search_handler(params: dict) -> dict:
    """在 PDF 中搜索文本"""
    file_path = params.get("file")
    query = params.get("query")

    if not file_path:
        return {"success": False, "error": "缺少 PDF 文件路径 (file)"}
    if not query:
        return {"success": False, "error": "缺少搜索关键词 (query)"}

    if not os.path.exists(file_path):
        return {"success": False, "error": f"文件不存在: {file_path}"}

    fitz = _get_fitz()
    if fitz is None:
        return {"success": False, "error": "PyMuPDF 未安装，请运行: pip install pymupdf"}

    try:
        def _search():
            doc = fitz.open(file_path)
            results = []

            for page_num, page in enumerate(doc):
                text_instances = page.search_for(query)
                for inst in text_instances:
                    # 获取周围的文本
                    rect = inst
                    expanded = fitz.Rect(
                        rect.x0 - 50,
                        rect.y0 - 20,
                        rect.x1 + 50,
                        rect.y1 + 20
                    )
                    expanded = expanded & page.rect
                    context = page.get_text("text", clip=expanded)

                    results.append({
                        "page": page_num + 1,
                        "position": {"x": rect.x0, "y": rect.y0},
                        "context": context.strip()[:200]
                    })

            doc.close()
            return {
                "query": query,
                "matches": results,
                "total_matches": len(results)
            }

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _search)

        return {
            "success": True,
            "data": {
                "file": file_path,
                **result
            }
        }
    except Exception as e:
        logger.error(f"PDF search error: {e}")
        return {"success": False, "error": str(e)}


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "pdf_read": pdf_read_handler,
    "pdf_info": pdf_info_handler,
    "pdf_extract_pages": pdf_extract_pages_handler,
    "pdf_merge": pdf_merge_handler,
    "pdf_split": pdf_split_handler,
    "pdf_search": pdf_search_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "pdf_read",
        "description": "读取 PDF 并提取文本内容。",
        "parameters": {
            "properties": {
                "file": {"type": "string", "description": "PDF 文件路径"},
                "start_page": {"type": "integer", "description": "起始页码（从 0 开始）"},
                "end_page": {"type": "integer", "description": "结束页码"},
                "max_chars": {"type": "integer", "description": "最大字符数（默认 50000）"}
            },
            "required": ["file"]
        }
    },
    {
        "name": "pdf_info",
        "description": "获取 PDF 元信息和属性。",
        "parameters": {
            "properties": {
                "file": {"type": "string", "description": "PDF 文件路径"}
            },
            "required": ["file"]
        }
    },
    {
        "name": "pdf_extract_pages",
        "description": "提取指定页面到新 PDF。",
        "parameters": {
            "properties": {
                "file": {"type": "string", "description": "源 PDF 文件路径"},
                "pages": {"type": "string", "description": "页码范围，如 '1-5' 或 '1,3,5'"},
                "output": {"type": "string", "description": "输出文件路径"}
            },
            "required": ["file", "pages", "output"]
        }
    },
    {
        "name": "pdf_merge",
        "description": "合并多个 PDF 文件。",
        "parameters": {
            "properties": {
                "files": {"type": "array", "description": "PDF 文件路径列表"},
                "output": {"type": "string", "description": "输出文件路径"}
            },
            "required": ["files", "output"]
        }
    },
    {
        "name": "pdf_split",
        "description": "拆分 PDF 为单页文件。",
        "parameters": {
            "properties": {
                "file": {"type": "string", "description": "PDF 文件路径"},
                "output_dir": {"type": "string", "description": "输出目录（可选）"}
            },
            "required": ["file"]
        }
    },
    {
        "name": "pdf_search",
        "description": "在 PDF 中搜索文本。",
        "parameters": {
            "properties": {
                "file": {"type": "string", "description": "PDF 文件路径"},
                "query": {"type": "string", "description": "搜索关键词"}
            },
            "required": ["file", "query"]
        }
    },
]
