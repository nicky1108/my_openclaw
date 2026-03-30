"""
tools/image_generate.py — AI 图像生成工具

支持多种图像生成后端：
  - OpenAI DALL-E 3
  - Stability AI (Stable Diffusion)
  - 智谱 CogView
  - 阿里通义万象

配置方式：在 config.json 的 image_generation 配置段设置后端和 API Key
"""

import asyncio
import base64
import json
import logging
import os
import time
from typing import Any, Dict, Optional
import httpx

logger = logging.getLogger(__name__)

# 默认配置
DEFAULT_TIMEOUT = 60  # 图像生成较慢，默认 60 秒超时
DEFAULT_SIZE = "1024x1024"
DEFAULT_MODEL = "dall-e-3"


# ── 工具 Schema ──────────────────────────────────────────────────────────────

SKILL_TOOL_SCHEMAS = [
    {
        "name": "image_generate",
        "description": (
            "使用 AI 生成图像。"
            "支持 DALL-E 3、Stable Diffusion 等后端。"
            "生成的图片会保存到指定路径或返回 base64 数据。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "图像描述提示词，支持中英文"
                },
                "size": {
                    "type": "string",
                    "description": "图像尺寸，如 1024x1024、512x512、1792x1024",
                    "default": "1024x1024"
                },
                "style": {
                    "type": "string",
                    "description": "风格：vivid（生动）、natural（自然）",
                    "default": "vivid"
                },
                "save_path": {
                    "type": "string",
                    "description": "保存路径（可选），如 ./output/image.png"
                },
                "model": {
                    "type": "string",
                    "description": "模型名称：dall-e-3、dall-e-2、stable-diffusion 等",
                    "default": "dall-e-3"
                }
            },
            "required": ["prompt"]
        }
    }
]


# ── 后端实现 ────────────────────────────────────────────────────────────────

async def _generate_with_openai(
    prompt: str,
    size: str = "1024x1024",
    style: str = "vivid",
    model: str = "dall-e-3",
    api_key: str = None,
    base_url: str = None,
) -> Dict[str, Any]:
    """使用 OpenAI DALL-E 生成图像"""
    if not api_key:
        return {"success": False, "error": "未配置 OPENAI_API_KEY"}

    url = base_url or "https://api.openai.com/v1/images/generations"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": model,
        "prompt": prompt,
        "n": 1,
        "size": size,
        "quality": "standard",
        "response_format": "b64_json"  # 返回 base64
    }

    if style and model == "dall-e-3":
        payload["style"] = style

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        try:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

            if "data" in data and len(data["data"]) > 0:
                image_data = data["data"][0]
                b64 = image_data.get("b64_json")
                revised_prompt = image_data.get("revised_prompt", prompt)
                return {
                    "success": True,
                    "base64": b64,
                    "revised_prompt": revised_prompt,
                    "model": model,
                    "size": size
                }
            else:
                return {"success": False, "error": f"API 返回格式异常: {data}"}

        except httpx.HTTPStatusError as e:
            return {"success": False, "error": f"API 错误 ({e.response.status_code}): {e.response.text}"}
        except Exception as e:
            return {"success": False, "error": f"请求失败: {e}"}


async def _generate_with_zhipu(
    prompt: str,
    size: str = "1024x1024",
    api_key: str = None,
) -> Dict[str, Any]:
    """使用智谱 CogView 生成图像"""
    if not api_key:
        return {"success": False, "error": "未配置 ZHIPU_API_KEY"}

    url = "https://open.bigmodel.cn/api/paas/v4/images/generations"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    # 智谱的尺寸格式不同
    size_map = {
        "1024x1024": "1024x1024",
        "512x512": "512x512",
        "768x768": "768x768",
    }

    payload = {
        "model": "cogview-3-plus",
        "prompt": prompt,
        "size": size_map.get(size, "1024x1024"),
    }

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        try:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

            if "data" in data and len(data["data"]) > 0:
                image_data = data["data"][0]
                # 智谱返回 URL，需要下载后转 base64
                image_url = image_data.get("url")
                if image_url:
                    img_response = await client.get(image_url)
                    b64 = base64.b64encode(img_response.content).decode()
                    return {
                        "success": True,
                        "base64": b64,
                        "url": image_url,
                        "model": "cogview-3-plus",
                        "size": size
                    }
                return {"success": False, "error": "未返回图像 URL"}
            else:
                return {"success": False, "error": f"API 返回格式异常: {data}"}

        except httpx.HTTPStatusError as e:
            return {"success": False, "error": f"API 错误 ({e.response.status_code}): {e.response.text}"}
        except Exception as e:
            return {"success": False, "error": f"请求失败: {e}"}


