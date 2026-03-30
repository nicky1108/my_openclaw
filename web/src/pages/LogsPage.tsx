// frontend/src/pages/LogsPage.tsx
// 日志分析页主组件：整合统计看板 + 过滤栏 + 日志列表

import { useState, useEffect, useRef, useCallback } from 'react'
import LogStatsBar from '../components/LogStatsBar'
import LogFilterBar from '../components/LogFilterBar'
import LogList from '../components/LogList'

// 日志条目的数据类型（与后端 JSONL 字段对应）
export interface LogEntry {
  ts: number | string   // Unix 时间戳或 ISO 字符串
  level: string         // DEBUG / INFO / WARNING / ERROR / CRITICAL
  module: string        // llm / tool / session / channel
  event: string         // 事件名称
  session_id?: string   // 会话 ID（可选）
  model?: string        // LLM 模型名（可选）
  latency_ms?: number   // 响应延迟（可选）
  input_tokens?: number
  output_tokens?: number
  tool_name?: string
  result_ok?: boolean
  channel?: string
  [key: string]: unknown // 允许任意扩展字段
}

// 过滤条件类型
export interface LogFilter {
  module: string
  level: string
  session_id: string
  keyword: string
  timeRange: 'today' | '1h' | '24h' | 'custom'
}

export default function LogsPage() {
  // 日志条目列表
  const [entries, setEntries] = useState<LogEntry[]>([])
  // 是否处于实时模式（WebSocket 实时接收）
  const [liveMode, setLiveMode] = useState(true)
  // 过滤条件
  const [filter, setFilter] = useState<LogFilter>({
    module: '', level: '', session_id: '', keyword: '', timeRange: 'today'
  })
  // 加载状态
  const [loading, setLoading] = useState(false)
  // WebSocket 实例引用
  const wsRef = useRef<WebSocket | null>(null)

  // 历史日志查询：根据 filter 调用 GET /api/logs
  const fetchLogs = useCallback(async () => {
    setLoading(true)
    const params = new URLSearchParams()
    if (filter.module) params.set('module', filter.module)
    if (filter.level) params.set('level', filter.level)
    if (filter.session_id) params.set('session_id', filter.session_id)
    if (filter.keyword) params.set('keyword', filter.keyword)
    // 根据 timeRange 计算时间范围
    const now = new Date()
    if (filter.timeRange === 'today') {
      const start = new Date(now); start.setHours(0,0,0,0)
      params.set('start', start.toISOString())
    } else if (filter.timeRange === '1h') {
      params.set('start', new Date(now.getTime() - 3600_000).toISOString())
    } else if (filter.timeRange === '24h') {
      params.set('start', new Date(now.getTime() - 86400_000).toISOString())
    }
    params.set('limit', '200')
    try {
      const res = await fetch(`/api/logs?${params}`)
      const data = await res.json()
      // 替换列表内容（历史查询是全量替换，不是追加）
      setEntries(data.entries || [])
    } finally {
      setLoading(false)
    }
  }, [filter])

  // 实时模式：建立 WebSocket 连接
  useEffect(() => {
    if (!liveMode) {
      // 退出实时模式时关闭 WebSocket
      wsRef.current?.close()
      wsRef.current = null
      return
    }
    // 建立 /ws/logs 连接
    const ws = new WebSocket(`ws://${location.host}/ws/logs`)
    wsRef.current = ws
    ws.onmessage = (e) => {
      try {
        const entry: LogEntry = JSON.parse(e.data)
        // 新日志追加到列表顶部（最新在前）
        setEntries(prev => [entry, ...prev].slice(0, 500)) // 最多保留 500 条
      } catch { /* 忽略解析异常 */ }
    }
    ws.onclose = () => {
      // WebSocket 断开时自动切换到历史模式
      setLiveMode(false)
    }
    return () => ws.close() // 组件卸载时关闭连接
  }, [liveMode])

  // 历史模式下，过滤条件变化时自动重新查询
  useEffect(() => {
    if (!liveMode) fetchLogs()
  }, [liveMode, filter, fetchLogs])

  // 切换实时/历史模式
  const handleToggleLive = () => {
    if (liveMode) {
      // 切换到历史模式：关闭 WS，立即查询
      setLiveMode(false)
    } else {
      // 切换到实时模式：清空列表，建立 WS
      setEntries([])
      setLiveMode(true)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: '16px' }}>
      {/* 统计看板 */}
      <LogStatsBar />
      {/* 过滤栏 */}
      <LogFilterBar
        filter={filter}
        liveMode={liveMode}
        onFilterChange={setFilter}
        onToggleLive={handleToggleLive}
      />
      {/* 日志列表 */}
      <LogList entries={entries} loading={loading} />
    </div>
  )
}
