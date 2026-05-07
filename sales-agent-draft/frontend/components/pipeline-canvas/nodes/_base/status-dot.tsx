import { memo } from 'react'
import { NodeRunningStatus } from '../../types'

type StatusDotProps = {
  status: NodeRunningStatus
}

const dotColor = (status: NodeRunningStatus): string => {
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
    case NodeRunningStatus.Waiting:
      return '#9AA4B2'
    case NodeRunningStatus.Stopped:
      return '#697586'
    case NodeRunningStatus.Paused:
      return '#697586'
    default:
      return '#D0D5DD'
  }
}

const StatusDot = ({ status }: StatusDotProps) => {
  const color = dotColor(status)
  const isAnimated = status === NodeRunningStatus.Running || status === NodeRunningStatus.Listening
  return (
    <span
      style={{
        display: 'inline-block',
        width: 8,
        height: 8,
        borderRadius: '50%',
        background: color,
        animation: isAnimated ? 'pipeline-pulse 1.5s ease-in-out infinite' : undefined,
        flexShrink: 0,
      }}
    />
  )
}

export default memo(StatusDot)
