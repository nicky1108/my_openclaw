# My OpenClaw 开发历程

本文档记录了 My OpenClaw 项目从零开始到 v9.1 的完整开发历程。

---

## 项目概览

| 指标 | 数值 |
|------|------|
| 总版本数 | 10 个（V1.0 → V9.1） |
| 总 Upgrade 数 | 45 个 |
| 工具数量 | 20+ 个 |
| 渠道支持 | WebSocket、钉钉、Telegram、CLI |
| 开发周期 | 2026-03 |

---

## V1.0 — 从零构建 AI Agent

**发布时间**：项目启动

**核心目标**：搭建 AI Agent 最小可行骨架

### 完成内容

- 基础对话循环：User → LLM → Tool → Response
- LLM 客户端：支持 OpenAI 兼容 API
- 工具系统雏形：execute_command、read_file、write_file
- Session 数据结构：messages、session_id
- 简单 HTTP 接口：`/chat` 单轮对话

### 项目结构

```
my_openclaw/
├── agent.py          # Agent 执行循环
├── llm_client.py     # LLM 调用
├── tools.py          # 工具实现
├── session.py        # 会话数据
└── server.py         # HTTP 服务
```

---

## V2.0 — 异步化 + 流式通信 + 安全加固 + 多渠道

**发布时间**：Upgrade 01-09 完成

**核心目标**：生产级架构改造

### Upgrade 01：异步改造

| 改动 | 描述 |
|------|------|
| async/await | 全链路异步化，提升并发能力 |
| 工具并发执行 | 多工具并行调用，减少响应延迟 |
| httpx | 替换 requests，支持异步 HTTP |

### Upgrade 02：Function Calling 原生支持

| 改动 | 描述 |
|------|------|
| tools 参数 | LLM 请求携带 tools 定义 |
| JSON Schema | 参数校验，类型安全 |
| Tool Call 解析 | 解析 LLM 返回的工具调用意图 |

### Upgrade 03：Session 持久化

| 改动 | 描述 |
|------|------|
| Write-Through | 每次对话后写盘 |
| 启动恢复 | 服务重启后自动恢复历史会话 |
| JSON 序列化 | Session 与 JSON 互转 |

### Upgrade 04：相关性记忆注入

| 改动 | 描述 |
|------|------|
| 记忆文件 | MEMORY.md 存储长期记忆 |
| 相关性检索 | 根据用户问题召回相关记忆 |
| 注入 System Prompt | 召回的记忆注入上下文 |

### Upgrade 05：Bearer Token 认证

| 改动 | 描述 |
|------|------|
| OPENCLAW_TOKEN | 环境变量配置认证令牌 |
| 请求拦截 | 无 Token 请求返回 401 |
| 白名单 | 部分 API 无需认证 |

### Upgrade 06：新协议帧 + 审批等待

| 改动 | 描述 |
|------|------|
| 协议帧 | `{type, session_id, payload}` 统一消息格式 |
| 审批等待 | 危险操作需用户确认 |
| 状态机 | `idle` → `thinking` → `waiting_approval` → `executing` |

### Upgrade 07：Skill 系统

| 改动 | 描述 |
|------|------|
| SKILL.md | Skill 描述文件 |
| tools.py | Skill 工具实现 |
| 热加载 | 运行时加载/卸载 Skill |
| Skill 目录 | `skills/` + `~/.my_openclaw/skills/` |

### Upgrade 08：Channel 渠道

| 改动 | 描述 |
|------|------|
| ChannelAdapter | 渠道适配器基类 |
| TerminalAdapter | 命令行渠道 |
| ChannelRegistry | 渠道注册中心 |
| 统一消息格式 | IncomingMessage / OutgoingMessage |

### Upgrade 09：静态文件服务

| 改动 | 描述 |
|------|------|
| /static | 静态文件路由 |
| index.html | Web UI 入口 |
| CSP 安全头 | Content-Security-Policy |

---

## V3.0 — 多模型 Fallback + JSON Schema + 记忆修复

**发布时间**：Upgrade 10-12 完成

**核心目标**：稳定性与智能化提升

### Upgrade 10：Compaction 对话压缩

| 改动 | 描述 |
|------|------|
| 滑动窗口 | 保留最近 N 条消息 |
| 摘要生成 | 历史消息压缩为摘要 |
| Token 节省 | 避免上下文溢出 |

### Upgrade 11：记忆分类与摘要

| 改动 | 描述 |
|------|------|
| 分类标签 | 事实/偏好/任务/事件 |
| 重要性评分 | 记忆条目权重 |
| 自动摘要 | 长记忆压缩 |

### Upgrade 12：长期记忆写入工具

