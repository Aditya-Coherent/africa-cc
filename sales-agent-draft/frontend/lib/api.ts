import type {
  LeadRecord,
  LeadListResponse,
  RunPipelineResponse,
  PipelineRunResult,
  PipelineRunSummary,
  PipelineStreamEvent,
  HealthResponse,
  CompanySearchResponse,
  CompanyNewsResponse,
  GenerateLeadsResponse,
  SavedCompany,
  SavedCompanyListResponse,
  PersonRecord,
  UserProfile,
  ProfileListResponse,
  CreateProfileRequest,
  // Module types
  EmailStatus,
  EmailTrackingEvent,
  NylasSendResponse,
  UserPlan,
  CalendarEvent,
  FollowupRecord,
  OutreachTrackerCompany,
} from "./types";

// All client-side calls go through the server-side proxy, which attaches the Bearer token.
// This keeps access tokens off the browser. The proxy route lives at /api/proxy/[...path].
const API_BASE = "/api/proxy";

// ── Core fetch wrapper ─────────────────────────────

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    // Extract FastAPI's `detail` field so users see a clean message, not raw JSON
    try {
      const parsed = JSON.parse(text);
      const detail = parsed?.detail;
      if (typeof detail === "string") throw new Error(detail);
      if (Array.isArray(detail)) throw new Error(detail.map((d: { msg?: string }) => d.msg ?? String(d)).join("; "));
    } catch (e) {
      if (!(e instanceof SyntaxError)) throw e;
    }
    throw new Error(text || res.statusText);
  }
  return res.json() as Promise<T>;
}

// ── SSE stream helper (pipeline progress) ──

function createSSEStream<T>(
  url: string,
  onEvent: (event: T) => void,
  onDone: () => void,
  onError: (err: string) => void,
  isDone: (event: T) => boolean,
  getError: (event: T) => string | null,
): () => void {
  let retryCount = 0;
  const MAX_RETRIES = 3;
  const RETRY_DELAYS = [2000, 4000, 6000];
  let currentEs: EventSource | null = null;
  let closed = false;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;

  function connect() {
    if (closed) return;
    const es = new EventSource(url);
    currentEs = es;

    es.onmessage = (e) => {
      try {
        const event = JSON.parse(e.data) as T;
        retryCount = 0;
        onEvent(event);

        const errMsg = getError(event);
        if (isDone(event)) {
          es.close();
          onDone();
        } else if (errMsg) {
          es.close();
          onError(errMsg);
        }
      } catch {
        // ignore malformed frames
      }
    };

    es.onerror = () => {
      es.close();
      if (closed) return;
      if (retryCount < MAX_RETRIES) {
        const delay = RETRY_DELAYS[retryCount] ?? 6000;
        retryCount++;
        retryTimer = setTimeout(connect, delay);
      } else {
        onError("Stream disconnected after retries");
      }
    };
  }

  connect();

  return () => {
    closed = true;
    if (retryTimer) clearTimeout(retryTimer);
    currentEs?.close();
  };
}

// ── Endpoints ──────────────────────────────────────

