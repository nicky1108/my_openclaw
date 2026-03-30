---
name: sag
description: "ElevenLabs 语音合成。高质量的文本转语音服务，支持多种语音和语言。需要 ELEVENLABS_API_KEY 环境变量。"
---

# sag Skill

ElevenLabs 文本转语音服务，提供高质量 AI 语音合成。

## 前置要求

1. 注册 ElevenLabs 账号：https://elevenlabs.io
2. 获取 API Key：https://elevenlabs.io/app/settings/api-keys
3. 设置环境变量：`export ELEVENLABS_API_KEY=your_api_key`
4. 安装依赖：`pip install elevenlabs`

## 可用工具

| 工具 | 说明 |
|------|------|
| sag_speak | 文本转语音并播放 |
| sag_generate | 生成语音文件 |
| sag_voices | 列出可用语音 |
| sag_models | 列出可用模型 |

## 使用示例

```
# 文本转语音
sag_speak text="你好，欢迎使用语音合成服务"

# 生成语音文件
sag_generate text="Hello world" voice="Rachel" output="hello.mp3"

# 列出可用语音
sag_voices
```
