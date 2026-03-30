"""
skills/gemini/tools.py — Google Gemini 模型调用工具

封装 Gemini API，支持文本生成、对话等功能。
"""

import asyncio
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

# 缓存客户端
_gemini_client = None


def _get_gemini_client():
    """获取 Gemini 客户端"""
    global _gemini_client
    if _gemini_client is not None:
        return _gemini_client

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None

    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        _gemini_client = genai
        return _gemini_client
    except ImportError:
        logger.warning("google-generativeai 未安装，请运行: pip install google-generativeai")
        return None


async def gemini_chat_handler(params: dict) -> dict:
    """发送消息到 Gemini 模型"""
    message = params.get("message")
    model_name = params.get("model", "gemini-1.5-flash")
    system_prompt = params.get("system_prompt")
    history = params.get("history", [])

    if not message:
        return {"success": False, "error": "缺少消息内容 (message)"}

    genai = _get_gemini_client()
    if genai is None:
        return {
            "success": False,
            "error": "Gemini 未配置。请设置 GEMINI_API_KEY 环境变量并安装: pip install google-generativeai"
        }

    try:
        # 在线程池中运行同步 API
        def _chat():
            model = genai.GenerativeModel(
                model_name,
                system_instruction=system_prompt if system_prompt else None
            )

            # 转换历史格式
            chat_history = []
            for h in history:
                role = h.get("role", "user")
                content = h.get("content", "")
                chat_history.append({
                    "role": "user" if role == "user" else "model",
                    "parts": [content]
                })

            chat = model.start_chat(history=chat_history if chat_history else None)
            response = chat.send_message(message)
            return response.text

        loop = asyncio.get_event_loop()
        response_text = await loop.run_in_executor(None, _chat)

        return {
            "success": True,
            "data": {
                "response": response_text,
                "model": model_name,
                "message_length": len(message)
            }
        }
    except Exception as e:
        logger.error(f"Gemini chat error: {e}")
        return {"success": False, "error": str(e)}


async def gemini_generate_handler(params: dict) -> dict:
    """使用 Gemini 生成内容"""
    prompt = params.get("prompt")
    model_name = params.get("model", "gemini-1.5-flash")
    max_tokens = params.get("max_tokens", 2048)
    temperature = params.get("temperature", 0.7)

    if not prompt:
        return {"success": False, "error": "缺少提示词 (prompt)"}

    genai = _get_gemini_client()
    if genai is None:
        return {
            "success": False,
            "error": "Gemini 未配置。请设置 GEMINI_API_KEY 环境变量并安装: pip install google-generativeai"
        }

    try:
        def _generate():
            model = genai.GenerativeModel(model_name)
            generation_config = genai.types.GenerationConfig(
                max_output_tokens=max_tokens,
                temperature=temperature
            )
            response = model.generate_content(
                prompt,
                generation_config=generation_config
            )
            return response.text

        loop = asyncio.get_event_loop()
        response_text = await loop.run_in_executor(None, _generate)

        return {
            "success": True,
            "data": {
                "text": response_text,
                "model": model_name,
                "prompt_length": len(prompt)
            }
        }
    except Exception as e:
        logger.error(f"Gemini generate error: {e}")
        return {"success": False, "error": str(e)}


async def gemini_models_handler(params: dict) -> dict:
    """列出可用的 Gemini 模型"""
    genai = _get_gemini_client()
    if genai is None:
        return {
            "success": False,
            "error": "Gemini 未配置。请设置 GEMINI_API_KEY 环境变量并安装: pip install google-generativeai"
        }

    try:
        def _list_models():
            models = []
            for m in genai.list_models():
                if "generateContent" in m.supported_generation_methods:
                    models.append({
                        "name": m.name,
                        "display_name": m.display_name,
                        "description": m.description[:200] if m.description else "",
                        "input_token_limit": m.input_token_limit,
                        "output_token_limit": m.output_token_limit,
                    })
            return models

        loop = asyncio.get_event_loop()
        models = await loop.run_in_executor(None, _list_models)

        return {
            "success": True,
            "data": {
                "models": models,
                "count": len(models)
            }
        }
    except Exception as e:
        logger.error(f"Gemini list models error: {e}")
        return {"success": False, "error": str(e)}


async def gemini_count_tokens_handler(params: dict) -> dict:
    """计算文本的 token 数量"""
    text = params.get("text")
    model_name = params.get("model", "gemini-1.5-flash")

    if not text:
        return {"success": False, "error": "缺少文本内容 (text)"}

    genai = _get_gemini_client()
    if genai is None:
        return {
            "success": False,
            "error": "Gemini 未配置。请设置 GEMINI_API_KEY 环境变量"
        }

    try:
        def _count():
            model = genai.GenerativeModel(model_name)
            result = model.count_tokens(text)
            return result.total_tokens

        loop = asyncio.get_event_loop()
        token_count = await loop.run_in_executor(None, _count)

        return {
            "success": True,
            "data": {
                "token_count": token_count,
                "text_length": len(text),
                "model": model_name
            }
        }
    except Exception as e:
        logger.error(f"Gemini count tokens error: {e}")
        return {"success": False, "error": str(e)}


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "gemini_chat": gemini_chat_handler,
    "gemini_generate": gemini_generate_handler,
    "gemini_models": gemini_models_handler,
    "gemini_count_tokens": gemini_count_tokens_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "gemini_chat",
        "description": "发送消息到 Gemini 模型进行对话。",
        "parameters": {
            "properties": {
                "message": {"type": "string", "description": "发送的消息内容"},
                "model": {"type": "string", "description": "模型名称（默认 gemini-1.5-flash）"},
                "system_prompt": {"type": "string", "description": "系统提示词（可选）"},
                "history": {"type": "array", "description": "对话历史，格式 [{role, content}]"}
            },
            "required": ["message"]
        }
    },
    {
        "name": "gemini_generate",
        "description": "使用 Gemini 生成文本内容。",
        "parameters": {
            "properties": {
                "prompt": {"type": "string", "description": "生成提示词"},
                "model": {"type": "string", "description": "模型名称（默认 gemini-1.5-flash）"},
                "max_tokens": {"type": "integer", "description": "最大输出 token 数（默认 2048）"},
                "temperature": {"type": "number", "description": "温度参数 0-1（默认 0.7）"}
            },
            "required": ["prompt"]
        }
    },
    {
        "name": "gemini_models",
        "description": "列出所有可用的 Gemini 模型。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "gemini_count_tokens",
        "description": "计算文本的 token 数量。",
        "parameters": {
            "properties": {
                "text": {"type": "string", "description": "要计算的文本"},
                "model": {"type": "string", "description": "模型名称（默认 gemini-1.5-flash）"}
            },
            "required": ["text"]
        }
    },
]
