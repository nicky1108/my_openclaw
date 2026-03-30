"""
视频分析工具
通过 ffmpeg 均匀抽帧，再用 vision LLM 理解视频内容
依赖：ffmpeg（系统命令，需提前安装）
"""

import subprocess  # 用于调用 ffmpeg 命令
import json  # 用于解析 ffprobe 的 JSON 输出
import shutil  # 用于检查 ffmpeg 是否安装
from pathlib import Path  # 用于路径处理
from typing import Optional  # 类型注解支持


def _check_ffmpeg() -> bool:
    """检查 ffmpeg 是否已安装，返回 True/False"""
    return shutil.which("ffmpeg") is not None  # shutil.which 查找系统 PATH 中的可执行文件


def _get_video_duration(video_path: str) -> float:
    """
    用 ffprobe 获取视频时长（秒）
    ffprobe 是 ffmpeg 自带的媒体信息工具
    """
    cmd = [
        "ffprobe",
        "-v", "quiet",              # 静默模式，不输出无关信息
        "-print_format", "json",    # 输出 JSON 格式
        "-show_streams",            # 显示流信息（包含时长）
        video_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe 失败: {result.stderr}")
    info = json.loads(result.stdout)
    # 从第一个流（通常是视频流）获取时长
    for stream in info.get("streams", []):
        duration = float(stream.get("duration", 0))
        if duration > 0:
            return duration
    raise RuntimeError("无法获取视频时长")


def _extract_frames_sync(video_path: str, max_frames: int) -> list:
    """
    用 ffmpeg 均匀抽取视频关键帧，保存到临时目录
    返回帧文件路径列表（Path 对象）
    """
    # 获取视频时长
    duration = _get_video_duration(video_path)

    # 均匀计算抽帧时间点（包含首帧和尾帧）
    if max_frames == 1:
        timestamps = [duration / 2]  # 只取中间帧
    else:
        timestamps = [duration * i / (max_frames - 1) for i in range(max_frames)]

    # 临时目录，以视频文件名命名，避免多视频同时处理时冲突
    video_name = Path(video_path).stem
    tmp_dir = Path(f"/tmp/myoc_frames/{video_name}")
    tmp_dir.mkdir(parents=True, exist_ok=True)

    frames = []
    for i, ts in enumerate(timestamps):
        output_path = tmp_dir / f"frame_{i:03d}.jpg"
        # ffmpeg 命令：seek 到指定时间点，截取一帧
        cmd = [
            "ffmpeg",
            "-ss", str(ts),          # seek 到时间点（秒）
            "-i", video_path,         # 输入文件
            "-vframes", "1",          # 只截取 1 帧
            "-q:v", "3",              # 输出质量（1~31，数值越小质量越高）
            str(output_path),
            "-y",                     # 覆盖已有文件
            "-loglevel", "quiet"      # 静默模式
        ]
        result = subprocess.run(cmd, timeout=30)
        # 只保留成功截取的帧
        if result.returncode == 0 and output_path.exists():
            frames.append(output_path)

    return frames


async def media_analyze_video(
    video_path: str,
    question: str = "请描述这个视频的内容",
    max_frames: int = 8,
    llm_client=None
) -> dict:
    """
    分析视频内容
    :param video_path:  视频文件路径（支持 mp4/mov/avi/mkv 等 ffmpeg 支持的格式）
    :param question:    对视频的提问
    :param max_frames:  最多抽取的帧数（默认 8，越多越准但越贵）
    :param llm_client:  LLM 客户端
    :return: {"ok": bool, "result": str, "frames_count": int, "error": str}
    """
    if not _check_ffmpeg():
        return {"ok": False, "error": "未安装 ffmpeg，请先运行：brew install ffmpeg"}
    if llm_client is None:
        return {"ok": False, "error": "llm_client 未注入"}

    frames = []
    try:
        path = Path(video_path)
        if not path.exists():
            return {"ok": False, "error": f"文件不存在: {video_path}"}

        # 抽取视频帧（同步调用，在 event loop 中运行）
        import asyncio
        frames = await asyncio.get_event_loop().run_in_executor(
            None, _extract_frames_sync, video_path, max_frames
        )

        if not frames:
            return {"ok": False, "error": "视频帧提取失败，请检查文件是否损坏"}

        # 构造多帧消息：第一个是文字描述，后续是帧图片
        from tools.media.image_tool import _prepare_image
        content = [
            {"type": "text", "text": f"以下是视频的 {len(frames)} 个关键帧（时间均匀分布）。{question}"}
        ]
        for frame_path in frames:
            b64, media_type = _prepare_image(frame_path)
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": media_type, "data": b64}
            })

        messages = [{"role": "user", "content": content}]
        response = await llm_client.call(messages=messages)
        return {"ok": True, "result": response.content, "frames_count": len(frames)}

    except Exception as e:
        return {"ok": False, "error": str(e)}

    finally:
        # 无论成功失败，都清理临时帧文件
        if frames:
            video_name = Path(video_path).stem
            tmp_dir = Path(f"/tmp/myoc_frames/{video_name}")
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)


SKILL_HANDLERS = {
    "media_analyze_video": media_analyze_video,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "media_analyze_video",
        "description": "分析视频内容。均匀抽帧后用视觉模型理解视频，可回答关于视频内容、人物、场景的问题。需要系统安装 ffmpeg。",
        "input_schema": {
            "type": "object",
            "properties": {
                "video_path": {
                    "type": "string",
                    "description": "视频文件的绝对路径，支持 mp4/mov/avi 等格式"
                },
                "question": {
                    "type": "string",
                    "description": "对视频的提问",
                    "default": "请描述这个视频的内容"
                },
                "max_frames": {
                    "type": "integer",
                    "description": "最多抽取的帧数（默认 8，范围 1~16）",
                    "default": 8
                }
            },
            "required": ["video_path"]
        }
    }
]
