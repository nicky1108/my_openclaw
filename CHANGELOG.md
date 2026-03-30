# 更新日志 (Changelog)

所有重要的变更都将记录在此文件中。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

---

## [v10.1] - 2026-03-30

### Skills 扩展包 - 新增 15 个 Skills，约 80 个工具

本次更新大幅扩展了 Skills 生态，新增 15 个高质量 Skills，涵盖系统管理、AI 服务集成、笔记管理、语音处理等多个领域。

### ✨ 新增 Skills

#### 第一批：系统工具类（5 个）

| Skill | 工具数 | 功能描述 |
|-------|--------|----------|
| **healthcheck** | 3 | 系统健康检查，监控磁盘/内存/CPU/网络/服务状态 |
| **session-logs** | 4 | 历史会话搜索，检索 data/sessions/ 下的对话记录 |
| **tmux** | 6 | 终端会话管理，创建/发送命令/捕获输出/关闭会话 |
| **gemini** | 4 | Google Gemini API 集成，支持对话和内容生成 |
| **model-usage** | 5 | 模型使用追踪，统计 token 消耗和成本估算 |

#### 第二批：macOS 原生应用（5 个）

| Skill | 工具数 | 功能描述 |
|-------|--------|----------|
| **obsidian** | 6 | Obsidian 笔记管理，搜索/读取/创建/更新 Markdown 文件 |
| **apple-notes** | 6 | Apple 备忘录操作，通过 AppleScript 管理系统备忘录 |
| **apple-reminders** | 5 | Apple 提醒事项，创建/完成/删除提醒 |
| **things-mac** | 6 | Things 3 任务管理，通过 URL Scheme 操作项目和任务 |
| **raycast** | 6 | Raycast 快捷操作，执行命令/窗口管理/剪贴板操作 |

#### 第三批：AI 服务与文档工具（5 个）

| Skill | 工具数 | 功能描述 |
|-------|--------|----------|
| **sag** | 5 | ElevenLabs 语音合成，高质量 AI 语音生成 |
| **openai-whisper-api** | 4 | OpenAI Whisper 语音识别，音频转文字 |
| **blogwatcher** | 6 | RSS 订阅监控，订阅/获取/搜索文章 |
| **nano-pdf** | 6 | PDF 文件操作，读取/提取/合并/拆分/搜索 |
| **memory** | 8 | 记忆管理，持久化存储用户偏好和重要信息 |

### 📊 统计数据

| 指标 | v10.0 | v10.1 | 变化 |
|------|-------|-------|------|
| Skills 总数 | 7 | 27 | +20 |
| 可用 Skills | 3 | 24 | +21 |
| Skill 工具数 | ~10 | ~80 | +70 |
| 内置工具数 | 40 | 40 | - |
| **总工具数** | ~50 | ~120 | **+70** |

### 🔧 技术改进

- 所有 Skills 使用统一的 YAML front matter 格式
- SKILL_TOOL_SCHEMAS 采用标准 JSON Schema 格式 (properties/required)
- 新增环境变量支持：
  - `GEMINI_API_KEY` - Gemini API 密钥
  - `ELEVENLABS_API_KEY` - ElevenLabs API 密钥
  - `OBSIDIAN_VAULT_PATH` - Obsidian vault 路径
  - `NOTION_API_KEY` - Notion API 密钥

### 📝 依赖说明

新增 Skills 的可选依赖：
- `pip install google-generativeai` - Gemini Skill
- `pip install elevenlabs` - ElevenLabs TTS
- `pip install openai` - OpenAI Whisper
- `pip install feedparser` - RSS 订阅
- `pip install pymupdf` - PDF 操作

---

## [v10.0] - 2026-03-30

### 多媒体理解 + TTS语音输出 + 日志分析Web UI

本次更新是 my_openclaw 的重大版本升级，新增三大核心能力：多媒体内容理解、语音合成输出、以及可视化的日志分析系统。

