# 错误排查手册

## 模型切换功能问题排查

### 问题现象
WebUI 切换主模型后，界面显示已切换，但实际对话仍使用旧模型。

### 排查步骤

#### 1. 检查配置文件是否更新
```bash
# 查看 config.json 中的主模型配置
python3 -c "
import json
with open('config.json') as f:
    cfg = json.load(f)
p = cfg['llm']['primary']
print(f'主模型: {p[\"model\"]}')
"
```

#### 2. 检查服务日志
```bash
# 查看是否有热重载成功日志
grep "ConfigReload\|热重载" server.log
```

正常日志示例：
```
INFO:core.config_reload:[ConfigReload] LLM 配置热重载成功，当前主模型: MiniMax-M2.7
```

#### 3. 检查热重载模块是否存在
```bash
ls core/config_reload.py
```

如果文件不存在，说明热重载功能未部署。

#### 4. 检查 Agent 是否注册到热重载管理器
在 `server.py` 启动流程中应有：
```python
from core.config_reload import config_reload_manager
config_reload_manager.set_agent(agent)
```

### 常见原因及解决方案

#### 原因 1：热重载模块缺失
**症状**：切换后 config.json 更新了，但服务日志无热重载记录

**解决方案**：
1. 创建 `core/config_reload.py` 文件
2. 实现 `ConfigReloadManager` 类
3. 在 `server.py` 启动时注册 Agent

#### 原因 2：热重载调用被静默吞掉
**症状**：`set_primary` API 返回 200，但无热重载日志

**解决方案**：
修改 `server.py` 中的异常处理：
```python
# 错误做法（会吞掉 ImportError）
try:
    await config_reload_manager.reload()
except Exception:
    pass

# 正确做法（输出错误日志）
try:
    await config_reload_manager.reload()
except Exception as e:
    logger.error(f"[set_primary] 热重载失败: {e}")
```

#### 原因 3：config_loader 缓存未清除
**症状**：热重载执行了，但新模型未生效

**解决方案**：
在 `config_reload.py` 中添加缓存清除：
```python
from core.config_loader import invalidate_cache
invalidate_cache()  # 清除单例缓存
new_client = LLMClient()  # 重新创建实例
```

#### 原因 4：前端数据未同步
**症状**：第一次切换成功，第二次切换无效

**解决方案**：
前端切换成功后重新拉取配置：
```typescript
async function handleSetPrimary(model_id: string) {
  try {
    await setPrimaryModel(model_id);
    await loadConfig();  // 重新加载配置，确保数据一致
    showToast("主模型已切换");
  } catch (e) {
    showToast("切换主模型失败");
  }
}
```

### 调试技巧

#### 启用详细日志
在 `logging.conf` 中设置：
```ini
[logger_core.config_reload]
level = DEBUG
handlers = console, file
propagate = 0
qualname = core.config_reload
```

#### 手动触发热重载测试
```bash
# 发送切换请求
curl -X POST http://localhost:8765/api/config/llm/set_primary \
  -H "Content-Type: application/json" \
  -d '{"model_id": "fallback_0"}'
```

观察服务日志确认热重载是否执行。

### 相关文件
- `core/config_reload.py` - 热重载管理器
- `core/config_loader.py` - 配置加载器（含缓存）
- `core/llm_client.py` - LLM 客户端
- `server.py` - API 接口和启动流程
- `web/src/views/LLMSettings.tsx` - 前端模型管理页面
