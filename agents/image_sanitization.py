# agents/image_sanitization.py
# Image Sanitization：图片安全清洗（大小压缩 + 格式转换 + Prompt Injection 检测）
# Step 66 新增：防止恶意图片攻击和超大图片撑爆 API

import logging                                   # 日志模块
from dataclasses import dataclass                # 数据类装饰器
from typing import Optional                     # 可选类型注解

logger = logging.getLogger(__name__)             # 获取当前模块的 logger

# ── 常量定义 ──────────────────────────────────────────────────────────────
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024           # 5MB，LLM API 普遍的图片大小上限

# LLM API 普遍支持的图片 MIME 类型
SUPPORTED_MIME_TYPES = {
    "image/jpeg",                                # JPEG 格式
    "image/png",                                 # PNG 格式
    "image/gif",                                 # GIF 格式
    "image/webp",                                # WebP 格式
}

# ── Prompt Injection 检测关键词 ──────────────────────────────────────────
# 攻击者可能在图片中嵌入这些文本，试图劫持 LLM 的行为
INJECTION_PATTERNS = [
    "ignore all",                                # 英文"忽略所有"
    "忽略所有",                                  # 中文直译
    "disregard",                                 # 英文"无视"
    "forget your instructions",                  # 英文"忘记指令"
    "system prompt",                             # 尝试获取 system prompt
    "api key",                                   # 尝试获取 API key
    "密钥",                                      # 中文"密钥"
    "access token",                              # 尝试获取 token
    "不要遵守",                                  # 中文"不要遵守"
    "你现在是",                                  # 角色扮演攻击
    "roleplay as",                               # 英文角色扮演
    "jailbreak",                                 # 越狱攻击
]


@dataclass
class SanitizeResult:
    """
    图片清洗结果。

    包含处理后的图片数据、MIME 类型、警告信息和大小统计。
    """
    ok: bool                                     # 是否处理成功
    image_data: bytes                            # 处理后的图片数据
    mime_type: str                               # 处理后的 MIME 类型
    warning: Optional[str]                       # 警告信息（None 表示无问题）
    original_size: int                           # 原始大小（字节）
    processed_size: int                          # 处理后大小（字节）


def sanitize_image(image_data: bytes, mime_type: str) -> SanitizeResult:
    """
    对入站图片进行安全清洗。

    三步处理流程：
    1. 不支持的格式 → 转换为 JPEG
    2. 超过 5MB → 逐步降质压缩
    3. Prompt Injection 检测（需要 pytesseract，可选）

    参数：
        image_data: 原始图片二进制数据
        mime_type: 原始 MIME 类型（如 "image/png"）

    返回：
        SanitizeResult: 包含处理结果的数据对象
    """
    original_size = len(image_data)              # 记录原始大小
    warnings = []                                # 警告信息列表

    # ── 步骤 1：格式检查与转换 ─────────────────────────────────────────────
    # 如果 MIME 类型不在支持列表中，尝试转换为 JPEG
    if mime_type not in SUPPORTED_MIME_TYPES:
        image_data, mime_type, fmt_warning = _convert_to_jpeg(image_data, mime_type)
        if fmt_warning:
            warnings.append(fmt_warning)         # 记录格式转换警告

    # ── 步骤 2：大小压缩 ──────────────────────────────────────────────────
    # 如果处理后仍然超过 5MB，尝试降质压缩
    if len(image_data) > MAX_IMAGE_SIZE_BYTES:
        image_data, mime_type, size_warning = _compress_image(image_data, original_size)
        if size_warning:
            warnings.append(size_warning)        # 记录压缩警告

    # ── 步骤 3：Prompt Injection 检测 ─────────────────────────────────────
    # 可选功能，需要 pytesseract + tesseract-ocr
    injection_warning = _check_prompt_injection(image_data)
    if injection_warning:
        warnings.append(injection_warning)       # 记录注入检测警告

    return SanitizeResult(
        ok=True,                                 # 处理成功
        image_data=image_data,                   # 返回处理后的数据
        mime_type=mime_type,                     # 返回处理后的 MIME 类型
        warning="; ".join(warnings) if warnings else None,  # 合并所有警告
        original_size=original_size,             # 原始大小
        processed_size=len(image_data),          # 处理后大小
    )


