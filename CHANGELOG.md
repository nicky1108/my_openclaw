# Changelog

## [V5.0] - 2026-03-29

### 🎯 教学重点：子代理架构设计

V5.0 的核心是**子代理（Sub-Agent）**机制——这是多 Agent 系统的入门概念。主 Agent 可以像"项目经理"一样，将子任务分配给专门的"专家代理"并行处理，最后汇总结果。

**关键设计决策（适合教学讨论）：**
1. **为什么子代理不共享对话历史？** → 避免上下文污染，每个子任务有独立上下文
2. **为什么用 ContextVar 而不是全局变量记录嵌套深度？** → asyncio 并发安全，多个子代理同时运行互不干扰
3. **为什么限制最大嵌套深度（3层）？** → 防止无限递归，保护系统资源
4. **为什么子代理是"用完即弃"的？** → 降低复杂度，不需要管理子代理生命周期

---

### 新增

- **Upgrade 21A: 串行子代理 `spawn_agent`**
  - 新增 `core/sub_agent.py`: `SubAgentRunner` 类，轻量级子代理运行时
    - 独立对话历史（`_messages`），不污染主 Agent
    - 支持专属 `system_prompt`（实现"专家角色"，如"你是 Python 代码审查专家"）
    - 支持 `allowed_tools` 白名单（细粒度权限控制）
    - 支持 `max_turns` 限制（默认 10，防止子代理死循环）
  - 新增 `tools/spawn_tools.py`: `spawn_agent` 工具
    - 检查嵌套深度（`MAX_SPAWN_DEPTH = 3`），防止无限递归
    - 使用 `contextvars.ContextVar` 实现异步安全的深度计数
    - 通过 `context` 参数注入 `llm_client` 和 `tool_registry`

- **Upgrade 21B: 并发子代理 `spawn_agents_parallel`**
  - 同一文件新增 `spawn_agents_parallel` 工具
    - 最多并发 5 个子代理（防止资源过度占用）
    - 使用 `asyncio.gather()` 并行执行，`return_exceptions=True` 确保单个子代理失败不影响其他
    - 结果按任务顺序汇总返回

- **完整 JSON Schema 参数校验（支撑子代理）**
  - `tool_registry.py` 新增 `_json_schemas` 字典，存储完整 JSON Schema
  - `register()` 新增 `json_schema` 参数
  - 参数校验优先使用完整 Schema（支持嵌套数组/对象），回退到简化版
  - `server.py` `_register_from_schema()` 同时传递简化版和完整版 Schema

### 变更

- `agent.py`: 工具执行前注入 `llm_client` 和 `tool_registry` 到 `registry._context`
- `core/tool_registry.py`: 新增 `get_all_schemas()` 方法，供子代理获取可用工具列表
- `server.py`: 
  - 注册 `spawn_agent` 和 `spawn_agents_parallel` 工具
  - System Prompt 追加子代理工具使用说明

### 兼容性

- 所有现有工具无需修改，完全向后兼容
- 子代理工具通过 `context` 参数获取依赖，不破坏现有调用约定

---

### 版本能力全景（V5.0 累计）

| 能力 | 状态 |
|------|------|
| 多渠道（WebUI / 钉钉 / 终端） | ✅ |
| 流式输出（SSE / WebSocket） | ✅ |
| 长期记忆（FTS5 + 摘要层 MEMORY.md） | ✅ |
| 记忆跨渠道共享 | ✅ |
| 多 LLM 模型切换 + Fallback 链 | ✅ |
| 工具调用（memory / send_card / skill） | ✅ |
| DingTalk ActionCard 交互卡片 | ✅ |
| JSON Schema 工具参数校验 | ✅ |
| 上下文压缩（Compactor） | ✅ |
| Skill 热加载（SkillWatcher） | ✅ |
| Web UI 模型管理 | ✅ |
| SiliconFlow / MiniMax / OpenAI 兼容 | ✅ |
| **子代理（串行 + 并发）** | ✅ **NEW** |
| **子代理权限白名单** | ✅ **NEW** |
| **子代理递归深度防护** | ✅ **NEW** |

