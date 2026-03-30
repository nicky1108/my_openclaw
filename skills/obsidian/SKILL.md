---
name: obsidian
description: "Obsidian 本地笔记管理。搜索、读取、创建、更新 Markdown 笔记文件。需要配置 OBSIDIAN_VAULT_PATH 环境变量指向你的 vault 目录。"
---

# obsidian Skill

管理 Obsidian 本地笔记库，操作 Markdown 文件。

## 前置要求

1. 安装 Obsidian：https://obsidian.md
2. 设置环境变量：`export OBSIDIAN_VAULT_PATH=/path/to/your/vault`
3. 或在首次使用时指定 vault 路径

## 可用工具

| 工具 | 说明 |
|------|------|
| obsidian_search | 搜索笔记内容 |
| obsidian_read | 读取笔记内容 |
| obsidian_create | 创建新笔记 |
| obsidian_update | 更新笔记内容 |
| obsidian_list | 列出笔记文件 |
| obsidian_tags | 提取所有标签 |

## 使用示例

```
# 搜索包含关键词的笔记
obsidian_search query="项目计划"

# 读取指定笔记
obsidian_read path="Daily/2024-03-30.md"

# 创建新笔记
obsidian_create path="Notes/新笔记.md" content="# 新笔记\n内容..."
```
