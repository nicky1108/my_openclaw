/**
 * my_openclaw Web UI 前端逻辑
 * 从 index.html 拆分，由 index.html 的 <script src="app.js"> 引用
 *
 * 依赖：浏览器原生 WebSocket API
 * 协议：Upgrade 06 标准 RPC 帧格式（req/res/event 三种帧）
 */

// ═══════════════════════════════════════════════════════
// 全局状态
// ═══════════════════════════════════════════════════════

// 从 URL 参数读取 session_id；没有则随机生成一个
// 作用：刷新页面或分享 URL 后能恢复到同一个会话
const params    = new URLSearchParams(window.location.search);
let   sessionId = params.get("session") || generateId();

let ws           = null;    // WebSocket 实例
let isProcessing = false;   // 防止 Agent 处理期间重复发送

// Upgrade06 新增：待审批的 approval_id
let pendingApprovalId = null;

// ═══════════════════════════════════════════════════════
// DOM 引用（提前缓存，避免每次操作都重新查询）
// ═══════════════════════════════════════════════════════
const messagesEl   = document.getElementById("messages");
const inputEl      = document.getElementById("message-input");
const sendBtn      = document.getElementById("send-btn");
const statusDot    = document.getElementById("status-dot");
const statusText   = document.getElementById("status-text");
const typingEl     = document.getElementById("typing");
const sessionInfoEl = document.getElementById("session-info");
const approvalModal = document.getElementById("approval-modal");  // Upgrade06：审批弹窗
const approvalCommandEl = document.getElementById("approval-command");  // Upgrade06：命令显示
const approvalExplanationEl = document.getElementById("approval-explanation");  // Upgrade06：用途显示

// ═══════════════════════════════════════════════════════
// Upgrade06 新增：RPC 帧工具函数
// ═══════════════════════════════════════════════════════

// 生成 UUID4 格式的请求 ID，用于把 res 和对应的 req 匹配上
function genId() {
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
        const r = Math.random() * 16 | 0;
        return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
    });
}

// 构造 req 帧并发送，返回 id（调用方可用 id 匹配对应的 res）
function sendReq(method, params = {}) {
    const frame = { type: "req", method, params, id: genId() };  // 构造 req 帧
    ws.send(JSON.stringify(frame));  // 发给服务端
    return frame.id;                 // 返回 id，供调用方等待响应用
}

// ═══════════════════════════════════════════════════════
// WebSocket 连接管理
// ═══════════════════════════════════════════════════════

function connect() {
    // 使用当前页面的 host（支持本地/部署环境自动适配）
    const wsUrl = `ws://${window.location.host}/ws/${sessionId}`;
    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        // 连接成功：更新状态栏，启用发送按钮，把 session_id 写进 URL
        setStatus("connected", "已连接");
        sendBtn.disabled = false;
        updateUrl();
    };

    ws.onclose = () => {
        // 连接断开：3 秒后自动重连（网络抖动时自愈）
        setStatus("disconnected", "已断开，3 秒后重连...");
        sendBtn.disabled = true;
        isProcessing = false;
        showTyping(false);
        setTimeout(connect, 3000);
    };

    ws.onerror = (e) => {
        // 连接出错：打印到控制台，不弹窗（onclose 会紧接着触发重连）
        console.error("WebSocket 错误:", e);
    };

    ws.onmessage = (event) => {
        // 收到服务器推送的消息，解析 JSON 后分发处理
        const frame = JSON.parse(event.data);
        handleServerMessage(frame);  // Upgrade06：改为处理新协议帧
    };
}

// ═══════════════════════════════════════════════════════
// Upgrade06 新增：接收消息路由（新协议）
// ═══════════════════════════════════════════════════════

