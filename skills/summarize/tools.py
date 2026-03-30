"""
skills/summarize/tools.py — Summarize Skill 工具实现

提供多种内容摘要能力：
- 文本摘要
- 网页摘要
- 文件摘要
- YouTube 视频摘要

使用 LLM 进行智能摘要生成。
"""

import asyncio
import json
import logging
import os
import re
from typing import Optional

logger = logging.getLogger(__name__)


# ── 辅助函数 ────────────────────────────────────────────────────────────────

async def _get_llm_summary(content: str, length: str = "medium", focus: str = "") -> str:
    """
    使用 LLM 生成摘要。
    内部调用项目的 LLM 客户端。
    """
    # 根据长度设置提示
    length_map = {
        "short": "用 2-3 句话简要概括",
        "medium": "用 5-6 句话概括要点",
        "detailed": "详细总结，列出所有重要信息",
    }
    length_instruction = length_map.get(length, length_map["medium"])

    prompt = f"""请{length_instruction}以下内容：

{content[:8000]}  # 截断防止超长

{"重点关注：" + focus if focus else ""}
请用中文回答，提取关键信息。"""

    try:
        # 尝试使用项目的 LLM 客户端
        from core.llm_client import LLMClient
        client = LLMClient()
        response = await client.chat([
            {"role": "user", "content": prompt}
        ])
        return response.get("content", response.get("reply", str(response)))
    except Exception as e:
        # 降级：使用简单提取
        logger.warning(f"LLM 调用失败，降级到简单提取: {e}")
        sentences = content.replace("\n", " ").split("。")[:5]
        return "。".join(sentences) + "。"


async def _fetch_url_content(url: str) -> str:
    """获取网页内容"""
    try:
        import httpx
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()

            # 简单的 HTML to text
            text = response.text
            # 移除 script 和 style
            text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
            # 移除 HTML 标签
            text = re.sub(r"<[^>]+>", " ", text)
            # 清理空白
            text = re.sub(r"\s+", " ", text).strip()
            return text[:15000]  # 限制长度
    except Exception as e:
        raise Exception(f"获取网页失败: {e}")


