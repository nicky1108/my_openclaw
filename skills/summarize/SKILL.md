---
name: summarize
description: "内容摘要工具。Use when: 需要总结长文本、网页、文件或 YouTube 视频内容时使用。NOT for: 需要原文完整内容、翻译、改写等操作。"
---

# Summarize Skill

内容摘要工具，支持多种输入源：
- 文本内容
- URL 网页
- 本地文件
- YouTube 视频（字幕提取）

## 功能

- 智能摘要：提取关键信息
- 多语言支持：中英文均可
- 多种摘要长度：简短/中等/详细
- 结构化输出：要点列表

## 工具列表

| 工具 | 功能 |
|------|------|
| `summarize_text` | 摘要文本内容 |
| `summarize_url` | 摘要网页内容 |
| `summarize_file` | 摘要本地文件 |
| `summarize_youtube` | 摘要 YouTube 视频 |

## 使用示例

```
用户：帮我总结这篇文章 https://example.com/article
Agent：调用 summarize_url(url="https://example.com/article")

用户：总结一下这个文件的内容
Agent：调用 summarize_file(path="./report.md")

用户：这个视频讲了什么？
Agent：调用 summarize_youtube(url="https://youtube.com/watch?v=xxx")
```

## 技术说明

- 使用 LLM 进行摘要生成
- 支持自定义摘要长度和风格
- 自动检测内容语言
