"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle, XCircle, Loader2, Play,
  RefreshCw,
} from "lucide-react";
import { api } from "@/lib/api";
import { usePipelineContext } from "@/contexts/pipeline-context";
import { ANALYTICS_PIPELINE_LIMIT } from "@/lib/config";
import { KpiCard } from "@/components/ui/kpi-card";
import { PageHeader, SectionLabel } from "@/components/ui/page-header";
import { SkeletonRow } from "@/components/ui/skeleton";
import type { PipelineRunSummary, OutreachTrackerCompany } from "@/lib/types";

// ── Helpers ──────────────────────────────────────────────────────────

function formatTimeAgo(iso: string): string {
  try {
    const diff = Date.now() - new Date(iso).getTime();
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    return `${Math.floor(hrs / 24)}d ago`;
  } catch { return ""; }
}

function formatRunDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  } catch { return ""; }
}

function formatRunTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  } catch { return ""; }
}

const RUNS_PER_PAGE = 8;

// ── Page ─────────────────────────────────────────────────────────────

export default function AnalyticsPage() {
  const router = useRouter();
  const { dataVersion } = usePipelineContext();
  const [runs, setRuns]               = useState<PipelineRunSummary[]>([]);
  const [loading, setLoading]         = useState(true);
  const [trackerData, setTrackerData] = useState<OutreachTrackerCompany[]>([]);
  const [visibleCount, setVisibleCount] = useState(RUNS_PER_PAGE);
  const [refreshing, setRefreshing]   = useState(false);

  const intervalRef  = useRef<ReturnType<typeof setInterval> | null>(null);
  const fetchingRef  = useRef(false);

  const loadData = useCallback(async (initial = false) => {
    if (fetchingRef.current) return;
    fetchingRef.current = true;
    if (!initial) setRefreshing(true);
    try {
      const [runsData, trackerResult] = await Promise.allSettled([
        api.getPipelineRuns(ANALYTICS_PIPELINE_LIMIT),
        api.getOutreachTracker(),
      ]);
      if (runsData.status === "fulfilled") setRuns(runsData.value);
      if (trackerResult.status === "fulfilled") setTrackerData(trackerResult.value);

      const data = runsData.status === "fulfilled" ? runsData.value : [];
      const hasActive = data.some(r => r.status === "running");
      if (hasActive && !intervalRef.current) {
        intervalRef.current = setInterval(() => loadData(), 30_000);
      } else if (!hasActive && intervalRef.current) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    } catch { /* non-critical */ } finally {
      fetchingRef.current = false;
      if (initial) setLoading(false);
      else setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadData(true);
    return () => { if (intervalRef.current) clearInterval(intervalRef.current); };
  }, [loadData]);

  // Refetch whenever the pipeline emits a progress / completion event (shared dataVersion).
  const firstDataVersionRun = useRef(true);
  useEffect(() => {
    if (firstDataVersionRun.current) { firstDataVersionRun.current = false; return; }
    loadData();
  }, [dataVersion, loadData]);

  // ── Derived stats ────────────────────────────────────────────────
  const completed    = runs.filter(r => r.status === "completed");
  const productive   = completed.filter(r => r.leads_generated > 0);
  const failed       = runs.filter(r => r.status === "failed");
  const activeRuns   = runs.filter(r => r.status === "running");
  const totalRuns    = runs.length;
  const totalTrends  = completed.reduce((s, r) => s + r.trends_detected, 0);
  const totalCompanies = completed.reduce((s, r) => s + r.companies_found, 0);
  const totalLeads   = completed.reduce((s, r) => s + r.leads_generated, 0);
  const successCount = productive.length;

  // Outreach stats from desktop-sent OutreachRecords (not Nylas)
  const allContacts     = trackerData.flatMap(c => c.contacts);
  const totalEmailsSent = allContacts.filter(c => c.sent_at).length;
  const totalReplies    = allContacts.filter(c => c.replied).length;
  const totalFollowupsSent = trackerData.reduce((s, c) => s + c.total_followups_sent, 0);
  const replyRate       = totalEmailsSent > 0 ? Math.round((totalReplies / totalEmailsSent) * 100) : null;

  const displayRuns = runs.filter(r =>
    r.status === "running" ||
    r.leads_generated > 0 ||
    (r.status === "failed" && (r.trends_detected > 0 || r.companies_found > 0))
  );
  const visibleRuns = displayRuns.slice(0, visibleCount);
  const hasMore     = displayRuns.length > visibleCount;

  // ── Analytics list view ──────────────────────────────────────────
  const kpiRow1 = [
    { value: totalRuns,      label: "Total Runs",      description: activeRuns.length > 0 ? `${activeRuns.length} running now` : "scans executed",  color: "var(--text-secondary)" },
    { value: totalTrends,    label: "Trends Tracked",  description: "market signals picked up",   color: "var(--blue)"   },
    { value: totalCompanies, label: "Companies Found", description: "matched to signals",         color: "var(--accent)" },
    { value: totalLeads,     label: "Leads Generated", description: "people ready to contact",    color: "var(--green)"  },
  ];

  const kpiRow2 = [
    { value: `${successCount}/${totalRuns}`,                  label: "Scans Succeeded",  description: failed.length > 0 ? `${failed.length} failed` : "no failures",          color: failed.length > 0 ? "var(--amber)" : "var(--green)" },
    { value: totalEmailsSent > 0 ? totalEmailsSent : "—",     label: "Emails Sent",      description: "via desktop client",                                                      color: "var(--blue)"   },
    { value: totalFollowupsSent > 0 ? totalFollowupsSent : "—", label: "Follow-ups Sent", description: replyRate !== null ? `${replyRate}% reply rate` : "sequence emails sent", color: "var(--accent)" },
    { value: totalReplies > 0 ? totalReplies : "—",           label: "Replies",           description: "contacts replied",                                                       color: "var(--green)"  },
  ];

  return (
    <>
      <PageHeader
        title="Analytics"
        titleAdornment={
          activeRuns.length > 0 ? (
            <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11, color: "var(--accent)", padding: "3px 9px", background: "var(--accent-light)", borderRadius: 5 }}>
              <Loader2 size={10} style={{ animation: "spin 1s linear infinite" }} />
              {activeRuns.length} running
            </span>
          ) : null
        }
        actions={
          <button
            onClick={() => loadData()}
            disabled={refreshing}
            style={{ display: "flex", alignItems: "center", gap: 5, padding: "5px 12px", borderRadius: 7, fontSize: 11, border: "1px solid var(--border)", background: "var(--surface)", color: refreshing ? "var(--text-muted)" : "var(--text-secondary)", cursor: refreshing ? "default" : "pointer" }}
          >
            <RefreshCw size={11} style={{ animation: refreshing ? "spin 1s linear infinite" : "none" }} />
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
        }
      />

      <style>{`
        @media (max-width: 640px) {
          .analytics-kpi-grid { grid-template-columns: repeat(2, 1fr) !important; }
          .run-card-pills { display: none !important; }
          .run-card-view { display: none !important; }
        }
      `}</style>

      <div style={{ flex: 1, overflow: "auto", padding: "16px 20px", display: "flex", flexDirection: "column", gap: 20 }}>

        {/* ── KPI Row 1 ── */}
        <div>
          <SectionLabel>PIPELINE ACTIVITY</SectionLabel>
          <div className="analytics-kpi-grid" style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 10 }}>
            {kpiRow1.map(k => (
              <KpiCard key={k.label} value={k.value as string | number} label={k.label} description={k.description} color={k.color} loading={loading} />
            ))}
          </div>
        </div>

        {/* ── KPI Row 2 ── */}
        <div>
          <SectionLabel>OUTREACH PERFORMANCE</SectionLabel>
          <div className="analytics-kpi-grid" style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 10 }}>
            {kpiRow2.map(k => (
              <KpiCard key={k.label} value={k.value as string | number} label={k.label} description={k.description} color={k.color} loading={loading} />
            ))}
          </div>
        </div>

        {/* ── Scan History ── */}
        <div>
          <SectionLabel>SCAN HISTORY</SectionLabel>

          {loading ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {[0, 1, 2, 3].map(i => <SkeletonRow key={i} avatar={false} lines={2} padding="11px 14px" />)}
            </div>
          ) : displayRuns.length === 0 ? (
            <div style={{ padding: "50px 24px", textAlign: "center", background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 12 }}>
              <Play size={28} style={{ color: "var(--text-xmuted)", margin: "0 auto 12px", display: "block" }} />
              <p style={{ fontSize: 13, color: "var(--text-muted)", fontWeight: 600, marginBottom: 4 }}>No scans yet</p>
              <p style={{ fontSize: 11, color: "var(--text-xmuted)" }}>Go to Dashboard and run a scan to start.</p>
            </div>
          ) : (
            <>
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {visibleRuns.map(run => (
                  <RunCard key={run.run_id} run={run} onOpen={() => run.status === "running" ? router.push("/dashboard") : router.push(`/dashboard?replay=${run.run_id}`)} />
                ))}
              </div>
              {hasMore && (
                <button
                  onClick={() => setVisibleCount(v => v + RUNS_PER_PAGE)}
                  style={{ display: "block", width: "100%", marginTop: 8, padding: "10px", borderRadius: 9, fontSize: 12, fontWeight: 500, border: "1px solid var(--border)", background: "var(--surface)", color: "var(--text-muted)", cursor: "pointer", textAlign: "center" }}
                >
                  Show {Math.min(RUNS_PER_PAGE, displayRuns.length - visibleCount)} more
                </button>
              )}
            </>
          )}
        </div>

      </div>
    </>
  );
}

