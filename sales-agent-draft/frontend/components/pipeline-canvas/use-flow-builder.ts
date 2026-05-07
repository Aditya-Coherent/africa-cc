'use client'
import { useEffect, useRef } from 'react'
import { getLayoutByELK } from './elk-layout'
import { usePipelineCanvasStore } from './store'
import type { RFNode, RFEdge } from './store'
import type {
  EdgeData,
  NodeData,
  NodeKind,
  NodeRunningStatus,
  PipelineData,
} from './types'
import { NodeRunningStatus as Status } from './types'

const DEFAULT_W = 240
const DEFAULT_H = 96

const makeNode = (id: string, data: NodeData): RFNode => ({
  id,
  type: 'custom',
  position: { x: 0, y: 0 },
  data: data as NodeData & Record<string, unknown>,
  width: data.width || DEFAULT_W,
  height: data.height || DEFAULT_H,
})

const makeEdge = (
  id: string,
  source: string,
  target: string,
  source_kind: NodeKind,
  target_kind: NodeKind,
  source_status: NodeRunningStatus,
  target_status: NodeRunningStatus,
): RFEdge => ({
  id,
  source,
  target,
  type: 'custom',
  data: {
    source_kind,
    target_kind,
    _sourceRunningStatus: source_status,
    _targetRunningStatus: target_status,
  } as EdgeData & Record<string, unknown>,
})

