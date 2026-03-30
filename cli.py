"""
cli.py — my_openclaw CLI 命令体系

用法：
  python cli.py                          # 默认启动 Gateway（Web 服务）
  python cli.py --version                # 显示版本号
  python cli.py --profile backup         # 使用 backup profile 启动
  python cli.py gateway start            # 启动 Gateway（前台运行）
  python cli.py gateway stop             # 停止 Gateway（守护进程模式）
  python cli.py gateway restart          # 重启 Gateway（守护进程模式）
  python cli.py gateway status           # 查看 Gateway 状态
  python cli.py doctor                   # 健康检查
  python cli.py skills install <source>  # 安装 Skill
  python cli.py skills list              # 已安装 Skill 列表
  python cli.py memory search <query>    # 记忆检索
  python cli.py dashboard                # 打开 Web UI
  python cli.py daemon install           # 安装守护进程（开机自启）
  python cli.py daemon uninstall         # 卸载守护进程
  python cli.py daemon status            # 查看守护进程状态
  python cli.py daemon logs              # 查看日志
  python cli.py profile list             # 列出所有 profiles
  python cli.py profile show [name]      # 显示 profile 详情
  python cli.py hooks gmail setup        # 完成 Gmail OAuth 2.0 授权（Step 70）

Upgrade 44：完善 CLI 命令体系
Step 63：新增 daemon 守护进程管理
Step 64：新增 --profile 参数和 profile 子命令
Step 70：新增 hooks gmail setup 子命令（Gmail OAuth 授权）
"""

import sys                                    # 系统模块，用于命令行参数
import asyncio                                # 异步运行时
import argparse                               # 命令行参数解析
import json                                   # JSON 解析，用于加载配置
import subprocess                             # 子进程管理，用于守护进程
import os                                     # 操作系统接口
from pathlib import Path                      # 路径处理

# 版本号（与项目版本保持一致）
VERSION = "0.1.0"


def load_config(config_path: str = "config.json") -> dict:
    """
    加载配置文件。
    
    参数：
        config_path: 配置文件路径
    
    返回：
        配置字典，文件不存在或解析失败时返回空字典
    """
    p = Path(config_path)                     # 转换为 Path 对象
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))  # 解析 JSON 文件
        except json.JSONDecodeError:
            return {}                          # 解析失败返回空字典
    return {}                                  # 文件不存在返回空字典


# ── Gateway 命令 ───────────────────────────────────────────────────────

def cmd_gateway_start(config: dict):
    """
    启动 Gateway（前台运行）。
    
    直接调用 server.py 的启动逻辑，占用当前终端。
    
    注意：这是同步函数，因为 uvicorn.run() 是同步的，
    它内部会创建自己的事件循环。
    """
    print("🚀 启动 my_openclaw Gateway...")   # 打印启动提示
    
    # 导入 server.py 的主模块并启动
    import uvicorn                            # ASGI 服务器
    port = config.get("gateway", {}).get("port", 8765)  # 从配置读取端口
    
    # 启动 uvicorn 服务器，监听指定端口
    # uvicorn.run() 是同步函数，内部会创建事件循环
    uvicorn.run(
        "server:app",                         # 应用入口（server.py 中的 app）
        host="0.0.0.0",                       # 监听所有网卡
        port=port,                            # 从配置读取端口
        reload=False,                         # 生产模式不启用热重载
    )


def cmd_gateway_status(config: dict):
    """
    查询 Gateway 运行状态。
    
    通过检查端口是否监听来判断 Gateway 是否运行中。
    """
    import socket                             # 网络套接字模块
    port = config.get("gateway", {}).get("port", 8765)  # 从配置读取端口
    
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)  # 创建 TCP 套接字
    sock.settimeout(1)                        # 设置超时 1 秒
    result = sock.connect_ex(("localhost", port))  # 尝试连接端口
    sock.close()                              # 关闭套接字
    
    if result == 0:
        # connect_ex 返回 0 表示连接成功，即端口被监听
        print(f"✅ Gateway 运行中（端口 {port}）")
    else:
        print(f"❌ Gateway 未运行（端口 {port} 未监听）")