| 工具 | 功能 |
|------|------|
| memory_write | 写入长期记忆 |
| memory_search | 搜索相关记忆 |
| memory_summary_update | 更新摘要层 |

---

## V3.1 — Web UI 模型管理

**发布时间**：Web UI 增强

### 完成内容

- LLM 模型列表展示
- 主模型切换
- API 连通性测试
- 模型参数配置

---

## V4.0 — 钉钉 ActionCard + 记忆深度修复 + 多 LLM 兼容

**发布时间**：Upgrade 13-16 完成

**核心目标**：企业级渠道适配

### Upgrade 13：MEMORY.md 动态摘要

| 改动 | 描述 |
|------|------|
| 摘要层 | MEMORY.md 维护全局摘要 |
| 日记层 | 每日记忆文件 |
| 增量更新 | 新记忆触发摘要更新 |

### Upgrade 14：记忆召回规则

| 改动 | 描述 |
|------|------|
| 时效性 | 近期记忆权重更高 |
| 频次 | 常访问记忆权重更高 |
| 相关性 | 语义相似度匹配 |

### Upgrade 15：钉钉渠道适配

| 改动 | 描述 |
|------|------|
| Stream 模式 | WebSocket 长连接 |
| 消息回调 | 接收用户消息 |
| 主动推送 | 机器人主动发消息 |
| 会话管理 | user_id ↔ session_id 映射 |

### Upgrade 16：send_card 交互卡片

| 改动 | 描述 |
|------|------|
| ActionCard | 钉钉交互卡片 |
| 按钮回调 | 用户点击触发动作 |
| 表单提交 | 收集用户输入 |

---

## V5.0 — 子代理架构

**发布时间**：Upgrade 17-21 完成

**核心目标**：任务分解与并行执行

### Upgrade 17：web_search / web_fetch / edit 工具

| 工具 | 功能 |
|------|------|
| web_search | DuckDuckGo 搜索 |
| web_fetch | 网页内容提取 |
| edit | 精准字符串替换 |

### Upgrade 18：工具并发限流

| 改动 | 描述 |
|------|------|
| Semaphore | 限制最大并发数 |
| 队列管理 | 工具调用排队 |
| 超时控制 | 单工具执行超时 |

### Upgrade 19：钉钉消息类型自动检测

| 改动 | 描述 |
|------|------|
| 文本/Markdown | 自动识别格式 |
| 卡片适配 | 根据内容选择展示方式 |
| 富媒体支持 | 图片、链接、附件 |

### Upgrade 20：Cron 定时任务

| 改动 | 描述 |
|------|------|
| Cron 表达式 | 支持 5 字段 cron |
| 任务管理 | CRUD + 启停控制 |
| APScheduler | 定时调度框架 |

### Upgrade 21：子代理

| 工具 | 功能 |
|------|------|
| spawn_agent | 串行子任务 |
| spawn_agents_parallel | 并行子任务 |
| 结果聚合 | 汇总子代理输出 |

---

## V6.0 — 身份系统

**发布时间**：Upgrade 22-30 完成

**核心目标**：Agent 人格化与能力增强

### Upgrade 22：Thinking 推理深度控制

| 级别 | 描述 |
|------|------|
| off | 不输出思考过程 |
| low | 简要思考 |
| medium | 中等思考 |
| high | 详细思考 |
| xhigh | 最深度思考 |

### Upgrade 23：消息队列系统

| 改动 | 描述 |
|------|------|
| 入队 | 消息先入队再处理 |
| 出队 | 按顺序消费消息 |
| 持久化 | 队列状态写盘 |

### Upgrade 24：apply_patch 批量文件操作

| 改动 | 描述 |
|------|------|
| 原子操作 | 多文件变更一次性提交 |
| 回滚支持 | 失败时自动回滚 |
| diff 生成 | 自动生成变更差异 |

### Upgrade 25：Hooks 事件体系

| 事件 | 触发时机 |
|------|----------|
| MESSAGE_RECEIVED | 收到用户消息 |
| MESSAGE_SENT | 发送回复消息 |
| COMMAND_SLASH | 斜杠命令 |
| TOOL_CALLED | 工具调用前/后 |

### Upgrade 26：Bootstrap Budget 预算管理

| 改动 | 描述 |
|------|------|
| Token 预算 | 启动阶段限制 token 消耗 |
| 文件截断 | 超长文件自动截断 |
| 按需加载 | 大文件延迟加载 |

### Upgrade 27：/btw 旁路问答

| 改动 | 描述 |
|------|------|
| 斜杠命令 | `/btw 问题` 触发 |
| 不影响主对话 | 旁路处理，不入历史 |
| 快速查询 | 适合简单问答 |

### Upgrade 28：Context Engine 插件化

