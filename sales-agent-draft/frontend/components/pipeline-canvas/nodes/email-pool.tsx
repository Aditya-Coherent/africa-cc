import { memo } from 'react'
import { Mail } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { EmailPoolData } from '../types'

type Props = { data: EmailPoolData; hovered: boolean; selected: boolean; dimmed: boolean }

const EmailPoolNode = ({ data, hovered, selected, dimmed }: Props) => (
  <NodeShell
    label={data.label}
    kindLabel="Email Drafts"
    icon={<Mail size={16} />}
    tone="info"
    status={data.status}
    width={data.width}
    height={data.height}
    hovered={hovered}
    selected={selected}
    dimmed={dimmed}
    hugContent
  >
    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
      {data.drafted > 0 && <span className="pc-chip tone-success">{data.drafted} drafted</span>}
      {data.pending > 0 && <span className="pc-chip tone-running">{data.pending} pending</span>}
      {data.failed > 0 && <span className="pc-chip tone-failed">{data.failed} failed</span>}
    </div>
    {data.sample_emails && data.sample_emails.length > 0 ? (
      <div className="pc-inline-list">
        {data.sample_emails.map((e, i) => {
          const initials = e.to.split(' ').map(p => p[0]).filter(Boolean).slice(0, 2).join('').toUpperCase()
          return (
            <div key={i} className="pc-email-row">
              <span className="pc-avatar pc-avatar-sm">{initials}</span>
              <div className="pc-email-meta">
                <span className="pc-email-to">to {e.to}</span>
                <span className="pc-email-subject">{e.subject}</span>
              </div>
              <span className={`pc-email-status pc-email-status-${e.status === 'succeeded' ? 'ok' : e.status === 'running' ? 'run' : 'wait'}`} />
            </div>
          )
        })}
        {data.total > data.sample_emails.length && (
          <div className="pc-inline-more">+{data.total - data.sample_emails.length} more drafts</div>
        )}
      </div>
    ) : (data.lead_feed_count != null && data.lead_feed_count > 0) ? (
      <div className="pc-email-pool-staged" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div className="pc-stat-row" style={{ fontSize: 12, margin: 0 }}>
          <span style={{ color: 'var(--pc-text-2)' }}>Leads from the run available for this step</span>
          <b style={{ color: 'var(--pc-text)', fontVariantNumeric: 'tabular-nums' }}>
            {data.lead_feed_count.toLocaleString('en-IN')}
          </b>
        </div>
        <div
          className="pc-stat-row"
          style={{ fontSize: 11, color: 'var(--pc-text-muted)', lineHeight: 1.45, alignItems: 'flex-start' }}
        >
          <Mail size={12} style={{ flexShrink: 0, opacity: 0.5, marginTop: 1 }} />
          <span>
            No draft rows in the recording; they appear here only after auto-outreach writes emails.
          </span>
        </div>
      </div>
    ) : (
      <p style={{ fontSize: 11, lineHeight: 1.5, color: 'var(--pc-text-muted)', margin: 0 }}>
        No draft activity in this run yet.
      </p>
    )}
  </NodeShell>
)

export default memo(EmailPoolNode)
