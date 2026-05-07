import { memo } from 'react'
import { Building2 } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { CompanyEnrichedData } from '../types'

type Props = { data: CompanyEnrichedData; hovered: boolean; selected: boolean; dimmed: boolean }

const READINESS_TONE: Record<string, 'success' | 'warn' | 'neutral'> = {
  high: 'success',
  medium: 'warn',
  low: 'neutral',
}

const CompanyEnrichedNode = ({ data, hovered, selected, dimmed }: Props) => {
  const c = data.company
  const tone = READINESS_TONE[c.buying_readiness || 'low']
  return (
    <NodeShell
      label={c.company_name}
      kindLabel="Company"
      icon={<Building2 size={16} />}
      tone={tone}
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 11, color: 'var(--pc-text-2)' }}>
        {c.ceo_name && <div>CEO: <b style={{ color: 'var(--pc-text)' }}>{c.ceo_name}</b></div>}
        {c.headquarters && <div>HQ: {c.headquarters}</div>}
        {c.employee_count != null && <div>{c.employee_count.toLocaleString('en-IN')} employees</div>}
        {c.revenue && <div>{c.revenue}</div>}
        {c.buying_readiness && (
          <div style={{ marginTop: 2 }}>
            <span className={`pc-chip tone-${tone}`}>{c.buying_readiness} readiness</span>
          </div>
        )}
      </div>
    </NodeShell>
  )
}

export default memo(CompanyEnrichedNode)
