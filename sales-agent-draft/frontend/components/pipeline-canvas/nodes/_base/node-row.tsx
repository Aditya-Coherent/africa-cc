import type { ReactNode } from 'react'
import { memo } from 'react'

type NodeRowProps = {
  icon?: ReactNode
  label: string
  value?: ReactNode
  badge?: { text: string; color?: string }
  mono?: boolean
}

const NodeRow = ({ icon, label, value, badge, mono }: NodeRowProps) => {
  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        background: '#F9FAFB',
        border: '1px solid #F2F4F7',
        borderRadius: 8,
        padding: '6px 8px',
        fontSize: 11,
        minHeight: 28,
      }}
    >
      {icon && (
        <span
          style={{
            color: '#667085',
            display: 'inline-flex',
            alignItems: 'center',
            flexShrink: 0,
          }}
        >
          {icon}
        </span>
      )}
      <span
        style={{
          color: '#475467',
          fontWeight: 500,
          flexShrink: 0,
        }}
      >
        {label}
      </span>
      {value !== undefined && (
        <span
          style={{
            marginLeft: 'auto',
            color: '#101828',
            fontWeight: 600,
            fontFamily: mono
              ? 'ui-monospace, "JetBrains Mono", "SF Mono", Menlo, monospace'
              : undefined,
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            maxWidth: 140,
          }}
        >
          {value}
        </span>
      )}
      {badge && (
        <span
          style={{
            marginLeft: value !== undefined ? 6 : 'auto',
            display: 'inline-flex',
            alignItems: 'center',
            padding: '2px 6px',
            borderRadius: 4,
            background: `${badge.color || '#2970FF'}14`,
            color: badge.color || '#2970FF',
            fontSize: 9,
            fontWeight: 700,
            textTransform: 'uppercase',
            letterSpacing: 0.4,
            border: `1px solid ${badge.color || '#2970FF'}33`,
          }}
        >
          {badge.text}
        </span>
      )}
    </div>
  )
}

export default memo(NodeRow)
