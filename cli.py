"""
cli.py — 命令行工具入口

提供 skills 子命令：
  python cli.py skills install <source>  # 安装 Skill
  python cli.py skills list              # 列出已安装的 Skill
"""

import argparse
import asyncio
import sys
from pathlib import Path

# 添加项目根目录到 Python 路径
sys.path.insert(0, str(Path(__file__).parent))


def main():
    """CLI 入口"""
    parser = argparse.ArgumentParser(
        description="my_openclaw 命令行工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    # 注册 skills 子命令
    add_skills_commands(subparsers)

    args = parser.parse_args()

    if args.command == "skills":
        # 加载配置
        from core.config_loader import load_config
        config = load_config()
        asyncio.run(handle_skills_command(args, config))
    else:
        parser.print_help()


def add_skills_commands(subparsers):
    """注册 skills 子命令"""
    skills_parser = subparsers.add_parser("skills", help="Skill 管理命令")
    skills_sub = skills_parser.add_subparsers(dest="skills_cmd", help="skills 子命令")

    # skills install <source>
    install_p = skills_sub.add_parser("install", help="安装 Skill")
    install_p.add_argument(
        "source",
        help="Skill 来源：ClawHub slug / GitHub URL / 本地 zip 路径",
    )

    # skills list
    skills_sub.add_parser("list", help="列出已安装的 Skill")


async def handle_skills_command(args, config: dict):
    """处理 skills 子命令"""
    if args.skills_cmd == "install":
        await _handle_install(args, config)
    elif args.skills_cmd == "list":
        await _handle_list(args, config)
    else:
        print("用法: cli.py skills [install|list]")


async def _handle_install(args, config: dict):
    """处理 skills install 命令"""
    from core.skill_installer import install_skill, SkillInstallError

    skills_dirs = config.get("skills_dirs", ["skills"])
    if not skills_dirs:
        print("❌ 错误：config.skills_dirs 未配置")
        return

    try:
        result = await install_skill(
            source=args.source,
            skills_dir=skills_dirs[0],
            config=config,
        )
        print(f"✅ {result}")
    except SkillInstallError as e:
        print(f"❌ 安装失败：{e}")
    except Exception as e:
        print(f"❌ 安装出错：{e}")


async def _handle_list(args, config: dict):
    """处理 skills list 命令"""
    from core.skill_installer import list_installed_skills

    skills_dirs = config.get("skills_dirs", ["skills"])
    skills = list_installed_skills(skills_dirs)

    if not skills:
        print("📦 没有安装任何 Skill")
        return

    print(f"📦 已安装 {len(skills)} 个 Skill：")
    for skill in skills:
        print(f"  - {skill['name']} ({skill['source_dir']})")


if __name__ == "__main__":
    main()