### ✨ 新功能

#### Step 75 - 多媒体理解 (Media Understanding)
- **图片分析工具** (`media_analyze_image`)
  - 支持 JPEG/PNG/GIF/WEBP 格式
  - 自动压缩超过 5MB 的大图
  - 通过 Vision LLM 分析图片内容并回答用户问题
  - 依赖: Pillow

- **视频分析工具** (`media_analyze_video`)
  - 使用 ffmpeg 提取均匀分布的关键帧
  - 可配置最大帧数 (默认 5 帧)
  - 通过 Vision LLM 分析视频内容
  - 依赖: ffmpeg (系统命令)

- **音频转录工具** (`media_transcribe_audio`)
  - 本地 CPU 运行，使用 faster-whisper 模型
  - 支持多语言 (zh/en/ja/ko 等)
  - 自动 int8 量化，降低内存占用
  - 依赖: faster-whisper

#### Step 76 - TTS 语音输出 (Text-to-Speech)
- **双引擎架构**
  - 主引擎: Edge TTS (Microsoft Azure 免费 TTS)
    - 支持中文/英文多音色 (晓晓、云希、Jenny、Guy 等)
    - 可调节语速和音量
  - 备用引擎: 系统 TTS (macOS say / Linux espeak-ng)
    - 离线可用，无需网络

- **工具函数**
  - `tts_speak`: 生成语音并自动播放
  - `tts_synthesize_file`: 生成语音保存到文件
  - 自动检测最佳可用引擎，优雅降级

#### Step 77 - 日志分析 Web UI
- **实时日志流**
  - WebSocket 实时推送新日志条目
  - 最多保留 500 条，自动滚动

- **统计看板**
  - 今日 Token 使用量
  - LLM 平均响应延迟
  - 工具调用成功率
  - ERROR 错误计数
  - 每 30 秒自动刷新

- **过滤与搜索**
  - 按模块过滤 (llm/tool/session/channel)
  - 按级别过滤 (DEBUG/INFO/WARNING/ERROR)
  - 按时间范围 (今天/1小时/24小时)
  - Session ID 精确匹配
  - 关键词全文搜索

- **交互功能**
  - 点击日志展开完整 JSON 详情
  - ERROR 级别红色高亮
  - Session 关联跳转
  - 实时/历史模式切换

### 📁 新增文件

```
tools/media/
├── __init__.py
├── image_tool.py       # 图片分析
tools/media/
├── video_tool.py       # 视频分析
tools/media/
├── audio_tool.py       # 音频转录
tools/tts/
├── __init__.py
├── edge_tts_engine.py  # Edge TTS 引擎
├── system_tts_engine.py # 系统 TTS 引擎
├── tts_tool.py         # TTS 工具封装
logging_/
├── reader.py           # 日志读取器
├── broadcaster.py      # WebSocket 广播器
api/
├── logs.py             # 日志 API 路由
web/src/pages/
├── LogsPage.tsx        # 日志分析页面
web/src/components/
├── LogStatsBar.tsx     # 统计看板
├── LogFilterBar.tsx    # 过滤栏
└── LogList.tsx         # 日志列表
```

### 🔧 修改文件
- `server.py` - 注册多媒体工具、TTS 工具、日志 API 路由和 WebSocket
- `logging_/manager.py` - 挂载 BroadcastHandler 实现实时广播
- `logging_/__init__.py` - 导出广播器和读取器
- `web/src/App.tsx` - 添加日志页面导航入口
- `requirements.txt` - 新增 pillow、faster-whisper、edge-tts 依赖

### 📝 依赖更新
```
+ pillow>=10.0.0
+ faster-whisper>=0.10.0
+ edge-tts>=6.0.0
```

---

## [v9.3] - 2026-03-30

### 流式输出 + Skill 分类管理 + 加载动画

本次更新启用流式输出、重构 Skill 分类展示、添加加载动画，并修复消息重复问题。

### ✨ 新功能

