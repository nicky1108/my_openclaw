---
name: apple-reminders
description: "Apple 提醒事项管理。通过 AppleScript 操作 macOS 提醒事项应用，支持创建、列出、完成、删除提醒。仅限 macOS。"
---

# apple-reminders Skill

操作 macOS 系统自带的提醒事项应用。

## 前置要求

- 仅限 macOS 系统
- 需要允许终端/脚本访问提醒事项（首次使用会弹出权限请求）
- 提醒事项应用需要在运行状态

## 可用工具

| 工具 | 说明 |
|------|------|
| reminders_list | 列出所有提醒事项 |
| reminders_create | 创建新提醒事项 |
| reminders_complete | 完成提醒事项 |
| reminders_delete | 删除提醒事项 |
| reminders_lists | 列出所有提醒列表 |

## 使用示例

```
# 列出所有提醒事项
reminders_list

# 创建新提醒
reminders_create name="买牛奶" list="购物"

# 完成提醒
reminders_complete name="买牛奶"

# 删除提醒
reminders_delete name="过期任务"
```
