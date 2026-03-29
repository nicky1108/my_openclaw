"""
main.py — 程序入口（命令行交互模式）
Step 10：引入 SessionManager，使用 Session 管理对话历史
Upgrade 02：
  1. Agent.run() 改为 async，需要 asyncio.run() 驱动
  2. 工具注册增加 description/parameters（供 function calling 使用）
  3. System Prompt 不再包含 XML 格式说明
  4. Agent 初始化时传入 PromptBuilder
Upgrade 05：
  1. 新增 trust_command 工具注册
  2. 启动时加载 config.json 配置
"""

import os       # 获取当前文件的绝对路径，用于计算 BASE_DIR
import asyncio  # Upgrade02 新增：驱动 async Agent.run()

# 加载 .env 文件中的环境变量（必须在其他导入之前加载）
from dotenv import load_dotenv
load_dotenv()

# 引入各核心模块
from core.tool_registry import ToolRegistry
from core.llm_client import LLMClient
from core.tool_parser import ToolParser
from core.prompt_builder import PromptBuilder       # Upgrade02 新增：构建 tools 参数
from core.session_manager import SessionManager      # Step 10 新增：会话管理器

# 引入 Agent（Upgrade02 升级后的版本）
from agent import Agent

# 引入所有工具 handler
from tools.echo import echo_handler
from tools.file_reader import read_file_handler
from tools.file_writer import write_file_handler
from tools.shell_runner import run_shell_handler, trust_command_handler  # Upgrade05：新增 trust_command_handler
from tools.memory import handle_memory_write, handle_memory_search  # Upgrade04 重命名后的 handler

from core.config_loader import load_config  # Upgrade05：启动时加载配置

# Upgrade33 新增：引入 HeartbeatTask，用于后台定期执行 HEARTBEAT.md 描述的任务
from core.heartbeat import HeartbeatTask

# 项目根目录绝对路径，作为文件工具和 shell 工具的安全边界
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def build_registry() -> ToolRegistry:
    """
    创建并注册所有工具，返回 ToolRegistry 实例。
    Upgrade02：register() 传入 description 和 parameters，供 function calling 使用。
    """
    registry = ToolRegistry()

    # echo 工具：将输入原样返回，用于测试
    registry.register(
        "echo", echo_handler, base_dir="",
        description="将输入原样返回，用于测试",
        parameters=[{"name": "message", "type": "string", "description": "要回显的文字", "required": True}],
    )

    # read_file 工具：读取项目内的文件内容
    registry.register(
        "read_file", read_file_handler, base_dir=BASE_DIR,
        description="读取项目内的文件内容",
        parameters=[{"name": "path", "type": "string", "description": "文件路径", "required": True}],
    )

    # write_file 工具：向文件写入内容（覆盖写）
    registry.register(
        "write_file", write_file_handler, base_dir=BASE_DIR,
        description="向文件写入内容（覆盖写）",
        parameters=[
            {"name": "path", "type": "string", "description": "文件路径", "required": True},
            {"name": "content", "type": "string", "description": "要写入的内容", "required": True},
        ],
    )

    # run_shell 工具：执行 shell 命令（仅限白名单命令）
    registry.register(
        "run_shell", run_shell_handler, base_dir=BASE_DIR,
        description="执行 shell 命令（仅限白名单命令）",
        parameters=[
            {"name": "command", "type": "string", "description": "命令字符串", "required": True},
            {"name": "cwd", "type": "string", "description": "工作目录（可选）", "required": False},
        ],
    )

    # memory_write 工具：把重要信息写入长期记忆
    registry.register(
        "memory_write", handle_memory_write, base_dir="",
        description="把重要信息写入长期记忆，下次对话时还能找到。",
        parameters=[
            {"name": "content", "type": "string", "description": "要记录的内容", "required": True},
            {"name": "category", "type": "string", "description": "分类：user_preference / project_info / decision / general", "required": False},
        ],
    )

    # memory_search 工具：在长期记忆中搜索相关信息
    registry.register(
        "memory_search", handle_memory_search, base_dir="",
        description="在长期记忆中搜索相关信息，用关键词匹配。",
        parameters=[
            {"name": "query", "type": "string", "description": "搜索关键词", "required": True},
            {"name": "limit", "type": "integer", "description": "最多返回几条，默认 5", "required": False},
        ],
    )

    # Upgrade05 新增：trust_command 工具 —— 运行时追加信任命令到白名单
    registry.register(
        "trust_command", trust_command_handler, base_dir="",
        description=(
            "将指定命令追加到本进程的运行时信任白名单，追加后该命令可直接执行无需审批。"
            "注意：此信任仅限当前进程内有效，重启后需重新信任。"
            "Use when: 用户明确说「信任 X 命令」或「允许运行 X」。"
        ),
        parameters=[
            {"name": "command", "type": "string", "description": "要信任的命令名，如 git、npm", "required": True},
            {"name": "reason", "type": "string", "description": "信任原因（可选）", "required": False},
        ],
    )

    return registry


