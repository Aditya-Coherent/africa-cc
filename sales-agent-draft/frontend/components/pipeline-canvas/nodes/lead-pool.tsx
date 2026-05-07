import { memo } from 'react'
import { Users, Target, User } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { LeadPoolData } from '../types'

type Props = { data: LeadPoolData; hovered: boolean; selected: boolean; dimmed: boolean }

const TYPE_TONE: Record<string, 'success' | 'failed' | 'warn' | 'info'> = {
  opportunity: 'success',
  risk: 'failed',
  pain: 'warn',
  intelligence: 'info',
}

const LeadPoolNode = ({ data, hovered, selected, dimmed }: Props) => {
  const confidencePct = Math.round(data.avg_confidence * 100)
  return (
    <NodeShell
      label={data.label}
      kindLabel="Lead Pool"
      icon={<Users size={16} />}
      tone="warn"
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
      hugContent
    >
      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
        {Object.entries(data.by_type)
          .filter(([, n]) => n > 0)
          .map(([t, n]) => (
            <span key={t} className={`pc-chip tone-${TYPE_TONE[t] || 'neutral'}`}>{t} {n}</span>
          ))}
      </div>
      <div className="pc-stat-row">
        <Target size={11} />
        <span>Avg confidence</span>
        <span style={{ marginLeft: 'auto' }}><b>{confidencePct}%</b></span>
      </div>
      <div className="pc-progress-track">
        <div className="pc-progress-fill fill-warn" style={{ width: `${confidencePct}%` }} />
      </div>
      <div className="pc-stat-row" style={{ gap: 10 }}>
        <span>Hop 1: <b>{data.hop1}</b></span>
        <span>Hop 2: <b>{data.hop2}</b></span>
      </div>
      {data.sample_leads && data.sample_leads.length > 0 ? (
        <div className="pc-inline-list">
          {data.sample_leads.map((l, i) => {
            const initials = l.name.split(' ').map(p => p[0]).filter(Boolean).slice(0, 2).join('').toUpperCase()
            const conf = Math.round(l.confidence * 100)
            return (
              <div key={i} className="pc-lead-row">
                <span className="pc-avatar">{initials}</span>
                <div className="pc-lead-meta">
                  <span className="pc-lead-name">{l.name}</span>
                  <span className="pc-lead-role">{l.role}{l.company ? ` · ${l.company}` : ''}</span>
                </div>
                <span className="pc-conf-badge" data-tone={conf >= 75 ? 'high' : conf >= 50 ? 'mid' : 'low'}>{conf}%</span>
              </div>
            )
          })}
          {data.total > data.sample_leads.length && (
            <div className="pc-inline-more">+{data.total - data.sample_leads.length} more leads</div>
          )}
        </div>
      ) : (
        <div className="pc-inline-list">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="pc-inline-row pc-inline-skeleton">
              <User size={10} style={{ opacity: 0.4, flexShrink: 0 }} />
              <span className="pc-inline-name pc-shimmer-text">awaiting enrichment…</span>
            </div>
          ))}
        </div>
      )}
    </NodeShell>
  )
}

export default memo(LeadPoolNode)
