"""
skills/onepassword/tools.py — 1Password Skill 工具实现

通过 1Password CLI (op) 访问密码库。
支持搜索项目、获取密码、OTP 等。

前置要求：
  - 安装 1Password CLI: brew install --cask 1password-cli
  - 登录: op signin
"""

import asyncio
import json
import logging
import shutil
from typing import Optional

logger = logging.getLogger(__name__)

# 1Password CLI 路径
OP_PATH = shutil.which("op") or "op"


# ── 辅助函数 ────────────────────────────────────────────────────────────────

async def _run_op_command(args: list, timeout: int = 30) -> dict:
    """执行 op 命令"""
    try:
        proc = await asyncio.create_subprocess_exec(
            OP_PATH,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout
        )

        stdout_str = stdout.decode("utf-8", errors="replace").strip()
        stderr_str = stderr.decode("utf-8", errors="replace").strip()

        return {
            "success": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": stdout_str,
            "stderr": stderr_str,
        }
    except asyncio.TimeoutError:
        return {"success": False, "error": f"命令超时（{timeout}秒）"}
    except FileNotFoundError:
        return {"success": False, "error": "op CLI 未安装，请运行: brew install --cask 1password-cli"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def op_item_get_handler(params: dict) -> dict:
    """获取项目详情"""
    title = params.get("title", "")
    item_id = params.get("id", "")
    vault = params.get("vault", "")
    fields = params.get("fields", [])

    if not title and not item_id:
        return {"success": False, "error": "需要 title 或 id 参数"}

    args = ["item", "get"]
    if title:
        args.extend(["--item-name", title])
    if item_id:
        args.append(item_id)
    if vault:
        args.extend(["--vault", vault])

    # 获取 JSON 格式输出
    args.append("--format=json")

    result = await _run_op_command(args)

    if result["success"]:
        try:
            item = json.loads(result["stdout"])

            # 提取基本信息
            data = {
                "id": item.get("id"),
                "title": item.get("title"),
                "category": item.get("category"),
                "vault": item.get("vault", {}).get("name"),
                "created": item.get("created_at"),
                "updated": item.get("updated_at"),
            }

            # 提取字段
            fields_data = []
            for field in item.get("fields", []):
                field_info = {
                    "label": field.get("label"),
                    "type": field.get("type"),
                }
                # 只返回字段存在信息，不返回实际密码值
                if field.get("type") == "concealed":
                    field_info["value"] = "***（密码已隐藏）"
                elif field.get("type") == "otp":
                    field_info["value"] = "（OTP 可用）"
                else:
                    field_info["value"] = field.get("value", "")
                fields_data.append(field_info)

            data["fields"] = fields_data

            # URLs
            urls = item.get("urls", [])
            if urls:
                data["urls"] = [u.get("href") for u in urls]

            return {"success": True, "data": data}

        except json.JSONDecodeError:
            return {"success": False, "error": "解析返回数据失败", "raw": result["stdout"]}

    # 检查是否未登录
    if "not signed in" in result["stderr"].lower() or "authentication required" in result["stderr"].lower():
        return {
            "success": False,
            "error": "未登录 1Password，请先运行: op signin"
        }

    return {"success": False, "error": result.get("stderr") or result.get("error")}


async def op_item_list_handler(params: dict) -> dict:
    """列出项目"""
    vault = params.get("vault", "")
    categories = params.get("categories", "")  # LOGIN, PASSWORD, SECURE_NOTE, etc.
    tags = params.get("tags", "")
    limit = params.get("limit", 20)

    args = ["item", "list", "--format=json"]
    if vault:
        args.extend(["--vault", vault])
    if categories:
        args.extend(["--categories", categories])
    if tags:
        args.extend(["--tags", tags])

    result = await _run_op_command(args)

    if result["success"]:
        try:
            items = json.loads(result["stdout"])
            items = items[:limit]  # 限制数量

            return {
                "success": True,
                "data": {
                    "total": len(items),
                    "items": [
                        {
                            "id": item.get("id"),
                            "title": item.get("title"),
                            "category": item.get("category"),
                            "vault": item.get("vault", {}).get("name"),
                            "updated": item.get("updated_at"),
                        }
                        for item in items
                    ]
                }
            }
        except json.JSONDecodeError:
            return {"success": False, "error": "解析返回数据失败"}

    if "not signed in" in result["stderr"].lower():
        return {"success": False, "error": "未登录 1Password，请先运行: op signin"}

    return {"success": False, "error": result.get("stderr") or result.get("error")}


async def op_password_get_handler(params: dict) -> dict:
    """获取密码"""
    title = params.get("title", "")
    item_id = params.get("id", "")
    vault = params.get("vault", "")
    field = params.get("field", "password")

    if not title and not item_id:
        return {"success": False, "error": "需要 title 或 id 参数"}

    args = ["item", "get"]
    if title:
        args.extend(["--item-name", title])
    if item_id:
        args.append(item_id)
    if vault:
        args.extend(["--vault", vault])

    # 获取特定字段
    args.extend(["--fields", f"label={field}" if field != "password" else "password"])

    result = await _run_op_command(args)

    if result["success"]:
        password = result["stdout"].strip()
        return {
            "success": True,
            "data": {
                "title": title or item_id,
                "field": field,
                "value": password,
                "note": "密码已获取，请妥善保管"
            }
        }

    if "not signed in" in result["stderr"].lower():
        return {"success": False, "error": "未登录 1Password，请先运行: op signin"}

    return {"success": False, "error": result.get("stderr") or result.get("error")}


async def op_otp_get_handler(params: dict) -> dict:
    """获取 OTP 一次性密码"""
    title = params.get("title", "")
    item_id = params.get("id", "")
    vault = params.get("vault", "")

    if not title and not item_id:
        return {"success": False, "error": "需要 title 或 id 参数"}

    args = ["item", "get"]
    if title:
        args.extend(["--item-name", title])
    if item_id:
        args.append(item_id)
    if vault:
        args.extend(["--vault", vault])

    # 获取 OTP 字段
    args.extend(["--otp"])

    result = await _run_op_command(args)

    if result["success"]:
        otp = result["stdout"].strip()
        return {
            "success": True,
            "data": {
                "title": title or item_id,
                "otp": otp,
                "note": "OTP 有效期约 30 秒，请尽快使用"
            }
        }

    if "not signed in" in result["stderr"].lower():
        return {"success": False, "error": "未登录 1Password，请先运行: op signin"}

    if "no one-time password" in result["stderr"].lower():
        return {"success": False, "error": f"项目 '{title or item_id}' 没有配置 OTP"}

    return {"success": False, "error": result.get("stderr") or result.get("error")}


async def op_vault_list_handler(params: dict) -> dict:
    """列出保管库"""
    args = ["vault", "list", "--format=json"]

    result = await _run_op_command(args)

    if result["success"]:
        try:
            vaults = json.loads(result["stdout"])
            return {
                "success": True,
                "data": {
                    "total": len(vaults),
                    "vaults": [
                        {
                            "id": v.get("id"),
                            "name": v.get("name"),
                            "type": v.get("type"),
                            "items": v.get("items", 0),
                        }
                        for v in vaults
                    ]
                }
            }
        except json.JSONDecodeError:
            return {"success": False, "error": "解析返回数据失败"}

    if "not signed in" in result["stderr"].lower():
        return {"success": False, "error": "未登录 1Password，请先运行: op signin"}

    return {"success": False, "error": result.get("stderr") or result.get("error")}


async def op_whoami_handler(params: dict) -> dict:
    """检查当前登录状态"""
    args = ["whoami", "--format=json"]

    result = await _run_op_command(args)

    if result["success"]:
        try:
            user = json.loads(result["stdout"])
            return {
                "success": True,
                "data": {
                    "signed_in": True,
                    "email": user.get("email"),
                    "name": user.get("name"),
                    "account": user.get("account_name"),
                }
            }
        except json.JSONDecodeError:
            return {"success": True, "data": {"signed_in": True, "raw": result["stdout"]}}

    return {
        "success": True,
        "data": {
            "signed_in": False,
            "message": "未登录，请运行: op signin"
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "op_item_get": op_item_get_handler,
    "op_item_list": op_item_list_handler,
    "op_password_get": op_password_get_handler,
    "op_otp_get": op_otp_get_handler,
    "op_vault_list": op_vault_list_handler,
    "op_whoami": op_whoami_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "op_item_get",
        "description": "获取 1Password 项目详情，包括字段信息（密码隐藏）。",
        "parameters": {
            "properties": {
                "title": {"type": "string", "description": "项目标题"},
                "id": {"type": "string", "description": "项目 ID"},
                "vault": {"type": "string", "description": "保管库名称"}
            },
            "required": []
        }
    },
    {
        "name": "op_item_list",
        "description": "列出 1Password 中的所有项目。",
        "parameters": {
            "properties": {
                "vault": {"type": "string", "description": "保管库名称（可选）"},
                "categories": {"type": "string", "description": "类型筛选：LOGIN, PASSWORD, SECURE_NOTE"},
                "tags": {"type": "string", "description": "标签筛选"},
                "limit": {"type": "integer", "description": "返回数量（默认 20）"}
            },
            "required": []
        }
    },
    {
        "name": "op_password_get",
        "description": "获取 1Password 中存储的密码。",
        "parameters": {
            "properties": {
                "title": {"type": "string", "description": "项目标题"},
                "id": {"type": "string", "description": "项目 ID"},
                "vault": {"type": "string", "description": "保管库名称"},
                "field": {"type": "string", "description": "字段名（默认 password）"}
            },
            "required": []
        }
    },
    {
        "name": "op_otp_get",
        "description": "获取一次性密码（OTP/2FA 验证码）。",
        "parameters": {
            "properties": {
                "title": {"type": "string", "description": "项目标题"},
                "id": {"type": "string", "description": "项目 ID"},
                "vault": {"type": "string", "description": "保管库名称"}
            },
            "required": []
        }
    },
    {
        "name": "op_vault_list",
        "description": "列出所有 1Password 保管库。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "op_whoami",
        "description": "检查 1Password CLI 登录状态。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
]
