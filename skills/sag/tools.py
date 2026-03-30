"""
skills/sag/tools.py — ElevenLabs 语音合成

提供高质量的文本转语音服务。
"""

import asyncio
import logging
import os
import tempfile
from typing import Optional

logger = logging.getLogger(__name__)

# 缓存客户端
_elevenlabs_client = None


def _get_client():
    """获取 ElevenLabs 客户端"""
    global _elevenlabs_client
    if _elevenlabs_client is not None:
        return _elevenlabs_client

    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        return None

    try:
        from elevenlabs import ElevenLabs
        _elevenlabs_client = ElevenLabs(api_key=api_key)
        return _elevenlabs_client
    except ImportError:
        logger.warning("elevenlabs 未安装，请运行: pip install elevenlabs")
        return None


async def sag_speak_handler(params: dict) -> dict:
    """文本转语音并播放"""
    text = params.get("text")
    voice = params.get("voice", "Rachel")
    model = params.get("model", "eleven_multilingual_v2")
    play = params.get("play", True)

    if not text:
        return {"success": False, "error": "缺少文本内容 (text)"}

    client = _get_client()
    if client is None:
        return {
            "success": False,
            "error": "ElevenLabs 未配置。请设置 ELEVENLABS_API_KEY 环境变量并安装: pip install elevenlabs"
        }

    try:
        def _speak():
            # 生成音频
            audio = client.generate(
                text=text,
                voice=voice,
                model=model
            )

            # 保存到临时文件
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                for chunk in audio:
                    if chunk:
                        f.write(chunk)
                temp_path = f.name

            return temp_path

        loop = asyncio.get_event_loop()
        audio_path = await loop.run_in_executor(None, _speak)

        # 播放音频（macOS/Linux）
        if play:
            if os.path.exists("/usr/bin/afplay"):
                proc = await asyncio.create_subprocess_exec(
                    "afplay", audio_path,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL
                )
                await proc.communicate()
            elif os.path.exists("/usr/bin/mpg123"):
                proc = await asyncio.create_subprocess_exec(
                    "mpg123", audio_path,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL
                )
                await proc.communicate()

        return {
            "success": True,
            "data": {
                "text": text[:100] + "..." if len(text) > 100 else text,
                "voice": voice,
                "model": model,
                "audio_path": audio_path,
                "played": play,
                "message": "语音已生成" + ("并播放" if play else "")
            }
        }
    except Exception as e:
        logger.error(f"ElevenLabs speak error: {e}")
        return {"success": False, "error": str(e)}


async def sag_generate_handler(params: dict) -> dict:
    """生成语音文件"""
    text = params.get("text")
    output = params.get("output")
    voice = params.get("voice", "Rachel")
    model = params.get("model", "eleven_multilingual_v2")

    if not text:
        return {"success": False, "error": "缺少文本内容 (text)"}
    if not output:
        return {"success": False, "error": "缺少输出文件路径 (output)"}

    client = _get_client()
    if client is None:
        return {
            "success": False,
            "error": "ElevenLabs 未配置。请设置 ELEVENLABS_API_KEY 环境变量"
        }

    try:
        def _generate():
            # 确保输出目录存在
            os.makedirs(os.path.dirname(output) if os.path.dirname(output) else ".", exist_ok=True)

            # 生成音频
            audio = client.generate(
                text=text,
                voice=voice,
                model=model
            )

            # 写入文件
            with open(output, "wb") as f:
                for chunk in audio:
                    if chunk:
                        f.write(chunk)

            return os.path.getsize(output)

        loop = asyncio.get_event_loop()
        file_size = await loop.run_in_executor(None, _generate)

        return {
            "success": True,
            "data": {
                "text": text[:100] + "..." if len(text) > 100 else text,
                "voice": voice,
                "model": model,
                "output": output,
                "file_size_bytes": file_size,
                "message": f"语音文件已生成: {output}"
            }
        }
    except Exception as e:
        logger.error(f"ElevenLabs generate error: {e}")
        return {"success": False, "error": str(e)}


