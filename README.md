# My OpenClaw

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-green.svg)](https://fastapi.tiangolo.com/)

> 从零构建 AI Agent：一个完整的教学导向开源项目

My OpenClaw 是一个功能完整的 AI Agent 系统，完整记录了从零开始构建一个类似 [OpenClaw](https://github.com/claw-ai/openclaw) 的 Agent 平台的全过程。

## ✨ 核心特性

- 🤖 **Agent 核心** - 支持多轮工具调用、流式输出、循环检测
- 🔧 **插件化 Skill 系统** - 动态加载、热更新、斜杠命令直达
- 🌐 **多渠道接入** - Web UI、钉钉机器人、终端三端统一
- 🛡️ **安全机制** - CSP 安全头、路径检查、命令白名单
- ⚡ **异步高性能** - 并发工具调用、WebSocket 实时通信
- 📚 **完整教程** - Step by Step 的演进过程，适合学习参考

## 🚀 快速开始

### 1. 克隆仓库

```bash
git clone https://github.com/wanghaixu1009/my_openclaw.git
cd my_openclaw
```

### 2. 选择版本

```bash
# V1.0 - 基础架构版本（16个 Step）
git checkout V1.0

# V2.0 - 工程化版本（9个 Upgrade，推荐）
git checkout V2.0  # 或保持在 main
```

### 3. 安装依赖

```bash
# 创建虚拟环境（推荐）
python3 -m venv .venv
source .venv/bin/activate  # Linux/macOS
# .venv\Scripts\activate  # Windows

# 安装依赖
pip install -r requirements.txt
```

### 4. 配置环境变量

```bash
# 复制示例配置
cp .env.example .env

# 编辑 .env，填入你的 API Key
# OPENAI_API_KEY=your-api-key-here
# OPENAI_BASE_URL=https://api.minimaxi.com/v1  # 或其他兼容 API
# OPENAI_MODEL=MiniMax-M2.7  # 或其他模型
```

### 5. 启动服务

```bash
python main.py
```

服务启动后：
- Web UI: http://localhost:8765
- API 文档: http://localhost:8765/docs

## 📚 学习路线

### 第一阶段：基础架构 (V1.0)

从 Step 01 到 Step 16，逐步构建 Agent 系统的核心组件：

| Step | 内容 | 关键概念 |
|------|------|---------|
| 01-05 | 项目初始化、工具注册、LLM 客户端 | Agent 基础架构 |
| 06-10 | 文件安全、循环检测、长期记忆 | 安全与可靠性 |
| 11-13 | HTTP API、WebSocket、Web UI | 服务层与前端 |
| 14-16 | Skill 系统、多渠道架构 | 扩展性与集成 |

**切换 V1.0 查看代码：**
```bash
git checkout V1.0
```

### 第二阶段：工程化升级 (V2.0)

从 Upgrade 01 到 Upgrade 09，将玩具项目升级为生产就绪的系统：

| Upgrade | 主题 | 改进点 |
|---------|------|--------|
| 01 | 异步化改造 | asyncio 子进程、并发执行 |
| 02 | 流式通信 | Function Calling、实时流式输出 |
| 03 | Session 持久化 | 磁盘存储、启动恢复 |
| 04-05 | Web UI + 安全 | 实时通信、CORS、Token 认证 |
| 06 | RPC 协议 | req/res/event 帧格式 |
| 07 | Skill 热加载 | 文件监听、斜杠命令 |
| 08 | 多渠道架构 | Adapter 自动注册、配置热重载 |
| 09 | Web UI 工程化 | CSS/JS 拆分、CSP、路径安全 |

**查看升级详情：**
```bash
git log --oneline V1.0..V2.0
cat 更新日志/CHANGELOG_V2.0.md
```

## 🛠 技术栈

### 后端
- **Python 3.13+** - 主语言
- **FastAPI** - Web 框架
- **Uvicorn** - ASGI 服务器
- **WebSocket** - 实时通信
- **OpenAI SDK** - LLM API 调用

### 前端
- **原生 HTML/CSS/JS** - 无构建工具
- **WebSocket API** - 实时双向通信

### 第三方服务
- **MiniMax / OpenAI** - 大语言模型
- **钉钉开放平台** - 钉钉机器人接入

## 📖 文档索引

| 文档 | 说明 |
|------|------|
| [安装部署指南](./docs/INSTALL.md) | 详细安装步骤、环境配置 |
| [架构设计文档](./docs/ARCHITECTURE.md) | 系统架构、模块设计、数据流 |
| [API 接口文档](./docs/API.md) | HTTP API 和 WebSocket 协议 |
| [更新日志](./更新日志/CHANGELOG_V2.0.md) | V2.0 详细变更记录 |
| [错误排查](./错误排查.md) | 常见问题及解决方案 |
| [GitHub 上传检查清单](./GITHUB_CHECKLIST.md) | 上传前的敏感信息检查 |

## 🏗 项目结构

```
my_openclaw/
├── agent.py              # Agent 核心（执行循环）
├── server.py             # FastAPI 服务入口
├── main.py               # 命令行启动入口
├── types_.py             # 统一数据结构
├── config.json           # 全局配置（白名单等）
├── channels.yaml         # 渠道配置（钉钉等）
├── .env.example          # 环境变量示例
├── channels/             # 渠道适配器
│   ├── dingtalk.py       # 钉钉机器人
│   ├── terminal.py       # 终端渠道
│   └── config.py         # 配置管理 + 热重载
├── core/                 # 核心模块
│   ├── llm_client.py     # LLM API 客户端
│   ├── tool_registry.py  # 工具注册表
│   ├── session_manager.py # 会话管理
│   └── ...
├── gateway/              # 消息路由层
│   ├── gateway.py        # WebSocket 网关
│   └── protocol.py       # RPC 帧协议
├── skills/               # Skill 插件系统
│   ├── skill_loader.py   # 动态加载器
│   ├── hello/            # 示例 Skill
│   └── weather/          # 天气查询 Skill
├── tools/                # 内置工具
│   ├── shell_runner.py   # Shell 命令执行
│   ├── file_reader.py    # 文件读取
│   └── ...
├── static/               # Web UI
│   ├── index.html        # HTML 骨架
│   ├── style.css         # 样式表
│   └── app.js            # 前端逻辑
└── docs/                 # 文档目录
    ├── INSTALL.md
    ├── ARCHITECTURE.md
    └── API.md
```

## 🎯 适用场景

- **学习参考** - 了解 AI Agent 系统的完整构建过程
- **项目模板** - 基于此快速搭建自己的 Agent 平台
- **功能扩展** - 添加新的渠道、工具、Skill

## 🤝 贡献指南

欢迎提交 Issue 和 PR！

- 🐛 发现 Bug？请提交 Issue 并描述复现步骤
- 💡 有新想法？欢迎开 Issue 讨论
- 🔧 想贡献代码？请阅读 [GitHub 上传检查清单](./GITHUB_CHECKLIST.md)

## 📝 License

[MIT License](./LICENSE) © 2026 Allen Haixu

---

**注意：** 本项目仅供学习参考，生产环境使用请自行评估安全性。
