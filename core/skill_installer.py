"""
skill_installer.py — Skill 智能安装器

支持三种来源：
  1. ClawHub slug（如 "coding-agent"）
  2. GitHub URL（如 "https://github.com/xxx/repo"）
  3. 本地 zip 路径（如 "/path/to/skill.zip"）

安装流程：下载/复制 → 解压 → 安全审查 → 写入 skills_dir → 触发热重载
参考 openclaw skills 安装逻辑
"""

import os
import re
import shutil
import zipfile
import logging
import tempfile
from pathlib import Path
from typing import Optional, Callable, Awaitable

logger = logging.getLogger(__name__)

# ClawHub 下载 URL 模板（Skill slug → 下载地址）
CLAWHUB_DOWNLOAD_URL = "https://clawhub.io/skills/{slug}/download"

# 安全审查：禁止在脚本中出现的危险模式
DANGEROUS_PATTERNS = [
    re.compile(r"rm\s+-rf"),           # rm -rf 危险删除
    re.compile(r"curl\s+.*\|\s*bash"), # curl | bash 远程执行
    re.compile(r"wget\s+.*\|\s*sh"),   # wget | sh 远程执行
    re.compile(r"eval\s*\("),          # eval 执行任意代码
    re.compile(r"os\.system\s*\("),    # os.system 执行 Shell
    re.compile(r"subprocess\.call"),   # subprocess.call 执行命令
]


class SkillInstallError(Exception):
    """Skill 安装过程中的错误（安全审查失败 / 下载失败等）"""
    pass


async def install_skill(
    source: str,
    skills_dir: str,
    config: dict,
    on_installed: Optional[Callable[[str], Awaitable[None]]] = None,
) -> str:
    """
    安装一个 Skill。自动检测来源类型，执行完整安装流程。

    参数：
      source      - ClawHub slug / GitHub URL / 本地 zip 路径
      skills_dir  - 安装目标目录（通常是 config.skills_dirs[0]）
      config      - 全局配置（用于安全审查白名单）
      on_installed - 安装完成回调（传入 skill_name，触发热重载）

    返回：安装成功消息字符串
    抛出：SkillInstallError（安全审查失败或安装错误）
    """
    # 第一步：确定来源类型，获取 zip 文件路径
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_zip = Path(tmpdir) / "skill.zip"

        if source.startswith("http://") or source.startswith("https://"):
            # GitHub URL 或其他 HTTP 来源：直接下载 zip
            logger.info(f"[SkillInstaller] 从 URL 下载: {source}")
            await _download_zip(source, tmp_zip)

        elif Path(source).exists() and source.endswith(".zip"):
            # 本地 zip 路径：直接复制到临时目录
            logger.info(f"[SkillInstaller] 使用本地 zip: {source}")
            shutil.copy2(source, tmp_zip)

        else:
            # 视为 ClawHub slug：拼接官方下载 URL
            download_url = CLAWHUB_DOWNLOAD_URL.format(slug=source)
            logger.info(f"[SkillInstaller] ClawHub 安装: slug={source}, url={download_url}")
            await _download_zip(download_url, tmp_zip)

        # 第二步：解压到临时目录
        extract_dir = Path(tmpdir) / "extracted"
        extract_dir.mkdir()
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            zf.extractall(extract_dir)

        # 找到解压后的 Skill 根目录（通常是 zip 内唯一的子目录）
        skill_dirs = [d for d in extract_dir.iterdir() if d.is_dir()]
        if not skill_dirs:
            # zip 内没有子目录，直接用解压目录
            skill_root = extract_dir
        else:
            # 取第一个子目录作为 Skill 根目录
            skill_root = skill_dirs[0]

        # 第三步：安全审查（读取 SKILL.md + 扫描脚本文件）
        skill_name = _security_audit(skill_root, config)

        # 第四步：写入 skills_dir（如已存在同名 Skill，先删除旧版本）
        target_dir = Path(skills_dir) / skill_name
        if target_dir.exists():
            logger.info(f"[SkillInstaller] 覆盖旧版本: {target_dir}")
            shutil.rmtree(target_dir)  # 删除旧版本

        # 确保目标目录存在
        Path(skills_dir).mkdir(parents=True, exist_ok=True)

        # 复制到目标目录
        shutil.copytree(skill_root, target_dir)
        logger.info(f"[SkillInstaller] 安装完成: {target_dir}")

    # 第五步：触发热重载（通知 SkillLoader 重新扫描）
    if on_installed:
        try:
            await on_installed(skill_name)
        except Exception as e:
            # 热重载失败不影响安装结果，只记录警告
            logger.warning(f"[SkillInstaller] 热重载失败: {e}")

    return f"Skill '{skill_name}' 安装成功（路径: {target_dir}）"