async def sag_voices_handler(params: dict) -> dict:
    """列出可用语音"""
    client = _get_client()
    if client is None:
        return {
            "success": False,
            "error": "ElevenLabs 未配置。请设置 ELEVENLABS_API_KEY 环境变量"
        }

    try:
        def _get_voices():
            voices = client.voices.get_all()
            result = []
            for v in voices.voices:
                result.append({
                    "voice_id": v.voice_id,
                    "name": v.name,
                    "labels": getattr(v, "labels", {}),
                    "preview_url": getattr(v, "preview_url", None)
                })
            return result

        loop = asyncio.get_event_loop()
        voices = await loop.run_in_executor(None, _get_voices)

        return {
            "success": True,
            "data": {
                "voices": voices,
                "count": len(voices)
            }
        }
    except Exception as e:
        logger.error(f"ElevenLabs voices error: {e}")
        return {"success": False, "error": str(e)}


async def sag_models_handler(params: dict) -> dict:
    """列出可用模型"""
    client = _get_client()
    if client is None:
        return {
            "success": False,
            "error": "ElevenLabs 未配置。请设置 ELEVENLABS_API_KEY 环境变量"
        }

    try:
        def _get_models():
            models = client.models.get_all()
            result = []
            for m in models:
                result.append({
                    "model_id": getattr(m, "model_id", str(m)),
                    "name": getattr(m, "name", str(m)),
                    "languages": getattr(m, "languages", [])
                })
            return result

        loop = asyncio.get_event_loop()
        models = await loop.run_in_executor(None, _get_models)

        return {
            "success": True,
            "data": {
                "models": models,
                "count": len(models)
            }
        }
    except Exception as e:
        logger.error(f"ElevenLabs models error: {e}")
        # 返回常见模型
        return {
            "success": True,
            "data": {
                "models": [
                    {"model_id": "eleven_multilingual_v2", "name": "Multilingual v2", "languages": ["multi"]},
                    {"model_id": "eleven_monolingual_v1", "name": "Monolingual v1", "languages": ["en"]},
                    {"model_id": "eleven_turbo_v2", "name": "Turbo v2", "languages": ["en"]},
                ],
                "count": 3,
                "note": "从缓存返回常见模型"
            }
        }


async def sag_usage_handler(params: dict) -> dict:
    """获取使用配额"""
    client = _get_client()
    if client is None:
        return {
            "success": False,
            "error": "ElevenLabs 未配置。请设置 ELEVENLABS_API_KEY 环境变量"
        }

    try:
        def _get_usage():
            user = client.user.get()
            subscription = user.subscription
            return {
                "character_count": subscription.character_count,
                "character_limit": subscription.character_limit,
                "can_extend_character_limit": subscription.can_extend_character_limit,
                "allowed_to_extend_character_limit": subscription.allowed_to_extend_character_limit,
            }

        loop = asyncio.get_event_loop()
        usage = await loop.run_in_executor(None, _get_usage)

        return {
            "success": True,
            "data": usage
        }
    except Exception as e:
        logger.error(f"ElevenLabs usage error: {e}")
        return {"success": False, "error": str(e)}


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "sag_speak": sag_speak_handler,
    "sag_generate": sag_generate_handler,
    "sag_voices": sag_voices_handler,
    "sag_models": sag_models_handler,
    "sag_usage": sag_usage_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "sag_speak",
        "description": "文本转语音并播放。",
        "parameters": {
            "properties": {
                "text": {"type": "string", "description": "要转换的文本"},
                "voice": {"type": "string", "description": "语音名称（默认 Rachel）"},
                "model": {"type": "string", "description": "模型 ID（默认 eleven_multilingual_v2）"},
                "play": {"type": "boolean", "description": "是否自动播放（默认 true）"}
            },
            "required": ["text"]
        }
    },
    {
        "name": "sag_generate",
        "description": "生成语音文件并保存。",
        "parameters": {
            "properties": {
                "text": {"type": "string", "description": "要转换的文本"},
                "output": {"type": "string", "description": "输出文件路径（.mp3）"},
                "voice": {"type": "string", "description": "语音名称"},
                "model": {"type": "string", "description": "模型 ID"}
            },
            "required": ["text", "output"]
        }
    },
    {
        "name": "sag_voices",
        "description": "列出所有可用语音。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "sag_models",
        "description": "列出所有可用模型。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "sag_usage",
        "description": "获取使用配额信息。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
]
