'use client'

import { useMemo, useRef } from 'react'
import { Minimize2 } from 'lucide-react'
import PipelineCanvas from '@/components/pipeline-canvas'
import { usePipelineContext } from '@/contexts/pipeline-context'
import { NodeRunningStatus as S } from '@/components/pipeline-canvas/types'
import type { PipelineData, IndustryScan, TrendRecord, EnrichedCompany, LeadRecord } from '@/components/pipeline-canvas/types'
import type { EnrichedCompany as CtxEnrichedCompany } from '@/lib/types'

interface LivePipelineCanvasProps {
  onDismiss: () => void
}

function mapPipelineStatus(s: string): PipelineData['status'] {
  if (s === 'running') return 'running'
  if (s === 'complete') return 'complete'
  if (s === 'error') return 'error'
  return 'idle'
}

// Backend only emits progress events at step boundaries. During long steps
// the SSE progress freezes. Interpolate using real-time signals instead.
// Step boundaries (backend): mapping_impacts ends at 85, finding_companies 85→90,
// enriching_companies 90→94. Progress must never go backwards.
function interpolateProgress(
  rawProgress: number,
  currentStep: string,
  enrichedCount: number,   // companies with _loading=false
  loadingCount: number,    // companies with _loading=true
  announcedTotal: number,  // total announced by scan logs
  companyCount: number,    // from progress SSE
  industriesScanned: number,  // industries with scanComplete=true
  industriesTotal: number,    // total industries being scanned
): number {
  // Clamp: never allow progress to go below what we've already shown
  // mapping_impacts ends at 85 — finding_companies used to start at 82 (backwards jump fixed)
  if (currentStep === 'mapping_impacts') {
    return Math.max(rawProgress, 70)
  }
  if (currentStep === 'finding_companies') {
    // Interpolate 85→90 based on industries completed
    const total = Math.max(industriesTotal, 1)
    const done = Math.min(industriesScanned, total)
    return Math.round(85 + (done / total) * 5)
  }
  if (currentStep === 'enriching_companies') {
    const total = Math.max(announcedTotal, companyCount, enrichedCount + loadingCount, 1)
    const done = enrichedCount
    // Interpolate 90→94 based on enrichment progress
    return Math.round(90 + (done / total) * 4)
  }
  if (currentStep === 'enriching_leads') {
    return Math.max(rawProgress, 94)
  }
  if (currentStep === 'saving_results') {
    return Math.max(rawProgress, 95)
  }
  return rawProgress
}

function slugify(s: string) {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40)
}

function parseEmployeeCount(raw: string | number | undefined): number | undefined {
  if (typeof raw === 'number') return raw
  if (!raw) return undefined
  const m = String(raw).match(/(\d[\d,]*)/)
  return m ? parseInt(m[1].replace(/,/g, ''), 10) || undefined : undefined
}


function mapCtxCompany(c: CtxEnrichedCompany, idx: number): EnrichedCompany {
  // Use target_industry as canonical — it's exactly what the backend sets on company_enriching/enriched events
  // Fall back to industry field, then General
  const industry = (c.target_industry || c.industry || 'General').trim()
  return {
    id: String(c.id || slugify(c.company_name) || `c${idx}`),
    company_name: c.company_name,
    domain: c.domain || c.website,
    industry,
    ceo_name: c.ceo_name,
    employee_count: parseEmployeeCount(c.employee_count),
    headquarters: c.headquarters,
    revenue: c.revenue,
    company_summary: c.company_summary,
    buying_readiness: c.buying_readiness as 'high' | 'medium' | 'low' | undefined,
    buying_readiness_reason: c.buying_readiness_reason,
    hot_signals: c.hot_signals,
    pain_points: c.pain_points,
    key_products: c.key_products,
    key_people: c.key_people,
    recent_partnerships: c.recent_partnerships,
    expansion_signals: c.expansion_signals,
    most_recent_event: c.most_recent_event,
    status: c._loading ? S.Running : S.Succeeded,
  }
}

