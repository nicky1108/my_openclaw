"""
skill_tools.py — skill_install 工具

让 Agent 可以通过工具调用安装 Skill。
支持三种来源：ClawHub slug / GitHub URL / 本地 zip 路径。
参考 openclaw skills 安装工具。
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


async def skill_install(
    args: dict,                        # 工具参数字典（由 ToolRegistry 传入）
    base_dir: str = "",                # 工作目录（此工具不需要，保持接口一致）
    context: dict[str, Any] = None,   # 框架注入（包含 config 等）
) -> str:
    """
    安装一个 Skill（供 LLM 工具调用）。
    支持三种来源：ClawHub slug / GitHub URL / 本地 zip 路径。
    安装前自动做安全审查，安装后热重载生效。
    """
    from core.skill_installer import install_skill, SkillInstallError

    source = args.get("source", "")
    if not source:
        return "错误：source 参数不能为空（填 ClawHub slug / GitHub URL / 本地 zip 路径）"

    # 从 context 或全局配置读取
    if context and "config" in context:
        config = context["config"]
    else:
        from core.config_loader import load_config
        config = load_config()

    # 从 config 取第一个 skills_dir 作为安装目标
    skills_dirs = config.get("skills_dirs", ["skills"])
    if not skills_dirs:
        return "错误：config.skills_dirs 未配置"
    target_dir = skills_dirs[0]

    try:
        # 定义热重载回调（重新加载 SkillLoader）
        async def on_installed(skill_name: str):
            """安装完成后触发热重载"""
            # 从 server.py 获取全局 skill_loader 实例
            from server import skill_loader
            if skill_loader:
                # 调用 reload 方法重新扫描 skills 目录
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
        # 安全审查或安装失败，返回友好错误
        return f"安装失败：{e}"
    except Exception as e:
        logger.error(f"[skill_install] 未预期错误: {e}", exc_info=True)
        return f"安装出错：{e}"


# ── 注册入口 ──────────────────────────────────────────────────────────────────

# Tool Schema（注册给 LLM 使用）
SKILL_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "skill_install",
            "description": (
                "安装一个 Skill 到 my_openclaw。"
                "支持三种来源：ClawHub slug（如 'coding-agent'）、"
                "GitHub URL（如 'https://github.com/xxx/skill'）、"
                "本地 zip 文件路径。"
                "安装前自动做安全审查，安装后热重载生效。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {
                        "type": "string",
                        "description": "Skill 来源：ClawHub slug / GitHub URL / 本地 zip 路径",
                    }
                },
                "required": ["source"],
            },
        },
    },
]

# Handler 映射（工具名 → 处理函数）
SKILL_HANDLERS = {
    "skill_install": skill_install,
}
