"""
skills/skill-creator/tools.py — Skill Creator 工具实现

帮助用户创建新的 OpenClaw Skill：
- 根据描述自动生成 Skill 框架
- 创建 SKILL.md 和 tools.py
- 验证 Skill 结构
"""

import json
import logging
import os
import re
from typing import Optional

logger = logging.getLogger(__name__)


# ── 常量 ────────────────────────────────────────────────────────────────────

SKILL_MD_TEMPLATE = '''# {name} Skill

{description}

## 功能

{features}

## 工具列表

| 工具 | 功能 |
|------|------|
{tools_table}

## 使用示例

```
用户：{example_user}
Agent：调用 {example_tool}
```

## 注意事项

{notes}
'''

TOOLS_PY_TEMPLATE = '''"""
skills/{name}/tools.py — {name} Skill 工具实现

{description}
"""

import asyncio
import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)


# ── 工具 Handler ─────────────────────────────────────────────────────────────

{handlers}


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {{
{skill_handlers}
}}

SKILL_TOOL_SCHEMAS = [
{skill_schemas}
]
'''

HANDLER_TEMPLATE = '''
async def {handler_name}(params: dict) -> dict:
    """{handler_description}"""
    {param_extractions}

    # TODO: 实现具体逻辑
    return {{
        "success": True,
        "data": {{
            "message": "工具已创建，请实现具体逻辑"
        }}
    }}
'''


# ── 辅助函数 ────────────────────────────────────────────────────────────────

def _get_skills_dir() -> str:
    """获取 Skills 目录"""
    # 优先使用项目目录
    project_skills = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "skills")
    if os.path.exists(project_skills):
        return project_skills

    # 其次使用用户目录
    user_skills = os.path.expanduser("~/.my_openclaw/skills")
    os.makedirs(user_skills, exist_ok=True)
    return user_skills


