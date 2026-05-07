import { memo } from 'react'
import { Search, FileText, Compass, Building2, TrendingUp, Activity } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { IndustryScanData } from '../types'
import { NodeRunningStatus as S } from '../types'

type Props = { data: IndustryScanData; hovered: boolean; selected: boolean; dimmed: boolean }

const fmt = (n: number) => n.toLocaleString('en-IN')

const IndustryScanNode = ({ data, hovered, selected, dimmed }: Props) => {
  const tone = data.status === S.Succeeded ? 'success' : 'running'
  return (
    <NodeShell
      label={data.industry}
      kindLabel="Industry Scan"
      icon={<Compass size={16} />}
      tone={tone}
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
    >
      {data.searches > 0 && (
        <div className="pc-stat-row">
          <Search size={11} />
          <span><b>{fmt(data.searches)}</b> searches</span>
        </div>
      )}
      {data.articles > 0 && (
        <div className="pc-stat-row">
          <FileText size={11} />
          <span><b>{fmt(data.articles)}</b> articles read</span>
        </div>
      )}
      {data.recent_articles > 0 && (
        <div className="pc-stat-row" style={{ color: 'var(--pc-text-muted)' }}>
          <span style={{ marginLeft: 19 }}>{fmt(data.recent_articles)} recent (last 6 mo)</span>
        </div>
      )}
      {data.companies > 0 && (
        <div className="pc-stat-row">
          <Building2 size={11} />
          <span><b>{fmt(data.companies)}</b> companies identified</span>
        </div>
      )}
      {data.trends > 0 && (
        <div className="pc-stat-row">
          <TrendingUp size={11} />
          <span><b>{data.trends}</b> trends spotted</span>
        </div>
      )}
      {data.searches === 0 && data.articles === 0 && data.companies === 0 && data.trends === 0 && (
        <div className="pc-stat-row" style={{ color: 'var(--pc-text-muted)' }}>
          <Activity size={11} />
          <span>Scanning…</span>
        </div>
      )}
      {(data.trend_titles && data.trend_titles.length > 0) ? (
        <div className="pc-inline-list">
          {data.trend_titles.slice(0, 4).map((t, i) => (
            <div key={i} className="pc-inline-row">
              <TrendingUp size={10} style={{ opacity: 0.6, flexShrink: 0, color: 'var(--pc-warn)' }} />
              <span className="pc-inline-name">{t}</span>
            </div>
          ))}
          {data.trend_titles.length > 4 && (
            <div className="pc-inline-more">+{data.trend_titles.length - 4} more trends</div>
          )}
        </div>
      ) : data.trends > 0 ? (
        <div className="pc-inline-list">
          {Array.from({ length: Math.min(data.trends, 3) }).map((_, i) => (
            <div key={i} className="pc-inline-row pc-inline-skeleton">
              <Activity size={10} style={{ opacity: 0.4, flexShrink: 0 }} />
              <span className="pc-inline-name pc-shimmer-text">analyzing trend {i + 1}…</span>
            </div>
          ))}
        </div>
      ) : null}
    </NodeShell>
  )
}

export default memo(IndustryScanNode)