function handleServerMessage(frame) {
    // 按 type 字段路由到对应的处理逻辑
    if (frame.type === "res") {
        // 服务端对某个 req 的响应（如 "已收到，正在处理"）
        if (!frame.ok) {
            // 响应错误：显示系统消息
            addSystemMessage(`错误：${frame.error}`);
        }
        // ok=True 的 res 通常是 ack，不需要显示给用户
        return;
    }

    if (frame.type === "event") {
        // 服务端主动推送的事件
        handleEventFrame(frame);  // 处理 event 帧
        return;
    }

    // ── 旧版兼容：处理旧格式的消息（向后兼容）────────────────────
    // 如果收到的是旧格式（没有 type 字段或 type 是旧值），走旧的处理逻辑
    handleLegacyMessage(frame);
}

function handleEventFrame(frame) {
    // 按 event_type 路由到对应的处理逻辑
    switch (frame.event_type) {
        case "connected":
            // 连接成功：显示提示，更新会话 ID
            addSystemMessage(frame.data.message || "已连接到 Agent");
            sessionInfoEl.textContent = `会话 ID：${sessionId}`;
            break;

        case "agent.thinking":
            // Agent 开始思考：显示打字动画
            showTyping(true);
            break;

        case "agent.reply":
            // Agent 最终回复：隐藏动画，显示回复内容
            showTyping(false);
            addAgentMessage(frame.data.content);
            isProcessing = false;
            sendBtn.disabled = false;
            break;

        case "agent.tool_call":
            // 工具调用：显示工具调用提示
            addToolMessage(`调用工具：${frame.data.tool}`);
            break;

        case "agent.tool_result":
            // 工具结果：可以显示或忽略
            console.log("工具结果:", frame.data);
            break;

        case "approval.request":
            // 审批请求：弹出审批弹窗
            showApprovalModal(frame.data);
            break;

        case "loop.warning":
            // 循环告警：显示系统警告
            addSystemMessage(`⚠️ ${frame.data.message}`);
            break;

        case "agent.error":
            // Agent 执行出错
            showTyping(false);
            addSystemMessage(`错误: ${frame.data.message}`);
            isProcessing = false;
            sendBtn.disabled = false;
            break;

        default:
            // 未知 event_type，打印到控制台
            console.warn("未知事件类型:", frame.event_type, frame);
    }
}

// 旧版消息处理（向后兼容）
function handleLegacyMessage(data) {
    switch (data.type) {
        case "connected":
            addSystemMessage(data.message || "已连接到 Agent");
            sessionInfoEl.textContent = `会话 ID：${sessionId}`;
            break;

        case "status":
            if (data.status === "processing") {
                showTyping(true);
            }
            break;

        case "user_message":
            addUserMessage(data.content);
            break;

        case "text_delta":
            showTyping(false);
            appendDelta(data.delta);
            break;

        case "tool_start":
            showToolLoading(data.tool_name);
            break;

        case "tool_end":
            hideToolLoading(data.tool_name);
            break;

        case "done":
            finalizeMessage();
            isProcessing = false;
            sendBtn.disabled = false;
            break;

        case "reply":
            showTyping(false);
            addAgentMessage(data.content);
            isProcessing = false;
            sendBtn.disabled = false;
            break;

        // ── Upgrade27 新增：/btw 旁路回答处理 ────────────────────────────────────
        case "btw_reply":
            // 旁路回答用灰色/斜体样式，视觉上区分于主对话
            // 不设置 isProcessing = false，因为主任务可能仍在运行
            addBtwMessage(data.content);
            break;

        case "error":
            showTyping(false);
            finalizeMessage();
            addSystemMessage(`错误: ${data.message}`);
            isProcessing = false;
            sendBtn.disabled = false;
            break;

        case "pong":
            // 心跳响应，静默忽略
            break;

        default:
            console.warn("未知消息类型:", data.type, data);
    }
}

// ═══════════════════════════════════════════════════════
// Upgrade06 新增：审批弹窗相关函数
// ═══════════════════════════════════════════════════════

function showApprovalModal(data) {
    // 弹出审批弹窗，显示命令和用途
    pendingApprovalId = data.approval_id;  // 记住当前审批 ID
    approvalCommandEl.textContent = data.command;  // 显示命令
    approvalExplanationEl.textContent = data.explanation || "未说明";  // 显示用途
    approvalModal.classList.add("show");  // 显示弹窗
}

