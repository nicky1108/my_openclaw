// ChatView.tsx — Chat 聊天视图
// Upgrade43A：基于 WebSocket 的实时聊天界面，含 ToolCallPanel 折叠面板
// 支持：发送消息、接收 Agent 回复、工具调用可视化、审批弹窗

import { useEffect, useRef, useState } from "react";  // React hooks
import { fetchSessionHistory } from "../api/gateway";  // 加载历史消息 API

// 消息类型定义：涵盖所有可能的消息角色
interface ChatMessage {
  role: "user" | "assistant" | "system" | "tool_call";  // 消息角色
  content: string;                                        // 消息文本内容
  toolName?: string;                                      // 工具名称（tool_call 类型专用）
  toolArgs?: Record<string, unknown>;                     // 工具参数（tool_call 类型专用）
  toolResult?: string;                                    // 工具执行结果（tool_call 类型专用）
}

// 组件 Props 接口
interface Props {
  sessionId: string;            // 当前会话 ID（用于 WebSocket 连接）
  onBack?: () => void;          // 返回按钮回调（可选，用于侧边栏导航返回）
  // Upgrade45C：持久化状态 props
  initialMessages?: ChatMessage[];  // 初始消息列表（从父组件恢复）
  initialProcessing?: boolean;      // 初始处理状态
  onMessagesChange?: (messages: ChatMessage[]) => void;  // 消息变化回调
  onProcessingChange?: (processing: boolean) => void;    // 处理状态变化回调
}

