"""
skills/skill_loader.py — Skill 插件加载器
Step 14：实现 Skill 插件系统的核心机制：
  1. 扫描 skills/ 目录，自动发现所有含 SKILL.md 的子目录
  2. 解析 SKILL.md 的 YAML 头部（元数据）和 Markdown 正文（使用说明）
  3. 动态 import 每个 Skill 的 tools.py，提取工具 handler 和定义
  4. 支持热加载：运行中新增 Skill 目录，调用 reload() 即可加载
"""

import os                          # 文件系统操作（路径、目录扫描）
import re                          # 正则表达式（解析 YAML 头部分隔符）
import importlib.util              # 动态 import 模块（按文件路径加载 tools.py）
from dataclasses import dataclass, field  # 数据类（简洁定义数据结构，自动生成 __init__）
from typing import Optional        # Optional[X] 表示该字段可以是 X 或 None

import yaml                        # 解析 YAML 格式（pip install pyyaml）


# ── 数据结构定义 ──────────────────────────────────────────────────────────────

@dataclass
class SkillMeta:
    """
    Skill 的元数据，从 SKILL.md 文件的 YAML 头部解析而来。

    OpenClaw 官方 YAML 头部只允许以下字段（其余字段会被验证器拒绝）：
        name          — Skill 名称（必填）
        description   — Skill 简介，需含 "Use when" 和 "NOT for"（必填）
        license       — 许可证（可选）
        allowed-tools — 允许调用的工具列表（可选）
        metadata      — 自定义元数据（可选）

    标准 YAML 头部示例：
        ---
        name: weather
        description: "查询城市天气。Use when: 用户询问天气时。NOT for: 历史数据。"
        ---

    注意：SKILL.md 里不需要写 version 字段。
    version 是 SkillMeta 的内部字段，当 SKILL.md 没有提供时自动填默认值 "1.0.0"。
    """
    name: str                           # Skill 名称（唯一标识）
    description: str                    # Skill 简介（展示给用户和管理接口）
    version: str = "1.0.0"              # 内部版本号，SKILL.md 无需写此字段，默认 "1.0.0"
    path: str = ""                      # Skill 目录的绝对路径（加载 tools.py 时用）


@dataclass
class LoadedSkill:
    """
    已成功加载的 Skill，包含元数据、使用说明、以及工具 handler 映射。
    这是 SkillLoader 对外暴露的完整 Skill 对象。
    """
    meta: SkillMeta                     # Skill 元数据
    instructions: str                   # SKILL.md 正文（Markdown 格式，注入 System Prompt）
    handlers: dict                      # { 工具名: handler 函数 }，注册到 ToolRegistry 时用
    tool_schemas: list                  # 工具 schema 列表（每项是 dict，描述工具名/参数/说明）


# ── SkillLoader 主类 ──────────────────────────────────────────────────────────