async def _generate_with_stability(
    prompt: str,
    size: str = "1024x1024",
    api_key: str = None,
) -> Dict[str, Any]:
    """使用 Stability AI 生成图像"""
    if not api_key:
        return {"success": False, "error": "未配置 STABILITY_API_KEY"}

    # 解析尺寸
    try:
        width, height = map(int, size.lower().split("x"))
    except ValueError:
        width, height = 1024, 1024

    url = "https://api.stability.ai/v1/generation/stable-diffusion-xl-1024-v1-0/text-to-image"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    payload = {
        "text_prompts": [{"text": prompt}],
        "cfg_scale": 7,
        "height": height,
        "width": width,
        "steps": 30,
        "samples": 1,
    }

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        try:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

            if "artifacts" in data and len(data["artifacts"]) > 0:
                artifact = data["artifacts"][0]
                b64 = artifact.get("base64")
                return {
                    "success": True,
                    "base64": b64,
                    "model": "stable-diffusion-xl",
                    "size": size
                }
            else:
                return {"success": False, "error": f"API 返回格式异常: {data}"}

        except httpx.HTTPStatusError as e:
            return {"success": False, "error": f"API 错误 ({e.response.status_code}): {e.response.text}"}
        except Exception as e:
            return {"success": False, "error": f"请求失败: {e}"}


def _get_image_config() -> Dict[str, Any]:
    """从环境变量或配置文件读取图像生成配置"""
    config = {
        "backend": os.getenv("IMAGE_BACKEND", "openai"),
        "api_key": os.getenv("OPENAI_API_KEY") or os.getenv("IMAGE_API_KEY"),
        "base_url": os.getenv("OPENAI_BASE_URL") or os.getenv("IMAGE_BASE_URL"),
    }

    # 支持不同的后端使用不同的 API Key
    backend = config["backend"].lower()
    if backend == "zhipu":
        config["api_key"] = os.getenv("ZHIPU_API_KEY") or config["api_key"]
    elif backend == "stability":
        config["api_key"] = os.getenv("STABILITY_API_KEY") or config["api_key"]

    return config


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def image_generate_handler(args: dict, base_dir: str = "") -> str:
    """
    image_generate：使用 AI 生成图像。
    """
    prompt = args.get("prompt", "")
    size = args.get("size", DEFAULT_SIZE)
    style = args.get("style", "vivid")
    model = args.get("model", DEFAULT_MODEL)
    save_path = args.get("save_path")

    if not prompt:
        return json.dumps({
            "success": False,
            "error": "缺少 prompt 参数"
        }, ensure_ascii=False)

    # 获取配置
    config = _get_image_config()
    backend = config.get("backend", "openai").lower()
    api_key = config.get("api_key")
    base_url = config.get("base_url")

    # 根据后端选择生成方法
    if backend == "zhipu":
        result = await _generate_with_zhipu(prompt, size, api_key)
    elif backend == "stability":
        result = await _generate_with_stability(prompt, size, api_key)
    else:  # 默认使用 OpenAI
        result = await _generate_with_openai(
            prompt, size, style, model, api_key, base_url
        )

    if not result.get("success"):
        return json.dumps(result, ensure_ascii=False)

    # 保存到文件（如果指定了路径）
    if save_path and result.get("base64"):
        try:
            # 支持相对路径
            if not os.path.isabs(save_path):
                if base_dir:
                    save_path = os.path.join(base_dir, save_path)
                else:
                    save_path = os.path.abspath(save_path)

            # 创建目录
            os.makedirs(os.path.dirname(save_path), exist_ok=True)

            # 解码并保存
            image_bytes = base64.b64decode(result["base64"])
            with open(save_path, "wb") as f:
                f.write(image_bytes)

            result["saved_to"] = save_path
            logger.info(f"[image_generate] 图像已保存到 {save_path}")

        except Exception as e:
            result["save_error"] = f"保存失败: {e}"

    # 返回结果（不包含完整 base64，太大）
    output = {
        "success": True,
        "model": result.get("model"),
        "size": result.get("size"),
        "revised_prompt": result.get("revised_prompt", prompt),
        "saved_to": result.get("saved_to"),
        "url": result.get("url"),
        "base64_length": len(result.get("base64", "")) if result.get("base64") else 0,
        "note": "图像已生成，如需 base64 数据请查看 base64_length"
    }

    return json.dumps(output, ensure_ascii=False, indent=2)


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "image_generate": image_generate_handler,
}