def cmd_gateway_stop(config: dict):
    """
    停止 Gateway（守护进程模式）。
    
    通过端口查找进程并发送终止信号。
    """
    import signal                             # 信号模块
    port = config.get("gateway", {}).get("port", 8765)  # 从配置读取端口
    
    # 使用 lsof 查找占用端口的进程
    try:
        result = subprocess.run(
            ["lsof", "-ti", f":{port}"],      # 查找占用端口的进程 PID
            capture_output=True,              # 捕获输出
            text=True,                        # 文本模式
        )
        pids = result.stdout.strip().split("\n")  # 提取 PID 列表
        
        if not pids or pids == [""]:
            print(f"⚠️  端口 {port} 没有运行中的进程")
            return
        
        for pid in pids:
            if pid:
                os.kill(int(pid), signal.SIGTERM)  # 发送终止信号
                print(f"🛑 已发送终止信号给进程 {pid}")
        
        print(f"✅ Gateway 已停止")
    except Exception as e:
        print(f"❌ 停止失败：{e}")


def cmd_gateway_restart(config: dict):
    """
    重启 Gateway（守护进程模式）。
    
    先停止再启动。
    """
    print("🔄 重启 Gateway...")               # 打印重启提示
    cmd_gateway_stop(config)                  # 停止现有进程
    print("⏳ 等待进程退出...")
    import time
    time.sleep(2)                             # 等待进程退出
    cmd_gateway_start(config)                 # 重新启动（同步调用）


# ── Skills 命令 ─────────────────────────────────────────────────────────

async def cmd_skills_install(source: str, config: dict):
    """
    安装 Skill。
    
    参数：
        source: Skill 来源（ClawHub slug / GitHub URL / 本地 zip）
        config: 配置字典
    """
    from core.skill_installer import install_skill, SkillInstallError  # 导入安装器
    
    skills_dirs = config.get("skills_dirs", ["skills"])  # 获取 Skill 目录列表
    if not skills_dirs:
        print("❌ config.skills_dirs 未配置")  # 配置缺失时报错
        return
    
    try:
        result = await install_skill(
            source=source,                    # Skill 来源
            skills_dir=skills_dirs[0],        # 安装到第一个 Skill 目录
            config=config,                    # 传递配置
        )
        print(f"✅ {result}")                 # 打印安装成功信息
    except SkillInstallError as e:
        print(f"❌ 安装失败：{e}")             # 安装失败时打印错误
    except Exception as e:
        print(f"❌ 安装出错：{e}")             # 其他异常


def cmd_skills_list(config: dict):
    """
    列出已安装的 Skill。
    
    遍历所有 skills_dirs，查找包含 SKILL.md 的目录。
    """
    from core.skill_installer import list_installed_skills  # 导入列表函数
    
    skills_dirs = config.get("skills_dirs", ["skills"])  # 获取 Skill 目录列表
    skills = list_installed_skills(skills_dirs)  # 获取已安装 Skill 列表
    
    if not skills:
        print("📦 没有安装任何 Skill")
        return
    
    print(f"📦 已安装 {len(skills)} 个 Skill：")
    for skill in skills:
        print(f"  - {skill['name']} ({skill['source_dir']})")


# ── Memory 命令 ────────────────────────────────────────────────────────

def cmd_memory_search(query: str, config: dict):
    """
    在记忆数据库中搜索。
    
    参数：
        query: 搜索关键词
        config: 配置字典
    """
    from core.memory_store import memory_search  # 导入记忆搜索函数
    
    results = memory_search(query, top_k=10)  # 执行搜索，最多返回 10 条
    
    if not results:
        print("（未找到相关记忆）")
        return
    
    print(f"🔍 找到 {len(results)} 条记忆：")
    for i, r in enumerate(results, 1):
        category = r.get("category", "")      # 获取分类
        content = r.get("content", "")        # 获取内容
        created = r.get("created", "")        # 获取创建日期
        print(f"{i}. [{category}] {content}")
        if created:
            print(f"   📅 {created}")


