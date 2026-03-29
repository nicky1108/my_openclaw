# Dockerfile — my_openclaw 容器镜像
# 基于 Python 3.11 slim，生产环境推荐使用此镜像
# 用法：docker build -t my_openclaw .

# 使用 Python 3.11 slim 作为基础镜像（体积小，适合生产）
FROM python:3.11-slim

# 设置工作目录（后续所有命令都在 /app 下执行）
WORKDIR /app

# 安装构建依赖（某些 Python 包需要编译 C 扩展）
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 先复制依赖文件，利用 Docker 层缓存
# 如果依赖没变，这一层不会重新构建（加速后续构建）
COPY requirements.txt pyproject.toml ./

# 安装 Python 依赖（不缓存 pip 下载的 wheel，减小镜像体积）
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目代码到容器（.dockerignore 会排除不需要的文件）
COPY . .

# 创建必要数据目录（容器内，运行时持久化靠 volume 挂载）
RUN mkdir -p sessions memory skills

# 暴露 Gateway 端口（默认 8765，与 config.json 保持一致）
EXPOSE 8765

# 健康检查：每 30 秒检测 Gateway 是否响应
# --timeout 10s：超过 10 秒无响应视为失败
# --retries 3：连续 3 次失败才标记为 unhealthy
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python3 cli.py gateway status || exit 1

# 启动命令：通过 CLI 启动 Gateway
CMD ["python3", "cli.py", "gateway", "start"]
