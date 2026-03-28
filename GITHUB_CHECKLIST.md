# GitHub 上传检查清单

## 本地开发 vs GitHub 上传

### 本地开发（当前状态）
- ✅ `.env` - 包含真实的 MiniMax API Key
- ✅ `channels.yaml` - 包含真实的钉钉机器人凭证
- ✅ 可以直接运行测试

### 上传 GitHub 前必须执行

#### 1. 清除敏感文件
```bash
# 删除真实配置文件
rm .env
rm channels.yaml

# 使用占位符版本
cp .env.example .env
cp channels.yaml.example channels.yaml
```

#### 2. 检查残留
```bash
# 搜索可能的 API Key 残留
grep -rn "sk-" . --include="*.py" --include="*.yaml" --include="*.json" 2>/dev/null
grep -rn "client_secret" . --include="*.py" --include="*.yaml" 2>/dev/null

# 检查 git 历史
git log --all -p | grep -E "sk-[a-zA-Z0-9]{20,}" | head -5
```

#### 3. 重建干净提交（如历史中有敏感信息）
```bash
# 备份当前工作目录
cp -a /Users/allen/Documents/my_openclaw /tmp/my_openclaw_backup

# 导出干净文件
mkdir -p /tmp/v1_clean /tmp/v2_clean
git archive V1.0 | tar -x -C /tmp/v1_clean
git archive V2.0 | tar -x -C /tmp/v2_clean

# 清除敏感信息后重建 git
rm -rf .git
git init
git remote add origin <github-url>

# 提交 V1.0（干净版本）
# ... 复制 /tmp/v1_clean 文件，替换敏感信息 ...
git add -A
git commit -m "V1.0: 初始版本"
git tag V1.0

# 提交 V2.0（干净版本）
# ... 复制 /tmp/v2_clean 文件，替换敏感信息 ...
git add -A
git commit -m "V2.0: Upgrade 01-09"
git tag V2.0

# 推送
git push -u origin main --force
git push origin --tags --force
```

## 敏感信息清单

| 文件 | 敏感内容 | 占位符 |
|------|---------|--------|
| `.env` | `OPENAI_API_KEY=sk-...` | `OPENAI_API_KEY=your-api-key-here` |
| `channels.yaml` | `client_id: ding...` | `client_id: YOUR_CLIENT_ID` |
| `channels.yaml` | `client_secret: NMOv...` | `client_secret: YOUR_CLIENT_SECRET` |

## 当前状态记录

- **本地开发**：使用真实 API Key，文件 `.env` 和 `channels.yaml` 包含敏感信息
- **Git 历史**：已清除（2026-03-28 重建），V1.0/V2.0 均为干净版本
- **远程仓库**：http://43.134.239.198:8080/allen/my_openclaw.git 已更新为干净版本

## 上传 GitHub 前最后确认

- [ ] `.env` 已删除或替换为 `.env.example`
- [ ] `channels.yaml` 已替换为占位符版本
- [ ] 运行 `grep -rn "sk-" .` 无真实 key 输出
- [ ] 运行 `grep -rn "client_secret" .` 无真实 secret 输出
- [ ] `.gitignore` 包含 `.env` 和 `channels.yaml`

## 上传后恢复本地开发

```bash
# 从备份恢复真实配置
cp /path/to/backup/.env .
cp /path/to/backup/channels.yaml .
```
