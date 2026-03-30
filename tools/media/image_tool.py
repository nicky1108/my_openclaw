"""
图片分析工具
通过 vision LLM 理解图片内容
支持：本地文件路径，支持 JPEG/PNG/GIF/WEBP
超过 5MB 自动用 Pillow 压缩
"""

import base64  # 用于 Base64 编码图片数据
import mimetypes  # 用于根据文件扩展名推断 MIME 类型
import io  # 用于内存中的字节流操作
from pathlib import Path  # 用于跨平台路径处理
from typing import Optional  # 类型注解支持

# Pillow 用于图片压缩，避免 token 超限
try:
    from PIL import Image  # Python Imaging Library，图片处理库
    _PILLOW_AVAILABLE = True  # 标记 Pillow 是否可用
except ImportError:
    _PILLOW_AVAILABLE = False  # Pillow 未安装，后续会优雅降级

# 超过此大小的图片自动压缩（单位：MB）
MAX_IMAGE_SIZE_MB = 5

# 支持的图片格式（MIME 类型）
SUPPORTED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}


def _prepare_image(path) -> tuple:
    """
    读取图片文件，超过 MAX_IMAGE_SIZE_MB 则用 Pillow 压缩
    接受 Path 对象或字符串路径
    返回 (base64字符串, media_type字符串)
    """
    # 确保 path 是 Path 对象
    if isinstance(path, str):
        path = Path(path)
    """
    读取图片文件，超过 MAX_IMAGE_SIZE_MB 则用 Pillow 压缩
    返回 (base64字符串, media_type字符串)
    """
    # 推断 MIME 类型（根据文件扩展名）
    media_type, _ = mimetypes.guess_type(str(path))
    if media_type not in SUPPORTED_IMAGE_TYPES:
        # 不支持的格式，强制转为 JPEG
        media_type = "image/jpeg"

    # 检查文件大小（字节转 MB）
    size_mb = path.stat().st_size / (1024 * 1024)

    if size_mb > MAX_IMAGE_SIZE_MB:
        # 超出大小限制，用 Pillow 压缩
        if not _PILLOW_AVAILABLE:
            raise ImportError("图片超出大小限制但未安装 pillow，请 pip install pillow")
        img = Image.open(path)  # 打开图片文件
        img = img.convert("RGB")  # 统一转为 RGB，避免 RGBA 格式不兼容
        buffer = io.BytesIO()  # 创建内存字节流，避免写临时文件
        # 根据原始大小动态计算压缩质量（越大越低质量）
        quality = max(30, int(85 - (size_mb - MAX_IMAGE_SIZE_MB) * 10))
        img.save(buffer, format="JPEG", quality=quality)  # 保存为 JPEG 格式
        image_bytes = buffer.getvalue()  # 获取压缩后的字节数据
        media_type = "image/jpeg"  # 压缩后统一为 JPEG
    else:
        # 直接读取文件字节
        image_bytes = path.read_bytes()

    # Base64 编码，LLM API 要求图片以 base64 字符串传入
    image_b64 = base64.standard_b64encode(image_bytes).decode("utf-8")
    return image_b64, media_type


async def media_analyze_image(
    image_path: str,
    question: str = "请描述这张图片的内容",
    llm_client=None
) -> dict:
    """
    分析图片内容
    :param image_path: 图片文件的绝对路径
    :param question:   对图片的提问
    :param llm_client: LLM 客户端（外部注入，避免循环 import）
    :return: {"ok": bool, "result": str, "error": str}
    """
    if llm_client is None:
        return {"ok": False, "error": "llm_client 未注入，无法调用 vision LLM"}

    try:
        path = Path(image_path)
        if not path.exists():
            # 文件不存在，直接返回错误，不抛异常
            return {"ok": False, "error": f"文件不存在: {image_path}"}

        # 准备图片数据（base64 编码 + 媒体类型）
        image_b64, media_type = _prepare_image(path)

        # 构造 Anthropic Claude 多模态消息格式
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": question},
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": media_type,
                        "data": image_b64
                    }
                }
            ]
        }]

        # 调用 vision LLM 分析
        response = await llm_client.call(messages=messages)
        return {"ok": True, "result": response.content}

    except Exception as e:
        return {"ok": False, "error": str(e)}


# Skill 注册格式
SKILL_HANDLERS = {
    "media_analyze_image": media_analyze_image,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "media_analyze_image",
        "description": "分析图片内容。可描述图片、回答关于图片的问题、提取图片中的文字（OCR）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "image_path": {
                    "type": "string",
                    "description": "图片文件的绝对路径，支持 JPEG/PNG/GIF/WEBP"
                },
                "question": {
                    "type": "string",
                    "description": "对图片的提问，如「描述内容」「提取文字」「识别品牌」等",
                    "default": "请描述这张图片的内容"
                }
            },
            "required": ["image_path"]
        }
    }
]
