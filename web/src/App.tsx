// App.tsx — 应用主入口组件
// Upgrade43C：整合所有视图，增加侧边栏导航
// Upgrade45B：增加安装向导（首次使用引导）
// 不再使用 React Router，改用 state 控制视图切换

import { useState, useEffect } from "react";                   // React hooks
import OverviewDashboard from "./views/OverviewDashboard";  // Overview 仪表盘视图
import SessionsList from "./views/SessionsList";            // Sessions 历史列表视图
import ChatView from "./views/ChatView";                    // Chat 聊天视图
import SkillsManager from "./views/SkillsManager";          // Skills 管理视图
import CronManager from "./views/CronManager";              // Cron 定时任务管理视图
import UsageChart from "./views/UsageChart";                // Usage 统计图表视图
import LLMSettings from "./views/LLMSettings";              // LLM 模型管理视图（Upgrade 43D）
import ChannelSettings from "./views/ChannelSettings";      // Channel 渠道配置视图（Upgrade 43D）
import SetupWizard from "./views/SetupWizard"
import LogsPage from "./pages/LogsPage"  // Step 77：日志分析页;              // 安装向导（Upgrade 45B）

// 导航菜单项定义（id / label / emoji 图标）
const NAV_ITEMS = [
  { id: "chat", label: "对话", emoji: "\u{1F4AC}" },         // 对话气泡图标（默认入口）
  { id: "overview", label: "概览", emoji: "\u{1F3E0}" },      // 房子图标
  { id: "sessions", label: "历史", emoji: "\u{1F4D1}" },      // 笔记本图标
  { id: "skills", label: "Skills", emoji: "\u{1F50C}" },      // 插头图标
  { id: "crons", label: "定时任务", emoji: "\u{23F0}" },      // 闹钟图标
  { id: "usage", label: "用量统计", emoji: "\u{1F4CA}" },
  { id: "logs", label: "日志", emoji: "\u{1F4CB}" },     // 图表图标
  // ── 设置分组（Upgrade 43D 新增）──
  { id: "settings_llm", label: "LLM 模型", emoji: "\u{1F916}" },     // 机器人图标
  { id: "settings_channels", label: "渠道配置", emoji: "\u{1F4E1}" }, // 卫星天线图标
];

// 消息类型定义（从 ChatView 提取，用于状态管理）
interface ChatMessage {
  role: "user" | "assistant" | "system" | "tool_call" | "approval";
  content: string;
  toolName?: string;
  toolArgs?: Record<string, unknown>;
  toolResult?: string;
  // 审批消息专用字段
  approvalId?: string;
  command?: string;
  explanation?: string;
  approved?: boolean | null;
}

// 应用主组件
export default function App() {
  // 当前激活的视图 id（默认聊天界面）
  const [activeView, setActiveView] = useState("chat");
  // 当前选中的 Session ID（Chat 视图使用，默认创建一个）
  const [selectedSession, setSelectedSession] = useState<string | null>(crypto.randomUUID());
  // Upgrade45B：初始配置是否完成（null=检查中，false=需要向导，true=正常使用）
  const [setupComplete, setSetupComplete] = useState<boolean | null>(null);

  // Upgrade45C：持久化对话状态，避免导航切换时丢失
  // 每个 sessionId 对应的消息列表和处理状态
  const [sessionMessages, setSessionMessages] = useState<Record<string, ChatMessage[]>>({});
  const [sessionProcessing, setSessionProcessing] = useState<Record<string, boolean>>({});

  // Upgrade45B：启动时检查配置是否完整
  useEffect(() => {
    fetch("/api/setup/status")                              // 请求配置状态接口
      .then((r) => r.json())                                // 解析 JSON
      .then((data) => setSetupComplete(data.setup_complete))  // 设置配置状态
      .catch(() => setSetupComplete(true));                  // 网络失败时不阻塞正常使用
  }, []);

  // Upgrade45B：配置未完成时显示安装向导
  if (setupComplete === false) {
    return <SetupWizard onComplete={() => setSetupComplete(true)} />;
  }
  // Upgrade45B：检查中显示加载状态
  if (setupComplete === null) {
    return (
      <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", color: "#9ca3af" }}>
        加载中...
      </div>
    );
  }

  // 创建新会话：生成 UUID 并直接进入 Chat 视图
  function handleNewSession() {
    const newSessionId = crypto.randomUUID();  // 生成唯一 session ID
    setSelectedSession(newSessionId);          // 设置选中状态，触发 ChatView 渲染
  }

  // 根据 activeView 和 selectedSession 渲染对应视图
  function renderView() {
    // 默认显示 Chat 视图（直接进入对话界面）
    if (activeView === "chat" && selectedSession) {
      return (
        <ChatView
          sessionId={selectedSession}
          onBack={() => setActiveView("overview")}           // 返回概览页面
          // Upgrade45C：传递持久化状态和更新函数
          initialMessages={sessionMessages[selectedSession] || []}
          initialProcessing={sessionProcessing[selectedSession] || false}
          onMessagesChange={(msgs) => setSessionMessages(prev => ({ ...prev, [selectedSession]: msgs }))}
          onProcessingChange={(processing) => setSessionProcessing(prev => ({ ...prev, [selectedSession]: processing }))}
        />
      );
    }
    // 其他视图
    switch (activeView) {
      case "overview":
        return <OverviewDashboard />;
      case "sessions":
        return (
          <SessionsList
            onSelectSession={(id) => {
              setSelectedSession(id);                        // 设置选中的会话
              setActiveView("chat");                         // 切换到聊天视图
            }}
            onNewSession={handleNewSession}                   // 新建对话按钮
          />
        );
      case "skills":
        return <SkillsManager />;
      case "crons":
        return <CronManager />;
      case "usage":
        return <UsageChart />;
      // Step 77：日志分析页
      case "logs":
        return <LogsPage />;
      // ── 设置分组视图（Upgrade 43D 新增）──
      case "settings_llm":
        return <LLMSettings />;
      case "settings_channels":
        return <ChannelSettings />;
      default:
        // 默认返回聊天视图
        return selectedSession ? (
          <ChatView
            sessionId={selectedSession}
            onBack={() => setActiveView("overview")}
            // Upgrade45C：传递持久化状态和更新函数
            initialMessages={sessionMessages[selectedSession] || []}
            initialProcessing={sessionProcessing[selectedSession] || false}
            onMessagesChange={(msgs) => setSessionMessages(prev => ({ ...prev, [selectedSession]: msgs }))}
            onProcessingChange={(processing) => setSessionProcessing(prev => ({ ...prev, [selectedSession]: processing }))}
          />
        ) : (
          <OverviewDashboard />
        );
    }
  }

  return (
    <div style={styles.app}>
      {/* 左侧导航栏 */}
      <nav style={styles.sidebar}>
        {/* Logo / 项目名称 */}
        <div style={styles.logo}>
          {"\u{1F916}"} my_openclaw
        </div>

        {/* 新建对话按钮（突出显示） */}
        <button style={styles.newChatBtn} onClick={handleNewSession}>
          + 新建对话
        </button>

        {/* 导航菜单项 */}
        {NAV_ITEMS.map((item) => {
          // 在"用量统计"和"LLM 模型"之间添加分割线
          const showDivider = item.id === "settings_llm";
          // 判断是否当前选中（聊天视图特殊处理）
          const isActive = activeView === item.id;
          
          return (
            <div key={item.id}>
              {showDivider && <hr style={styles.divider} />}
              <button
                style={{
                  ...styles.navItem,                          // 基础样式
                  // 当前选中项高亮
                  ...(isActive ? styles.navItemActive : {}),
                }}
                onClick={() => {
                  setActiveView(item.id);                     // 切换到目标视图
                  // 点击"对话"时如果没有选中会话，创建一个新会话
                  if (item.id === "chat" && !selectedSession) {
                    setSelectedSession(crypto.randomUUID());
                  }
                }}
              >
                <span style={styles.navEmoji}>{item.emoji}</span>
                <span>{item.label}</span>
              </button>
            </div>
          );
        })}
      </nav>

      {/* 右侧主内容区 */}
      <main style={styles.main}>
        {renderView()}
      </main>
    </div>
  );
}

