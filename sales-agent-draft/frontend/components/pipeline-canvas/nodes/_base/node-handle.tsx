import { memo } from 'react'
import { Handle, Position } from '@xyflow/react'
import { NodeRunningStatus } from '../../types'

type NodeHandleProps = {
  handleId: string
  side: 'source' | 'target'
  status?: NodeRunningStatus
  connected?: boolean
}

const handleVar = (status?: NodeRunningStatus): string => {
  switch (status) {
    case NodeRunningStatus.Succeeded: return 'var(--pc-success)'
    case NodeRunningStatus.Failed:    return 'var(--pc-failed)'
    case NodeRunningStatus.Exception:
    case NodeRunningStatus.Retry:     return 'var(--pc-warn)'
    case NodeRunningStatus.Running:
    case NodeRunningStatus.Listening: return 'var(--pc-running)'
    default:                          return 'var(--pc-border-strong, var(--pc-border))'
  }
}

const NodeHandle = ({ handleId, side, status, connected = false }: NodeHandleProps) => {
  const isSource = side === 'source'
  return (
    <Handle
      id={handleId}
      type={isSource ? 'source' : 'target'}
      position={isSource ? Position.Bottom : Position.Top}
      style={{
        width: 14,
        height: 14,
        background: 'transparent',
        border: 'none',
        outline: 'none',
        zIndex: 1,
      }}
    >
      <div
        style={{
          position: 'absolute',
          left: 3,
          [isSource ? 'bottom' : 'top']: 5,
          width: 8,
          height: 2,
          background: handleVar(status),
          opacity: connected ? 1 : 0,
          pointerEvents: 'none',
          transition: 'opacity 0.15s, background 0.15s',
        }}
      />
    </Handle>
  )
}

export default memo(NodeHandle)
