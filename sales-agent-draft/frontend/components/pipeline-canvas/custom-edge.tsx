import type { EdgeProps } from '@xyflow/react'
import { memo, useMemo } from 'react'
import { BaseEdge, getBezierPath, Position } from '@xyflow/react'
import CustomEdgeLinearGradientRender from './custom-edge-linear-gradient-render'
import { NodeRunningStatus } from './types'
import type { EdgeData } from './types'

const STATUS_TO_VAR: Record<string, string> = {
  default: 'var(--pc-border)',
  running: 'var(--pc-running)',
  success: 'var(--pc-success)',
  failed:  'var(--pc-failed)',
  warn:    'var(--pc-warn)',
}

const edgeColorVar = (status?: NodeRunningStatus): string => {
  switch (status) {
    case NodeRunningStatus.Running:
    case NodeRunningStatus.Listening:
      return STATUS_TO_VAR.running
    case NodeRunningStatus.Succeeded:
      return STATUS_TO_VAR.success
    case NodeRunningStatus.Failed:
      return STATUS_TO_VAR.failed
    case NodeRunningStatus.Exception:
    case NodeRunningStatus.Retry:
      return STATUS_TO_VAR.warn
    default:
      return STATUS_TO_VAR.default
  }
}

const CustomEdge = ({
  id,
  data,
  sourceX,
  sourceY,
  targetX,
  targetY,
  selected,
}: EdgeProps) => {
  const [edgePath] = getBezierPath({
    sourceX,
    sourceY: sourceY - 8,
    sourcePosition: Position.Bottom,
    targetX,
    targetY: targetY + 8,
    targetPosition: Position.Top,
    curvature: 0.25,
  })

  const edgeData = data as EdgeData | undefined
  const _sourceRunningStatus = edgeData?._sourceRunningStatus
  const _targetRunningStatus = edgeData?._targetRunningStatus

  const linearGradientId = useMemo(() => {
    const terminalSource =
      _sourceRunningStatus === NodeRunningStatus.Succeeded ||
      _sourceRunningStatus === NodeRunningStatus.Failed ||
      _sourceRunningStatus === NodeRunningStatus.Exception
    const runningSource =
      _sourceRunningStatus === NodeRunningStatus.Running ||
      _sourceRunningStatus === NodeRunningStatus.Listening
    const liveTarget =
      _targetRunningStatus === NodeRunningStatus.Succeeded ||
      _targetRunningStatus === NodeRunningStatus.Failed ||
      _targetRunningStatus === NodeRunningStatus.Exception ||
      _targetRunningStatus === NodeRunningStatus.Running
    const targetIsWaiting = _targetRunningStatus === NodeRunningStatus.Waiting
    /** Succeeded/Failed + Waiting, or running mid-pipe + next waiting — still one pipeline, not a dead edge. */
    const hasGradient =
      (terminalSource && (liveTarget || targetIsWaiting)) ||
      (runningSource && targetIsWaiting)
    return hasGradient ? id : undefined
  }, [_sourceRunningStatus, _targetRunningStatus, id])

  const stroke = useMemo(() => {
    if (selected) return STATUS_TO_VAR.running
    if (linearGradientId) return `url(#${linearGradientId})`
    if (edgeData?._connectedNodeIsHovering) return STATUS_TO_VAR.running
    if (
      _sourceRunningStatus === NodeRunningStatus.Succeeded &&
      _targetRunningStatus === NodeRunningStatus.Waiting
    ) {
      return STATUS_TO_VAR.success
    }
    if (
      ( _sourceRunningStatus === NodeRunningStatus.Running ||
        _sourceRunningStatus === NodeRunningStatus.Listening) &&
      _targetRunningStatus === NodeRunningStatus.Waiting
    ) {
      return STATUS_TO_VAR.running
    }
    if (
      _sourceRunningStatus === NodeRunningStatus.Waiting &&
      _targetRunningStatus === NodeRunningStatus.Waiting
    ) {
      return 'color-mix(in srgb, var(--pc-success) 50%, var(--pc-border) 50%)'
    }
    return STATUS_TO_VAR.default
  }, [
    _sourceRunningStatus,
    _targetRunningStatus,
    edgeData?._connectedNodeIsHovering,
    linearGradientId,
    selected,
  ])

  return (
    <>
      {linearGradientId && (
        <CustomEdgeLinearGradientRender
          id={linearGradientId}
          startColor={edgeColorVar(_sourceRunningStatus)}
          stopColor={edgeColorVar(_targetRunningStatus)}
          position={{ x1: sourceX, y1: sourceY, x2: targetX, y2: targetY }}
        />
      )}
      <BaseEdge
        id={id}
        path={edgePath}
        style={{
          stroke,
          strokeWidth: 2,
          opacity: edgeData?._dimmed ? 0.3 : (edgeData?._waitingRun ? 0.7 : 1),
          strokeDasharray: edgeData?._isTemp ? '8 8' : undefined,
        }}
      />
    </>
  )
}

export default memo(CustomEdge)
