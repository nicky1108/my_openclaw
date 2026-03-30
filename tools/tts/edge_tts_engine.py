"""
Edge TTS 引擎
基于微软 Edge 浏览器的 TTS 服务，通过 edge-tts 库调用
特点：免费、无需 API Key、音质优秀、支持中英日等多语言
安装：pip install edge-tts
"""

from pathlib import Path  # 用于路径处理
from typing import Optional  # 类型注解支持

# 检查 edge-tts 是否已安装
try:
    import edge_tts  # 微软 Edge TTS Python 库
    _AVAILABLE = True  # 标记 Edge TTS 可用
except ImportError:
    _AVAILABLE = False  # 未安装时标记为不可用

# 常用中文声音角色映射
# 更多声音可以运行：edge-tts --list-voices | grep zh-CN
VOICE_ALIASES = {
    "zh-female": "zh-CN-XiaoxiaoNeural",   # 中文女声（默认，自然流畅）
    "zh-male":   "zh-CN-YunxiNeural",      # 中文男声（成熟稳重）
    "zh-soft":   "zh-CN-XiaohanNeural",    # 中文柔和女声（情感丰富）
    "en-female": "en-US-JennyNeural",      # 英文女声
    "en-male":   "en-US-GuyNeural",        # 英文男声
}


async def synthesize(
    text: str,
    output_path: str,
    voice: str = "zh-CN-XiaoxiaoNeural",
    rate: str = "+0%",       # 语速："+20%" 快20%，"-20%" 慢20%
    volume: str = "+0%"      # 音量："+10%" 大一点，"-10%" 小一点
) -> dict:
    """
    用 Edge TTS 生成语音文件
    :param text:        要转换的文字内容
    :param output_path: 输出文件路径（.mp3 格式）
    :param voice:       声音角色名称（支持别名如 "zh-female" 或完整名）
    :param rate:        语速调整（默认 +0% 即原速）
    :param volume:      音量调整（默认 +0%）
    :return: {ok, path, engine, voice, error}
    """
    if not _AVAILABLE:
        # 未安装时返回友好提示，不抛异常
        return {"ok": False, "error": "未安装 edge-tts，请运行：pip install edge-tts"}

    try:
        # 解析声音别名（用户可以输入 "zh-female" 代替完整名）
        actual_voice = VOICE_ALIASES.get(voice, voice)

        # 创建 Edge TTS 通信对象
        communicate = edge_tts.Communicate(
            text=text,
            voice=actual_voice,
            rate=rate,     # SSML rate 格式（如 "+20%"）
            volume=volume  # SSML volume 格式（如 "+0%"）
        )

        # 异步保存到文件（流式写入，支持长文本）
        await communicate.save(output_path)

        # 确认文件已生成（Edge TTS 失败时可能不报错但文件不存在）
        if not Path(output_path).exists():
            return {"ok": False, "error": "Edge TTS 文件生成失败（文件未创建）"}

        return {
            "ok": True,
            "path": output_path,
            "engine": "edge-tts",
            "voice": actual_voice
        }

    except Exception as e:
        return {"ok": False, "error": f"Edge TTS 错误: {str(e)}"}
