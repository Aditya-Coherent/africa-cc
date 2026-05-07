"use client";

import type React from "react";
import { useState, useCallback, useRef } from "react";
import { api } from "@/lib/api";
import { LS_KEYS } from "@/lib/config";
import { storage } from "@/lib/storage";
import type {
  PipelineStreamEvent,
  PipelineRunResult,
  PipelineStatus,
  EnrichedCompany,
} from "@/lib/types";

export interface LogEntry {
  text: string;
  level: string; // "info" | "warning" | "error" | "debug"
}

/** Per-company autochain status — tracks research → emails → desktop queue. */
export interface AutochainCompanyRow {
  company_name: string;
  research: "pending" | "in_progress" | "done";
  emails: "pending" | "in_progress" | "done";
  batch: "pending" | "queued" | "claimed" | "sent" | "failed";
  email_count: number;
  batch_id: string | null;
  cached_research: boolean;
  cached_emails: boolean;
}

export interface AutochainState {
  active: boolean;
  total: number;
  researched: number;
  emailsGenerated: number;
  batchesQueued: number;
  /** Companies whose chain raised mid-flight — surfaced as Retry on cards. */
  failed: number;
  throttled: boolean;
  throttleUntil: number; // epoch ms — used to show "resuming in Xs"
  degraded: boolean;
  skippedReason: string | null;
  companies: Record<string, AutochainCompanyRow>;
}

/** Result of the server-side total-cap truncation, surfaced via cap_applied SSE. */
export interface CapInfo {
  discovered: number;
  cap: number;
}

/** Per-industry scan data received directly from structured SSE events. */
export interface IndustryScanEntry {
  name: string;
  index: number;
  totalIndustries: number;
  companiesFound: number;
  scanStarted: boolean;
  scanComplete: boolean;
}

export interface PipelineState {
  status: PipelineStatus;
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
  enrichedCompanies: EnrichedCompany[];
  enrichedTotal: number;
  autochain: AutochainState;
  /** Ordered list of industry scans as received from backend SSE events. */
  industryScanData: IndustryScanEntry[];
  /** Cap info if backend truncated the discovered set down to the user's cap. */
  capInfo: CapInfo | null;
}

export interface PipelineRunOptions {
  mode?: "company_first" | "industry_first" | "product_first";
  region?: string;
  industry?: string;
  companies?: string[];
  reportText?: string;
  profileId?: string;
  hours?: number;
  targetSize?: "any" | "startup" | "sme" | "mid" | "large";
}

const INITIAL_AUTOCHAIN: AutochainState = {
  active: false,
  total: 0,
  researched: 0,
  emailsGenerated: 0,
  batchesQueued: 0,
  failed: 0,
  throttled: false,
  throttleUntil: 0,
  degraded: false,
  skippedReason: null,
  companies: {},
};

const INITIAL_STATE: PipelineState = {
  status: "idle",
  runId: null,
  progress: 0,
  currentStep: "",
  messages: [],
  result: null,
  error: null,
  trendCount: 0,
  companyCount: 0,
  leadCount: 0,
  articleCount: 0,
  enrichedCompanies: [],
  enrichedTotal: 0,
  autochain: INITIAL_AUTOCHAIN,
  industryScanData: [],
  capInfo: null,
};

/** Shallow-copy the autochain state and upsert a single company row. */
function upsertCompany(
  prev: AutochainState,
  name: string,
  patch: Partial<AutochainCompanyRow>,
): AutochainState {
  const existing = prev.companies[name] ?? {
    company_name: name,
    research: "pending" as const,
    emails: "pending" as const,
    batch: "pending" as const,
    email_count: 0,
    batch_id: null,
    cached_research: false,
    cached_emails: false,
  };
  return {
    ...prev,
    companies: { ...prev.companies, [name]: { ...existing, ...patch } },
  };
}