function respondApproval(approved) {
    // 用户点击「允许」或「拒绝」后，发 approval.respond 帧给服务端
    if (!pendingApprovalId) return;
    sendReq("approval.respond", {
        approval_id: pendingApprovalId,  // 带上 approval_id，服务端用它匹配等待的 Future
        approved: approved               // true = 允许，false = 拒绝
    });
    approvalModal.classList.remove("show");  // 关闭弹窗
    pendingApprovalId = null;  // 清空待审批 ID
}

// ═══════════════════════════════════════════════════════
// Upgrade02 新增：流式消息状态变量
// ═══════════════════════════════════════════════════════
let currentAssistantBubble = null;   // 记录当前正在流式填充的气泡 DOM 元素

// 追加文字 delta 到当前 assistant 气泡
function appendDelta(delta) {
    // 如果还没有当前气泡，新建一个 assistant 消息气泡
    if (!currentAssistantBubble) {
        currentAssistantBubble = document.createElement("div");
        currentAssistantBubble.className = "message agent";  // agent 样式（左对齐白色）
        insertBeforeTyping(currentAssistantBubble);          // 插入到打字动画之前
    }
    // 追加文字到气泡（textContent 安全，不会注入 HTML）
    currentAssistantBubble.textContent += delta;
    // 自动滚动到底部
    scrollToBottom();
}

// 流结束：清除气泡引用，准备接收下一条消息
function finalizeMessage() {
    currentAssistantBubble = null;   // 清除引用，下次 appendDelta 会创建新气泡
}

// 显示工具执行提示
function showToolLoading(toolName) {
    // 如果还没有当前气泡，新建一个
    if (!currentAssistantBubble) {
        currentAssistantBubble = document.createElement("div");
        currentAssistantBubble.className = "message agent";
        insertBeforeTyping(currentAssistantBubble);
    }
    // 在气泡内追加 loading 文字（简单实现，后续可改为动画）
    currentAssistantBubble.textContent += `\n[正在执行工具: ${toolName}...]`;
    scrollToBottom();
}

// 工具完成后更新 UI
function hideToolLoading(toolName) {
    // 简单实现：把 loading 文字替换为完成提示
    // 后续 LLM 继续输出文字时会自然接上
    if (currentAssistantBubble) {
        const text = currentAssistantBubble.textContent;
        // 把 [正在执行工具: xxx...] 替换为 [工具 xxx 执行完成]
        currentAssistantBubble.textContent = text.replace(
            `[正在执行工具: ${toolName}...]`,
            `[工具 ${toolName} 已完成]`
        );
    }
}

// ═══════════════════════════════════════════════════════
// 消息发送与渲染
// ═══════════════════════════════════════════════════════

function sendMessage() {
    const text = inputEl.value.trim();
    // 空消息或正在处理时不发送
    if (!text || isProcessing) return;

    // 清空输入框并重置高度
    // 注意：用户消息不在这里显示，等服务端广播回来再统一显示
    // 这样多窗口才能同步看到消息
    inputEl.value = "";
    inputEl.style.height = "48px";

    // 标记处理中，禁用发送按钮（防止重复提交）
    isProcessing = true;
    sendBtn.disabled = true;

    // Upgrade06：用新协议发送 chat.send 请求
    sendReq("chat.send", { message: text });
}

// 渲染用户消息气泡（右对齐深色）
function addUserMessage(text) {
    const div = document.createElement("div");
    div.className = "message user";
    div.textContent = text;
    insertBeforeTyping(div);
    scrollToBottom();
}

// 渲染 Agent 回复气泡（左对齐白色）
function addAgentMessage(text) {
    const div = document.createElement("div");
    div.className = "message agent";
    div.textContent = text;
    insertBeforeTyping(div);
    scrollToBottom();
}