# ── Dashboard 命令 ──────────────────────────────────────────────────────

def cmd_dashboard(config: dict):
    """
    在默认浏览器中打开 Web UI。
    
    从配置读取端口，拼接 URL 并打开浏览器。
    """
    import webbrowser                         # 浏览器控制模块
    
    port = config.get("gateway", {}).get("port", 8765)  # 从配置读取 Gateway 端口
    url = f"http://localhost:{port}"          # 拼接 URL
    
    print(f"🌐 打开 Web UI：{url}")
    webbrowser.open(url)                      # 在默认浏览器中打开


# ── Doctor 命令 ─────────────────────────────────────────────────────────

def cmd_doctor(config_path: str):
    """
    执行系统健康检查。
    """
    from core.doctor import run_doctor        # 导入健康检查模块
    run_doctor(config_path)                   # 执行检查并打印报告


# ── Daemon 命令（Step 63 新增）────────────────────────────────────────────

def cmd_daemon_install():
    """安装守护进程（开机自启 + 自动重启）。"""
    from daemon.daemon_manager import install  # 导入安装函数
    install()                                   # 执行安装


def cmd_daemon_uninstall():
    """卸载守护进程。"""
    from daemon.daemon_manager import uninstall  # 导入卸载函数
    uninstall()                                   # 执行卸载


def cmd_daemon_status():
    """查看守护进程运行状态。"""
    from daemon.daemon_manager import status as daemon_status  # 导入状态函数
    s = daemon_status()                          # 获取状态
    print(f"平台: {s['platform']}")
    print(f"状态: {'🟢 运行中' if s['running'] else '🔴 未运行'}")
    if 'plist' in s:
        print(f"配置: {s['plist']}")


def cmd_daemon_logs(lines: int = 50):
    """查看守护进程日志。"""
    from daemon.daemon_manager import show_logs  # 导入日志函数
    show_logs(lines)                              # 打印日志


# ── Profile 命令（Step 64 新增）────────────────────────────────────────────

def cmd_profile_list(config: dict):
    """列出所有可用的 auth profiles。"""
    from agents.auth_profiles import list_profiles  # 导入 profile 列表函数

    profiles = list_profiles(config)             # 获取所有 profile 名称
    active = config.get("llm", {}).get("active_profile", "default")  # 获取当前激活的 profile

    print(f"📋 可用 profiles：")
    for name in profiles:
        marker = " ✓ (active)" if name == active else ""
        print(f"  - {name}{marker}")


def cmd_profile_show(config: dict, profile_name: str = None):
    """显示指定 profile 的详细信息。"""
    from agents.auth_profiles import load_profile, get_active_profile  # 导入 profile 函数

    # 如果未指定名称，使用当前激活的 profile
    name = profile_name or get_active_profile(config)

    try:
        profile = load_profile(config, name)     # 加载 profile 配置

        print(f"📋 Profile: {name}")
        print(f"  provider: {profile.get('provider', 'openai')}")
        print(f"  model: {profile.get('model', 'unknown')}")

        # 显示 API Key 信息（脱敏）
        if "api_keys" in profile:
            keys = profile["api_keys"]
            print(f"  api_keys: {len(keys)} 个 Key")
            for i, k in enumerate(keys[:3]):      # 最多显示前 3 个
                masked = f"{k[:8]}...{k[-4:]}" if len(k) > 12 else "***"
                print(f"    [{i+1}] {masked}")
            if len(keys) > 3:
                print(f"    ... 还有 {len(keys) - 3} 个")
        elif "api_key" in profile:
            k = profile["api_key"]
            masked = f"{k[:8]}...{k[-4:]}" if len(k) > 12 else "***"
            print(f"  api_key: {masked}")

        if "base_url" in profile:
            print(f"  base_url: {profile['base_url']}")

    except ValueError as e:
        print(f"❌ {e}")