/** Read disabled providers from localStorage */
function getDisabledProviders(): string[] {
  try {
    const raw = storage.get(LS_KEYS.disabledProviders);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

/** Read pipeline settings from localStorage */
function getPipelineOverrides(): { country?: string; max_trends?: number; hours?: number } {
  const overrides: { country?: string; max_trends?: number; hours?: number } = {};
  const country = storage.get(LS_KEYS.country);
  if (country) overrides.country = country;
  const maxTrends = storage.get(LS_KEYS.maxTrends);
  if (maxTrends) overrides.max_trends = parseInt(maxTrends, 10);
  const hours = storage.get(LS_KEYS.hoursWindow);
  if (hours) overrides.hours = parseInt(hours, 10);
  return overrides;
}

/** Central SSE event reducer — shared between fresh runs and reconnects. */
function handleEvent(
  event: PipelineStreamEvent,
  setState: React.Dispatch<React.SetStateAction<PipelineState>>,
) {
  if (event.event === "heartbeat") return;

  setState((s) => {
    // Pipeline-stage events
    if (event.event === "progress") {
      return {
        ...s,
        progress: event.progress_pct ?? s.progress,
        currentStep: event.step ?? s.currentStep,
        trendCount: event.trends ?? s.trendCount,
        companyCount: event.companies ?? s.companyCount,
        leadCount: event.leads ?? s.leadCount,
        articleCount: event.articles ?? s.articleCount,
      };
    }

    if (event.event === "log" && event.message) {
      const entry: LogEntry = { text: event.message, level: event.level ?? "info" };
      return { ...s, messages: [...s.messages, entry].slice(-600) };
    }

    if (event.event === "company_enriching" && event.company) {
      // Skeleton card — inserted as soon as enrichment starts so the user sees
      // immediate progress. Replaced in place when `company_enriched` lands.
      const name = event.company.company_name.toLowerCase();
      const exists = s.enrichedCompanies.some(c => c.company_name.toLowerCase() === name);
      if (exists) return s;
      const skeleton: EnrichedCompany = {
        company_name: event.company.company_name,
        industry: event.company.industry ?? "",
        target_industry: event.company.target_industry,
        ceo_name: "", revenue: "", employee_count: "", headquarters: "",
        company_summary: "", buying_readiness: "",
        key_products: [], hot_signals: [], pain_points: [],
        funding_info: "", news_count: 0, articles_extracted: 0, sources_used: [],
        _loading: true,
      };
      return { ...s, enrichedCompanies: [...s.enrichedCompanies, skeleton] };
    }

    if (event.event === "company_enriched" && event.company) {
      // If a skeleton exists for this name, replace it in place; else append.
      const name = event.company.company_name.toLowerCase();
      const idx = s.enrichedCompanies.findIndex(c => c.company_name.toLowerCase() === name);
      const full: EnrichedCompany = { ...event.company, _loading: false };
      const next = idx >= 0
        ? s.enrichedCompanies.map((c, i) => (i === idx ? full : c))
        : [...s.enrichedCompanies, full];
      return {
        ...s,
        enrichedCompanies: next,
        enrichedTotal: event.total_companies ?? s.enrichedTotal,
      };
    }

    if (event.event === "industry_scan_start" && event.industry) {
      const existing = s.industryScanData.find(e => e.name === event.industry);
      if (existing) return s;
      const entry: IndustryScanEntry = {
        name: event.industry,
        index: event.index ?? s.industryScanData.length + 1,
        totalIndustries: event.total ?? s.industryScanData.length + 1,
        companiesFound: 0,
        scanStarted: true,
        scanComplete: false,
      };
      return { ...s, industryScanData: [...s.industryScanData, entry] };
    }

    if (event.event === "industry_scan_found" && event.industry) {
      const updated = s.industryScanData.map(e =>
        e.name === event.industry
          ? { ...e, companiesFound: event.companies ?? 0, scanComplete: true }
          : e
      );
      // If scan_start was missed (e.g. replay), ensure entry exists
      if (!updated.some(e => e.name === event.industry)) {
        updated.push({
          name: event.industry,
          index: event.index ?? updated.length + 1,
          totalIndustries: event.total ?? updated.length + 1,
          companiesFound: event.companies ?? 0,
          scanStarted: true,
          scanComplete: true,
        });
      }
      return { ...s, industryScanData: updated };
    }

    if (event.event === "cancelled") {
      return { ...s, status: "idle" };
    }

    if (event.event === "cap_applied") {
      const discovered = event.discovered ?? 0;
      const cap = event.cap ?? 0;
      const line: LogEntry = {
        text: event.message ?? `Filtered ${discovered} discovered companies down to your profile cap of ${cap}`,
        level: "info",
      };
      return {
        ...s,
        capInfo: { discovered, cap },
        messages: [...s.messages, line].slice(-600),
      };
    }

    if (event.event === "autochain_company_failed" && event.company_name) {
      const name = event.company_name;
      const autochain = upsertCompany(s.autochain, name, { batch: "failed" });
      autochain.failed = (autochain.failed ?? 0) + 1;
      const line: LogEntry = {
        text: `  ⚠ ${name}: email generation failed (${event.error ?? "error"}) — retry from card`,
        level: "warning",
      };
      return { ...s, autochain, messages: [...s.messages, line].slice(-600) };
    }

    // ── Per-company autochain lifecycle events ──
    // Backend emits these as each company moves through the fan-out chain.
    if (event.event === "autochain_company_started" && event.company_name) {
      const name = event.company_name;
      const autochain = upsertCompany(s.autochain, name, { research: "in_progress" });
      const line: LogEntry = { text: `  ${name}: autochain started (research → emails → queue)`, level: "info" };
      return { ...s, autochain, messages: [...s.messages, line].slice(-600) };
    }

    if (event.event === "autochain_company_complete" && event.company_name) {
      const name = event.company_name;
      const emailCount = event.email_count ?? 0;
      const queuedCount = event.queued_count ?? 0;
      const autochain = upsertCompany(s.autochain, name, {
        research: "done",
        emails: "done",
        email_count: emailCount,
        batch: queuedCount > 0 ? "queued" : "pending",
        batch_id: event.batch_id ?? null,
        cached_research: !!event.cached_research,
        cached_emails: !!event.cached_emails,
      });
      autochain.researched = (autochain.researched ?? 0) + 1;
      autochain.emailsGenerated = (autochain.emailsGenerated ?? 0) + 1;
      if (queuedCount > 0) autochain.batchesQueued = (autochain.batchesQueued ?? 0) + 1;
      const line: LogEntry = {
        text: `  [${event.done ?? "?"}/${event.total ?? "?"}] ${name}: ${emailCount} email(s) generated${queuedCount > 0 ? `, ${queuedCount} queued for desktop` : ""}`,
        level: "info",
      };
      return { ...s, autochain, messages: [...s.messages, line].slice(-600) };
    }

    // ── Autochain events ──
    // Each autochain event also pushes a one-liner into `messages` so the
    // terminal body stays informative during fan-out (the pipeline itself
    // has already finished, so its own log stream went quiet).
    if (event.event === "autochain_started") {
      const line: LogEntry = { text: `▶ Auto-chain start · ${event.total ?? 0} companies`, level: "info" };
      // Dedupe: skip adding the log line if it's a replay and already in messages
      const alreadyLogged = event._replay && s.messages.some(m => m.text === line.text);
      return {
        ...s,
        autochain: { ...INITIAL_AUTOCHAIN, active: true, total: event.total ?? 0 },
        messages: alreadyLogged ? s.messages : [...s.messages, line].slice(-200),
      };
    }

    if (event.event === "deep_research_complete" && event.company_name) {
      const name = event.company_name;
      const autochain = upsertCompany(s.autochain, name, {
        research: "done",
        cached_research: !!event.cached,
      });
      autochain.researched = event.done ?? autochain.researched;
      autochain.total = event.total ?? autochain.total;
      const tag = event.cached ? "cached" : "fresh";
      const line: LogEntry = { text: `  ✓ Research (${tag}): ${name} [${autochain.researched}/${autochain.total}]`, level: "info" };
      return { ...s, autochain, messages: [...s.messages, line].slice(-200) };
    }

    if (event.event === "emails_generated" && event.company_name) {
      const name = event.company_name;
      const autochain = upsertCompany(s.autochain, name, {
        emails: "done",
        email_count: event.count ?? 0,
        cached_emails: !!event.cached,
      });
      autochain.emailsGenerated = event.done ?? autochain.emailsGenerated;
      const tag = event.cached ? "cached" : "fresh";
      const count = event.count ?? 0;
      const line: LogEntry = { text: `  ✉ Emails (${tag}): ${name} · ${count} draft${count === 1 ? "" : "s"}`, level: "info" };
      return { ...s, autochain, messages: [...s.messages, line].slice(-200) };
    }

    if (event.event === "desktop_batch_queued" && event.company_name) {
      const name = event.company_name;
      const autochain = upsertCompany(s.autochain, name, {
        batch: "queued",
        batch_id: event.batch_id ?? null,
        email_count: event.email_count ?? s.autochain.companies[name]?.email_count ?? 0,
      });
      autochain.batchesQueued = event.done ?? autochain.batchesQueued;
      const line: LogEntry = { text: `  📦 Queued for desktop: ${name} [${autochain.batchesQueued}/${autochain.total}]`, level: "info" };
      return { ...s, autochain, messages: [...s.messages, line].slice(-200) };
    }

    if (event.event === "autochain_throttled") {
      return {
        ...s,
        autochain: {
          ...s.autochain,
          throttled: true,
          throttleUntil: Date.now() + 1000 * (event.cooldown_sec ?? 30),
        },
        messages: [
          ...s.messages,
          { text: event.message ?? "Provider rate-limited — pausing briefly…", level: "warning" },
        ].slice(-200),
      };
    }

    if (event.event === "autochain_degraded") {
      return {
        ...s,
        autochain: { ...s.autochain, active: false, degraded: true },
        messages: [
          ...s.messages,
          { text: event.message ?? "Autochain degraded — remaining work unfinished.", level: "error" },
        ].slice(-200),
      };
    }

    if (event.event === "autochain_skipped") {
      return {
        ...s,
        autochain: {
          ...s.autochain,
          active: false,
          skippedReason: event.reason ?? "unknown",
        },
        messages: [
          ...s.messages,
          { text: event.message ?? "Autochain skipped.", level: "warning" },
        ].slice(-200),
      };
    }

    if (event.event === "autochain_complete") {
      const r = event.researched ?? s.autochain.researched;
      const e = event.emails_generated ?? s.autochain.emailsGenerated;
      const b = event.batches_queued ?? s.autochain.batchesQueued;
      const line: LogEntry = {
        text: `✔ Auto-chain done · ${r} researched · ${e} email batches · ${b} queued for desktop`,
        level: "info",
      };
      return {
        ...s,
        autochain: {
          ...s.autochain,
          active: false,
          researched: r,
          emailsGenerated: e,
          batchesQueued: b,
        },
        messages: [...s.messages, line].slice(-200),
      };
    }

    return s;
  });
}

/**
 * Core pipeline hook — handles real runs and mock replay via the same SSE path.
 *
 * mockMode=true triggers backend replay of a recorded pipeline run (~45s).
 * mockMode=false triggers a real pipeline run. The SSE format is identical
 * for both — the frontend code path is the same.
 */
export function usePipeline(onComplete?: (result: PipelineRunResult) => void) {
  const [state, setState] = useState<PipelineState>(INITIAL_STATE);
  const cleanupRef = useRef<(() => void) | null>(null);

  const run = useCallback(
    async (mockMode = false, options?: PipelineRunOptions | string) => {
      cleanupRef.current?.();

      setState({
        ...INITIAL_STATE,
        status: "running",
        messages: [
          {
            text: mockMode ? "Starting mock replay..." : "Starting pipeline...",
            level: "info",
          },
        ],
      });

      try {
        const disabledProviders = getDisabledProviders();
        const opts = (typeof options === "string" ? { mode: options as PipelineRunOptions["mode"] } : (options ?? {})) as PipelineRunOptions;
        // Resolve activeProfileId. If the localStorage cache is empty (fresh
        // session, or profile deleted+recreated), fall back to fetching the
        // user's profiles via /api/v1/profiles so the backend always knows
        // which profile to apply caps for. Without this, niche-discovery is
        // skipped and the run silently overshoots per-industry caps.
        let activeProfileId: string | undefined =
          opts.profileId ?? storage.get(LS_KEYS.activeProfileId) ?? undefined;
        if (!activeProfileId) {
          try {
            const { profiles } = await api.listProfiles();
            if (!profiles?.length) {
              throw new Error("No profile configured. Set up your profile before running the pipeline.");
            }
            activeProfileId = profiles[0].profile_id;
            storage.set(LS_KEYS.activeProfileId, activeProfileId);
          } catch (e) {
            const msg = e instanceof Error ? e.message : "Could not load your profile";
            throw new Error(msg);
          }
        }
        const overrides = {
          ...getPipelineOverrides(),
          ...(opts.region ? { country: opts.region } : {}),
          ...(opts.mode ? { mode: opts.mode } : {}),
          ...(opts.industry ? { industry: opts.industry } : {}),
          ...(opts.companies?.length ? { companies: opts.companies } : {}),
          ...(opts.reportText ? { report_text: opts.reportText } : {}),
          ...(activeProfileId ? { profile_id: activeProfileId } : {}),
          ...(typeof opts.hours === "number" ? { hours: opts.hours } : {}),
          ...(opts.targetSize && opts.targetSize !== "any" ? { target_size: opts.targetSize } : {}),
        };
        const { run_id } = await api.runPipeline(mockMode, undefined, disabledProviders, overrides);
        setState((s) => ({ ...s, runId: run_id }));

        const cleanup = api.streamPipeline(
          run_id,
          (event: PipelineStreamEvent) => handleEvent(event, setState),
          async () => {
            try {
              const result = await api.getPipelineResult(run_id);
              setState((s) => ({
                ...s,
                status: "complete",
                progress: 100,
                result,
              }));
              onComplete?.(result);
            } catch {
              setState((s) => ({ ...s, status: "complete", progress: 100 }));
            }
          },
          (err) =>
            setState((s) => ({ ...s, status: "error", error: err })),
        );

        cleanupRef.current = cleanup;
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Pipeline failed";
        const isAlreadyRunning = msg.includes("409") || msg.toLowerCase().includes("already running");
        setState((s) => ({
          ...s,
          status: "error",
          error: isAlreadyRunning
            ? "Pipeline already running. Use Force Reset to cancel the stuck run."
            : msg,
        }));
      }
    },
    [onComplete],
  );

  const reset = useCallback(() => {
    cleanupRef.current?.();
    setState(INITIAL_STATE);
  }, []);

  const forceCancel = useCallback(async () => {
    // Prefer per-run cancel — only halts the caller's own run instead of
    // every user's in-flight pipelines. Falls back to /cancel for the rare
    // case where the local runId is lost.
    const rid = state.runId;
    cleanupRef.current?.();
    try {
      if (rid) {
        await api.stopPipelineRun(rid);
      } else {
        await api.cancelPipeline();
      }
    } catch {
      // Even if cancel fails, reset local state so the UI unblocks
    }
    setState(INITIAL_STATE);
  }, [state.runId]);

  /**
   * Resume tracking an in-flight run after a browser reload. Calls /full-state
   * for a one-shot snapshot, then subscribes to the SSE stream (which replays
   * the event log tail before switching to live events). Safe to call on any
   * run id — no-ops if the run is already terminal and nothing is streaming.
   */
  const resume = useCallback(
    async (runId: string) => {
      cleanupRef.current?.();

      try {
        const snapshot = await api.getPipelineFullState(runId);

        // Hydrate state from the one-shot snapshot so the UI draws immediately.
        setState((s) => {
          const companiesMap: Record<string, AutochainCompanyRow> = {};
          for (const c of snapshot.companies) {
            companiesMap[c.company_name] = {
              company_name: c.company_name,
              research: c.research_status === "done" ? "done" : "pending",
              emails: c.emails_status === "done" ? "done" : "pending",
              batch: c.batch_status === "pending" ? "pending" : (c.batch_status as AutochainCompanyRow["batch"]),
              email_count: c.email_count,
              batch_id: c.batch_id,
              cached_research: false,
              cached_emails: false,
            };
          }
          const ac = snapshot.autochain;
          const pipelineStatus = snapshot.pipeline.status;
          return {
            ...s,
            runId,
            status:
              pipelineStatus === "running"
                ? "running"
                : pipelineStatus === "completed"
                ? "complete"
                : pipelineStatus === "failed" || pipelineStatus === "cancelled"
                ? "error"
                : s.status,
            progress: snapshot.pipeline.progress_pct,
            currentStep: snapshot.pipeline.current_step,
            trendCount: snapshot.pipeline.trends,
            companyCount: snapshot.pipeline.companies,
            leadCount: snapshot.pipeline.leads,
            messages: snapshot.event_log_tail
              .filter((e) => e.event === "log" && e.message)
              .map((e) => ({ text: e.message!, level: e.level ?? "info" })),
            // Rebuild enrichedCompanies from the snapshot tail so a browser
            // reload mid-run shows the cards that were already enriched —
            // mirrors the live handler's company_enriching/enriched logic.
            enrichedCompanies: (() => {
              const seen = new Map<string, EnrichedCompany>();
              for (const e of snapshot.event_log_tail) {
                if (e.event === "company_enriching" && e.company) {
                  const k = e.company.company_name.toLowerCase();
                  if (!seen.has(k)) {
                    seen.set(k, {
                      company_name: e.company.company_name,
                      industry: e.company.industry ?? "",
                      target_industry: e.company.target_industry,
                      ceo_name: "", revenue: "", employee_count: "", headquarters: "",
                      company_summary: "", buying_readiness: "",
                      key_products: [], hot_signals: [], pain_points: [],
                      funding_info: "", news_count: 0, articles_extracted: 0, sources_used: [],
                      _loading: true,
                    });
                  }
                } else if (e.event === "company_enriched" && e.company) {
                  seen.set(e.company.company_name.toLowerCase(), { ...e.company, _loading: false });
                }
              }
              return Array.from(seen.values());
            })(),
            enrichedTotal: snapshot.pipeline.companies ?? s.enrichedTotal,
            // Rebuild industryScanData from replay log on resume
            industryScanData: (() => {
              const entries: IndustryScanEntry[] = [];
              for (const e of snapshot.event_log_tail) {
                if (e.event === "industry_scan_start" && e.industry) {
                  if (!entries.find(x => x.name === e.industry)) {
                    entries.push({ name: e.industry!, index: e.index ?? entries.length + 1, totalIndustries: e.total ?? entries.length + 1, companiesFound: 0, scanStarted: true, scanComplete: false });
                  }
                } else if (e.event === "industry_scan_found" && e.industry) {
                  const ex = entries.find(x => x.name === e.industry);
                  if (ex) { ex.companiesFound = e.companies ?? 0; ex.scanComplete = true; }
                  else entries.push({ name: e.industry!, index: e.index ?? entries.length + 1, totalIndustries: e.total ?? entries.length + 1, companiesFound: e.companies ?? 0, scanStarted: true, scanComplete: true });
                }
              }
              return entries;
            })(),
            autochain: {
              active: !!ac.active,
              total: ac.total ?? 0,
              researched: ac.researched ?? 0,
              emailsGenerated: ac.emails_generated ?? 0,
              batchesQueued: ac.batches_queued ?? 0,
              failed: 0,
              throttled: false,
              throttleUntil: 0,
              degraded: false,
              skippedReason: null,
              companies: companiesMap,
            },
          };
        });

        // Subscribe to live events. The server replays the tail of its event
        // log first (marked with _replay=true) then switches to live events.
        const cleanup = api.streamPipeline(
          runId,
          (event: PipelineStreamEvent) => handleEvent(event, setState),
          async () => {
            try {
              const result = await api.getPipelineResult(runId);
              setState((s) => ({ ...s, status: "complete", progress: 100, result }));
              onComplete?.(result);
            } catch {
              setState((s) => ({ ...s, status: "complete", progress: 100 }));
            }
          },
          (err) => setState((s) => ({ ...s, status: "error", error: err })),
        );
        cleanupRef.current = cleanup;
      } catch {
        // Run not found, or unreadable — quietly leave UI in its current state
      }
    },
    [onComplete],
  );

  return { ...state, run, reset, forceCancel, resume };
}