// 渲染系统提示（居中黄色）
function addSystemMessage(text) {
    const div = document.createElement("div");
    div.className = "message system";
    div.textContent = text;
    insertBeforeTyping(div);
    scrollToBottom();
}

// Upgrade06 新增：渲染工具消息（居中蓝色）
function addToolMessage(text) {
    const div = document.createElement("div");
    div.className = "message tool";
    div.textContent = text;
    insertBeforeTyping(div);
    scrollToBottom();
}

// Upgrade27 新增：渲染 /btw 旁路回答消息（灰色斜体，区别于主对话）
function addBtwMessage(text) {
    const div = document.createElement("div");
    // btw 回答使用特殊样式类，通过 CSS 控制外观
    div.className = "message btw";
    // 添加 /btw 标签前缀，让用户知道这是旁路回答
    div.innerHTML = `<span class="btw-label">/btw</span>${escapeHtml(text)}`;
    insertBeforeTyping(div);
    scrollToBottom();
}

// Upgrade27 新增：HTML 转义函数，防止 XSS
function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

// 把新消息插入到打字动画 div 之前，保证动画始终在最底部
function insertBeforeTyping(el) {
    messagesEl.insertBefore(el, typingEl);
}

// 控制打字动画的显示/隐藏
function showTyping(show) {
    typingEl.className = "typing-indicator" + (show ? " show" : "");
    if (show) scrollToBottom();
}

// 消息列表滚动到最底部
function scrollToBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
}

// ═══════════════════════════════════════════════════════
// UI 辅助函数
// ═══════════════════════════════════════════════════════

// 更新顶部状态指示灯和文字
function setStatus(state, text) {
    // state === "connected" 时加 .connected 类（变绿），否则移除（变红）
    statusDot.className = (state === "connected") ? "connected" : "";
    statusText.textContent = text;
}

// 把 session_id 写进 URL 参数（不刷新页面）
// 作用：刷新页面或复制 URL 都能恢复到当前会话
function updateUrl() {
    const url = new URL(window.location.href);
    url.searchParams.set("session", sessionId);
    window.history.replaceState({}, "", url.toString());
}

// 生成随机 8 位 ID（用于创建新会话）
function generateId() {
    return Math.random().toString(36).substr(2, 8);
}

// ═══════════════════════════════════════════════════════
// 事件绑定
// ═══════════════════════════════════════════════════════

// 点击发送按钮
sendBtn.addEventListener("click", sendMessage);

// 键盘监听：Enter 发送，Shift+Enter 换行
inputEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();   // 阻止默认换行行为
        sendMessage();
    }
});

// 输入框自动撑高（随内容增多，最高 120px）
inputEl.addEventListener("input", () => {
    inputEl.style.height = "48px";
    inputEl.style.height = Math.min(inputEl.scrollHeight, 120) + "px";
});

// 心跳：每 30 秒 ping 一次，防止服务端因为空闲超时断开连接
setInterval(() => {
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "ping" }));
    }
}, 30000);

// ═══════════════════════════════════════════════════════
// Upgrade 13 新增：模型管理弹窗逻辑
// ═══════════════════════════════════════════════════════

const settingsModal = document.getElementById("settings-modal");
const providersListEl = document.getElementById("providers-list");

// 当前配置状态
let currentProviders = [];
let selectedPrimaryId = null;

// 打开设置弹窗并加载当前配置
async function openSettings() {
    settingsModal.classList.add("show");
    await loadConfig();
}

// 加载配置
async function loadConfig() {
    try {
        const resp = await fetch("/admin/llm-config");
        const data = await resp.json();

        currentProviders = data.providers || [];
        selectedPrimaryId = data.primary_id;

        renderProvidersList();
    } catch (e) {
        console.error("加载配置失败:", e);
        providersListEl.innerHTML = '<div class="error">加载失败，请刷新重试</div>';
    }
}

