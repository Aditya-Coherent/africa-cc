import { memo } from 'react'
import { Building2 } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { CompanySkeletonData } from '../types'

type Props = { data: CompanySkeletonData; hovered: boolean; selected: boolean; dimmed: boolean }

const CompanySkeletonNode = ({ data, hovered, selected, dimmed }: Props) => (
  <NodeShell
    label={data.company_name}
    kindLabel="Company · researching"
    icon={<Building2 size={16} />}
    tone="running"
    status={data.status}
    width={data.width}
    height={data.height}
    hovered={hovered}
    selected={selected}
    dimmed={dimmed}
  >
    <div style={{ fontSize: 11, color: 'var(--pc-text-muted)' }}>Building company dossier…</div>
  </NodeShell>
)

export default memo(CompanySkeletonNode)