export function buildNodesAndEdges(pipeline: PipelineData): { nodes: RFNode[]; edges: RFEdge[] } {
  const nodes: RFNode[] = []
  const edges: RFEdge[] = []

  // ─── Normalize company industry casing up-front ───────────────────────
  // use-flow-builder uses exact `c.industry === ind` matching. Log-parsed
  // industry names ("E-Commerce") can differ in casing from SSE names
  // ("E-commerce"). Normalize all companies to the canonical casing from
  // pipeline.industries so filtering is always consistent.
  const indLower = new Map(pipeline.industries.map(i => [i.toLowerCase(), i]))
  const normalizeInd = (raw: string) => indLower.get(raw.toLowerCase()) ?? raw
  const companies = pipeline.enriched_companies.map(c => ({
    ...c,
    industry: normalizeInd(c.industry),
  }))

  // ─── Root hub ─────────────────────────────────────────────────────────
  const runtime_ms = Date.now() - (pipeline.started_ms || Date.now())
  const rootStatus: NodeRunningStatus = pipeline.status === 'running'
    ? Status.Running
    : pipeline.status === 'complete'
      ? Status.Succeeded
      : pipeline.status === 'error'
        ? Status.Failed
        : Status.NotStart
  nodes.push(makeNode('root_hub', {
    kind: 'root_hub',
    id: 'root_hub',
    label: 'Pipeline',
    width: 280,
    height: 200,
    status: rootStatus,
    mode: pipeline.mode,
    current_step: pipeline.current_step,
    progress_pct: pipeline.progress_pct,
    runtime_ms,
    articles_count: pipeline.articles_count ?? 0,
    trends_count: pipeline.trends.length,
    companies_count: companies.length,
    leads_count: pipeline.leads.length,
    cost_inr: pipeline.cost.inr,
  }))

  // ─── Industry Scans (per-industry: searches → articles → trends → companies) ─
  // Trend titles are folded INTO the scan node as an inline list — no
  // separate trend cards. Real trends are pulled from pipeline.trends, with
  // skeleton rows added for whatever count the scan announced but hasn't
  // produced yet.
  pipeline.industry_scans.forEach((scan) => {
    const id = `scan:${scan.name}`
    const realTrends = pipeline.trends
      .filter(t => t.industries.includes(scan.name))
      .map(t => t.title)
    nodes.push(makeNode(id, {
      kind: 'industry_scan',
      id,
      label: scan.name,
      width: 300,
      height: 280,
      status: scan.status,
      industry: scan.name,
      searches: scan.searches,
      articles: scan.articles,
      recent_articles: scan.recent_articles,
      companies: scan.companies,
      trends: scan.trends,
      events: scan.events,
      trend_titles: realTrends,
    }))
    edges.push(makeEdge(`e:root_hub->${id}`, 'root_hub', id, 'root_hub', 'industry_scan', rootStatus, scan.status))
  })

  // ─── Industries (no separate hub — the scan card IS the industry) ────────
  const industries = pipeline.industries
  const scanByName = new Map(pipeline.industry_scans.map(s => [s.name, s]))

  // ─── Companies — always pool per industry (stable topology) ───────────
  // The pool node exists from the moment the industry is announced — its
  // count grows as enrichment proceeds. This avoids sudden "new node spawn"
  // events mid-replay when the count crosses an arbitrary threshold.
  const companyPoolIds: string[] = []
  industries.forEach((ind) => {
    const inIndustry = companies.filter(c => c.industry === ind)
    const scanInfo = scanByName.get(ind)
    const announcedCount = scanInfo?.companies ?? 0
    const poolTotal = Math.max(inIndustry.length, announcedCount)
    if (poolTotal > 0) {
      const id = `company_pool:${ind}`
      const enriched = inIndustry.filter(c => c.status === Status.Succeeded).length
      const inProg = inIndustry.filter(c => c.status === Status.Running).length
      const failed = inIndustry.filter(c => c.status === Status.Failed).length
      const highReadiness = inIndustry.filter(c => c.buying_readiness === 'high').length
      const allDone = poolTotal > 0 && enriched === poolTotal
      const realCompanies = inIndustry.filter(c => c.company_name)
      const scanStatus2 = scanByName.get(ind)?.status ?? Status.Waiting
      // Pool status derivation:
      // - If pipeline finished, every announced pool is succeeded (the run
      //   may have skipped enriching some industries but the phase is over).
      // - Else if work in progress / done locally → Running / Succeeded.
      // - Else fall through to the scan's status so a "scan succeeded but
      //   enrichment not started yet" pool reads as Running, not Waiting.
      const poolStatus =
        pipeline.status === 'complete'
          ? Status.Succeeded
          : allDone
            ? Status.Succeeded
            : (inProg > 0 || enriched > 0)
              ? Status.Running
              : scanStatus2 === Status.Succeeded || scanStatus2 === Status.Running
                ? Status.Running
                : Status.Waiting
      nodes.push(makeNode(id, {
        kind: 'company_pool',
        id,
        label: `${poolTotal} ${ind} companies`,
        width: 320,
        height: 360,
        status: poolStatus,
        industry: ind,
        total: poolTotal,
        enriched,
        in_progress: inProg,
        failed,
        high_readiness: highReadiness,
        sample_names: realCompanies.map(c => c.company_name).slice(0, 8),
        sample_companies: realCompanies.slice(0, 8),
      }))
      const scanStatus = scanByName.get(ind)?.status ?? Status.Succeeded
      edges.push(makeEdge(`e:scan:${ind}->${id}`, `scan:${ind}`, id, 'industry_scan', 'company_pool', scanStatus, poolStatus))
      companyPoolIds.push(id)
    }
  })

  // ─── Leads — pool appears only when leads start being generated ──────
  // The lead phase is sequential after companies+trends — showing an empty
  // "Waiting" lead pool from the start of the run is misleading. It only
  // unlocks when pipeline.leads has content.
  const leadSourceIds: string[] = []
  let leadPoolStatus: NodeRunningStatus = Status.Succeeded
  if (companyPoolIds.length > 0 && pipeline.leads.length > 0) {
    const id = 'lead_pool'
    const byType = { opportunity: 0, risk: 0, pain: 0, intelligence: 0 }
    let confSum = 0
    let hop1 = 0
    let hop2 = 0
    pipeline.leads.forEach((l) => {
      byType[l.lead_type as keyof typeof byType] = (byType[l.lead_type as keyof typeof byType] || 0) + 1
      confSum += l.confidence
      if (l.hop === 1) hop1++
      else hop2++
    })
    const poolStatus = pipeline.leads.length === 0
      ? Status.Waiting
      : pipeline.status === 'complete'
        ? Status.Succeeded
        : Status.Running
    leadPoolStatus = poolStatus
    const companyById = new Map(companies.map(c => [c.id, c.company_name]))
    const namedLeads = pipeline.leads.filter(l => l.contact.contact_name)
    const sampleLeads = namedLeads.slice(0, 5).map(l => ({
      name: l.contact.contact_name,
      role: l.contact.contact_role || 'Decision maker',
      confidence: l.confidence,
      company: companyById.get(l.company_id) || undefined,
    }))
    nodes.push(makeNode(id, {
      kind: 'lead_pool',
      id,
      label: pipeline.leads.length === 0 ? 'Leads' : `${pipeline.leads.length} Leads`,
      width: 320,
      height: 260,
      status: poolStatus,
      total: pipeline.leads.length,
      by_type: byType,
      avg_confidence: pipeline.leads.length ? confSum / pipeline.leads.length : 0,
      hop1,
      hop2,
      sample_names: namedLeads.map(l => l.contact.contact_name).slice(0, 6),
      sample_leads: sampleLeads,
    }))
    companyPoolIds.forEach((srcId) => {
      edges.push(makeEdge(`e:${srcId}->${id}`, srcId, id, 'company_pool', 'lead_pool', Status.Succeeded, poolStatus))
    })
    leadSourceIds.push(id)
  }

  // ─── Email pool — appears only when autochain emits drafts ───────────
  // Autochain runs AFTER lead enrichment finishes. Drafts show up when
  // pipeline.emails has content OR autochain is active.
  const autochainStarted = !!pipeline.autochain || pipeline.emails.length > 0
  if (leadSourceIds.length > 0 && autochainStarted) {
    const id = 'email_pool'
    const drafted = pipeline.emails.filter(e => e.status === Status.Succeeded).length
    const pending = pipeline.emails.filter(e => e.status === Status.Running || e.status === Status.Waiting).length
    const failed = pipeline.emails.filter(e => e.status === Status.Failed).length
    const allDone = pipeline.emails.length > 0 && drafted === pipeline.emails.length
    const status = pipeline.emails.length === 0
      ? Status.Waiting
      : allDone
        ? Status.Succeeded
        : Status.Running
    const leadById = new Map(pipeline.leads.map(l => [l.id, l]))
    const sampleEmails = pipeline.emails.slice(0, 5).map((e) => {
      const l = leadById.get(e.lead_id)
      return {
        to: l?.contact.contact_name || 'Recipient',
        subject: e.subject,
        status: e.status,
      }
    })
    nodes.push(makeNode(id, {
      kind: 'email_pool',
      id,
      label: pipeline.emails.length === 0 ? 'Email Drafts' : `${pipeline.emails.length} Email Drafts`,
      width: 340,
      height: 200,
      status,
      total: pipeline.emails.length,
      drafted,
      pending,
      failed,
      sample_subjects: pipeline.emails.slice(0, 5).map(e => e.subject),
      sample_emails: sampleEmails,
      lead_feed_count: pipeline.emails.length === 0 && pipeline.leads.length > 0
        ? pipeline.leads.length
        : undefined,
    }))
    edges.push(makeEdge(`e:lead_pool->${id}`, 'lead_pool', id, 'lead_pool', 'email_pool', leadPoolStatus, status))

    // ─── Autochain (same gate as email pool) ──────────────────────────
    const acState = pipeline.autochain ?? {
      active: false,
      status: Status.Running,
      total: pipeline.leads.length,
      researched: 0,
      emails_generated: pipeline.emails.length,
      batches_queued: 0,
    }
    nodes.push(makeNode('autochain', {
      kind: 'autochain',
      id: 'autochain',
      label: 'Auto-Outreach',
      width: 320,
      height: 240,
      status: acState.status,
      state: acState,
    }))
    edges.push(makeEdge('e:email_pool->autochain', 'email_pool', 'autochain', 'email_pool', 'autochain', status, acState.status))
  }

  return { nodes, edges }
}

