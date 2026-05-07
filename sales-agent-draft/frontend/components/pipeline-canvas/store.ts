'use client';
import { create } from 'zustand';
import type { Node, Edge } from '@xyflow/react';
import type { NodeData, EdgeData } from './types';

export type RFNode = Node<NodeData & Record<string, unknown>>;
export type RFEdge = Edge<EdgeData & Record<string, unknown>>;

interface PipelineCanvasState {
  runId: string;
  nodes: RFNode[];
  edges: RFEdge[];
  positionCache: Record<string, { x: number; y: number }>;
  hoveredId: string | null;
  focusedId: string | null;          // ancestors+descendants stay full opacity
  selectedNodeId: string | null;     // for side-panel
  // setters
  setRunId: (id: string) => void;
  setNodes: (nodes: RFNode[]) => void;
  setEdges: (edges: RFEdge[]) => void;
  cachePosition: (id: string, x: number, y: number) => void;
  setHovered: (id: string | null) => void;
  setFocused: (id: string | null) => void;
  setSelected: (id: string | null) => void;
  resetForNewRun: (runId: string) => void;
}

export const usePipelineCanvasStore = create<PipelineCanvasState>((set) => ({
  runId: '',
  nodes: [],
  edges: [],
  positionCache: {},
  hoveredId: null,
  focusedId: null,
  selectedNodeId: null,

  setRunId: (id) => set({ runId: id }),
  setNodes: (nodes) => set({ nodes }),
  setEdges: (edges) => set({ edges }),
  cachePosition: (id, x, y) =>
    set((s) => ({ positionCache: { ...s.positionCache, [id]: { x, y } } })),
  setHovered: (id) => set({ hoveredId: id }),
  setFocused: (id) => set({ focusedId: id }),
  setSelected: (id) => set({ selectedNodeId: id }),
  resetForNewRun: (runId) =>
    set({
      runId,
      nodes: [],
      edges: [],
      positionCache: {},
      hoveredId: null,
      focusedId: null,
      selectedNodeId: null,
    }),
}));