#### 流式输出（逐字显示）
- 后端 `_run_agent` 改用 `stream_turn()` 流式执行
- 逐 token 广播 `text_delta` 事件，前端实时追加显示
- 工具调用事件（`tool_start`/`tool_end`）实时通知

#### Skill 分类管理
- **系统 Skill**：完整 Skill（SKILL.md + tools.py），展示工具列表
- **用户模板**：仅有 SKILL.md 的 Skill，虚线边框灰色背景，提示"需补充 tools.py"
- 后端 `SkillLoader` 支持加载模板（`template_only` 标记）
- API 返回分类结构：`{"system_skills": [...], "user_templates": [...]}`

#### 加载动画
- "Agent 正在思考..." 添加旋转 spinner 动画
- 使用 CSS `@keyframes spin` 实现

### 🐛 Bug 修复

#### 消息重复
- **原因**：流式输出完成后又发送 `AGENT_REPLY` 事件
- **修复**：移除 `AGENT_REPLY`，只保留流式事件

#### Skill 列表字段不匹配
- **原因**：前端用 `tools`，后端返回 `allowed_tools`/`tool_count`
- **修复**：前端接口定义与后端对齐

### 📁 修改文件
- `gateway/gateway.py` — `_run_agent` 改用流式输出
- `skills/skill_loader.py` — 支持模板加载，分类返回
- `server.py` — `/skills` API 返回分类结构
- `web/src/views/ChatView.tsx` — 流式事件处理，加载动画
- `web/src/views/SkillsManager.tsx` — 分类展示，双列表

---

## [v9.2] - 2026-03-30

### 命令审批流程修复 + 对话流内嵌审批 UI

本次更新修复了 Shell 命令审批机制端到端不通的问题，并将审批交互从弹窗改为对话流内嵌卡片。

### 🐛 Bug 修复

#### 审批流程端到端修通
- **根因**：`gateway._run_agent` 用 partial 替换 `execute_command` handler，但实际注册的工具名是 `run_shell`，替换从未生效
- **修复**：改用 `tool_registry` 已有的 context 注入机制，`run_shell_handler` 新增 `context` 参数，从中提取 `gateway` 和 `session_id`
- **覆盖三条路径**：`_run_agent`（WebSocket）、`send_message`（HTTP）、`handle_channel_message`（渠道）均注入 `gateway` 到 context

#### curl/wget 从危险黑名单移至审批流程
- `curl` 和 `wget` 不再被 `DANGEROUS_PATTERNS` 直接拒绝
- 改为走审批流程：用户可选择"允许"或"拒绝"，而非一刀切禁止

### ✨ 改进

#### 审批 UI 改为对话流内嵌
- 删除遮罩弹窗（`approvalOverlay` + `approvalModal`），改为在消息列表中插入审批卡片
- 新增 `ApprovalCard` 组件：黄色卡片显示命令说明和代码块，底部"拒绝/允许执行"按钮
- 点击后按钮消失，卡片变为"已允许执行"或"已拒绝执行"状态
- 用户无需跳出当前界面，在对话中完成全部操作

#### 新增 SOUL.md
- Agent 行为准则文件，强制要求 Agent 主动调用工具执行命令，而非给文字说明

### 📁 修改文件
- `tools/shell_runner.py` — `run_shell_handler` 增加 context 参数；移除 curl/wget 危险模式
- `gateway/gateway.py` — 移除 partial 方案，三条路径均通过 set_context 注入 gateway
- `web/src/views/ChatView.tsx` — 新增 ApprovalCard 组件，删除弹窗 UI
- `web/src/App.tsx` — ChatMessage 类型同步增加 approval 角色
- `SOUL.md` — 新增 Agent 行为准则

---

## [v9.1] - 2026-03-29

### 修复钉钉渠道 + WebUI 发送快捷键优化

v9.1 修复了钉钉渠道无法使用的问题，并优化了输入体验。

---

