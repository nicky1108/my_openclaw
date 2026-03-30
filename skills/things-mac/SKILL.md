---
name: things-mac
description: "Things 3 任务管理。通过 URL Scheme 操作 Things 应用，支持创建任务、项目、查看待办等。仅限 macOS。需要安装 Things 3。"
---

# things-mac Skill

操作 Cultured Code Things 3 任务管理应用。

## 前置要求

- 仅限 macOS
- 需要安装 Things 3：https://culturedcode.com/things/
- Things URL Scheme 已启用（默认启用）

## 可用工具

| 工具 | 说明 |
|------|------|
| things_add_todo | 创建新任务 |
| things_add_project | 创建新项目 |
| things_show | 显示指定列表或项目 |
| things_search | 搜索任务 |
| things_tags | 列出所有标签 |

## 使用示例

```
# 创建新任务
things_add_todo title="买牛奶" when="today" tags="购物"

# 创建项目
things_add_project title="新项目" area="工作"

# 显示今日任务
things_show list="today"

# 搜索任务
things_search query="会议"
```

## Things URL Scheme

详见：https://culturedcode.com/things/help/url-scheme/
