import { memo } from 'react'
import { Workflow, TrendingUp, Building2, Users, Clock, Newspaper } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { RootHubData } from '../types'

type Props = { data: RootHubData; hovered: boolean; selected: boolean; dimmed: boolean }

const formatStep = (raw: string | undefined): string => {
  if (!raw) return 'Idle'
  return raw
    .replace(/_/g, ' ')
    .replace(/\b\w/g, c => c.toUpperCase())
}

const formatRuntime = (ms: number): string => {
  const total = Math.floor(ms / 1000)
  const m = Math.floor(total / 60)
  const s = total % 60
  return m > 0 ? `${m}m ${s}s` : `${s}s`
}

const formatCost = (inr: number): string => {
  if (inr >= 1000) return `₹${(inr / 1000).toFixed(1)}k`
  return `₹${Math.round(inr)}`
}

const fmtNum = (n: number): string => {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`
  return n.toLocaleString('en-IN')
}

const RootHubNode = ({ data, hovered, selected, dimmed }: Props) => {
  return (
    <NodeShell
      label="Pipeline Run"
      kindLabel={data.mode ? data.mode.replace(/_/g, ' ') : 'pipeline'}
      icon={<Workflow size={16} />}
      tone="running"
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
      showTargetHandle={false}
      metaBadge={
        <span className="pc-cost-pill" title="Cost in INR">
          {formatCost(data.cost_inr)}
        </span>
      }
    >
      <div className="pc-hub-step">
        <span className="pc-hub-step-label">{formatStep(data.current_step)}</span>
        <span className="pc-hub-step-time">
          <Clock size={10} />
          {formatRuntime(data.runtime_ms || 0)}
        </span>
      </div>

      <div className="pc-hub-progress">
        <div className="pc-progress-track pc-progress-track-tall">
          <div
            className="pc-progress-fill"
            style={{ width: `${data.progress_pct}%` }}
          />
        </div>
        <span className="pc-hub-progress-pct">{data.progress_pct}%</span>
      </div>

      {/* Article count — shown during collect/scrape/embed/cluster steps */}
      {data.articles_count > 0 && data.trends_count === 0 && (
        <div className="pc-stat-row" style={{ fontSize: 11, color: 'var(--pc-text-2)', marginBottom: 2 }}>
          <Newspaper size={11} style={{ color: 'var(--pc-info)', flexShrink: 0 }} />
          <span><b style={{ color: 'var(--pc-text)' }}>{fmtNum(data.articles_count)}</b> articles collected</span>
        </div>
      )}

      <div className="pc-hub-tiles">
        {data.articles_count > 0 && data.trends_count > 0 && (
          <div className="pc-hub-tile">
            <div className="pc-hub-tile-icon" style={{ color: 'var(--pc-info)' }}>
              <Newspaper size={12} />
            </div>
            <div className="pc-hub-tile-num">{fmtNum(data.articles_count)}</div>
            <div className="pc-hub-tile-label">articles</div>
          </div>
        )}
        <div className="pc-hub-tile">
          <div className="pc-hub-tile-icon">
            <TrendingUp size={12} />
          </div>
          <div className="pc-hub-tile-num">{fmtNum(data.trends_count)}</div>
          <div className="pc-hub-tile-label">trends</div>
        </div>
        <div className="pc-hub-tile">
          <div className="pc-hub-tile-icon">
            <Building2 size={12} />
          </div>
          <div className="pc-hub-tile-num">{fmtNum(data.companies_count)}</div>
          <div className="pc-hub-tile-label">companies</div>
        </div>
        <div className="pc-hub-tile">
          <div className="pc-hub-tile-icon">
            <Users size={12} />
          </div>
          <div className="pc-hub-tile-num">{fmtNum(data.leads_count)}</div>
          <div className="pc-hub-tile-label">leads</div>
        </div>
      </div>
    </NodeShell>
  )
}

export default memo(RootHubNode)