// Chat 聊天视图主组件
export default function ChatView({
  sessionId,
  onBack,
  initialMessages = [],
  initialProcessing = false,
  onMessagesChange,
  onProcessingChange,
}: Props) {
  // 消息列表状态（使用 initialMessages 初始化）
  const [messages, setMessages] = useState<ChatMessage[]>(initialMessages);
  // 输入框内容
  const [input, setInput] = useState("");
  // 是否正在等待 Agent 回复（使用 initialProcessing 初始化）
  const [processing, setProcessing] = useState(initialProcessing);
  // WebSocket 连接状态
  const [connected, setConnected] = useState(false);

  // Upgrade45C：当状态变化时同步到父组件
  useEffect(() => {
    onMessagesChange?.(messages);
  }, [messages, onMessagesChange]);

  useEffect(() => {
    onProcessingChange?.(processing);
  }, [processing, onProcessingChange]);

  // WebSocket 引用（useRef 避免重渲染时丢失连接）
  const wsRef = useRef<WebSocket | null>(null);
  // 消息列表底部锚点（用于自动滚动到最新消息）
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    // 组件挂载时建立 WebSocket 连接
    const wsUrl = `ws://${window.location.host}/ws/${sessionId}`;  // 拼接 WebSocket URL
    const ws = new WebSocket(wsUrl);                                // 创建连接
    wsRef.current = ws;                                             // 保存到 ref

    ws.onopen = () => {
      setConnected(true);                                           // 连接成功
    };

    ws.onclose = () => {
      setConnected(false);                                          // 连接断开
    };

    ws.onmessage = (event) => {
      // 收到服务端推送的消息
      const frame = JSON.parse(event.data);                         // 解析 JSON 帧
      console.log("[WebSocket] 收到消息:", frame);                  // Upgrade45C：调试日志
      handleFrame(frame);                                           // 分发处理
    };

    // 组件卸载时关闭 WebSocket 连接
    return () => {
      ws.close();
    };
  }, [sessionId]);  // sessionId 变化时重新连接

  // 加载历史消息（Upgrade45C：每次挂载都加载，同步可能错过的 Agent 回复）
  useEffect(() => {
    async function loadHistory() {
      try {
        const data = await fetchSessionHistory(sessionId);
        if (data.messages && data.messages.length > 0) {
          // 将历史消息转换为 ChatMessage 格式
          const historyMessages: ChatMessage[] = data.messages.map((msg: { role: string; content: string }) => ({
            role: msg.role as ChatMessage["role"],
            content: msg.content,
          }));

          // Upgrade45C：合并策略 - 使用历史消息作为基础，保留本地状态
          // 如果历史消息比本地多（Agent 在离线期间回复了），更新消息列表
          // 如果历史消息最后一条是 assistant，说明 Agent 已完成，重置 processing 状态
          setMessages((prevMessages) => {
            // 如果历史消息数量大于本地，使用历史消息（同步离线期间的更新）
            if (historyMessages.length > prevMessages.length) {
              console.log("[ChatView] 同步历史消息:", historyMessages.length, "条");
              return historyMessages;
            }
            return prevMessages;
          });

          // Upgrade45C：检查最后一条消息，如果 Agent 已回复，重置 processing 状态
          const lastMessage = historyMessages[historyMessages.length - 1];
          if (lastMessage && lastMessage.role === "assistant") {
            setProcessing(false);
          }
        }
      } catch (err) {
        console.error("加载历史消息失败:", err);
      }
    }
    loadHistory();
  }, [sessionId]);  // sessionId 变化时重新加载

  // 消息列表变化时自动滚动到底部
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });      // 平滑滚动到锚点
  }, [messages]);

  // 处理服务端推送的帧
  function handleFrame(frame: Record<string, unknown>) {
    // event 类型帧：包含 event_type 字段
    if (frame.type === "event") {
      const data = frame.data as Record<string, unknown>;           // 提取 data 载荷
      const eventType = frame.event_type as string;                 // 提取事件类型

      if (eventType === "connected") {
        // Upgrade45C：连接成功事件不再添加到持久化消息列表
        // 只更新连接状态，避免切换导航后显示多条"已连接到 Agent"
        // 连接状态由 connected state 管理，不在消息列表中显示
        return;
      } else if (eventType === "agent.thinking") {
        // Agent 开始思考：标记处理中
        setProcessing(true);
      } else if (eventType === "agent.reply") {
        // Agent 回复：添加 assistant 消息，结束处理状态
        addMessage("assistant", data.content as string);
        setProcessing(false);
      } else if (eventType === "agent.tool_call") {
        // 工具调用事件：添加带工具信息的消息
        const toolData = data as { tool?: string; args?: Record<string, unknown>; result?: string };
        setMessages((prev) => [
          ...prev,
          {
            role: "tool_call",
            content: `调用工具：${toolData.tool || "unknown"}`,       // 显示文本
            toolName: toolData.tool || "unknown",                     // 工具名称
            toolArgs: toolData.args || {},                            // 工具参数
            toolResult: toolData.result || "",                        // 工具结果
          },
        ]);
      } else if (eventType === "agent.error") {
        // Agent 错误事件
        addMessage("system", `错误：${data.message}`);
        setProcessing(false);
      }
    }

    // 旧版兼容：处理旧格式消息
    if (frame.type === "user_message") {
      // 用户消息广播回来（多窗口同步）
      addMessage("user", frame.content as string);
    } else if (frame.type === "reply") {
      // 旧版 Agent 回复
      addMessage("assistant", frame.content as string);
      setProcessing(false);
    }
  }

  // 添加消息到列表的辅助函数
  function addMessage(role: ChatMessage["role"], content: string) {
    setMessages((prev) => [...prev, { role, content }]);            // 追加到消息列表末尾
  }

  // 发送消息
  function sendMessage() {
    const text = input.trim();                                      // 去除首尾空格
    if (!text || processing || !wsRef.current) return;              // 空消息/处理中/未连接时不发送

    // 构造 RPC 请求帧发给服务端
    const frame = {
      type: "req",
      method: "chat.send",
      params: { message: text },
      id: crypto.randomUUID(),                                      // 生成唯一请求 ID
    };
    wsRef.current.send(JSON.stringify(frame));                      // 发送帧

    setInput("");                                                   // 清空输入框
    setProcessing(true);                                            // 标记处理中
  }

  // 键盘事件：Ctrl+Enter 发送，Enter 换行
  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      sendMessage();
    }
  }

  return (
    <div style={styles.container}>
      {/* 顶部连接状态栏 */}
      <div style={styles.header}>
        {/* 返回按钮（仅在有 onBack 回调时显示） */}
        {onBack && (
          <button style={styles.backBtn} onClick={onBack}>
            {"<"} 返回
          </button>
        )}
        <span
          style={{
            ...styles.dot,
            backgroundColor: connected ? "#22c55e" : "#ef4444",     // 在线绿色/离线红色
          }}
        />
        <span>会话：{sessionId}</span>
      </div>

      {/* 消息列表区域 */}
      <div style={styles.messageList}>
        {messages.map((msg, i) => {
          // 工具调用消息使用 ToolCallPanel 渲染
          if (msg.role === "tool_call") {
            return (
              <ToolCallPanel
                key={i}
                toolName={msg.toolName || "unknown"}
                args={msg.toolArgs || {}}
                result={msg.toolResult || ""}
              />
            );
          }
          // 普通消息用气泡渲染
          return (
            <div
              key={i}
              style={{
                ...styles.bubble,
                // 用户消息右对齐深色，其他左对齐浅色
                ...(msg.role === "user" ? styles.userBubble : {}),
                ...(msg.role === "system" ? styles.systemBubble : {}),
                ...(msg.role === "assistant" ? styles.assistantBubble : {}),
              }}
            >
              {msg.content}
            </div>
          );
        })}

        {/* 处理中显示加载提示 */}
        {processing && (
          <div style={styles.thinking}>Agent 正在思考...</div>
        )}

        {/* 底部锚点：用于自动滚动到最新消息 */}
        <div ref={bottomRef} />
      </div>

      {/* 底部输入区域 */}
      <div style={styles.inputArea}>
        <textarea
          style={styles.textarea}
          value={input}
          onChange={(e) => setInput(e.target.value)}                 // 同步输入内容到 state
          onKeyDown={handleKeyDown}                                  // 监听键盘事件
          placeholder="输入消息，Ctrl+Enter 发送"
          rows={1}
          disabled={!connected}                                      // 未连接时禁用输入
        />
        <button
          style={{
            ...styles.sendBtn,
            opacity: processing || !input.trim() ? 0.5 : 1,         // 不可发送时半透明
          }}
          onClick={sendMessage}
          disabled={processing || !input.trim() || !connected}       // 不可发送时禁用按钮
        >
          发送
        </button>
      </div>
    </div>
  );
}