| 引擎 | 特点 |
|------|------|
| legacy | 滑动窗口，保留最近 N 条 |
| smart | 语义检索 + 最近消息混合 |
| 可扩展 | 支持自定义引擎 |

### Upgrade 29：ACP 跨进程协议

| 改动 | 描述 |
|------|------|
| acp_send | 向外部进程发送消息 |
| acp_abort | 中止跨进程调用 |
| Unix Socket | 本地进程通信 |

### Upgrade 30：身份系统

| 改动 | 描述 |
|------|------|
| identity.name | Agent 名称 |
| identity.emoji | 头像 emoji |
| Ack Reaction | 收到消息后表态 |
| Response Prefix | 回复前缀 |

---

## V7.0 — 正式版发布

**发布时间**：Upgrade 31-42 完成

**核心目标**：稳定性完善，生产就绪

### Upgrade 31：诊断追踪 trace.jsonl

| 改动 | 描述 |
|------|------|
| TraceEvent | 记录每个阶段的事件 |
| token 统计 | prompt_tokens / completion_tokens |
| 错误追踪 | 异常堆栈记录 |

### Upgrade 32：Fast Mode 快速响应

| 改动 | 描述 |
|------|------|
| 快速模式 | 跳过深度思考 |
| 适合场景 | 简单指令、闲聊 |
| 用户可控 | 通过工具切换 |

### Upgrade 33：Heartbeat 心跳任务

| 改动 | 描述 |
|------|------|
| 定时心跳 | 每 30 秒发送心跳 |
| 连接保活 | 防止 WebSocket 断开 |
| 状态检测 | 监控连接健康 |

### Upgrade 34：入站消息去重

| 改动 | 描述 |
|------|------|
| message_id | 消息唯一标识 |
| TTL | 20 分钟过期 |
| 重复丢弃 | 已处理消息跳过 |

### Upgrade 35：入站消息防抖

| 改动 | 描述 |
|------|------|
| 时间窗口 | 300ms 合并窗口 |
| 消息合并 | 连续消息合并处理 |
| 触发时机 | 窗口结束再处理 |

### Upgrade 36：NO_REPLY 静默 Token

| 改动 | 描述 |
|------|------|
| 特殊 token | `<NO_REPLY>` |
| 静默响应 | LLM 可选择不回复 |
| 适用场景 | 纯工具调用场景 |

### Upgrade 37：Typing 状态指示

| 改动 | 描述 |
|------|------|
| "正在输入" | 处理期间显示状态 |
| Keepalive | 每 4 秒续期 |
| 渠道适配 | 各渠道实现差异 |

### Upgrade 38：会话自动话题标题

| 改动 | 描述 |
|------|------|
| 首轮生成 | 第一轮对话后触发 |
| LLM 总结 | 调用 LLM 生成标题 |
| 替换 session_id | UI 显示话题而非 ID |

### Upgrade 39：session 工具三件套

| 工具 | 功能 |
|------|------|
| session_status | 查询当前会话状态 |
| sessions_list | 列出所有会话 |
| sessions_history | 获取会话历史消息 |

### Upgrade 40：message 主动发消息

| 工具 | 功能 |
|------|------|
| message_send | 向指定用户发消息 |
| message_reply | 回复指定消息 |
| message_broadcast | 广播消息 |
| message_reaction | 添加表情反应 |

### Upgrade 41：agents_list + AgentRegistry

| 改动 | 描述 |
|------|------|
| AgentRegistry | Agent 注册中心 |
| agents_list | 查询可用 Agent |
| 多 Agent 支持 | 不同用途的 Agent |

### Upgrade 42：Skill 智能安装

| 改动 | 描述 |
|------|------|
| ClawHub | Skill 中心 |
| skill_install | 安装工具 |
| 安全审查 | 安装前检查危险命令 |
| 热加载 | 安装后立即生效 |

---

## V8.0 — Web UI 丰富化 + CLI 命令体系 + 分发体系

**发布时间**：Upgrade 43-45 完成

**核心目标**：从命令行工具到完整 Web 应用

### Upgrade 43：Web UI 丰富化

#### 43A：P0 核心视图

| 组件 | 功能 |
|------|------|
| OverviewDashboard | 系统概览（状态、会话数、Skill 数、运行时长） |
| SessionsList | 会话历史列表（话题、消息数、最后活跃） |
| ChatView | 实时聊天（WebSocket + 工具调用可视化） |

#### 43B：管理视图

| 组件 | 功能 |
|------|------|
| SkillsManager | Skill 列表（名称、描述、工具数） |
| CronManager | 定时任务（CRUD + 启停控制） |

#### 43C：统计视图

| 组件 | 功能 |
|------|------|
| UsageChart | Token 用量趋势图（7/14/30 天） |
| 侧边栏导航 | 7 个视图入口 + 新建对话按钮 |

