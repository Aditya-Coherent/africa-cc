import { memo } from 'react'
import { TrendingUp } from 'lucide-react'
import NodeShell from './_base/node-shell'
import type { TrendData } from '../types'

type Props = { data: TrendData; hovered: boolean; selected: boolean; dimmed: boolean }

const SEVERITY_TONE: Record<string, 'failed' | 'warn' | 'info' | 'neutral'> = {
  high: 'failed',
  medium: 'warn',
  low: 'info',
  negligible: 'neutral',
}

const TrendNode = ({ data, hovered, selected, dimmed }: Props) => {
  const t = data.trend
  const tone = SEVERITY_TONE[t.severity] || 'neutral'
  return (
    <NodeShell
      label={t.title}
      kindLabel="Trend"
      icon={<TrendingUp size={16} />}
      tone={tone}
      status={data.status}
      width={data.width}
      height={data.height}
      hovered={hovered}
      selected={selected}
      dimmed={dimmed}
    >
      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
        <span className={`pc-chip tone-${tone}`}>{t.severity}</span>
        <span className="pc-chip">{t.level}</span>
        {t.article_count > 0 && <span className="pc-chip">{t.article_count} arts</span>}
      </div>
      {t.summary && (
        <div style={{ fontSize: 11, color: 'var(--pc-text-2)', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
          {t.summary}
        </div>
      )}
    </NodeShell>
  )
}

export default memo(TrendNode)
