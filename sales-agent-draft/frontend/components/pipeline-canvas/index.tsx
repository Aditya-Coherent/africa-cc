'use client'
import { useCallback, useEffect, useMemo } from 'react'
import {
  Background,
  ReactFlow,
  ReactFlowProvider,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import './style.css'

import type { PipelineData } from './types'
import { useFlowBuilder } from './use-flow-builder'
import { usePipelineCanvasStore } from './store'
import CustomEdge from './custom-edge'
import CustomConnectionLine from './custom-connection-line'
import CustomNodeRouter from './nodes'

const nodeTypes = { custom: CustomNodeRouter }
const edgeTypes = { custom: CustomEdge }
const PROOPTIONS = { hideAttribution: true }

type PipelineCanvasInnerProps = {
  pipeline: PipelineData | null
}

function PipelineCanvasInner({ pipeline }: PipelineCanvasInnerProps) {
  useFlowBuilder(pipeline)

  const nodes = usePipelineCanvasStore(s => s.nodes)
  const edges = usePipelineCanvasStore(s => s.edges)
  const setHovered = usePipelineCanvasStore(s => s.setHovered)
  const setSelected = usePipelineCanvasStore(s => s.setSelected)
  const resetForNewRun = usePipelineCanvasStore(s => s.resetForNewRun)

  useEffect(() => {
    if (pipeline?.runId) resetForNewRun(pipeline.runId)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pipeline?.runId])

  const onNodeMouseEnter = useCallback((_: unknown, n: { id: string }) => setHovered(n.id), [setHovered])
  const onNodeMouseLeave = useCallback(() => setHovered(null), [setHovered])
  const onNodeClick = useCallback((_: unknown, n: { id: string }) => setSelected(n.id), [setSelected])

  const defaultViewport = useMemo(() => ({ x: 80, y: 80, zoom: 0.8 }), [])

  return (
    <div id="workflow-container" className="workflow-node-animation" style={{ width: '100%', height: '100%' }}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        connectionLineComponent={CustomConnectionLine}
        defaultViewport={defaultViewport}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable
        panOnScroll
        zoomOnScroll
        minZoom={0.2}
        maxZoom={1.5}
        proOptions={PROOPTIONS}
        onNodeMouseEnter={onNodeMouseEnter}
        onNodeMouseLeave={onNodeMouseLeave}
        onNodeClick={onNodeClick}
      >
        <Background gap={28} size={1.5} color="var(--border)" style={{ opacity: 0.35 }} />
      </ReactFlow>
    </div>
  )
}

export default function PipelineCanvas({ pipeline }: PipelineCanvasInnerProps) {
  return (
    <ReactFlowProvider>
      <PipelineCanvasInner pipeline={pipeline} />
    </ReactFlowProvider>
  )
}
