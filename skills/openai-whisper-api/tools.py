"""
skills/openai-whisper-api/tools.py — OpenAI Whisper 语音识别

使用 OpenAI Whisper API 进行语音转录和翻译。
"""

import asyncio
import logging
import os
import tempfile
from typing import Optional

logger = logging.getLogger(__name__)

# 缓存客户端
_openai_client = None


def _get_client():
    """获取 OpenAI 客户端"""
    global _openai_client
    if _openai_client is not None:
        return _openai_client

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return None

    try:
        from openai import OpenAI
        _openai_client = OpenAI(api_key=api_key)
        return _openai_client
    except ImportError:
        logger.warning("openai 未安装，请运行: pip install openai")
        return None


async def whisper_transcribe_handler(params: dict) -> dict:
    """转录音频文件"""
    file_path = params.get("file")
    language = params.get("language")
    prompt = params.get("prompt")
    response_format = params.get("response_format", "json")
    temperature = params.get("temperature", 0)

    if not file_path:
        return {"success": False, "error": "缺少音频文件路径 (file)"}

    if not os.path.exists(file_path):
        return {"success": False, "error": f"文件不存在: {file_path}"}

    # 检查文件大小
    file_size = os.path.getsize(file_path)
    if file_size > 25 * 1024 * 1024:  # 25MB
        return {"success": False, "error": f"文件过大（{file_size / 1024 / 1024:.1f}MB），最大支持 25MB"}

    client = _get_client()
    if client is None:
        return {
            "success": False,
            "error": "OpenAI 未配置。请设置 OPENAI_API_KEY 环境变量并安装: pip install openai"
        }

    try:
        def _transcribe():
            with open(file_path, "rb") as audio_file:
                kwargs = {
                    "model": "whisper-1",
                    "file": audio_file,
                    "response_format": response_format,
                    "temperature": temperature,
                }
                if language:
                    kwargs["language"] = language
                if prompt:
                    kwargs["prompt"] = prompt

                transcript = client.audio.transcriptions.create(**kwargs)
                return transcript

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _transcribe)

        # 处理响应格式
        if response_format == "json":
            text = result.text
        elif response_format == "verbose_json":
            text = result.text
            # 返回详细信息
            return {
                "success": True,
                "data": {
                    "text": text,
                    "language": getattr(result, "language", language),
                    "duration": getattr(result, "duration", None),
                    "segments": getattr(result, "segments", None),
                    "file": file_path
                }
            }
        else:
            text = str(result)

        return {
            "success": True,
            "data": {
                "text": text,
                "language": language,
                "file": file_path,
                "file_size_mb": round(file_size / 1024 / 1024, 2)
            }
        }
    except Exception as e:
        logger.error(f"Whisper transcribe error: {e}")
        return {"success": False, "error": str(e)}


async def whisper_translate_handler(params: dict) -> dict:
    """翻译音频为英文"""
    file_path = params.get("file")
    prompt = params.get("prompt")
    response_format = params.get("response_format", "json")
    temperature = params.get("temperature", 0)

    if not file_path:
        return {"success": False, "error": "缺少音频文件路径 (file)"}

    if not os.path.exists(file_path):
        return {"success": False, "error": f"文件不存在: {file_path}"}

    # 检查文件大小
    file_size = os.path.getsize(file_path)
    if file_size > 25 * 1024 * 1024:
        return {"success": False, "error": f"文件过大（{file_size / 1024 / 1024:.1f}MB），最大支持 25MB"}

    client = _get_client()
    if client is None:
        return {
            "success": False,
            "error": "OpenAI 未配置。请设置 OPENAI_API_KEY 环境变量"
        }

    try:
        def _translate():
            with open(file_path, "rb") as audio_file:
                kwargs = {
                    "model": "whisper-1",
                    "file": audio_file,
                    "response_format": response_format,
                    "temperature": temperature,
                }
                if prompt:
                    kwargs["prompt"] = prompt

                translation = client.audio.translations.create(**kwargs)
                return translation

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _translate)

        text = result.text if hasattr(result, "text") else str(result)

        return {
            "success": True,
            "data": {
                "text": text,
                "file": file_path,
                "translated_to": "English",
                "file_size_mb": round(file_size / 1024 / 1024, 2)
            }
        }
    except Exception as e:
        logger.error(f"Whisper translate error: {e}")
        return {"success": False, "error": str(e)}


