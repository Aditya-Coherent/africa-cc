import { memo } from 'react'
import { Send, Search, Mail, Inbox, Zap } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { AutochainData } from '../types'

type Props = { data: AutochainData; hovered: boolean; selected: boolean; dimmed: boolean }

const AutochainNode = ({ data, hovered, selected, dimmed }: Props) => {
  const s = data.state
  const total = Math.max(s.total, 1)
  const researchPct = Math.round((s.researched / total) * 100)
  const emailPct = Math.round((s.emails_generated / total) * 100)
  const tone = s.degraded ? 'warn' : s.active ? 'running' : 'success'
  const batchSize = 25
  const skippedOutreach = s.degraded && s.researched === 0 && s.emails_generated === 0
  return (
    <NodeShell
      label="Auto-Outreach"
      kindLabel="Autochain"
      icon={<Send size={16} />}
      tone={tone}
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
    >
      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
        {s.active && <span className="pc-chip tone-running">running</span>}
        {!s.active && s.researched > 0 && <span className="pc-chip tone-success">complete</span>}
        {s.throttled && <span className="pc-chip tone-warn"><Zap size={9} style={{ marginRight: 2 }} />throttled</span>}
        {s.degraded && <span className="pc-chip tone-warn">degraded</span>}
      </div>

      {skippedOutreach ? (
        <>
          <p style={{ fontSize: 12, lineHeight: 1.45, color: 'var(--pc-text-2)', margin: 0 }}>
            <b style={{ color: 'var(--pc-text)' }}>{s.total} leads</b> from the run connect to this step. The zeroes below are normal when auto-outreach
            has not run yet.
          </p>
          {s.skip_reason && (
            <p style={{ fontSize: 11, lineHeight: 1.4, color: 'var(--pc-text-muted)', margin: 0 }}>
              {s.skip_reason}
            </p>
          )}
        </>
      ) : null}

      <div className="pc-ac-row" style={skippedOutreach ? { opacity: 0.55 } : undefined}>
        <Search size={11} />
        <span className="pc-ac-label">Research</span>
        <span className="pc-ac-count"><b>{s.researched}</b>/{s.total}</span>
      </div>
      <div className="pc-progress-track">
        <div className="pc-progress-fill" style={{ width: `${researchPct}%` }} />
      </div>

      <div className="pc-ac-row" style={skippedOutreach ? { opacity: 0.55 } : undefined}>
        <Mail size={11} />
        <span className="pc-ac-label">Drafts</span>
        <span className="pc-ac-count"><b>{s.emails_generated}</b>/{s.total}</span>
      </div>
      <div className="pc-progress-track">
        <div className="pc-progress-fill fill-info" style={{ width: `${emailPct}%` }} />
      </div>

      <div className="pc-ac-row" style={{ marginTop: 2, ...(skippedOutreach ? { opacity: 0.55 } : {}) }}>
        <Inbox size={11} />
        <span className="pc-ac-label">Batches</span>
        <span className="pc-ac-count">
          <b>{s.batches_queued}</b> · {batchSize}/batch
        </span>
      </div>
    </NodeShell>
  )
}

export default memo(AutochainNode)
