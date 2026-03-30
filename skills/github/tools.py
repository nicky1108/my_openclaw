"""
skills/github/tools.py — GitHub Skill 工具实现

通过 gh CLI 封装 GitHub 操作。
提供仓库、Issue、PR、搜索、工作流等常用功能。

前置要求：
  - 安装 gh CLI：brew install gh
  - 完成认证：gh auth login
"""

import asyncio
import json
import logging
import shutil
from typing import Optional

logger = logging.getLogger(__name__)

# gh CLI 路径（自动检测）
GH_PATH = shutil.which("gh") or "gh"


# ── 辅助函数 ────────────────────────────────────────────────────────────────

async def _run_gh_command(args: list, timeout: int = 30) -> dict:
    """
    执行 gh 命令并返回结果。
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            GH_PATH,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout
        )
        return {
            "success": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": stdout.decode("utf-8", errors="replace").strip(),
            "stderr": stderr.decode("utf-8", errors="replace").strip(),
        }
    except asyncio.TimeoutError:
        return {"success": False, "error": f"命令超时（{timeout}秒）"}
    except FileNotFoundError:
        return {"success": False, "error": "gh CLI 未安装，请运行: brew install gh"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ── 工具 Handler ─────────────────────────────────────────────────────────────

async def github_repo_view_handler(params: dict) -> dict:
    """查看仓库信息"""
    owner = params.get("owner", "")
    repo = params.get("repo", "")

    if not owner or not repo:
        return {"success": False, "error": "缺少 owner 或 repo 参数"}

    result = await _run_gh_command([
        "repo", "view", f"{owner}/{repo}",
        "--json", "name,description,url,stargazerCount,forkCount,primaryLanguage,createdAt,updatedAt"
    ])

    if result["success"]:
        try:
            data = json.loads(result["stdout"])
            return {
                "success": True,
                "data": {
                    "name": data.get("name"),
                    "full_name": f"{owner}/{repo}",
                    "description": data.get("description"),
                    "url": data.get("url"),
                    "stars": data.get("stargazerCount"),
                    "forks": data.get("forkCount"),
                    "language": data.get("primaryLanguage", {}).get("name"),
                    "created": data.get("createdAt"),
                    "updated": data.get("updatedAt"),
                }
            }
        except json.JSONDecodeError:
            return {"success": False, "error": "解析返回数据失败", "raw": result["stdout"]}
    return result


async def github_repo_clone_handler(params: dict) -> dict:
    """克隆仓库"""
    owner = params.get("owner", "")
    repo = params.get("repo", "")
    directory = params.get("directory", ".")

    if not owner or not repo:
        return {"success": False, "error": "缺少 owner 或 repo 参数"}

    result = await _run_gh_command([
        "repo", "clone", f"{owner}/{repo}",
        directory
    ], timeout=60)

    if result["success"]:
        return {
            "success": True,
            "data": f"仓库 {owner}/{repo} 已克隆到 {directory}"
        }
    return result


async def github_issue_list_handler(params: dict) -> dict:
    """列出 Issues"""
    owner = params.get("owner", "")
    repo = params.get("repo", "")
    state = params.get("state", "open")
    limit = params.get("limit", 10)
    label = params.get("label", "")

    if not owner or not repo:
        return {"success": False, "error": "缺少 owner 或 repo 参数"}

    args = [
        "issue", "list",
        "--repo", f"{owner}/{repo}",
        "--state", state,
        "--limit", str(limit),
        "--json", "number,title,state,author,createdAt,labels"
    ]
    if label:
        args.extend(["--label", label])

    result = await _run_gh_command(args)

    if result["success"]:
        try:
            issues = json.loads(result["stdout"])
            return {
                "success": True,
                "data": {
                    "total": len(issues),
                    "issues": [
                        {
                            "number": i.get("number"),
                            "title": i.get("title"),
                            "state": i.get("state"),
                            "author": i.get("author", {}).get("login"),
                            "created": i.get("createdAt"),
                            "labels": [l.get("name") for l in i.get("labels", [])]
                        }
                        for i in issues
                    ]
                }
            }
        except json.JSONDecodeError:
            return {"success": False, "error": "解析返回数据失败"}
    return result


async def github_issue_create_handler(params: dict) -> dict:
    """创建 Issue"""
    owner = params.get("owner", "")
    repo = params.get("repo", "")
    title = params.get("title", "")
    body = params.get("body", "")
    labels = params.get("labels", [])

    if not owner or not repo:
        return {"success": False, "error": "缺少 owner 或 repo 参数"}
    if not title:
        return {"success": False, "error": "缺少 title 参数"}

    args = [
        "issue", "create",
        "--repo", f"{owner}/{repo}",
        "--title", title,
        "--body", body or title,
    ]
    for label in labels:
        args.extend(["--label", label])

    result = await _run_gh_command(args)

    if result["success"]:
        return {
            "success": True,
            "data": {
                "url": result["stdout"].strip(),
                "message": f"Issue 已创建: {result['stdout'].strip()}"
            }
        }
    return result


async def github_pr_list_handler(params: dict) -> dict:
    """列出 PRs"""
    owner = params.get("owner", "")
    repo = params.get("repo", "")
    state = params.get("state", "open")
    limit = params.get("limit", 10)

    if not owner or not repo:
        return {"success": False, "error": "缺少 owner 或 repo 参数"}

    result = await _run_gh_command([
        "pr", "list",
        "--repo", f"{owner}/{repo}",
        "--state", state,
        "--limit", str(limit),
        "--json", "number,title,state,author,headRefName,baseRefName,createdAt"
    ])

    if result["success"]:
        try:
            prs = json.loads(result["stdout"])
            return {
                "success": True,
                "data": {
                    "total": len(prs),
                    "prs": [
                        {
                            "number": p.get("number"),
                            "title": p.get("title"),
                            "state": p.get("state"),
                            "author": p.get("author", {}).get("login"),
                            "head": p.get("headRefName"),
                            "base": p.get("baseRefName"),
                            "created": p.get("createdAt")
                        }
                        for p in prs
                    ]
                }
            }
        except json.JSONDecodeError:
            return {"success": False, "error": "解析返回数据失败"}
    return result


async def github_pr_create_handler(params: dict) -> dict:
    """创建 PR"""
    owner = params.get("owner", "")
    repo = params.get("repo", "")
    title = params.get("title", "")
    body = params.get("body", "")
    base = params.get("base", "main")
    head = params.get("head", "")

    if not owner or not repo:
        return {"success": False, "error": "缺少 owner 或 repo 参数"}
    if not title:
        return {"success": False, "error": "缺少 title 参数"}

    args = [
        "pr", "create",
        "--repo", f"{owner}/{repo}",
        "--title", title,
        "--body", body or title,
        "--base", base,
    ]
    if head:
        args.extend(["--head", head])

    result = await _run_gh_command(args)

    if result["success"]:
        return {
            "success": True,
            "data": {
                "url": result["stdout"].strip(),
                "message": f"PR 已创建: {result['stdout'].strip()}"
            }
        }
    return result


async def github_search_handler(params: dict) -> dict:
    """搜索代码/仓库/Issue"""
    query = params.get("query", "")
    search_type = params.get("type", "code")
    limit = params.get("limit", 10)

    if not query:
        return {"success": False, "error": "缺少 query 参数"}

    type_map = {
        "code": "code",
        "repos": "repos",
        "issues": "issues",
        "users": "users",
    }

    result = await _run_gh_command([
        "search", type_map.get(search_type, "code"),
        query,
        "--limit", str(limit),
        "--json", "path,repository,name,url,title"
    ])

    if result["success"]:
        try:
            items = json.loads(result["stdout"])
            return {
                "success": True,
                "data": {
                    "type": search_type,
                    "total": len(items),
                    "items": items[:limit]
                }
            }
        except json.JSONDecodeError:
            return {"success": False, "error": "解析返回数据失败"}
    return result


async def github_workflow_list_handler(params: dict) -> dict:
    """列出工作流运行"""
    owner = params.get("owner", "")
    repo = params.get("repo", "")
    limit = params.get("limit", 10)

    if not owner or not repo:
        return {"success": False, "error": "缺少 owner 或 repo 参数"}

    result = await _run_gh_command([
        "run", "list",
        "--repo", f"{owner}/{repo}",
        "--limit", str(limit),
        "--json", "id,name,status,conclusion,createdAt,headBranch"
    ])

    if result["success"]:
        try:
            runs = json.loads(result["stdout"])
            return {
                "success": True,
                "data": {
                    "total": len(runs),
                    "runs": [
                        {
                            "id": r.get("id"),
                            "name": r.get("name"),
                            "status": r.get("status"),
                            "conclusion": r.get("conclusion"),
                            "branch": r.get("headBranch"),
                            "created": r.get("createdAt")
                        }
                        for r in runs
                    ]
                }
            }
        except json.JSONDecodeError:
            return {"success": False, "error": "解析返回数据失败"}
    return result


async def github_gist_create_handler(params: dict) -> dict:
    """创建 Gist"""
    content = params.get("content", "")
    filename = params.get("filename", "gist.txt")
    public = params.get("public", False)
    description = params.get("description", "")

    if not content:
        return {"success": False, "error": "缺少 content 参数"}

    args = [
        "gist", "create",
        "--filename", filename,
    ]
    if description:
        args.extend(["--desc", description])
    if public:
        args.append("--public")

    # 需要通过 stdin 传入内容
    try:
        proc = await asyncio.create_subprocess_exec(
            GH_PATH, *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate(content.encode())
        if proc.returncode == 0:
            return {
                "success": True,
                "data": {
                    "url": stdout.decode().strip(),
                    "message": f"Gist 已创建: {stdout.decode().strip()}"
                }
            }
        return {"success": False, "error": stderr.decode()}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def github_auth_status_handler(params: dict) -> dict:
    """检查认证状态"""
    result = await _run_gh_command(["auth", "status"])

    if result["success"] or "Logged in" in result["stderr"]:
        # gh auth status 成功时输出到 stderr
        output = result["stderr"] or result["stdout"]
        return {
            "success": True,
            "data": {
                "authenticated": "Logged in" in output,
                "message": output
            }
        }
    return {
        "success": False,
        "data": {
            "authenticated": False,
            "message": "未认证，请运行: gh auth login"
        }
    }


# ── 导出 ────────────────────────────────────────────────────────────────────

SKILL_HANDLERS = {
    "github_repo_view": github_repo_view_handler,
    "github_repo_clone": github_repo_clone_handler,
    "github_issue_list": github_issue_list_handler,
    "github_issue_create": github_issue_create_handler,
    "github_pr_list": github_pr_list_handler,
    "github_pr_create": github_pr_create_handler,
    "github_search": github_search_handler,
    "github_workflow_list": github_workflow_list_handler,
    "github_gist_create": github_gist_create_handler,
    "github_auth_status": github_auth_status_handler,
}

SKILL_TOOL_SCHEMAS = [
    {
        "name": "github_repo_view",
        "description": "查看 GitHub 仓库信息，包括 stars、forks、语言等。",
        "parameters": {
            "properties": {
                "owner": {"type": "string", "description": "仓库所有者"},
                "repo": {"type": "string", "description": "仓库名称"}
            },
            "required": ["owner", "repo"]
        }
    },
    {
        "name": "github_repo_clone",
        "description": "克隆 GitHub 仓库到本地。",
        "parameters": {
            "properties": {
                "owner": {"type": "string", "description": "仓库所有者"},
                "repo": {"type": "string", "description": "仓库名称"},
                "directory": {"type": "string", "description": "克隆目录（默认当前目录）"}
            },
            "required": ["owner", "repo"]
        }
    },
    {
        "name": "github_issue_list",
        "description": "列出 GitHub 仓库的 Issues。",
        "parameters": {
            "properties": {
                "owner": {"type": "string", "description": "仓库所有者"},
                "repo": {"type": "string", "description": "仓库名称"},
                "state": {"type": "string", "description": "Issue 状态：open/closed/all（默认 open）"},
                "limit": {"type": "integer", "description": "返回数量（默认 10）"},
                "label": {"type": "string", "description": "按标签筛选"}
            },
            "required": ["owner", "repo"]
        }
    },
    {
        "name": "github_issue_create",
        "description": "创建 GitHub Issue。",
        "parameters": {
            "properties": {
                "owner": {"type": "string", "description": "仓库所有者"},
                "repo": {"type": "string", "description": "仓库名称"},
                "title": {"type": "string", "description": "Issue 标题"},
                "body": {"type": "string", "description": "Issue 内容"},
                "labels": {"type": "array", "description": "标签列表"}
            },
            "required": ["owner", "repo", "title"]
        }
    },
    {
        "name": "github_pr_list",
        "description": "列出 GitHub 仓库的 Pull Requests。",
        "parameters": {
            "properties": {
                "owner": {"type": "string", "description": "仓库所有者"},
                "repo": {"type": "string", "description": "仓库名称"},
                "state": {"type": "string", "description": "PR 状态：open/closed/merged/all（默认 open）"},
                "limit": {"type": "integer", "description": "返回数量（默认 10）"}
            },
            "required": ["owner", "repo"]
        }
    },
    {
        "name": "github_pr_create",
        "description": "创建 GitHub Pull Request。",
        "parameters": {
            "properties": {
                "owner": {"type": "string", "description": "仓库所有者"},
                "repo": {"type": "string", "description": "仓库名称"},
                "title": {"type": "string", "description": "PR 标题"},
                "body": {"type": "string", "description": "PR 描述"},
                "base": {"type": "string", "description": "目标分支（默认 main）"},
                "head": {"type": "string", "description": "源分支"}
            },
            "required": ["owner", "repo", "title"]
        }
    },
    {
        "name": "github_search",
        "description": "搜索 GitHub 代码、仓库、Issue 等。",
        "parameters": {
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "type": {"type": "string", "description": "搜索类型：code/repos/issues/users（默认 code）"},
                "limit": {"type": "integer", "description": "返回数量（默认 10）"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "github_workflow_list",
        "description": "列出 GitHub Actions 工作流运行状态。",
        "parameters": {
            "properties": {
                "owner": {"type": "string", "description": "仓库所有者"},
                "repo": {"type": "string", "description": "仓库名称"},
                "limit": {"type": "integer", "description": "返回数量（默认 10）"}
            },
            "required": ["owner", "repo"]
        }
    },
    {
        "name": "github_gist_create",
        "description": "创建 GitHub Gist（代码片段分享）。",
        "parameters": {
            "properties": {
                "content": {"type": "string", "description": "Gist 内容"},
                "filename": {"type": "string", "description": "文件名（默认 gist.txt）"},
                "description": {"type": "string", "description": "Gist 描述"},
                "public": {"type": "boolean", "description": "是否公开（默认私有）"}
            },
            "required": ["content"]
        }
    },
    {
        "name": "github_auth_status",
        "description": "检查 GitHub CLI 认证状态。",
        "parameters": {
            "properties": {},
            "required": []
        }
    },
]