### 🐛 Bug 修复

#### 钉钉渠道修复
| 问题 | 根因 | 修复 |
|------|------|------|
| WebUI 渠道配置详情不显示 | API 只读 config.json，未读 channels.yaml | 合并两个配置源返回 |
| 前端字段不匹配 | `app_key`/`agent_id` vs 实际的 `client_id`/`client_secret` | 修正字段定义 |
| 钉钉 Stream 崩溃 | `websockets==16.0` 与 `dingtalk-stream` 不兼容 | 降级到 `websockets<15` |
| session 保存错误 | `asyncio.to_thread` 在 uvloop 下 executor shutdown | 改为同步 mkdir |

#### 其他修复
| 问题 | 修复 |
|------|------|
| 输入法回车误发送 | Enter 改为换行，Ctrl/Cmd+Enter 发送 |

---

### 🔄 改进

| 改进项 | 描述 |
|------|------|
| 渠道配置 API | GET 合并 channels.yaml + config.json，POST 分离写入 |
| 错误排查文档 | 新增钉钉渠道修复记录 |

---

### 📁 修改文件

```
server.py                 # 渠道配置 API 合并 channels.yaml
web/src/views/ChannelSettings.tsx  # 钉钉字段修正 + 发送快捷键改为 Ctrl+Enter
core/session_store.py     # _ensure_dir 改为同步 mkdir
错误排查.md                # 新增钉钉渠道修复记录
requirements.txt 或环境    # 降级 websockets<15
```

---

## [v9.0] - 2026-03-29

### 🚀 重大更新：对话体验增强 + Skill 智能搜索安装 + 用量追踪

v9.0 聚焦于用户使用体验的全面提升，修复了多个 WebUI 核心交互问题，并新增 Skill 在线搜索安装能力。

---

### ✨ 新功能

#### Skill 在线搜索与安装
| 功能 | 描述 |
|------|------|
| `skill_search` 工具 | 在 GitHub 上搜索 openclaw-skill，返回名称、描述、Star 数、安装链接 |
| `skill_install` 工具 | 支持 GitHub zip URL / GitHub tree URL / 本地 zip / ClawHub slug 安装 |
| GitHub 子目录支持 | 自动解析 `github.com/owner/repo/tree/branch/path` 格式，精准提取子路径 Skill |
| 安装交互规范 | SOUL.md 规范：搜索 -> 展示结果 -> 用户确认 -> 安装，禁止自动降级创建 |

#### 会话体验增强
| 功能 | 描述 |
|------|------|
| 会话自动标题 | 首轮对话后自动调用 LLM 生成话题标题，替换 Session ID 显示 |
| 导航切换状态保持 | 切换导航后返回聊天页面，保留消息列表和"正在思考"状态 |
| WebSocket 重连同步 | 切换回聊天页面时自动加载历史消息，同步 Agent 运行中产生的内容 |

#### 用量统计
| 功能 | 描述 |
|------|------|
| Token 用量追踪 | TraceEvent 记录 prompt_tokens / completion_tokens / total_tokens |
| 用量 API 修复 | `/api/usage` 正确读取 trace.jsonl，按天聚合用量数据 |

---

### 🐛 Bug 修复

| 问题 | 根因 | 修复 |
|------|------|------|
| 导航切换后丢失"正在思考"状态 | ChatView 组件 unmount 后状态丢失 | 将消息和处理状态提升到 App.tsx 持久化 |
| 切换导航后出现重复"已连接"消息 | connected 事件被重复添加到消息列表 | connected 事件不写入持久化列表 |
| 用量统计无数据 | trace 文件路径不匹配 + 未启用 trace | 修正路径、config.json 启用 trace、补充 token 字段 |
| 会话标题显示 Session ID | WebSocket 路径未集成话题生成 | gateway.py 首轮对话后异步生成话题 |
| Session.from_dict 缺少字段 | `interrupt_requested` 等字段未恢复 | 补充 from_dict 字段恢复 |
| Skill 工具注册失败 | Schema 嵌套格式与注册函数扁平格式不匹配 | 统一为扁平格式 |
| Skill 搜索/下载失败 | httpx 继承系统代理导致 SSL 握手失败 | AsyncHTTPTransport(proxy=None) 绕过代理 |
| Skill 安装后找不到 | 仓库 zip 包含多个 Skill，安装器取错目录 | 新增 _find_skill_root() 递归查找 SKILL.md |
| 输入法回车误发送 | Enter 直接发送消息，切换英文时触发 | Enter 改为换行，Ctrl+Enter 发送 |

