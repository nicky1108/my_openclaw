---
name: skill-creator
description: "创建新的 OpenClaw Skill。Use when: 需要创建新的 Skill、验证 Skill 结构、获取 Skill 模板时使用。NOT for: 操作已存在的 Skill 内容。"
---

# Skill Creator Skill

帮助用户创建新的 OpenClaw Skill。

## 功能

- 根据描述自动生成 Skill 框架
- 创建 SKILL.md 描述文件
- 创建 tools.py 工具实现
- 验证 Skill 结构

## 工具列表

| 工具 | 功能 |
|------|------|
| `skill_create` | 创建新 Skill |
| `skill_validate` | 验证 Skill 结构 |
| `skill_list` | 列出所有 Skills |
| `skill_template` | 获取 Skill 模板 |

## 使用示例

```
用户：帮我创建一个翻译 Skill
Agent：调用 skill_create(name="translate", description="多语言翻译工具")

用户：验证我的 Skill 是否正确
Agent：调用 skill_validate(skill_name="my-skill")

用户：给我一个 Skill 模板
Agent：调用 skill_template()
```

## Skill 结构

```
skills/my-skill/
├── SKILL.md      # 描述文件
└── tools.py      # 工具实现（包含 SKILL_HANDLERS 和 SKILL_TOOL_SCHEMAS）
```
