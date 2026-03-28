# API 接口文档

My OpenClaw 提供两种接口：
- **HTTP REST API** - 同步调用，适合简单场景
- **WebSocket** - 实时双向通信，推荐用于聊天场景

## HTTP API

### 基础信息

- **Base URL**: `http://localhost:8765`
- **Content-Type**: `application/json`

### 接口列表

#### 1. 发送消息

```http
POST /chat
Content-Type: application/json

{
  "session_id": "abc123",
  "message": "你好",
  "token": "optional-auth-token"
}
```

**响应：**

```json
{
  "session_id": "abc123",
  "response": "你好！有什么可以帮助你的吗？",
  "tool_calls": []
}
```

#### 2. 获取会话列表

```http
GET /sessions
```

**响应：**

```json
{
  "sessions": [
    {
      "id": "abc123",
      "created_at": "2026-03-28T10:00:00",
      "last_active": "2026-03-28T11:00:00",
      "message_count": 10
    }
  ]
}
```

#### 3. 删除会话

```http
DELETE /sessions/{session_id}
```

**响应：**

```json
{
  "success": true,
  "message": "会话已删除"
}
```

#### 4. 健康检查

```http
GET /health
```

**响应：**

```json
{
  "status": "ok",
  "version": "2.0.0",
  "uptime": 3600
}
```

#### 5. 渠道管理（V2.0）

**获取渠道列表：**

```http
GET /admin/channels
```

**响应：**

```json
{
  "channels": [
    {
      "id": "dingtalk",
      "name": "钉钉机器人",
      "type": "dingtalk",
      "enabled": true,
      "status": "connected"
    }
  ]
}
```

**重启渠道：**

```http
POST /admin/channels/{channel_id}/restart
```

### 错误响应

```json
{
  "detail": "错误描述信息"
}
```

HTTP 状态码：
- `200` - 成功
- `400` - 请求参数错误
- `401` - 认证失败
- `404` - 资源不存在
- `500` - 服务器内部错误

## WebSocket API

### 连接

```javascript
const ws = new WebSocket('ws://localhost:8765/ws/{session_id}?token=optional-token');
```

### 帧协议

所有消息使用 JSON 格式，包含 `type` 字段区分帧类型。

#### 1. 请求帧 (ReqFrame)

客户端 → 服务端

```json
{
  "type": "req",
  "id": "uuid-v4-string",
  "method": "chat.send",
  "params": {
    "message": "用户输入的消息"
  }
}
```

**支持的 method：**

| method | 说明 | params |
|--------|------|--------|
| `chat.send` | 发送聊天消息 | `message: string` |
| `approval.respond` | 响应审批请求 | `approval_id: string, approved: bool` |
| `session.create` | 创建新会话 | - |
| `system.abort` | 终止当前执行 | - |

#### 2. 响应帧 (ResFrame)

服务端 → 客户端

```json
{
  "type": "res",
  "id": "对应请求的id",
  "ok": true,
  "data": {},
  "error": null
}
```

或错误响应：

```json
{
  "type": "res",
  "id": "对应请求的id",
  "ok": false,
  "error": "错误描述"
}
```

#### 3. 事件帧 (EventFrame)

服务端 → 客户端（主动推送）

```json
{
  "type": "event",
  "event_type": "agent.reply",
  "data": {
    "content": "Agent 的回复内容"
  },
  "session_id": "abc123"
}
```

**事件类型列表：**

| event_type | 说明 | data 字段 |
|------------|------|-----------|
| `connected` | WebSocket 连接成功 | `message: string` |
| `agent.thinking` | Agent 开始思考 | - |
| `agent.reply` | Agent 最终回复 | `content: string` |
| `agent.tool_call` | 工具调用开始 | `tool: string` |
| `agent.tool_result` | 工具调用完成 | `result: string` |
| `approval.request` | 需要用户审批 | `approval_id, command, explanation` |
| `loop.warning` | 循环检测告警 | `message: string` |
| `error` | 错误事件 | `message: string` |

### 完整对话示例

```javascript
const sessionId = generateId();
const ws = new WebSocket(`ws://localhost:8765/ws/${sessionId}`);

// 连接成功
ws.onopen = () => {
  console.log('WebSocket 已连接');
};

// 接收消息
ws.onmessage = (event) => {
  const frame = JSON.parse(event.data);
  
  switch (frame.type) {
    case 'event':
      handleEvent(frame);
      break;
    case 'res':
      handleResponse(frame);
      break;
  }
};

// 处理事件
function handleEvent(frame) {
  switch (frame.event_type) {
    case 'agent.thinking':
      showTypingIndicator();
      break;
    case 'agent.reply':
      hideTypingIndicator();
      displayMessage(frame.data.content);
      break;
    case 'approval.request':
      showApprovalDialog(frame.data);
      break;
  }
}