---

## [V4.0] - 2026-03-28

### 新增
- **Upgrade 16: 钉钉富文本 + ActionCard 交互卡片**
  - 新增 `tools/send_card.py`：DingTalk ActionCard 工具，支持标题、正文、多按钮
  - 新增 `_detect_message_type()`：自动识别 Markdown 格式，动态切换 text / markdown / card 消息类型
  - `gateway.py` 支持 `channel_id` / `channel_adapter` 上下文注入，send_card 工具可获取当前渠道实例
  - `tool_registry.py` 新增 `set_context()` / `get_context()`，工具执行时自动注入 context 参数
  - `prompt_builder.py` 支持按 `channel_id` 生成渠道差异化指令（钉钉专属 send_card 说明）
  - `server.py` 注册 send_card 工具及 JSON Schema

- **多 LLM Provider 兼容层**
  - `llm_client.py` 新增 `_clean_messages()`：assistant 消息含 tool_calls 时将空 content 转为 None，兼容 SiliconFlow 等严格校验的 API
  - 自动检测 SiliconFlow provider，跳过 tools 参数（DeepSeek-V3 不支持 function calling）

### 修复
- **记忆系统深度修复（6 个根因）**

  1. `session_manager.py` `_build_system_prompt()`：改为实时调用 `build_base_system_prompt()` 读取最新 MEMORY.md，不再使用启动时快照
  2. `session_manager.py` `inject_relevant_memory()`：三处 `self._base_system_prompt` 均改为实时 `build_base_system_prompt()`，确保每轮对话注入时也使用最新记忆
  3. `memory_store.py` `memory_load_recent()`：添加 MEMORY.md 跳过逻辑，防止摘要文件标题被解析为 `[unknown]` 垃圾记忆
  4. `memory_store.py` `_fallback_search()`：同上，排除 MEMORY.md 防止搜索结果被污染
  5. `tools/memory.py` 三个 handler 签名补全 `base_dir: str = ""` 参数，与 `tool_registry.execute()` 调用约定对齐（此前记忆工具实际上从未成功执行）
  6. `server.py` prompt 模板示例中去除硬编码用户名（"allen"），改为占位符，防止 LLM 把示例当事实

- **钉钉消息格式修复**
  - `dingtalk.py` msgKey 由硬编码 `sampleText` 改为根据 message_type 动态映射
  - msgParam 结构从嵌套改为扁平，符合钉钉 batchSend API 要求

### 变更
- `.gitignore` 新增排除规则：`*bak.py`、`*upgrade12bak.py`、`*upgrade13bak.py`、`data/*.db`
- `channels.yaml` 配置钉钉机器人 clientID / clientSecret
- `config.json` 新增 SiliconFlow provider 配置
- `requirements.txt` 新增 `dingtalk-stream` 依赖

### 版本能力全景（V4.0 累计）

| 能力 | 状态 |
|------|------|
| 多渠道（WebUI / 钉钉 / 终端） | ✅ |
| 流式输出（SSE / WebSocket） | ✅ |
| 长期记忆（FTS5 + 摘要层 MEMORY.md） | ✅ |
| 记忆跨渠道共享 | ✅ |
| 多 LLM 模型切换 + Fallback 链 | ✅ |
| 工具调用（memory / send_card / skill） | ✅ |
| DingTalk ActionCard 交互卡片 | ✅ |
| JSON Schema 工具参数校验 | ✅ |
| 上下文压缩（Compactor） | ✅ |
| Skill 热加载（SkillWatcher） | ✅ |
| Web UI 模型管理 | ✅ |
| SiliconFlow / MiniMax / OpenAI 兼容 | ✅ |

---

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
