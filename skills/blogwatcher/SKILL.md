---
name: blogwatcher
description: "RSS/博客监控工具。订阅 RSS 源，检查更新，获取最新文章。支持 Atom 和 RSS 格式。"
---

# blogwatcher Skill

RSS 源监控和文章获取工具。

## 前置要求

- 安装依赖：`pip install feedparser`

## 可用工具

| 工具 | 说明 |
|------|------|
| rss_subscribe | 订阅 RSS 源 |
| rss_unsubscribe | 取消订阅 |
| rss_list | 列出所有订阅 |
| rss_fetch | 获取最新文章 |
| rss_check_updates | 检查更新 |
| rss_read | 读取文章内容 |

## 使用示例

```
# 订阅 RSS 源
rss_subscribe url="https://example.com/feed.xml" name="My Blog"

# 获取最新文章
rss_fetch name="My Blog" limit=10

# 检查所有订阅的更新
rss_check_updates

# 列出所有订阅
rss_list
```

## 数据存储

订阅信息保存在 `data/rss_subscriptions.json`
