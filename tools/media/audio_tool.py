"""
音频转文字工具（语音识别）
基于 faster-whisper，在本地 CPU 上运行，无需 API Key
支持：MP3/WAV/M4A/OGG/FLAC 等常见格式
"""

from pathlib import Path  # 用于路径处理
from typing import Optional  # 类型注解支持

# faster-whisper 延迟加载：仅在首次调用时加载模型（约 5 秒）
# 避免启动时就占用大量内存
_whisper_model = None  # 全局缓存，避免重复加载
_whisper_available = True  # 标记是否可用，import 失败后置 False

try:
    from faster_whisper import WhisperModel  # 检查是否已安装
except ImportError:
    _whisper_available = False  # faster-whisper 未安装


def _get_whisper_model():
    """
    懒加载 Whisper 模型
    base 模型约 140MB，首次下载后缓存到 ~/.cache/huggingface/
    int8 量化模式可在普通 CPU 上快速运行
    """
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel
        # base 模型：速度快，准确度中等；如需更高准确度可改为 "medium"
        _whisper_model = WhisperModel(
            "base",
            device="cpu",           # 使用 CPU（不需要 GPU）
            compute_type="int8"     # int8 量化，速度更快，内存更省
        )
    return _whisper_model


async def media_transcribe_audio(
    audio_path: str,
    language: Optional[str] = None  # None = 自动检测语言
) -> dict:
    """
    音频转文字（语音识别）
    :param audio_path: 音频文件的绝对路径
    :param language:   语言代码（"zh"=中文, "en"=英文, None=自动检测）
    :return: {"ok": bool, "text": str, "language": str, "duration_s": float, "error": str}
    """
    if not _whisper_available:
        return {"ok": False, "error": "未安装 faster-whisper，请运行：pip install faster-whisper"}

    try:
        path = Path(audio_path)
        if not path.exists():
            return {"ok": False, "error": f"文件不存在: {audio_path}"}

        model = _get_whisper_model()

        # 语音转文字（返回生成器 segments + 元数据 info）
        segments, info = model.transcribe(
            audio_path,
            language=language,   # None 时自动检测，会额外消耗约 1 秒
            beam_size=5          # beam search 宽度，越大越准确但越慢
        )

        # 遍历生成器，拼接所有分段文字
        # segments 是生成器（懒求值），必须遍历才能得到结果
        text_parts = []
        for segment in segments:
            text_parts.append(segment.text.strip())
        text = " ".join(text_parts)

        return {
            "ok": True,
            "text": text,
            "language": info.language,             # 检测到或指定的语言代码
            "duration_s": round(info.duration, 1)  # 音频时长（秒，保留一位小数）
        }

    except Exception as e:
        return {"ok": False, "error": str(e)}


SKILL_HANDLERS = {
    "media_transcribe_audio": media_transcribe_audio,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "media_transcribe_audio",
        "description": "音频转文字（语音识别）。支持 MP3/WAV/M4A 等格式，自动检测语言，本地运行无需 API Key。",
        "input_schema": {
            "type": "object",
            "properties": {
                "audio_path": {
                    "type": "string",
                    "description": "音频文件的绝对路径，支持 mp3/wav/m4a/ogg/flac"
                },
                "language": {
                    "type": "string",
                    "description": "语言代码（可选）：zh=中文, en=英文, ja=日文，不填则自动检测"
                }
            },
            "required": ["audio_path"]
        }
    }
]