def _security_audit(skill_root: Path, config: dict) -> str:
    """
    安全审查：读取 SKILL.md，检查危险命令和权限超界。
    返回 Skill 名称（从 SKILL.md 的 name 字段读取）。
    审查失败时抛出 SkillInstallError。
    """
    # 延迟导入 yaml，避免无 yaml 时启动报错
    import yaml

    skill_md = skill_root / "SKILL.md"
    if not skill_md.exists():
        raise SkillInstallError("缺少 SKILL.md 文件，无法安装")

    # 读取 SKILL.md Front Matter（YAML 头部）
    content = skill_md.read_text(encoding="utf-8")
    yaml_match = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
    if not yaml_match:
        raise SkillInstallError("SKILL.md 格式错误：缺少 YAML Front Matter")

    # 解析 YAML 头部
    try:
        skill_meta = yaml.safe_load(yaml_match.group(1))
    except Exception as e:
        raise SkillInstallError(f"SKILL.md YAML 解析失败: {e}")

    skill_name = skill_meta.get("name", "")
    if not skill_name:
        raise SkillInstallError("SKILL.md 缺少 name 字段")

    # 检查 allowed-tools 是否超出配置白名单
    allowed_tools = skill_meta.get("allowed-tools", [])
    tools_whitelist = config.get("skill_tools_whitelist", [])
    if tools_whitelist:
        # 有白名单时，检查 Skill 申请的工具是否都在白名单内
        for tool in allowed_tools:
            if tool not in tools_whitelist:
                raise SkillInstallError(
                    f"安全审查失败：工具 '{tool}' 不在白名单中（白名单: {tools_whitelist}）"
                )

    # 扫描所有 .py / .sh 文件，检查危险命令
    for script_file in skill_root.rglob("*.py"):
        _check_file_safety(script_file)
    for script_file in skill_root.rglob("*.sh"):
        _check_file_safety(script_file)

    return skill_name


def _check_file_safety(file_path: Path):
    """扫描单个文件，检测危险命令模式"""
    try:
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        for pattern in DANGEROUS_PATTERNS:
            if pattern.search(content):
                raise SkillInstallError(
                    f"安全审查失败：{file_path.name} 包含危险命令（模式: {pattern.pattern}）"
                )
    except SkillInstallError:
        raise  # 重新抛出，不被下面的 except 捕获
    except Exception as e:
        # 文件读取失败（编码问题等）不阻止安装，记录警告
        logger.warning(f"[SkillInstaller] 无法扫描文件 {file_path}: {e}")


async def _download_zip(url: str, save_path: Path):
    """下载 zip 文件到指定路径"""
    # 延迟导入 httpx，避免无 httpx 时启动报错
    import httpx

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url, follow_redirects=True)
        if resp.status_code != 200:
            raise SkillInstallError(f"下载失败: HTTP {resp.status_code}，URL={url}")
        save_path.write_bytes(resp.content)


def list_installed_skills(skills_dirs: list[str]) -> list[dict]:
    """
    列出已安装的 Skill。

    参数：
      skills_dirs - Skill 目录列表

    返回：
      Skill 信息列表，每项包含 name, path, source_dir
    """
    skills = []
    for skills_dir in skills_dirs:
        p = Path(skills_dir)
        if not p.exists():
            continue
        for entry in p.iterdir():
            if entry.is_dir() and (entry / "SKILL.md").exists():
                # 读取 SKILL.md 获取名称
                try:
                    content = (entry / "SKILL.md").read_text(encoding="utf-8")
                    yaml_match = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
                    if yaml_match:
                        import yaml
                        meta = yaml.safe_load(yaml_match.group(1))
                        name = meta.get("name", entry.name)
                    else:
                        name = entry.name
                except Exception:
                    name = entry.name

                skills.append({
                    "name": name,
                    "path": str(entry),
                    "source_dir": skills_dir,
                })
    return skills