export const api = {
  /** GET /health — provider status + config */
  health(): Promise<HealthResponse> {
    return apiFetch("/health");
  },

  /** GET /settings/mock-mode — whether the backend is running in mock mode */
  getMockMode(): Promise<{ enabled: boolean }> {
    return apiFetch("/settings/mock-mode");
  },

  /** POST /api/v1/pipeline/run — start pipeline, returns run_id */
  async runPipeline(
    mockMode = false,
    replayRunId?: string,
    disabledProviders?: string[],
    overrides?: {
      country?: string;
      max_trends?: number;
      mode?: "company_first" | "industry_first" | "product_first";
      industry?: string;
      companies?: string[];
      report_text?: string;
      profile_id?: string;
      hours?: number;
      target_size?: "any" | "startup" | "sme" | "mid" | "large";
    },
  ): Promise<RunPipelineResponse> {
    return apiFetch("/api/v1/pipeline/run", {
      method: "POST",
      body: JSON.stringify({
        mock_mode: mockMode,
        ...(replayRunId ? { replay_run_id: replayRunId } : {}),
        ...(disabledProviders?.length ? { disabled_providers: disabledProviders } : {}),
        ...(overrides?.country ? { country: overrides.country } : {}),
        ...(overrides?.max_trends ? { max_trends: overrides.max_trends } : {}),
        ...(overrides?.mode ? { mode: overrides.mode } : {}),
        ...(overrides?.industry ? { industry: overrides.industry } : {}),
        ...(overrides?.companies?.length ? { companies: overrides.companies } : {}),
        ...(overrides?.report_text ? { report_text: overrides.report_text } : {}),
        ...(overrides?.profile_id ? { profile_id: overrides.profile_id } : {}),
        ...(typeof overrides?.hours === "number" ? { hours: overrides.hours } : {}),
        ...(overrides?.target_size && overrides.target_size !== "any" ? { target_size: overrides.target_size } : {}),
      }),
    });
  },

  /** GET /api/v1/pipeline/result/{runId} — full results after completion */
  getPipelineResult(runId: string): Promise<PipelineRunResult> {
    return apiFetch(`/api/v1/pipeline/result/${runId}`);
  },

  /** GET /api/v1/trends/search?title=... — fetch a single trend's full data by title */
  getTrendByTitle(title: string): Promise<import("./types").TrendData> {
    return apiFetch(`/api/v1/trends/search?title=${encodeURIComponent(title)}`);
  },

  /** GET /api/v1/pipeline/status/{runId} — polling fallback */
  getPipelineStatus(runId: string): Promise<PipelineRunSummary> {
    return apiFetch(`/api/v1/pipeline/status/${runId}`);
  },

  /** GET /api/v1/pipeline/runs — recent pipeline run history */
  getPipelineRuns(limit = 20): Promise<PipelineRunSummary[]> {
    return apiFetch(`/api/v1/pipeline/runs?limit=${limit}`);
  },

  /** GET /api/v1/leads — filtered lead list with pagination */
  getLeads(params?: {
    run_id?: string;
    hop?: number;
    lead_type?: string;
    min_confidence?: number;
    company_name?: string;
    limit?: number;
    offset?: number;
  }): Promise<LeadListResponse> {
    const qs = new URLSearchParams();
    if (params?.run_id) qs.set("run_id", params.run_id);
    if (params?.hop !== undefined) qs.set("hop", String(params.hop));
    if (params?.lead_type) qs.set("lead_type", params.lead_type);
    if (params?.min_confidence !== undefined)
      qs.set("min_confidence", String(params.min_confidence));
    if (params?.company_name) qs.set("company_name", params.company_name);
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    if (params?.offset !== undefined) qs.set("offset", String(params.offset));
    const query = qs.toString();
    return apiFetch(`/api/v1/leads${query ? `?${query}` : ""}`);
  },

  /** GET /api/v1/leads/{id} — single lead by ID */
  getLead(leadId: number): Promise<LeadRecord> {
    return apiFetch(`/api/v1/leads/${leadId}`);
  },

  /** GET /api/v1/leads/latest — leads from most recent completed run (optionally filtered by mode) */
  getLatestLeads(limit = 50, mode?: string): Promise<LeadListResponse> {
    const params = new URLSearchParams({ limit: String(limit) });
    if (mode) params.set("mode", mode);
    return apiFetch(`/api/v1/leads/latest?${params}`);
  },

  /** POST /api/v1/leads/{leadId}/enrich — find contacts + generate outreach */
  async enrichLead(leadId: number): Promise<{
    success: boolean;
    contacts_found: number;
    outreach_generated: number;
    people: PersonRecord[];
    error: string;
  }> {
    return apiFetch(`/api/v1/leads/${leadId}/enrich`, { method: "POST" });
  },

  /** POST /settings — update runtime settings (all configurable fields) */
  updateSettings(settings: Record<string, unknown>): Promise<{ updated: Record<string, unknown>; current: Record<string, unknown> }> {
    return apiFetch("/settings", {
      method: "POST",
      body: JSON.stringify(settings),
    });
  },

  /** POST /api/v1/feedback — submit rating */
  submitFeedback(payload: {
    feedback_type: "trend" | "lead";
    item_id: string;
    rating: string;
    metadata?: Record<string, unknown>;
  }): Promise<{ saved: boolean }> {
    return apiFetch("/api/v1/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  /** POST /api/v1/pipeline/cancel — force-cancel all active runs */
  cancelPipeline(): Promise<{ cancelled: number; message: string }> {
    return apiFetch("/api/v1/pipeline/cancel", { method: "POST" });
  },

  /** POST /api/v1/pipeline/{run_id}/stop — per-run soft cancel (preferred). */
  stopPipelineRun(runId: string): Promise<{ run_id: string; signalled: boolean; status: string }> {
    return apiFetch(`/api/v1/pipeline/${runId}/stop`, { method: "POST" });
  },

  /** GET /api/v1/pipeline/{run_id}/full-state — aggregate snapshot for re-sync. */
  getPipelineFullState(runId: string): Promise<import("./types").PipelineFullState> {
    return apiFetch(`/api/v1/pipeline/${runId}/full-state`);
  },

  /** POST /api/v1/companies/search — company or industry search */
  searchCompanies(query: string): Promise<CompanySearchResponse> {
    return apiFetch("/api/v1/companies/search", {
      method: "POST",
      body: JSON.stringify({ query }),
    });
  },

  /** POST /api/v1/companies/generate-emails — personalized outreach emails for all stakeholders */
  async generateOutreachEmails(
    companyName: string,
    targetIndustry?: string,
    ticker?: string,
    existingContext?: Record<string, unknown>,
  ): Promise<import("./types").OutreachEmailsResponse> {
    // 10 min timeout — cold-start companies hit smart_crawl (~100s for 25 BFS pages)
    // + Apollo reveal (~15s for 14 contacts) + LLM drafting with retry bursts
    // (~30-60s). Budget of 600s covers the 95th-percentile case; the modal polls
    // cache on reopen so users don't need to keep the tab focused.
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 600_000);
    try {
      return await apiFetch("/api/v1/companies/generate-emails", {
        method: "POST",
        body: JSON.stringify({
          company_name: companyName,
          target_industry: targetIndustry || "",
          ticker: ticker || "",
          existing_context: existingContext || {},
        }),
        signal: controller.signal,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        throw new Error("Email generation timed out after 10 minutes. The backend may still be processing — reopen the modal in a minute to see results.");
      }
      throw err;
    } finally {
      clearTimeout(timeout);
    }
  },

  /** POST /api/v1/companies/generate-emails/stream — SSE variant of generate-emails.
   *
   *  Streams per-stakeholder emails as they're drafted. The returned promise
   *  resolves with the FINAL authoritative result (from the `complete` event).
   *  Intermediate phases/progress/emails are delivered to the callbacks so the
   *  UI can render incrementally instead of waiting for the full batch.
   */
  async streamOutreachEmails(
    companyName: string,
    targetIndustry?: string,
    ticker?: string,
    existingContext?: Record<string, unknown>,
    callbacks: {
      onPhase?: (phase: string, message: string) => void;
      onProgress?: (done: number, total: number, phase?: string) => void;
      onStrategy?: (initiatives: import("./types").InferredInitiative[]) => void;
      onEmail?: (email: import("./types").OutreachEmail) => void;
    } = {},
  ): Promise<import("./types").OutreachEmailsResponse> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 600_000); // 10 min hard ceiling
    try {
      const res = await fetch(`${API_BASE}/api/v1/companies/generate-emails/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
        body: JSON.stringify({
          company_name: companyName,
          target_industry: targetIndustry || "",
          ticker: ticker || "",
          existing_context: existingContext || {},
        }),
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        const text = await res.text().catch(() => res.statusText);
        throw new Error(text || `stream failed: ${res.status}`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let finalResult: import("./types").OutreachEmailsResponse | null = null;
      let errorMessage: string | null = null;

      // SSE frames end with a blank line. sse-starlette emits "\r\n" by default,
      // so normalize CRLF → LF before scanning for the frame separator — otherwise
      // indexOf("\n\n") never matches and nothing ever parses.
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        let sep;
        while ((sep = buffer.indexOf("\n\n")) !== -1) {
          const frame = buffer.slice(0, sep);
          buffer = buffer.slice(sep + 2);
          const dataLines = frame
            .split("\n")
            .filter(l => l.startsWith("data:"))
            .map(l => l.slice(5).trimStart());
          if (!dataLines.length) continue;
          const payload = dataLines.join("\n");
          let evt: { event: string; [k: string]: unknown };
          try {
            evt = JSON.parse(payload);
          } catch {
            continue; // skip malformed chunk
          }
          switch (evt.event) {
            case "phase":
              callbacks.onPhase?.(String(evt.phase ?? ""), String(evt.message ?? ""));
              break;
            case "progress":
              callbacks.onProgress?.(
                Number(evt.done ?? 0),
                Number(evt.total ?? 0),
                evt.phase ? String(evt.phase) : undefined,
              );
              break;
            case "strategy":
              callbacks.onStrategy?.((evt.initiatives as import("./types").InferredInitiative[]) ?? []);
              break;
            case "email":
              callbacks.onEmail?.(evt.data as import("./types").OutreachEmail);
              break;
            case "complete":
              finalResult = evt.result as import("./types").OutreachEmailsResponse;
              break;
            case "error":
              errorMessage = String(evt.message ?? "Streaming email generation failed");
              break;
          }
        }
      }

      if (errorMessage) throw new Error(errorMessage);
      if (!finalResult) throw new Error("Stream ended without a final result");
      return finalResult;
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        throw new Error("Email generation timed out after 10 minutes. The backend may still be processing — reopen the modal in a minute.");
      }
      throw err;
    } finally {
      clearTimeout(timeout);
    }
  },

  /** POST /api/v1/companies/deep-research — free multi-source deep research + GPT synthesis */
  async deepResearch(
    companyName: string,
    targetIndustry?: string,
    existingContext?: Record<string, unknown>,
    externalSignal?: AbortSignal,
  ): Promise<import("./types").DeepResearchReport> {
    const controller = new AbortController();
    const onExternalAbort = () => controller.abort();
    if (externalSignal) {
      if (externalSignal.aborted) controller.abort();
      else externalSignal.addEventListener("abort", onExternalAbort);
    }
    const timeout = setTimeout(() => controller.abort(), 300_000); // 5 min safety net
    try {
      return await apiFetch("/api/v1/companies/deep-research", {
        method: "POST",
        body: JSON.stringify({
          company_name: companyName,
          target_industry: targetIndustry || "",
          existing_context: existingContext || {},
        }),
        signal: controller.signal,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        if (externalSignal?.aborted) throw err; // caller-initiated, let them swallow
        throw new Error("Deep research timed out after 5 minutes. The backend may still be processing — try reopening the modal in a minute.");
      }
      throw err;
    } finally {
      clearTimeout(timeout);
      if (externalSignal) externalSignal.removeEventListener("abort", onExternalAbort);
    }
  },

  /** POST /api/v1/companies/{companyId}/generate-leads — on-demand lead gen (long-running, 2-3 min) */
  async generateLeads(companyId: string, companyName: string, domain: string): Promise<GenerateLeadsResponse> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 180_000); // 3 min
    try {
      return await apiFetch(`/api/v1/companies/${companyId}/generate-leads`, {
        method: "POST",
        body: JSON.stringify({ company_name: companyName, domain }),
        signal: controller.signal,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        throw new Error("Lead generation timed out (3 min). The backend may still be processing — try refreshing in a minute.");
      }
      throw err;
    } finally {
      clearTimeout(timeout);
    }
  },

  /** GET /api/v1/companies/saved — all previously searched companies */
  getSavedCompanies(limit = 50): Promise<SavedCompanyListResponse> {
    return apiFetch(`/api/v1/companies/saved?limit=${limit}`);
  },

  /** GET /api/v1/companies/saved/{id} — single saved company with contacts */
  getSavedCompany(companyId: string): Promise<SavedCompany> {
    return apiFetch(`/api/v1/companies/saved/${companyId}`);
  },

  /** DELETE /api/v1/companies/saved/{id} — remove from Worklist */
  deleteSavedCompany(companyId: string): Promise<void> {
    return apiFetch(`/api/v1/companies/saved/${companyId}`, { method: "DELETE" });
  },

  /** GET /api/v1/companies/{id}/news — paginated company news from ChromaDB */
  getCompanyNews(companyId: string, page = 1, perPage = 20): Promise<CompanyNewsResponse> {
    return apiFetch(`/api/v1/companies/${companyId}/news?page=${page}&per_page=${perPage}`);
  },

  /** SSE stream for pipeline progress + autochain fan-out.
   *
   * The stream stays open until one of the terminal events fires. Pipeline
   * `complete` no longer closes it — autochain continues streaming research
   * / email / desktop-batch updates until `autochain_complete` (or the
   * cancelled/error/degraded variants) arrives.
   */
  streamPipeline(
    runId: string,
    onEvent: (event: PipelineStreamEvent) => void,
    onDone: () => void,
    onError: (err: string) => void,
  ): () => void {
    return createSSEStream(
      `${API_BASE}/api/v1/pipeline/stream/${runId}`,
      onEvent, onDone, onError,
      (e) =>
        e.event === "autochain_complete" ||
        e.event === "autochain_degraded" ||
        e.event === "autochain_skipped" ||
        e.event === "cancelled",
      (e) => e.event === "error" ? (e.message ?? "Pipeline failed") : null,
    );
  },


  // ── Profiles ──────────────────────────────────

  async listProfiles(): Promise<ProfileListResponse> {
    const data = await apiFetch<UserProfile[] | ProfileListResponse>("/api/v1/profiles");
    if (Array.isArray(data)) return { profiles: data, total: data.length };
    return data as ProfileListResponse;
  },

  async createProfile(data: CreateProfileRequest): Promise<UserProfile> {
    const profileId = (data.user_name || "profile")
      .toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "")
      + "_" + Date.now().toString(36);
    return apiFetch("/api/v1/profiles", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId, ...data }),
    });
  },

  getProfile(profileId: string): Promise<UserProfile> {
    return apiFetch(`/api/v1/profiles/${profileId}`);
  },

  updateProfile(profileId: string, data: Partial<CreateProfileRequest>): Promise<UserProfile> {
    return apiFetch(`/api/v1/profiles/${profileId}`, {
      method: "PUT",
      body: JSON.stringify(data),
    });
  },

  enrichDomain(website: string, signal?: AbortSignal): Promise<import("./types").DomainSuggestions> {
    return apiFetch("/api/v1/onboarding/enrich-domain", {
      method: "POST",
      body: JSON.stringify({ website }),
      signal,
    });
  },

  /** POST /api/v1/profiles/test-extract-industries — test endpoint (no auth) for debugging */
  testExtractIndustries(
    domain: string,
    companyName?: string,
    signal?: AbortSignal,
  ): Promise<{ success: boolean; domain: string; elapsed_sec: number; found_industries: string[]; has_products: boolean; has_services: boolean }> {
    return apiFetch("/api/v1/profiles/test-extract-industries", {
      method: "POST",
      body: JSON.stringify({ domain, company_name: companyName }),
      signal,
    });
  },

  /** POST /api/v1/profiles/extract-target-industries — suggest 10 target industries via LLM (no crawl, fast) */
  extractTargetIndustries(
    companyName: string,
    companySummary?: string,
    offerings?: Array<{ name: string; description?: string; value_prop?: string }>,
    signal?: AbortSignal,
    discoveryAnswers?: Array<{ question_id: string; question: string; answer: string }>,
  ): Promise<{ company_name: string; suggested_industries: string[] }> {
    return apiFetch("/api/v1/profiles/extract-target-industries", {
      method: "POST",
      body: JSON.stringify({
        company_name: companyName,
        company_summary: companySummary,
        offerings,
        discovery_answers: discoveryAnswers,
      }),
      signal,
    });
  },

  /** POST /api/v1/profiles/discovery/next-question — adaptive 3-question discovery driven by LLM */
  discoveryNextQuestion(
    companyName: string,
    companySummary?: string,
    offerings?: Array<{ name: string; description?: string; value_prop?: string }>,
    priorAnswers?: Array<{ question_id: string; question: string; answer: string }>,
    signal?: AbortSignal,
  ): Promise<{
    done: boolean;
    question_id?: string;
    question?: string;
    choices?: string[];
    allow_text?: boolean;
    index: number;
    total: number;
  }> {
    return apiFetch("/api/v1/profiles/discovery/next-question", {
      method: "POST",
      body: JSON.stringify({
        company_name: companyName,
        company_summary: companySummary,
        offerings,
        prior_answers: priorAnswers,
      }),
      signal,
    });
  },

  /** POST /api/v1/pipeline/extract-catalog — single shot: PDF → structured products (no DB save) */
  async extractCatalog(
    file: File,
    companyName: string = "",
    signal?: AbortSignal,
  ): Promise<{ products: Array<{ name: string; description?: string; value_prop?: string; type?: string; target_industries?: string[]; target_roles?: string[]; pain_points_solved?: string[]; use_cases?: string[]; differentiators?: string[] }>; company_overview: string; num_products: number; extraction_time_ms: number }> {
    const formData = new FormData();
    formData.append("file", file);
    if (companyName) formData.append("company_name", companyName);
    const res = await fetch(`${API_BASE}/api/v1/pipeline/extract-catalog`, {
      method: "POST",
      body: formData,
      signal,
    });
    if (!res.ok) {
      const text = await res.text().catch(() => res.statusText);
      throw new Error(`API ${res.status}: ${text}`);
    }
    return res.json();
  },

  // ── Email / Nylas (modules) ──────────────────

  /** GET /api/v1/email/status — Nylas grant connection status */
  getEmailStatus(): Promise<EmailStatus> {
    return apiFetch("/api/v1/email/status");
  },

  /** GET /api/v1/email/connect — get Nylas OAuth URL */
  getEmailConnectUrl(provider?: string): Promise<{ oauth_url: string }> {
    const q = provider ? `?provider=${encodeURIComponent(provider)}` : "";
    return apiFetch(`/api/v1/email/connect${q}`);
  },

  /** DELETE /api/v1/email/disconnect — revoke Nylas grant */
  disconnectEmail(): Promise<{ ok: boolean }> {
    return apiFetch("/api/v1/email/disconnect", { method: "DELETE" });
  },

  /** GET /api/v1/email/events — tracking events (sent/opened/clicked/bounced) */
  getEmailEvents(limit = 25): Promise<EmailTrackingEvent[]> {
    return apiFetch(`/api/v1/email/events?limit=${limit}`);
  },

  /** POST /api/v1/email/send/{leadId} — send email via connected Nylas account */
  sendViaEmail(leadId: number): Promise<NylasSendResponse> {
    return apiFetch(`/api/v1/email/send/${leadId}`, { method: "POST" });
  },

  // ── Billing / Plans (modules) ───────────────────

  /** GET /api/v1/billing/current — authenticated user's active plan */
  getCurrentPlan(): Promise<UserPlan> {
    return apiFetch("/api/v1/billing/current");
  },

  // ── Desktop client (PAT + batch transfer) ────────────────────────
  getDesktopPatStatus(): Promise<{ has_pat: boolean; created_at: string | null }> {
    return apiFetch("/api/desktop/pat");
  },
  generateDesktopPat(): Promise<{ pat: string; created_at: string }> {
    return apiFetch("/api/desktop/pat", { method: "POST" });
  },
  revokeDesktopPat(): Promise<{ revoked: boolean }> {
    return apiFetch("/api/desktop/pat", { method: "DELETE" });
  },
  transferToDesktop(args: {
    company_name: string;
    target_industry?: string;
    payload: unknown;
  }): Promise<{ batch_id: string; queued_emails: number }> {
    return apiFetch("/api/desktop/transfer", {
      method: "POST",
      body: JSON.stringify(args),
    });
  },

  // ── Calendar ─────────────────────────────────────────────────────────
  getCalendarEvents(start?: string, end?: string): Promise<CalendarEvent[]> {
    const params = new URLSearchParams();
    if (start) params.set("start", start);
    if (end)   params.set("end",   end);
    const qs = params.toString();
    return apiFetch(`/api/v1/calendar/events${qs ? `?${qs}` : ""}`);
  },
  getOutreachTracker(): Promise<OutreachTrackerCompany[]> {
    return apiFetch("/api/v1/calendar/tracker");
  },

  // ── Followup ─────────────────────────────────────────────────────────
  getFollowupsDue(): Promise<FollowupRecord[]> {
    return apiFetch("/api/v1/followup/due");
  },
  getFollowupsAll(): Promise<FollowupRecord[]> {
    return apiFetch("/api/v1/followup/all");
  },
  sendFollowup(recordId: string): Promise<{ batch_id: string; mode: string; subject: string }> {
    return apiFetch(`/api/v1/followup/send/${recordId}`, { method: "POST" });
  },
  dismissFollowup(recordId: string): Promise<{ ok: boolean }> {
    return apiFetch(`/api/v1/followup/dismiss/${recordId}`, { method: "POST" });
  },
  snoozeFollowup(recordId: string, days: number): Promise<{ ok: boolean; followup_due_at: string }> {
    return apiFetch(`/api/v1/followup/snooze/${recordId}`, {
      method: "POST",
      body: JSON.stringify({ days }),
    });
  },
};

// Backward-compatible standalone exports (used by profile-context, onboarding)
export const listProfiles = api.listProfiles.bind(api);
export const createProfile = api.createProfile.bind(api);
export const getProfile = api.getProfile.bind(api);
export const updateProfile = api.updateProfile.bind(api);

