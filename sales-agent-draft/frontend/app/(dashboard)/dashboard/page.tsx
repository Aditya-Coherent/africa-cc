"use client";

import { useState, useEffect, useCallback, useMemo, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Zap, Building2, Users, TrendingUp,
  Clock, CheckCircle, XCircle, AlertCircle, Loader2,
  ArrowRight, ChevronRight, Activity, ArrowLeft,
} from "lucide-react";
import { api } from "@/lib/api";
import { DASHBOARD_PIPELINE_LIMIT, DEFAULT_PAGE_LIMIT, LS_KEYS } from "@/lib/config";
import { storage } from "@/lib/storage";
import { formatDate, impactLabel, confidenceColor, displayCompanyName, formatIndustry, MODE_META } from "@/lib/utils";
import { CompanyLogo } from "@/components/ui/company-logo";
import { usePipelineContext } from "@/contexts/pipeline-context";
import { useRunModal } from "@/contexts/run-modal-context";
import { useProfile } from "@/contexts/profile-context";
import type { LeadRecord, HealthResponse, PipelineRunSummary, UserProfile, PipelineRunResult } from "@/lib/types";
import { KpiCard } from "@/components/ui/kpi-card";
import { PageHeader } from "@/components/ui/page-header";
import { LivePipelineCanvas } from "@/components/dashboard/live-pipeline-canvas";
import PipelineCanvas from "@/components/pipeline-canvas";
import { NodeRunningStatus as S } from "@/components/pipeline-canvas/types";
import type { PipelineData, TrendRecord, EnrichedCompany, LeadRecord as CanvasLead } from "@/components/pipeline-canvas/types";

/* ── Lead row ─────────────────────────────────────────────── */