// ── Scan History Card ────────────────────────────────────────────────

function RunCard({ run, onOpen }: { run: PipelineRunSummary; onOpen: () => void }) {
  const isRunning   = run.status === "running";
  const isFailed    = run.status === "failed";
  const hasLeads    = run.leads_generated > 0;
  const isClickable = hasLeads || isRunning;

  const accentColor = isRunning ? "var(--accent)" : isFailed ? "var(--red)" : "var(--green)";

  return (
    <div
      onClick={isClickable ? onOpen : undefined}
      style={{
        background: "var(--surface)",
        border: "1px solid var(--border)",
        borderRadius: 8,
        padding: "11px 14px",
        cursor: isClickable ? "pointer" : "default",
        transition: "background 120ms",
      }}
      onMouseEnter={e => { if (isClickable) e.currentTarget.style.background = "var(--surface-raised)"; }}
      onMouseLeave={e => { e.currentTarget.style.background = "var(--surface)"; }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>

        {/* Status dot */}
        <div style={{ width: 7, height: 7, borderRadius: "50%", background: accentColor, flexShrink: 0 }} />

        {/* Main content */}
        <div style={{ flex: 1, minWidth: 0 }}>
          {/* Headline — primary weight */}
          <div style={{ fontSize: 13, fontWeight: 600, color: hasLeads ? "var(--text)" : isFailed ? "var(--red)" : "var(--text-muted)", lineHeight: 1.3 }}>
            {isRunning
              ? "Scan in progress…"
              : isFailed ? "Scan failed"
              : hasLeads
                ? `${run.leads_generated} contact${run.leads_generated !== 1 ? "s" : ""} · ${run.companies_found} ${run.companies_found !== 1 ? "companies" : "company"}`
                : "No contacts found"
            }
          </div>
          {/* Meta row — clearly lighter */}
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 3 }}>
            <span style={{ fontSize: 10, color: "var(--text-xmuted)" }}>{formatRunDate(run.started_at)}</span>
            <span style={{ fontSize: 10, color: "var(--text-xmuted)" }}>{formatRunTime(run.started_at)}</span>
            <span style={{ fontSize: 10, color: "var(--border-strong)" }}>·</span>
            <span style={{ fontSize: 10, color: "var(--text-xmuted)" }}>{formatTimeAgo(run.started_at)}</span>
            {!isRunning && !isFailed && hasLeads && (
              <>
                <span style={{ fontSize: 10, color: "var(--border-strong)" }}>·</span>
                <span style={{ fontSize: 10, color: "var(--text-xmuted)" }}>{run.trends_detected} signal{run.trends_detected !== 1 ? "s" : ""}</span>
              </>
            )}
            {isRunning && (
              <>
                <span style={{ fontSize: 10, color: "var(--border-strong)" }}>·</span>
                <span style={{ fontSize: 10, color: "var(--text-xmuted)" }}>{run.current_step.replace(/_/g, " ")}</span>
              </>
            )}
            {isFailed && run.errors?.[0] && (
              <>
                <span style={{ fontSize: 10, color: "var(--border-strong)" }}>·</span>
                <span style={{ fontSize: 10, color: "var(--text-xmuted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 200 }}>{run.errors[0].slice(0, 60)}</span>
              </>
            )}
          </div>
        </div>

        {/* Right: pills (hidden on mobile) or progress */}
        <div className="run-card-pills" style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 5, flexShrink: 0 }}>
          {isRunning && run.progress_pct > 0 && (
            <span style={{ fontSize: 12, fontWeight: 700, color: accentColor }}>{Math.round(run.progress_pct)}%</span>
          )}
          {hasLeads && (
            <div style={{ display: "flex", gap: 4 }}>
              <Pill value={run.trends_detected}  label="signals"   color="var(--blue)"   />
              <Pill value={run.companies_found}   label="companies" color="var(--accent)" />
              <Pill value={run.leads_generated}   label="contacts"  color="var(--green)"  />
            </div>
          )}
          {isClickable && (
            <span className="run-card-view" style={{ fontSize: 10, fontWeight: 600, color: accentColor }}>
              View →
            </span>
          )}
        </div>

      </div>

      {/* Progress bar */}
      {isRunning && run.progress_pct > 0 && (
        <div style={{ marginTop: 8, height: 2, borderRadius: 2, background: "var(--border)", overflow: "hidden" }}>
          <div style={{ height: "100%", width: `${run.progress_pct}%`, background: accentColor, borderRadius: 2, transition: "width 500ms ease" }} />
        </div>
      )}
    </div>
  );
}

function Pill({ value, label, color }: { value: number; label: string; color: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 3, padding: "3px 8px", borderRadius: 6, background: `${color}12`, border: `1px solid ${color}25` }}>
      <span style={{ fontSize: 11, fontWeight: 700, color, lineHeight: 1 }}>{value}</span>
      <span style={{ fontSize: 9, color: "var(--text-xmuted)", fontWeight: 500 }}>{label}</span>
    </div>
  );
}