---

### 🔄 改进

| 改进项 | 描述 |
|------|------|
| 发送快捷键 | Enter 换行，Ctrl/Cmd+Enter 发送，避免输入法回车误发 |
| 下载超时 | `_download_zip` 超时从 30s 增加到 60s，适应大仓库 zip |
| 错误排查文档 | 新增 Skill 安装问题排查记录（4 个子问题 + 修复方案） |

---

### 📁 修改文件

```
core/
├── skill_installer.py    # 新增 search_skills()、_find_skill_root()、代理绕过、GitHub tree URL 解析
├── trace.py              # TraceEvent 新增 token 用量字段
├── topic.py              # 话题生成 LLM 调用修复
├── session.py            # from_dict 补充缺失字段
├── session_manager.py    # Session 恢复逻辑修复
tools/
├── skill_tools.py        # 新增 skill_search / skill_install 工具，扁平 Schema 格式
gateway/
├── gateway.py            # WebSocket 路径集成话题生成
server.py                 # 用量 API 修复、Skill 工具注册修复
config.json               # 启用 trace
web/src/
├── App.tsx               # 会话状态提升持久化
├── views/ChatView.tsx    # 状态恢复 + 发送快捷键改为 Ctrl+Enter
错误排查.md                # 新增 Skill 安装问题排查记录
```

---

## [v8.0] - 2026-03-29

### 🚀 重大更新：Web UI 丰富化 + CLI 命令体系 + 分发体系

my_openclaw v8.0 是一个里程碑版本，完成了从"命令行工具"到"完整 Web 应用"的转变，同时建立了完善的分发体系。

---

### ✨ Upgrade 43：Web UI 丰富化

#### 43A：P0 核心视图
| 组件 | 功能 |
|------|------|
| OverviewDashboard | 系统概览仪表盘（状态、会话数、Skill 数、运行时长） |
| SessionsList | 会话历史列表（话题、消息数、最后活跃时间） |
| ChatView | 实时聊天界面（WebSocket + 工具调用可视化） |

#### 43B：管理视图
| 组件 | 功能 |
|------|------|
| SkillsManager | Skill 列表展示（名称、描述、工具数量） |
| CronManager | 定时任务管理（CRUD + 启停控制） |

#### 43C：统计视图
| 组件 | 功能 |
|------|------|
| UsageChart | Token 用量趋势图（按天统计，支持 7/14/30 天范围） |
| 侧边栏导航 | 整合 7 个视图入口，支持新建对话快捷按钮 |

#### 43D：配置视图
| 组件 | 功能 |
|------|------|
| LLMSettings | LLM 模型管理（列表、切换主模型、测试连通性） |
| ChannelSettings | 渠道配置管理（钉钉/Telegram 参数编辑） |

---

### ✨ Upgrade 44：CLI 命令体系

| 命令 | 功能 |
|------|------|
| `python cli.py` | 默认启动 Gateway |
| `python cli.py --version` | 显示版本号 |
| `python cli.py gateway start` | 启动 Gateway（前台运行） |
| `python cli.py gateway stop` | 停止 Gateway |
| `python cli.py gateway restart` | 重启 Gateway |
| `python cli.py gateway status` | 查询 Gateway 状态 |
| `python cli.py doctor` | 系统健康检查（配置/依赖/API Key/端口） |
| `python cli.py skills list` | 列出已安装 Skill |
| `python cli.py skills install <source>` | 安装 Skill |
| `python cli.py memory search <query>` | 搜索记忆 |
| `python cli.py dashboard` | 打开 Web UI |

