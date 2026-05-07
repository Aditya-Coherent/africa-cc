'use client'
import type {
  PipelineData,
  EnrichedCompany,
  TrendRecord,
  LeadRecord,
  IndustryScan,
  KeyPerson,
  AutochainState,
  EmailDraft,
} from '../types'
import { NodeRunningStatus as S } from '../types'

type RecordedEvent = {
  ts_ms: number
  wall_iso: string
  event: string
  data: Record<string, unknown>
}

type MetaLine = { _kind: 'meta'; run_id: string; mode?: string }

interface RecordedCompany {
  company_name: string
  industry?: string
  target_industry?: string
  ceo_name?: string
  employee_count?: string | number
  headquarters?: string
  revenue?: string
  founded?: string
  company_summary?: string
  buying_readiness?: 'high' | 'medium' | 'low'
  buying_readiness_reason?: string
  hot_signals?: string[]
  pain_points?: string[]
  key_products?: string[]
  key_people?: KeyPerson[]
  recent_partnerships?: string[]
  expansion_signals?: string[]
  most_recent_event?: string
}

const slugify = (s: string) =>
  s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40)

const parseEmployeeCount = (raw: unknown): number | undefined => {
  if (typeof raw === 'number') return raw
  if (typeof raw !== 'string' || !raw.trim()) return undefined
  const m = raw.match(/(\d[\d,]*)/)
  if (!m) return undefined
  return parseInt(m[1].replace(/,/g, ''), 10) || undefined
}

// ─── Log-line matchers ────────────────────────────────────────────────────
// Each matcher pulls structured data out of a backend log line so the canvas
// can render real numbers instead of fake placeholders.

const matchIndustryList = (msg: string): string[] | null => {
  const m = msg.match(/Niche discovery for \d+ industries \[[^\]]*\]:\s*(.+)$/i)
  if (!m) return null
  return m[1].split(',').map(s => s.trim()).filter(Boolean)
}

const matchDiscovering = (msg: string): string | null => {
  const m = msg.match(/^\s*Discovering:\s*(.+)$/)
  return m ? m[1].trim() : null
}

const matchSearchQueries = (msg: string): { industry: string; size: string } | null => {
  const m = msg.match(/Generating search queries for:\s*(.+?)\s*\(size target:\s*([^)]+)\)/i)
  return m ? { industry: m[1].trim(), size: m[2].trim() } : null
}

const matchFetchingNews = (msg: string): number | null => {
  const m = msg.match(/Fetching news from (\d+) queries/i)
  return m ? parseInt(m[1], 10) : null
}

const matchHeadlinesFound = (msg: string): number | null => {
  const m = msg.match(/Found (\d+) headlines/i)
  return m ? parseInt(m[1], 10) : null
}

const matchCompaniesInIndustry = (msg: string): { count: number; industry: string } | null => {
  const m = msg.match(/Found (\d+) companies in (.+)$/i)
  return m ? { count: parseInt(m[1], 10), industry: m[2].trim() } : null
}

const matchClusteringRecent = (msg: string): number | null => {
  const m = msg.match(/Clustering (\d+) recent headlines/i)
  return m ? parseInt(m[1], 10) : null
}

const matchTrendsIdentified = (msg: string): { count: number; industry: string } | null => {
  const m = msg.match(/Identified (\d+) trends in (.+)$/i)
  return m ? { count: parseInt(m[1], 10), industry: m[2].trim() } : null
}

export interface ReplayMeta {
  runId: string
  totalEvents: number
  durationMs: number
}

