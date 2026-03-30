---
name: healthcheck
description: "系统健康检查。Use when: 需要检查系统状态、内存、磁盘、服务健康度时使用。NOT for: 性能调优、深度诊断。"
---

# Healthcheck Skill

系统健康检查工具，快速诊断系统状态。

## 功能

- 检查 CPU、内存、磁盘使用率
- 检查关键服务状态
- 检查网络连通性
- 生成健康报告

## 工具列表

| 工具 | 功能 |
|------|------|
| `health_check` | 执行全面健康检查 |
| `system_status` | 获取系统资源状态 |
| `service_status` | 检查服务运行状态 |

## 使用示例

```
用户：检查系统健康状态
Agent：调用 health_check()

用户：看看内存用了多少
Agent：调用 system_status()
```
