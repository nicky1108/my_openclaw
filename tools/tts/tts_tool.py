"""
TTS 统一工具入口
对外暴露 tts_speak 和 tts_synthesize_file 两个工具
内部自动选择最优引擎（Edge TTS > 系统 TTS）
"""

import os  # 用于执行播放命令
import shutil  # 用于检查播放器是否存在
from pathlib import Path  # 用于路径处理
from typing import Optional  # 类型注解支持

# ── 引擎可用性检测（懒加载，只检测一次）──
_edge_tts_ok: Optional[bool] = None  # 缓存检测结果，避免重复 import

def _can_use_edge_tts() -> bool:
    """检测 edge-tts 是否已安装，结果缓存"""
    global _edge_tts_ok
    if _edge_tts_ok is None:
        try:
            import edge_tts  # 尝试导入
            _edge_tts_ok = True  # 导入成功，标记可用
        except ImportError:
            _edge_tts_ok = False  # 导入失败，标记不可用
    return _edge_tts_ok


async def _get_tts_result(
    text: str,
    output_path: str,
    voice: str,
    rate: str
) -> dict:
    """
    内部函数：根据可用性选择 TTS 引擎，统一调用入口
    优先 Edge TTS，不可用时降级系统 TTS
    """
    if _can_use_edge_tts():
        # Edge TTS 可用 → 高质量
        from tools.tts.edge_tts_engine import synthesize as edge_synth
        result = await edge_synth(text=text, output_path=output_path, voice=voice, rate=rate)
    else:
        # 降级到系统 TTS
        from tools.tts.system_tts_engine import synthesize as sys_synth
        result = await sys_synth(text=text, output_path=output_path)

    return result


def _play_audio(file_path: str):
    """
    本地播放音频文件
    macOS: afplay（内置），Linux: mpg123/aplay
    """
    if shutil.which("afplay"):
        # macOS 内置播放器，支持 MP3/AIFF/WAV
        os.system(f"afplay '{file_path}'")
    elif shutil.which("mpg123"):
        # Linux MP3 播放（需安装：apt install mpg123）
        os.system(f"mpg123 -q '{file_path}'")
    elif shutil.which("aplay"):
        # Linux WAV 播放（alsa-utils 自带）
        os.system(f"aplay -q '{file_path}'")
    else:
        # 无可用播放器，静默跳过（不报错）
        pass


async def tts_speak(
    text: str,
    voice: str = "zh-CN-XiaoxiaoNeural",
    play: bool = True
) -> dict:
    """
    文字转语音，并（可选）立即在本地播放
    :param text:  要转换的文字内容
    :param voice: 声音角色（Edge TTS Neural 声音名，或 "zh-female"/"zh-male" 等别名）
    :param play:  是否立即播放（True=播放，False=只生成文件）
    :return: {ok, path, engine, error}
    """
    # 使用固定的临时文件路径（单次播放不需要永久保存）
    output_path = "/tmp/myoc_tts_speak.mp3"

    # 调用 TTS 引擎生成文件
    result = await _get_tts_result(
        text=text,
        output_path=output_path,
        voice=voice,
        rate="+0%"  # tts_speak 使用正常语速
    )

    if not result["ok"]:
        return result

    # 播放生成的音频文件
    if play:
        _play_audio(result["path"])

    return result


async def tts_synthesize_file(
    text: str,
    output_path: str,
    voice: str = "zh-CN-XiaoxiaoNeural",
    rate: str = "+0%"
) -> dict:
    """
    文字转语音，保存到指定文件（不自动播放）
    适用于：渠道发送语音消息、批量生成语音文件
    :param text:        要转换的文字
    :param output_path: 输出文件绝对路径（建议 .mp3 扩展名）
    :param voice:       声音角色
    :param rate:        语速（"+20%"=快20%，"-20%"=慢20%）
    :return: {ok, path, engine, error}
    """
    # 确保输出目录存在
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    # 调用 TTS 引擎
    return await _get_tts_result(
        text=text,
        output_path=output_path,
        voice=voice,
        rate=rate
    )


# ── Skill 注册 ──
SKILL_HANDLERS = {
    "tts_speak":           tts_speak,
    "tts_synthesize_file": tts_synthesize_file,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "tts_speak",
        "description": "文字转语音并立即播放（适合 CLI 场景）。Agent 可用此工具朗读回复或播报信息。",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "要转换为语音的文字内容"
                },
                "voice": {
                    "type": "string",
                    "description": "声音角色。中文女声='zh-CN-XiaoxiaoNeural'，中文男声='zh-CN-YunxiNeural'，或用别名 'zh-female'/'zh-male'",
                    "default": "zh-CN-XiaoxiaoNeural"
                },
                "play": {
                    "type": "boolean",
                    "description": "是否立即播放，默认 true",
                    "default": True
                }
            },
            "required": ["text"]
        }
    },
    {
        "name": "tts_synthesize_file",
        "description": "文字转语音，保存为音频文件（不播放）。可用于发送语音消息或生成语音文件。",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "要转换为语音的文字"
                },
                "output_path": {
                    "type": "string",
                    "description": "输出文件绝对路径，如 /tmp/reply.mp3"
                },
                "voice": {
                    "type": "string",
                    "description": "声音角色，默认中文女声",
                    "default": "zh-CN-XiaoxiaoNeural"
                },
                "rate": {
                    "type": "string",
                    "description": "语速调整，如 '+20%'（快20%）或 '-20%'（慢20%）",
                    "default": "+0%"
                }
            },
            "required": ["text", "output_path"]
        }
    }
]
