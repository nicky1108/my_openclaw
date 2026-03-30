"""
skills/skill_loader.py — Skill 插件加载器（Upgrade 07）
在 Step14 基础上升级：
  1. 多目录支持（#24）：接受 skills_dirs 参数，按优先级顺序加载，同名 Skill 高优先级覆盖
  2. 工具隔离（#25）：每个 Skill 工具绑定 base_dir，解析 allowed-tools 白名单
  3. 斜杠命令（#25）：user-invocable=true 的 Skill 支持 /skill_name 触发
"""

import os                          # 路径操作（拼接 Skill 目录、判断文件是否存在）
import re                          # 正则（提取 SKILL.md 的 YAML 头部）
import asyncio                     # 用于判断 handler 是否是协程函数（iscoroutinefunction）
import importlib.util              # 动态 import tools.py（按文件路径加载模块）
from dataclasses import dataclass, field  # 轻量数据类（自动生成 __init__、__repr__）
from typing import Optional, Callable     # 类型注解（Optional 表示可为 None，Callable 表示可调用对象）

import yaml                        # 解析 YAML 格式（pip install pyyaml）

import logging                     # 标准日志模块，替代 print 输出，支持日志级别控制
logger = logging.getLogger(__name__)  # 获取当前模块的 logger 实例，日志名会自动带模块路径


# ── 数据结构定义 ──────────────────────────────────────────────────────────────

@dataclass
class SkillMeta:
    """
    Skill 元数据，从 SKILL.md 的 YAML 头部解析而来。
    YAML 头白名单字段：name、description、license、allowed-tools、metadata
    （注意：不允许 version、tools、author 字段，这是 OpenClaw 规范要求）
    """
    name: str                               # Skill 唯一名称（目录名即是标识）
    description: str                        # 使用说明，含 Use when / NOT for
    version: str = "1.0.0"                  # 内部版本号，SKILL.md 无需写，默认 1.0.0
    path: str = ""                          # 该 Skill 目录的绝对路径
    allowed_tools: list = field(default_factory=list)   # 允许调用的工具名白名单（空表示不限制）
    user_invocable: bool = False            # 是否支持斜杠命令（/name arg）触发
    license: str = ""                       # 许可证（可选）
    template_only: bool = False             # 是否仅为模板（无 tools.py）


@dataclass
class LoadedSkill:
    """
    已成功加载的完整 Skill 对象，供 server.py / agent.py 使用。
    """
    meta: SkillMeta                         # 元数据（名称、描述、路径等）
    instructions: str                       # SKILL.md 正文（注入 System Prompt 时用）
    handlers: dict                          # { 工具名: async handler }，已做 base_dir 注入和 ToolRegistry 兼容包装
    tool_schemas: list                      # 工具 schema 列表（每项是 dict，描述工具名/参数/说明）


# ── YAML 白名单字段 ────────────────────────────────────────────────────────────

# 允许出现在 SKILL.md YAML 头部的字段集合，用于校验
_ALLOWED_YAML_KEYS = {"name", "description", "license", "allowed-tools", "metadata"}

# 禁止出现在 YAML 头部的字段（OpenClaw 规范不允许 version、tools、author）
_FORBIDDEN_YAML_KEYS = {"version", "tools", "author"}


# ── SkillLoader 主类 ──────────────────────────────────────────────────────────

