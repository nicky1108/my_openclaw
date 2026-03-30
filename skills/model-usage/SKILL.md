---
name: model-usage
description: "模型使用追踪和统计工具。分析 trace 日志，统计各模型的 token 使用量、调用次数、成本等。"
---

# model-usage Skill

追踪和统计模型使用情况，基于 `data/logs/trace.jsonl` 日志文件。

## 可用工具

| 工具 | 说明 |
|------|------|
| get_usage_summary | 获取使用概览（总调用数、总 token 数等） |
| get_model_breakdown | 按模型统计使用情况 |
| get_daily_usage | 按日期统计使用情况 |
| get_session_usage | 按会话统计使用情况 |

## 使用示例

```
# 获取总体使用概览
get_usage_summary

# 按模型查看使用统计
get_model_breakdown

# 查看最近 7 天的使用趋势
get_daily_usage days=7
```
