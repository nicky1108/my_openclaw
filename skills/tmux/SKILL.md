---
name: tmux
description: "终端会话管理工具。通过 tmux CLI 管理终端会话，支持创建、连接、发送命令、查看输出等操作。需要系统安装 tmux。"
---

# tmux Skill

终端会话管理工具，封装 tmux CLI 实现。

## 前置要求

- 系统已安装 tmux：`brew install tmux` (macOS) 或 `apt install tmux` (Linux)

## 可用工具

| 工具 | 说明 |
|------|------|
| tmux_list_sessions | 列出所有 tmux 会话 |
| tmux_new_session | 创建新会话 |
| tmux_send_keys | 向会话发送命令 |
| tmux_capture_pane | 捕获会话当前输出 |
| tmux_kill_session | 关闭指定会话 |

## 使用示例

```
# 列出所有会话
tmux_list_sessions

# 创建新会话并运行命令
tmux_new_session name="build" command="npm run build"

# 向会话发送命令
tmux_send_keys session="build" keys="Ctrl+C"  # 中断

# 查看会话输出
tmux_capture_pane session="build"

# 关闭会话
tmux_kill_session session="build"
```
