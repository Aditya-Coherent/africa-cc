import { memo } from 'react'
import { Building2, Flame } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { CompanyPoolData } from '../types'
import { NodeRunningStatus as S } from '../types'

type Props = { data: CompanyPoolData; hovered: boolean; selected: boolean; dimmed: boolean }

const CompanyPoolNode = ({ data, hovered, selected, dimmed }: Props) => {
  const tone = data.status === S.Succeeded ? 'success' : data.status === S.Running ? 'running' : 'neutral'
  return (
    <NodeShell
      label={data.label}
      kindLabel={`${data.industry} · Companies`}
      icon={<Building2 size={16} />}
      tone={tone}
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
    >
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {data.enriched > 0 && <span className="pc-chip tone-success">{data.enriched} enriched</span>}
        {data.in_progress > 0 && <span className="pc-chip tone-running">{data.in_progress} running</span>}
        {data.failed > 0 && <span className="pc-chip tone-failed">{data.failed} failed</span>}
        {/* Consistent top-row chip when nothing enriched but companies were
            identified — keeps every pool card visually aligned. */}
        {data.enriched === 0 && data.in_progress === 0 && data.failed === 0 && data.total > 0 && (
          <span className="pc-chip tone-neutral">{data.total} identified</span>
        )}
      </div>
      {data.high_readiness > 0 && (
        <div className="pc-stat-row" style={{ color: 'var(--pc-warn)' }}>
          <Flame size={11} />
          <span><b style={{ color: 'var(--pc-warn)' }}>{data.high_readiness}</b> high readiness</span>
        </div>
      )}
      {data.sample_companies && data.sample_companies.length > 0 ? (
        // Real enriched company mini-cards — appear as companies finish enrichment
        <div className="pc-inline-list">
          {data.sample_companies.map((c, i) => (
            <div key={i} className="pc-inline-row" style={{ alignItems: 'flex-start', gap: 6, padding: '2px 0' }}>
              <Building2 size={10} style={{ opacity: 0.6, flexShrink: 0, marginTop: 2 }} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <span className="pc-inline-name" style={{ fontWeight: 600 }}>{c.company_name}</span>
                {c.headquarters && (
                  <span style={{ opacity: 0.55, fontSize: 9, display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {c.headquarters}
                  </span>
                )}
              </div>
              {c.buying_readiness === 'high' && <Flame size={9} style={{ color: 'var(--pc-warn)', flexShrink: 0, marginTop: 2 }} />}
            </div>
          ))}
          {data.enriched > data.sample_companies.length && (
            <div className="pc-inline-more">+{data.enriched - data.sample_companies.length} more enriched</div>
          )}
          {data.in_progress > 0 && (
            <div className="pc-inline-row pc-inline-skeleton">
              <Building2 size={10} style={{ opacity: 0.4, flexShrink: 0 }} />
              <span className="pc-inline-name pc-shimmer-text">{data.in_progress} enriching…</span>
            </div>
          )}
          {data.total > data.enriched + data.in_progress && (
            <div className="pc-inline-more">+{data.total - data.enriched - data.in_progress} pending</div>
          )}
        </div>
      ) : data.total > 0 && data.status === S.Succeeded ? (
        // Phase finished but this industry never got enriched
        <div className="pc-empty-summary">
          <Building2 size={14} style={{ opacity: 0.4 }} />
          <div className="pc-empty-text">
            <div className="pc-empty-title">{data.total} companies discovered</div>
            <div className="pc-empty-sub">Not enriched in this run</div>
          </div>
        </div>
      ) : data.total > 0 ? (
        // Nothing enriched yet — show shimmer placeholder rows
        <div className="pc-inline-list">
          {Array.from({ length: Math.min(data.total, 5) }).map((_, i) => (
            <div key={i} className="pc-inline-row pc-inline-skeleton">
              <Building2 size={10} style={{ opacity: 0.4, flexShrink: 0 }} />
              <span className="pc-inline-name pc-shimmer-text">enriching…</span>
            </div>
          ))}
          {data.total > 5 && (
            <div className="pc-inline-more">+{data.total - 5} more pending</div>
          )}
        </div>
      ) : null}
    </NodeShell>
  )
}

export default memo(CompanyPoolNode)