# ── CLI 入口 ────────────────────────────────────────────────────────────

def main():
    """
    CLI 主入口。
    
    解析命令行参数并路由到对应的处理函数。
    """
    parser = argparse.ArgumentParser(
        prog="myclaw",                        # 程序名
        description="my_openclaw — AI Agent 系统",  # 描述
        formatter_class=argparse.RawDescriptionHelpFormatter,  # 保留帮助文本格式
    )
    parser.add_argument("--version", action="store_true", help="显示版本号")  # 版本参数
    parser.add_argument("--config", default="config.json", help="配置文件路径")  # 配置文件参数
    parser.add_argument("--profile", type=str, default=None, help="使用指定的 auth profile（Step 64）")  # Step 64：profile 参数

    subparsers = parser.add_subparsers(dest="command", help="可用命令")  # 子命令解析器

    # ── gateway 子命令 ───────────────────────────────────────────────
    gateway_p = subparsers.add_parser("gateway", help="管理 Gateway 进程")
    gateway_sub = gateway_p.add_subparsers(dest="gateway_cmd", help="gateway 子命令")
    gateway_sub.add_parser("start", help="启动 Gateway（前台运行）")
    gateway_sub.add_parser("stop", help="停止 Gateway")
    gateway_sub.add_parser("restart", help="重启 Gateway")
    gateway_sub.add_parser("status", help="查看 Gateway 状态")

    # ── doctor 子命令 ────────────────────────────────────────────────
    subparsers.add_parser("doctor", help="系统健康检查")

    # ── skills 子命令 ────────────────────────────────────────────────
    skills_p = subparsers.add_parser("skills", help="Skill 管理")
    skills_sub = skills_p.add_subparsers(dest="skills_cmd", help="skills 子命令")
    install_p = skills_sub.add_parser("install", help="安装 Skill")
    install_p.add_argument("source", help="ClawHub slug / GitHub URL / 本地 zip 路径")
    skills_sub.add_parser("list", help="列出已安装的 Skill")

    # ── memory 子命令 ────────────────────────────────────────────────
    memory_p = subparsers.add_parser("memory", help="记忆管理")
    memory_sub = memory_p.add_subparsers(dest="memory_cmd", help="memory 子命令")
    search_p = memory_sub.add_parser("search", help="搜索记忆")
    search_p.add_argument("query", help="搜索关键词")

    # ── dashboard 子命令 ──────────────────────────────────────────────
    subparsers.add_parser("dashboard", help="打开 Web UI")

    # ── daemon 子命令（Step 63 新增）───────────────────────────────────
    daemon_p = subparsers.add_parser("daemon", help="守护进程管理")
    daemon_sub = daemon_p.add_subparsers(dest="daemon_cmd", help="daemon 子命令")
    daemon_sub.add_parser("install", help="安装守护进程（开机自启）")
    daemon_sub.add_parser("uninstall", help="卸载守护进程")
    daemon_sub.add_parser("status", help="查看运行状态")
    daemon_logs = daemon_sub.add_parser("logs", help="查看日志")
    daemon_logs.add_argument("-n", "--lines", type=int, default=50, help="显示最近 N 行")

    # ── profile 子命令（Step 64 新增）───────────────────────────────────
    profile_p = subparsers.add_parser("profile", help="Auth Profile 管理")
    profile_sub = profile_p.add_subparsers(dest="profile_cmd", help="profile 子命令")
    profile_sub.add_parser("list", help="列出所有 profiles")
    profile_show = profile_sub.add_parser("show", help="显示 profile 详情")
    profile_show.add_argument("name", nargs="?", default=None, help="Profile 名称（默认显示 active）")

    # ── hooks 子命令（Step 70 新增）─────────────────────────────────────
    # hooks 是 Hook 扩展的管理入口，目前支持 gmail 子命令
    hooks_p = subparsers.add_parser("hooks", help="Hook 扩展管理")
    hooks_sub = hooks_p.add_subparsers(dest="hooks_cmd", help="hooks 子命令")
    # gmail 子命令：管理 Gmail Hook 的授权
    gmail_p = hooks_sub.add_parser("gmail", help="Gmail Hook 管理")
    gmail_sub = gmail_p.add_subparsers(dest="gmail_cmd", help="gmail 子命令")
    # gmail setup：引导用户完成 OAuth 2.0 授权（只需运行一次）
    gmail_sub.add_parser("setup", help="完成 Gmail OAuth 2.0 授权（打开浏览器，只需运行一次）")

    # ── 解析参数 ──────────────────────────────────────────────────────
    args = parser.parse_args()
    config = load_config(args.config)          # 加载配置文件

    # Step 64：设置 profile 环境变量（供 agent.py 读取）
    if args.profile:
        os.environ["OPENCLAW_PROFILE"] = args.profile
        print(f"📌 使用 profile: {args.profile}")

    # ── 处理 --version ────────────────────────────────────────────────
    if args.version:
        print(f"my_openclaw v{VERSION}")
        return

    # ── 无子命令时，默认启动 Gateway ──────────────────────────────────
    if args.command is None:
        cmd_gateway_start(config)
        return

    # ── 路由到各子命令处理函数 ───────────────────────────────────────
    if args.command == "gateway":
        if args.gateway_cmd == "start":
            cmd_gateway_start(config)
        elif args.gateway_cmd == "status":
            cmd_gateway_status(config)
        elif args.gateway_cmd == "stop":
            cmd_gateway_stop(config)
        elif args.gateway_cmd == "restart":
            cmd_gateway_restart(config)
        else:
            gateway_p.print_help()

    elif args.command == "doctor":
        cmd_doctor(args.config)

    elif args.command == "skills":
        if args.skills_cmd == "install":
            asyncio.run(cmd_skills_install(args.source, config))
        elif args.skills_cmd == "list":
            cmd_skills_list(config)
        else:
            skills_p.print_help()

    elif args.command == "memory":
        if args.memory_cmd == "search":
            cmd_memory_search(args.query, config)
        else:
            memory_p.print_help()

    elif args.command == "dashboard":
        cmd_dashboard(config)

    elif args.command == "daemon":
        # Step 63：daemon 守护进程管理
        if args.daemon_cmd == "install":
            cmd_daemon_install()
        elif args.daemon_cmd == "uninstall":
            cmd_daemon_uninstall()
        elif args.daemon_cmd == "status":
            cmd_daemon_status()
        elif args.daemon_cmd == "logs":
            cmd_daemon_logs(args.lines or 50)
        else:
            daemon_p.print_help()

    elif args.command == "profile":
        # Step 64：profile 管理
        if args.profile_cmd == "list":
            cmd_profile_list(config)
        elif args.profile_cmd == "show":
            cmd_profile_show(config, getattr(args, 'name', None))
        else:
            profile_p.print_help()

    elif args.command == "hooks":
        # Step 70：hooks 扩展管理（目前支持 gmail 子命令）
        if args.hooks_cmd == "gmail":
            if args.gmail_cmd == "setup":
                # 引导用户完成 Gmail OAuth 2.0 授权，打开浏览器，只需运行一次
                from hooks.gmail_auth import setup_oauth
                setup_oauth()  # 执行交互式授权流程，成功后保存 token
            else:
                gmail_p.print_help()  # 未知 gmail 子命令，显示帮助
        else:
            hooks_p.print_help()  # 未知 hooks 子命令，显示帮助

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