// 内联样式定义
const styles: Record<string, React.CSSProperties> = {
  app: {
    display: "flex",                          // 水平排列（侧边栏 + 主内容）
    height: "100vh",                          // 占满视口高度
    backgroundColor: "#f9fafb",               // 浅灰背景
  },
  sidebar: {
    width: "200px",                           // 侧边栏宽度
    backgroundColor: "#ffffff",               // 白色背景
    borderRight: "1px solid #e5e7eb",         // 右侧边框
    display: "flex",                          // 弹性布局
    flexDirection: "column",                  // 垂直排列
    padding: "16px 0",                        // 上下内边距
    flexShrink: 0,                            // 不被压缩
  },
  logo: {
    padding: "12px 20px",                     // 内边距
    fontSize: "16px",                         // 字号
    fontWeight: "bold",                       // 粗体
    color: "#1f2937",                         // 深色文字
    marginBottom: "8px",                      // 下边距
  },
  newChatBtn: {
    margin: "8px 12px 16px 12px",             // 外边距
    padding: "12px 16px",                     // 内边距
    fontSize: "14px",                         // 字号
    fontWeight: "600",                        // 粗体
    color: "#ffffff",                         // 白色文字
    backgroundColor: "#3b82f6",               // 蓝色背景
    border: "none",                           // 无边框
    borderRadius: "8px",                      // 圆角
    cursor: "pointer",                        // 手型指针
    textAlign: "center" as const,             // 居中
  },
  navItem: {
    display: "flex",                          // 水平排列
    alignItems: "center",                     // 垂直居中
    gap: "8px",                               // 图标与文字间距
    margin: "2px 12px",                       // 外边距
    padding: "10px 16px",                     // 内边距
    fontSize: "14px",                         // 字号
    color: "#4b5563",                         // 深灰色文字
    backgroundColor: "transparent",           // 透明背景
    border: "none",                           // 无边框
    borderRadius: "8px",                      // 圆角
    cursor: "pointer",                        // 手型指针
    textAlign: "left" as const,               // 左对齐
    transition: "background-color 0.15s",     // 背景色过渡动画
  },
  navItemActive: {
    backgroundColor: "#eff6ff",               // 浅蓝背景（选中状态）
    color: "#2563eb",                         // 蓝色文字
    fontWeight: "500",                        // 中等粗体
  },
  navEmoji: {
    fontSize: "16px",                         // emoji 字号
  },
  divider: {
    margin: "8px 12px",                       // 分割线上下外边距
    border: "none",                           // 无边框
    borderTop: "1px solid #e5e7eb",           // 顶部细线
  },
  main: {
    flex: 1,                                  // 占据剩余空间
    overflow: "auto",                         // 溢出可滚动
  },
};
