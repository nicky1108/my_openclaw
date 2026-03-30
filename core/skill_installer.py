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

# GitHub 搜索 API（搜索包含 openclaw skill 的仓库）
GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"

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


async def search_skills(keyword: str) -> list[dict]:
    """
    在 GitHub 上搜索 openclaw skill。
    搜索包含 "openclaw-skill" topic 或名称含关键词的仓库。

    返回：
      [ { "name": str, "description": str, "url": str, "zip_url": str, "stars": int } ]
    """
    import httpx

    query = f"{keyword} openclaw-skill in:name,description,topics"
    params = {
        "q": query,
        "sort": "stars",
        "order": "desc",
        "per_page": 10,
    }

    results = []
    try:
        # 使用独立 transport 绕过系统代理直连 GitHub（代理可能导致 SSL 握手失败）
        transport = httpx.AsyncHTTPTransport(proxy=None)
        async with httpx.AsyncClient(timeout=15, transport=transport) as client:
            resp = await client.get(
                GITHUB_SEARCH_URL,
                params=params,
                headers={"Accept": "application/vnd.github+json"},
            )
            if resp.status_code != 200:
                logger.warning(f"[SkillSearch] GitHub API 返回 {resp.status_code}")
                return []

            data = resp.json()
            for item in data.get("items", []):
                default_branch = item.get("default_branch", "main")
                results.append({
                    "name":        item.get("name", ""),
                    "description": item.get("description") or "",
                    "url":         item.get("html_url", ""),
                    "zip_url":     f"{item['html_url']}/archive/refs/heads/{default_branch}.zip",
                    "stars":       item.get("stargazers_count", 0),
                    "owner":       item.get("owner", {}).get("login", ""),
                })
    except Exception as e:
        logger.warning(f"[SkillSearch] 搜索失败: {e}")

    return results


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
                   支持 GitHub 子目录 URL（如 github.com/xxx/repo/tree/main/skills/xxx）
      skills_dir  - 安装目标目录（通常是 config.skills_dirs[0]）
      config      - 全局配置（用于安全审查白名单）
      on_installed - 安装完成回调（传入 skill_name，触发热重载）

    返回：安装成功消息字符串
    抛出：SkillInstallError（安全审查失败或安装错误）
    """
    # 解析 source，提取实际下载 URL 和可选的子路径
    download_url = source
    subpath = None

    # 检测 GitHub tree/blob URL（包含子目录路径）
    # 格式：https://github.com/{owner}/{repo}/tree/{branch}/{path...}
    gh_tree_match = re.match(
        r"https://github\.com/([^/]+)/([^/]+)/(?:tree|blob)/([^/]+)/(.+)$",
        source
    )
    if gh_tree_match:
        owner, repo, branch, subpath = gh_tree_match.groups()
        download_url = f"https://github.com/{owner}/{repo}/archive/refs/heads/{branch}.zip"
        logger.info(f"[SkillInstaller] 检测到 GitHub 子目录 URL，子路径: {subpath}")

    # 第一步：确定来源类型，获取 zip 文件路径
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_zip = Path(tmpdir) / "skill.zip"

        if download_url.startswith("http://") or download_url.startswith("https://"):
            # GitHub URL 或其他 HTTP 来源：直接下载 zip
            logger.info(f"[SkillInstaller] 从 URL 下载: {download_url}")
            await _download_zip(download_url, tmp_zip)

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

        # 找到解压后的 Skill 根目录
        if subpath:
            # 有子路径：在 zip 根目录下的第一个子目录中查找
            root_dirs = [d for d in extract_dir.iterdir() if d.is_dir()]
            if root_dirs:
                skill_root = root_dirs[0] / subpath
            else:
                skill_root = extract_dir / subpath
            if not skill_root.exists():
                raise SkillInstallError(f"子路径不存在: {subpath}")
        else:
            # 无子路径：查找包含 SKILL.md 的目录
            skill_root = _find_skill_root(extract_dir)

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


def _find_skill_root(extract_dir: Path) -> Path:
    """
    在解压目录中查找 Skill 根目录（包含 SKILL.md 的目录）。
    优先查找顶层，找不到则递归查找子目录。
    """
    # 先检查解压目录本身是否包含 SKILL.md
    if (extract_dir / "SKILL.md").exists():
        return extract_dir

    # 检查顶层子目录
    for d in extract_dir.iterdir():
        if d.is_dir() and (d / "SKILL.md").exists():
            return d

    # 递归查找（支持仓库 zip 内嵌套结构）
    for skill_md in extract_dir.rglob("SKILL.md"):
        return skill_md.parent

    raise SkillInstallError("未找到 SKILL.md 文件，无法识别 Skill 目录")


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

    # 使用独立 transport 绕过系统代理直连 GitHub（代理可能导致 SSL 握手失败）
    transport = httpx.AsyncHTTPTransport(proxy=None)
    async with httpx.AsyncClient(timeout=60, transport=transport) as client:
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
