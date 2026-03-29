# 更新日志 (Changelog)

所有重要的变更都将记录在此文件中。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

---

## [v6.0] - 2026-03-29

### ✨ 新特性 (Features)

#### Agent 身份系统（Upgrade 30）
实现了完整的 4 层优先级身份配置系统，让 Agent 可以根据不同渠道、不同用户展现不同的身份特征。

##### 核心功能
- **Ack Reaction 表态**：收到消息时自动发送 emoji 表态（👀/✅/🔥 等），提升交互体验
- **Response Prefix 前缀**：回复时自动添加身份前缀（[Zillent]/[Alice] 等），明确回复来源
- **4 层优先级配置**：
  1. 账号级（最高）：`channels.<channel>.accounts.<user_id>`
  2. 渠道级：`channels.<channel>`
  3. 全局级：`messages`
  4. 兜底层：`identity.emoji`

##### 配置示例
```json
{
  "identity": {
    "name": "Zillent",
    "emoji": "🤖"
  },
  "messages": {
    "ack_reaction": "👀",
    "response_prefix": "auto"
  },
  "channels": {
    "dingtalk": {
      "ack_reaction": "✅",
      "response_prefix": "[DT]",
      "accounts": {
        "alice": {
          "ack_reaction": "🔥",
          "response_prefix": "[Alice]"
        }
      }
    }
  }
}
```

##### 使用说明
- `"auto"` 魔法值会自动展开为 `[identity.name]`（如 `[Zillent]`）
- 空字符串 `""` 表示不加前缀
- 未配置时自动降级到下一层级
- 钉钉渠道：收到消息立即表态 👀，回复前加前缀 `[Zillent]`
- Web UI：默认不加前缀（可按需在 config.json 中配置）

##### 核心文件变更
- **新增**：`core/identity.py` - 身份解析核心逻辑
- **修改**：`channels/dingtalk.py` - 添加表态和前缀处理
- **修改**：`gateway/gateway.py` - WebSocket 回复支持前缀
- **修改**：`config.json` - 新增身份配置字段

##### 测试验证
- 优先级解析测试：20/20 通过 ✅
- 账号级配置可覆盖全局 ✅
- `"auto"` 魔法值正确展开 ✅
- 空前缀配置生效 ✅

---

## [v5.4] - 2026-03-28

### ✨ 新特性

- **ACP 协议支持**：实现跨进程通信协议，支持外部程序调用 Agent
- **Bootstrap 预算管理**：限制启动阶段的 token 消耗，防止失控
- **技能热加载**：支持运行时动态加载/卸载技能
- **旁路问答 (/btw)**：支持在主任务进行中提出侧问题，不干扰主流程

### 🔧 修复

- 修复了部分工具调用时的上下文丢失问题
- 优化了 Session 管理器的性能

---

## [v5.3] - 2026-03-27

### ✨ 新特性

- **消息队列系统**：支持消息排队、中断、跟进、收集等策略
- **钩子系统 (Hooks)**：支持 MESSAGE_RECEIVED、COMMAND_SLASH 等事件钩子
- **定时任务调度器**：支持 cron 表达式定时执行任务

### 🔧 修复

- 修复了 WebSocket 连接断开时的资源泄露问题
- 优化了工具注册表的加载速度

---

## [v5.2] - 2026-03-26

### ✨ 新特性

- **上下文引擎重构**：引入 Smart Context Engine，支持语义检索
- **记忆系统增强**：支持相关性记忆注入和自动 flush
- **Compaction 压缩**：自动压缩对话历史，节省 token

### 🔧 修复

- 修复了长对话时的 token 超限问题
- 优化了 SQLite 数据库查询性能

---

## [v5.1] - 2026-03-25

### ✨ 新特性

- **多渠道支持**：支持钉钉、终端等多种渠道接入
- **渠道专属 System Prompt**：不同渠道可注入不同的上下文提示
- **渠道会话隔离**：保证不同渠道的对话历史相互独立

### 🔧 修复

- 修复了 Session 持久化时的时间戳精度问题
- 优化了工具调用的日志输出格式

---

## [v5.0] - 2026-03-24

### ✨ 新特性

- **工具系统重构**：引入 ToolRegistry，支持动态注册工具
- **流式输出支持**：WebSocket 支持逐 token 实时推送
- **审批机制**：敏感命令执行前需要用户确认

### 🔧 修复

- 修复了工具调用结果未正确记录的问题
- 优化了 LLM Client 的重试逻辑

---

## [v4.0] - 2026-03-23

### ✨ 新特性

- **Session 管理器**：支持对话历史持久化和恢复
- **新协议帧**：引入 ReqFrame/ResFrame/EventFrame 协议
- **Web UI 重做**：全新前端界面，支持实时推送

### 🔧 修复

- 修复了多用户并发时的状态冲突问题
- 优化了内存占用和响应速度

---

## [v3.0] - 2026-03-22

### ✨ 新特性

- **Gateway 架构**：引入消息路由层，统一处理各种输入源
- **WebSocket 支持**：实现实时双向通信
- **认证机制**：支持 Bearer Token 认证

### 🔧 修复

- 修复了 HTTP 接口的 CORS 问题
- 优化了错误处理和日志输出

---

## [v2.0] - 2026-03-21

### ✨ 新特性

- **工具调用系统**：支持 execute_command 等内置工具
- **Function Calling**：基于 LLM 的工具调用能力
- **Prompt Builder**：动态构建系统提示词

### 🔧 修复

- 修复了 LLM 输出解析的稳定性问题
- 优化了工具执行的安全性检查

---

## [v1.0] - 2026-03-20

### ✨ 初始版本

- 基础 Agent 框架
- HTTP 接口支持
- 简单的对话能力
- 基础的工具执行能力

---

## 贡献者

感谢所有为项目做出贡献的开发者！
