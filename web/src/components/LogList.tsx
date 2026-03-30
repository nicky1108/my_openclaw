// frontend/src/components/LogList.tsx
// 日志列表：展示日志条目，支持展开详情，ERROR 行高亮红色

import { useState } from 'react'
import { type LogEntry } from '../pages/LogsPage'

interface Props {
  entries: LogEntry[]
  loading: boolean
}

// 日志级别对应的颜色
const LEVEL_COLOR: Record<string, string> = {
  DEBUG: '#8c8c8c',
  INFO: '#1677ff',
  WARNING: '#faad14',
  ERROR: '#ff4d4f',
  CRITICAL: '#cf1322',
}

// 格式化时间戳（兼容 Unix 数字和 ISO 字符串两种格式）
function formatTs(ts: number | string): string {
  const d = typeof ts === 'number' ? new Date(ts * 1000) : new Date(ts)
  return d.toLocaleTimeString('zh-CN', { hour12: false })
}

export default function LogList({ entries, loading }: Props) {
  // 当前展开的日志条目 index（-1 表示无）
  const [expandedIdx, setExpandedIdx] = useState<number>(-1)

  if (loading) return <div style={{ padding: 16, color: '#888' }}>加载中...</div>
  if (entries.length === 0) return <div style={{ padding: 16, color: '#888' }}>暂无日志</div>

  return (
    <div style={{ flex: 1, overflowY: 'auto', fontFamily: 'monospace', fontSize: 13 }}>
      {entries.map((entry, idx) => {
        const isError = entry.level === 'ERROR' || entry.level === 'CRITICAL'
        const isExpanded = expandedIdx === idx
        return (
          <div
            key={idx}
            onClick={() => setExpandedIdx(isExpanded ? -1 : idx)}
            style={{
              padding: '4px 8px',
              cursor: 'pointer',
              borderBottom: '1px solid #f0f0f0',
              // ERROR 行整体背景浅红色高亮
              background: isError ? '#fff1f0' : (idx % 2 === 0 ? '#fafafa' : '#fff'),
              borderLeft: isError ? '3px solid #ff4d4f' : '3px solid transparent',
            }}
          >
            {/* 日志摘要行 */}
            <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
              <span style={{ color: '#888', minWidth: 70 }}>{formatTs(entry.ts)}</span>
              <span style={{ color: LEVEL_COLOR[entry.level] || '#333', minWidth: 60, fontWeight: 500 }}>
                {entry.level}
              </span>
              <span style={{ color: '#722ed1', minWidth: 70 }}>{entry.module}</span>
              <span style={{ color: '#333', flex: 1 }}>{entry.event}</span>
              {/* 附加快速信息：session / 工具名 / 延迟 */}
              {entry.session_id && (
                <span style={{ color: '#1677ff', fontSize: 11 }}>{entry.session_id}</span>
              )}
              {entry.tool_name && (
                <span style={{ color: '#52c41a', fontSize: 11 }}>{entry.tool_name}</span>
              )}
              {entry.latency_ms !== undefined && (
                <span style={{ color: '#888', fontSize: 11 }}>{entry.latency_ms}ms</span>
              )}
            </div>
            {/* 展开详情：完整 JSON + 跳转按钮 */}
            {isExpanded && (
              <div style={{
                marginTop: 8, padding: 12, background: '#f6f8fa',
                borderRadius: 4, position: 'relative'
              }}>
                <pre style={{ margin: 0, fontSize: 12, overflow: 'auto' }}>
                  {JSON.stringify(entry, null, 2)}
                </pre>
                {/* Session 关联跳转按钮 */}
                {entry.session_id && (
                  <a
                    href={`/sessions/${entry.session_id}`}
                    onClick={e => e.stopPropagation()} // 阻止触发收起
                    style={{
                      display: 'inline-block', marginTop: 8,
                      padding: '2px 10px', background: '#1677ff',
                      color: '#fff', borderRadius: 4, fontSize: 12,
                      textDecoration: 'none'
                    }}
                  >
                    跳转到此 Session →
                  </a>
                )}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
