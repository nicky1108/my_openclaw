# HEARTBEAT.md — 心跳任务配置

每次心跳执行以下任务：

1. 检查 `memory/` 目录是否存在，不存在则创建
2. 如果今天还没有日志文件（`memory/YYYY-MM-DD.md`），创建一个空文件，写入标题 `# YYYY-MM-DD`
3. 所有任务完成后输出 HEARTBEAT_OK