// 发送消息
function sendMessage(text) {
  const frame = {
    type: 'req',
    id: generateId(),
    method: 'chat.send',
    params: { message: text }
  };
  ws.send(JSON.stringify(frame));
}

// 响应审批
function respondApproval(approvalId, approved) {
  const frame = {
    type: 'req',
    id: generateId(),
    method: 'approval.respond',
    params: { 
      approval_id: approvalId, 
      approved: approved 
    }
  };
  ws.send(JSON.stringify(frame));
}
```

## 认证

### HTTP API

在请求头或请求体中携带 token：

```http
POST /chat
Authorization: Bearer your-token

# 或在请求体中
{
  "token": "your-token",
  "session_id": "abc123",
  "message": "你好"
}
```

### WebSocket

在 URL query 参数中携带 token：

```javascript
const ws = new WebSocket('ws://localhost:8765/ws/abc123?token=your-token');
```

### Token 配置

服务端通过环境变量配置 token：

```bash
export OPENCLAW_TOKEN=your-secure-token
```

未设置时，所有请求均被允许（仅用于开发环境）。

## 错误处理

### HTTP 错误码

| 状态码 | 说明 | 处理方式 |
|--------|------|----------|
| 400 | 请求参数错误 | 检查请求体格式 |
| 401 | 认证失败 | 检查 token 是否正确 |
| 403 | 权限不足 | 检查资源访问权限 |
| 404 | 资源不存在 | 检查 session_id 是否正确 |
| 500 | 服务器错误 | 查看服务端日志 |

### WebSocket 错误

连接断开时会触发 `onclose` 事件，建议实现自动重连：

```javascript
ws.onclose = () => {
  console.log('连接断开，3秒后重连...');
  setTimeout(() => connect(), 3000);
};
```

## 限流与超时

### 超时配置

| 操作 | 超时时间 | 说明 |
|------|---------|------|
| LLM 调用 | 60s | 单轮对话超时 |
| 工具执行 | 30s | Shell 命令超时 |
| 审批等待 | 60s | 用户审批超时 |
| WebSocket 心跳 | 30s | 客户端 ping 间隔 |

### 循环限制

- 单轮对话最多 10 次工具调用
- 超过限制返回熔断提示

## SDK 示例

### Python

```python
import websocket
import json

class OpenClawClient:
    def __init__(self, base_url, session_id, token=None):
        self.ws = websocket.create_connection(
            f"ws://{base_url}/ws/{session_id}?token={token}"
        )
    
    def send(self, message):
        frame = {
            "type": "req",
            "id": str(uuid.uuid4()),
            "method": "chat.send",
            "params": {"message": message}
        }
        self.ws.send(json.dumps(frame))
    
    def receive(self):
        return json.loads(self.ws.recv())

# 使用
client = OpenClawClient("localhost:8765", "abc123")
client.send("你好")
response = client.receive()
print(response)
```

### JavaScript/TypeScript

```typescript
interface ReqFrame {
  type: 'req';
  id: string;
  method: string;
  params: Record<string, any>;
}

interface EventFrame {
  type: 'event';
  event_type: string;
  data: any;
  session_id: string;
}

class OpenClawClient {
  private ws: WebSocket;
  
  constructor(baseUrl: string, sessionId: string, token?: string) {
    const url = `ws://${baseUrl}/ws/${sessionId}`;
    this.ws = new WebSocket(token ? `${url}?token=${token}` : url);
  }
  
  send(method: string, params: any): string {
    const id = crypto.randomUUID();
    const frame: ReqFrame = { type: 'req', id, method, params };
    this.ws.send(JSON.stringify(frame));
    return id;
  }
  
  onEvent(handler: (frame: EventFrame) => void) {
    this.ws.onmessage = (e) => {
      const frame = JSON.parse(e.data);
      if (frame.type === 'event') {
        handler(frame);
      }
    };
  }
}
```

## 调试工具

### Swagger UI

启动服务后访问：

```
http://localhost:8765/docs
```

### WebSocket 测试

使用 `websocat` 命令行工具：

```bash
# 安装
brew install websocat  # macOS
# apt install websocat  # Ubuntu

# 连接
websocat ws://localhost:8765/ws/test-session

# 发送消息
{"type":"req","id":"1","method":"chat.send","params":{"message":"你好"}}
```

### curl 示例

```bash
# 发送消息
curl -X POST http://localhost:8765/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id":"abc123","message":"你好"}'

# 获取会话列表
curl http://localhost:8765/sessions

# 健康检查
curl http://localhost:8765/health
```