// ToolCallPanel — 工具调用折叠面板子组件
// 展示工具名称、参数 JSON 和执行结果，默认折叠，点击展开
function ToolCallPanel({
  toolName,
  args,
  result,
}: {
  toolName: string;                          // 工具名称（如 "web_search"）
  args: Record<string, unknown>;             // 工具参数对象
  result: string;                            // 工具执行结果文本
}) {
  // 折叠状态：默认折叠（false），点击后展开（true）
  const [expanded, setExpanded] = useState(false);

  return (
    <div style={styles.toolPanel}>
      {/* 工具调用头部（点击展开/收起） */}
      <div
        style={styles.toolHeader}
        onClick={() => setExpanded(!expanded)}                      // 点击切换展开状态
      >
        <span style={styles.toolIcon}>&#128295;</span>
        {/* 工具名称，使用等宽字体 */}
        <span style={styles.toolName}>{toolName}</span>
        {/* 展开/收起箭头指示 */}
        <span style={styles.toolArrow}>{expanded ? "\u25B2" : "\u25BC"}</span>
      </div>

      {/* 展开后显示参数和结果详情 */}
      {expanded && (
        <div style={styles.toolBody}>
          {/* 参数区域 */}
          <div style={styles.toolLabel}>参数：</div>
          <pre style={styles.toolPre}>
            {JSON.stringify(args, null, 2)}
          </pre>
          {/* 结果区域 */}
          <div style={{ ...styles.toolLabel, marginTop: "8px" }}>结果：</div>
          <pre style={{ ...styles.toolPre, maxHeight: "128px" }}>
            {result || "(无结果)"}
          </pre>
        </div>
      )}
    </div>
  );
}