class SkillLoader:
    """
    Skill 加载器（Upgrade 07）。
    多目录优先级：列表越靠前优先级越高（通常 [workspace_skills, user_skills, bundled_skills]）。
    同名 Skill 高优先级覆盖低优先级——workspace 定制版可以覆盖 user 级默认版。
    """

    def __init__(self, skills_dirs: list[str]):
        """
        初始化加载器，接受多个 Skill 目录。
        :param skills_dirs: Skill 目录路径列表，优先级从高到低（index=0 最高优先级）
        """
        # 只保留实际存在的目录，避免后续扫描报错（os.path.isdir 不存在时返回 False）
        self.skills_dirs: list[str] = [d for d in skills_dirs if os.path.isdir(d)]
        # 已加载的 Skill 字典：{ skill_name: LoadedSkill }，按名称索引方便快速查找
        self._skills: dict[str, LoadedSkill] = {}
        # 初始加载一次（构造时就扫描所有目录）
        self._load_all()

    # ── 内部方法：全量扫描加载 ────────────────────────────────────────────────

    def _load_all(self) -> None:
        """
        从所有目录扫描 Skill，按优先级逆序加载（低优先级先装，高优先级后覆盖）。
        逆序原因：Python dict 后写的 key 会覆盖先写的，符合「高优先级覆盖」语义。
        """
        result: dict[str, LoadedSkill] = {}  # 临时结果字典，加载完后整体替换 self._skills
        # 从列表末尾（最低优先级）开始加载，让高优先级目录的 Skill 覆盖低优先级
        for skills_dir in reversed(self.skills_dirs):
            dir_skills = self._scan_dir(skills_dir)  # 扫描单个目录
            result.update(dir_skills)                 # 高优先级目录的同名 Skill 覆盖低优先级
        self._skills = result  # 整体替换，保证 reload 时不会出现半加载状态
        logger.info(f"[SkillLoader] 加载完成，共 {len(self._skills)} 个 Skill: {list(self._skills.keys())}")

    def _scan_dir(self, skills_dir: str) -> dict[str, LoadedSkill]:
        """
        扫描单个目录，返回 { skill_name: LoadedSkill }。
        每个子目录如果包含 SKILL.md 和 tools.py，就尝试加载。
        """
        result = {}  # 本目录的加载结果
        for entry in os.scandir(skills_dir):  # os.scandir 比 listdir 更高效，返回 DirEntry 对象
            if not entry.is_dir():             # 跳过非目录项（如 __init__.py 等文件）
                continue
            skill_dir = entry.path             # 子目录的完整路径
            skill_md = os.path.join(skill_dir, "SKILL.md")   # SKILL.md 路径
            tools_py = os.path.join(skill_dir, "tools.py")   # tools.py 路径
            if not os.path.isfile(skill_md):   # 必须有 SKILL.md，否则不是合法 Skill
                continue
            if not os.path.isfile(tools_py):   # 没有 tools.py：加载为模板
                logger.info(f"[SkillLoader] 发现用户模板 Skill: {skill_dir}（缺少 tools.py）")
                meta = self._load_meta_only(skill_dir)
                if meta:
                    # 创建模板 Skill 对象
                    template_skill = LoadedSkill(
                        meta=meta,
                        instructions="",        # 无正文
                        handlers={},            # 无 handler
                        tool_schemas=[],        # 无工具 schema
                    )
                    result[meta.name] = template_skill
                continue
            skill = self._load_one(skill_dir)  # 尝试加载完整 Skill
            if skill:                          # 加载成功则加入结果字典
                result[skill.meta.name] = skill
        return result

    def _load_one(self, skill_dir: str) -> Optional[LoadedSkill]:
        """
        加载单个 Skill 目录，返回 LoadedSkill 或 None（加载失败时）。
        """
        skill_md_path = os.path.join(skill_dir, "SKILL.md")   # SKILL.md 完整路径
        tools_py_path = os.path.join(skill_dir, "tools.py")   # tools.py 完整路径

        # 1. 读取 SKILL.md 文件内容
        try:
            with open(skill_md_path, "r", encoding="utf-8") as f:
                content = f.read()  # 读取整个文件内容（YAML 头部 + 正文）
        except OSError as e:
            logger.error(f"[SkillLoader] 读取 {skill_md_path} 失败：{e}")
            return None  # 文件读取失败，返回 None 跳过此 Skill

        # 2. 解析 SKILL.md（YAML 头部 + Markdown 正文）
        meta, instructions = self._parse_skill_md(content, skill_dir)
        if meta is None:
            return None  # 解析失败（缺少必填字段或包含禁止字段），跳过

        # 3. 动态 import tools.py，执行模块代码
        try:
            spec = importlib.util.spec_from_file_location(
                f"skill_{meta.name}_tools", tools_py_path
            )  # 用唯一模块名避免多 Skill 间命名冲突（skill_weather_tools、skill_hello_tools 等）
            module = importlib.util.module_from_spec(spec)  # 创建模块对象
            spec.loader.exec_module(module)                 # 执行 tools.py 文件代码
        except Exception as e:
            logger.error(f"[SkillLoader] import {tools_py_path} 失败：{e}")
            return None  # tools.py 执行失败，跳过

        # 4. 提取 SKILL_HANDLERS 和 SKILL_TOOL_SCHEMAS（约定导出变量名）
        handlers: dict = getattr(module, "SKILL_HANDLERS", {})     # handler 字典
        tool_schemas: list = getattr(module, "SKILL_TOOL_SCHEMAS", [])  # 工具 schema 列表

        if not handlers:
            logger.warning(f"[SkillLoader] {skill_dir}: tools.py 没有 SKILL_HANDLERS，跳过")
            return None  # 没有 handler 则无法注册工具

        # 5. 工具隔离（#25）：给每个 handler 包装 base_dir 注入 + ToolRegistry 兼容层
        isolated_handlers = _inject_base_dir(handlers, skill_dir, meta.allowed_tools)

        logger.info(f"[SkillLoader] 加载 Skill: {meta.name} ({skill_dir})")
        return LoadedSkill(
            meta=meta,                         # 元数据
            instructions=instructions,         # 正文（注入 System Prompt）
            handlers=isolated_handlers,        # 隔离后的 handler 字典
            tool_schemas=tool_schemas,         # 工具 schema 列表
        )

    def _parse_skill_md(
        self, content: str, skill_dir: str
    ) -> tuple[Optional[SkillMeta], str]:
        """
        解析 SKILL.md 文件内容。
        返回 (SkillMeta, instructions正文) 或 (None, "") 表示解析失败。

        SKILL.md 格式：
            ---
            name: weather
            description: "..."
            ---
            正文 Markdown（注入 System Prompt 时用）
        """
        # 匹配 --- ... --- 格式的 YAML 头部（DOTALL 让 . 匹配换行符）
        yaml_match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)", content, re.DOTALL)
        if not yaml_match:
            logger.warning(f"[SkillLoader] {skill_dir}/SKILL.md: 没有 YAML 头部，跳过")
            return None, ""  # 没有 YAML 头部不是合法 Skill

        yaml_str = yaml_match.group(1)                # YAML 头部文本
        instructions = yaml_match.group(2).strip()    # 正文（注入 System Prompt 时用）

        try:
            meta_dict = yaml.safe_load(yaml_str) or {}  # safe_load 防止 YAML 注入攻击
        except yaml.YAMLError as e:
            logger.error(f"[SkillLoader] {skill_dir}/SKILL.md: YAML 解析失败 {e}")
            return None, ""  # YAML 格式错误，跳过

        # 检查禁止字段（OpenClaw 规范不允许 version、tools、author）
        forbidden = set(meta_dict.keys()) & _FORBIDDEN_YAML_KEYS
        if forbidden:
            logger.warning(
                f"[SkillLoader] {skill_dir}/SKILL.md 包含禁止字段 {forbidden}，跳过"
            )
            return None, ""  # 包含禁止字段，拒绝加载

        # 必填字段校验（name 和 description 缺一不可）
        if "name" not in meta_dict or "description" not in meta_dict:
            logger.warning(f"[SkillLoader] {skill_dir}/SKILL.md 缺少 name 或 description，跳过")
            return None, ""

        # 构建 SkillMeta 数据对象
        meta = SkillMeta(
            name=meta_dict["name"],                            # Skill 唯一名称
            description=meta_dict["description"],              # 使用说明
            path=os.path.abspath(skill_dir),                   # 绝对路径，工具隔离时用
            allowed_tools=meta_dict.get("allowed-tools", []),  # 工具白名单，空列表表示不限制
            user_invocable=bool(
                (meta_dict.get("metadata") or {}).get("user-invocable", False)
            ),  # 从 metadata.user-invocable 读取，兼容 YAML 嵌套结构
            license=meta_dict.get("license", ""),              # 许可证（可选）
        )
        return meta, instructions

    # ── 公开 API ───────────────────────────────────────────────────────────────

    def reload(self) -> None:
        """重新扫描所有目录，全量热加载 Skill（由文件监听器调用）。"""
        logger.info("[SkillLoader] 触发热加载，重新扫描所有 Skill 目录...")
        self._load_all()  # 全量重新加载，覆盖旧的 _skills 字典

    def all_skills(self) -> list[LoadedSkill]:
        """返回已加载的所有 Skill 列表。"""
        return list(self._skills.values())  # dict.values() 转 list

    def get_skill(self, name: str) -> Optional[LoadedSkill]:
        """按名称获取 Skill，不存在返回 None。"""
        return self._skills.get(name)  # dict.get 不存在时返回 None

    def invocable_skills(self) -> list[LoadedSkill]:
        """返回 user_invocable=True 的 Skill 列表（支持斜杠命令的 Skill）。"""
        return [s for s in self._skills.values() if s.meta.user_invocable]

    def get_slash_skill(self, command: str) -> Optional[LoadedSkill]:
        """
        根据斜杠命令名查找对应的 Skill。
        命令格式：'/weather 北京' → command='weather'
        """
        return self._skills.get(command)  # Skill name 即斜杠命令名

    def _load_meta_only(self, skill_dir: str) -> Optional[SkillMeta]:
        """
        仅加载 SKILL.md 的元数据（用于仅有 SKILL.md 的模板目录）。
        """
        skill_md_path = os.path.join(skill_dir, "SKILL.md")
        try:
            with open(skill_md_path, "r", encoding="utf-8") as f:
                content = f.read()
        except OSError as e:
            logger.error(f"[SkillLoader] 读取 {skill_md_path} 失败：{e}")
            return None

        # 复用 _parse_skill_md 只取元数据部分
        meta, _ = self._parse_skill_md(content, skill_dir)
        if meta:
            meta.template_only = True  # 标记为模板
            meta.path = skill_dir      # 补充路径
        return meta

    def get_system_context(self) -> str:
        """
        生成注入 System Prompt 的 Skill 上下文字符串。
        包含每个 Skill 的名称、简介和 SKILL.md 正文（使用说明）。
        LLM 读到这些内容后，才知道什么时候该用哪个 Skill 的工具。
        """
        if not self._skills:
            return ""  # 没有 Skill 时返回空字符串，不影响 System Prompt

        parts = ["## 已加载的 Skill 插件\n"]  # 标题行
        for skill in self._skills.values():
            parts.append(f"### {skill.meta.name}（{skill.meta.description}）\n")  # 每个 Skill 的名称和描述
            if skill.instructions:
                parts.append(skill.instructions.strip() + "\n")  # 正文内容
            parts.append("")  # 空行分隔不同 Skill

        return "\n".join(parts)  # 拼接为完整字符串

    def list_skills(self) -> dict:
        """
        返回所有已加载 Skill 的分类信息（用于 /skills 管理接口）。
        按类别分为系统 Skill 和用户模板。
        """
        system_skills = []
        user_templates = []

        for skill in self._skills.values():
            info = {
                "name": skill.meta.name,
                "description": skill.meta.description,
                "version": skill.meta.version,
                "tool_count": len(skill.handlers),
                "path": skill.meta.path,
                "allowed_tools": skill.meta.allowed_tools,
                "user_invocable": skill.meta.user_invocable,
                "template_only": skill.meta.template_only,
            }
            
            if skill.meta.template_only:
                user_templates.append(info)
            else:
                system_skills.append(info)

        return {
            "system_skills": system_skills,
            "user_templates": user_templates,
        }

    def get_handlers(self) -> dict:
        """
        返回所有已加载 Skill 的工具 handler 合并字典。
        格式：{ "get_weather": <function>, "hello_greet": <function>, ... }
        注册到 ToolRegistry 时使用。
        """
        merged = {}  # 合并所有 Skill 的 handler
        for skill in self._skills.values():
            merged.update(skill.handlers)  # 同名工具后加载的覆盖先加载的
        return merged

    def get_tool_schemas(self) -> list:
        """
        返回所有已加载 Skill 工具的 schema 列表（合并）。
        每项是描述该工具名称、参数、说明的字典，用于注册到 ToolRegistry。
        """
        schemas = []  # 收集所有 Skill 的 schema
        for skill in self._skills.values():
            schemas.extend(skill.tool_schemas)  # 把每个 Skill 的 schema 列表拼接
        return schemas


