import { memo } from 'react'
import { AlertCircle } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { CompanyErrorData } from '../types'

type Props = { data: CompanyErrorData; hovered: boolean; selected: boolean; dimmed: boolean }

const CompanyErrorNode = ({ data, hovered, selected, dimmed }: Props) => (
  <NodeShell
    label={data.company_name}
    kindLabel="Company · failed"
    icon={<AlertCircle size={16} />}
    tone="failed"
    status={data.status}
    width={data.width}
    height={data.height}
    hovered={hovered}
    selected={selected}
    dimmed={dimmed}
  >
    <div style={{ fontSize: 11, color: 'var(--pc-failed)' }}>{data.error}</div>
  </NodeShell>
)

export default memo(CompanyErrorNode)