---

### ✨ Upgrade 45：分发体系

#### 45A：安装脚本
| 文件 | 功能 |
|------|------|
| `install.sh` | 一键安装脚本（Python 版本检测、虚拟环境、依赖安装） |
| `pyproject.toml` | 标准依赖声明（核心依赖 + 可选依赖组） |
| `requirements.txt` | pip 直接安装格式 |

#### 45B：配置向导 + Docker
| 文件 | 功能 |
|------|------|
| `core/setup_checker.py` | 初始化配置检查器 |
| `web/src/views/SetupWizard.tsx` | Web UI 安装向导（首次使用引导） |
| `Dockerfile` | 容器镜像构建（Python 3.11-slim + 健康检查） |
| `docker-compose.yml` | Docker Compose 编排（端口映射 + Volume 持久化） |
| `.dockerignore` | Docker 构建排除规则 |

---

### 🐛 Bug 修复

| 问题 | 修复方案 |
|------|----------|
| CSP 安全头阻止 React 渲染 | 添加 `'unsafe-inline'` 支持内联样式 |
| 侧边栏导航不显示 | 重新构建前端，更新构建产物 |
| SessionManager 实例化错误 | 实现全局单例模式（`get_session_manager()`） |
| 新建对话按钮缺失 | 添加侧边栏和会话列表的"新建对话"入口 |
| 历史会话无消息 | 添加 `/api/sessions/{id}/history` 接口，ChatView 启动时加载历史 |
| AI 自称 "Qoder" | System Prompt 注入身份配置（`identity.name`） |
| 回复前缀 "[Zillent]" 显示异常 | 为 WebSocket 渠道配置空前缀 |

---

### 📁 新增文件

```
core/
├── doctor.py           # 健康检查模块
├── setup_checker.py    # 配置状态检查
web/src/views/
├── SetupWizard.tsx     # 安装向导
├── OverviewDashboard.tsx
├── SessionsList.tsx
├── ChatView.tsx
├── SkillsManager.tsx
├── CronManager.tsx
├── UsageChart.tsx
├── LLMSettings.tsx
└── ChannelSettings.tsx
install.sh              # 一键安装
Dockerfile              # Docker 镜像
docker-compose.yml      # Docker Compose
pyproject.toml          # 标准依赖声明
```

---

### 🔄 架构改进

- **前后端合并**：移除旧的 `static/` 目录，统一使用 React 前端
- **API 规范化**：所有 REST API 以 `/api/` 为前缀
- **配置体系**：支持 `config.json` + `.env` 双轨配置
- **身份系统**：Agent 名称、回复前缀可配置

---

## [v7.0] - 2026-03-29

### 🎉 正式版发布

my_openclaw v7.0 是一个重要的里程碑版本，整合了 42 个 Upgrade，打造了一个功能完整、架构清晰的 AI Agent 开发框架。

---

### ✨ 核心特性

#### 🔧 工具系统
| 工具名 | 功能 | Upgrade |
|--------|------|---------|
| execute_command | 执行 Shell 命令（白名单安全机制） | Step 05 |
| read_file / write_file | 文件读写（路径安全边界） | Step 04 |
| edit | 精准字符串替换编辑 | Upgrade 17 |
| apply_patch | 原子性批量文件操作 | Upgrade 24 |
| memory_write / memory_search | 长期记忆管理 | Upgrade 12 |
| web_search | DuckDuckGo 网络搜索 | Upgrade 17 |
| web_fetch | 网页内容获取（SSRF 防护） | Upgrade 17 |
| send_card | 钉钉交互卡片 | Upgrade 16 |
| spawn_agent / spawn_agents_parallel | 子代理任务分发 | Upgrade 21 |
| set_thinking_level | LLM 推理深度控制 | Upgrade 22 |
| set_fast_mode | 快速响应模式 | Upgrade 32 |
| get_trace_summary | 诊断追踪记录 | Upgrade 31 |
| acp_send / acp_abort | 跨进程通信 | Upgrade 29 |
| session_status / sessions_list / sessions_history | 会话状态查询 | Upgrade 39 |
| message (send/reply/broadcast/reaction) | 主动发消息 | Upgrade 40 |
| agents_list | 查询可用 Agent | Upgrade 41 |
| skill_install | Skill 智能安装 | Upgrade 42 |

