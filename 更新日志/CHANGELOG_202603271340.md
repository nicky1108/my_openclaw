# 更新日志 (Changelog)

所有项目的显著变更都将记录在此文件中。

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [1.0.0] - 2026-03-27

### 新增

#### 核心功能
- **Agent 核心执行循环** - 实现「思考 → 调用工具 → 再思考」循环，支持最多 10 轮工具调用
- **会话管理系统** - Session + SessionManager，支持多会话、超时清理
- **长期记忆** - memory_write/memory_search 工具，支持分类存储和关键词检索

#### 工具系统
- **内置工具集**
  - `echo` - 回显测试工具
  - `read_file` - 文件读取（受 base_dir 限制）
  - `write_file` - 文件写入（受 base_dir 限制）
  - `run_shell` - Shell 命令执行（白名单限制）
  - `memory_write` - 长期记忆写入
  - `memory_search` - 长期记忆搜索

#### 服务层
- **HTTP API** - FastAPI 提供 RESTful 接口
  - `POST /chat` - 核心对话接口
  - `GET /health` - 健康检查
  - `GET /sessions` - 会话列表
  - `DELETE /sessions/{id}` - 删除会话
- **WebSocket 实时通信** - `/ws/{session_id}` 支持实时双向通信
- **静态文件服务** - Web UI 页面托管

#### Skill 插件系统
- **动态加载** - 自动扫描 skills/ 目录加载合法 Skill
- **热加载** - 支持运行时加载新增 Skill
- **示例 Skill**
  - `hello` - 打招呼工具
  - `weather` - 天气查询工具

#### 渠道系统 (Step 16)
- **配置驱动架构** - channels.yaml 配置，无需改代码增删渠道
- **注册中心模式** - ChannelRegistry 统一管理渠道类型
- **钉钉 Stream 模式** - DingTalkAdapter 实现 WebSocket 长连接
  - 支持消息收发
  - 自动过滤思考标签（∝...∏、<think> 等）

#### 基础设施
- **循环检测** - 防止工具调用死循环
- **文件安全** - base_dir 限制防止越权访问
- **环境变量管理** - .env 文件存储敏感配置

### 技术栈

- Python 3.13
- FastAPI + Uvicorn
- WebSocket (websockets)
- OpenAI SDK (兼容 MiniMax API)
- dingtalk-stream (钉钉官方 SDK)
- PyYAML (配置解析)

### 项目结构

```
my_openclaw/
├── agent.py              # Agent 核心
├── server.py             # HTTP/WebSocket 服务
├── main.py               # 命令行入口
├── channels.yaml         # 渠道配置
├── channels/             # 渠道适配器
│   ├── config.py         # 配置标准 + 注册中心
│   ├── dingtalk.py       # 钉钉适配器
│   ├── terminal.py       # 终端适配器
│   └── ...
├── core/                 # 核心模块
│   ├── session_manager.py
│   ├── tool_registry.py
│   ├── llm_client.py
│   └── ...
├── gateway/              # 消息路由层
├── skills/               # Skill 插件目录
├── tools/                # 内置工具
├── static/               # Web UI
├── bakcode/              # 历史备份代码
└── 更新日志/             # 本目录
```

### 开发历程

| 步骤 | 日期 | 主要内容 |
|------|------|----------|
| Step 01 | 2026-03 | 项目初始化，基础架构 |
| Step 02 | 2026-03 | 工具注册表 |
| Step 03 | 2026-03 | LLM 客户端 |
| Step 04 | 2026-03 | 工具调用解析 |
| Step 05 | 2026-03 | Agent 执行循环 |
| Step 06 | 2026-03 | 文件工具安全边界 |
| Step 07 | 2026-03 | 循环检测 |
| Step 08 | 2026-03 | 长期记忆系统 |
| Step 09 | 2026-03 | 会话管理 |
| Step 10 | 2026-03 | Agent 重构 |
| Step 11 | 2026-03 | HTTP Server |
| Step 12 | 2026-03 | WebSocket + Gateway |
| Step 13 | 2026-03 | Web UI |
| Step 14 | 2026-03 | Skill 插件系统 |
| Step 15 | 2026-03 | Terminal 渠道 |
| Step 16 | 2026-03-27 | 钉钉渠道 + 配置标准 + V1.0 发布 |

### 已知问题

- 思考标签过滤已优化（MiniMax-M2.7 的 ∝...∏ 标签）

### 后续规划

- [ ] 更多渠道适配（Telegram、微信公众号等）
- [ ] 权限管理系统
- [ ] 对话历史持久化
- [ ] 多模态支持（图片、语音）

---

## 版本说明

- **MAJOR** - 不兼容的 API 修改
- **MINOR** - 向下兼容的功能新增
- **PATCH** - 向下兼容的问题修复

[Unreleased]: http://43.134.239.198:8080/allen/my_openclaw/compare/V1.0...HEAD
[1.0.0]: http://43.134.239.198:8080/allen/my_openclaw/releases/tag/V1.0
