# 更新日志 - V2.0

## [2.0.0] - 2026-03-28

基于 V1.0 的 16 个 Step 基础，完成 Upgrade 01 ~ Upgrade 09 共 9 个升级阶段。
重点方向：异步化、流式通信、安全加固、多渠道架构、Skill 热加载、Web UI 工程化。

---

### Upgrade 01 - 异步化改造
- 工具执行改为 `asyncio.create_subprocess_exec`，不再阻塞事件循环
- `ToolRegistry.execute()` 改为 `async def`
- Agent.run() 改为 `async def`，工具调用使用 `asyncio.gather()` 并发执行

### Upgrade 02 - 流式通信 + 原生 Function Calling
- LLM 调用改为 async，支持 OpenAI 原生 function calling（传入 tools 参数）
- 新增 `stream_turn()` 方法：流式版本的 Agent 执行，逐 token yield
- 工具结果消息格式改为 `{"role": "tool", "tool_call_id": "..."}`
- 新增 `PromptBuilder`：构建 OpenAI function calling 格式的 tools 参数

### Upgrade 03 - Session 持久化
- 新增 `SessionStore`：会话数据持久化到磁盘（JSON 文件）
- 服务启动时自动恢复历史 Session
- 新增 `_invoke_callback()` 静态方法：统一处理同步和异步回调

### Upgrade 04 - Web UI 初版
- 新增 `static/index.html`：单文件 Web UI（内联 CSS + JS）
- WebSocket 实时通信：连接状态指示灯、自动重连
- 消息气泡渲染：用户消息（右对齐深色）、Agent 回复（左对齐白色）
- 流式 delta 文本追加、打字动画、工具执行提示

### Upgrade 05 - 安全加固
- CORS 白名单配置化（从 config.json 读取）
- Token 认证：HTTP 接口从请求体取 token，WebSocket 从 URL query 取 token
- `trust_command` 工具：运行时追加信任命令到白名单
- 安全命令白名单从 config.json 动态加载

### Upgrade 06 - Gateway RPC 协议
- 实现标准 RPC 帧格式：req / res / event 三种帧
- 前端改为帧协议通信，保留旧版消息兼容
- 审批弹窗协议设计：`approval.request` 事件 + `approval.respond` 请求
- Gateway 新增 `request_approval()` 方法（Future 异步等待用户响应）

### Upgrade 07 - Skill 多目录 + 热加载
- Skill 多目录加载：workspace 级（项目内）覆盖 user 级（~/.my_openclaw/）
- SkillWatcher 文件监听热加载：修改 Skill 文件后自动重新加载
- 斜杠命令路由：`/weather 北京` → 直接调用 Skill 工具，跳过 LLM
- 工具隔离：每个 Skill 的工具独立注册

### Upgrade 08 - Adapter 多渠道架构
- Adapter 自动注册：扫描 `channels/` 目录自动发现渠道适配器
- 渠道配置热重载：`kill -HUP <pid>` 触发 SIGHUP 信号，重新加载 channels.yaml
- 管理接口：`GET /admin/channels` 查看渠道状态，`POST /admin/channels/{id}/restart` 重启渠道
- 渠道状态机：IDLE → CONNECTING → CONNECTED → ERROR，带自动重连

### Upgrade 09 - Web UI 工程化
- **CSS/JS 拆分**：index.html 拆分为 style.css + app.js，HTML 只保留骨架
- **CSP 安全头**：SecurityHeadersMiddleware 中间件，禁止内联脚本
  - `Content-Security-Policy: default-src 'self'; script-src 'self'`
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: strict-origin-when-cross-origin`
- **路径遍历防护**：自定义静态文件路由 + `is_within_dir()` 安全检查
- **错误排查文档**：新增 `错误排查.md`

---

### 已知问题

- **审批弹窗未完全集成**：前端 UI 和后端 Gateway 均已实现，但 Agent → ToolRegistry → shell_runner 的参数传递链路不完整，gateway 和 session_id 无法传递到工具 handler，导致弹窗无法触发。详见 `错误排查.md`。

### 文件结构（V2.0）

```
my_openclaw/
├── agent.py                # Agent 核心（async + stream_turn）
├── server.py               # HTTP/WebSocket 服务（CSP + 路径安全）
├── main.py                 # 命令行入口
├── types_.py               # 统一数据结构（ToolResult 等）
├── config.json             # 全局配置（白名单、CORS、provider）
├── channels.yaml           # 渠道配置
├── channels/               # 渠道适配器
│   ├── config.py           # 配置标准 + 注册中心 + 热重载
│   ├── dingtalk.py         # 钉钉适配器
│   └── terminal.py         # 终端适配器
├── core/                   # 核心模块
│   ├── session_manager.py  # 会话管理（持久化）
│   ├── tool_registry.py    # 工具注册表（循环检测）
│   ├── llm_client.py       # LLM 客户端（async + stream）
│   ├── prompt_builder.py   # Function calling 参数构建
│   ├── skill_watcher.py    # Skill 文件监听热加载
│   └── config_loader.py    # 配置加载器
├── gateway/                # 消息路由层
│   ├── gateway.py          # Gateway（RPC 协议 + 审批）
│   └── protocol.py         # 帧协议定义（req/res/event）
├── skills/                 # Skill 插件目录
│   ├── skill_loader.py     # Skill 加载器（多目录）
│   ├── hello/              # 示例 Skill
│   └── weather/            # 天气查询 Skill
├── tools/                  # 内置工具
│   ├── echo.py
│   ├── file_reader.py
│   ├── file_writer.py
│   ├── shell_runner.py     # Shell 执行（白名单 + 危险拦截）
│   └── memory.py           # 长期记忆
├── static/                 # Web UI（Upgrade 09 拆分后）
│   ├── index.html          # HTML 骨架
│   ├── style.css           # 样式表
│   └── app.js              # 前端逻辑
├── 错误排查.md              # 错误排查指南
└── 更新日志/               # 版本更新日志
```

### 升级路线回顾

| 阶段 | 日期 | 主题 |
|------|------|------|
| Upgrade 01 | 2026-03 | 异步化改造 |
| Upgrade 02 | 2026-03 | 流式通信 + Function Calling |
| Upgrade 03 | 2026-03 | Session 持久化 |
| Upgrade 04 | 2026-03 | Web UI 初版 |
| Upgrade 05 | 2026-03 | 安全加固 |
| Upgrade 06 | 2026-03 | Gateway RPC 协议 |
| Upgrade 07 | 2026-03 | Skill 热加载 |
| Upgrade 08 | 2026-03 | Adapter 多渠道架构 |
| Upgrade 09 | 2026-03-28 | Web UI 工程化 + V2.0 发布 |

---

[2.0.0]: http://43.134.239.198:8080/allen/my_openclaw/compare/V1.0...V2.0
