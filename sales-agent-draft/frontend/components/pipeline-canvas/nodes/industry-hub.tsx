import { memo } from 'react'
import { Layers } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { IndustryHubData } from '../types'

type Props = { data: IndustryHubData; hovered: boolean; selected: boolean; dimmed: boolean }

const IndustryHubNode = ({ data, hovered, selected, dimmed }: Props) => (
  <NodeShell
    label={data.industry}
    kindLabel="Industry"
    icon={<Layers size={16} />}
    tone="success"
    status={data.status}
    width={data.width}
    height={data.height}
    hovered={hovered}
    selected={selected}
    dimmed={dimmed}
  >
    <div className="pc-stat-row" style={{ gap: 14 }}>
      <span><b>{data.company_count}</b> companies</span>
      <span><b>{data.trend_count}</b> trends</span>
    </div>
  </NodeShell>
)

export default memo(IndustryHubNode)