export function LivePipelineCanvas({ onDismiss }: LivePipelineCanvasProps) {
  const {
    status,
    runId,
    progress,
    currentStep,
    trendCount,
    companyCount,
    leadCount,
    articleCount,
    enrichedCompanies,
    autochain,
    lastMode,
    industryScanData,
  } = usePipelineContext()

  // Stable start time — reset only when runId changes
  const startedMsRef = useRef<number>(Date.now())
  const lastRunIdRef = useRef<string | null>(null)
  if (runId && runId !== lastRunIdRef.current) {
    startedMsRef.current = Date.now()
    lastRunIdRef.current = runId
  }

  const pipelineData: PipelineData | null = useMemo(() => {
    if (!runId && status !== 'complete') return null

    const pStatus = mapPipelineStatus(status)
    const isRunning = pStatus === 'running'

    // ── Map real enriched companies — industry comes from target_industry ──
    const realCompanies: EnrichedCompany[] = enrichedCompanies.map(mapCtxCompany)

    // ── Live progress interpolation ───────────────────────────────────────
    const enrichedDone = realCompanies.filter(c => c.status === S.Succeeded).length
    const enrichedLoading = realCompanies.filter(c => c.status === S.Running).length

    // ── Derive canonical industry list from structured SSE events (source of truth) ─
    // industryScanData comes directly from backend industry_scan_start/found events —
    // no log parsing needed. Falls back to company target_industry if no SSE yet.
    const industriesFromSSE: string[] = industryScanData.map(e => e.name)
    const industriesFromCompanies = Array.from(
      new Set(realCompanies.map(c => c.industry).filter(Boolean))
    )

    // Use SSE-ordered list; append any company industries not yet in SSE list
    const industries: string[] = [...industriesFromSSE]
    for (const ci of industriesFromCompanies) {
      if (!industries.includes(ci)) industries.push(ci)
    }
    if (industries.length === 0) industries.push('General')

    const normalizedCompanies = realCompanies

    // ── Industry scan nodes — built directly from SSE data ──────────────
    const inEnrichmentPhase = currentStep === 'enriching_companies' || currentStep === 'finding_companies' || currentStep === 'saving_results'

    // Last industry in SSE list that hasn't completed yet = active scan
    const lastStarted = [...industryScanData].reverse().find(e => e.scanStarted && !e.scanComplete)
    const activeIndustryName = lastStarted?.name ?? null

    const industryScans: IndustryScan[] = industries.map(name => {
      const sseEntry = industryScanData.find(e => e.name === name)
      const realCount = normalizedCompanies.filter(c => c.industry === name).length
      const announcedCount = sseEntry?.companiesFound ?? 0

      const isActive = activeIndustryName === name
      const scanStatus = !isRunning
        ? S.Succeeded
        : isActive
          ? S.Running
          : sseEntry?.scanComplete
            ? S.Succeeded
            : inEnrichmentPhase && (announcedCount > 0 || realCount > 0)
              ? S.Succeeded
              : sseEntry?.scanStarted
                ? S.Running
                : S.Waiting

      return {
        name,
        status: scanStatus,
        searches: 0,
        articles: 0,
        recent_articles: 0,
        companies: Math.max(announcedCount, realCount),
        trends: 0,
        events: [],
      }
    })

    // ── Synthetic trends ──────────────────────────────────────────────────
    const trends: TrendRecord[] = Array.from({ length: trendCount }, (_, i) => {
      const ind = industries[i % industries.length]
      return {
        id: `t${i}`,
        title: `${ind} Trend ${i + 1}`,
        summary: `Macro signal across ${ind.toLowerCase()} sector`,
        severity: 'medium' as const,
        level: 'macro' as const,
        keywords: [],
        article_count: 0,
        industries: [ind],
        causal_chain: [],
        status: S.Succeeded,
      }
    })

    // ── Synthetic skeleton companies to fill expected count ───────────────
    const announcedTotal = industryScanData.reduce((sum, e) => sum + e.companiesFound, 0)
    const industriesScanned = industryScanData.filter(e => e.scanComplete).length
    const industriesTotal = industryScanData.length
    const liveProgress = interpolateProgress(
      progress, currentStep, enrichedDone, enrichedLoading, announcedTotal, companyCount,
      industriesScanned, industriesTotal,
    )
    // Always fill up to companyCount — even when industry data is missing.
    // Skeletons are distributed across known industries (or 'General' fallback).
    // Cap at 200 synthetic nodes to avoid flooding the canvas layout engine.
    const totalExpected = Math.max(companyCount, announcedTotal, normalizedCompanies.length)
    const synthCount = Math.min(Math.max(0, totalExpected - normalizedCompanies.length), 200)
    const synthIndustries = industries.filter(i => i !== 'General').length > 0
      ? industries.filter(i => i !== 'General')
      : industries
    const synthetic: EnrichedCompany[] = Array.from({ length: synthCount }, (_, i) => ({
      id: `synth-c${i}`,
      company_name: '',
      industry: synthIndustries[i % synthIndustries.length],
      status: S.Waiting,
    }))
    const allCompanies = [...normalizedCompanies, ...synthetic]

    // ── Leads — only include when actually generated ───────────────────────
    const leads: LeadRecord[] = Array.from({ length: leadCount }, (_, i) => {
      const c = allCompanies[i % Math.max(allCompanies.length, 1)]
      return {
        id: `l${i}`,
        company_id: c?.id || 'unknown',
        contact: { contact_name: '', contact_role: 'Decision Maker', email_confidence: 60 as const, verified: false },
        trend_id: `t${i % Math.max(trendCount, 1)}`,
        trend_title: trends[i % Math.max(trends.length, 1)]?.title || '',
        lead_type: 'opportunity' as const,
        hop: (i % 2 === 0 ? 1 : 2) as 1 | 2,
        confidence: 0.65,
      }
    })

    // ── Autochain — only show when actually started ───────────────────────
    // Gate: autochain must have started (total > 0) AND leads must exist
    const acActive = autochain.active || autochain.total > 0
    const ac = (acActive && leadCount > 0) ? {
      active: autochain.active,
      status: autochain.active ? S.Running : S.Waiting,
      total: autochain.total,
      researched: autochain.researched,
      emails_generated: autochain.emailsGenerated,
      batches_queued: autochain.batchesQueued,
      throttled: autochain.throttled,
      degraded: autochain.degraded,
      skip_reason: autochain.skippedReason ?? undefined,
    } : null

    return {
      runId: runId ?? 'live',
      mode: (lastMode as PipelineData['mode']) ?? 'industry_first',
      status: pStatus,
      current_step: currentStep,
      progress_pct: liveProgress,
      articles_count: articleCount,
      started_ms: startedMsRef.current,
      industry_scans: industryScans,
      trends,
      industries,
      enriched_companies: allCompanies,
      leads,
      emails: [],
      autochain: ac,
      cost: {
        inr: Math.floor(progress * 1.2),
        tokens: Math.floor(progress * 850),
        llm_calls: Math.floor(progress * 0.8),
      },
      errors: [],
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, status, progress, currentStep, trendCount, companyCount, leadCount, articleCount, enrichedCompanies, industryScanData, autochain, lastMode])

  // Pipeline phases with their progress range
  const PHASES = [
    { key: 'collecting_articles',   label: 'Collecting',  end: 15  },
    { key: 'scraping_content',      label: 'Scraping',    end: 25  },
    { key: 'generating_embeddings', label: 'Embedding',   end: 40  },
    { key: 'clustering',            label: 'Clustering',  end: 50  },
    { key: 'discovering_trends',    label: 'Trends',      end: 70  },
    { key: 'mapping_impacts',       label: 'Impacts',     end: 85  },
    { key: 'finding_companies',     label: 'Finding',     end: 90  },
    { key: 'enriching_companies',   label: 'Enriching',   end: 95  },
    { key: 'saving_results',        label: 'Saving',      end: 100 },
  ]
  const liveProgress = pipelineData?.progress_pct ?? progress
  const activePhaseIdx = PHASES.findIndex(p => p.key === currentStep)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', background: 'var(--bg)', overflow: 'hidden' }}>
      {/* ── Toolbar ── */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 10,
        padding: '7px 16px', flexShrink: 0,
        background: 'var(--surface)', borderBottom: '1px solid var(--border)',
        fontFamily: 'var(--font-sans)',
      }}>
        <span style={{
          width: 7, height: 7, borderRadius: '50%', flexShrink: 0,
          background: status === 'running' ? 'var(--green)' : status === 'complete' ? 'var(--accent)' : 'var(--text-muted)',
          ...(status === 'running' ? { animation: 'pulse-dot 1.5s ease-in-out infinite' } : {}),
        }} />
        <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text)' }}>Pipeline Canvas</span>
        {status === 'complete' && (
          <span style={{ fontSize: 11, color: 'var(--green)', fontWeight: 600 }}>
            · Complete — {companyCount} companies · {trendCount} trends
          </span>
        )}
        <button
          onClick={onDismiss}
          style={{
            marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 5,
            padding: '5px 12px', borderRadius: 7, border: '1px solid var(--border)',
            background: 'var(--surface-raised)', color: 'var(--text-secondary)',
            fontSize: 11, fontWeight: 500, cursor: 'pointer',
          }}
        >
          <Minimize2 size={12} /> Dashboard view
        </button>
      </div>

      {/* ── Phase progress bar ── */}
      {status === 'running' && (
        <div style={{
          flexShrink: 0, padding: '6px 16px 0',
          background: 'var(--surface)', borderBottom: '1px solid var(--border)',
          fontFamily: 'var(--font-sans)',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 2, marginBottom: 5 }}>
            {PHASES.map((phase, idx) => {
              const isDone = liveProgress >= phase.end
              const isActive = idx === activePhaseIdx || (activePhaseIdx === -1 && idx === PHASES.length - 1 && liveProgress > 90)
              return (
                <div key={phase.key} style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 3 }}>
                  <div style={{
                    height: 4, width: '100%', borderRadius: 2,
                    background: isDone ? 'var(--green)' : isActive ? 'var(--accent)' : 'var(--surface-raised)',
                    transition: 'background 0.4s ease',
                    ...(isActive ? { animation: 'pulse-bar 1.5s ease-in-out infinite' } : {}),
                  }} />
                  <span style={{
                    fontSize: 8, fontWeight: isActive ? 700 : 500,
                    color: isActive ? 'var(--accent)' : isDone ? 'var(--green)' : 'var(--text-xmuted)',
                    letterSpacing: '0.2px', whiteSpace: 'nowrap',
                  }}>
                    {phase.label}
                  </span>
                </div>
              )
            })}
          </div>
          <style>{`@keyframes pulse-bar { 0%,100%{opacity:1} 50%{opacity:0.55} }`}</style>
        </div>
      )}

      <div style={{ flex: 1, position: 'relative', overflow: 'hidden' }}>
        {pipelineData ? (
          <PipelineCanvas pipeline={pipelineData} />
        ) : (
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            height: '100%', color: 'var(--text-muted)', fontSize: 13,
            fontFamily: 'var(--font-sans)',
          }}>
            Waiting for pipeline run…
          </div>
        )}
      </div>
    </div>
  )
}
