---
name: gemini
description: "Google Gemini 模型调用工具。支持文本生成、对话、图像理解等功能。需要 GEMINI_API_KEY 环境变量。"
---

# gemini Skill

封装 Google Gemini API，实现 AI 文本生成功能。

## 前置要求

1. 获取 Gemini API Key：https://makersuite.google.com/app/apikey
2. 设置环境变量：`export GEMINI_API_KEY=your_api_key`
3. 安装依赖：`pip install google-generativeai`

## 可用工具

| 工具 | 说明 |
|------|------|
| gemini_chat | 发送消息到 Gemini 模型 |
| gemini_generate | 生成文本内容 |
| gemini_models | 列出可用模型 |

## 使用示例

```
# 简单对话
gemini_chat message="你好，介绍一下你自己"

# 指定模型
gemini_chat message="写一首诗" model="gemini-1.5-pro"

# 列出模型
gemini_models
```
