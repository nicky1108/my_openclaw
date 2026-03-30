---
name: raycast
description: "Raycast 快捷操作。通过 Raycast API 执行脚本命令、管理剪贴板、控制窗口等。仅限 macOS。需要安装 Raycast。"
---

# raycast Skill

操作 Raycast 效率工具，执行快捷命令。

## 前置要求

- 仅限 macOS
- 需要安装 Raycast：https://raycast.com
- 需要安装 Raycast API：`npm install -g @raycast/api`
- 某些功能需要开启 Raycast Pro

## 可用工具

| 工具 | 说明 |
|------|------|
| raycast_run | 执行 Raycast 命令 |
| raycast_clipboard | 剪贴板操作 |
| raycast_window | 窗口管理 |
| raycast_snippet | 代码片段 |
| raycast_search | 快速搜索 |

## 使用示例

```
# 执行命令
raycast_run command="emoji"

# 窗口管理
raycast_window action="maximize"

# 搜索
raycast_search query="chrome"
```

## Raycast API

详见：https://developers.raycast.com