// 内联样式定义
const styles: Record<string, React.CSSProperties> = {
  container: {
    display: "flex",                          // 弹性布局
    flexDirection: "column",                  // 垂直排列
    height: "100vh",                          // 占满视口高度
  },
  header: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    gap: "8px",                               // 间距
    padding: "12px 16px",                     // 内边距
    borderBottom: "1px solid #e5e7eb",        // 底部分割线
    fontSize: "14px",                         // 字号
  },
  backBtn: {
    padding: "6px 12px",                      // 内边距
    fontSize: "14px",                         // 字号
    backgroundColor: "#f3f4f6",               // 浅灰背景
    border: "1px solid #d1d5db",              // 灰色边框
    borderRadius: "6px",                      // 圆角
    cursor: "pointer",                        // 手型指针
    marginRight: "12px",                      // 右边距
  },
  dot: {
    width: "8px",                             // 状态圆点宽
    height: "8px",                            // 状态圆点高
    borderRadius: "50%",                      // 圆形
  },
  messageList: {
    flex: 1,                                  // 占据剩余空间
    overflowY: "auto",                        // 垂直溢出可滚动
    padding: "16px",                          // 内边距
  },
  bubble: {
    maxWidth: "80%",                          // 气泡最大宽度（不占满整行）
    padding: "10px 14px",                     // 内边距
    borderRadius: "12px",                     // 圆角
    marginBottom: "8px",                      // 气泡间距
    wordBreak: "break-word" as const,         // 长单词换行
    lineHeight: "1.5",                        // 行高
    fontSize: "14px",                         // 字号
  },
  userBubble: {
    backgroundColor: "#3b82f6",               // 蓝色背景
    color: "#ffffff",                         // 白色文字
    marginLeft: "auto",                       // 右对齐
    borderBottomRightRadius: "4px",           // 右下角不圆（气泡尾巴方向）
  },
  assistantBubble: {
    backgroundColor: "#f3f4f6",               // 浅灰背景
    color: "#1f2937",                         // 深色文字
    borderBottomLeftRadius: "4px",            // 左下角不圆
  },
  systemBubble: {
    backgroundColor: "#fef3c7",               // 浅黄背景
    color: "#92400e",                         // 棕色文字
    textAlign: "center" as const,             // 居中
    maxWidth: "100%",                         // 占满宽度
    fontSize: "13px",                         // 小号字
  },
  thinking: {
    color: "#9ca3af",                         // 灰色
    fontSize: "13px",                         // 小号字
    padding: "8px 0",                         // 上下边距
    fontStyle: "italic",                      // 斜体
  },
  inputArea: {
    display: "flex",                          // 水平排列
    alignItems: "flex-end",                   // 底部对齐
    gap: "8px",                               // 间距
    padding: "12px 16px",                     // 内边距
    borderTop: "1px solid #e5e7eb",           // 顶部分割线
    backgroundColor: "#ffffff",               // 白色背景
  },
  textarea: {
    flex: 1,                                  // 占据剩余空间
    resize: "none",                           // 禁止拖拽调整大小
    border: "1px solid #d1d5db",              // 灰色边框
    borderRadius: "8px",                      // 圆角
    padding: "10px 12px",                     // 内边距
    fontSize: "14px",                         // 字号
    lineHeight: "1.5",                        // 行高
    outline: "none",                          // 去除聚焦时的默认边框
    fontFamily: "inherit",                    // 继承父元素字体
  },
  sendBtn: {
    padding: "10px 20px",                     // 按钮内边距
    backgroundColor: "#3b82f6",               // 蓝色背景
    color: "#ffffff",                         // 白色文字
    border: "none",                           // 去除边框
    borderRadius: "8px",                      // 圆角
    cursor: "pointer",                        // 手型指针
    fontSize: "14px",                         // 字号
    fontWeight: "500",                        // 中等粗体
  },
  // ToolCallPanel 样式
  toolPanel: {
    border: "1px solid #bfdbfe",              // 浅蓝色边框
    borderRadius: "8px",                      // 圆角
    marginBottom: "8px",                      // 下边距
    fontSize: "13px",                         // 小号字
    overflow: "hidden",                       // 隐藏溢出
  },
  toolHeader: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    gap: "8px",                               // 间距
    padding: "8px 12px",                      // 内边距
    backgroundColor: "#eff6ff",               // 浅蓝背景
    cursor: "pointer",                        // 手型指针
  },
  toolIcon: {
    fontSize: "16px",                         // 图标字号
  },
  toolName: {
    fontFamily: "monospace",                  // 等宽字体
    fontWeight: "500",                        // 中等粗体
  },
  toolArrow: {
    marginLeft: "auto",                       // 箭头推到最右侧
    color: "#9ca3af",                         // 灰色
    fontSize: "12px",                         // 小号
  },
  toolBody: {
    padding: "8px 12px",                      // 内边距
    backgroundColor: "#ffffff",               // 白色背景
  },
  toolLabel: {
    color: "#6b7280",                         // 灰色标签
    fontSize: "12px",                         // 小号字
    marginBottom: "4px",                      // 下边距
  },
  toolPre: {
    backgroundColor: "#f3f4f6",               // 浅灰背景
    padding: "8px",                           // 内边距
    borderRadius: "4px",                      // 圆角
    overflow: "auto",                         // 溢出可滚动
    margin: 0,                                // 去除默认 margin
    fontSize: "12px",                         // 小号等宽字
    fontFamily: "monospace",                  // 等宽字体
    whiteSpace: "pre-wrap" as const,          // 保留换行和空格
    wordBreak: "break-all" as const,          // 长字符串换行
  },
};
