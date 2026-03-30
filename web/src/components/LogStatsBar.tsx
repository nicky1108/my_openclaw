// frontend/src/components/LogStatsBar.tsx
// 统计看板：展示今日 Token / LLM 平均延迟 / 工具成功率 / ERROR 数 4 个数字卡片

import { useState, useEffect } from 'react'

interface Stats {
  total_tokens: number
  llm_avg_latency_ms: number
  tool_success_rate: number
  error_count: number
}

export default function LogStatsBar() {
  const [stats, setStats] = useState<Stats | null>(null)

  useEffect(() => {
    // 组件挂载时拉取今日统计数据
    fetch('/api/logs/stats')
      .then(r => r.json())
      .then(setStats)
      .catch(() => {})
    // 每 30 秒刷新一次统计数据
    const timer = setInterval(() => {
      fetch('/api/logs/stats').then(r => r.json()).then(setStats).catch(() => {})
    }, 30_000)
    return () => clearInterval(timer)
  }, [])

  if (!stats) return <div style={{ height: 80 }} />

  // 工具成功率格式化为百分比
  const successRateStr = `${(stats.tool_success_rate * 100).toFixed(1)}%`
  // ERROR 数量超过 0 时用红色高亮
  const errorColor = stats.error_count > 0 ? '#ff4d4f' : '#52c41a'

  const cards = [
    { label: '今日 Token', value: stats.total_tokens.toLocaleString(), color: '#1677ff' },
    { label: 'LLM 平均延迟', value: `${stats.llm_avg_latency_ms}ms`, color: '#722ed1' },
    { label: '工具成功率', value: successRateStr, color: '#52c41a' },
    { label: 'ERROR 数', value: stats.error_count.toString(), color: errorColor },
  ]

  return (
    <div style={{ display: 'flex', gap: 12, marginBottom: 16 }}>
      {cards.map(card => (
        <div key={card.label} style={{
          flex: 1, padding: '12px 16px', background: '#fff',
          borderRadius: 8, boxShadow: '0 1px 4px rgba(0,0,0,0.1)'
        }}>
          <div style={{ fontSize: 12, color: '#888' }}>{card.label}</div>
          <div style={{ fontSize: 24, fontWeight: 600, color: card.color }}>{card.value}</div>
        </div>
      ))}
    </div>
  )
}
