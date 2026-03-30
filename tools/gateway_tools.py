"""
tools/gateway_tools.py — 服务管理工具（OpenClaw gateway 工具对标）

提供服务管理能力：
  - gateway_restart  重启 OpenClaw 服务
  - gateway_status   查看服务状态
  - gateway_config   查看当前配置

设计要点：
  - 重启服务是危险操作，需要记录日志
  - 使用 os.execv 或 subprocess 实现重启
  - 提供优雅关闭的钩子
"""

import json
import logging
import os
import signal
import sys
import time
from typing import Any, Dict

logger = logging.getLogger(__name__)


# ── 工具 Schema ──────────────────────────────────────────────────────────────

SKILL_TOOL_SCHEMAS = [
    {
        "name": "gateway_status",
        "description": "查看 OpenClaw 服务状态，包括运行时间、版本、配置等。",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "gateway_restart",
        "description": (
            "重启 OpenClaw 服务。"
            "危险操作：会中断所有进行中的对话。"
            "仅在必要时使用，如配置更改后生效。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": "重启原因（用于日志记录）"
                },
                "delay": {
                    "type": "integer",
                    "description": "延迟多少秒后重启（默认 3 秒，给前端时间提示用户）",
                    "default": 3
                }
            },
            "required": ["reason"]
        }
    },
    {
        "name": "gateway_config",
        "description": "查看当前服务配置（非敏感信息）。",
        "parameters": {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "description": "配置段名称：llm、safe_commands、channels 等（可选，不填则返回全部）"
                }
            },
            "required": []
        }
    }
]


# ── 全局状态 ─────────────────────────────────────────────────────────────────

# 服务启动时间（在模块加载时记录）
_START_TIME = time.time()

# 重启锁（防止重复触发重启）
_restart_scheduled = False


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def gateway_status_handler(args: dict, base_dir: str = "") -> str:
    """
    gateway_status：查看服务状态。
    """
    global _START_TIME

    uptime = time.time() - _START_TIME
    hours, remainder = divmod(int(uptime), 3600)
    minutes, seconds = divmod(remainder, 60)

    # 收集系统信息
    status = {
        "success": True,
        "status": "running",
        "uptime": f"{hours}h {minutes}m {seconds}s",
        "uptime_seconds": round(uptime, 1),
        "start_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(_START_TIME)),
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "pid": os.getpid(),
        "cwd": os.getcwd(),
    }

    # 尝试获取版本信息
    try:
        import subprocess
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, cwd=os.getcwd()
        )
        if result.returncode == 0:
            status["git_commit"] = result.stdout.strip()
    except Exception:
        pass

    return json.dumps(status, ensure_ascii=False, indent=2)


async def gateway_restart_handler(args: dict, base_dir: str = "") -> str:
    """
    gateway_restart：重启服务。

    实现方式：
    1. 记录重启日志
    2. 延迟几秒（给前端时间提示）
    3. 使用 os.execv 替换当前进程
    """
    global _restart_scheduled

    if _restart_scheduled:
        return json.dumps({
            "success": False,
            "error": "重启已计划中，请勿重复触发"
        }, ensure_ascii=False)

    reason = args.get("reason", "未说明")
    delay = args.get("delay", 3)

    logger.warning(f"[gateway] 服务重启已触发，原因: {reason}，{delay} 秒后执行")

    _restart_scheduled = True

    # 返回响应给调用者
    response = {
        "success": True,
        "message": f"服务将在 {delay} 秒后重启",
        "reason": reason,
        "note": "所有进行中的对话将被中断"
    }

    # 使用异步方式延迟重启（不阻塞当前响应）
    async def do_restart():
        await asyncio.sleep(delay)

        logger.info(f"[gateway] 正在重启服务...")

        # 发送 SIGTERM 给自己，让 uvicorn 优雅关闭
        # 外部进程管理器（如 systemd、docker）会自动重启
        # 或者使用 os.execv 直接替换进程
        try:
            # 方式1：使用 execv 替换当前进程
            # 获取启动命令
            executable = sys.executable
            script = sys.argv[0]
            args = sys.argv[1:]

            logger.info(f"[gateway] 执行: {executable} {script} {' '.join(args)}")

            # 刷新日志
            for handler in logging.root.handlers:
                handler.flush()

            # 替换进程
            os.execv(executable, [executable, script] + args)

        except Exception as e:
            logger.error(f"[gateway] 重启失败: {e}")
            # 降级：发送 SIGTERM
            os.kill(os.getpid(), signal.SIGTERM)

    import asyncio
    asyncio.create_task(do_restart())

    return json.dumps(response, ensure_ascii=False, indent=2)


async def gateway_config_handler(args: dict, base_dir: str = "") -> str:
    """
    gateway_config：查看配置。
    """
    section = args.get("section", "")

    try:
        from core.config_loader import load_config
        config = load_config()
    except Exception as e:
        return json.dumps({
            "success": False,
            "error": f"无法加载配置: {e}"
        }, ensure_ascii=False)

    # 过滤敏感信息
    def sanitize(obj: Any, depth: int = 0) -> Any:
        if depth > 5:
            return "..."
        if isinstance(obj, dict):
            result = {}
            for k, v in obj.items():
                if any(s in k.lower() for s in ["key", "secret", "password", "token"]):
                    result[k] = "***"
                else:
                    result[k] = sanitize(v, depth + 1)
            return result
        elif isinstance(obj, list):
            return [sanitize(item, depth + 1) for item in obj]
        else:
            return obj

    if section:
        # 返回指定配置段
        value = config.get(section)
        if value is None:
            return json.dumps({
                "success": False,
                "error": f"配置段 '{section}' 不存在"
            }, ensure_ascii=False)
        return json.dumps({
            "success": True,
            "section": section,
            "config": sanitize(value)
        }, ensure_ascii=False, indent=2)
    else:
        # 返回全部配置（脱敏）
        return json.dumps({
            "success": True,
            "config": sanitize(config)
        }, ensure_ascii=False, indent=2)


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "gateway_status": gateway_status_handler,
    "gateway_restart": gateway_restart_handler,
    "gateway_config": gateway_config_handler,
}
