"""
skill_tools.py — skill_search / skill_install 工具

让 Agent 可以通过工具调用搜索和安装 Skill。
搜索：在 GitHub 上搜索 openclaw-skill 仓库。
安装：支持 GitHub URL / 本地 zip 路径，安装前自动做安全审查，安装后热重载生效。
参考 openclaw skills 安装工具。
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


async def skill_search(
    args: dict,
    base_dir: str = "",
    context: dict[str, Any] = None,
) -> str:
    """
    在 GitHub 上搜索 openclaw skill。
    返回匹配的 skill 列表（名称、描述、安装 URL、Star 数）。
    Agent 应先调用此工具，再决定是否安装，或告知用户找不到。
    """
    from core.skill_installer import search_skills

    keyword = args.get("keyword", "").strip()
    if not keyword:
        return "错误：keyword 不能为空"

    results = await search_skills(keyword)

    if not results:
        return f"未找到与「{keyword}」相关的 Skill。"

    lines = [f"找到 {len(results)} 个与「{keyword}」相关的 Skill：\n"]
    for i, r in enumerate(results, 1):
        lines.append(
            f"{i}. **{r['name']}**（⭐{r['stars']}）\n"
            f"   作者: {r['owner']}\n"
            f"   描述: {r['description'] or '无描述'}\n"
            f"   地址: {r['url']}\n"
            f"   安装: {r['zip_url']}\n"
        )
    return "\n".join(lines)


async def skill_install(
    args: dict,
    base_dir: str = "",
    context: dict[str, Any] = None,
) -> str:
    """
    安装一个 Skill（供 LLM 工具调用）。
    支持：GitHub URL / 本地 zip 路径。
    安装前自动做安全审查，安装后热重载生效。
    """
    from core.skill_installer import install_skill, SkillInstallError

    source = args.get("source", "")
    if not source:
        return "错误：source 参数不能为空（填 GitHub URL 或本地 zip 路径）"

    if context and "config" in context:
        config = context["config"]
    else:
        from core.config_loader import load_config
        config = load_config()

    skills_dirs = config.get("skills_dirs", ["skills"])
    if not skills_dirs:
        return "错误：config.skills_dirs 未配置"
    target_dir = skills_dirs[0]

    try:
        async def on_installed(skill_name: str):
            from server import skill_loader
            if skill_loader:
                skill_loader.reload()
                logger.info(f"[skill_install] 热重载完成: {skill_name}")

        result = await install_skill(
            source=source,
            skills_dir=target_dir,
            config=config,
            on_installed=on_installed,
        )
        return result
    except SkillInstallError as e:
        return f"安装失败：{e}"
    except Exception as e:
        logger.error(f"[skill_install] 未预期错误: {e}", exc_info=True)
        return f"安装出错：{e}"


# ── 注册入口 ──────────────────────────────────────────────────────────────────

SKILL_TOOL_SCHEMAS = [
    {
        "name": "skill_search",
        "description": (
            "在 GitHub 上搜索 openclaw skill。"
            "用户想安装某个 skill 时，必须先调用此工具搜索，"
            "找到后列出结果让用户选择，找不到时告知用户并询问是否需要创建。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "搜索关键词，如 skill 名称或功能描述",
                }
            },
            "required": ["keyword"],
        },
    },
    {
        "name": "skill_install",
        "description": (
            "安装一个 Skill。用户确认选择后调用此工具。"
            "支持 GitHub URL 或本地 zip 路径。"
            "安装前自动做安全审查，安装后热重载生效。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    "description": "Skill 来源：GitHub zip URL 或本地 zip 路径",
                }
            },
            "required": ["source"],
        },
    },
]

SKILL_HANDLERS = {
    "skill_search":  skill_search,
    "skill_install": skill_install,
}
