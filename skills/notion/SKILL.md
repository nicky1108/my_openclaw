---
name: notion
description: "Notion 工作区操作。Use when: 需要搜索 Notion 页面、创建/更新页面、查询数据库、添加内容块时使用。NOT for: 需要 Notion 高级功能（如权限管理、工作区设置）。"
---

# Notion Skill

操作 Notion 工作区，包括数据库、页面、块等。

## 功能

- 页面操作：创建、读取、更新、搜索
- 数据库操作：查询、创建条目
- 块操作：添加内容块
- 搜索：搜索页面和数据库

## 前置要求

1. 创建 Notion Integration: https://www.notion.so/my-integrations
2. 获取 API Token
3. 设置环境变量: `NOTION_API_KEY=secret_xxx`
4. 将 Integration 分享给需要访问的页面/数据库

## 工具列表

| 工具 | 功能 |
|------|------|
| `notion_search` | 搜索页面和数据库 |
| `notion_get_page` | 获取页面内容 |
| `notion_create_page` | 创建新页面 |
| `notion_update_page` | 更新页面属性 |
| `notion_query_db` | 查询数据库 |
| `notion_create_db_item` | 创建数据库条目 |
| `notion_append_blocks` | 添加内容块 |

## 使用示例

```
用户：在 Notion 搜索包含"项目"的页面
Agent：调用 notion_search(query="项目")

用户：创建一个新页面
Agent：调用 notion_create_page(title="会议纪要", content="...")

用户：查询任务数据库
Agent：调用 notion_query_db(database_id="xxx")
```

## API 参考

- Notion API: https://developers.notion.com/