// 渲染模型列表
function renderProvidersList() {
    if (currentProviders.length === 0) {
        providersListEl.innerHTML = '<div class="empty">暂无配置模型</div>';
        return;
    }

    providersListEl.innerHTML = currentProviders.map(p => `
        <div class="provider-item ${p.is_primary ? 'primary' : ''} ${p.id === selectedPrimaryId ? 'selected' : ''}"
             data-id="${p.id}">
            <input type="radio" name="primary" class="provider-radio"
                   ${p.id === selectedPrimaryId ? 'checked' : ''}
                   onchange="selectPrimary('${p.id}')">
            <div class="provider-info">
                <span class="provider-name">${p.name}</span>
                ${p.is_primary ? '<span class="provider-badge">主模型</span>' : ''}
                <div class="provider-model">${p.model}</div>
            </div>
            <span class="provider-status ${p.api_key_set ? 'set' : 'unset'}">
                ${p.api_key_set ? '✅ 已配置' : '❌ 未配置'}
            </span>
        </div>
    `).join('');

    // 绑定点击事件
    providersListEl.querySelectorAll('.provider-item').forEach(item => {
        item.addEventListener('click', (e) => {
            if (e.target.type !== 'radio') {
                const radio = item.querySelector('input[type="radio"]');
                radio.checked = true;
                selectPrimary(item.dataset.id);
            }
        });
    });
}

// 选择主模型
function selectPrimary(id) {
    selectedPrimaryId = id;
    renderProvidersList();
}

// 添加新模型
function addNewModel() {
    const name = document.getElementById("new-model-name").value.trim();
    const model = document.getElementById("new-model-id").value.trim();
    const baseUrl = document.getElementById("new-base-url").value.trim();
    const apiKeyEnv = document.getElementById("new-api-key-env").value.trim();
    const apiKey = document.getElementById("new-api-key").value.trim();

    if (!name || !model || !baseUrl || !apiKeyEnv) {
        alert("请填写所有必填项");
        return;
    }

    // 生成唯一 id
    const id = "custom_" + Date.now();

    currentProviders.push({
        id: id,
        name: name,
        model: model,
        base_url: baseUrl,
        api_key_env: apiKeyEnv,
        api_key: apiKey,
        api_key_set: !!apiKey,
        is_primary: false,
    });

    // 清空表单
    document.getElementById("new-model-name").value = "";
    document.getElementById("new-model-id").value = "";
    document.getElementById("new-base-url").value = "";
    document.getElementById("new-api-key-env").value = "";
    document.getElementById("new-api-key").value = "";

    renderProvidersList();
}

// 保存配置
async function saveSettings() {
    if (!selectedPrimaryId) {
        alert("请选择一个主模型");
        return;
    }

    try {
        const resp = await fetch("/admin/llm-config", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                primary_id: selectedPrimaryId,
                providers: currentProviders,
            }),
        });

        if (resp.ok) {
            const data = await resp.json();
            alert(data.message || "配置已保存");
            closeSettings();
        } else {
            const err = await resp.json();
            alert("保存失败: " + (err.detail || "未知错误"));
        }
    } catch (e) {
        console.error("保存配置失败:", e);
        alert("保存失败: " + e.message);
    }
}

// 关闭设置弹窗
function closeSettings() {
    settingsModal.classList.remove("show");
}

// 点击弹窗背景关闭
settingsModal.addEventListener("click", (e) => {
    if (e.target === settingsModal) {
        closeSettings();
    }
});

// 事件绑定
document.getElementById("settings-btn").addEventListener("click", openSettings);
document.getElementById("settings-cancel-btn").addEventListener("click", closeSettings);
document.getElementById("settings-save-btn").addEventListener("click", saveSettings);
document.getElementById("add-model-btn").addEventListener("click", addNewModel);

// 审批弹窗按钮事件绑定
document.getElementById("approval-reject-btn").addEventListener("click", () => respondApproval(false));
document.getElementById("approval-allow-btn").addEventListener("click", () => respondApproval(true));

// ═══════════════════════════════════════════════════════
// 启动
// ═══════════════════════════════════════════════════════
connect();