# ── 工具隔离辅助函数 ───────────────────────────────────────────────────────────

def _inject_base_dir(
    handlers: dict,
    skill_dir: str,
    allowed_tools: list,
) -> dict:
    """
    给每个 Skill handler 注入 base_dir 参数，实现文件访问隔离。
    同时包装成 ToolRegistry 兼容格式（接受 args, base_dir 两个参数，返回 str）。

    如果 allowed_tools 非空，只保留白名单内的 handler（其余工具对该 Skill 不可见）。

    原理：
    - 返回一个包装过的 handler dict，每个 handler 在被调用时会忽略 ToolRegistry 传入的 base_dir
    - 改为注入 Skill 自己的目录路径作为 _base_dir
    - fs_safe._safe_resolve_path() 用 base_dir 做边界检查，拒绝越界路径
    - allowed_tools 为空表示「不限制」，非空表示「只允许列表内的工具」
    """
    isolated = {}  # 隔离后的 handler 字典
    for tool_name, handler in handlers.items():
        # 如果有 allowed_tools 白名单且当前工具不在白名单内，直接跳过
        if allowed_tools and tool_name not in allowed_tools:
            logger.debug(
                f"[SkillLoader] 工具 '{tool_name}' 不在 allowed-tools 白名单，已过滤"
            )
            continue  # 过滤掉不在白名单内的工具

        # 用闭包捕获 handler 和 base，避免 for 循环变量引用问题（经典 Python 闭包陷阱）
        def make_isolated_handler(h: Callable, base: str):
            """
            创建隔离后的 handler 闭包。
            为什么用工厂函数？因为 Python 的闭包捕获的是变量引用而非值，
            如果直接在 for 循环里写 lambda/async def，所有闭包都会引用最后一次循环的变量。
            """
            async def isolated_handler(args: dict, base_dir: str) -> str:
                """
                ToolRegistry 兼容的异步 handler。
                签名 (args: dict, base_dir: str) -> str 与 ToolRegistry.execute() 对齐。
                忽略 ToolRegistry 传入的 base_dir，使用 Skill 自己的目录路径。
                """
                # 注入 _base_dir，让 handler 知道自己的工作目录边界
                params_with_base = {**args, "_base_dir": base}  # 合并原参数和 _base_dir

                # 调用原始 Skill handler（判断是否为异步函数）
                if asyncio.iscoroutinefunction(h):
                    result = await h(params_with_base)    # async handler：await 执行
                else:
                    result = await asyncio.to_thread(h, params_with_base)  # 同步 handler：放入线程池

                # 将 ToolResult 转换为字符串（ToolRegistry.execute 期望返回 str）
                if hasattr(result, 'success') and hasattr(result, 'data'):
                    # 这是 ToolResult 对象（项目统一的工具返回结构）
                    if result.success:
                        return str(result.data) if result.data is not None else "执行成功"
                    else:
                        # 失败时返回错误信息
                        error_msg = result.error if result.error else "未知错误"
                        return f"工具 '{tool_name}' 执行失败: {error_msg}"
                elif isinstance(result, dict):
                    # dict 类型的结果（如 {"output": "..."}），取 output 字段或转字符串
                    return str(result.get("output", result))
                else:
                    # 其他类型直接转字符串
                    return str(result)

            isolated_handler.__name__ = h.__name__  # 保留原函数名，方便调试和日志
            return isolated_handler

        isolated[tool_name] = make_isolated_handler(handler, skill_dir)
    return isolated