class SkillLoader:
    """
    Skill 加载器。

    核心能力：
    - scan_and_load()：扫描目录，首次加载所有 Skill
    - reload()：热加载，只加载新增的 Skill（不重启服务）
    - get_handlers()：返回所有 Skill 工具的 { 工具名: handler } 映射
    - get_tool_schemas()：返回所有 Skill 工具的 schema 列表（注册到 ToolRegistry）
    - get_system_context()：返回所有 Skill 的使用说明（注入 System Prompt）
    """

    def __init__(self, skills_dir: str = "skills"):
        # 转为绝对路径，保证在任何工作目录下都能找到 skills/
        self.skills_dir = os.path.abspath(skills_dir)
        # 已加载的 Skill 字典：{ skill_name: LoadedSkill }
        self._loaded: dict[str, LoadedSkill] = {}

    # ── 公开接口 ──────────────────────────────────────────────────────────────

    def scan_and_load(self) -> list[LoadedSkill]:
        """
        扫描 skills/ 目录，加载所有含 SKILL.md 的子目录。
        首次启动时调用。
        返回：成功加载的 LoadedSkill 列表。
        """
        # 如果 skills/ 目录不存在，自动创建（防止首次运行报错）
        if not os.path.exists(self.skills_dir):
            os.makedirs(self.skills_dir, exist_ok=True)
            print(f"[SkillLoader] 创建 skills 目录: {self.skills_dir}")
            return []

        loaded = []
        # 遍历 skills/ 下的所有条目
        for entry in sorted(os.listdir(self.skills_dir)):
            skill_path = os.path.join(self.skills_dir, entry)

            # 跳过非目录（如 __init__.py、skill_loader.py 本身等文件）
            if not os.path.isdir(skill_path):
                continue

            # 跳过没有 SKILL.md 的目录（不是合法 Skill）
            skill_md_path = os.path.join(skill_path, "SKILL.md")
            if not os.path.exists(skill_md_path):
                continue

            # 尝试加载，出错时打印日志但不中断整体流程
            try:
                skill = self._load_one(skill_path)
                if skill:
                    self._loaded[skill.meta.name] = skill
                    loaded.append(skill)
                    print(
                        f"[SkillLoader] 加载 Skill: {skill.meta.name} "
                        f"({len(skill.handlers)} 个工具)"
                    )
            except Exception as e:
                print(f"[SkillLoader] 加载失败 [{entry}]: {e}")

        return loaded

    def reload(self) -> list[str]:
        """
        热加载：重新扫描目录，只加载新增的 Skill。
        已加载的 Skill 保持不变（避免中断正在进行的对话）。
        返回：新加载的 Skill 名称列表。
        """
        if not os.path.exists(self.skills_dir):
            return []

        new_names = []
        for entry in sorted(os.listdir(self.skills_dir)):
            skill_path = os.path.join(self.skills_dir, entry)
            if not os.path.isdir(skill_path):
                continue

            skill_md_path = os.path.join(skill_path, "SKILL.md")
            if not os.path.exists(skill_md_path):
                continue

            try:
                skill = self._load_one(skill_path)
                if skill and skill.meta.name not in self._loaded:
                    # 只把之前没加载过的 Skill 加进来
                    self._loaded[skill.meta.name] = skill
                    new_names.append(skill.meta.name)
                    print(f"[SkillLoader] 热加载新 Skill: {skill.meta.name}")
            except Exception as e:
                print(f"[SkillLoader] 热加载失败 [{entry}]: {e}")

        return new_names

    def get_handlers(self) -> dict:
        """
        返回所有已加载 Skill 的工具 handler 合并字典。
        格式：{ "get_weather": <function>, "tool_b": <function>, ... }
        注册到 ToolRegistry 时使用。
        """
        merged = {}
        for skill in self._loaded.values():
            merged.update(skill.handlers)  # 若不同 Skill 有同名工具，后加载的覆盖先加载的
        return merged

    def get_tool_schemas(self) -> list:
        """
        返回所有已加载 Skill 工具的 schema 列表（合并）。
        每项是描述该工具名称、参数、说明的字典，用于注册到 ToolRegistry。
        """
        schemas = []
        for skill in self._loaded.values():
            schemas.extend(skill.tool_schemas)  # 把每个 Skill 的 schema 列表拼接
        return schemas

    def get_system_context(self) -> str:
        """
        生成注入 System Prompt 的 Skill 上下文字符串。
        包含每个 Skill 的名称、简介和 SKILL.md 正文（使用说明）。
        LLM 读到这些内容后，才知道什么时候该用哪个 Skill 的工具。
        """
        if not self._loaded:
            return ""  # 没有 Skill 时返回空字符串，不影响 System Prompt

        parts = ["## 已加载的 Skill 插件\n"]
        for skill in self._loaded.values():
            parts.append(f"### {skill.meta.name}（{skill.meta.description}）\n")
            if skill.instructions:
                parts.append(skill.instructions.strip() + "\n")
            parts.append("")  # 空行分隔不同 Skill

        return "\n".join(parts)

    def list_skills(self) -> list[dict]:
        """
        返回所有已加载 Skill 的摘要信息列表（用于 /skills 管理接口）。
        """
        return [
            {
                "name": skill.meta.name,
                "description": skill.meta.description,
                "version": skill.meta.version,
                "tool_count": len(skill.handlers),
                "path": skill.meta.path,
            }
            for skill in self._loaded.values()
        ]

    # ── 私有方法 ──────────────────────────────────────────────────────────────

    def _load_one(self, skill_path: str) -> Optional[LoadedSkill]:
        """加载单个 Skill 目录"""
        # 第一步：读取并解析 SKILL.md
        skill_md_path = os.path.join(skill_path, "SKILL.md")
        raw = open(skill_md_path, "r", encoding="utf-8").read()
        meta, instructions = self._parse_skill_md(raw, skill_path)

        # 第二步：尝试加载 tools.py（可选，没有 tools.py 也算合法 Skill）
        handlers: dict = {}
        tool_schemas: list = []
        tools_py_path = os.path.join(skill_path, "tools.py")
        if os.path.exists(tools_py_path):
            handlers, tool_schemas = self._load_tools_py(tools_py_path, meta.name)

        return LoadedSkill(
            meta=meta,
            instructions=instructions,
            handlers=handlers,
            tool_schemas=tool_schemas,
        )

    def _parse_skill_md(self, content: str, skill_path: str) -> tuple:
        """
        解析 SKILL.md：分离 YAML 头部和 Markdown 正文。
        YAML 头部格式：以 '---' 开头和结尾，夹在两者之间的是 YAML 内容。
        正文：YAML 头部之后的所有内容。
        """
        # 正则：匹配文件开头的 --- ... --- 块（DOTALL 让 . 匹配换行符）
        yaml_pattern = re.compile(r'^---\s*\n(.*?)\n---\s*\n', re.DOTALL)
        match = yaml_pattern.match(content)

        if match:
            yaml_str = match.group(1)          # 提取 YAML 内容字符串
            instructions = content[match.end():]  # YAML 头部之后的所有内容即为正文
            meta_dict = yaml.safe_load(yaml_str) or {}  # 解析 YAML，safe_load 防止注入
        else:
            # 没有 YAML 头部：用目录名作为 name，正文就是整个文件内容
            meta_dict = {}
            instructions = content

        meta = SkillMeta(
            name=meta_dict.get("name", os.path.basename(skill_path)),  # 没有 name 则用目录名
            description=meta_dict.get("description", ""),
            version=meta_dict.get("version", "1.0.0"),
            path=skill_path,
        )

        return meta, instructions.strip()

    def _load_tools_py(self, tools_py_path: str, skill_name: str) -> tuple:
        """
        动态 import tools.py，提取 SKILL_TOOLS 和 SKILL_HANDLERS。

        约定（tools.py 必须遵守）：
        - SKILL_HANDLERS：dict，格式 { "工具名": handler_函数 }
        - SKILL_TOOL_SCHEMAS：list，格式 [{ "name": ..., "description": ..., "parameters": ... }, ...]

        注意：Skill handler 签名是 async (params: dict) -> ToolResult，
        需要包装成 (args: dict, base_dir: str) -> str 以兼容 ToolRegistry。
        """
        # importlib.util 允许按文件路径动态加载模块，不依赖 sys.path
        spec = importlib.util.spec_from_file_location(
            f"skill_{skill_name}_tools",   # 模块名（唯一即可，不会冲突）
            tools_py_path
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # 实际执行模块代码，相当于 import

        # 提取 handler 字典
        raw_handlers = {}
        if hasattr(module, "SKILL_HANDLERS"):
            raw_handlers = module.SKILL_HANDLERS  # { 工具名: handler 函数 }
        else:
            print(f"[SkillLoader] 警告: {tools_py_path} 缺少 SKILL_HANDLERS，该 Skill 无工具可注册")

        # 包装 handler 使其兼容 ToolRegistry 的调用签名
        # Skill handler: async (params: dict) -> ToolResult
        # ToolRegistry 期望: (args: dict, base_dir: str) -> str
        handlers = {}
        for tool_name, handler in raw_handlers.items():
            handlers[tool_name] = self._wrap_skill_handler(handler, tool_name)

        # 提取工具 schema 列表
        tool_schemas = []
        if hasattr(module, "SKILL_TOOL_SCHEMAS"):
            tool_schemas = module.SKILL_TOOL_SCHEMAS  # 工具描述列表，注册到 ToolRegistry 时用
        else:
            print(f"[SkillLoader] 警告: {tools_py_path} 缺少 SKILL_TOOL_SCHEMAS")

        return handlers, tool_schemas

    def _wrap_skill_handler(self, handler, tool_name: str):
        """
        包装 Skill handler，使其兼容 ToolRegistry 的调用签名。

        Skill handler 签名：async (params: dict) -> ToolResult
        ToolRegistry 期望签名：(args: dict, base_dir: str) -> str

        包装器负责：
        1. 忽略 base_dir 参数（Skill 自己管理安全边界）
        2. 同步调用 async handler
        3. 将 ToolResult 转换为字符串
        """
        import asyncio  # 用于在同步函数中运行异步代码

        def wrapper(args: dict, base_dir: str) -> str:
            """
            兼容 ToolRegistry 的包装函数。
            接收 (args, base_dir)，调用原始 Skill handler，返回字符串结果。
            """
            # 检查 handler 是否是协程函数（async def）
            if asyncio.iscoroutinefunction(handler):
                # 创建新的事件循环来运行异步 handler
                # 使用 new_event_loop 而不是 get_event_loop，避免嵌套事件循环问题
                loop = asyncio.new_event_loop()
                try:
                    result = loop.run_until_complete(handler(args))
                finally:
                    loop.close()
            else:
                # 如果是同步函数，直接调用
                result = handler(args)

            # 将 ToolResult 转换为字符串
            # ToolResult 有 success 和 data 字段
            if hasattr(result, 'success') and hasattr(result, 'data'):
                if result.success:
                    return str(result.data) if result.data is not None else "执行成功"  # 成功时返回 data 字段
                else:
                    # 失败时返回错误信息
                    error_msg = result.error if result.error else "未知错误"
                    return f"工具 '{tool_name}' 执行失败: {error_msg}"
            else:
                # 如果返回值不是 ToolResult，直接转字符串
                return str(result)

        return wrapper
