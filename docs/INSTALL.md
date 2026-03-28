# 安装部署指南

## 环境要求

- **Python**: 3.13 或更高版本
- **操作系统**: macOS / Linux / Windows (WSL 推荐)
- **内存**: 至少 2GB 可用内存
- **网络**: 可访问 OpenAI API 或兼容 API（如 MiniMax）

## 快速安装

### 1. 克隆仓库

```bash
git clone https://github.com/wanghaixu1009/my_openclaw.git
cd my_openclaw
```

### 2. 创建虚拟环境（推荐）

```bash
# 创建虚拟环境
python3 -m venv .venv

# 激活虚拟环境
source .venv/bin/activate  # macOS/Linux
# .venv\Scripts\activate   # Windows
```

### 3. 安装依赖

```bash
pip install -r requirements.txt
```

### 4. 配置环境变量

```bash
# 复制示例配置
cp .env.example .env

# 编辑 .env 文件
nano .env  # 或 vim/code 等你喜欢的编辑器
```

`.env` 文件内容示例：

```bash
# MiniMax API 配置（推荐国内用户使用）
OPENAI_API_KEY=your-minimax-api-key
OPENAI_BASE_URL=https://api.minimaxi.com/v1
OPENAI_MODEL=MiniMax-M2.7

# 或 OpenAI 官方配置
# OPENAI_API_KEY=sk-your-openai-key
# OPENAI_BASE_URL=https://api.openai.com/v1
# OPENAI_MODEL=gpt-4o-mini
```

### 5. 配置渠道（可选）

编辑 `channels.yaml` 配置钉钉机器人（如需要）：

```yaml
channels:
  - type: dingtalk
    name: 钉钉机器人
    enabled: true
    params:
      client_id: your-dingtalk-client-id
      client_secret: your-dingtalk-client-secret
      robot_code: your-robot-code
      db_path: data/dingtalk_sessions.db
```

### 6. 启动服务

```bash
python main.py
```

服务启动后，你会看到：

```
INFO:     Started server process [xxxxx]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8765
```

### 7. 访问服务

- **Web UI**: http://localhost:8765
- **API 文档**: http://localhost:8765/docs (Swagger UI)
- **健康检查**: http://localhost:8765/health

## 详细配置

### LLM Provider 配置

支持所有 OpenAI 兼容 API：

| Provider | BASE_URL | 备注 |
|---------|----------|------|
| MiniMax | `https://api.minimaxi.com/v1` | 国内可用，无需代理 |
| OpenAI | `https://api.openai.com/v1` | 需要代理 |
| DeepSeek | `https://api.deepseek.com/v1` | 国内可用 |
| 其他 | 对应 API 地址 | 只要是 OpenAI 兼容格式 |

### 安全配置

编辑 `config.json` 配置安全选项：

```json
{
  "safe_commands": [
    "ls", "pwd", "cat", "head", "tail", "wc",
    "find", "grep", "echo", "cut", "uniq", "tr",
    "sort", "awk", "sed", "python", "python3"
  ],
  "dev_extra_commands": [
    "git", "pip", "npm", "node"
  ],
  "allowed_origins": [
    "http://localhost:3000",
    "http://localhost:8080"
  ],
  "default_provider": "openai"
}
```

- `safe_commands`: 无需审批即可执行的命令白名单
- `dev_extra_commands`: 开发额外命令（可运行时信任）
- `allowed_origins`: CORS 允许的源

### 钉钉机器人配置

1. 访问 [钉钉开放平台](https://open.dingtalk.com/)
2. 创建企业内部应用
3. 添加「机器人」能力，消息接收模式选「Stream 模式」
4. 复制 Client ID 和 Client Secret 填入 `channels.yaml`
5. 发布应用并添加机器人到群聊

## 生产部署

### 使用 systemd（Linux）

创建服务文件 `/etc/systemd/system/my_openclaw.service`：

```ini
[Unit]
Description=My OpenClaw AI Agent
After=network.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/path/to/my_openclaw
Environment=PATH=/path/to/my_openclaw/.venv/bin
ExecStart=/path/to/my_openclaw/.venv/bin/python main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

启用并启动服务：

```bash
sudo systemctl daemon-reload
sudo systemctl enable my_openclaw
sudo systemctl start my_openclaw
sudo systemctl status my_openclaw
```

### 使用 Docker（可选）

创建 `Dockerfile`：

```dockerfile
FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8765

CMD ["python", "main.py"]
```

构建并运行：

```bash
docker build -t my_openclaw .
docker run -d -p 8765:8765 --env-file .env my_openclaw
```

### 使用 Nginx 反向代理

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

## 常见问题

### 1. 启动失败：ModuleNotFoundError

确保虚拟环境已激活：

```bash
source .venv/bin/activate  # macOS/Linux
pip install -r requirements.txt
```

### 2. API Key 错误

检查 `.env` 文件：

```bash
cat .env
# 确认 OPENAI_API_KEY 已设置且不为空
```

### 3. 端口被占用

修改 `main.py` 中的端口：

```python
uvicorn.run(app, host="0.0.0.0", port=8766)  # 改为其他端口
```

### 4. WebSocket 连接失败

检查防火墙设置，确保端口 8765 开放：

```bash
# Linux
sudo ufw allow 8765

# 或检查端口占用
lsof -i :8765
```

### 5. 钉钉机器人无法连接

- 确认 `channels.yaml` 中的凭证正确
- 确认应用已发布
- 确认机器人已添加到群聊
- 查看日志：`tail -f /path/to/log`

## 更新升级

```bash
# 拉取最新代码
git pull origin main

# 更新依赖
pip install -r requirements.txt --upgrade

# 重启服务
# 如果使用 systemd：
sudo systemctl restart my_openclaw
```

## 卸载

```bash
# 停止服务
sudo systemctl stop my_openclaw  # 如果使用 systemd

# 删除项目目录
cd ..
rm -rf my_openclaw

# 删除虚拟环境（如果在项目内）
rm -rf .venv
```

## 获取帮助

- 查看 [错误排查指南](../错误排查.md)
- 提交 [GitHub Issue](https://github.com/wanghaixu1009/my_openclaw/issues)