async def whisper_transcribe_url_handler(params: dict) -> dict:
    """从 URL 转录音频"""
    url = params.get("url")
    language = params.get("language")
    prompt = params.get("prompt")

    if not url:
        return {"success": False, "error": "缺少音频 URL (url)"}

    client = _get_client()
    if client is None:
        return {
            "success": False,
            "error": "OpenAI 未配置。请设置 OPENAI_API_KEY 环境变量"
        }

    try:
        # 下载音频文件
        import httpx

        async with httpx.AsyncClient(timeout=60) as http_client:
            response = await http_client.get(url)
            response.raise_for_status()

            # 检查大小
            content_length = len(response.content)
            if content_length > 25 * 1024 * 1024:
                return {"success": False, "error": f"文件过大（{content_length / 1024 / 1024:.1f}MB），最大支持 25MB"}

            # 保存到临时文件
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                f.write(response.content)
                temp_path = f.name

        # 转录
        def _transcribe():
            with open(temp_path, "rb") as audio_file:
                kwargs = {
                    "model": "whisper-1",
                    "file": audio_file,
                    "response_format": "json",
                    "temperature": 0,
                }
                if language:
                    kwargs["language"] = language
                if prompt:
                    kwargs["prompt"] = prompt

                return client.audio.transcriptions.create(**kwargs)

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, _transcribe)

        # 清理临时文件
        try:
            os.unlink(temp_path)
        except Exception:
            pass

        return {
            "success": True,
            "data": {
                "text": result.text,
                "language": language,
                "source_url": url
            }
        }
    except Exception as e:
        logger.error(f"Whisper URL transcribe error: {e}")
        return {"success": False, "error": str(e)}


async def whisper_info_handler(params: dict) -> dict:
    """获取 Whisper 模型信息"""
    return {
        "success": True,
        "data": {
            "model": "whisper-1",
            "max_file_size": "25MB",
            "supported_formats": ["mp3", "mp4", "mpeg", "mpga", "m4a", "wav", "webm"],
            "languages": "99+ languages supported",
            "features": {
                "transcribe": "将音频转录为原始语言文本",
                "translate": "将音频翻译为英文文本"
            },
            "pricing": "$0.006 per minute"
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "whisper_transcribe": whisper_transcribe_handler,
    "whisper_translate": whisper_translate_handler,
    "whisper_transcribe_url": whisper_transcribe_url_handler,
    "whisper_info": whisper_info_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "whisper_transcribe",
        "description": "转录音频文件为文本。",
        "parameters": {
            "properties": {
                "file": {"type": "string", "description": "音频文件路径"},
                "language": {"type": "string", "description": "语言代码（如 zh, en, ja）"},
                "prompt": {"type": "string", "description": "提示词，帮助识别专业术语"},
                "response_format": {"type": "string", "description": "输出格式：json/verbose_json/text/srt/vtt"},
                "temperature": {"type": "number", "description": "采样温度 0-1（默认 0）"}
            },
            "required": ["file"]
        }
    },
    {
        "name": "whisper_translate",
        "description": "将音频翻译为英文文本。",
        "parameters": {
            "properties": {
                "file": {"type": "string", "description": "音频文件路径"},
                "prompt": {"type": "string", "description": "提示词"},
                "response_format": {"type": "string", "description": "输出格式"},
                "temperature": {"type": "number", "description": "采样温度"}
            },
            "required": ["file"]
        }
    },
    {
        "name": "whisper_transcribe_url",
        "description": "从 URL 下载并转录音频。",
        "parameters": {
            "properties": {
                "url": {"type": "string", "description": "音频文件 URL"},
                "language": {"type": "string", "description": "语言代码"},
                "prompt": {"type": "string", "description": "提示词"}
            },
            "required": ["url"]
        }
    },
    {
        "name": "whisper_info",
        "description": "获取 Whisper 模型信息。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
]