#### 📦 渠道适配
| 渠道 | 功能 |
|------|------|
| WebSocket | Web UI 实时通信 |
| 钉钉 | 企业通讯机器人 |
| Telegram | 即时通讯（含 Typing 状态） |
| CLI | 命令行交互 |

#### 🧠 LLM 能力
- **多 Provider 支持**：OpenAI / Anthropic / MiniMax / DeepSeek / SiliconFlow
- **Fallback 机制**：主模型失败自动切换备用模型
- **Thinking 控制**：支持 5 级推理深度（off/low/medium/high/xhigh）
- **流式输出**：逐 token 实时推送
- **Token 预算管理**：Bootstrap Budget 限制启动阶段消耗

#### 💾 会话管理
- **Session 持久化**：Write-Through 写盘，崩溃恢复
- **话题标题**：首轮对话自动生成话题
- **Compaction**：对话历史压缩，节省 token
- **Context Engine**：Legacy / Smart 双引擎

#### 🔄 消息处理
- **消息去重**：20 分钟 TTL，防止重复处理
- **消息防抖**：300ms 窗口，合并连续消息
- **Typing 状态**：处理期间显示"正在输入"
- **NO_REPLY 静默**：LLM 可选择不回复

#### 🛡️ 安全机制
- **命令白名单**：只允许执行安全命令
- **路径边界检查**：防止路径遍历攻击
- **Skill 安全审查**：安装前检查危险命令
- **敏感信息脱敏**：API Key / Token 自动替换为 [REDACTED]

#### 🔌 扩展系统
- **Skill 插件**：支持 YAML + Python 工具扩展
- **Hooks 事件体系**：MESSAGE_RECEIVED / COMMAND_SLASH 等事件钩子
- **定时任务**：Cron 表达式定时执行
- **ACP 协议**：跨进程通信，外部程序调用 Agent

---

### 📋 Upgrade 完整列表

#### 基础架构 (Upgrade 01-10)
- **Upgrade 01**：异步改造，工具并发执行
- **Upgrade 02**：Function Calling 原生支持
- **Upgrade 03**：Session 持久化与恢复
- **Upgrade 04**：相关性记忆注入
- **Upgrade 05**：Bearer Token 认证
- **Upgrade 06**：新协议帧 + 审批等待机制
- **Upgrade 07**：Skill 系统完善
- **Upgrade 08**：Channel 渠道完善
- **Upgrade 09**：静态文件服务
- **Upgrade 10**：Compaction 对话压缩

#### 功能增强 (Upgrade 11-20)
- **Upgrade 11**：记忆分类与摘要
- **Upgrade 12**：长期记忆写入工具
- **Upgrade 13**：MEMORY.md 动态摘要
- **Upgrade 14**：记忆召回规则
- **Upgrade 15**：钉钉渠道适配
- **Upgrade 16**：send_card 交互卡片
- **Upgrade 17**：web_search / web_fetch / edit 工具
- **Upgrade 18**：工具并发限流
- **Upgrade 19**：钉钉消息类型自动检测
- **Upgrade 20**：Cron 定时任务系统