export async function loadRecording(url: string): Promise<{
  frames: PipelineData[]
  meta: ReplayMeta
}> {
  const resp = await fetch(url)
  if (!resp.ok) throw new Error(`Failed to fetch recording: ${resp.status}`)
  const text = await resp.text()
  const lines = text.split('\n').filter(Boolean)

  const events: RecordedEvent[] = []
  let metaLine: MetaLine | null = null
  for (const line of lines) {
    try {
      const obj = JSON.parse(line)
      if (obj._kind === 'meta') {
        metaLine = obj as MetaLine
      } else if (obj.ts_ms !== undefined) {
        events.push(obj as RecordedEvent)
      }
    } catch {
      // skip malformed lines
    }
  }

  const runId = metaLine?.run_id || 'unknown'
  const startedMs = Date.now()

  // ─── Mutable run-state ──────────────────────────────────────────────────
  const enrichedCompanies = new Map<string, EnrichedCompany>()
  const industryScans = new Map<string, IndustryScan>()
  const industriesSet = new Set<string>()
  let currentIndustry: string | null = null
  let trendCount = 0
  let companyCount = 0
  let leadCount = 0
  let currentStep = 'collecting_articles'
  let progressPct = 0
  let baselinePct: number | null = null
  let pipelineStatus: PipelineData['status'] = 'running'

  const rescalePct = (raw: number): number => {
    if (baselinePct === null || baselinePct >= 100) return raw
    if (raw >= 100) return 100
    if (raw <= baselinePct) return 0
    return Math.round(((raw - baselinePct) / (100 - baselinePct)) * 100)
  }
  let costInr = 0
  let llmCalls = 0
  let tokens = 0
  /** Set when a recording line emits `autochain_skipped` — drives the Auto-Outreach node state. */
  let autochainSkipReason: string | null = null

  const makeOutreachFields = (): { emails: EmailDraft[]; autochain: AutochainState | null } => {
    if (leadCount === 0) {
      return { emails: [], autochain: null }
    }

    if (autochainSkipReason) {
      return {
        emails: [],
        autochain: {
          active: false,
          status: S.Waiting,
          total: leadCount,
          researched: 0,
          emails_generated: 0,
          batches_queued: 0,
          degraded: true,
          skip_reason: autochainSkipReason,
        },
      }
    }

    if (pipelineStatus === 'running') {
      if (currentStep === 'enriching_leads' || currentStep === 'saving_results') {
        return {
          emails: [],
          autochain: {
            active: true,
            status: S.Running,
            total: leadCount,
            researched: 0,
            emails_generated: 0,
            batches_queued: 0,
          },
        }
      }
      // Leads are already counted, but the run is still in companies/trends/lead work —
      // show email + auto-outreach in the graph as staged (same as live pipeline topology).
      return {
        emails: [],
        autochain: {
          active: false,
          status: S.Waiting,
          total: leadCount,
          researched: 0,
          emails_generated: 0,
          batches_queued: 0,
        },
      }
    }

    if (pipelineStatus === 'complete' && currentStep === 'complete') {
      return {
        emails: [],
        autochain: {
          active: false,
          status: S.Waiting,
          total: leadCount,
          researched: 0,
          emails_generated: 0,
          batches_queued: 0,
        },
      }
    }

    // error / cancelled with leads — keep downstream cards visible
    return {
      emails: [],
      autochain: {
        active: false,
        status: S.Waiting,
        total: leadCount,
        researched: 0,
        emails_generated: 0,
        batches_queued: 0,
      },
    }
  }

  const ensureScan = (name: string): IndustryScan => {
    let s = industryScans.get(name)
    if (!s) {
      s = {
        name,
        status: S.Running,
        searches: 0,
        articles: 0,
        recent_articles: 0,
        companies: 0,
        trends: 0,
        events: [],
      }
      industryScans.set(name, s)
    }
    return s
  }

  const pushScanEvent = (industry: string, ts: number, message: string) => {
    const s = ensureScan(industry)
    s.events.push({ ts_ms: ts, message })
  }

  const frames: PipelineData[] = []

  const pushFrame = (ts: number) => {
    const { emails, autochain } = makeOutreachFields()
    const industries = Array.from(industriesSet)
    const trends: TrendRecord[] = []
    for (let i = 0; i < trendCount; i++) {
      const ind = industries[i % Math.max(industries.length, 1)] || 'General'
      trends.push({
        id: `t${i}`,
        title: `${ind} Trend ${i + 1}`,
        summary: `Macro signal across ${ind.toLowerCase()} sector`,
        severity: 'medium',
        level: 'macro',
        keywords: [],
        article_count: 0,
        industries: [ind],
        causal_chain: [],
        status: S.Succeeded,
      })
    }

    const realCompanies = Array.from(enrichedCompanies.values())
    const synthCount = Math.max(0, companyCount - realCompanies.length)
    const indCycle = industries.length ? industries : ['General']
    const synthetic: EnrichedCompany[] = []
    for (let i = 0; i < synthCount; i++) {
      synthetic.push({
        id: `synth-c${i}`,
        company_name: '',
        industry: indCycle[i % indCycle.length],
        status: S.Waiting,
      })
    }
    const allCompanies = [...realCompanies, ...synthetic]

    const leads: LeadRecord[] = []
    for (let i = 0; i < leadCount; i++) {
      const c = allCompanies[i % Math.max(allCompanies.length, 1)]
      leads.push({
        id: `l${i}`,
        company_id: c?.id || 'unknown',
        contact: {
          contact_name: '',
          contact_role: 'Decision Maker',
          email_confidence: 60,
          verified: false,
        },
        trend_id: `t${i % Math.max(trendCount, 1)}`,
        trend_title: trends[i % Math.max(trends.length, 1)]?.title || '',
        lead_type: 'opportunity',
        hop: i % 2 === 0 ? 1 : 2,
        confidence: 0.65,
      })
    }

    frames.push({
      runId,
      mode: 'industry_first',
      status: pipelineStatus,
      current_step: currentStep,
      progress_pct: progressPct,
      started_ms: startedMs - ts,
      industry_scans: Array.from(industryScans.values()).map(s => ({
        ...s,
        events: [...s.events],
      })),
      trends,
      industries,
      enriched_companies: allCompanies,
      leads,
      emails,
      autochain,
      cost: { inr: costInr, tokens, llm_calls: llmCalls },
      errors: [],
    })
  }

  // initial empty frame
  pushFrame(0)

  // Track the last "real" frame timestamp so we can insert tick frames during
  // long quiet stretches (60s gap while 1184 headlines are being scraped, etc.)
  let lastFrameTs = 0
  const GAP_TICK_MS = 4000        // synthesize a tick every 4s of real time
  const MAX_GAP_TICKS = 6         // but cap so we don't flood the timeline

  for (const ev of events) {
    const d = ev.data
    const inner = (d.event as string) || ev.event
    if (inner === 'heartbeat') continue

    // ─── Gap-fill: keep the canvas alive during long quiet windows ────────
    // The backend has multi-second silences while it scrapes/embeds. Without
    // intermediate frames the scrubber feels frozen. We synthesise gentle
    // tick frames that nudge the scan node's pulse + the runtime clock so
    // the canvas always shows movement.
    const gapMs = ev.ts_ms - lastFrameTs
    if (gapMs > GAP_TICK_MS && lastFrameTs > 0) {
      const ticks = Math.min(MAX_GAP_TICKS, Math.floor(gapMs / GAP_TICK_MS))
      for (let i = 1; i <= ticks; i++) {
        const tickTs = lastFrameTs + Math.round((gapMs * i) / (ticks + 1))
        // Append a soft heartbeat to whichever scan is currently active so
        // the side-panel feed shows liveness instead of dead air.
        if (currentIndustry) {
          const s = ensureScan(currentIndustry)
          if (s.events.length > 0 && !s.events[s.events.length - 1].message.startsWith('• Working on')) {
            pushScanEvent(currentIndustry, tickTs, `• Working on ${currentIndustry}…`)
          }
        }
        pushFrame(tickTs)
      }
    }

    if (inner === 'progress') {
      currentStep = (d.step as string) || currentStep
      const rawPct = (d.progress_pct as number) ?? progressPct
      if (baselinePct === null && typeof rawPct === 'number') baselinePct = rawPct
      const newProgressPct = rescalePct(rawPct)
      const tNext = (d.trends as number) ?? trendCount
      const cNext = (d.companies as number) ?? companyCount
      const lNext = (d.leads as number) ?? leadCount

      // Smooth bulk structural jumps: when a single progress event would add
      // many trends / companies / leads at once (collapsing 0 → 327 in one
      // frame), spread the visual reveal across several intermediate frames
      // so child nodes appear gradually under their parents.
      const dT = tNext - trendCount
      const dC = cNext - companyCount
      const dL = lNext - leadCount
      const dPct = newProgressPct - progressPct
      const RAMP_THRESHOLD = 3
      const RAMP_STEPS = 8
      const needsRamp = dT > RAMP_THRESHOLD || dC > RAMP_THRESHOLD || dL > RAMP_THRESHOLD

      if (needsRamp) {
        const prevT = trendCount
        const prevC = companyCount
        const prevL = leadCount
        const prevPct = progressPct
        for (let i = 1; i < RAMP_STEPS; i++) {
          const f = i / RAMP_STEPS
          trendCount = Math.round(prevT + dT * f)
          companyCount = Math.round(prevC + dC * f)
          leadCount = Math.round(prevL + dL * f)
          progressPct = Math.round(prevPct + dPct * f)
          costInr = Math.floor(progressPct * 1.2)
          llmCalls = Math.floor(progressPct * 0.8)
          tokens = Math.floor(progressPct * 850)
          pushFrame(ev.ts_ms)
        }
      }

      trendCount = tNext
      companyCount = cNext
      leadCount = lNext
      progressPct = newProgressPct
      // approximate cost growth (real cost not exposed per-event)
      costInr = Math.floor(progressPct * 1.2)
      llmCalls = Math.floor(progressPct * 0.8)
      tokens = Math.floor(progressPct * 850)
      pushFrame(ev.ts_ms)
      continue
    }

    if (inner === 'log') {
      const msg = (d.message as string) || ''

      const inds = matchIndustryList(msg)
      if (inds !== null) {
        // Add to industriesSet immediately. The old "wait for trends" gate
        // existed back when industry_hub nodes needed to be placed under
        // trends — those hubs are gone, so gating only causes pools/leads to
        // be created as orphans (no upstream edges → ELK parks them at layer 0).
        inds.forEach(i => {
          ensureScan(i)
          industriesSet.add(i)
        })
        pushFrame(ev.ts_ms)
        continue
      }

      const disc = matchDiscovering(msg)
      if (disc !== null) {
        currentIndustry = disc
        ensureScan(disc)
        pushScanEvent(disc, ev.ts_ms, `Started scan for ${disc}`)
        pushFrame(ev.ts_ms)
        continue
      }

      const sq = matchSearchQueries(msg)
      if (sq !== null) {
        const s = ensureScan(sq.industry)
        pushScanEvent(sq.industry, ev.ts_ms, `Designing searches for ${sq.industry} (${sq.size} firms)`)
        pushFrame(ev.ts_ms)
        void s
        continue
      }

      const fn = matchFetchingNews(msg)
      if (fn !== null && currentIndustry) {
        const s = ensureScan(currentIndustry)
        s.searches = fn
        pushScanEvent(currentIndustry, ev.ts_ms, `Running ${fn} searches across the web`)
        pushFrame(ev.ts_ms)
        continue
      }

      const hf = matchHeadlinesFound(msg)
      if (hf !== null && currentIndustry) {
        const s = ensureScan(currentIndustry)
        s.articles = hf
        pushScanEvent(currentIndustry, ev.ts_ms, `Read ${hf.toLocaleString('en-IN')} articles for ${currentIndustry}`)
        pushFrame(ev.ts_ms)
        continue
      }

      const ci = matchCompaniesInIndustry(msg)
      if (ci !== null) {
        const s = ensureScan(ci.industry)
        industriesSet.add(ci.industry)
        // Smoothly grow the company count instead of snapping from 0 → 172.
        // The pool node is already in the graph (use-flow-builder always
        // creates it when total > 0), but counts crossing zero is still a
        // visual jump — ramp it across a few frames.
        const prev = s.companies
        const target = ci.count
        const delta = target - prev
        const RAMP_STEPS = delta > 30 ? 6 : delta > 10 ? 4 : 1
        for (let i = 1; i < RAMP_STEPS; i++) {
          s.companies = Math.round(prev + (delta * i) / RAMP_STEPS)
          pushFrame(ev.ts_ms)
        }
        s.companies = target
        pushScanEvent(ci.industry, ev.ts_ms, `Identified ${target} companies in ${ci.industry}`)
        pushFrame(ev.ts_ms)
        continue
      }

      const cr = matchClusteringRecent(msg)
      if (cr !== null && currentIndustry) {
        const s = ensureScan(currentIndustry)
        s.recent_articles = cr
        pushScanEvent(currentIndustry, ev.ts_ms, `Analyzing ${cr} recent articles for emerging trends`)
        pushFrame(ev.ts_ms)
        continue
      }

      const ti = matchTrendsIdentified(msg)
      if (ti !== null) {
        const s = ensureScan(ti.industry)
        s.trends = ti.count
        s.status = S.Succeeded
        pushScanEvent(ti.industry, ev.ts_ms, `Spotted ${ti.count} emerging trends in ${ti.industry}`)
        pushFrame(ev.ts_ms)
        continue
      }

      // skip routine log lines from frame generation
      continue
    }

    if (inner === 'company_enriching') {
      const c = (d.company as RecordedCompany) || { company_name: 'unknown' }
      const ind = c.target_industry || c.industry || 'General'
      industriesSet.add(ind)
      const id = slugify(c.company_name)
      enrichedCompanies.set(id, {
        id,
        company_name: c.company_name,
        industry: ind,
        status: S.Running,
      })
      pushFrame(ev.ts_ms)
      continue
    }

    if (inner === 'company_enriched') {
      const c = (d.company as RecordedCompany) || { company_name: 'unknown' }
      const ind = c.target_industry || c.industry || 'General'
      industriesSet.add(ind)
      const id = slugify(c.company_name)
      enrichedCompanies.set(id, {
        id,
        company_name: c.company_name,
        industry: ind,
        ceo_name: c.ceo_name,
        employee_count: parseEmployeeCount(c.employee_count),
        headquarters: c.headquarters,
        revenue: c.revenue,
        founded: c.founded,
        company_summary: c.company_summary,
        buying_readiness: c.buying_readiness,
        buying_readiness_reason: c.buying_readiness_reason,
        hot_signals: c.hot_signals,
        pain_points: c.pain_points,
        key_products: c.key_products,
        key_people: c.key_people,
        recent_partnerships: c.recent_partnerships,
        expansion_signals: c.expansion_signals,
        most_recent_event: c.most_recent_event,
        status: S.Succeeded,
      })
      pushFrame(ev.ts_ms)
      continue
    }

    if (inner === 'autochain_skipped') {
      autochainSkipReason =
        (typeof d.message === 'string' && d.message) ||
        (typeof d.reason === 'string' && d.reason) ||
        'skipped'
      pushFrame(ev.ts_ms)
      continue
    }

    if (inner === 'complete') {
      pipelineStatus = 'complete'
      currentStep = 'complete'
      const summary = (d.summary as { trends?: number; companies?: number; leads?: number }) || {}
      const tNext = summary.trends != null ? summary.trends : trendCount
      const cNext = summary.companies != null ? summary.companies : companyCount
      const lNext = summary.leads != null ? summary.leads : leadCount

      // Smooth large summary deltas the same way as progress events.
      const dT = tNext - trendCount
      const dC = cNext - companyCount
      const dL = lNext - leadCount
      const dPct = 100 - progressPct
      const RAMP_THRESHOLD = 3
      const RAMP_STEPS = 8
      const needsRamp = dT > RAMP_THRESHOLD || dC > RAMP_THRESHOLD || dL > RAMP_THRESHOLD

      if (needsRamp) {
        const prevT = trendCount
        const prevC = companyCount
        const prevL = leadCount
        const prevPct = progressPct
        for (let i = 1; i < RAMP_STEPS; i++) {
          const f = i / RAMP_STEPS
          trendCount = Math.round(prevT + dT * f)
          companyCount = Math.round(prevC + dC * f)
          leadCount = Math.round(prevL + dL * f)
          progressPct = Math.round(prevPct + dPct * f)
          pushFrame(ev.ts_ms)
        }
      }

      trendCount = tNext
      companyCount = cNext
      leadCount = lNext
      progressPct = 100
      enrichedCompanies.forEach((c, key) => {
        if (c.status === S.Running) enrichedCompanies.set(key, { ...c, status: S.Succeeded })
      })
      industryScans.forEach((s, key) => {
        if (s.status === S.Running) industryScans.set(key, { ...s, status: S.Succeeded })
      })
      pushFrame(ev.ts_ms)
      continue
    }
  }

  const lastTs = events.length ? events[events.length - 1].ts_ms : 0
  return {
    frames,
    meta: { runId, totalEvents: events.length, durationMs: lastTs },
  }
}
