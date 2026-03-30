---
name: github
description: "GitHub 操作工具集。Use when: 需要查看仓库信息、创建 Issue/PR、搜索代码、管理工作流时使用。NOT for: 需要 Git push/commit 等本地操作（使用 run_shell）。"
---

# GitHub Skill

GitHub 操作工具集，通过 `gh` CLI 封装实现。

## 功能

- 仓库操作：查看、克隆、搜索
- Issue 管理：查看、创建、关闭
- PR 管理：查看、创建、合并
- 工作流：查看运行状态
- Gist：创建、查看

## 前置要求

需要安装 GitHub CLI 并完成认证：

```bash
# macOS
brew install gh

# 认证
gh auth login
```

## 工具列表

| 工具 | 功能 |
|------|------|
| `github_repo_view` | 查看仓库信息 |
| `github_repo_clone` | 克隆仓库 |
| `github_issue_list` | 列出 Issues |
| `github_issue_create` | 创建 Issue |
| `github_pr_list` | 列出 PRs |
| `github_pr_create` | 创建 PR |
| `github_search` | 搜索代码/仓库 |
| `github_workflow_list` | 列出工作流 |
| `github_gist_create` | 创建 Gist |

## 使用示例

```
用户：查看 python/cpython 仓库的信息
Agent：调用 github_repo_view(owner="python", repo="cpython")

用户：给我创建一个 Issue
Agent：调用 github_issue_create(title="...", body="...")

用户：搜索包含 "asyncio" 的代码
Agent：调用 github_search(query="asyncio", type="code")
```

## 安全说明

- 所有操作使用 `gh` CLI 的认证信息
- 受限于用户在 GitHub 上的权限
- 不会存储或暴露 token
