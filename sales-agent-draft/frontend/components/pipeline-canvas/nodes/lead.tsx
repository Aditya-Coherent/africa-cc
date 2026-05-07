import { memo } from 'react'
import { User, Target } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { LeadData } from '../types'

type Props = { data: LeadData; hovered: boolean; selected: boolean; dimmed: boolean }

const LeadNode = ({ data, hovered, selected, dimmed }: Props) => {
  const l = data.lead
  return (
    <NodeShell
      label={l.contact.contact_name || 'Decision Maker'}
      kindLabel={l.lead_type}
      icon={<User size={16} />}
      tone="running"
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
    >
      <div style={{ fontSize: 11, color: 'var(--pc-text-2)' }}>{l.contact.contact_role}</div>
      <div className="pc-stat-row">
        <Target size={11} />
        <span>{Math.round(l.confidence * 100)}% confidence · Hop {l.hop}</span>
      </div>
    </NodeShell>
  )
}

export default memo(LeadNode)