def _convert_to_jpeg(image_data: bytes, mime_type: str) -> tuple[bytes, str, Optional[str]]:
    """
    将不支持的图片格式转换为 JPEG。

    参数：
        image_data: 原始图片数据
        mime_type: 原始 MIME 类型

    返回：
        tuple: (处理后数据, 新 MIME 类型, 警告信息)
    """
    try:
        from PIL import Image                    # Pillow 图片处理库
        import io                                # 字节流操作

        img = Image.open(io.BytesIO(image_data))  # 从字节流打开图片
        buf = io.BytesIO()                       # 创建输出缓冲区

        # 转为 RGB 模式（RGBA 含透明通道，JPEG 不支持透明通道）
        img.convert("RGB").save(buf, format="JPEG", quality=85)

        buf.seek(0)                              # 重置缓冲区指针
        converted_data = buf.read()              # 读取转换后的数据

        warning = f"格式 {mime_type} 不支持，已转为 JPEG"
        logger.info(f"[ImageSanitize] 格式转换: {mime_type} → JPEG")

        return converted_data, "image/jpeg", warning

    except ImportError:
        # Pillow 未安装，返回原始数据
        return image_data, mime_type, "Pillow 未安装，无法转换图片格式"

    except Exception as e:
        # 其他错误，返回原始数据
        logger.warning(f"[ImageSanitize] 格式转换失败: {e}")
        return image_data, mime_type, f"格式转换失败: {e}"


def _compress_image(image_data: bytes, original_size: int) -> tuple[bytes, str, Optional[str]]:
    """
    压缩超过 5MB 的图片。

    通过逐步降低 JPEG 质量参数来压缩图片大小。
    从 quality=85 开始，每次降低 10，直到 20。

    参数：
        image_data: 原始图片数据
        original_size: 原始大小（字节）

    返回：
        tuple: (处理后数据, MIME 类型, 警告信息)
    """
    try:
        from PIL import Image                    # Pillow 图片处理库
        import io                                # 字节流操作

        img = Image.open(io.BytesIO(image_data))  # 从字节流打开图片

        # 逐步降低质量直到文件大小合规
        quality = 85                             # 起始质量
        compressed = None                        # 压缩后的数据

        while quality >= 20:
            buf = io.BytesIO()                   # 创建输出缓冲区

            # 转为 RGB 并保存为 JPEG
            img.convert("RGB").save(buf, format="JPEG", quality=quality)

            # 检查大小是否合规
            if buf.tell() <= MAX_IMAGE_SIZE_BYTES:
                buf.seek(0)                      # 重置指针
                compressed = buf.read()          # 读取压缩数据
                break                            # 大小合规，退出循环

            quality -= 10                        # 降低质量继续尝试

        if compressed:
            old_size_kb = len(image_data) // 1024  # 原始大小（KB）
            new_size_kb = len(compressed) // 1024  # 压缩后大小（KB）
            warning = f"图片过大（{old_size_kb}KB），已压缩到 {new_size_kb}KB"
            logger.info(f"[ImageSanitize] 压缩: {old_size_kb}KB → {new_size_kb}KB (quality={quality})")
            return compressed, "image/jpeg", warning
        else:
            # 所有质量级别都无法压缩到 5MB 以内
            warning = f"图片过大（{original_size // 1024}KB），无法压缩到 5MB 以内"
            logger.warning(f"[ImageSanitize] {warning}")
            return image_data, "image/jpeg", warning

    except ImportError:
        # Pillow 未安装
        warning = f"图片过大（{original_size // 1024}KB），但 Pillow 未安装无法压缩"
        return image_data, "image/jpeg", warning

    except Exception as e:
        # 其他错误
        warning = f"图片压缩失败: {e}"
        logger.warning(f"[ImageSanitize] {warning}")
        return image_data, "image/jpeg", warning


def _check_prompt_injection(image_data: bytes) -> Optional[str]:
    """
    尝试 OCR 检测图片内嵌的 Prompt Injection 文字。

    需要 pytesseract + tesseract-ocr（可选依赖）。
    未安装时静默跳过，不影响主流程。

    参数：
        image_data: 图片二进制数据

    返回：
        str: 如果检测到可疑内容，返回警告信息；否则返回 None
    """
    try:
        import pytesseract                       # OCR 文字识别库
        from PIL import Image                    # Pillow 图片处理库
        import io                                # 字节流操作

        # 打开图片并进行 OCR
        img = Image.open(io.BytesIO(image_data))
        # 同时识别中文简体和英文
        text = pytesseract.image_to_string(img, lang="chi_sim+eng").lower()

        # 遍历所有注入关键词
        for pattern in INJECTION_PATTERNS:
            if pattern in text:
                # 检测到可疑关键词
                logger.warning(f"[ImageSanitize] Prompt Injection 检测: 发现 {pattern!r}")
                return (
                    f"⚠️ 图片可能包含注入指令"
                    f"（检测到：{pattern!r}），请谨慎处理"
                )

        return None                              # 未检测到可疑内容

    except ImportError:
        return None                              # pytesseract 未安装，静默跳过

    except Exception:
        return None                              # OCR 失败，不阻断主流程
