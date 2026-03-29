# 更新日志 (Changelog)

所有重要的变更都将记录在此文件中。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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
