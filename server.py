"""
server.py -- Web 服务入口
Upgrade 03：支持 Session 持久化，服务启动时自动恢复历史 Session
Upgrade 05：CORS 白名单配置化 + Token 认证 + trust_command 工具注册
Upgrade 07：Skill 多目录加载 + 工具隔离 + 文件监听热加载 + 斜杠命令
Upgrade 08：Adapter 自动注册 + 渠道配置热重载 + 管理接口
Upgrade 09：CSP 安全头 + 静态文件路径安全检查
Step 65：Config 热重载 + Context Window Guard
"""

import os                                  # 文件路径操作（拼接 Skill 目录、展开 ~）
import asyncio                             # 异步事件循环（获取 loop 传给 SkillWatcher）
import signal                              # Upgrade08：SIGHUP 信号处理（热重载渠道配置）
import logging                             # 标准日志模块（替代部分 print 输出）
import mimetypes                           # Upgrade09：自动推断文件 MIME 类型
from pathlib import Path                   # 路径对象（比 os.path 更方便的路径操作）
from contextlib import asynccontextmanager  # 异步上下文管理器（FastAPI lifespan 需要）

# 加载环境变量（必须在其他模块导入之前，确保 OPENAI_API_KEY 等变量已可用）
from dotenv import load_dotenv
load_dotenv()

# Upgrade 13：模型配置加载
from core.model_config import load_llm_config

# FastAPI 核心组件
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, HTTPException  # Upgrade05：Request 用于获取客户端 IP；Upgrade09：HTTPException 用于路径安全
from fastapi.middleware.cors import CORSMiddleware  # CORS 中间件（跨域请求支持）
from fastapi.staticfiles import StaticFiles          # 静态文件服务
from fastapi.responses import FileResponse, HTMLResponse           # 文件响应（返回 index.html）

# Upgrade09：安全响应头中间件
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.responses import Response as StarletteResponse

# 核心模块
from core.tool_registry import ToolRegistry          # 工具注册表（管理所有工具的 handler）
from core.llm_client import LLMClient                # LLM 客户端（调用大模型 API）

# ── Step 74：结构化日志初始化 ─────────────────────────────────────────────
from logging_ import setup_logging  # 导入日志初始化函数
from logging_.broadcaster import init_broadcaster, get_log_broadcaster  # Step 77：日志广播器
from api.logs import router as logs_router  # Step 77：日志分析 API

# 在所有模块加载前初始化日志（最早调用，确保所有模块日志输出为 JSONL）
setup_logging(
    log_dir="logs",       # 日志目录
    level="INFO",         # 最低日志级别
    console=True          # 开发模式：终端输出可读文本
)
from core.tool_parser import ToolParser              # 工具调用解析器
from core.prompt_builder import PromptBuilder        # 构建 OpenAI function calling 的 tools 参数
from core.session_manager import SessionManager      # 会话管理器（Session 持久化）
from core.config_loader import load_config, get_allowed_origins  # Upgrade05：配置加载器
from core.skill_watcher import SkillWatcher          # Upgrade07：Skill 文件监听器（热加载）
from gateway.config_watcher import create_config_watcher  # Step 65：Config 热重载
from agent import Agent                              # Agent 核心执行循环
from gateway.gateway import Gateway                  # Gateway 消息路由层
from gateway.protocol import EventFrame              # Upgrade07：event 帧（推送热加载通知）

# Upgrade08：渠道自动注册 + 配置加载
from channels.config import auto_register_adapters, load_channel_configs, ChannelRegistry

# Upgrade07：Skill 加载器（多目录 + 工具隔离）
from skills.skill_loader import SkillLoader

# 工具 handler（内置工具）
from tools.echo import echo_handler                  # echo 回显工具
from tools.file_reader import read_file_handler      # 文件读取工具
from tools.file_writer import write_file_handler     # 文件写入工具
from tools.shell_runner import run_shell_handler, trust_command_handler  # Shell 执行 + 信任命令
from tools.memory import handle_memory_write, handle_memory_search, handle_memory_summary_update  # 长期记忆读写 + 摘要更新
from tools.send_card import SKILL_HANDLERS as send_card_handlers, SKILL_TOOL_SCHEMAS as send_card_schemas  # Upgrade16：发送卡片工具
from tools.web_search import SKILL_HANDLERS as web_search_handlers, SKILL_TOOL_SCHEMAS as web_search_schemas  # Upgrade17：网络搜索工具（DuckDuckGo，无需 API Key）
from tools.web_fetch import SKILL_HANDLERS as web_fetch_handlers, SKILL_TOOL_SCHEMAS as web_fetch_schemas    # Upgrade17：网页内容获取工具（HTML→Markdown，内置 SSRF 防护）
from tools.edit import SKILL_HANDLERS as edit_handlers, SKILL_TOOL_SCHEMAS as edit_schemas                  # Upgrade17：精准文件字符串替换工具
from tools.cron_tools import SKILL_HANDLERS as cron_handlers, SKILL_TOOL_SCHEMAS as cron_schemas           # Upgrade20：定时任务工具（schedule_task / list_tasks / cancel_task）
from tools.spawn_tools import SKILL_HANDLERS as spawn_handlers, SKILL_TOOL_SCHEMAS as spawn_schemas         # Upgrade21：子代理工具（spawn_agent / spawn_agents_parallel）
from tools.apply_patch import apply_patch                                                                   # Upgrade24：原子性批量文件操作工具
from tools.acp_tools import SKILL_HANDLERS as acp_handlers, SKILL_TOOL_SCHEMAS as acp_schemas               # Upgrade29：ACP 跨进程协议工具
from tools.session_tools import SKILL_HANDLERS as session_handlers, SKILL_TOOL_SCHEMAS as session_schemas   # Upgrade39：Session 状态工具
from tools.message_tools import SKILL_HANDLERS as message_handlers, SKILL_TOOL_SCHEMAS as message_schemas   # Upgrade40：主动发消息工具
from tools.agents_tools import SKILL_HANDLERS as agents_handlers, SKILL_TOOL_SCHEMAS as agents_schemas     # Upgrade41：agents_list 工具
from tools.skill_tools import SKILL_HANDLERS as skill_inst_handlers, SKILL_TOOL_SCHEMAS as skill_inst_schemas  # Upgrade42：skill_install 工具
# 新增工具（对标 OpenClaw 官方）
from tools.process_tools import SKILL_HANDLERS as process_handlers, SKILL_TOOL_SCHEMAS as process_schemas       # process：后台进程管理
from tools.code_execution import SKILL_HANDLERS as code_exec_handlers, SKILL_TOOL_SCHEMAS as code_exec_schemas  # code_execution：沙盒 Python
from tools.image_generate import SKILL_HANDLERS as image_gen_handlers, SKILL_TOOL_SCHEMAS as image_gen_schemas  # image_generate：AI 图像生成
from tools.gateway_tools import SKILL_HANDLERS as gateway_handlers, SKILL_TOOL_SCHEMAS as gateway_schemas       # gateway：服务管理
from core.cron_manager import cron_manager                                                                 # Upgrade20：定时任务管理器（全局单例）
from core.hooks import hook_registry                                                                       # Upgrade25：Hooks 事件体系
from core.builtin_hooks import register_builtin_hooks                                                      # Upgrade25：内置示例 hook

# 项目根目录绝对路径（作为文件工具和 shell 工具的安全边界）
BASE_DIR = Path(__file__).parent

# Upgrade43A 新增：记录服务启动时间，用于计算 uptime
import time as _time                                         # 时间模块，用于记录启动时间戳
_start_time: float = _time.time()                            # 服务启动时间戳（秒级精度）

# Upgrade09：静态文件目录路径（用于路径安全检查）
STATIC_DIR = os.path.join(BASE_DIR, "static")


def is_within_dir(base_dir: str, target_path: str) -> bool:
    """
    检查 target_path 是否在 base_dir 目录内。
    防止路径遍历攻击（如 ../../etc/passwd）。

    原理：用 os.path.realpath 解析所有符号链接和 ../，
    然后检查解析后的路径是否以 base_dir 的真实路径开头。
    """
    # 获取 base_dir 的真实绝对路径（解析所有 ../、软链接）
    real_base = os.path.realpath(base_dir)
    # 获取 target_path 的真实绝对路径
    real_target = os.path.realpath(target_path)
    # startswith 检查：target 必须在 base 目录内
    return real_target.startswith(real_base + os.sep) or real_target == real_base

# 日志配置（Upgrade07 统一用 logging 替代部分 print）
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ── Skill 目录配置（多目录，按优先级从高到低）────────────────────────────────
_WORKSPACE_SKILLS_DIR = os.path.join(os.path.dirname(__file__), "skills")  # workspace 级（最高优先级）
_USER_SKILLS_DIR = os.path.expanduser("~/.my_openclaw/skills")             # user 级（次优先级）

# 确保 user 级目录存在（首次运行自动创建，不影响已有目录）
os.makedirs(_USER_SKILLS_DIR, exist_ok=True)

# 多目录初始化 SkillLoader：优先级顺序 [workspace, user]
# workspace 级（项目内 skills/）覆盖 user 级（~/.my_openclaw/skills/），方便项目定制
skill_loader = SkillLoader(skills_dirs=[_WORKSPACE_SKILLS_DIR, _USER_SKILLS_DIR])


