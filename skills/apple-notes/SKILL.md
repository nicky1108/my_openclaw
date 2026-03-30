---
name: apple-notes
description: "Apple 备忘录管理。通过 AppleScript 操作 macOS 备忘录应用，支持搜索、创建、读取笔记。仅限 macOS。"
---

# apple-notes Skill

操作 macOS 系统自带的备忘录应用。

## 前置要求

- 仅限 macOS 系统
- 需要允许终端/脚本访问备忘录（首次使用会弹出权限请求）
- 备忘录应用需要在运行状态

## 可用工具

| 工具 | 说明 |
|------|------|
| notes_list | 列出所有备忘录 |
| notes_search | 搜索备忘录内容 |
| notes_create | 创建新备忘录 |
| notes_read | 读取备忘录内容 |
| notes_delete | 删除备忘录 |

## 使用示例

```
# 列出所有备忘录
notes_list

# 搜索备忘录
notes_search query="会议"

# 创建新备忘录
notes_create name="待办事项" body="- 买牛奶\n- 发邮件"
```
