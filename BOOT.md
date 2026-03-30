# OpenClaw 启动说明 (BOOT.md)

## 🚀 系统启动检查清单

### ✅ 必需配置项
- [x] 配置文件加载成功
- [x] 系统提示词构建完成
- [x] API密钥配置检查
- [x] 必需目录结构验证

### 📁 目录结构要求
```
my_openclaw/
├── data/           # 数据存储目录
├── logs/           # 日志文件目录  
├── memory/         # 记忆存储目录
├── hooks/          # Hook扩展包目录
└── config.json     # 主配置文件
```

### 🔧 环境变量配置
```bash
# API密钥配置（至少配置一项）
export OPENAI_API_KEY="your-openai-key"
export MINIMAX_API_KEY="your-minimax-key"
export SILICONFLOW_API_KEY="your-siliconflow-key"
```

### 🔄 启动流程
1. 系统初始化
2. 配置文件加载
3. Hook扩展包加载
4. 服务启动监听
5. 健康检查完成

### 📊 监控指标
- 启动时间：< 5秒
- 内存使用：< 500MB
- CPU占用：< 5%
- 网络连接：正常

### 🛠️ 故障排除
如遇启动问题，请检查：
1. 配置文件语法正确性
2. API密钥有效性
3. 端口占用情况
4. 磁盘空间充足性
5. 网络连接状态

---
*自动生成于 2026-03-29*