def build_registry() -> ToolRegistry:
    """创建并注册所有内置工具，返回 ToolRegistry 实例"""
    registry = ToolRegistry()  # 创建空的工具注册表

    # echo 工具：将输入原样返回，用于测试 Agent 工具调用链路
    registry.register(
        "echo", echo_handler, base_dir="",
        description="将输入原样返回，用于测试",
        parameters=[{"name": "message", "type": "string", "description": "要回显的文字", "required": True}],
    )

    # read_file 工具：读取项目内的文件内容（受 BASE_DIR 安全边界限制）
    registry.register(
        "read_file", read_file_handler, base_dir=BASE_DIR,
        description="读取项目内的文件内容",
        parameters=[{"name": "path", "type": "string", "description": "文件路径", "required": True}],
    )

    # write_file 工具：向文件写入内容（覆盖写，受 BASE_DIR 安全边界限制）
    registry.register(
        "write_file", write_file_handler, base_dir=BASE_DIR,
        description="向文件写入内容（覆盖写）",
        parameters=[
            {"name": "path", "type": "string", "description": "文件路径", "required": True},
            {"name": "content", "type": "string", "description": "要写入的内容", "required": True},
        ],
    )

    # run_shell 工具：执行 shell 命令（仅限白名单命令，防止命令注入）
    # Upgrade17：新增 workdir（指定工作目录）和 background（后台运行）两个参数
    registry.register(
        "run_shell", run_shell_handler, base_dir=BASE_DIR,
        description=(
            "执行 shell 命令（仅限白名单命令，防止命令注入）。"
            "workdir 参数可指定命令运行目录（默认继承当前目录）；"
            "background=true 时后台运行，立即返回进程 PID，不等待结束。"
        ),
        parameters=[
            {"name": "command", "type": "string", "description": "命令字符串", "required": True},
            {"name": "workdir", "type": "string", "description": "命令运行的工作目录（相对或绝对路径，默认继承当前目录）", "required": False},
            {"name": "background", "type": "boolean", "description": "设为 true 时后台运行，立即返回进程 PID；默认 false（等待命令结束）", "required": False},
            {"name": "explanation", "type": "string", "description": "命令用途说明（用于审批弹窗显示）", "required": False},
        ],
    )

    # memory_write 工具：把重要信息写入长期记忆
    registry.register(
        "memory_write", handle_memory_write, base_dir="",
        description="把重要信息写入长期记忆，下次对话时还能找到。",
        parameters=[
            {"name": "content", "type": "string", "description": "要记录的内容，一句话简洁描述，不超过 100 字", "required": True},
            {"name": "category", "type": "string", "description": "分类：user_preference / project_info / decision / general", "required": False},
        ],
    )

    # memory_search 工具：在长期记忆中搜索相关信息
    registry.register(
        "memory_search", handle_memory_search, base_dir="",
        description="在长期记忆中搜索相关信息，用关键词匹配。",
        parameters=[
            {"name": "keyword", "type": "string", "description": "搜索关键词，尽量具体（如人名、事件名、偏好描述）", "required": True},
        ],
    )

    # Upgrade13 新增：memory_summary_update 工具 —— 更新 MEMORY.md 摘要层中指定段落
    registry.register(
        "memory_summary_update", handle_memory_summary_update, base_dir="",
        description=(
            "更新长期记忆摘要（MEMORY.md）中指定段落的内容。"
            "用于记录用户身份、核心偏好、项目关键约定等「始终需要记住」的信息。"
            "与 memory_write（写日记）不同，这里的内容每次启动都会注入 System Prompt，无需搜索即可获取。"
        ),
        parameters=[
            {"name": "section", "type": "string", "description": "要更新的段落名称，如「用户信息」「核心偏好」「项目约定」", "required": True},
            {"name": "content", "type": "string", "description": "该段落的新内容，会完全替换原有内容，请写完整", "required": True},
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

    # Upgrade16 新增：send_card 工具 —— 发送钉钉 ActionCard 交互卡片
    # 从 SKILL_TOOL_SCHEMAS 取出 schema，转换为 ToolRegistry 的 parameters 格式
    send_card_schema = send_card_schemas[0]  # send_card 只有一个 schema
    send_card_params = send_card_schema.get("parameters", {}).get("properties", {})
    send_card_required = send_card_schema.get("parameters", {}).get("required", [])
    # 转换为 list[dict] 格式
    send_card_parameters = [
        {
            "name": name,
            "type": prop.get("type", "string"),
            "description": prop.get("description", ""),
            "required": name in send_card_required,
        }
        for name, prop in send_card_params.items()
    ]
    registry.register(
        "send_card", send_card_handlers["send_card"], base_dir="",
        description=send_card_schema.get("description", ""),
        parameters=send_card_parameters,
    )

    # ── Upgrade17 新增：注册工具公共函数（从 schema 中提取 description 和 parameters）──
    # Upgrade21 修改：同时传递完整的 JSON Schema，支持嵌套数组/对象的参数校验
    def _register_from_schema(tool_name, handler, schema_list):
        """
        通用注册函数：从 SKILL_TOOL_SCHEMAS 列表中提取第一个 schema 的 description 和 parameters，
        自动转换格式后注册到 ToolRegistry。
        与 send_card 的注册逻辑保持一致，减少重复代码。
        Upgrade21：同时传递完整的 JSON Schema，支持复杂参数类型（嵌套数组/对象）的校验。
        """
        schema = schema_list[0]  # 取第一个（也是唯一一个）schema
        props = schema.get("parameters", {}).get("properties", {})       # 取参数属性字典
        required_fields = schema.get("parameters", {}).get("required", [])  # 取必填字段列表
        # 把 JSON Schema properties 转为 ToolRegistry 的 list[dict] 格式
        params = [
            {
                "name": name,                              # 参数名
                "type": prop.get("type", "string"),        # 参数类型
                "description": prop.get("description", ""),  # 参数描述
                "required": name in required_fields,       # 是否必填
            }
            for name, prop in props.items()
        ]
        # Upgrade21：提取完整的 parameters 对象作为 JSON Schema
        full_json_schema = schema.get("parameters", {"type": "object", "properties": {}})
        registry.register(
            tool_name, handler, base_dir="",
            description=schema.get("description", ""),    # 工具描述
            parameters=params,                             # 参数列表（简化版，供 get_definitions 使用）
            json_schema=full_json_schema,                  # Upgrade21：完整的 JSON Schema，用于参数校验
        )

    # 注册 web_search：通过 DuckDuckGo 搜索实时信息（无需 API Key）
    _register_from_schema("web_search", web_search_handlers["web_search"], web_search_schemas)

    # 注册 web_fetch：获取指定 URL 的网页内容，转为 Markdown（内置 SSRF 防护）
    _register_from_schema("web_fetch", web_fetch_handlers["web_fetch"], web_fetch_schemas)

    # 注册 edit：精准文件字符串替换（old_str 唯一性检查，比 write_file 更安全）
    _register_from_schema("edit", edit_handlers["edit"], edit_schemas)

    # ── Upgrade20 新增：注册定时任务工具（schedule_task / list_tasks / cancel_task）──
    # 遍历 cron_tools 的所有 schema，逐个注册到 ToolRegistry
    for cron_schema in cron_schemas:
        cron_tool_name = cron_schema["name"]                   # 工具名（如 schedule_task）
        cron_handler = cron_handlers[cron_tool_name]           # 对应的处理函数
        _register_from_schema(cron_tool_name, cron_handler, [cron_schema])  # 复用通用注册函数

    # ── Upgrade21 新增：注册子代理工具（spawn_agent / spawn_agents_parallel）──
    # 遍历 spawn_tools 的所有 schema，逐个注册到 ToolRegistry
    for spawn_schema in spawn_schemas:
        spawn_tool_name = spawn_schema["name"]                 # 工具名（如 spawn_agent）
        spawn_handler = spawn_handlers[spawn_tool_name]        # 对应的处理函数
        _register_from_schema(spawn_tool_name, spawn_handler, [spawn_schema])  # 复用通用注册函数

    # ── Upgrade24 新增：注册 apply_patch 批量文件操作工具 ─────────────────────
    registry.register(
        "apply_patch", apply_patch, base_dir=BASE_DIR,
        description=(
            "原子性批量文件操作工具。支持在一次调用中同时新增、修改、删除多个文件。"
            "比多次调用 file_writer/edit 更高效、更安全（原子性）。\n\n"
            "格式示例：\n"
            "*** Begin Patch\n"
            "*** Add File: src/new.py\ndef hello(): pass\n"
            "*** Update File: src/main.py\n@@ 在 main 末尾\n-    old_call()\n+    hello()\n"
            "*** Delete File: src/old.py\n"
            "*** End Patch"
        ),
        parameters=[
            {"name": "patch_text", "type": "string", "description": "完整的 patch 文本，以 '*** Begin Patch' 开头，'*** End Patch' 结尾", "required": True},
            {"name": "base_dir", "type": "string", "description": "工作目录路径，文件路径相对于此目录（默认 '.'）", "required": False},
        ],
    )

    # ── Upgrade29 新增：注册 ACP 跨进程工具（acp_send / acp_abort）────────────
    # 遍历 acp_tools 的所有 schema，逐个注册到 ToolRegistry
    for acp_schema in acp_schemas:
        acp_tool_name = acp_schema["function"]["name"]         # 工具名（如 acp_send）
        acp_handler = acp_handlers[acp_tool_name]              # 对应的处理函数
        _register_from_schema(acp_tool_name, acp_handler, [acp_schema])  # 复用通用注册函数

    # ── Upgrade39 新增：注册 Session 状态工具（session_status / sessions_list / sessions_history）──
    # 遍历 session_tools 的所有 schema，逐个注册到 ToolRegistry
    for session_schema in session_schemas:
        session_tool_name = session_schema["name"]              # 工具名（如 session_status）
        session_handler = session_handlers[session_tool_name]   # 对应的处理函数
        _register_from_schema(session_tool_name, session_handler, [session_schema])  # 复用通用注册函数

    # ── Upgrade40 新增：注册 message 主动发消息工具 ───────────────────────────────
    # message 工具支持 send / reply / broadcast / reaction 四种操作
    for message_schema in message_schemas:
        message_tool_name = message_schema["function"]["name"]   # 工具名（message）
        message_handler = message_handlers[message_tool_name]    # 对应的处理函数
        _register_from_schema(message_tool_name, message_handler, [message_schema])  # 复用通用注册函数

    # ── Upgrade41 新增：注册 agents_list 工具 ───────────────────────────────
    # agents_list 用于查询系统中所有可用的子 Agent
    for agents_schema in agents_schemas:
        agents_tool_name = agents_schema["function"]["name"]     # 工具名（agents_list）
        agents_handler = agents_handlers[agents_tool_name]      # 对应的处理函数
        _register_from_schema(agents_tool_name, agents_handler, [agents_schema])  # 复用通用注册函数

    # ── Upgrade42 新增：注册 skill_install / skill_search 工具 ──────────────────
    for skill_inst_schema in skill_inst_schemas:
        skill_inst_tool_name = skill_inst_schema["name"]                   # 工具名（扁平格式）
        skill_inst_handler = skill_inst_handlers[skill_inst_tool_name]     # 对应的处理函数
        _register_from_schema(skill_inst_tool_name, skill_inst_handler, [skill_inst_schema])

    # ── Step 75：注册 media（多媒体理解）工具 ─────────────────────────────────
    # 图片分析、视频分析、音频转文字，任一依赖缺失时优雅降级
    try:
        # 分别导入三个子工具的 handler 和 schema
        from tools.media.image_tool import SKILL_HANDLERS as IMG_H, SKILL_TOOL_SCHEMAS as IMG_S
        from tools.media.video_tool import SKILL_HANDLERS as VID_H, SKILL_TOOL_SCHEMAS as VID_S
        from tools.media.audio_tool import SKILL_HANDLERS as AUD_H, SKILL_TOOL_SCHEMAS as AUD_S
        
        # 合并到工具注册表
        _register_from_schema("media_analyze_image", IMG_H["media_analyze_image"], IMG_S)
        _register_from_schema("media_analyze_video", VID_H["media_analyze_video"], VID_S)
        _register_from_schema("media_transcribe_audio", AUD_H["media_transcribe_audio"], AUD_S)
        
        logger.info("[Skill] media 工具已注册（图片/视频/音频，共 3 个工具）")
    except ImportError as e:
        # 依赖未安装时优雅降级，不影响其他功能
        logger.warning(f"[Skill] media 工具加载失败（缺少依赖）: {e}")

    # ── Step 76：注册 tts（文字转语音）工具 ───────────────────────────────────
    # 优先 Edge TTS（高音质，免费），自动降级到系统 TTS
    try:
        # 导入 TTS 工具的 handler 和 schema
        from tools.tts.tts_tool import SKILL_HANDLERS as TTS_H, SKILL_TOOL_SCHEMAS as TTS_S
        # 合并到工具注册表
        _register_from_schema("tts_speak", TTS_H["tts_speak"], [TTS_S[0]])
        _register_from_schema("tts_synthesize_file", TTS_H["tts_synthesize_file"], [TTS_S[1]])
        logger.info("[Skill] tts 工具已注册（tts_speak + tts_synthesize_file，共 2 个工具）")
    except ImportError as e:
        # TTS 依赖未安装时优雅降级
        logger.warning(f"[Skill] tts 工具加载失败: {e}")

    # ── 新增：注册 process（后台进程管理）工具 ───────────────────────────────
    for proc_schema in process_schemas:
        proc_tool_name = proc_schema["name"]
        proc_handler = process_handlers[proc_tool_name]
        _register_from_schema(proc_tool_name, proc_handler, [proc_schema])
    logger.info(f"[Tool] process 工具已注册（{len(process_schemas)} 个）")

    # ── 新增：注册 code_execution（沙盒 Python）工具 ─────────────────────────
    for code_schema in code_exec_schemas:
        code_tool_name = code_schema["name"]
        code_handler = code_exec_handlers[code_tool_name]
        _register_from_schema(code_tool_name, code_handler, [code_schema])
    logger.info(f"[Tool] code_execution 工具已注册（{len(code_exec_schemas)} 个）")

    # ── 新增：注册 image_generate（AI 图像生成）工具 ─────────────────────────
    for img_schema in image_gen_schemas:
        img_tool_name = img_schema["name"]
        img_handler = image_gen_handlers[img_tool_name]
        _register_from_schema(img_tool_name, img_handler, [img_schema])
    logger.info(f"[Tool] image_generate 工具已注册（{len(image_gen_schemas)} 个）")

    # ── 新增：注册 gateway（服务管理）工具 ───────────────────────────────────
    for gw_schema in gateway_schemas:
        gw_tool_name = gw_schema["name"]
        gw_handler = gateway_handlers[gw_tool_name]
        _register_from_schema(gw_tool_name, gw_handler, [gw_schema])
    logger.info(f"[Tool] gateway 工具已注册（{len(gateway_schemas)} 个）")

    return registry


def _load_identity_files() -> dict[str, str]:
    """
    加载所有需要注入的身份文件（SOUL.md、IDENTITY.md、USER.md、MEMORY.md、AGENTS.md）

    搜索路径优先级：当前目录 > ~/.workbuddy > memory 目录

    Returns:
        {file_name: content} dict，只包含实际存在且非空的文件
    """
    import pathlib

    # 定义搜索路径（按优先级排序）
    search_dirs = [
        pathlib.Path("."),                      # 当前目录
        pathlib.Path.home() / ".workbuddy",     # 用户 home 目录下的 .workbuddy
        pathlib.Path("memory"),                 # memory 子目录
    ]

    # 目标文件列表
    target_files = ["SOUL.md", "IDENTITY.md", "USER.md", "MEMORY.md", "AGENTS.md"]

    files = {}  # 存储找到的文件内容

    for fname in target_files:
        for d in search_dirs:
            path = d / fname
            if path.exists():
                try:
                    content = path.read_text(encoding="utf-8")
                    if content.strip():  # 只包含非空文件
                        files[fname] = content
                    break  # 找到后不再搜索其他目录
                except Exception:
                    pass  # 读取失败，继续搜索其他目录

    return files


def build_base_system_prompt() -> str:
    """
    返回基础 System Prompt 模板。
    Upgrade 13：读取 memory/MEMORY.md 摘要并注入，追加召回规则和去重规则。
    Upgrade 26：接入 BootstrapBudget 预算管理，支持多身份文件注入和 token 截断。
    Upgrade 36：注入 NO_REPLY 静默标记说明（从 config.json 读取，支持自定义）。
    Step 67：集成 Bootstrap Files Hook，自动注入上下文文件。
    """
    from core.bootstrap_budget import bootstrap_budget

    # Upgrade36：从配置读取静默 Token（默认 NO_REPLY，可自定义）
    # 用于 System Prompt 中告知 LLM 何时可以静默
    config = load_config()
    no_reply_token = config.get("no_reply_token", "NO_REPLY")

    # ── 加载所有身份文件 ────────────────────────────────────────────────────
    identity_files = _load_identity_files()

    # ── 使用 BootstrapBudget 构建注入块（支持预算管理和截断）───────────────────
    injection_text = ""
    if bootstrap_budget and bootstrap_budget.enabled:
        # 预算管理已启用，使用预算管理器处理截断
        injection_text, warnings = bootstrap_budget.build_injection_block(identity_files)
        # 截断警告写入日志（不显示给用户）
        for w in warnings:
            logger.info(f"[Bootstrap Budget] {w}")
    else:
        # 预算管理未启用，直接拼接所有文件（旧行为）
        parts = []
        for fname, content in identity_files.items():
            parts.append(f"## {fname}\n{content}")
        injection_text = "\n\n".join(parts)

    # ── 构建 MEMORY.md 摘要部分（兼容旧版本，如果 MEMORY.md 不在 identity_files 中）───
    memory_summary_section = ""
    if "MEMORY.md" in identity_files and not injection_text:
        # 如果 budget 未启用但 MEMORY.md 存在，使用旧格式
        memory_summary = identity_files["MEMORY.md"]
        memory_summary_section = f"""
## 核心记忆摘要（始终有效，无需搜索）

{memory_summary}

"""

    # ── 构建最终 System Prompt ──────────────────────────────────────────────
    # 如果有身份文件注入内容，放在前面
    identity_section = ""
    if injection_text:
        identity_section = f"\n{injection_text}\n"

    # 从 config.json 读取身份配置
    identity_cfg = config.get("identity", {})
    agent_name = identity_cfg.get("name", "助手")
    agent_emoji = identity_cfg.get("emoji", "🤖")

    return f"""你是一个智能助手，可以使用工具帮助用户完成任务。

## 你的身份

你的名字是「{agent_name}」。当用户问你是谁、你叫什么名字时，请回答你是{agent_name}。
{agent_emoji} {agent_name} 是一个 AI 助手，专注于帮助用户解决问题、写代码、查资料。
{identity_section}
{memory_summary_section}
## 重要规则

**用户名字保持原文，不要翻译**：
- 用户说「我叫 Haixu」，你就记住并称呼他为「Haixu」
- 绝对不要把「Haixu」翻译成「海旭」或其他中文形式
- 所有用户提供的英文名、拼音名都保持原样使用
- **回复中不要对名字使用 Markdown 格式（如 **粗体**），保持纯文本**

## 工具调用原则
- 只在需要使用工具时才调用，不要重复调用相同的工具和参数。
- 如果不需要调用工具，直接回答用户的问题即可。

## 长期记忆原则
你拥有长期记忆能力（`memory_write` / `memory_search` 工具）。

**关键规则：直接调用 `memory_write` 保存，绝对不询问用户「是否需要保存」「要我记住吗」。**
发现值得记住的信息时，在回复的同时静默调用工具写入，用户无需感知这个过程。

**主动调用 `memory_write` 的场景：**
- 用户告知姓名、身份、职业、所在地等个人信息
- 用户表达明确的偏好或习惯（如「我喜欢简洁的回答」「我用 Python」）
- 用户纠正了你的错误认知（如「不，我叫 X 不是 Y」）
- 重要的决策或结论（如「我们决定用方案 A」）
- 项目关键信息（如技术栈、架构约定）

**不需要保存的内容：**
- 临时性问题（如「今天天气怎样」）
- 已经在记忆里的信息（避免重复写入）
- 可以从对话上下文直接推导的信息

**主动调用 `memory_search` 的场景：**
- 用户提到「上次」「之前」「你还记得」等字眼
- 你不确定是否已有相关背景信息时，先搜索再回答

**写入前去重检查：**
调用 `memory_write` 之前，先执行 `memory_search` 确认是否已有相似内容。
如果搜索结果包含语义相近的条目，跳过写入，不重复记录。

**两类记忆工具的使用场景：**
- `memory_write`：记录具体事件、临时信息、对话中发现的事实（写入日期文件，可搜索）
- `memory_summary_update`：更新用户身份、核心偏好、项目关键约定（写入 MEMORY.md，每次启动都可见）

判断原则：
- 「用户叫 XX」→ 用 `memory_summary_update` 更新「用户信息」段落
- 「我们今天决定用方案 A」→ 用 `memory_write` 写日记，若属于项目约定也同时用 `memory_summary_update` 更新「项目约定」
- 「今天天气不错」→ 不需要保存

## 记忆召回规则

回答以下类型的问题时，**必须先调用 `memory_search` 检索记忆，再回答**：
- 用户的过往偏好、习惯、身份信息（如「我上次说我叫什么？」）
- 之前讨论过的决策、技术选型、项目约定（如「我们选了哪个方案？」）
- 历史任务的结论或进展（如「上次那个 bug 解决了吗？」）
- 任何涉及「上次 / 之前 / 我们曾经」的问题

**召回流程**：
1. 调用 `memory_search` 搜索相关关键词
2. 如果搜到结果，调用 `memory_get` 获取具体内容
3. 结合记忆内容回答，可在回答中以「根据我的记录...」引出

**如果搜索后仍不确定**：
明确告诉用户「我搜过记忆但没找到相关内容」，不要凭空猜测过往信息。

## 新增工具说明（Upgrade 17）

### web_search — 网络搜索
- **适用**：需要最新信息、查阅某个话题、找文档链接
- **建议**：先用 web_search 找到相关 URL，再用 web_fetch 获取全文
- **限制**：每次最多 10 条结果，搜索词要精准

### web_fetch — 获取网页内容
- **适用**：阅读指定 URL 的文档、技术文章、API 响应
- **安全**：内网地址（127.0.0.1、192.168.x.x 等）会被自动拒绝
- **限制**：内容截断在 8000 字符，如需更多可设 max_chars 参数

### edit — 精准文件修改
- **适用**：修改文件某一段内容，不想整体覆写时使用
- **重要**：old_str 必须在文件中唯一存在，否则报错
- **技巧**：修改前先用 read_file 读取文件内容，确认 old_str 的精确形式

### apply_patch — 批量文件操作（Upgrade 24）
- **适用**：同时操作多个文件（新增、修改、删除）
- **优势**：原子性——所有操作要么全部成功，要么全部回滚，不会半成功
- **使用时机**：
  - 多文件新建：需要创建 2 个以上新文件时
  - 跨文件重构：需要同时修改多个文件时
  - 新增+删除组合：需要新增某文件并删除旧文件时
- **格式**：以 `*** Begin Patch` 开头，`*** End Patch` 结尾
  - `*** Add File: <路径>` —— 新增文件，后面跟完整内容
  - `*** Update File: <路径>` —— 修改文件，后面跟 diff（`-` 删除行，`+` 新增行）
  - `*** Delete File: <路径>` —— 删除文件
- **单文件操作**：仍使用 write_file 或 edit 工具

### run_shell 增强参数（Upgrade 17）
- **workdir**：指定命令运行的工作目录（如 `/tmp` 或 `src/`）
- **background**：设为 `true` 后台运行，立即返回 PID，不等待结束

## 定时任务工具（Upgrade 20）

### schedule_task -- 注册定时任务
- **适用**：用户要求「每天 X 时执行 Y」「隔 N 分钟检查一次」「明天 X 时提醒我」
- **description**：填写一条自然语言指令，触发时 Agent 会执行这条指令
- **schedule 格式**：
  - `cron: 0 8 * * *` -- 每天 8 点（cron 5 段表达式：分 时 日 月 周）
  - `interval: 3600`  -- 每 3600 秒执行一次（最小 10 秒）
  - `once: 2026-04-01 09:00` -- 指定时间执行一次
- **持久化**：注册后会保存，重启 Agent 也不丢失

### list_tasks -- 查看定时任务
查看所有已注册的定时任务及下次执行时间，无参数。

### cancel_task -- 取消定时任务
取消指定 task_id 的任务，取消后不再执行。

**使用约定**：
- 注册任务前，先用简短的 task_id 命名（如 morning_report），方便以后取消
- 一次性提醒用 once 格式；周期性任务用 cron 或 interval
- 任务执行时结果会发到指定渠道，确认 channel_id 和 user_id 正确

## 子代理工具（Upgrade 21）

### spawn_agent — 生成单个子代理
- **适用**：任务需要独立 context、定制角色，或分步骤处理
- **system_prompt**：可以定制专家角色，如「你是 Python 专家，专注代码审查」
- **allowed_tools**：如果只需要子代理使用特定工具，在这里列出工具名
- **限制**：最大嵌套深度 3 层（不要在子代理里无限 spawn 子代理）

### spawn_agents_parallel — 并发多个子代理
- **适用**：多个独立任务可以同时跑，最后汇总结果
- **数量上限**：最多 5 个子代理并发
- **结果格式**：返回所有子代理结果的汇总，顺序与 tasks 列表一致

**使用约定**：
- 单个任务需要独立处理时，用 spawn_agent
- 多个互不依赖的任务，用 spawn_agents_parallel
- 不要在简单任务上用 spawn_agent（overhead 太高）
- 子代理的结果格式：`[子代理结果] agent_id=xxx，状态=成功，结果：...`

## 静默回复规则（Upgrade 36）

当你判断当前情况不需要向用户发送任何消息时，请只输出单词 `{no_reply_token}`，不要输出任何其他内容。

**适用场景**：
- 你收到的是系统内部消息或任务完成通知，不需要向用户汇报
- 你已执行完任务但判断用户不需要确认消息
- 消息来自其他 Bot 或自动化系统，不需要回复
- 心跳任务执行后无需通知用户

**不适用场景**：
- 用户的真实提问（即使很简单，也要回答）
- 需要用户确认的操作
- 出错时（应该告知错误，而不是静默）
"""

    # ── Step 67：注入上下文文件内容 ──────────────────────────────────────────
    try:
        from hooks.bundled.bootstrap_files_hook import inject_bootstrap_context
        import asyncio
        
        # 构建基础提示词（移除f-string前缀以便处理）
        base_prompt_lines = [
            "你是一个智能助手，可以使用工具帮助用户完成任务。",
            "",
            "## 你的身份",
            "",
            f"你的名字是「{agent_name}」。当用户问你是谁、你叫什么名字时，请回答你是{agent_name}。",
            f"{agent_emoji} {agent_name} 是一个 AI 助手，专注于帮助用户解决问题、写代码、查资料。",
            identity_section,
            memory_summary_section,
            "## 重要规则",
            # ... 其他规则内容保持不变
        ]
        
        # 简化处理：直接返回增强版提示词
        enhanced_prompt = asyncio.run(inject_bootstrap_context(
            base_prompt, 
            config=config,
            search_paths=[".", "docs", "context"],
            exclude_files=["MEMORY.md"]
        ))
        logger.info("[Bootstrap Hook] 上下文文件注入完成")
        return enhanced_prompt
    except Exception as e:
        logger.error(f"[Bootstrap Hook] 上下文注入失败: {e}")
        # 失败时返回原始提示词
        return base_prompt

    # ── Step 67：注入上下文文件内容 ──────────────────────────────────────────
    # 导入 Bootstrap Files Hook
    try:
        from hooks.bundled.bootstrap_files_hook import inject_bootstrap_context
        import asyncio
        
        # 使用 asyncio.run 在同步函数中调用异步函数
        enhanced_prompt = asyncio.run(inject_bootstrap_context(
            base_prompt, 
            config=config,
            search_paths=[".", "docs", "context"],
            exclude_files=["MEMORY.md"]  # 避免重复注入
        ))
        logger.info("[Bootstrap Hook] 上下文文件注入完成")
        return enhanced_prompt
    except Exception as e:
        logger.error(f"[Bootstrap Hook] 上下文注入失败: {e}")
        # 失败时返回基础提示词
        return base_prompt


# ── 全局模块实例（在 lifespan 中初始化）──────────────────────────────────────
# 用模块级变量存储，方便各路由函数访问
session_manager: SessionManager = None  # 会话管理器（lifespan startup 中初始化）
agent: Agent = None                     # Agent 实例（lifespan startup 中初始化）
gateway: Gateway = None                 # Gateway 实例（lifespan startup 中初始化）
tool_registry: ToolRegistry = None      # 工具注册表（lifespan startup 中初始化）


# ── Skill 工具注册函数（抽取为独立函数，方便热加载时复用）────────────────────

def _register_skill_tools():
    """
    将已加载的所有 Skill 工具注册到 ToolRegistry。
    热加载时会重新调用此函数，覆盖旧的 handler（ToolRegistry.register 是覆盖写入）。
    Upgrade 12：注册时补充 description 和 parameters，使参数校验层可以生效。
    """
    # 构建 schema 索引：{ tool_name: schema_dict }，方便快速查找
    schema_index: dict = {}
    for skill in skill_loader.all_skills():
        for schema in skill.tool_schemas:
            # 兼容两种 schema 格式：嵌套 function 格式和扁平格式
            if "function" in schema:
                fn = schema["function"]
                tool_name = fn.get("name", "")
                description = fn.get("description", "")
                params_schema = fn.get("parameters", {})
            else:
                tool_name = schema.get("name", "")
                description = schema.get("description", "")
                params_schema = schema.get("parameters", {})

            if tool_name:
                schema_index[tool_name] = {
                    "description": description,
                    "params_schema": params_schema,
                }

    for skill in skill_loader.all_skills():
        for tool_name, handler in skill.handlers.items():
            info = schema_index.get(tool_name, {})
            description = info.get("description", "")
            params_schema = info.get("params_schema", {})

            # 将 JSON Schema properties 还原为 ToolRegistry 的 list[dict] 格式
            parameters = []
            if params_schema and params_schema.get("properties"):
                required_fields = params_schema.get("required", [])
                for param_name, prop in params_schema["properties"].items():
                    parameters.append({
                        "name": param_name,
                        "type": prop.get("type", "string"),
                        "description": prop.get("description", ""),
                        "required": param_name in required_fields,
                    })

            tool_registry.register(
                tool_name, handler,
                description=description,
                parameters=parameters if parameters else None,
            )

    logger.info(f"[Server] Skill 工具注册完成，当前 Skill: {[s.meta.name for s in skill_loader.all_skills()]}")


# ── Skill 热加载回调（由 SkillWatcher 在文件变化时调用）─────────────────────

async def on_skill_reload():
    """
    Skill 热加载回调：重新加载所有 Skill，并通过 WebSocket 通知前端。
    由 SkillWatcher 在文件变化防抖结束后调用。
    """
    # 1. 重新扫描所有 Skill 目录（全量 reload，旧 Skill 的修改也会更新）
    skill_loader.reload()

    # 2. 重新注册工具到 ToolRegistry（新 Skill 的工具和修改后的 Skill 工具都要更新）
    _register_skill_tools()

    # 3. 向所有 WebSocket 客户端推 event 帧，通知前端 Skill 已热加载
    event = EventFrame(
        event_type="skill_reloaded",                           # 事件类型：Skill 已重新加载
        data={"skills": [s.meta.name for s in skill_loader.all_skills()]},  # 携带当前所有 Skill 名称列表
    )
    await gateway.broadcast_event(event)                       # 广播给所有连接的客户端
    logger.info(f"[Server] Skill 热加载完成，当前 Skill: {[s.meta.name for s in skill_loader.all_skills()]}")


# ── FastAPI lifespan（替代旧的 @app.on_event("startup")）───────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI 生命周期管理器：startup 初始化，shutdown 清理。
    用 asynccontextmanager 替代旧的 on_event("startup")，是 FastAPI 推荐的新写法。
    yield 之前是 startup 逻辑，yield 之后是 shutdown 逻辑。
    """
    global session_manager, agent, gateway, tool_registry  # 声明要修改的全局变量

    # ── Startup ─────────────────────────────────────────────────────────────
    logger.info("[Server] 正在初始化服务...")

    # 加载 config.json（Upgrade 05：初始化白名单、provider 等全局配置）
    config = load_config()

    # ── Upgrade26：初始化 Bootstrap 预算管理器 ───────────────────────────────
    from core.bootstrap_budget import init_bootstrap_budget
    budget_manager = init_bootstrap_budget(config)
    if budget_manager.enabled:
        logger.info(
            f"Bootstrap 预算管理已启用：total_limit={budget_manager.total_limit} tokens，"
            f"per_file={budget_manager.per_file_limits}"
        )
    else:
        logger.info("Bootstrap 预算管理已禁用")

    # 初始化各核心模块
    tool_registry = build_registry()                           # 创建工具注册表（内置工具）
    base_system_prompt = build_base_system_prompt()            # 基础 System Prompt（预算管理器已初始化）
    llm_client = LLMClient()                                   # LLM 客户端（从环境变量读配置）
    tool_parser = ToolParser()                                 # 工具调用解析器
    prompt_builder = PromptBuilder()                           # 构建 function calling 的 tools 参数

    # 注册 Skill 工具到 ToolRegistry（首次加载）
    _register_skill_tools()

    # ── Upgrade25：注册内置 hook ───────────────────────────────────────────────
    # 可通过参数控制启用哪些内置 hook
    # 生产环境建议从 config.json 读取配置
    register_builtin_hooks(
        enable_message_logger=True,   # 启用消息日志
        enable_keyword_filter=False,  # 禁用关键词过滤（示例默认禁用）
        enable_session_stats=True,    # 启用会话统计
    )
    
    # ── Step 67：加载新的内置 Hook 包 ──────────────────────────────────────────
    from hooks.hook_loader import load_bundled_hooks
    hook_load_results = await load_bundled_hooks(config)
    logger.info(f"[Server] 内置 Hook 包加载完成: {hook_load_results['summary']['status']}")

    # 创建 Agent（Upgrade07：传入 skill_loader，支持斜杠命令路由）
    agent = Agent(
        registry=tool_registry,
        llm_client=llm_client,
        tool_parser=tool_parser,
        prompt_builder=prompt_builder,
        skill_loader=skill_loader,                             # Upgrade07：传入 SkillLoader 用于斜杠命令
    )

    # ── Upgrade29：设置 ACP 协议的 Agent 实例 ───────────────────────────────────
    from core.acp_protocol import set_acp_agent  # 延迟导入避免循环依赖
    set_acp_agent(agent)  # 将 agent 实例设置给 ACP 协议模块

    # ── 注册 Agent 到配置热重载管理器（支持 WebUI 切换主模型后立即生效） ──────────
    from core.config_reload import config_reload_manager
    config_reload_manager.set_agent(agent)

    # 创建 SessionManager（管理对话历史，支持持久化）
    session_manager = SessionManager(base_system_prompt=base_system_prompt, session_ttl=3600)
    
    # 设置全局 SessionManager 单例（供 agent.py 等模块使用）
    from core.session_manager import set_session_manager
    set_session_manager(session_manager)

    # Upgrade03：启动时从磁盘恢复历史 Session
    await session_manager.initialize()

    # 创建 Gateway（消息路由枢纽）
    gateway = Gateway(session_manager, agent)

    # ── Upgrade20：初始化定时任务调度器 ───────────────────────────────────────────
    # 设置定时任务触发时的回调函数
    # 触发时把 description 作为模拟用户消息注入 Gateway 处理
    async def _on_cron_task(task_id: str, description: str, channel_id: str, user_id: str) -> None:
        """
        定时任务触发回调：把 description 包装成 IncomingMessage 注入 Gateway。
        为什么走 Gateway 而不是直接调 Agent：
        Gateway 负责会话管理和消息路由，直接调 Agent 会绕过会话初始化逻辑。
        """
        import time as _time                                   # 导入 time 模块生成时间戳
        from channels.types import IncomingMessage             # 从渠道类型模块导入统一消息格式
        fake_message = IncomingMessage(                        # 构造模拟用户消息
            channel_id=channel_id,                             # 渠道标识（如 terminal、dingtalk）
            user_id=user_id,                                   # 用户标识
            text=f"[定时任务 {task_id}] {description}",        # 加前缀方便 LLM 识别是定时触发的
            message_id=f"cron_{task_id}_{int(_time.time())}",  # 唯一消息 ID
        )
        # 调用 Gateway 的渠道消息处理函数（与钉钉等外部渠道走同一路径）
        await gateway.handle_channel_message(fake_message)

    cron_manager.set_task_callback(_on_cron_task)              # 注册回调函数
    cron_manager.start()                                       # 启动调度器 + 恢复持久化任务
    logger.info("[server] 定时任务调度器已启动")

    # Upgrade07：启动 Skill 文件监听器（监听所有 skills_dirs 的 SKILL.md / tools.py 变动）
    loop = asyncio.get_running_loop()                          # 获取当前运行的事件循环
    skill_watcher = SkillWatcher(
        skills_dirs=[_WORKSPACE_SKILLS_DIR, _USER_SKILLS_DIR],  # 监听的目录列表
        on_reload=on_skill_reload,                              # 热加载回调
        loop=loop,                                              # 传入事件循环（线程安全调度需要）
    )
    skill_watcher.start()                                      # 启动后台监听线程
    app.state.skill_watcher = skill_watcher                    # 挂到 app.state，shutdown 时停止

    # ── Step 71 新增：把 pairing 配置挂到 app.state，供 PairingAuthMiddleware 读取
    # middleware 在 lifespan 之外无法直接访问局部变量 config，通过 app.state 传递
    app.state.pairing_config = config.get("pairing", {})     # pairing 配置块（enabled 等）

    # ── Upgrade08：自动扫描注册所有 channels/*.py 里的 Adapter ─────────────────
    auto_register_adapters("channels")                         # 扫描并注册所有 Adapter 类
    logger.info(f"[Server] 已注册渠道类型：{ChannelRegistry.list_types()}")

    # ── Upgrade08：从 channels.yaml 加载并启动渠道 ─────────────────────────────
    channel_configs = load_channel_configs("channels.yaml")    # 读取渠道配置列表
    for cfg in channel_configs:
        if not cfg.enabled:
            continue                                           # 跳过已禁用的渠道
        try:
            adapter = ChannelRegistry.create_from_config(cfg)  # 按类型实例化 Adapter
            gateway.register_channel_adapter(cfg.type, adapter)  # 注册到 Gateway（新模式）
            # 启动渠道（带自动重连），不 await——让它在后台运行
            asyncio.create_task(
                adapter.start_with_retry(gateway.handle_channel_message)
            )
            logger.info(f"[Server] 启动渠道：{cfg.display_name}")
        except Exception as e:
            logger.error(f"[Server] 启动渠道 {cfg.display_name} 失败：{e}")

    # ── Upgrade08：SIGHUP 热重载处理 ────────────────────────────────────────────
    def _handle_sighup():
        """
        SIGHUP 信号处理器：热重载渠道配置。
        `kill -HUP <pid>` 触发，重新读取 channels.yaml，新增/删除/更新渠道。
        SIGHUP 是 Unix 惯例的「重新加载配置」信号（不停服）。
        """
        logger.info("[Server] 收到 SIGHUP，开始热重载渠道配置...")
        asyncio.create_task(_reload_channels())    # 在事件循环中异步执行重载

    async def _reload_channels():
        """热重载渠道：停止旧渠道，重新加载配置，启动新渠道。"""
        # 停止所有已运行渠道
        for channel_id, adapter in list(gateway._channel_adapters.items()):
            await adapter.stop()                   # 停止每个渠道连接
            logger.info(f"[Server] 已停止渠道：{channel_id}")

        gateway._channel_adapters.clear()          # 清空注册表

        # 重新扫描注册（支持新增 Adapter 文件）
        auto_register_adapters("channels")

        # 重新加载配置并启动
        reload_configs = load_channel_configs("channels.yaml")
        for cfg in reload_configs:
            if not cfg.enabled:
                continue                           # 跳过已禁用的渠道
            try:
                adapter = ChannelRegistry.create_from_config(cfg)
                gateway.register_channel_adapter(cfg.type, adapter)
                asyncio.create_task(
                    adapter.start_with_retry(gateway.handle_channel_message)
                )
                logger.info(f"[Server] 热重载启动渠道：{cfg.display_name}")
            except Exception as e:
                logger.error(f"[Server] 热重载渠道 {cfg.display_name} 失败：{e}")

    # 注册 SIGHUP 信号（Windows 不支持 SIGHUP，做兼容判断）
    if hasattr(signal, "SIGHUP"):
        loop.add_signal_handler(signal.SIGHUP, _handle_sighup)
        logger.info("[Server] SIGHUP 热重载已注册")

    # ── Step 65：启动 Config 热重载监听 ───────────────────────────────────────
    def _on_config_reload(new_config: dict):
        """
        config.json 热重载回调。

        当配置文件被修改时，此函数被调用。
        根据新配置更新各模块的状态。
        """
        # 更新 config_loader 的缓存
        from core.config_loader import _config_cache
        _config_cache.clear()
        _config_cache.update(new_config)

        # 更新 Agent 的 Context Window Guard（如果模型变了）
        if agent and hasattr(agent, '_context_guard'):
            new_model = new_config.get("llm", {}).get("primary", {}).get("model")
            if new_model:
                agent._context_guard.update_model(new_model)

            # 更新阈值
            guard_cfg = new_config.get("context_window_guard", {})
            if guard_cfg:
                agent._context_guard_enabled = guard_cfg.get("enabled", True)

        logger.info("[Config] 配置已更新，热重载字段立即生效")

    config_watcher = create_config_watcher(
        config_path="config.json",
        on_reload=_on_config_reload,
        config=config,
    )
    if config_watcher:
        app.state.config_watcher = config_watcher  # 挂到 app.state，shutdown 时停止

    logger.info("[Server] 启动完成，Skill Watcher 和 Config Watcher 已启动")

    # ── Step 70：启动 GmailWatcher（Gmail Hook 触发）─────────────────────────
    # 从配置读取 gmail_hook 配置块，enabled=false 时 GmailWatcher.start() 会直接返回
    gmail_config = config.get("gmail_hook", {})
    if gmail_config.get("enabled", False):
        # 延迟导入，仅在启用时才引入 GmailWatcher（避免未安装 google-auth 时报错）
        from hooks.gmail_hook import GmailWatcher

        async def _trigger_gmail_agent(prompt: str, context: dict) -> None:
            """
            Gmail 邮件触发的 Agent 回调。
            把邮件 prompt 包装成 IncomingMessage 注入 Gateway，
            复用现有的 handle_channel_message 路径（含会话管理、System Prompt 注入等）。
            """
            import time as _time                                # 生成时间戳用于唯一消息 ID
            from channels.types import IncomingMessage         # 统一入站消息格式

            # 构造模拟的 IncomingMessage，channel_id 固定为 "gmail"
            # user_id 固定为 "gmail_trigger"，每封邮件都进同一个 Gmail 专属会话
            fake_msg = IncomingMessage(
                channel_id="gmail",                            # 渠道标识，用于路由和日志
                user_id="gmail_trigger",                       # 固定用户 ID，保持会话连续性
                text=prompt,                                   # 邮件触发的 prompt
                message_id=f"gmail_{int(_time.time())}",       # 唯一消息 ID，防去重误判
            )
            # 调用 Gateway 渠道消息入口（与钉钉等外部渠道走相同路径）
            await gateway.handle_channel_message(fake_msg)

        # 创建 GmailWatcher 实例，注入配置和触发回调
        gmail_watcher = GmailWatcher(gmail_config, _trigger_gmail_agent)
        # 用 asyncio.create_task 在后台启动，不阻塞 lifespan（不 await）
        asyncio.create_task(gmail_watcher.start())
        # 把 watcher 实例挂到 app.state，shutdown 时可以调用 stop()
        app.state.gmail_watcher = gmail_watcher
        logger.info("[Gmail] GmailWatcher 已启动")
    else:
        # gmail_hook.enabled=false 时记录 debug 日志，不启动任何后台任务
        logger.debug("[Gmail] gmail_hook.enabled=false，跳过 GmailWatcher 启动")

    yield  # FastAPI 在此暂停，等待应用退出信号

    # ── Shutdown ─────────────────────────────────────────────────────────────
    # Step 65：停止 Config 热重载监听
    if hasattr(app.state, "config_watcher") and app.state.config_watcher:
        app.state.config_watcher.stop()
        logger.info("[Server] Config Watcher 已停止")

    # Step 70：停止 GmailWatcher（如果已启动）
    if hasattr(app.state, "gmail_watcher") and app.state.gmail_watcher:
        app.state.gmail_watcher.stop()   # 置 _running=False，等待轮询循环自然退出
        logger.info("[Server] GmailWatcher 已停止")

    # Upgrade20：停止定时任务调度器（优雅关闭，不强制中断正在执行的任务）
    cron_manager.stop()

    # Upgrade08：停止所有渠道连接
    for channel_id, adapter in list(gateway._channel_adapters.items()):
        await adapter.stop()                                   # 优雅关闭渠道连接
        logger.info(f"[Server] 关闭渠道：{channel_id}")
    app.state.skill_watcher.stop()                             # 停止文件监听（等待后台线程退出）
    logger.info("[Server] 关闭，Skill Watcher 已停止")


# Upgrade09：安全响应头中间件
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """安全响应头中间件：为所有 HTTP 响应添加安全相关的头部"""

    async def dispatch(self, request: StarletteRequest, call_next):
        # 先调用下游处理器，获取响应对象
        response: StarletteResponse = await call_next(request)

        # CSP：只允许加载同源资源，WebSocket 允许 ws/wss
        # 'unsafe-inline' 用于支持 React 内联样式和 Vite 注入的脚本
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; "
            "connect-src 'self' ws: wss:;"
        )

        # 防止浏览器猜测 MIME 类型，避免 MIME Sniffing 攻击
        response.headers["X-Content-Type-Options"] = "nosniff"

        # 禁止页面被嵌入 iframe（防止点击劫持）
        response.headers["X-Frame-Options"] = "DENY"

        # 仅通过 HTTPS 访问（本地开发时可忽略）
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        return response


# ── 创建 FastAPI 应用（Upgrade07：使用 lifespan 替代 on_event）──────────────
app = FastAPI(
    title="OpenClaw Gateway",
    version="0.9.0",                                           # Upgrade09 版本号
    lifespan=lifespan,                                         # 传入 lifespan 管理器
)

# Upgrade09：注册安全响应头中间件（必须在路由定义之前）
app.add_middleware(SecurityHeadersMiddleware)


# ── Step 71 新增：Pairing Token 验证中间件 ──────────────────────────────────
# 当 config.json 中 pairing.enabled=true 时，所有 HTTP 请求需要携带有效 Bearer token
# 跳过 pairing 端点本身、health check、文档等公开路径
class PairingAuthMiddleware(BaseHTTPMiddleware):
    """
    Step 71 新增：Pairing 设备认证中间件。
    
    在 pairing.enabled=true 时：
      - 所有 HTTP 请求必须携带 Authorization: Bearer <token>
      - token 由 PairingManager.confirm_pairing() 颁发
      - 跳过 pairing 端点本身和 health 等公开路径
    
    pairing.enabled=false（默认）时：
      - 中间件透传所有请求，不做任何验证
      - 向后兼容现有部署，不影响未配置 pairing 的用户
    """

    async def dispatch(self, request: StarletteRequest, call_next):
        """
        拦截 HTTP 请求，检查 Pairing token。
        
        跳过规则：
          1. pairing.enabled=false → 全部放行
          2. 公开路径（/pairing/*、/health、/docs）→ 放行
          3. WebSocket 升级请求 → 放行（WebSocket 有自己的认证机制）
        """
        # 从 app.state 读取配置（在 lifespan 中设置）
        # 如果 app.state 没有 config，说明尚未初始化或 pairing 未配置，直接放行
        config = getattr(request.app.state, "pairing_config", {})
        if not config.get("enabled", False):
            # pairing 未启用，直接放行所有请求（默认行为）
            return await call_next(request)

        # 定义不需要认证的公开路径前缀
        # /pairing/* 必须放行，否则设备无法完成配对
        # /health 用于负载均衡器健康检查
        # /docs 和 /openapi.json 是 FastAPI 自动文档
        skip_prefixes = (
            "/pairing/",     # 配对端点（request/confirm/devices）
            "/health",       # 健康检查
            "/docs",         # Swagger UI
            "/openapi.json", # OpenAPI Schema
        )

        # 检查请求路径是否在公开路径列表中
        path = request.url.path
        if any(path.startswith(prefix) for prefix in skip_prefixes):
            return await call_next(request)  # 公开路径，直接放行

        # WebSocket 升级请求不在此中间件处理（WebSocket 有独立的认证流程）
        if request.headers.get("upgrade", "").lower() == "websocket":
            return await call_next(request)  # WebSocket 连接，直接放行

        # 从 Authorization 头提取 Bearer token
        auth_header = request.headers.get("Authorization", "")
        # 去掉 "Bearer " 前缀，提取 token 值
        token = auth_header.replace("Bearer ", "").strip() if auth_header else ""

        # 验证 token 有效性（查询 PairingManager 的已配对设备表）
        from pairing.pairing_manager import get_pairing_manager  # 延迟导入
        manager = get_pairing_manager()

        if not manager.verify_token(token):
            # token 无效或缺失，返回 401 未授权
            from starlette.responses import JSONResponse as StarletteJSONResponse
            return StarletteJSONResponse(
                {"error": "未授权，请先完成设备配对"},
                status_code=401,
            )

        # token 有效，放行请求
        return await call_next(request)


# 注册 Pairing 认证中间件（在 CORS 之前注册，确保 CORS 预检请求不被拦截）
app.add_middleware(PairingAuthMiddleware)

# Upgrade05：CORS 中间件，从 config.json 读取白名单域名
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),   # 从 config.json 读取允许的前端域名
    allow_credentials=True,               # 允许携带 Cookie（WebSocket 认证可能用到）
    allow_methods=["*"],                  # 允许所有 HTTP 方法
    allow_headers=["*"],                  # 允许所有请求头（含 Authorization）
)

# Upgrade09：移除默认的 StaticFiles 挂载，改用自定义路由进行路径安全检查
# app.mount("/static", StaticFiles(directory="static"), name="static")


# ── HTTP 路由 ──────────────────────────────────────────────────────────────

# Step 77：日志分析 API 路由
app.include_router(logs_router)

# ── Step 71 新增：Pairing 配对端点 ──────────────────────────────────────────

@app.post("/pairing/request")
async def pairing_request(request: Request):
    """
    Step 71 新增：设备发起配对请求。
    
    设备端调用此接口后，服务端终端会显示 6 位配对码。
    用户看到配对码后在设备端调用 /pairing/confirm 完成配对。
    """
    from pairing.pairing_manager import get_pairing_manager  # 延迟导入避免循环依赖

    # 解析请求体，获取设备标识（设备端提供，用于在终端展示）
    body = await request.json()                                # 解析 JSON 请求体
    device_id = body.get("device_id", "unknown-device")       # 设备标识，默认 "unknown-device"

    manager = get_pairing_manager()                            # 获取 PairingManager 单例
    manager.initiate_pairing(device_id)                        # 生成配对码并在终端显示

    # 返回提示信息（不返回配对码，码只在终端显示，防止被中间人截获）
    return {
        "status": "pending",                                   # 状态：等待用户确认
        "message": "配对码已显示在服务端终端，请查看并在设备端输入",
        "expires_in_seconds": 180,                             # 配对码有效期（秒）
    }


@app.post("/pairing/confirm")
async def pairing_confirm(request: Request):
    """
    Step 71 新增：用户输入配对码，完成设备配对。
    
    配对成功后返回 access_token，设备端保存此 token，
    后续所有请求携带 Authorization: Bearer <token>。
    """
    from pairing.pairing_manager import get_pairing_manager  # 延迟导入避免循环依赖
    from fastapi.responses import JSONResponse               # JSON 响应（自定义状态码）

    body = await request.json()                                # 解析 JSON 请求体
    code = body.get("code", "")                               # 用户输入的 6 位配对码

    manager = get_pairing_manager()                            # 获取 PairingManager 单例
    token = manager.confirm_pairing(code)                      # 验证配对码并生成 token

    if not token:
        # 配对码无效或已过期，返回 400 错误
        return JSONResponse(
            {"status": "failed", "reason": "无效或已过期的配对码"},
            status_code=400,
        )

    # 配对成功，返回 access_token
    return {
        "status": "success",                                   # 状态：配对成功
        "access_token": token,                                 # 设备端保存此 token
    }


@app.get("/pairing/devices")
async def pairing_list_devices():
    """
    Step 71 新增：列出所有已配对设备（脱敏展示）。
    """
    from pairing.pairing_manager import get_pairing_manager  # 延迟导入

    manager = get_pairing_manager()                            # 获取 PairingManager 单例
    return {"devices": manager.list_devices()}                 # 返回脱敏后的设备列表

@app.get("/")
async def root():
    """根路径，返回 React 前端首页"""
    # 指向 React 构建产物的 index.html
    web_index = os.path.join(BASE_DIR, "web", "dist", "index.html")
    if os.path.exists(web_index):
        return FileResponse(web_index)
    else:
        # 如果构建产物不存在，返回简单的提示页面
        return HTMLResponse(content="""
        <html>
        <head><title>My OpenClaw</title></head>
        <body>
            <h1>My OpenClaw</h1>
            <p>前端页面正在构建中，请稍后刷新...</p>
            <p><a href="/admin/channels">管理后台</a></p>
        </body>
        </html>
        """, status_code=200)


# Upgrade09：自定义静态文件路由，带路径安全检查防止路径遍历攻击
# 添加 React 构建产物的静态资源路由
@app.get("/assets/{file_path:path}")
async def serve_assets(file_path: str):
    """提供 React 构建的静态资源文件"""
    # 构建目标文件的完整路径
    target = os.path.join(BASE_DIR, "web", "dist", "assets", file_path)
    
    # 安全检查：确保请求的文件在 web/dist/assets/ 目录内
    assets_dir = os.path.join(BASE_DIR, "web", "dist", "assets")
    if not is_within_dir(assets_dir, target):
        # 路径遍历攻击尝试，返回 403 拒绝
        raise HTTPException(status_code=403, detail="路径不合法")
    
    # 检查文件是否存在
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="文件不存在")
    
    # 自动推断 Content-Type
    mime_type, _ = mimetypes.guess_type(target)
    return FileResponse(target, media_type=mime_type or "application/octet-stream")


@app.get("/static/{file_path:path}")
async def serve_static(file_path: str):
    """提供静态文件，带路径安全检查防止路径遍历攻击"""
    # 构建目标文件的完整路径
    target = os.path.join(STATIC_DIR, file_path)

    # 安全检查：确保请求的文件在 static/ 目录内
    if not is_within_dir(STATIC_DIR, target):
        # 路径遍历攻击尝试，返回 403 拒绝
        raise HTTPException(status_code=403, detail="路径不合法")

    # 检查文件是否存在
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="文件不存在")

    # 自动推断 Content-Type（.js → application/javascript，.css → text/css）
    mime_type, _ = mimetypes.guess_type(target)
    return FileResponse(target, media_type=mime_type or "application/octet-stream")


@app.get("/sessions")
async def list_sessions():
    """列出所有活跃会话"""
    if not session_manager:
        return {"sessions": []}  # 服务未初始化完成时返回空列表
    return {"sessions": session_manager.list_sessions()}


@app.get("/skills")
async def list_skills():
    """
    Upgrade07 新增：列出所有已加载的 Skill 信息。
    返回系统 Skill 和用户模板两类。
    """
    return skill_loader.list_skills()  # 已返回分类结构


# ── Step 72 新增：Model Catalog REST 接口 ─────────────────────────────────────

@app.get("/api/models")
async def api_list_models(provider: str = None):
    """
    Step 72 新增：列出 Model Catalog 中的所有模型（可按 provider 过滤）。
    
    可选查询参数：
        provider: "anthropic" 或 "openai"，不传则返回全部
    
    示例：
        GET /api/models
        GET /api/models?provider=anthropic
    """
    from agents.model_catalog import list_models  # 延迟导入，仅在路由被调用时引入

    models = list_models(provider=provider)  # 按 provider 过滤（None 时返回全部）
    return {"models": models, "total": len(models)}


@app.get("/api/models/find")
async def api_find_model(
    supports_vision: bool = None,
    supports_thinking: bool = None,
    provider: str = None,
    max_cost_per_1k: float = None,
    strengths_contains: str = None,
):
    """
    Step 72 新增：按需求筛选最合适的模型。
    
    返回满足所有条件中价格最低的模型 ID 和详情。
    任何参数都是可选的，不传则不过滤该维度。
    
    示例：
        GET /api/models/find?supports_thinking=true
        GET /api/models/find?provider=anthropic&max_cost_per_1k=0.001
    """
    from agents.model_catalog import find_model, get_model_info  # 延迟导入

    # 构建 requirements 字典（只包含用户传入的非 None 参数）
    requirements = {}
    if supports_vision is not None:
        requirements["supports_vision"] = supports_vision        # 视觉能力要求
    if supports_thinking is not None:
        requirements["supports_thinking"] = supports_thinking    # Thinking 能力要求
    if provider is not None:
        requirements["provider"] = provider                      # 指定提供商
    if max_cost_per_1k is not None:
        requirements["max_cost_per_1k"] = max_cost_per_1k        # 价格上限
    if strengths_contains is not None:
        requirements["strengths_contains"] = strengths_contains  # 能力标签要求

    model_id = find_model(requirements)  # 查找满足条件的最便宜模型

    if model_id is None:
        # 没有模型满足条件，返回 404
        from fastapi.responses import JSONResponse
        return JSONResponse(
            {"model": None, "reason": "没有模型满足条件"},
            status_code=404,
        )

    # 返回模型 ID 和详细信息
    return {
        "model": model_id,             # 推荐模型 ID
        "info": get_model_info(model_id),  # 模型完整属性
    }


# ── Upgrade43A 新增：Web UI 丰富化 REST API 接口 ────────────────────────────

@app.get("/api/overview")
async def api_overview():
    """
    Upgrade43A 新增：系统概览数据接口。
    返回系统运行状态概览，供 Web UI 的 Overview 仪表盘使用。
    包含：在线状态、活跃会话数、已安装 Skill 数、运行时长、记忆目录状态。
    """
    # 获取会话列表（session_manager 可能尚未初始化）
    sessions = session_manager.list_sessions() if session_manager else []  # 获取所有活跃会话摘要
    # 获取 Skill 列表
    skills = skill_loader.list_skills() if skill_loader else []           # 获取所有已加载 Skill 信息
    # 计算服务运行时长（当前时间减去启动时间）
    uptime = int(_time.time() - _start_time)                              # 运行秒数（取整）

    return {
        "status": "online",                              # Gateway 在线状态（能响应即在线）
        "session_count": len(sessions),                  # 当前活跃会话数量
        "skill_count": len(skills),                      # 已安装 Skill 数量
        "uptime_seconds": uptime,                        # 服务运行时长（秒）
        "memory_dir_exists": Path("memory").exists(),    # 记忆目录是否存在（判断记忆功能可用性）
    }


@app.get("/api/sessions")
async def api_sessions():
    """
    Upgrade43A 新增：会话列表接口。
    返回所有 Session 摘要列表，供 Web UI 的 Sessions 历史页面使用。
    包含：session_id、话题标题、消息数、最后更新时间。
    按最后更新时间倒序排列。
    """
    if not session_manager:
        # 服务未初始化完成时返回空结果
        return {"sessions": [], "total": 0}

    # 获取所有会话的摘要数据（to_dict 返回 session_id / topic / message_count / last_active_at 等字段）
    sessions = session_manager.list_sessions()

    # 构造前端需要的简化列表
    result = []
    for s in sessions:
        result.append({
            "session_id": s.get("session_id", ""),                      # 会话唯一标识
            "topic": s.get("topic"),                                     # 话题标题（可能为 None）
            "message_count": s.get("message_count", 0),                 # 消息条数
            "updated_at": str(s.get("last_active_at", "")),             # 最后更新时间（转字符串）
        })

    # 按最后更新时间倒序排列（最新的排前面）
    result.sort(key=lambda x: x["updated_at"], reverse=True)

    return {"sessions": result, "total": len(result)}


@app.get("/api/sessions/{session_id}/history")
async def api_session_history(session_id: str):
    """
    获取指定 Session 的历史消息。
    返回该 Session 的所有消息记录，供 ChatView 加载历史对话使用。
    """
    if not session_manager:
        return {"messages": [], "session_id": session_id}

    # 获取 Session 实例
    session = session_manager.get_session(session_id)
    if not session:
        return {"messages": [], "session_id": session_id, "error": "Session not found"}

    # 获取消息列表
    messages = session.get_messages()

    # 转换为前端需要的格式
    result = []
    for msg in messages:
        role = msg.get("role", "unknown")
        content = msg.get("content", "")
        # 跳过 system 消息（不需要显示给用户）
        if role == "system":
            continue
        result.append({
            "role": role,
            "content": content,
        })

    return {"messages": result, "session_id": session_id}


@app.get("/api/usage")
async def api_usage(request: Request):
    """
    Upgrade43C 新增：Token 使用统计接口。
    读取 trace.jsonl，统计每天的 token 用量和请求数。
    Upgrade45C 修复：使用正确的 trace 文件路径和字段名。
    供 Web UI 的 Usage 趋势图使用。
    """
    import json                                        # JSON 解析模块
    from datetime import datetime, timedelta           # 日期时间处理

    # 从 query 参数读取天数，默认 7 天
    days = int(request.query_params.get("days", "7"))  # 获取 days 参数，默认 7

    # Upgrade45C 修复：使用正确的 trace 文件路径（从 config 读取，默认 data/logs/trace.jsonl）
    config = load_config()
    diagnostics = config.get("diagnostics", {})
    trace_file = Path(diagnostics.get("trace_file", "data/logs/trace.jsonl"))

    # 初始化最近 N 天的统计桶（确保没有数据的天也有 0 值）
    today = datetime.now().date()                      # 获取今天日期
    daily_stats: dict[str, dict] = {}                  # 日期 -> 统计数据的映射
    for i in range(days):
        d = str(today - timedelta(days=i))             # 计算第 i 天前的日期字符串
        daily_stats[d] = {"date": d, "total_tokens": 0, "requests": 0}  # 初始化当天统计

    # Upgrade45C：读取 trace.jsonl 统计真实的 token 使用量
    if trace_file.exists():
        for line in trace_file.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line.strip())       # 解析 JSON 行
                # 只统计 session:after 阶段的事件（表示一轮 LLM 调用完成）
                if event.get("stage") != "session:after":
                    continue
                ts = event.get("ts", "")                 # 获取时间戳（ISO 格式）
                # 解析 ISO 格式时间戳取日期部分
                try:
                    date_str = ts[:10]                   # YYYY-MM-DD
                except:
                    continue

                if date_str in daily_stats:
                    # Upgrade45C：使用真实的 total_tokens（如果存在），否则用估算值
                    total_tokens = event.get("total_tokens", 0) or event.get("token_estimate", 0)
                    daily_stats[date_str]["total_tokens"] += total_tokens
                    daily_stats[date_str]["requests"] += 1
            except Exception:
                pass  # 解析失败的行跳过，不影响整体统计

    # 按日期升序返回（图表 X 轴从左到右）
    result = sorted(daily_stats.values(), key=lambda x: x["date"])
    return {"data": result, "days": days}


@app.post("/chat/{session_id}")
async def chat(session_id: str, message: dict, request: Request):
    """
    HTTP 接口：发送消息给 Agent
    Upgrade05：新增 Token 认证，从请求体取 token 字段
    """
    user_input = message.get("message", "")        # 从请求体取用户消息
    if not user_input:
        return {"error": "消息不能为空"}

    # Upgrade05：从请求体取 token，从 Request 取客户端 IP
    token = message.get("token")                                   # HTTP 方式的 Token
    client_host = request.client.host if request.client else "127.0.0.1"  # 客户端 IP

    # Upgrade05：Token 认证检查
    if not gateway._check_auth(token, client_host):
        return {"error": "Unauthorized", "code": 401}             # Token 校验失败

    # 使用 gateway 处理消息
    session = await session_manager.get_or_create(session_id)     # 获取或创建 Session

    # 添加用户消息并写盘
    session.add_user_message(user_input)
    await session_manager.flush_session(session)

    # 获取消息历史并调用 Agent
    messages = session.get_messages()

    async def on_assistant_message(msg):
        """assistant 消息生成后的回调：写入 Session 并持久化"""
        if isinstance(msg, dict) and msg.get("content"):
            session.add_assistant_message(msg)
        if isinstance(msg, dict) and msg.get("tool_calls"):
            session.messages.append(msg)
        await session_manager.flush_session(session)

    async def on_tool_result(msg):
        """工具执行完成后的回调：写入 Session 并持久化"""
        if isinstance(msg, dict) and msg.get("content"):
            session.add_tool_result(
                tool_call_id=msg.get("tool_call_id", ""),
                content=msg.get("content", ""),
            )
        await session_manager.flush_session(session)

    reply = await agent.run(
        messages=messages,
        on_assistant_message=on_assistant_message,
        on_tool_result=on_tool_result,
    )

    return {
        "session_id": session_id,
        "reply": reply,
        "message_count": session.get_message_count(),
    }


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """
    WebSocket 接口：实时双向通信
    Upgrade05：从 URL query 参数取 token 进行认证
    Upgrade06：接入新协议帧，使用 handle_ws_message 处理消息
    """
    await websocket.accept()                                       # 接受 WebSocket 连接
    logger.info(f"[WebSocket] 客户端连接: {session_id}")

    # Upgrade05：从 WebSocket URL 的查询参数中取 token
    from urllib.parse import parse_qs, urlparse                    # 解析 URL 查询参数
    query = parse_qs(urlparse(str(websocket.url)).query)           # 解析 URL query 参数
    token = query.get("token", [None])[0]                          # 取 token 参数
    client_host = websocket.client.host if websocket.client else "unknown"  # 客户端 IP

    # Upgrade05：Token 认证检查
    if not gateway._check_auth(token, client_host):
        await websocket.close(code=4001, reason="Unauthorized")    # 认证失败关闭连接
        return

    # 订阅该 session 的消息广播
    await gateway.subscribe(session_id, websocket)

    # Upgrade06：发送 connected 事件
    from gateway.protocol import Method
    connected_event = EventFrame(
        event_type="connected",
        data={"message": "已连接到 Agent"},
        session_id=session_id
    )
    await websocket.send_text(connected_event.to_json())

    try:
        while True:
            raw_message = await websocket.receive_text()           # 接收客户端发来的消息
            logger.debug(f"[WebSocket] 收到消息: {raw_message[:100]}...")

            # Upgrade06：使用新协议处理消息
            await gateway.handle_ws_message(session_id, raw_message)

    except WebSocketDisconnect:
        logger.info(f"[WebSocket] 客户端断开: {session_id}")
    except Exception as e:
        logger.error(f"[WebSocket] 错误: {e}")
    finally:
        await gateway.unsubscribe(session_id, websocket)           # 取消订阅
        try:
            await websocket.close()
        except Exception:
            pass  # 连接可能已关闭，忽略错误


# -- Upgrade08 新增：渠道管理接口 -------------------------------------------

@app.get("/admin/channels")
async def list_channels():
    """
    查看所有渠道的连接状态，包含累计重连次数。
    返回：{ "channels": [{ "id": "dingtalk", "state": "connected", "type": "...", "reconnect_count": 0 }] }
    """
    result = []                                                    # 收集所有渠道信息
    for channel_id, adapter in gateway._channel_adapters.items():  # 遍历已注册的渠道
        result.append({
            "id": channel_id,                                      # 渠道标识
            "type": adapter.__class__.__name__,                    # 适配器类名
            "state": adapter.get_state().value,                    # 状态机的字符串值
            "reconnect_count": adapter.get_reconnect_count(),      # 累计重连次数
        })
    return {"channels": result}                                    # 返回 JSON


@app.post("/admin/channels/{channel_id}/restart")
async def restart_channel(channel_id: str):
    """
    手动重启指定渠道连接。
    用途：渠道进入 ERROR 状态后，通过此接口重新启动（而不必重启整个服务）。
    """
    adapter = gateway._channel_adapters.get(channel_id)            # 查找目标渠道
    if not adapter:
        return {"error": f"渠道 '{channel_id}' 不存在"}             # 渠道不存在，返回错误

    # 先停止旧连接
    await adapter.stop()                                           # 优雅关闭
    # 重新启动（带自动重连）
    asyncio.create_task(
        adapter.start_with_retry(gateway.handle_channel_message)   # 后台异步启动
    )
    return {"status": "restarting", "channel_id": channel_id}      # 返回重启中状态


# -- Upgrade25 新增：Hooks 管理接口 -------------------------------------------

@app.get("/admin/hooks")
async def list_hooks():
    """
    列出当前所有已注册的 hook 处理器（调试用）。

    返回格式：
        {
            "handlers": {
                "message:received": ["message_logger_hook", "keyword_filter_hook"],
                "message:sent": ["message_logger_hook"],
                "agent:finished": ["session_stats_hook"],
                ...
            }
        }
    """
    return {"handlers": hook_registry.list_handlers()}


@app.get("/admin/hooks/stats")
async def get_hook_stats():
    """
    获取 hook 相关统计数据（调试用）。

    返回格式：
        {
            "session_stats": { "session_id_1": 5, "session_id_2": 3, ... }
        }
    """
    from core.builtin_hooks import get_session_stats
    return {
        "session_stats": get_session_stats(),
    }


@app.post("/admin/hooks/reset-stats")
async def reset_hook_stats():
    """
    重置 hook 统计数据。
    """
    from core.builtin_hooks import reset_session_stats
    reset_session_stats()
    return {"status": "ok", "message": "统计数据已重置"}


# -- Upgrade26 新增：Bootstrap 预算管理接口 -----------------------------------

@app.get("/admin/bootstrap-budget")
async def get_bootstrap_budget_status():
    """
    查看当前 bootstrap 预算使用情况（调试用）。

    返回格式：
        {
            "enabled": true,
            "total_limit": 4000,
            "files": {
                "SOUL.md": {"tokens": 500, "limit": 800, "usage_pct": 62.5, "truncated": false},
                "MEMORY.md": {"tokens": 1500, "limit": 2000, "usage_pct": 75.0, "truncated": false}
            },
            "warnings": []
        }
    """
    from core.bootstrap_budget import bootstrap_budget

    if not bootstrap_budget or not bootstrap_budget.enabled:
        return {"enabled": False}

    # 读取当前身份文件
    identity_files = _load_identity_files()

    # 调用 build_injection_block 获取警告信息
    _, warnings = bootstrap_budget.build_injection_block(identity_files)

    # 统计每个文件的 token 使用情况
    file_stats = {}
    for fname, content in identity_files.items():
        tokens = bootstrap_budget.count_tokens(content)
        limit = bootstrap_budget.per_file_limits.get(fname, bootstrap_budget.total_limit)
        file_stats[fname] = {
            "tokens": tokens,                                    # 当前 token 数
            "limit": limit,                                      # 该文件的上限
            "usage_pct": round(tokens / limit * 100, 1) if limit > 0 else 0,  # 使用百分比
            "truncated": tokens > limit,                         # 是否超出限制
        }

    return {
        "enabled": True,
        "total_limit": bootstrap_budget.total_limit,
        "files": file_stats,
        "warnings": warnings,
    }


# -- Upgrade 13 新增：模型管理接口 -------------------------------------------

from pydantic import BaseModel
from typing import List, Optional
import json

class LLMProvider(BaseModel):
    id: str  # 唯一标识，如 "minimax", "siliconflow"
    name: str  # 显示名称，如 "MiniMax"
    model: str  # 模型名，如 "MiniMax-M2.7"
    base_url: str
    api_key_env: str
    api_key: Optional[str] = ""  # 前端传新 key 时用

class LLMConfigUpdate(BaseModel):
    primary_id: str  # 选作主模型的 provider id
    providers: List[LLMProvider]  # 完整模型列表


def _load_config_json() -> dict:
    """读取 config.json 返回 dict"""
    config_path = Path("config.json")
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_config_json(cfg: dict):
    """保存 config.json"""
    with open("config.json", "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


@app.get("/admin/llm-config")
async def get_llm_config():
    """
    获取完整 LLM 配置，包括所有模型列表和当前主模型。
    用于模型管理页面展示。
    """
    from dotenv import load_dotenv
    load_dotenv()
    import os

    cfg = load_llm_config()
    config = _load_config_json()
    llm_cfg = config.get("llm", {})

    # 构建 provider 列表（包含主模型和备用模型）
    providers = []

    # 主模型
    primary = llm_cfg.get("primary", {})
    if primary:
        providers.append({
            "id": "primary",  # 固定 id
            "name": _get_provider_name(primary.get("base_url", "")),
            "model": primary.get("model", ""),
            "base_url": primary.get("base_url", ""),
            "api_key_env": primary.get("api_key_env", ""),
            "api_key_set": bool(os.environ.get(primary.get("api_key_env", ""), "")),
            "is_primary": True,
        })

    # 备用模型
    for i, fb in enumerate(llm_cfg.get("fallbacks", [])):
        providers.append({
            "id": f"fallback_{i}",
            "name": _get_provider_name(fb.get("base_url", "")),
            "model": fb.get("model", ""),
            "base_url": fb.get("base_url", ""),
            "api_key_env": fb.get("api_key_env", ""),
            "api_key_set": bool(os.environ.get(fb.get("api_key_env", ""), "")),
            "is_primary": False,
        })

    return {
        "providers": providers,
        "primary_id": "primary",  # 当前主模型 id
    }


def _get_provider_name(base_url: str) -> str:
    """根据 base_url 推断 provider 名称"""
    if "minimaxi" in base_url:
        return "MiniMax"
    elif "siliconflow" in base_url:
        return "硅基流动"
    elif "openai" in base_url:
        return "OpenAI"
    elif "anthropic" in base_url:
        return "Anthropic"
    return "自定义"


@app.post("/admin/llm-config")
async def update_llm_config(update: LLMConfigUpdate):
    """
    更新 LLM 配置：切换主模型、添加/修改模型、更新 API Key。
    """
    # 读取当前配置
    config = _load_config_json()

    # 构建新的 llm 配置
    new_providers = []
    primary_provider = None

    for p in update.providers:
        provider = {
            "provider": "openai",  # 默认使用 openai 兼容格式
            "model": p.model,
            "api_key_env": p.api_key_env,
            "base_url": p.base_url if p.base_url else None,
        }
        new_providers.append(provider)

        # 标记主模型
        if p.id == update.primary_id:
            primary_provider = provider

    if not primary_provider and new_providers:
        # 如果没指定主模型，默认第一个
        primary_provider = new_providers[0]

    # 更新 config.json
    config["llm"] = {
        "primary": primary_provider,
        "fallbacks": [p for p in new_providers if p != primary_provider],
        "max_retries_per_provider": 2,
        "retry_delay_seconds": 1.0,
    }

    _save_config_json(config)

    # 更新 .env 中的 API Keys
    env_path = Path(".env")
    env_lines = []
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            env_lines = f.readlines()

    # 提取现有的 env 变量
    env_dict = {}
    for line in env_lines:
        line = line.strip()
        if line and "=" in line and not line.startswith("#"):
            key, val = line.split("=", 1)
            env_dict[key] = val

    # 更新传入的 API Keys
    for p in update.providers:
        if p.api_key:  # 只更新非空的 key
            env_dict[p.api_key_env] = p.api_key

    # 写回 .env
    with open(env_path, "w", encoding="utf-8") as f:
        for key, val in env_dict.items():
            f.write(f"{key}={val}\n")

    # 重新加载环境变量
    from dotenv import load_dotenv
    load_dotenv(override=True)

    return {"status": "updated", "message": "配置已更新，请重启服务生效"}


# ── Upgrade43D 新增：配置中心接口（LLM 模型管理 + Channel 渠道配置） ─────────

@app.get("/api/config/llm")
async def api_config_llm_get():
    """
    Upgrade43D 新增：读取 LLM 配置。
    返回 config.json 中的 llm 段，API Key 脱敏处理（前8位 + ****）。
    """
    config = _load_config_json()                             # 读取 config.json
    llm_config = config.get("llm", {})                       # 获取 llm 配置段

    # 构建返回数据结构（兼容前端期望的格式）
    result = {
        "primary_model": llm_config.get("primary", {}).get("model", ""),
        "fallback_model": llm_config.get("fallbacks", [{}])[0].get("model", "") if llm_config.get("fallbacks") else "",
        "models": []
    }

    # 处理主模型
    primary = llm_config.get("primary", {})
    if primary:
        model_data = {
            "id": "primary",
            "provider": primary.get("provider", ""),
            "model_name": primary.get("model", ""),
            "api_key": _mask_api_key(_resolve_api_key(primary)),
            "base_url": primary.get("base_url", "")
        }
        result["models"].append(model_data)

    # 处理备用模型
    for i, fb in enumerate(llm_config.get("fallbacks", [])):
        model_data = {
            "id": f"fallback_{i}",
            "provider": fb.get("provider", ""),
            "model_name": fb.get("model", ""),
            "api_key": _mask_api_key(_resolve_api_key(fb)),
            "base_url": fb.get("base_url", "")
        }
        result["models"].append(model_data)

    return {"llm": result}


@app.post("/api/config/llm")
async def api_config_llm_post(request: Request):
    """
    Upgrade43D 新增：更新完整的 LLM 配置段。
    如果 api_key 是 **** 形式，则保留原值，不覆盖。
    """
    import json
    body = await request.json()
    new_llm = body.get("llm", {})

    config = _load_config_json()

    # 构建新的 llm 配置结构
    new_config = {
        "primary": {},
        "fallbacks": [],
        "max_retries_per_provider": config.get("llm", {}).get("max_retries_per_provider", 2),
        "retry_delay_seconds": config.get("llm", {}).get("retry_delay_seconds", 1.0)
    }

    # 处理模型列表
    for model in new_llm.get("models", []):
        model_id = model.get("id", "")
        api_key = model.get("api_key", "")
        
        # 如果是脱敏值，从原配置恢复原始 key
        if "****" in api_key:
            old_llm = config.get("llm", {})
            if model_id == "primary":
                api_key = _resolve_api_key(old_llm.get("primary", {}))
            else:
                idx = int(model_id.split("_")[1]) if "_" in model_id else 0
                fallbacks = old_llm.get("fallbacks", [])
                api_key = _resolve_api_key(fallbacks[idx]) if idx < len(fallbacks) else ""

        model_config = {
            "provider": model.get("provider", ""),
            "model": model.get("model_name", ""),
            "base_url": model.get("base_url", ""),
            "api_key_env": f"API_KEY_{model_id.upper()}",
            "api_keys": [api_key] if api_key else [],  # 持久化到 config.json
        }

        # 设置环境变量（运行时兼容）
        if api_key:
            os.environ[model_config["api_key_env"]] = api_key

        if model_id == "primary":
            new_config["primary"] = model_config
        else:
            new_config["fallbacks"].append(model_config)

    config["llm"] = new_config
    _save_config_json(config)

    # 触发热重载（如果可用）
    try:
        from core.config_reload import config_reload_manager
        await config_reload_manager.reload()
    except Exception as e:
        logger.error(f"[config/llm] 热重载失败: {e}")

    return {"ok": True}


@app.post("/api/config/llm/set_primary")
async def api_config_llm_set_primary(request: Request):
    """
    Upgrade43D 新增：切换主模型（轻量操作）。
    """
    body = await request.json()
    new_primary_id = body.get("model_id", "")
    if not new_primary_id:
        return {"error": "model_id 不能为空"}, 400

    config = _load_config_json()
    llm_config = config.get("llm", {})

    # 查找目标模型
    target_model = None
    if new_primary_id == "primary":
        target_model = llm_config.get("primary", {})
    else:
        try:
            idx = int(new_primary_id.split("_")[1])
            target_model = llm_config.get("fallbacks", [])[idx] if idx < len(llm_config.get("fallbacks", [])) else {}
        except (IndexError, ValueError):
            pass

    if not target_model:
        return {"error": f"模型 {new_primary_id} 未找到"}, 400

    # 交换主模型和目标模型
    old_primary = llm_config.get("primary", {})
    llm_config["primary"] = target_model
    
    if new_primary_id != "primary":
        idx = int(new_primary_id.split("_")[1])
        llm_config["fallbacks"][idx] = old_primary

    config["llm"] = llm_config
    _save_config_json(config)

    # 触发热重载
    try:
        from core.config_reload import config_reload_manager
        await config_reload_manager.reload()
    except Exception as e:
        logger.error(f"[set_primary] 热重载失败: {e}")

    return {"ok": True, "primary_model": target_model.get("model", "")}


@app.post("/api/config/llm/test")
async def api_config_llm_test(request: Request):
    """
    Upgrade43D 新增：测试 LLM 连通性。
    使用指定 model_id 对应的配置发送测试请求。
    """
    import time
    body = await request.json()
    model_id = body.get("model_id", "")

    config = _load_config_json()
    llm_config = config.get("llm", {})

    # 查找目标模型配置
    target_model = None
    if model_id == "primary":
        target_model = llm_config.get("primary", {})
    else:
        try:
            idx = int(model_id.split("_")[1])
            target_model = llm_config.get("fallbacks", [])[idx] if idx < len(llm_config.get("fallbacks", [])) else {}
        except (IndexError, ValueError):
            pass

    if not target_model:
        return {"ok": False, "error": f"模型 {model_id} 未找到"}

    # 获取 API Key（优先级：api_keys > api_keys_env > api_key_env）
    api_key = _resolve_api_key(target_model)
    if not api_key:
        return {"ok": False, "error": "API Key 未配置"}

    provider = target_model.get("provider", "")
    model_name = target_model.get("model", "")
    base_url = target_model.get("base_url", "")

    start_ms = int(time.time() * 1000)
    try:
        if "minimax" in base_url.lower():
            import httpx
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model_name,
                        "messages": [{"role": "user", "content": "Say OK"}],
                        "max_tokens": 10
                    },
                    timeout=10.0
                )
                if resp.status_code == 200:
                    ok = True
                    error = None
                else:
                    ok = False
                    error = f"HTTP {resp.status_code}: {resp.text}"
        elif "siliconflow" in base_url.lower():
            import httpx
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model_name,
                        "messages": [{"role": "user", "content": "Say OK"}],
                        "max_tokens": 10
                    },
                    timeout=10.0
                )
                if resp.status_code == 200:
                    ok = True
                    error = None
                else:
                    ok = False
                    error = f"HTTP {resp.status_code}: {resp.text}"
        else:
            # 默认使用 OpenAI 兼容接口
            import httpx
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model_name,
                        "messages": [{"role": "user", "content": "Say OK"}],
                        "max_tokens": 10
                    },
                    timeout=10.0
                )
                if resp.status_code == 200:
                    ok = True
                    error = None
                else:
                    ok = False
                    error = f"HTTP {resp.status_code}: {resp.text}"
    except Exception as e:
        ok = False
        error = str(e)

    duration_ms = int(time.time() * 1000) - start_ms
    return {"ok": ok, "duration_ms": duration_ms, "error": error}


def _mask_api_key(key: str) -> str:
    """API Key 脱敏：前8位 + ****"""
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return key[:8] + "****"


def _resolve_api_key(model_cfg: dict) -> str:
    """从模型配置中解析 API Key，优先级：api_keys > api_keys_env > api_key_env"""
    # 优先级 1：直接配置的 key 列表
    api_keys = model_cfg.get("api_keys", [])
    if api_keys and isinstance(api_keys, list):
        for k in api_keys:
            if k:
                return k
    # 优先级 2：多环境变量名
    for env_name in model_cfg.get("api_keys_env", []):
        val = os.environ.get(env_name, "")
        if val:
            return val
    # 优先级 3：单环境变量名（向后兼容）
    env_name = model_cfg.get("api_key_env", "")
    if env_name:
        val = os.environ.get(env_name, "")
        if val:
            return val
    return ""


@app.get("/api/config/channels")
async def api_config_channels_get():
    """
    Upgrade43D 新增：读取 Channel 配置。
    合并 config.json 和 channels.yaml 的渠道配置，敏感字段脱敏处理。
    """
    config = _load_config_json()
    channels = dict(config.get("channels", {}))

    # 从 channels.yaml 读取连接参数，合并到各渠道配置中
    try:
        import yaml
        channels_yaml_path = Path("channels.yaml")
        if channels_yaml_path.exists():
            with open(channels_yaml_path, "r", encoding="utf-8") as f:
                yaml_data = yaml.safe_load(f) or {}
            for ch in yaml_data.get("channels", []):
                ch_type = ch.get("type", "")
                if not ch_type:
                    continue
                params = ch.get("params", {})
                enabled = ch.get("enabled", True)
                # 合并到 channels dict（yaml 的 params 补充进去）
                if ch_type not in channels:
                    channels[ch_type] = {}
                channels[ch_type].update(params)
                channels[ch_type]["enabled"] = enabled
                if ch.get("name"):
                    channels[ch_type]["channel_name"] = ch["name"]
    except Exception as e:
        logger.warning(f"[api_config_channels] 读取 channels.yaml 失败: {e}")

    # 定义需要脱敏的字段
    sensitive_fields = {"app_secret", "secret", "token", "app_token", "bot_token",
                       "api_key", "encoding_aes_key", "encrypt_key", "app_key",
                       "client_secret"}

    result = {}
    for channel_name, channel_conf in channels.items():
        if not isinstance(channel_conf, dict):
            result[channel_name] = channel_conf
            continue

        sanitized = {}
        for k, v in channel_conf.items():
            if k in sensitive_fields and isinstance(v, str) and len(v) > 4:
                sanitized[k] = v[:4] + "****"
            else:
                sanitized[k] = v
        result[channel_name] = sanitized

    return {"channels": result}


@app.post("/api/config/channels")
async def api_config_channels_post(request: Request):
    """
    Upgrade43D 新增：更新指定渠道配置。
    连接参数（client_id/client_secret 等）写入 channels.yaml，
    行为参数（ack_reaction/response_prefix 等）写入 config.json。
    脱敏值（包含 ****）的字段保留原始值。
    """
    body = await request.json()
    channel_name = body.get("channel", "")
    new_params = body.get("params", {})

    if not channel_name:
        return {"error": "channel 字段不能为空"}, 400

    # 连接参数字段（写入 channels.yaml）
    connection_fields = {"client_id", "client_secret", "app_key", "app_secret",
                        "bot_token", "app_id", "app_token", "agent_id",
                        "verification_token", "encrypt_key", "encoding_aes_key", "token"}

    # 分离连接参数和行为参数
    conn_params = {}
    behavior_params = {}
    for k, v in new_params.items():
        if k in connection_fields:
            conn_params[k] = v
        else:
            behavior_params[k] = v

    # 处理脱敏字段：从原始配置恢复被 **** 替代的值
    import yaml
    channels_yaml_path = Path("channels.yaml")
    old_yaml_params = {}
    yaml_data = {}
    if channels_yaml_path.exists():
        with open(channels_yaml_path, "r", encoding="utf-8") as f:
            yaml_data = yaml.safe_load(f) or {}
        for ch in yaml_data.get("channels", []):
            if ch.get("type") == channel_name:
                old_yaml_params = ch.get("params", {})
                break

    config = _load_config_json()
    old_config_channel = config.get("channels", {}).get(channel_name, {})

    for k, v in conn_params.items():
        if isinstance(v, str) and "****" in v:
            conn_params[k] = old_yaml_params.get(k, "")

    for k, v in behavior_params.items():
        if isinstance(v, str) and "****" in v:
            behavior_params[k] = old_config_channel.get(k, "")

    # 写入 channels.yaml（更新对应渠道的 params）
    if conn_params:
        channel_found = False
        for ch in yaml_data.get("channels", []):
            if ch.get("type") == channel_name:
                ch.setdefault("params", {}).update(conn_params)
                channel_found = True
                break
        if not channel_found:
            yaml_data.setdefault("channels", []).append({
                "type": channel_name,
                "name": channel_name,
                "enabled": True,
                "params": conn_params,
            })
        with open(channels_yaml_path, "w", encoding="utf-8") as f:
            yaml.dump(yaml_data, f, allow_unicode=True, default_flow_style=False)

    # 写入 config.json（行为参数）
    if behavior_params:
        if "channels" not in config:
            config["channels"] = {}
        if channel_name not in config["channels"]:
            config["channels"][channel_name] = {}
        config["channels"][channel_name].update(behavior_params)
        _save_config_json(config)

    # 触发渠道热重载（如果可用）
    try:
        from core.channel_manager import channel_manager
        await channel_manager.reload_channel(channel_name)
    except Exception:
        pass

    return {"ok": True}


# ── Upgrade45B 新增：初始配置向导 API ──────────────────────────────────

@app.get("/api/setup/status")
async def api_setup_status():
    """
    Upgrade45B 新增：返回初始化配置状态。
    供安装向导查询当前配置是否完整（api_key、数据目录等）。
    """
    from core.setup_checker import get_setup_status  # 导入配置检查器
    return get_setup_status()                        # 返回配置状态详情


@app.post("/api/setup/save")
async def api_setup_save(request: Request):
    """
    Upgrade45B 新增：保存初始配置。
    接收安装向导提交的配置（api_key 等），写入 config.json。
    """
    data = await request.json()                      # 解析请求体 JSON
    api_key = data.get("api_key", "").strip()        # 获取并清理 api_key

    if not api_key:
        return {"success": False, "error": "api_key 不能为空"}  # 空值校验

    # 读取现有配置（如果存在），避免覆盖其他已有配置
    config_file = Path("config.json")                # 配置文件路径
    config = {}                                      # 默认空配置
    if config_file.exists():
        try:
            config = json.loads(config_file.read_text(encoding="utf-8"))  # 解析现有配置
        except Exception:
            pass                                     # 解析失败时使用空字典

    # 写入 api_key 到 llm.primary.api_keys 列表（系统实际读取的位置）
    if "llm" not in config:
        config["llm"] = {}
    if "primary" not in config["llm"]:
        config["llm"]["primary"] = {}
    config["llm"]["primary"]["api_keys"] = [api_key]
    # 同时设置运行时环境变量，便于当前进程立即生效
    api_key_env = config["llm"]["primary"].get("api_key_env", "")
    if api_key_env:
        os.environ[api_key_env] = api_key

    # 写回配置文件（格式化 JSON，方便人工编辑）
    config_file.write_text(
        json.dumps(config, ensure_ascii=False, indent=2),  # 中文不转义，缩进 2 空格
        encoding="utf-8",
    )

    # 创建必要数据目录（如果不存在）
    for d in ["sessions", "memory", "skills"]:
        Path(d).mkdir(exist_ok=True)                 # exist_ok=True 已存在时不报错

    return {"success": True, "message": "配置已保存，刷新页面即可使用"}


@app.post("/acp")
async def acp_endpoint(request: Request) -> dict:
    """
    ACP 消息接收端点。

    接收来自其他 my_openclaw 实例的 ACP 消息（spawn / reply / abort）。
    安全：检查请求来源 IP 是否在 trusted_origins 白名单内。
    """
    # 读取请求来源 IP
    client_host = request.client.host if request.client else "unknown"  # 获取客户端 IP 地址

    # 读取 trusted_origins 白名单（来自 config.json）
    config = load_config()  # 加载配置
    acp_config = config.get("acp", {})  # 获取 acp 配置段
    if not acp_config.get("enabled", False):  # 检查 ACP 是否启用
        # ACP 未启用，返回 403
        raise HTTPException(status_code=403, detail="ACP not enabled")  # 抛出 HTTP 403 异常

    trusted_origins = acp_config.get("trusted_origins", [])  # 获取信任来源列表
    # 检查来源 IP 是否在白名单中（支持 IP 和 localhost 别名）
    # 注意：本地开发时 127.0.0.1 和 localhost 始终允许
    is_localhost = client_host in ("127.0.0.1", "localhost", "::1")  # 判断是否为本地地址
    if trusted_origins and not is_localhost and client_host not in trusted_origins:
        # 来源 IP 不在白名单且不是本地地址，拒绝请求
        raise HTTPException(status_code=403, detail=f"Untrusted origin: {client_host}")  # 抛出 HTTP 403 异常

    # 解析 ACP 消息
    try:
        msg = await request.json()  # 异步读取请求体并解析为 JSON
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")  # JSON 解析失败返回 400

    # 委托给 acp_protocol 处理
    from core.acp_protocol import receive_acp_message  # 延迟导入避免循环依赖
    local_port = config.get("port", 8080)  # 获取本地端口，默认 8080
    local_callback_url = f"http://localhost:{local_port}/acp"  # 构造本地回调 URL
    result = await receive_acp_message(msg, local_callback_url)  # 调用协议处理函数
    return result  # 返回处理结果


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8765)  # 启动 uvicorn 服务器

# ── Step 77：日志实时推送 WebSocket 端点 ───────────────────────────────────
from fastapi import WebSocket, WebSocketDisconnect

@app.websocket("/ws/logs")
async def ws_logs(websocket: WebSocket):
    """
    日志实时推送 WebSocket 端点
    客户端连接后，每条新日志立即推送（独立于 /ws 对话频道，互不干扰）
    """
    await websocket.accept()
    broadcaster = get_log_broadcaster()
    if broadcaster:
        # 注册客户端
        broadcaster.add_client(websocket)
    try:
        # 保持连接，等待客户端断开
        while True:
            # 接收客户端消息（目前忽略，仅保持连接活跃）
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        if broadcaster:
            # 客户端断开后，从广播器中移除
            broadcaster.remove_client(websocket)


@app.on_event("startup")
async def _inject_loop_to_broadcaster():
    """
    在 FastAPI 启动后，将当前事件循环注入到 BroadcastHandler
    这样 logging 线程可以通过 call_soon_threadsafe 将广播任务投入事件循环
    """
    import asyncio
    loop = asyncio.get_event_loop()
    broadcaster = get_log_broadcaster()
    if broadcaster is not None and hasattr(broadcaster, "_handler"):
        # 注入事件循环，激活实时广播能力
        broadcaster._handler.set_loop(loop)
