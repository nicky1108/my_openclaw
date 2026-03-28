"""
main.py — 程序入口
Step 10：引入 SessionManager，使用 Session 管理对话历史，修复多轮对话问题
"""

import os  # 获取当前文件的绝对路径，用于计算 BASE_DIR

# 引入各核心模块
from core.tool_registry import ToolRegistry
from core.llm_client import LLMClient
from core.tool_parser import ToolParser
from core.session_manager import SessionManager  # Step 10 新增：会话管理器

# 引入 Agent（Step 10 重构后的版本）
from agent import Agent

# 引入所有工具 handler
from tools.echo import echo_handler
from tools.file_reader import read_file_handler
from tools.file_writer import write_file_handler
from tools.shell_runner import run_shell_handler
from tools.memory import memory_write_handler, memory_search_handler

# 项目根目录绝对路径，作为文件工具和 shell 工具的安全边界
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def build_registry() -> ToolRegistry:
    """创建并注册所有工具，返回 ToolRegistry 实例"""
    registry = ToolRegistry()

    registry.register("echo", echo_handler, base_dir="")
    registry.register("read_file", read_file_handler, base_dir=BASE_DIR)
    registry.register("write_file", write_file_handler, base_dir=BASE_DIR)
    registry.register("run_shell", run_shell_handler, base_dir=BASE_DIR)

    # 记忆工具不需要 base_dir（操作的是固定路径 .openclaw-memory.json）
    registry.register("memory_write", memory_write_handler, base_dir="")
    registry.register("memory_search", memory_search_handler, base_dir="")

    return registry


def build_base_system_prompt() -> str:
    """
    返回基础 System Prompt 模板。
    注意：这里不含记忆内容，记忆由 SessionManager 在创建 Session 时动态注入。
    为什么分开？→ 记忆在每次新建 Session 时才注入（拿到最新记忆），而不是程序启动时就固定
    """
    return """你是一个智能助手，可以使用以下工具帮助用户完成任务。

调用工具时，使用以下 XML 格式：
<function_calls>
<invoke name="工具名">
<parameter name="参数名">参数值</parameter>
</invoke>
</function_calls>

可用工具：

1. echo
   描述：将输入原样返回，用于测试
   参数：message（字符串）

2. read_file
   描述：读取项目内的文件内容
   参数：path（文件路径）

3. write_file
   描述：向文件写入内容（覆盖写）
   参数：path（文件路径），content（要写入的内容）

4. run_shell
   描述：执行 shell 命令（仅限白名单命令）
   参数：command（命令字符串），cwd（工作目录，可选）

5. memory_write
   描述：把重要信息写入长期记忆，下次对话时还能找到。适合记录用户偏好、项目背景、重要决策等。
   参数：content（要记录的内容，必填），category（分类，可选：user_preference / project_info / decision / general）

6. memory_search
   描述：在长期记忆中搜索相关信息，用关键词匹配。
   参数：query（搜索关键词，必填），limit（最多返回几条，可选，默认 5）

注意：只在需要使用工具时才调用，不要重复调用相同的工具和参数。"""


def main():
    """主程序入口：初始化所有模块，使用 Session 管理对话，启动命令行交互"""

    # 初始化各模块
    registry = build_registry()
    base_system_prompt = build_base_system_prompt()
    llm_client = LLMClient()
    tool_parser = ToolParser()

    # Step 10：Agent 不再接收 system_prompt，只负责单轮处理
    agent = Agent(
        registry=registry,
        llm_client=llm_client,
        tool_parser=tool_parser,
    )

    # Step 10：创建 SessionManager，传入基础 System Prompt
    # SessionManager 会在创建 Session 时自动注入最新记忆
    session_manager = SessionManager(base_system_prompt=base_system_prompt)

    # 为命令行交互创建一个 Session（每次启动程序 = 一次新的会话）
    # 不传 session_id → 自动生成随机 ID
    session = session_manager.create_session()
    print(f"=== my_openclaw Step 10 ===")
    print(f"会话 ID：{session.session_id}")
    print("新增：会话管理（Session），多轮对话历史正确保存")
    print("输入 'exit' 退出，输入 'sessions' 查看会话信息\n")

    while True:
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

        # ── 核心流程：Session 追加用户消息 → Agent 处理 → Session 追加回复 ──

        # 1. 把用户消息追加到 Session 历史
        session.add_user_message(user_input)

        # 2. 从 Session 取完整消息历史（含 system prompt + 所有历史 + 这条用户消息）
        messages = session.get_messages()

        # 3. 让 Agent 处理，通过回调实时写回 Session
        #    on_assistant_message：Agent 产生 LLM 回复时回调（含中间的工具调用回复）
        #    on_tool_result：工具执行完后回调
        #    注意：最终回复也会通过 on_assistant_message 回调，所以 Session 里已有完整记录
        #    但 run() 的返回值是「最终文字回复」，我们用它来打印给用户
        response = agent.run(
            messages=messages,
            on_assistant_message=session.add_assistant_message,
            on_tool_result=session.add_tool_result,
        )

        # 4. 打印最终回复给用户
        print(f"\nAgent: {response}\n")


if __name__ == "__main__":
    main()
