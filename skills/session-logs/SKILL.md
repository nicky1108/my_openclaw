---
name: session-logs
description: "搜索历史对话日志。Use when: 需要查找过去的对话内容、会话记录时使用。NOT for: 实时对话、修改历史记录。"
---

# Session Logs Skill

搜索和分析历史对话日志。

## 功能

- 搜索历史会话内容
- 按关键词、时间范围筛选
- 查看会话详情

## 工具列表

| 工具 | 功能 |
|------|------|
| `search_sessions` | 搜索历史会话 |
| `get_session` | 获取特定会话内容 |
| `list_recent_sessions` | 列出最近的会话 |

## 使用示例

```
用户：找一下之前讨论 Python 的对话
Agent：调用 search_sessions(query="Python")

用户：看看最近的会话记录
Agent：调用 list_recent_sessions(limit=10)
```
