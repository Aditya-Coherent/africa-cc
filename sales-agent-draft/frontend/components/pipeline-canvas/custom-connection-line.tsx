import type { ConnectionLineComponentProps } from '@xyflow/react'
import { memo } from 'react'
import {
  getBezierPath,
  Position,
} from '@xyflow/react'

const CustomConnectionLine = ({ fromX, fromY, toX, toY }: ConnectionLineComponentProps) => {
  const [
    edgePath,
  ] = getBezierPath({
    sourceX: fromX,
    sourceY: fromY,
    sourcePosition: Position.Bottom,
    targetX: toX,
    targetY: toY,
    targetPosition: Position.Top,
    curvature: 0.25,
  })

  return (
    <g>
      <path
        fill="none"
        stroke="#D0D5DD"
        strokeWidth={2}
        d={edgePath}
      />
      <rect
        x={toX}
        y={toY - 4}
        width={2}
        height={8}
        fill="#2970FF"
      />
    </g>
  )
}

export default memo(CustomConnectionLine)
