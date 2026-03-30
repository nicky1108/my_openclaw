"""
系统 TTS 引擎（离线降级方案）
macOS: 使用内置 say 命令，音质尚可
Linux: 使用 espeak-ng，需提前安装（apt install espeak-ng）
Windows: 未来可扩展，当前不实现
"""

import subprocess  # 用于调用系统命令
import platform  # 用于检测操作系统类型
import shutil  # 用于检查命令是否存在
import os  # 用于执行播放命令
from pathlib import Path  # 用于路径处理
from typing import Optional  # 类型注解支持


def detect_engine() -> str:
    """
    检测当前系统可用的 TTS 命令
    返回 "say"（macOS）/ "espeak-ng" / "espeak" / "none"
    """
    system = platform.system()  # 获取操作系统类型（Darwin/Linux/Windows）
    if system == "Darwin" and shutil.which("say"):
        return "say"           # macOS 内置，无需安装
    if shutil.which("espeak-ng"):
        return "espeak-ng"     # Linux 推荐版本
    if shutil.which("espeak"):
        return "espeak"        # 老版本 fallback
    return "none"              # 无可用引擎


async def synthesize(
    text: str,
    output_path: str,
    voice: Optional[str] = None,  # macOS: 声音包名（如 "Tingting"）；espeak: 语言代码（如 "zh"）
    rate: int = 180               # 语速（词/分钟），espeak 单位为字/分钟
) -> dict:
    """
    用系统 TTS 合成语音
    :param text:        要转换的文字
    :param output_path: 输出文件路径（.mp3 或 .wav）
    :param voice:       声音参数（macOS: 声音包名；espeak: 语言代码）
    :param rate:        语速（词/分钟）
    :return: {ok, path, engine, error}
    """
    engine = detect_engine()  # 检测可用引擎
    if engine == "none":
        return {
            "ok": False,
            "error": "无可用系统 TTS 引擎（建议安装 edge-tts：pip install edge-tts）"
        }

    try:
        if engine == "say":
            # macOS say 命令：输出 AIFF 格式
            # 先生成 AIFF，再用 ffmpeg 转为 MP3
            aiff_path = str(Path(output_path).with_suffix(".aiff"))

            # 构造 say 命令
            cmd = ["say", "-r", str(rate), "-o", aiff_path]
            if voice:
                cmd = ["say", "-v", voice, "-r", str(rate), "-o", aiff_path]
            cmd.append(text)  # 文字放在最后

            subprocess.run(cmd, check=True, timeout=120, capture_output=True)

            # 如果有 ffmpeg，把 AIFF 转为 MP3（更通用）
            if shutil.which("ffmpeg"):
                subprocess.run(
                    ["ffmpeg", "-i", aiff_path, output_path, "-y", "-loglevel", "quiet"],
                    check=True, timeout=30
                )
                Path(aiff_path).unlink(missing_ok=True)  # 删除临时 AIFF 文件
            else:
                # 没有 ffmpeg，直接把 AIFF 当输出（更新路径）
                output_path = aiff_path

        elif engine in ("espeak-ng", "espeak"):
            # espeak 直接输出 WAV 格式
            wav_path = str(Path(output_path).with_suffix(".wav"))
            cmd = [engine, "-s", str(rate), "-w", wav_path]
            if voice:
                cmd = [engine, "-v", voice, "-s", str(rate), "-w", wav_path]
            cmd.append(text)

            subprocess.run(cmd, check=True, timeout=120, capture_output=True)
            output_path = wav_path

        # 确认文件已生成
        if not Path(output_path).exists():
            return {"ok": False, "error": f"{engine} 文件生成失败"}

        return {"ok": True, "path": output_path, "engine": engine}

    except subprocess.CalledProcessError as e:
        return {"ok": False, "error": f"{engine} 执行失败: {e.stderr.decode() if e.stderr else str(e)}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}
