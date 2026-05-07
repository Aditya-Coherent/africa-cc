import { memo } from 'react'
import { Mail } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { EmailDraftData } from '../types'

type Props = { data: EmailDraftData; hovered: boolean; selected: boolean; dimmed: boolean }

const EmailDraftNode = ({ data, hovered, selected, dimmed }: Props) => {
  const e = data.email
  return (
    <NodeShell
      label={e.subject}
      kindLabel="Email Draft"
      icon={<Mail size={16} />}
      tone="info"
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
    >
      <div style={{ fontSize: 11, color: 'var(--pc-text-2)', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
        {e.preview}
      </div>
    </NodeShell>
  )
}

export default memo(EmailDraftNode)