async def _get_youtube_transcript(url: str) -> str:
    """获取 YouTube 字幕"""
    try:
        # 提取视频 ID
        video_id = None
        patterns = [
            r"youtube\.com/watch\?v=([^&]+)",
            r"youtu\.be/([^?]+)",
            r"youtube\.com/embed/([^?]+)",
        ]
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                video_id = match.group(1)
                break

        if not video_id:
            raise Exception("无法从 URL 提取视频 ID")

        # 尝试使用 youtube-transcript-api
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
            transcript_list = YouTubeTranscriptApi.get_transcript(video_id, languages=['zh-Hans', 'zh-CN', 'zh', 'en'])
            transcript = " ".join([item['text'] for item in transcript_list])
            return transcript
        except ImportError:
            # 没有安装 youtube-transcript-api
            return f"[警告] 需要安装 youtube-transcript-api: pip install youtube-transcript-api\n视频 ID: {video_id}"

    except Exception as e:
        raise Exception(f"获取字幕失败: {e}")


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def summarize_text_handler(params: dict) -> dict:
    """摘要文本内容"""
    text = params.get("text", "")
    length = params.get("length", "medium")
    focus = params.get("focus", "")

    if not text:
        return {"success": False, "error": "缺少 text 参数"}

    if len(text) < 50:
        return {"success": True, "data": {"summary": text, "note": "内容过短，无需摘要"}}

    try:
        summary = await _get_llm_summary(text, length, focus)
        return {
            "success": True,
            "data": {
                "summary": summary,
                "original_length": len(text),
                "summary_length": len(summary),
            }
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


async def summarize_url_handler(params: dict) -> dict:
    """摘要网页内容"""
    url = params.get("url", "")
    length = params.get("length", "medium")
    focus = params.get("focus", "")

    if not url:
        return {"success": False, "error": "缺少 url 参数"}

    try:
        content = await _fetch_url_content(url)
        if len(content) < 50:
            return {"success": False, "error": "网页内容过少"}

        summary = await _get_llm_summary(content, length, focus)
        return {
            "success": True,
            "data": {
                "url": url,
                "summary": summary,
                "original_length": len(content),
                "summary_length": len(summary),
            }
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


async def summarize_file_handler(params: dict) -> dict:
    """摘要本地文件"""
    path = params.get("path", "")
    length = params.get("length", "medium")
    focus = params.get("focus", "")

    if not path:
        return {"success": False, "error": "缺少 path 参数"}

    # 安全检查：防止访问系统文件
    dangerous_paths = ["/etc", "/sys", "/proc", "/root", "~/.ssh", "~/.config"]
    for dp in dangerous_paths:
        if path.startswith(dp) or path.startswith(os.path.expanduser(dp)):
            return {"success": False, "error": f"禁止访问敏感目录: {dp}"}

    if not os.path.exists(path):
        return {"success": False, "error": f"文件不存在: {path}"}

    if os.path.getsize(path) > 1024 * 1024:  # 1MB
        return {"success": False, "error": "文件过大（最大 1MB）"}

    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

        if len(content) < 50:
            return {"success": True, "data": {"summary": content, "note": "内容过短，无需摘要"}}

        summary = await _get_llm_summary(content, length, focus)
        return {
            "success": True,
            "data": {
                "path": path,
                "summary": summary,
                "original_length": len(content),
                "summary_length": len(summary),
            }
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


async def summarize_youtube_handler(params: dict) -> dict:
    """摘要 YouTube 视频"""
    url = params.get("url", "")
    length = params.get("length", "medium")
    focus = params.get("focus", "")

    if not url:
        return {"success": False, "error": "缺少 url 参数"}

    if "youtube.com" not in url and "youtu.be" not in url:
        return {"success": False, "error": "不是有效的 YouTube URL"}

    try:
        transcript = await _get_youtube_transcript(url)

        if transcript.startswith("[警告]"):
            return {"success": False, "error": transcript}

        summary = await _get_llm_summary(transcript, length, focus)
        return {
            "success": True,
            "data": {
                "url": url,
                "summary": summary,
                "transcript_length": len(transcript),
                "summary_length": len(summary),
            }
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "summarize_text": summarize_text_handler,
    "summarize_url": summarize_url_handler,
    "summarize_file": summarize_file_handler,
    "summarize_youtube": summarize_youtube_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "summarize_text",
        "description": "对文本内容生成摘要。适用于长文本、文章、报告等。",
        "parameters": {
            "properties": {
                "text": {"type": "string", "description": "要摘要的文本内容"},
                "length": {"type": "string", "description": "摘要长度：short（简短）/ medium（中等）/ detailed（详细）"},
                "focus": {"type": "string", "description": "关注的重点（可选）"}
            },
            "required": ["text"]
        }
    },
    {
        "name": "summarize_url",
        "description": "获取网页内容并生成摘要。适用于网页文章、博客等。",
        "parameters": {
            "properties": {
                "url": {"type": "string", "description": "网页 URL"},
                "length": {"type": "string", "description": "摘要长度：short/medium/detailed"},
                "focus": {"type": "string", "description": "关注的重点"}
            },
            "required": ["url"]
        }
    },
    {
        "name": "summarize_file",
        "description": "读取本地文件并生成摘要。支持文本文件、Markdown 等。",
        "parameters": {
            "properties": {
                "path": {"type": "string", "description": "文件路径"},
                "length": {"type": "string", "description": "摘要长度：short/medium/detailed"},
                "focus": {"type": "string", "description": "关注的重点"}
            },
            "required": ["path"]
        }
    },
    {
        "name": "summarize_youtube",
        "description": "获取 YouTube 视频字幕并生成摘要。适用于视频内容概括。",
        "parameters": {
            "properties": {
                "url": {"type": "string", "description": "YouTube 视频 URL"},
                "length": {"type": "string", "description": "摘要长度：short/medium/detailed"},
                "focus": {"type": "string", "description": "关注的重点"}
            },
            "required": ["url"]
        }
    },
]