function LeadRow({ lead }: { lead: LeadRecord }) {
  const conf = lead.confidence ?? 0;
  const confColor = confidenceColor(conf).text;

  return (
    <div
      style={{
        display: "flex", alignItems: "center", gap: 12, padding: "10px 14px",
        borderBottom: "1px solid var(--border)",
      }}
    >
      <CompanyLogo domain={lead.company_domain} size={30} />

      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <span style={{ fontSize: 13, fontWeight: 600, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {lead.contact_name || displayCompanyName(lead.company_name)}
          </span>
          {lead.contact_name && (
            <span style={{ fontSize: 10, color: "var(--text-muted)", flexShrink: 0 }}>
              {displayCompanyName(lead.company_name)}
            </span>
          )}
        </div>
        <div style={{ fontSize: 11, color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {lead.trend_title || lead.reason_relevant || lead.lead_type}
        </div>
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
        <span style={{
          fontSize: 10, fontWeight: 600, padding: "2px 6px", borderRadius: 999,
          color: confColor,
          background: conf >= 0.75 ? "var(--green-light)" : conf >= 0.5 ? "var(--amber-light)" : "var(--surface-raised)",
        }}>
          {Math.round(conf * 100)}%
        </span>
        <ChevronRight size={13} style={{ color: "var(--text-muted)" }} />
      </div>
    </div>
  );
}

/* ── Provider badge ───────────────────────────────────────── */

function ProviderBadge({ name, status }: { name: string; status: string }) {
  const isOk = status === "available";
  const isDeg = status === "degraded";

  return (
    <div style={{
      display: "flex", alignItems: "center", gap: 6, padding: "5px 10px",
      borderRadius: 7, border: "1px solid var(--border)", background: "var(--surface-raised)",
      fontSize: 11,
    }}>
      <span style={{
        width: 6, height: 6, borderRadius: "50%", flexShrink: 0,
        background: isOk ? "var(--green)" : isDeg ? "var(--amber)" : "var(--red)",
      }} />
      <span style={{ color: "var(--text-secondary)", fontWeight: 500 }}>
        {name.replace(/_/g, " ")}
      </span>
      <span style={{ color: isOk ? "var(--green)" : isDeg ? "var(--amber)" : "var(--red)", fontWeight: 600 }}>
        {status}
      </span>
    </div>
  );
}

/* ── Run history row ──────────────────────────────────────── */

function RunRow({ run }: { run: PipelineRunSummary }) {
  const isOk = run.status === "complete";
  const isFail = run.status === "error" || run.status === "failed";

  return (
    <div style={{
      display: "flex", alignItems: "center", gap: 12, padding: "8px 14px",
      borderBottom: "1px solid var(--border)", fontSize: 12,
    }}>
      <div style={{ flexShrink: 0, color: isOk ? "var(--green)" : isFail ? "var(--red)" : "var(--text-muted)" }}>
        {isOk ? <CheckCircle size={13} /> : isFail ? <XCircle size={13} /> : <Clock size={13} />}
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ color: "var(--text-secondary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {run.current_step || run.status}
        </div>
        <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 1 }}>
          {formatDate(run.started_at, "medium")}
          {run.elapsed_seconds > 0 && ` · ${Math.round(run.elapsed_seconds / 60)} min`}
        </div>
      </div>
      <div style={{ display: "flex", gap: 10, flexShrink: 0, fontSize: 11, color: "var(--text-secondary)" }}>
        {run.trends_detected > 0 && (
          <span><span className="num" style={{ fontWeight: 600 }}>{run.trends_detected}</span> trends</span>
        )}
        {run.leads_generated > 0 && (
          <span><span className="num" style={{ fontWeight: 600 }}>{run.leads_generated}</span> leads</span>
        )}
      </div>
    </div>
  );
}


/* ── Replay helpers (shared with analytics) ────────────────── */

function slugify(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40);
}

const EMAIL_CONF_LEVELS = [0, 50, 60, 85, 95] as const;
function snapEmailConf(v: number | undefined): 0 | 50 | 60 | 85 | 95 {
  if (!v) return 60;
  let closest: 0 | 50 | 60 | 85 | 95 = EMAIL_CONF_LEVELS[0];
  for (const lvl of EMAIL_CONF_LEVELS) {
    if (Math.abs(lvl - v) < Math.abs(closest - v)) closest = lvl;
  }
  return closest;
}

function buildReplayData(result: PipelineRunResult): PipelineData {
  const trends: TrendRecord[] = result.trends.map((t, i) => ({
    id: t.id || `t${i}`,
    title: t.title,
    summary: t.summary || "",
    severity: (t.severity as TrendRecord["severity"]) || "low",
    level: "macro" as const,
    keywords: t.keywords || [],
    article_count: t.article_count || 0,
    industries: t.industries || [],
    causal_chain: t.causal_chain || [],
    status: S.Succeeded,
  }));

  const industrySet = new Set<string>();
  for (const t of result.trends) {
    for (const ind of (t.industries || [])) industrySet.add(ind);
  }
  if (industrySet.size === 0) industrySet.add("General");
  const industries = Array.from(industrySet);

  const companyMap = new Map<string, typeof result.leads>();
  for (const l of result.leads) {
    const key = l.company_name || "(unknown)";
    if (!companyMap.has(key)) companyMap.set(key, []);
    companyMap.get(key)!.push(l);
  }

  const enrichedCompanies: EnrichedCompany[] = Array.from(companyMap.entries()).map(([name, leads], i) => {
    const rep = leads[0];
    const matchingTrend = result.trends.find(t => t.title === rep.trend_title || t.affected_companies?.includes(name));
    const industry = matchingTrend?.industries?.[0] || industries[i % industries.length];
    return {
      id: `c${i}-${slugify(name)}`,
      company_name: name,
      domain: rep.company_domain || undefined,
      industry,
      headquarters: [rep.company_city, rep.company_state].filter(Boolean).join(", ") || undefined,
      company_summary: rep.company_description || undefined,
      pain_points: rep.pain_point ? [rep.pain_point] : undefined,
      key_products: [],
      hot_signals: [],
      status: S.Succeeded,
    };
  });

  const canvasLeads: CanvasLead[] = result.leads.map((l, i) => {
    const companyIdx = Array.from(companyMap.keys()).indexOf(l.company_name || "(unknown)");
    const company = enrichedCompanies[companyIdx >= 0 ? companyIdx : 0];
    const trendIdx = result.trends.findIndex(t => t.title === l.trend_title);
    return {
      id: `l${i}-${slugify(l.company_name || "")}`,
      company_id: company?.id || "unknown",
      contact: {
        contact_name: l.contact_name || "",
        contact_role: l.contact_role || "",
        email: l.contact_email || undefined,
        email_confidence: snapEmailConf(l.email_confidence),
        verified: false,
      },
      trend_id: trendIdx >= 0 ? `t${trendIdx}` : "t0",
      trend_title: l.trend_title || "",
      lead_type: (l.lead_type as CanvasLead["lead_type"]) || "opportunity",
      hop: ((l.hop === 1 ? 1 : 2) as 1 | 2),
      confidence: l.confidence || 0.6,
    };
  });

  return {
    runId: result.run_id,
    mode: "industry_first",
    status: "complete",
    current_step: "completed",
    progress_pct: 100,
    started_ms: Date.now() - (result.run_time_seconds || 0) * 1000,
    industry_scans: industries.map(name => ({
      name,
      status: S.Succeeded,
      searches: 0,
      articles: 0,
      recent_articles: 0,
      companies: enrichedCompanies.filter(c => c.industry === name).length,
      trends: result.trends.filter(t => (t.industries || []).includes(name)).length,
      events: [],
    })),
    trends,
    industries,
    enriched_companies: enrichedCompanies,
    leads: canvasLeads,
    emails: [],
    autochain: null,
    cost: { inr: 0, tokens: 0, llm_calls: 0 },
    errors: [],
  };
}

/* ── Page ──────────────────────────────────────────────────── */

const DASH_MODE_META = {
  industry_first: { ...MODE_META.industry_first, trendsTitle: "Industry Trends",  leadsTitle: "Industry Leads"  },
  company_first:  { ...MODE_META.company_first,  trendsTitle: "Customer Signals", leadsTitle: "Customer Leads"  },
  product_first:  { ...MODE_META.product_first,  trendsTitle: "Product Trends",   leadsTitle: "Product Leads"   },
} as const;

export default function DashboardPage() {
  return (
    <Suspense fallback={null}>
      <DashboardInner />
    </Suspense>
  );
}

function DashboardInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const replayRunId = searchParams.get("replay");

  const { status, leads: contextLeads, trends, lastRunTime, lastMode, initialLoading, dataVersion } = usePipelineContext();
  const { selectedMode, openModal } = useRunModal();
  const modeMeta = lastMode ? DASH_MODE_META[lastMode] : null;

  const [freshLeads, setFreshLeads] = useState<LeadRecord[]>([]);
  const [leadsLoading, setLeadsLoading] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [runs, setRuns] = useState<PipelineRunSummary[]>([]);
  const [runCount, setRunCount] = useState(0);
  const [pipelineError, setPipelineError] = useState<string | null>(null);
  const [showCanvas, setShowCanvas] = useState(false);

  // Replay state — populated when ?replay=<runId> is in the URL
  const [replayResult, setReplayResult] = useState<PipelineRunResult | null>(null);
  const [replayLoading, setReplayLoading] = useState(false);
  const [replayError, setReplayError] = useState<string | null>(null);

  async function loadHealth() {
    try {
      const h = await api.health();
      setHealth(h);
    } catch { /* non-critical */ }
  }

  async function loadRuns() {
    try {
      const r = await api.getPipelineRuns(DASHBOARD_PIPELINE_LIMIT);
      setRuns(r);
      setRunCount(r.length);
    } catch { /* non-critical */ }
  }

  const loadFreshLeads = useCallback(async () => {
    setLeadsLoading(true);
    try {
      const { leads } = await api.getLatestLeads(5, lastMode || undefined);
      setFreshLeads(leads);
    } catch { /* keep context leads */ } finally {
      setLeadsLoading(false);
    }
  }, [lastMode]);

  /* ── Load health once on mount ── */
  useEffect(() => { loadHealth(); }, []);

  /* ── Refresh runs + leads on mount and every pipeline tick ── */
  useEffect(() => {
    loadRuns();
    loadFreshLeads();
  }, [loadFreshLeads, dataVersion]);

  // Load replay run when ?replay= param is present
  useEffect(() => {
    if (!replayRunId) { setReplayResult(null); setReplayError(null); return; }
    setReplayLoading(true);
    setReplayResult(null);
    setReplayError(null);
    api.getPipelineResult(replayRunId)
      .then(async (r) => {
        try {
          const { leads: dbLeads } = await api.getLeads({ run_id: replayRunId, limit: DEFAULT_PAGE_LIMIT });
          const byCompany = new Map<string, typeof dbLeads[0]>();
          for (const dl of dbLeads) { if (dl.contact_name) byCompany.set(dl.company_name, dl); }
          for (const lead of r.leads) {
            if (!lead.contact_name) {
              const enriched = byCompany.get(lead.company_name);
              if (enriched) {
                lead.contact_name  = enriched.contact_name;
                lead.contact_email = enriched.contact_email || lead.contact_email;
                lead.contact_role  = enriched.contact_role  || lead.contact_role;
              }
            }
          }
        } catch { /* non-critical */ }
        setReplayResult(r);
      })
      .catch(() => setReplayError("Couldn't load this scan's data."))
      .finally(() => setReplayLoading(false));
  }, [replayRunId]);

  const { activeProfile } = useProfile();
  const profileId = activeProfile?.profile_id;
  const profilePref = activeProfile?.path_preference;
  useEffect(() => {
    storage.set(LS_KEYS.pipelineMode, selectedMode);
    if (profileId && profilePref !== selectedMode) {
      api.updateProfile(profileId, { path_preference: selectedMode as UserProfile["path_preference"] }).catch(() => {});
    }
  }, [selectedMode, profileId, profilePref]);

  // Clear leads when pipeline starts, reload when completes
  // Auto-show canvas when pipeline starts running; keep showing through complete
  useEffect(() => {
    if (status === "running") {
      setFreshLeads([]);
      setShowCanvas(true);
    } else if (status === "complete") {
      loadFreshLeads();
      loadRuns();
      // Keep canvas visible after completion so user can inspect the graph
    }
  }, [status, loadFreshLeads]);


  /* ── Derived ── */

  // Only show data if we have completed runs or are still loading
  const hasDataToShow = runCount > 0 || initialLoading;

  const displayLeads = hasDataToShow && freshLeads.length > 0 ? freshLeads : (hasDataToShow ? contextLeads.slice(0, 5) : []);
  const displayTrends = hasDataToShow ? trends : [];
  const isRunning = status === "running";
  const companiesFound = new Set(contextLeads.map(l => l.company_name)).size;
  // Find the most recent completed run — runs[0] can be a currently-running pipeline
  const latestCompletedRun = runs.find(r => r.status === "completed" || r.status === "complete");

  // Count leads per trend using the full contextLeads list
  const leadsPerTrend = contextLeads.reduce<Record<string, number>>((acc, l) => {
    if (l.trend_title) acc[l.trend_title] = (acc[l.trend_title] || 0) + 1;
    return acc;
  }, {});

  const providerEntries = health?.providers
    ? Object.entries(health.providers).filter(([, p]) => p.status !== "available").slice(0, 8)
    : [];
  const allProviderEntries = health?.providers ? Object.entries(health.providers) : [];

  const replayData = useMemo(() => replayResult ? buildReplayData(replayResult) : null, [replayResult]);

  // ── Replay canvas: historical run from ?replay= ──
  if (replayRunId) {
    return (
      <div style={{ display: "flex", flexDirection: "column", height: "100%", background: "var(--bg)", overflow: "hidden" }}>
        <div style={{
          display: "flex", alignItems: "center", gap: 12, padding: "10px 20px",
          background: "var(--surface)", borderBottom: "1px solid var(--border)", flexShrink: 0,
        }}>
          <button
            onClick={() => router.push("/analytics")}
            style={{ display: "flex", alignItems: "center", gap: 6, padding: "5px 12px", borderRadius: 7, border: "1px solid var(--border)", background: "var(--bg)", color: "var(--text-secondary)", fontSize: 11, fontWeight: 600, cursor: "pointer" }}
          >
            <ArrowLeft size={12} /> All Scans
          </button>
          <div style={{ width: 1, height: 18, background: "var(--border)", flexShrink: 0 }} />
          <div style={{ flex: 1, minWidth: 0 }}>
            {replayResult && (
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <span style={{ fontSize: 13, fontWeight: 700, color: "var(--text)" }}>
                  Scan · {replayRunId?.slice(0, 8)}
                </span>
                <span style={{
                  fontSize: 9, fontWeight: 700, padding: "2px 7px", borderRadius: 99,
                  background: replayResult.status === "failed" ? "var(--red-light)" : "var(--green-light)",
                  color: replayResult.status === "failed" ? "var(--red)" : "var(--green)",
                }}>
                  {replayResult.status === "failed" ? "FAILED" : "COMPLETED"}
                </span>
                <div style={{ display: "flex", gap: 14, alignItems: "center" }}>
                  {[
                    { v: replayResult.trends_detected, label: "signals", c: "var(--blue)" },
                    { v: replayResult.companies_found, label: "companies", c: "var(--accent)" },
                    { v: replayResult.leads_generated, label: "contacts", c: "var(--green)" },
                  ].map(({ v, label, c }) => (
                    <span key={label} style={{ display: "flex", alignItems: "center", gap: 3 }}>
                      <span style={{ fontSize: 12, fontWeight: 700, color: c }}>{v}</span>
                      <span style={{ fontSize: 10, color: "var(--text-xmuted)" }}>{label}</span>
                    </span>
                  ))}
                </div>
              </div>
            )}
            <div style={{ fontSize: 10, color: "var(--text-xmuted)", marginTop: 1, fontFamily: "var(--font-mono)" }}>{replayRunId}</div>
          </div>
        </div>
        <div style={{ flex: 1, overflow: "hidden", position: "relative" }}>
          {replayLoading ? (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", height: "100%", gap: 12 }}>
              <Loader2 size={28} style={{ color: "var(--text-xmuted)", animation: "spin 1s linear infinite" }} />
              <span style={{ fontSize: 13, color: "var(--text-muted)" }}>Loading scan…</span>
            </div>
          ) : replayError ? (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", height: "100%", gap: 12 }}>
              <AlertCircle size={28} style={{ color: "var(--text-muted)" }} />
              <span style={{ fontSize: 13, color: "var(--text-secondary)" }}>{replayError}</span>
            </div>
          ) : (
            <PipelineCanvas pipeline={replayData} />
          )}
        </div>
      </div>
    );
  }

  // ── Live canvas mode: replaces content area while pipeline is running/complete ──
  if (showCanvas && (status === "running" || status === "complete")) {
    return (
      <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", minHeight: 0 }}>
        <LivePipelineCanvas onDismiss={() => setShowCanvas(false)} />
      </div>
    );
  }

  return (
    <>
      <PageHeader
        title="Dashboard"
        actions={
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {status === "complete" && (
              <button
                onClick={() => setShowCanvas(true)}
                style={{
                  display: "flex", alignItems: "center", gap: 5,
                  padding: "5px 12px", borderRadius: 7, border: "1px solid var(--accent-border)",
                  background: "var(--accent-light)", color: "var(--accent)",
                  fontSize: 11, fontWeight: 600, cursor: "pointer",
                }}
              >
                <Activity size={11} /> View Pipeline Canvas
              </button>
            )}
            {lastRunTime && (
              <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11, color: "var(--text-muted)", padding: "5px 10px", background: "var(--surface-raised)", borderRadius: 6, border: "1px solid var(--border)" }}>
                <Clock size={10} /> {lastRunTime}
              </span>
            )}
          </div>
        }
      />

      {/* ── Body ── */}
      <div style={{ flex: 1, overflow: "auto", padding: "20px 24px", display: "flex", flexDirection: "column", gap: 18 }}>

        {/* Pipeline error */}
        {pipelineError && (
          <div style={{
            padding: "10px 14px", background: "var(--red-light)", color: "var(--red)",
            borderRadius: 8, fontSize: 12, display: "flex", justifyContent: "space-between", alignItems: "center",
          }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <AlertCircle size={13} /> {pipelineError}
            </span>
            <button onClick={() => setPipelineError(null)} style={{ background: "none", border: "none", color: "var(--red)", cursor: "pointer", fontSize: 16 }}>×</button>
          </div>
        )}

        {/* ── Running indicator ── */}
        {isRunning && (
          <div style={{
            display: "flex", alignItems: "center", gap: 10,
            padding: "12px 16px", borderRadius: 10,
            background: "var(--blue-light)", border: "1px solid var(--blue)",
          }}>
            <Loader2 size={14} style={{ color: "var(--blue)", animation: "spin 1s linear infinite", flexShrink: 0 }} />
            <div>
              <div style={{ fontSize: 13, fontWeight: 600, color: "var(--blue)" }}>Scan in progress</div>
              <div style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 2 }}>
                Analysing market signals, detecting trends, and generating leads…
              </div>
            </div>
          </div>
        )}

        {/* ── KPI row ── */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 12 }}>
          <KpiCard
            label="Sources Referred"
            value={hasDataToShow ? displayTrends.reduce((sum, t) => sum + (t.article_count || 0), 0) : 0}
            color="var(--accent)"
            loading={initialLoading}
            description="Articles analysed"
          />
          <KpiCard
            label="Trends Detected"
            value={hasDataToShow ? displayTrends.length : 0}
            color="var(--blue)"
            loading={initialLoading}
            description="Market trend clusters"
          />
          <KpiCard
            label="Signals Detected"
            value={hasDataToShow ? (latestCompletedRun?.contacts_found || latestCompletedRun?.leads_generated || 0) : 0}
            color="var(--green)"
            loading={initialLoading}
            description="Individuals identified"
          />
          <KpiCard
            label="Companies Found"
            value={hasDataToShow ? (latestCompletedRun?.companies_found ?? 0) : 0}
            color="var(--text-secondary)"
            loading={initialLoading}
            description="Target companies"
          />
        </div>

        {/* ── Latest scan summary ── */}
        {runs.length > 0 && runs[0].status === "complete" && (
          <div className="card" style={{ padding: "14px 18px" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <div style={{ width: 28, height: 28, borderRadius: 7, background: "var(--green-light)", display: "flex", alignItems: "center", justifyContent: "center" }}>
                  <CheckCircle size={14} style={{ color: "var(--green)" }} />
                </div>
                <div>
                  <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text)" }}>Latest Scan Results</div>
                  <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
                    {formatDate(runs[0].started_at, "medium")}
                    {runs[0].elapsed_seconds > 0 && ` · ${Math.round(runs[0].elapsed_seconds / 60)}m`}
                  </div>
                </div>
              </div>
              <button
                onClick={() => router.push(`/analytics/${runs[0].run_id || ""}`)}
                style={{ fontSize: 11, color: "var(--accent)", background: "none", border: "none", cursor: "pointer", display: "flex", alignItems: "center", gap: 3, fontWeight: 500 }}
              >
                View full breakdown <ArrowRight size={11} />
              </button>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 10 }}>
              <KpiCard label="Signals Detected" value={runs[0].trends_detected}  color="var(--accent)" />
              <KpiCard label="Companies Found"  value={companiesFound}           color="var(--blue)"   />
              <KpiCard label="Leads Generated"  value={runs[0].leads_generated}  color="var(--green)"  />
            </div>
            {/* Signal types + Industries */}
            {displayTrends.length > 0 && (
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14, marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                <div>
                  <div style={{ fontSize: 10, fontWeight: 600, color: "var(--text-muted)", letterSpacing: "0.06em", marginBottom: 6 }}>SIGNAL TYPES</div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    {Object.entries(
                      displayTrends.reduce<Record<string, number>>((acc, t) => {
                        const sev = t.severity || "low";
                        acc[sev] = (acc[sev] || 0) + 1;
                        return acc;
                      }, {})
                    ).map(([sev, count]) => {
                      const sevColor = sev === "high" ? "var(--red)" : sev === "medium" ? "var(--amber)" : "var(--green)";
                      const pct = Math.round((count / displayTrends.length) * 100);
                      return (
                        <div key={sev} style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <span style={{ fontSize: 10, fontWeight: 600, color: sevColor, textTransform: "capitalize", width: 52 }}>{sev}</span>
                          <div style={{ flex: 1, height: 5, borderRadius: 3, background: "var(--surface-raised)", overflow: "hidden" }}>
                            <div style={{ width: `${pct}%`, height: "100%", borderRadius: 3, background: sevColor }} />
                          </div>
                          <span style={{ fontSize: 10, fontWeight: 600, color: "var(--text)" }}>{count}</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: 10, fontWeight: 600, color: "var(--text-muted)", letterSpacing: "0.06em", marginBottom: 6 }}>INDUSTRIES COVERED</div>
                  <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                    {[...new Set(displayTrends.flatMap(t => t.industries || []))].slice(0, 6).map(ind => (
                      <span key={ind} style={{ fontSize: 10, padding: "2px 8px", borderRadius: 999, background: "var(--surface-raised)", color: "var(--text-secondary)", border: "1px solid var(--border)" }}>
                        {formatIndustry(ind)}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* ── Two-column: Leads + Trends ── */}
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>

          {/* Recent leads */}
          <div className="card" style={{ display: "flex", flexDirection: "column", overflow: "hidden" }}>
            <div style={{
              padding: "12px 14px", borderBottom: "1px solid var(--border)",
              display: "flex", alignItems: "center", justifyContent: "space-between", flexShrink: 0,
            }}>
              <h2 className="font-display" style={{ fontSize: 14, color: "var(--text)", letterSpacing: "-0.01em" }}>
                {modeMeta ? modeMeta.leadsTitle : "Recent Leads"}
              </h2>
            </div>

            <div style={{ flex: 1, overflow: "auto" }}>
              {initialLoading || leadsLoading ? (
                <div style={{ padding: "10px 14px", display: "flex", flexDirection: "column", gap: 8 }}>
                  {[0, 1, 2, 3, 4].map(i => (
                    <div key={i} style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 0" }}>
                      <div className="skeleton" style={{ width: 32, height: 32, borderRadius: 8, flexShrink: 0 }} />
                      <div style={{ flex: 1 }}>
                        <div className="skeleton" style={{ height: 13, width: "60%", marginBottom: 5 }} />
                        <div className="skeleton" style={{ height: 10, width: "80%" }} />
                      </div>
                    </div>
                  ))}
                </div>
              ) : displayLeads.length === 0 ? (
                <div style={{
                  padding: "36px 20px", textAlign: "center",
                  color: "var(--text-muted)", fontSize: 12,
                }}>
                  <Users size={24} style={{ margin: "0 auto 10px", opacity: 0.3 }} />
                  <div style={{ fontWeight: 500, color: "var(--text-secondary)", marginBottom: 4 }}>No leads yet</div>
                  <div style={{ lineHeight: 1.6, maxWidth: 240, margin: "0 auto" }}>
                    Run a pipeline scan to generate leads.
                  </div>
                </div>
              ) : (
                displayLeads.map((lead, i) => (
                  <LeadRow
                    key={lead.id ?? i}
                    lead={lead}
                  />
                ))
              )}
            </div>
          </div>

          {/* Market trends */}
          <div className="card" style={{ display: "flex", flexDirection: "column", overflow: "hidden" }}>
            <div style={{
              padding: "12px 14px", borderBottom: "1px solid var(--border)",
              display: "flex", alignItems: "center", justifyContent: "space-between", flexShrink: 0,
            }}>
              <h2 className="font-display" style={{ fontSize: 14, color: "var(--text)", letterSpacing: "-0.01em" }}>
                {modeMeta ? modeMeta.trendsTitle : "Market Trends"}
              </h2>
              <span style={{
                fontSize: 11, background: "var(--surface-raised)", color: "var(--text-muted)",
                padding: "2px 8px", borderRadius: 999, border: "1px solid var(--border)",
              }}>
                {displayTrends.length} signals
              </span>
            </div>

            <div style={{ flex: 1, overflow: "auto" }}>
              {initialLoading ? (
                <div style={{ padding: "10px 14px", display: "flex", flexDirection: "column", gap: 8 }}>
                  {[0, 1, 2, 3].map(i => (
                    <div key={i} style={{ padding: "10px 0", borderBottom: "1px solid var(--border)" }}>
                      <div className="skeleton" style={{ height: 13, width: "70%", marginBottom: 6 }} />
                      <div className="skeleton" style={{ height: 10, width: "90%" }} />
                    </div>
                  ))}
                </div>
              ) : displayTrends.length === 0 ? (
                <div style={{
                  padding: "36px 20px", textAlign: "center",
                  color: "var(--text-muted)", fontSize: 12,
                }}>
                  <Activity size={24} style={{ margin: "0 auto 10px", opacity: 0.3 }} />
                  <div style={{ fontWeight: 500, color: "var(--text-secondary)", marginBottom: 4 }}>No trends detected</div>
                  <div style={{ lineHeight: 1.6, maxWidth: 240, margin: "0 auto" }}>
                    Run a scan to detect market trends from live news.
                  </div>
                </div>
              ) : (
                displayTrends.slice(0, 6).map((trend, idx) => (
                  <div
                    key={trend.id || trend.title || idx}
                    style={{
                      padding: "10px 14px", borderBottom: "1px solid var(--border)",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "flex-start", gap: 8, marginBottom: 4 }}>
                      <span style={{
                        fontSize: 10, padding: "2px 7px", borderRadius: 999, flexShrink: 0, marginTop: 1,
                        fontWeight: 600,
                        background: trend.severity === "high" ? "var(--red-light)" :
                          trend.severity === "medium" ? "var(--amber-light)" : "var(--surface-raised)",
                        color: trend.severity === "high" ? "var(--red)" :
                          trend.severity === "medium" ? "var(--amber)" : "var(--text-muted)",
                      }}>
                        {impactLabel(trend.severity)}
                      </span>
                      <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", lineHeight: 1.4, flex: 1 }}>
                        {trend.title}
                      </span>
                      {leadsPerTrend[trend.title] > 0 && (
                        <span style={{ fontSize: 10, fontWeight: 700, color: "var(--green)", background: "var(--green-light)", padding: "1px 7px", borderRadius: 999, flexShrink: 0, marginTop: 1 }}>
                          {leadsPerTrend[trend.title]} lead{leadsPerTrend[trend.title] !== 1 ? "s" : ""}
                        </span>
                      )}
                    </div>
                    {trend.summary && (
                      <div style={{
                        fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.5,
                        overflow: "hidden", display: "-webkit-box",
                        WebkitLineClamp: 2, WebkitBoxOrient: "vertical",
                      }}>
                        {trend.summary}
                      </div>
                    )}
                    {trend.industries?.length > 0 && (
                      <div style={{ display: "flex", gap: 4, marginTop: 5, flexWrap: "wrap" }}>
                        {trend.industries.slice(0, 3).map(ind => (
                          <span key={ind} style={{
                            fontSize: 10, padding: "1px 6px", borderRadius: 999,
                            background: "var(--surface-raised)", color: "var(--text-muted)",
                            border: "1px solid var(--border)",
                          }}>
                            {formatIndustry(ind)}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>


        {/* ── Empty state for fresh profiles ── */}
        {!hasDataToShow && status === "idle" && !initialLoading && (
          <div style={{
            display: "flex", alignItems: "center", gap: 12,
            padding: "14px 18px", borderRadius: 10,
            background: "var(--accent-light)", border: "1px solid var(--border)",
          }}>
            <Zap size={16} style={{ color: "var(--accent)", flexShrink: 0 }} />
            <div>
              <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text)", marginBottom: 2 }}>
                Ready to get started
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                Click <strong>Run Scan</strong> above to detect market trends and generate B2B leads automatically.
              </div>
            </div>
          </div>
        )}
      </div>

    </>
  );
}