def build_base_system_prompt() -> str:
    """
    返回基础 System Prompt 模板。
    Upgrade02：移除 XML 格式说明和硬编码工具列表，工具信息改由 tools 参数传入 API。
    """
    return """你是一个智能助手，可以使用工具帮助用户完成任务。

注意：只在需要使用工具时才调用，不要重复调用相同的工具和参数。
如果不需要调用工具，直接回答用户的问题即可。"""


async def async_main():
    """
    异步主程序入口：初始化所有模块，使用 Session 管理对话，启动命令行交互。
    Upgrade02：Agent.run() 现在是 async def，需要在 async 函数内 await 调用。
    Upgrade33：集成 HeartbeatTask，在命令行交互期间后台定期执行心跳任务。
    """
    # Upgrade05：启动时加载 config.json 配置（初始化白名单、provider 等）
    config = load_config()

    # 初始化各模块
    registry = build_registry()                 # 创建工具注册表
    base_system_prompt = build_base_system_prompt()  # 构建基础 system prompt
    llm_client = LLMClient()                    # 从环境变量读取 LLM API 配置
    tool_parser = ToolParser()                  # 工具调用解析器
    prompt_builder = PromptBuilder()            # Upgrade02 新增：构建 tools 参数

    # Upgrade02：Agent 初始化时传入 prompt_builder
    agent = Agent(
        registry=registry,
        llm_client=llm_client,
        tool_parser=tool_parser,
        prompt_builder=prompt_builder,   # Upgrade02 新增
    )

    # ── Upgrade33 新增：读取心跳配置并初始化 HeartbeatTask ───────────────────────
    # 从 config.json 的 "heartbeat" 块读取配置，key 不存在时用空 dict 兜底
    hb_config = config.get("heartbeat", {})
    # enabled 默认 True（配置不存在时启用），支持 config 里显式设为 false 来关闭
    hb_enabled = hb_config.get("enabled", True)
    # interval_seconds 默认 60 秒，防止配置缺失时心跳过于频繁或永不触发
    hb_interval = hb_config.get("interval_seconds", 60)

    heartbeat = None  # 心跳实例，disabled 时保持 None，退出时 finally 会跳过 stop()
    if hb_enabled:
        # 创建心跳任务实例，注入 LLM 客户端和工具注册表
        # tool_registry=registry：心跳任务执行时也可以调用已注册的工具（如 write_file）
        heartbeat = HeartbeatTask(
            llm_client=llm_client,
            tool_registry=registry,
            interval=hb_interval,
        )

    # 创建 SessionManager，传入基础 System Prompt
    session_manager = SessionManager(base_system_prompt=base_system_prompt)

    # 为命令行交互创建一个 Session
    session = session_manager.create_session()
    print(f"=== my_openclaw Upgrade 33 ===")
    print(f"会话 ID：{session.session_id}")
    print("升级内容：Heartbeat 心跳任务（定期读取 HEARTBEAT.md 触发独立 LLM 调用）")
    print("输入 'exit' 退出，输入 'sessions' 查看会话信息\n")

    # 启动心跳后台任务（create_task 不阻塞，主循环继续运行）
    if heartbeat:
        await heartbeat.start()

    try:
        while True:
            # 在异步上下文中使用同步 input()（命令行交互场景可以接受短暂阻塞）
            user_input = input("你: ").strip()

            # 退出命令
            if user_input.lower() in ("exit", "quit", "q"):
                print("再见！")
                break

            # 查看当前会话信息（调试用）
            if user_input.lower() == "sessions":
                sessions_info = session_manager.list_sessions()
                print(f"\n[当前活跃会话]")
                for s in sessions_info:
                    print(
                        f"  ID: {s['session_id']} | "
                        f"消息数: {s['message_count']} | "
                        f"最后活跃: {int(s['last_active_at'])}"
                    )
                print()
                continue

            if not user_input:
                continue

            # ── 核心流程：Session 追加用户消息 -> Agent 处理 -> Session 追加回复 ──

            # 1. 把用户消息追加到 Session 历史
            session.add_user_message(user_input)

            # 2. 从 Session 取完整消息历史
            messages = session.get_messages()

            # 3. Upgrade02：await 异步调用 Agent.run()
            #    on_assistant_message / on_tool_result 回调会自动把中间消息写回 Session
            response = await agent.run(
                messages=messages,
                on_assistant_message=session.add_assistant_message,
                on_tool_result=session.add_tool_result,
            )

            # 4. 打印最终回复给用户
            print(f"\nAgent: {response}\n")

    finally:
        # Agent 退出时（正常 exit 或异常），停止心跳后台任务
        # 用 finally 确保即使程序异常退出也能正确清理后台任务
        if heartbeat:
            await heartbeat.stop()


if __name__ == "__main__":
    # Upgrade02：用 asyncio.run() 驱动异步主函数
    asyncio.run(async_main())
