import type { ReactNode } from 'react'
import { memo, useMemo } from 'react'
import { Loader2, CheckCircle2, AlertTriangle, AlertCircle } from 'lucide-react'
import { NodeRunningStatus } from '../../types'
import NodeHandle from './node-handle'

export type Tone = 'running' | 'success' | 'failed' | 'warn' | 'info' | 'neutral'

type NodeShellProps = {
  label: string
  kindLabel?: string
  icon?: ReactNode
  /** Visual tone for the icon tile + status accents. Defaults to neutral. */
  tone?: Tone
  status: NodeRunningStatus
  width?: number
  height?: number
  showSourceHandle?: boolean
  showTargetHandle?: boolean
  selected?: boolean
  hovered?: boolean
  dimmed?: boolean
  metaBadge?: ReactNode
  desc?: string
  children?: ReactNode
  /** Let the card shrink to its content; avoids a tall empty body on pool nodes with little data. */
  hugContent?: boolean
}

const STATUS_BADGE: Partial<Record<NodeRunningStatus, { className: string; label: string; icon: ReactNode }>> = {
  [NodeRunningStatus.Running]:   { className: 'status-running', label: 'Running',   icon: <Loader2 size={11} className="lucide-spin" /> },
  [NodeRunningStatus.Listening]: { className: 'status-running', label: 'Listening', icon: <Loader2 size={11} className="lucide-spin" /> },
  [NodeRunningStatus.Succeeded]: { className: 'status-success', label: 'Succeeded', icon: <CheckCircle2 size={11} /> },
  [NodeRunningStatus.Failed]:    { className: 'status-failed',  label: 'Failed',    icon: <AlertCircle size={11} /> },
  [NodeRunningStatus.Exception]: { className: 'status-warn',    label: 'Exception', icon: <AlertTriangle size={11} /> },
  [NodeRunningStatus.Retry]:     { className: 'status-warn',    label: 'Retrying',  icon: <AlertTriangle size={11} /> },
  [NodeRunningStatus.Waiting]:   { className: 'status-waiting', label: 'Waiting',   icon: null },
}

const STATUS_TO_BORDER_CLASS: Partial<Record<NodeRunningStatus, string>> = {
  [NodeRunningStatus.Running]:   'is-running',
  [NodeRunningStatus.Listening]: 'is-running',
  [NodeRunningStatus.Succeeded]: 'is-success',
  [NodeRunningStatus.Failed]:    'is-failed',
  [NodeRunningStatus.Exception]: 'is-warn',
  [NodeRunningStatus.Retry]:     'is-warn',
}

const NodeShell = ({
  label,
  kindLabel,
  icon,
  tone = 'neutral',
  status,
  width,
  height,
  showSourceHandle = true,
  showTargetHandle = true,
  selected = false,
  hovered: _hovered = false,
  dimmed = false,
  metaBadge,
  desc,
  children,
  hugContent = false,
}: NodeShellProps) => {
  void _hovered
  const badge = STATUS_BADGE[status]
  const borderClass = STATUS_TO_BORDER_CLASS[status] || ''
  const glowClass = useMemo(() => {
    if (status === NodeRunningStatus.Running || status === NodeRunningStatus.Listening) return 'pipeline-glow-running'
    if (status === NodeRunningStatus.Failed) return 'pipeline-glow-failed'
    return ''
  }, [status])

  const tileClass = `pc-tile tile-${tone}`

  return (
    <div
      className={[
        'pipeline-node-card',
        hugContent ? 'pipeline-node-card--hug' : '',
        borderClass,
        selected ? 'is-selected' : '',
        dimmed ? 'is-dimmed' : '',
        glowClass,
      ].filter(Boolean).join(' ')}
      style={
        hugContent
          ? { width, height: 'auto' }
          : { width, height }
      }
    >
      {badge && (
        <div className={`pc-status-badge ${badge.className}`}>
          {badge.icon}
          {badge.label}
        </div>
      )}

      <div className="pc-header">
        {icon !== undefined && <div className={tileClass}>{icon}</div>}
        <div className="pc-title-block">
          {kindLabel && <div className="pc-kind">{kindLabel}</div>}
          <div className="pc-label" title={label}>{label}</div>
        </div>
        {metaBadge}
      </div>

      {children && (
        <div
          className={hugContent ? 'pc-body pc-body-hug nowheel' : 'pc-body pc-body-scroll nowheel'}
          onWheelCapture={(e) => e.stopPropagation()}
        >
          {children}
        </div>
      )}

      {desc && <div className="pc-footer">{desc}</div>}

      {showTargetHandle && <NodeHandle handleId="target" side="target" status={status} connected />}
      {showSourceHandle && <NodeHandle handleId="source" side="source" status={status} connected />}
    </div>
  )
}

export default memo(NodeShell)
