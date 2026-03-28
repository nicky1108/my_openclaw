# Changelog

## [V3.1] - 2026-03-28

### 新增
- Web UI 模型管理功能
  - 设置页面显示已配置模型列表
  - 单选按钮切换主模型
  - 支持添加自定义模型（名称、模型ID、Base URL、环境变量名、API Key）
  - 显示 API Key 配置状态（已配置/未配置）
- 新增 `/admin/llm-config` 接口，支持获取/更新完整 LLM 配置

### 变更
- 配置保存到 `config.json` 和 `.env`，需重启服务生效

---

## [V3.0] - 2026-03-28

### 新增
- **Upgrade 10**: LLM 多模型 Fallback
  - 支持主模型 + 备用模型链，主模型失败自动切换
  - 每个 provider 独立重试 + 指数退避
  - `config.json` 配置模型链（MiniMax 主模型 + 硅基流动备用）

- **Upgrade 11**: Compactor 上下文压缩
  - 新增 `core/compactor.py`，对话历史过长时自动压缩
  - 与 LoopDetector 集成，检测到循环时触发压缩

- **Upgrade 12**: 工具参数 JSON Schema 校验
  - `tool_registry.py` `execute()` 执行前校验参数类型和必填字段
  - 校验失败返回中文友好错误消息，不执行 handler 不抛异常
  - 新增 `jsonschema` 依赖

### 修复
- **记忆系统重大修复**
  - 修复 `gateway._run_agent()` 缺失 `inject_relevant_memory` 调用（WebSocket 消息从未注入记忆）
  - 修复 `gateway._run_agent()` 缺失 `flush_session` 调用（对话历史从未持久化）
  - 修复 `inject_relevant_memory` 无结果时清空记忆的逻辑（改为回退到最近记忆）
  - 始终优先注入 `user_info` 类记忆（用户身份信息每轮必须存在）
  - System Prompt 加入记忆指引，LLM 主动判断并保存重要信息

### 变更
- 清理所有 bak 备份文件
- 修正 `memory_search` 参数名 `query` → `keyword`（与 handler 一致）
- Skill 工具注册时补充 `description` 和 `parameters`

---

## [V2.0] - 2026-03-27

### 新增
- Upgrade 01-09 完成
- 异步化 + 流式通信
- 安全加固
- 多渠道支持
- Web UI 工程化

---

## [V1.0] - 2026-03-27

### 新增
- My OpenClaw 初始版本
- 从零构建 AI Agent