export function useFlowBuilder(pipeline: PipelineData | null) {
  const setNodes = usePipelineCanvasStore(s => s.setNodes)
  const setEdges = usePipelineCanvasStore(s => s.setEdges)
  const cachePosition = usePipelineCanvasStore(s => s.cachePosition)
  const positionCacheRef = useRef<Record<string, { x: number; y: number }>>({})
  const sizeCacheRef = useRef<Record<string, { w: number; h: number }>>({})
  const lastRunIdRef = useRef<string | null>(null)
  const layoutVersionRef = useRef(0)

  useEffect(() => {
    if (!pipeline) return

    // Different run → wipe the cache so stale positions don't poison the
    // new layout (orphan nodes from a prior run getting locked at the top etc.)
    if (lastRunIdRef.current !== null && lastRunIdRef.current !== pipeline.runId) {
      positionCacheRef.current = {}
      sizeCacheRef.current = {}
    }
    lastRunIdRef.current = pipeline.runId

    const { nodes: newNodes, edges: newEdges } = buildNodesAndEdges(pipeline)
    const myVersion = ++layoutVersionRef.current

    const cache = positionCacheRef.current
    const sizeCache = sizeCacheRef.current
    const newcomers = newNodes.filter(n => !cache[n.id])
    // Detect size changes too — if a cached node grew/shrunk, ELK must
    // re-flow neighbors to avoid overlap. Without this, the lead pool
    // bumping from 200→220 height would overrun the email pool below it.
    const resized = newNodes.filter((n) => {
      const prev = sizeCache[n.id]
      const w = n.width || 0
      const h = n.height || 0
      return prev && (prev.w !== w || prev.h !== h)
    })
    const needsRelayout = newcomers.length > 0 || resized.length > 0

    if (!needsRelayout) {
      const positioned = newNodes.map(n => ({
        ...n,
        position: cache[n.id] || { x: 0, y: 0 },
      }))
      setNodes(positioned)
      setEdges(newEdges)
      return
    }

    getLayoutByELK(newNodes as unknown as Parameters<typeof getLayoutByELK>[0], newEdges as unknown as Parameters<typeof getLayoutByELK>[1])
      .then((layout) => {
        if (myVersion !== layoutVersionRef.current) return
        // Re-layout EVERY node when topology changes. Caching positions
        // causes overlap because old nodes don't move to make room for new
        // siblings (e.g. lead_pool stays put while a company highlight card
        // gets dropped on top of it). ELK already gives stable, deterministic
        // output for the same graph, and CSS transitions on .react-flow__node
        // smooth out the movement, so re-layout is visually clean.
        const positioned = newNodes.map((n) => {
          const info = layout.nodes.get(n.id)
          if (info) {
            cache[n.id] = { x: info.x, y: info.y }
            sizeCache[n.id] = { w: n.width || 0, h: n.height || 0 }
            cachePosition(n.id, info.x, info.y)
            return { ...n, position: { x: info.x, y: info.y } }
          }
          return { ...n, position: cache[n.id] || { x: 0, y: 0 } }
        })
        setNodes(positioned)
        setEdges(newEdges)
      })
      .catch((err) => {
        console.warn('[pipeline-canvas] ELK layout failed', err)
        setNodes(newNodes.map(n => ({ ...n, position: cache[n.id] || { x: 0, y: 0 } })))
        setEdges(newEdges)
      })
  }, [pipeline, setNodes, setEdges, cachePosition])
}
