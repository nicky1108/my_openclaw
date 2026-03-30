---
name: tts
description: |
  文字转语音（TTS）工具。优先使用 Edge TTS（免费，高音质），自动降级到系统 TTS。
  Use when: 需要朗读文字、发送语音消息、语音播报通知。
  NOT for: 语音识别（请用 media_transcribe_audio）。
license: internal
allowed-tools:
  - tts_speak
  - tts_synthesize_file
---
