import { memo } from 'react'
import type { NodeProps } from '@xyflow/react'
import type { NodeData } from '../types'
import { usePipelineCanvasStore } from '../store'

import RootHubNode from './root-hub'
import IndustryScanNode from './industry-scan'
import TrendNode from './trend'
import IndustryHubNode from './industry-hub'
import CompanySkeletonNode from './company-skeleton'
import CompanyEnrichedNode from './company-enriched'
import CompanyErrorNode from './company-error'
import CompanyPoolNode from './company-pool'
import LeadNode from './lead'
import LeadPoolNode from './lead-pool'
import EmailDraftNode from './email-draft'
import EmailPoolNode from './email-pool'
import AutochainNode from './autochain'

const CustomNodeRouter = ({ id, data, selected }: NodeProps) => {
  const d = data as unknown as NodeData
  const hoveredId = usePipelineCanvasStore(s => s.hoveredId)
  const focusedId = usePipelineCanvasStore(s => s.focusedId)
  const hovered = hoveredId === id
  const dimmed = (focusedId !== null && focusedId !== id) || (hoveredId !== null && hoveredId !== id)

  const common = { hovered, selected: !!selected, dimmed }

  switch (d.kind) {
    case 'root_hub':
      return <RootHubNode data={d} {...common} />
    case 'industry_scan':
      return <IndustryScanNode data={d} {...common} />
    case 'trend':
      return <TrendNode data={d} {...common} />
    case 'industry_hub':
      return <IndustryHubNode data={d} {...common} />
    case 'company_skeleton':
      return <CompanySkeletonNode data={d} {...common} />
    case 'company_enriched':
      return <CompanyEnrichedNode data={d} {...common} />
    case 'company_error':
      return <CompanyErrorNode data={d} {...common} />
    case 'company_pool':
      return <CompanyPoolNode data={d} {...common} />
    case 'lead':
      return <LeadNode data={d} {...common} />
    case 'lead_pool':
      return <LeadPoolNode data={d} {...common} />
    case 'email_draft':
      return <EmailDraftNode data={d} {...common} />
    case 'email_pool':
      return <EmailPoolNode data={d} {...common} />
    case 'autochain':
      return <AutochainNode data={d} {...common} />
    default:
      return null
  }
}

export default memo(CustomNodeRouter)
