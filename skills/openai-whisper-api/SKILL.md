---
name: openai-whisper-api
description: "OpenAI Whisper 语音识别。将音频文件转录为文本，支持多种格式和语言。需要 OPENAI_API_KEY 环境变量。"
---

# openai-whisper-api Skill

使用 OpenAI Whisper API 进行语音识别。

## 前置要求

1. 获取 OpenAI API Key：https://platform.openai.com/api-keys
2. 设置环境变量：`export OPENAI_API_KEY=your_api_key`
3. 安装依赖：`pip install openai`

## 可用工具

| 工具 | 说明 |
|------|------|
| whisper_transcribe | 转录音频文件 |
| whisper_translate | 翻译音频为英文 |
| whisper_transcribe_url | 从 URL 转录音频 |

## 使用示例

```
# 转录本地音频文件
whisper_transcribe file="recording.mp3"

# 指定语言
whisper_transcribe file="audio.mp3" language="zh"

# 翻译为英文
whisper_translate file="chinese.mp3"

# 从 URL 转录
whisper_transcribe_url url="https://example.com/audio.mp3"
```

## 支持的格式

mp3, mp4, mpeg, mpga, m4a, wav, webm

文件大小限制：25MB
