import { memo } from 'react'
import { NodeRunningStatus } from '../../types'

type StatusRingProps = {
  status: NodeRunningStatus
}

const ringColor = (status: NodeRunningStatus): string | null => {
  switch (status) {
    case NodeRunningStatus.Running:
    case NodeRunningStatus.Listening:
      return '#2970FF'
    case NodeRunningStatus.Succeeded:
      return '#12B76A'
    case NodeRunningStatus.Failed:
      return '#F04438'
    case NodeRunningStatus.Exception:
      return '#F79009'
    case NodeRunningStatus.Retry:
      return '#F79009'
    default:
      return null
  }
}

const StatusRing = ({ status }: StatusRingProps) => {
  const color = ringColor(status)
  if (!color)
    return null

  const isAnimated = status === NodeRunningStatus.Running || status === NodeRunningStatus.Listening
  return (
    <div
      style={{
        position: 'absolute',
        inset: -2,
        borderRadius: 14,
        border: `2px solid ${color}`,
        pointerEvents: 'none',
        animation: isAnimated ? 'pipeline-pulse 1.5s ease-in-out infinite' : undefined,
      }}
    />
  )
}

export default memo(StatusRing)
