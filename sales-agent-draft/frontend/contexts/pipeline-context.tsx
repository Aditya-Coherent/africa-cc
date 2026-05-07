"use client";

import { createContext, useContext, useState, useCallback, useEffect, useRef } from "react";
import { usePipeline, type LogEntry, type PipelineRunOptions, type AutochainState, type IndustryScanEntry } from "@/hooks/use-pipeline";
import { api } from "@/lib/api";
import type { LeadRecord, TrendData, PipelineRunResult, EnrichedCompany } from "@/lib/types";

export type PipelineMode = "industry_first" | "company_first" | "product_first" | null;

export interface PipelineContextValue {
  status: "idle" | "running" | "complete" | "error";
  runId: string | null;
  progress: number;
  currentStep: string;
  messages: LogEntry[];
  result: PipelineRunResult | null;
  error: string | null;
  trendCount: number;
  companyCount: number;
  leadCount: number;
  articleCount: number;
  leads: LeadRecord[];
  trends: TrendData[];
  enrichedCompanies: EnrichedCompany[];
  enrichedTotal: number;
  autochain: AutochainState;
  industryScanData: IndustryScanEntry[];
  lastRunTime: string | null;
  lastMode: PipelineMode;
  initialLoading: boolean;
  /**
   * Monotonic counter that bumps every time the pipeline produces new data
   * (progress milestones + completion). Other dashboard tabs subscribe to it
   * in their fetch effect's deps to refetch in real time without per-page polling.
   */
  dataVersion: number;
  /**
   * Pending count from the desktop client's schedule queue. Single source of
   * truth so the sidebar widget, worklist badge, and desktop tile all agree.
   * Refreshes whenever dataVersion bumps (i.e. pipeline progress or completion).
   */
  desktopQueueCount: number;
  run: (mockMode?: boolean, options?: PipelineRunOptions | string) => Promise<void>;
  reset: () => void;
  forceCancel: () => Promise<void>;
  resume: (runId: string) => Promise<void>;
}

const PipelineContext = createContext<PipelineContextValue | null>(null);

export function PipelineProvider({ children }: { children: React.ReactNode }) {
  const [leads, setLeads] = useState<LeadRecord[]>([]);
  const [trends, setTrends] = useState<TrendData[]>([]);
  const [lastRunTime, setLastRunTime] = useState<string | null>(null);
  const [lastMode, setLastMode] = useState<PipelineMode>(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [dataVersion, setDataVersion] = useState(0);
  const [desktopQueueCount, setDesktopQueueCount] = useState(0);

  const onComplete = useCallback((result: PipelineRunResult) => {
    setLastRunTime(new Date().toLocaleTimeString());
    // Replace (not append) — each run shows only its own fresh results
    if (result.leads.length > 0) setLeads(result.leads);
    if (result.trends.length > 0) setTrends(result.trends);
  }, []);

  const pipeline = usePipeline(onComplete);

  // ── Shared live-data tick ──────────────────────────────────────────────
  // Bump dataVersion on each meaningful pipeline event. Other dashboard tabs
  // (Worklist, Calendar, Analytics) include dataVersion in their fetch effect's
  // deps and re-pull data automatically — no per-page polling required.
  const lastBumpKeyRef = useRef<string>("");
  useEffect(() => {
    const bucket = Math.floor((pipeline.progress || 0) / 10) * 10;
    const key = `${pipeline.status}|${pipeline.currentStep}|${bucket}`;
    if (key !== lastBumpKeyRef.current) {
      lastBumpKeyRef.current = key;
      setDataVersion(v => v + 1);
    }
  }, [pipeline.status, pipeline.currentStep, pipeline.progress]);

  // Intercept run() to clear stale context data immediately + capture mode
  const run = useCallback(
    async (mockMode = false, options?: PipelineRunOptions | string) => {
      const opts = typeof options === "string" ? { mode: options as PipelineRunOptions["mode"] } : (options ?? {}) as PipelineRunOptions;
      const mode = (opts.mode as PipelineMode) ?? null;
      // Clear previous results right away so the UI shows a clean slate
      setLeads([]);
      setTrends([]);
      if (mode) setLastMode(mode);
      await pipeline.run(mockMode, options);
    },
    [pipeline],
  );

  // Load latest data from API on mount (page refresh recovery).
  // Each call is wrapped in a 5-second timeout — if the backend is down,
  // we fail fast and let the page render its empty state instead of hanging.
  //
  // Also detects whether the latest run is still RUNNING — if so, we resume
  // tracking it so the user sees the live log pick up exactly where it left
  // off after a browser reload. This is the cornerstone of "close tab, come
  // back, it's still ticking."
  useEffect(() => {
    const withTimeout = <T,>(p: Promise<T>, ms = 5000): Promise<T> =>
      Promise.race([
        p,
        new Promise<T>((_, reject) =>
          setTimeout(() => reject(new Error("backend unreachable")), ms),
        ),
      ]);

    (async () => {
      try {
        const { leads: freshLeads } = await withTimeout(api.getLatestLeads());
        if (freshLeads.length > 0) setLeads(freshLeads);
      } catch {
        /* no data yet or backend down */
      }
      try {
        // Pull the last few runs instead of just the latest — the newest row
        // might be a half-second-old "running" run while the actionable
        // trends are on the prior completed one.
        const runs = await withTimeout(api.getPipelineRuns(5));
        const stillRunning = runs.find((r) => r.status === "running");
        if (stillRunning) {
          // Fire-and-forget resume — the hook drives its own state updates.
          pipeline.resume(stillRunning.run_id).catch(() => {});
        }
        const latestCompleted = runs.find((r) => r.status === "completed");
        if (latestCompleted) {
          try {
            const result = await withTimeout(api.getPipelineResult(latestCompleted.run_id), 8000);
            if (result.trends.length > 0) setTrends(result.trends);
          } catch {
            // Result too large or backend down — skip trends loading
          }
        }
      } catch {
        /* no runs yet or backend down */
      }
      setInitialLoading(false);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Refresh desktop queue pending count on mount + whenever pipeline data
  // bumps. Single source of truth shared across sidebar widget, worklist
  // badge, and desktop client tile so all three always show the same N.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch("/api/proxy/api/desktop/schedule/pending-count/web", {
          cache: "no-store",
        });
        if (!res.ok) return;
        const data = (await res.json()) as { pending?: number };
        if (!cancelled && typeof data.pending === "number") {
          setDesktopQueueCount(data.pending);
        }
      } catch { /* backend down or endpoint not yet deployed */ }
    })();
    return () => { cancelled = true; };
  }, [dataVersion]);

  // Restore lastMode from localStorage on mount, persist on change
  useEffect(() => {
    const stored = localStorage.getItem("cc_last_mode") as PipelineMode;
    if (stored) setLastMode(stored);
  }, []);
  useEffect(() => {
    if (lastMode) localStorage.setItem("cc_last_mode", lastMode);
  }, [lastMode]);

  const value: PipelineContextValue = {
    ...pipeline,
    run,
    leads,
    trends,
    lastRunTime,
    lastMode,
    initialLoading,
    dataVersion,
    desktopQueueCount,
  };

  return (
    <PipelineContext.Provider value={value}>
      {children}
    </PipelineContext.Provider>
  );
}

export function usePipelineContext(): PipelineContextValue {
  const ctx = useContext(PipelineContext);
  if (!ctx) throw new Error("usePipelineContext must be used within <PipelineProvider>");
  return ctx;
}