def _sanitize_name(name: str) -> str:
    """清理 Skill 名称，只保留字母、数字、中划线"""
    name = name.lower().strip()
    name = re.sub(r"[^a-z0-9-]", "-", name)
    name = re.sub(r"-+", "-", name)
    name = name.strip("-")
    return name or "new-skill"


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def skill_create_handler(params: dict) -> dict:
    """创建新 Skill"""
    name = params.get("name", "")
    description = params.get("description", "")
    tools = params.get("tools", [])
    example = params.get("example", "")

    if not name:
        return {"success": False, "error": "缺少 name 参数"}

    # 清理名称
    skill_name = _sanitize_name(name)
    skills_dir = _get_skills_dir()
    skill_path = os.path.join(skills_dir, skill_name)

    # 检查是否已存在
    if os.path.exists(skill_path):
        return {
            "success": False,
            "error": f"Skill '{skill_name}' 已存在",
            "path": skill_path
        }

    try:
        # 创建目录
        os.makedirs(skill_path)

        # 生成工具描述
        if not tools:
            tools = [{"name": f"{skill_name}_action", "description": f"{skill_name} 的主要操作"}]

        tools_table = "\n".join([
            f"| `{t['name']}` | {t.get('description', '待描述')} |"
            for t in tools
        ])

        # 生成 SKILL.md
        skill_md = SKILL_MD_TEMPLATE.format(
            name=skill_name,
            description=description or f"{skill_name} Skill",
            features="- " + "\n- ".join([t.get('description', '功能待补充') for t in tools]),
            tools_table=tools_table,
            example_user=example or f"使用 {skill_name}",
            example_tool=f"{tools[0]['name']}(...)" if tools else "tool_name(...)",
            notes="请在 tools.py 中实现具体逻辑。"
        )

        with open(os.path.join(skill_path, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write(skill_md)

        # 生成 handlers
        handlers_code = []
        skill_handlers_entries = []
        skill_schemas_entries = []

        for tool in tools:
            tool_name = tool.get("name", f"{skill_name}_tool")
            tool_desc = tool.get("description", f"{tool_name} 工具")
            params_list = tool.get("parameters", [])

            # 参数提取代码
            param_extractions = "\n    ".join([
                f'{p.get("name", "param")} = params.get("{p.get("name", "param")}", {p.get("default", "\"\"")})'
                for p in params_list
            ]) or "# 无参数"

            handler_code = HANDLER_TEMPLATE.format(
                handler_name=tool_name,
                handler_description=tool_desc,
                param_extractions=param_extractions
            )
            handlers_code.append(handler_code)

            skill_handlers_entries.append(f'    "{tool_name}": {tool_name}_handler,')

            # Schema
            params_schema = ", ".join([
                f'"{p.get("name", "param")}": {{"type": "{p.get("type", "string")}", "description": "{p.get("description", "")}", "required": {p.get("required", True)}}}'
                for p in params_list
            ])

            schema = f'''    {{
        "name": "{tool_name}",
        "description": "{tool_desc}",
        "parameters": {{{params_schema}}}
    }},'''
            skill_schemas_entries.append(schema)

        # 生成 tools.py
        tools_py = TOOLS_PY_TEMPLATE.format(
            name=skill_name,
            description=description or f"{skill_name} Skill 工具实现",
            handlers="\n".join(handlers_code),
            skill_handlers="\n".join(skill_handlers_entries),
            skill_schemas="\n".join(skill_schemas_entries)
        )

        with open(os.path.join(skill_path, "tools.py"), "w", encoding="utf-8") as f:
            f.write(tools_py)

        return {
            "success": True,
            "data": {
                "name": skill_name,
                "path": skill_path,
                "files": ["SKILL.md", "tools.py"],
                "tools": [t.get("name") for t in tools],
                "message": f"Skill '{skill_name}' 已创建，请编辑 tools.py 实现具体逻辑"
            }
        }

    except Exception as e:
        return {"success": False, "error": f"创建失败: {e}"}


async def skill_validate_handler(params: dict) -> dict:
    """验证 Skill 结构"""
    name = params.get("name", "")

    if not name:
        return {"success": False, "error": "缺少 name 参数"}

    skill_name = _sanitize_name(name)
    skills_dir = _get_skills_dir()
    skill_path = os.path.join(skills_dir, skill_name)

    if not os.path.exists(skill_path):
        return {"success": False, "error": f"Skill '{skill_name}' 不存在"}

    issues = []
    warnings = []

    # 检查 SKILL.md
    skill_md_path = os.path.join(skill_path, "SKILL.md")
    if not os.path.exists(skill_md_path):
        issues.append("缺少 SKILL.md 文件")
    else:
        with open(skill_md_path, "r", encoding="utf-8") as f:
            content = f.read()
            if len(content) < 50:
                warnings.append("SKILL.md 内容过短")

    # 检查 tools.py
    tools_py_path = os.path.join(skill_path, "tools.py")
    if not os.path.exists(tools_py_path):
        issues.append("缺少 tools.py 文件")
    else:
        try:
            with open(tools_py_path, "r", encoding="utf-8") as f:
                content = f.read()

                if "SKILL_HANDLERS" not in content:
                    issues.append("tools.py 缺少 SKILL_HANDLERS 导出")
                if "SKILL_TOOL_SCHEMAS" not in content:
                    issues.append("tools.py 缺少 SKILL_TOOL_SCHEMAS 导出")

                # 尝试导入验证
                import importlib.util
                spec = importlib.util.spec_from_file_location(f"skill_{skill_name}", tools_py_path)
                if spec and spec.loader:
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)

                    if not hasattr(module, "SKILL_HANDLERS"):
                        issues.append("SKILL_HANDLERS 未正确导出")
                    if not hasattr(module, "SKILL_TOOL_SCHEMAS"):
                        issues.append("SKILL_TOOL_SCHEMAS 未正确导出")

        except Exception as e:
            issues.append(f"tools.py 语法错误: {e}")

    if issues:
        return {
            "success": False,
            "data": {
                "name": skill_name,
                "path": skill_path,
                "issues": issues,
                "warnings": warnings,
                "valid": False
            }
        }

    return {
        "success": True,
        "data": {
            "name": skill_name,
            "path": skill_path,
            "issues": [],
            "warnings": warnings,
            "valid": True,
            "message": f"Skill '{skill_name}' 结构正确"
        }
    }


async def skill_list_handler(params: dict) -> dict:
    """列出所有 Skills"""
    skills_dir = _get_skills_dir()

    skills = []
    if os.path.exists(skills_dir):
        for name in os.listdir(skills_dir):
            skill_path = os.path.join(skills_dir, name)
            if os.path.isdir(skill_path) and not name.startswith((".", "_")):
                has_tools = os.path.exists(os.path.join(skill_path, "tools.py"))
                has_md = os.path.exists(os.path.join(skill_path, "SKILL.md"))
                skills.append({
                    "name": name,
                    "path": skill_path,
                    "has_tools": has_tools,
                    "has_md": has_md,
                    "valid": has_tools  # 至少有 tools.py 才算有效
                })

    return {
        "success": True,
        "data": {
            "total": len(skills),
            "skills_dir": skills_dir,
            "skills": sorted(skills, key=lambda x: x["name"])
        }
    }


async def skill_template_handler(params: dict) -> dict:
    """获取 Skill 模板"""
    template_type = params.get("type", "basic")

    templates = {
        "basic": {
            "name": "my-skill",
            "description": "一个简单的 Skill 示例",
            "tools": [
                {
                    "name": "my_action",
                    "description": "执行主要操作",
                    "parameters": [
                        {"name": "input", "type": "string", "description": "输入参数", "required": True}
                    ]
                }
            ]
        },
        "api": {
            "name": "api-skill",
            "description": "调用外部 API 的 Skill",
            "tools": [
                {
                    "name": "api_call",
                    "description": "调用 API",
                    "parameters": [
                        {"name": "endpoint", "type": "string", "description": "API 端点", "required": True},
                        {"name": "method", "type": "string", "description": "HTTP 方法", "required": False, "default": "GET"},
                        {"name": "data", "type": "object", "description": "请求数据", "required": False}
                    ]
                }
            ]
        },
        "cli": {
            "name": "cli-skill",
            "description": "封装命令行工具的 Skill",
            "tools": [
                {
                    "name": "cli_run",
                    "description": "执行命令",
                    "parameters": [
                        {"name": "command", "type": "string", "description": "命令", "required": True},
                        {"name": "args", "type": "array", "description": "参数列表", "required": False}
                    ]
                }
            ]
        }
    }

    template = templates.get(template_type, templates["basic"])

    return {
        "success": True,
        "data": {
            "template_type": template_type,
            "available_types": list(templates.keys()),
            "template": template,
            "usage": f'skill_create(name="{template["name"]}", description="{template["description"]}", tools={json.dumps(template["tools"])})'
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "skill_create": skill_create_handler,
    "skill_validate": skill_validate_handler,
    "skill_list": skill_list_handler,
    "skill_template": skill_template_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "skill_create",
        "description": "创建新的 OpenClaw Skill。根据描述自动生成 SKILL.md 和 tools.py 框架。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "Skill 名称（小写字母、数字、中划线）"},
                "description": {"type": "string", "description": "Skill 功能描述"},
                "tools": {"type": "array", "description": "工具列表，每项包含 name、description、parameters"},
                "example": {"type": "string", "description": "使用示例"}
            },
            "required": ["name", "description"]
        }
    },
    {
        "name": "skill_validate",
        "description": "验证 Skill 结构是否正确，检查必要文件和导出。",
        "parameters": {
            "properties": {
                "name": {"type": "string", "description": "Skill 名称"}
            },
            "required": ["name"]
        }
    },
    {
        "name": "skill_list",
        "description": "列出所有已安装的 Skills。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
    {
        "name": "skill_template",
        "description": "获取 Skill 创建模板（basic/api/cli）。",
        "parameters": {
            "properties": {
                "type": {"type": "string", "description": "模板类型：basic（基础）/ api（API调用）/ cli（命令行封装）"}
            },
            "required": []
        }
    },
]
