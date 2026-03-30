---
name: onepassword
description: "1Password 密码库访问。Use when: 需要查找密码、获取 OTP 验证码、查看保管库时使用。NOT for: 添加/修改密码项（安全考虑暂不支持）。"
---

# 1Password Skill

访问 1Password 密码库，查找密码、安全笔记等。

## 功能

- 搜索项目：查找密码、安全笔记
- 获取密码：获取账户密码
- 获取 OTP：获取一次性密码
- 列出保管库：查看所有保管库

## 前置要求

1. 安装 1Password CLI: https://developer.1password.com/docs/cli/
   ```bash
   # macOS
   brew install --cask 1password-cli

   # 验证安装
   op --version
   ```

2. 登录 1Password:
   ```bash
   op signin
   ```

3. 启用 CLI 集成（在 1Password 应用中）

## 工具列表

| 工具 | 功能 |
|------|------|
| `op_item_get` | 获取项目详情 |
| `op_item_list` | 列出项目 |
| `op_password_get` | 获取密码 |
| `op_otp_get` | 获取一次性密码 |
| `op_vault_list` | 列出保管库 |

## 使用示例

```
用户：帮我查一下 GitHub 的密码
Agent：调用 op_item_get(title="GitHub")

用户：给我 GitHub 的 OTP 验证码
Agent：调用 op_otp_get(title="GitHub")

用户：列出所有密码项
Agent：调用 op_item_list()
```

## 安全说明

- 所有操作需要先通过 `op signin` 认证
- 会话有效期约 10 分钟，过期需重新登录
- 不会记录或存储密码明文