#### 高级特性 (Upgrade 21-30)
- **Upgrade 21**：子代理 spawn_agent / spawn_agents_parallel
- **Upgrade 22**：Thinking 推理深度控制
- **Upgrade 23**：消息队列系统
- **Upgrade 24**：apply_patch 批量文件操作
- **Upgrade 25**：Hooks 事件体系
- **Upgrade 26**：Bootstrap Budget 预算管理
- **Upgrade 27**：/btw 旁路问答
- **Upgrade 28**：Context Engine 插件化
- **Upgrade 29**：ACP 跨进程协议
- **Upgrade 30**：身份系统（Ack Reaction / Response Prefix）

#### 稳定性增强 (Upgrade 31-42)
- **Upgrade 31**：诊断追踪 trace.jsonl
- **Upgrade 32**：Fast Mode 快速响应
- **Upgrade 33**：Heartbeat 心跳任务
- **Upgrade 34**：入站消息去重
- **Upgrade 35**：入站消息防抖
- **Upgrade 36**：NO_REPLY 静默 Token
- **Upgrade 37**：Typing 状态指示
- **Upgrade 38**：会话自动话题标题
- **Upgrade 39**：session 工具三件套
- **Upgrade 40**：message 主动发消息工具
- **Upgrade 41**：agents_list 工具 + AgentRegistry
- **Upgrade 42**：Skill 智能安装系统

---

### 📁 项目结构

```
my_openclaw/
├── agent.py              # Agent 核心执行循环
├── server.py             # FastAPI 服务入口
├── main.py               # CLI 模式入口
├── cli.py                # 命令行工具
├── config.json           # 全局配置
├── types_.py             # 数据结构定义
├── core/                 # 核心模块
│   ├── llm_client.py     # LLM 客户端
│   ├── session.py        # Session 数据类
│   ├── session_manager.py # 会话管理
│   ├── tool_registry.py  # 工具注册表
│   ├── agent_registry.py # Agent 注册中心
│   ├── skill_installer.py # Skill 安装器
│   ├── typing_indicator.py # Typing 状态管理
│   ├── heartbeat.py      # 心跳任务
│   ├── debounce.py       # 消息防抖
│   ├── dedup.py          # 消息去重
│   └── ...
├── gateway/              # Gateway 消息路由
│   └── gateway.py
├── channels/             # 渠道适配器
│   ├── base.py
│   ├── dingtalk.py
│   ├── telegram.py
│   └── types.py
├── tools/                # 工具实现
│   ├── shell_runner.py
│   ├── memory.py
│   ├── spawn_tools.py
│   ├── session_tools.py
│   ├── message_tools.py
│   └── ...
├── skills/               # Skill 加载器
│   ├── skill_loader.py
│   └── [skill_name]/     # 各 Skill 目录
├── memory/               # 记忆文件
│   ├── MEMORY.md
│   ├── SOUL.md
│   └── IDENTITY.md
└── static/               # Web UI 静态文件
```

---

### 🚀 快速开始

```bash
# 安装依赖
pip install -r requirements.txt

# 配置 API Key
export MINIMAX_API_KEY=your_key

# 启动服务
python server.py

# CLI 模式
python main.py

# Skill 管理
python cli.py skills list
python cli.py skills install <slug>
```

---

### 📝 配置示例

```json
{
  "llm": {
    "primary": {
      "provider": "openai",
      "model": "MiniMax-M2.7",
      "api_key_env": "MINIMAX_API_KEY",
      "base_url": "https://api.minimaxi.com/v1"
    },
    "fallbacks": [...]
  },
  "thinking": { "enabled": true, "level": "medium" },
  "debounce": { "window_ms": 300 },
  "typing": { "enabled": true, "keepalive_seconds": 4 },
  "topic": { "enabled": true },
  "skills_dirs": ["skills", "~/.my_openclaw/skills"]
}
```

---

### 🙏 致谢

感谢所有为 my_openclaw 项目做出贡献的开发者！

---

## [v6.0] - 2026-03-25

### ✨ 初始版本

基础 Agent 框架，支持 HTTP 接口和简单对话能力。

---