#### 43D：配置视图

| 组件 | 功能 |
|------|------|
| LLMSettings | LLM 模型管理（列表、切换、测试） |
| ChannelSettings | 渠道配置（钉钉/Telegram 参数） |

### Upgrade 44：CLI 命令体系

| 命令 | 功能 |
|------|------|
| `python cli.py` | 默认启动 Gateway |
| `python cli.py --version` | 显示版本号 |
| `python cli.py gateway start/stop/restart/status` | Gateway 管理 |
| `python cli.py doctor` | 系统健康检查 |
| `python cli.py skills list/install` | Skill 管理 |
| `python cli.py memory search` | 记忆搜索 |
| `python cli.py dashboard` | 打开 Web UI |

### Upgrade 45：分发体系

#### 45A：安装脚本

| 文件 | 功能 |
|------|------|
| `install.sh` | 一键安装（Python 检测、虚拟环境、依赖） |
| `pyproject.toml` | 标准依赖声明 |
| `requirements.txt` | pip 安装格式 |

#### 45B：Docker

| 文件 | 功能 |
|------|------|
| `Dockerfile` | 容器镜像（Python 3.11-slim） |
| `docker-compose.yml` | 编排（端口映射 + Volume） |
| `.dockerignore` | 构建排除规则 |

---

## V9.0 — 对话体验增强 + Skill 智能搜索安装 + 用量追踪

**发布时间**：2026-03-29

**核心目标**：用户体验提升

### 新功能

| 功能 | 描述 |
|------|------|
| skill_search | 在 GitHub 搜索 openclaw-skill |
| skill_install | 支持 GitHub URL / 本地 zip / ClawHub 安装 |
| 会话自动标题 | 首轮对话后自动生成话题 |
| 导航状态保持 | 切换页面保留聊天状态 |
| Token 用量追踪 | trace.jsonl 记录用量 |

### Bug 修复

| 问题 | 修复 |
|------|------|
| 导航切换丢失状态 | 状态提升到 App.tsx |
| 用量统计无数据 | 修复 trace 路径 + 启用配置 |
| Skill 工具注册失败 | Schema 格式统一为扁平格式 |
| httpx 代理 SSL 失败 | AsyncHTTPTransport(proxy=None) |
| Enter 误发送 | Enter 换行，Ctrl+Enter 发送 |

---

## V9.1 — 钉钉渠道修复

**发布时间**：2026-03-29

**核心目标**：钉钉渠道可用性修复

### Bug 修复

| 问题 | 根因 | 修复 |
|------|------|------|
| WebUI 渠道配置详情不显示 | API 未读 channels.yaml | 合并两个配置源 |
| 前端字段不匹配 | 字段名不一致 | 修正为 client_id/client_secret |
| 钉钉 Stream 崩溃 | websockets 16.0 不兼容 | 降级到 websockets<15 |
| session 保存错误 | asyncio.to_thread 在 uvloop 出错 | 改为同步 mkdir |

### 改进

- 清理所有 .bak 备份文件
- 更新 .gitignore 忽略备份文件

---

## 项目里程碑

| 版本 | 里程碑意义 |
|------|-----------|
| V1.0 | 项目启动，最小可行产品 |
| V2.0 | 生产级架构，异步化改造 |
| V3.0 | 多模型支持，记忆系统完善 |
| V4.0 | 企业渠道（钉钉）集成 |
| V5.0 | 子代理架构，任务分解能力 |
| V6.0 | 身份系统，Agent 人格化 |
| V7.0 | 正式版，42 个 Upgrade 整合 |
| V8.0 | Web UI 完善，分发体系建立 |
| V9.0 | 用户体验提升，Skill 生态 |
| V9.1 | 渠道稳定性修复 |

---

## 技术栈演进

| 阶段 | 技术栈 |
|------|--------|
| V1.0 | Python + FastAPI + OpenAI API |
| V2.0 | + asyncio + httpx + WebSocket |
| V3.0 | + ChromaDB + JSON Schema |
| V4.0 | + 钉钉 Stream SDK |
| V5.0 | + APScheduler + 子代理 |
| V6.0 | + Hooks + ACP 协议 |
| V7.0 | + Token 预算 + 诊断追踪 |
| V8.0 | + React + TypeScript + Docker |
| V9.0 | + GitHub API + 用量统计 |

---

## 未来规划

- [ ] 多租户支持
- [ ] 插件市场（ClawHub 完整版）
- [ ] 多语言 SDK
- [ ] 云原生部署（Kubernetes）
- [ ] 监控告警体系
- [ ] 知识库 RAG 增强

---

*本文档由开发过程自动整理，记录了 My OpenClaw 从零到 v9.1 的完整历程。*
