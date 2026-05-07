"use client";

import React, { useEffect, useState } from "react";
import { X, Loader2, AlertCircle, Route, Timer, Building2, Users, DollarSign, Calendar, ExternalLink, Mail, Check, AlertTriangle, Copy, ChevronDown } from "lucide-react";
import { api } from "@/lib/api";
import { RichMarkdown } from "@/components/ui/rich-markdown";
import { CompanyLogo } from "@/components/ui/company-logo";
import { useProfile } from "@/contexts/profile-context";
import type { EnrichedCompany, DeepResearchReport, OutreachEmailsResponse, OutreachEmail, IndustryTrend } from "@/lib/types";

// Module-level caches so reopening the modal reuses results without re-fetching
const _reportCache = new Map<string, DeepResearchReport>();
const _emailsCache = new Map<string, OutreachEmailsResponse>();

const DEEP_RESEARCH_STAGES = [
  "Scanning public web sources",
  "Pulling financials & filings",
  "Mapping leadership & decision-makers",
  "Detecting buying signals",
  "Synthesizing company profile",
  "Finalizing research",
];

interface Props {
  company: EnrichedCompany;
  onClose: () => void;
  /** Pre-loaded report (from Worklist cache) — skips the fetch entirely */
  preloadedReport?: DeepResearchReport | null;
  /** Pre-loaded emails (from Worklist cache) — skips re-generation */
  preloadedEmails?: OutreachEmailsResponse | null;
  /** When true, autochain is managing this company — suppress auto email generation */
  pipelineManaged?: boolean;
}

export function CompanyDeepResearchModal({ company, onClose, preloadedReport, preloadedEmails, pipelineManaged }: Props) {
  const { activeProfile } = useProfile();
  const userCompany = activeProfile?.own_company?.trim() || "your company";
  // Prefer a preloadedReport that has key_products over a stale _reportCache entry
  const cachedEntry = _reportCache.get(company.company_name);
  const cached = (preloadedReport?.key_products?.length && !cachedEntry?.key_products?.length)
    ? preloadedReport
    : cachedEntry ?? preloadedReport ?? null;
  const [report, setReport] = useState<DeepResearchReport | null>(cached);
  const [loading, setLoading] = useState(cached === null && !pipelineManaged);
  const [error, setError] = useState<string | null>(null);
  const [stageIdx, setStageIdx] = useState(0);

  useEffect(() => {
    if (!loading) return;
    setStageIdx(0);
    const id = setInterval(() => {
      setStageIdx(i => Math.min(i + 1, DEEP_RESEARCH_STAGES.length - 1));
    }, 7000);
    return () => clearInterval(id);
  }, [loading]);

  // Seed from preloadedEmails if available — avoids redundant regeneration when
  // the pipeline has already produced emails stored in DB.
  const [emailsResult, setEmailsResult] = useState<OutreachEmailsResponse | null>(
    preloadedEmails ?? _emailsCache.get(company.company_name) ?? null
  );
  const [emailsLoading, setEmailsLoading] = useState(false);
  const [emailsError, setEmailsError] = useState<string | null>(null);
  const [emailsPhase, setEmailsPhase] = useState<string>("");
  const [emailsProgress, setEmailsProgress] = useState<{ done: number; total: number } | null>(null);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [resolvedSources, setResolvedSources] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!sourcesOpen || !report?.sources?.length) return;
    const unresolved = report.sources.filter(
      url => !resolvedSources[url] && (url.includes("news.google.com/rss") || url.includes("/rss/"))
    );
    if (!unresolved.length) return;
    unresolved.forEach(async (url) => {
      try {
        const res = await fetch(`/api/resolve-url?url=${encodeURIComponent(url)}`);
        const { resolved } = await res.json();
        if (resolved && resolved !== url) {
          setResolvedSources(prev => ({ ...prev, [url]: resolved }));
        }
      } catch { /* keep original */ }
    });
  }, [sourcesOpen, report?.sources]);

  async function handleGenerateEmails() {
    setEmailsLoading(true);
    setEmailsError(null);
    setEmailsResult(null);
    setEmailsPhase("Connecting…");
    setEmailsProgress(null);

    const existingContext = {
      ceo_name: company.ceo_name,
      revenue: company.revenue,
      headquarters: company.headquarters,
      employee_count: company.employee_count,
      founded: company.founded,
      key_products: company.key_products,
      hot_signals: company.hot_signals,
      most_recent_event: company.most_recent_event,
    };

    try {
      const finalResult = await api.streamOutreachEmails(
        company.company_name,
        company.target_industry || company.industry,
        undefined,
        existingContext,
        {
          onPhase: (phase, message) => setEmailsPhase(message || phase),
          onProgress: (done, total) => setEmailsProgress({ done, total }),
          onStrategy: (initiatives) =>
            setEmailsResult(prev => ({
              ...(prev ?? {
                company_name: company.company_name,
                target_industry: company.target_industry || company.industry || "",
                user_company: "",
                company_understanding: "",
                tagged_signals: [],
                emails: [],
                skipped_stakeholders: [],
                validation_summary: { total_emails: 0, passed: 0, failed: 0, retry_attempted: false },
                stakeholders_found: 0,
                products_used: 0,
                total_time_sec: 0,
                generated_at: new Date().toISOString(),
                cached: false,
              } as OutreachEmailsResponse),
              inferred_initiatives: initiatives,
            })),
          onEmail: (email) =>
            setEmailsResult(prev => {
              const base = prev ?? ({
                company_name: company.company_name,
                target_industry: company.target_industry || company.industry || "",
                user_company: "",
                company_understanding: "",
                tagged_signals: [],
                emails: [],
                skipped_stakeholders: [],
                validation_summary: { total_emails: 0, passed: 0, failed: 0, retry_attempted: false },
                stakeholders_found: 0,
                products_used: 0,
                total_time_sec: 0,
                generated_at: new Date().toISOString(),
                cached: false,
              } as OutreachEmailsResponse);
              return { ...base, emails: [...base.emails, email] };
            }),
        },
      );

      _emailsCache.set(company.company_name, finalResult);
      setEmailsResult(finalResult);
      setEmailsLoading(false);
      setEmailsPhase("");
      setEmailsProgress(null);
    } catch (e) {
      setEmailsError(e instanceof Error ? e.message : "Failed to generate emails");
      setEmailsLoading(false);
      setEmailsPhase("");
      setEmailsProgress(null);
    }
  }

  // Close on Escape key
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Auto-start email generation the moment research is ready.
  // Suppressed when pipelineManaged=true — autochain is already handling
  // research → emails → queue in the background; don't duplicate the work.
  useEffect(() => {
    if (!report) return;
    if (emailsResult) return;
    if (emailsLoading) return;
    if (pipelineManaged) return;  // autochain is handling it — wait for it
    handleGenerateEmails();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [report, pipelineManaged]);

  // Auto-fetch deep research on open — skip if already cached, preloaded, or pipeline-managed
  useEffect(() => {
    // Never fetch standalone when pipeline is managing this company — autochain does it
    if (pipelineManaged) { setLoading(false); return; }
    // Skip fetch if we have a cached entry WITH key_products, or a preloadedReport WITH key_products
    const existing = _reportCache.get(company.company_name);
    if (existing?.key_products?.length) return;
    if (preloadedReport?.key_products?.length) return;
    // Also skip if we have a preloaded report and no cached entry (preloaded from DB is good enough)
    if (preloadedReport && !existing) return;
    const abort = new AbortController();
    setLoading(true);
    setError(null);
    api.deepResearch(
      company.company_name,
      company.target_industry || company.industry,
      {
        company_summary: company.company_summary,
        ceo_name: company.ceo_name,
        revenue: company.revenue,
        headquarters: company.headquarters,
        employee_count: company.employee_count,
        key_products: company.key_products,
        hot_signals: company.hot_signals,
        most_recent_event: company.most_recent_event,
        pain_points: company.pain_points,
      },
      abort.signal,
    )
      .then((r) => { if (!abort.signal.aborted) { _reportCache.set(company.company_name, r); setReport(r); setLoading(false); } })
      .catch((e) => {
        if (abort.signal.aborted) return;
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "Failed to load deep research");
        setLoading(false);
      });
    return () => { abort.abort(); };
  }, [company, preloadedReport]);

  return (
    <div
      onClick={onClose}
      style={{
        position: "fixed", inset: 0, background: "rgba(0,0,0,0.6)",
        display: "flex", alignItems: "center", justifyContent: "center",
        zIndex: 1000, padding: 20, backdropFilter: "blur(4px)",
        animation: "fadeIn 0.2s ease",
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          background: "var(--surface)", borderRadius: 12,
          maxWidth: 920, width: "100%", maxHeight: "90vh",
          display: "flex", flexDirection: "column",
          border: "1px solid var(--border)",
          boxShadow: "0 24px 48px rgba(0,0,0,0.4)",
        }}
      >
        {/* Header */}
        <div style={{ padding: "18px 24px", borderBottom: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 16, flexShrink: 0 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12, minWidth: 0, flex: 1 }}>
            <CompanyLogo domain={company.domain} logoUrl={company.logo_url} size={36} />
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <h2 style={{ margin: 0, fontSize: 18, fontWeight: 700, color: "var(--text-primary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {company.company_name}
                </h2>
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                {company.industry || company.target_industry}
              </div>
            </div>
          </div>
          <button
            onClick={onClose}
            style={{ background: "none", border: "none", color: "var(--text-muted)", cursor: "pointer", padding: 6, display: "flex" }}
            aria-label="Close"
          >
            <X size={18} />
          </button>
        </div>

        {/* Quick facts strip */}
        <div style={{ padding: "12px 24px", display: "flex", flexWrap: "wrap", gap: "8px 18px", fontSize: 11, color: "var(--text-secondary)", flexShrink: 0, background: "var(--bg-secondary)" }}>
          {company.ceo_name && (
            <span style={{ display: "flex", alignItems: "center", gap: 4 }}>
              <Users size={11} /> <strong>CEO:</strong> {company.ceo_name}
            </span>
          )}
          {company.revenue && (
            <span style={{ display: "flex", alignItems: "center", gap: 4 }}>
              <DollarSign size={11} /> <strong>Revenue:</strong> {company.revenue}
            </span>
          )}
          {company.employee_count && (
            <span style={{ display: "flex", alignItems: "center", gap: 4 }}>
              <Users size={11} /> {company.employee_count} employees
            </span>
          )}
          {company.founded && (
            <span style={{ display: "flex", alignItems: "center", gap: 4 }}>
              <Calendar size={11} /> Founded {company.founded}
            </span>
          )}
        </div>

        {/* Why Flagged banner — only show once deep research is done (or if explanation already exists) */}
        {(report?.why_flagged_explanation || (!loading && company.most_recent_event)) && (
          <div style={{
            padding: "14px 24px",
            borderBottom: "1px solid var(--border)",
            flexShrink: 0,
            background: "var(--accent-light, rgba(180,120,40,0.07))",
            borderLeft: "3px solid var(--accent)",
          }}>
            <div style={_SECTION_TITLE_STYLE}>
              Why this company is on your radar
            </div>
            <div style={{
              fontSize: 13,
              color: "var(--text-primary)",
              lineHeight: 1.6,
              fontWeight: 400,
            }}>
              {report?.why_flagged_explanation || company.most_recent_event}
            </div>
            {/* Show the supporting hot signals as quick chips when we have them */}
            {company.hot_signals && company.hot_signals.length > 0 && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: 8 }}>
                {company.hot_signals.slice(0, 4).map((s, i) => (
                  <span key={i} style={{
                    fontSize: 10,
                    padding: "2px 8px",
                    borderRadius: 999,
                    background: "#22c55e20",
                    color: "#16a34a",
                    fontWeight: 500,
                    maxWidth: 280,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}>
                    {s.length > 50 ? s.slice(0, 47) + "…" : s}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Body — scrollable */}
        <div style={{ flex: 1, overflowY: "auto", padding: "20px 24px" }}>
          {!loading && !report && pipelineManaged && (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "60px 20px", gap: 16 }}>
              <Loader2 size={32} style={{ color: "var(--accent)", animation: "spin 1s linear infinite" }} />
              <div style={{ fontSize: 13, color: "var(--text-secondary)", textAlign: "center" }}>
                Pipeline is researching <strong>{company.company_name}</strong>
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted)", textAlign: "center", maxWidth: 380 }}>
                Autochain is handling research → emails → desktop queue automatically.<br />
                Close this and reopen when the card shows a research badge.
              </div>
            </div>
          )}

          {loading && (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "60px 20px", gap: 16 }}>
              <Loader2 size={32} style={{ color: "var(--accent)", animation: "spin 1s linear infinite" }} />
              <div style={{ fontSize: 13, color: "var(--text-secondary)", textAlign: "center" }}>
                Researching <strong>{company.company_name}</strong>
              </div>
              <div style={{ fontSize: 12, color: "var(--text-primary)", textAlign: "center", fontWeight: 500, minHeight: 18, transition: "opacity 300ms" }}>
                {DEEP_RESEARCH_STAGES[stageIdx]}
                <span style={{ display: "inline-block", marginLeft: 4, animation: "pulse 1.4s ease-in-out infinite" }}>…</span>
              </div>
              <div style={{ display: "flex", gap: 4, marginTop: 2 }}>
                {DEEP_RESEARCH_STAGES.map((_, i) => (
                  <div key={i} style={{
                    width: 18, height: 2, borderRadius: 1,
                    background: i <= stageIdx ? "var(--accent)" : "var(--border)",
                    transition: "background 300ms",
                  }} />
                ))}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted)", textAlign: "center", maxWidth: 380, marginTop: 4 }}>
                Latest news, financials, leadership, and buying signals. Usually takes 30–60 seconds.
              </div>
            </div>
          )}

          {error && (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", padding: "40px 20px", gap: 12 }}>
              <AlertCircle size={28} style={{ color: "#ef4444" }} />
              <div style={{ fontSize: 13, color: "var(--text-primary)", fontWeight: 600 }}>Deep research failed</div>
              <div style={{ fontSize: 11, color: "var(--text-muted)", textAlign: "center", maxWidth: 460 }}>{error}</div>
            </div>
          )}

          {report && !loading && (
            <>
              {/* Structured sections — parse the markdown report into H2 sections
                  and render them in a curated order. We merge "Additional
                  Information" into "Company Snapshot", and we drop the static
                  "Per-Persona Pitch" table because the email-brain section
                  below renders the live product→persona matching instead. */}
              {(() => {
                const sections = parseMarkdownSections(report.report_markdown);

                // Fuzzy lookup — matches partial heading text so
                // "Trigger Signals for Sun Pharma" still hits "trigger signals"
                const get = (...keys: string[]) => {
                  // Exact match first
                  for (const k of keys) {
                    const v = sections[k.toLowerCase()];
                    if (v) return v;
                  }
                  // Partial / contains match
                  for (const k of keys) {
                    const kl = k.toLowerCase();
                    for (const [heading, body] of Object.entries(sections)) {
                      if (heading.includes(kl)) return body;
                    }
                  }
                  return "";
                };

                const triggerSignals = get("trigger signals");
                const keyReasons = get("key reasons");
                const weaknessAnalysis = get("weakness analysis");
                const snapshot = get("company snapshot");
                const additional = get("additional information");
                const productsSection = get("products & services", "products and services", "key products");

                const snapshotMerged = [snapshot, additional].filter(Boolean).join("\n\n");

                return (
                  <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
                    {(report.industry_trends?.length ?? 0) > 0 && (
                      <IndustryTrendsSection
                        trends={report.industry_trends ?? []}
                        companyName={company.company_name}
                      />
                    )}
                    {triggerSignals && <Section title="Trigger Signals" body={triggerSignals} />}
                    {keyReasons && <Section title={`Key Reasons for ${userCompany} to Target ${company.company_name}`} body={keyReasons} />}
                    {weaknessAnalysis && <Section title={`Why ${company.company_name} Needs ${userCompany}`} body={weaknessAnalysis} />}
                    {snapshotMerged && (
                      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                        <Section title="Company Snapshot" body={snapshotMerged} />
<ProductsSection
                          llmMarkdown={productsSection}
                          productsDetail={report.products_detail}
                          servicesDetail={report.services_detail}
                          fallbackNames={report.key_products ?? []}
                        />
                      </div>
                    )}
                  </div>
                );
              })()}

              {/* Sources — collapsible, closed by default */}
              {(report.sources?.length ?? 0) > 0 && (
                <div style={{ marginTop: 24, paddingTop: 16, borderTop: "1px solid var(--border)" }}>
                  <button
                    onClick={() => setSourcesOpen(o => !o)}
                    style={{ display: "flex", alignItems: "center", gap: 6, background: "none", border: "none", cursor: "pointer", padding: 0, marginBottom: sourcesOpen ? 8 : 0 }}
                  >
                    <span style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 0.4 }}>
                      Sources ({report.sources?.length ?? 0})
                    </span>
                    <ChevronDown size={12} style={{ color: "var(--text-muted)", transform: sourcesOpen ? "rotate(180deg)" : "none", transition: "transform 200ms" }} />
                  </button>
                  {sourcesOpen && (
                    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                      {report.sources.map((url, i) => {
                        const resolved = resolvedSources[url] ?? url;
                        const isRss = url.includes("news.google.com/rss") || url.includes("/rss/");
                        let label: string;
                        try {
                          const u = new URL(resolved);
                          label = isRss && resolved === url
                            ? `Loading… (Article ${i + 1})`
                            : u.hostname.replace(/^www\./, "") + (u.pathname !== "/" ? u.pathname.slice(0, 48) : "");
                        } catch { label = resolved.slice(0, 60); }
                        return (
                        <a key={i} href={resolved} target="_blank" rel="noopener noreferrer"
                           style={{ fontSize: 11, color: "var(--accent)", textDecoration: "none", display: "flex", alignItems: "center", gap: 4, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          <ExternalLink size={10} style={{ flexShrink: 0 }} /> {label}
                        </a>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}


              {/* ── Per-Persona Pitch (powered by product module) ──────── */}
              <div style={{ marginTop: 28, paddingTop: 20, borderTop: "2px solid var(--accent)" }}>
                <div style={{ marginBottom: 12 }}>
                  <div style={{ fontSize: 13, fontWeight: 800, color: "var(--text-primary)", textTransform: "uppercase", letterSpacing: 0.5 }}>
                    Per-Persona Pitch
                  </div>
                  <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 3 }}>
                    Pulls products from your profile, scores fit per stakeholder, and drafts a tailored email with confidence signals.
                  </div>
                </div>
                {!emailsResult && !emailsLoading && !emailsError && pipelineManaged && (
                  <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "12px 16px", borderRadius: 8, background: "var(--accent-light)", border: "1px solid var(--border)" }}>
                    <Loader2 size={14} style={{ color: "var(--accent)", animation: "spin 1s linear infinite", flexShrink: 0 }} />
                    <div>
                      <div style={{ fontSize: 12, fontWeight: 700, color: "var(--accent)" }}>Pipeline is generating emails…</div>
                      <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>Autochain is working on this company. Close and reopen when the card shows "emails drafted".</div>
                    </div>
                  </div>
                )}
                {!emailsResult && !emailsLoading && !emailsError && !pipelineManaged && (
                  <button
                    onClick={handleGenerateEmails}
                    style={{
                      display: "flex", alignItems: "center", gap: 8,
                      padding: "11px 18px", borderRadius: 8,
                      background: "var(--accent)", color: "white",
                      fontSize: 13, fontWeight: 700, border: "none",
                      cursor: "pointer", transition: "opacity 150ms",
                    }}
                    onMouseEnter={(e) => e.currentTarget.style.opacity = "0.9"}
                    onMouseLeave={(e) => e.currentTarget.style.opacity = "1"}
                  >
                    <Mail size={14} /> Match Products to Stakeholders & Generate Pitches
                  </button>
                )}

                {emailsLoading && (
                  <div style={{ display: "flex", flexDirection: "column", alignItems: "center", padding: "24px 20px 16px", gap: 10 }}>
                    <Loader2 size={22} style={{ color: "var(--accent)", animation: "spin 1s linear infinite" }} />
                    <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-secondary)", textAlign: "center" }}>
                      {emailsPhase || "Starting up…"}
                    </div>
                    {emailsProgress && emailsProgress.total > 0 && (
                      <div style={{ width: 260, display: "flex", flexDirection: "column", gap: 4 }}>
                        <div style={{
                          height: 6, width: "100%", borderRadius: 3,
                          background: "var(--surface-raised)", overflow: "hidden",
                        }}>
                          <div style={{
                            height: "100%",
                            width: `${Math.round((emailsProgress.done / emailsProgress.total) * 100)}%`,
                            background: "var(--accent)",
                            transition: "width 300ms ease",
                          }} />
                        </div>
                        <div style={{ fontSize: 10, color: "var(--text-muted)", textAlign: "center" }}>
                          {emailsProgress.done} of {emailsProgress.total} emails drafted
                        </div>
                      </div>
                    )}
                    <div style={{ fontSize: 10, color: "var(--text-muted)", textAlign: "center", maxWidth: 400, marginTop: 4 }}>
                      Emails stream in as they finish — you can start reading the first ones before the rest complete.
                    </div>
                  </div>
                )}

                {/* Incremental render during streaming — shows strategy initiatives
                    as soon as the cross-analysis agent emits them (before emails
                    start drafting), then each email as it completes. */}
                {emailsLoading && emailsResult && (
                  (emailsResult.emails.length > 0 || (emailsResult.inferred_initiatives?.length ?? 0) > 0)
                ) && (
                  <EmailBrainResult result={emailsResult} />
                )}

                {emailsError && (
                  <div style={{ display: "flex", alignItems: "flex-start", gap: 10, padding: "14px 16px", background: "#ef444410", border: "1px solid #ef4444", borderRadius: 8 }}>
                    <AlertCircle size={16} style={{ color: "#ef4444", flexShrink: 0, marginTop: 2 }} />
                    <div style={{ flex: 1 }}>
                      <div style={{ fontSize: 13, fontWeight: 700, color: "#ef4444", marginBottom: 4 }}>
                        Couldn&apos;t generate emails
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.5, marginBottom: 8 }}>
                        {emailsError}
                      </div>
                      {(emailsError.toLowerCase().includes("product") || emailsError.toLowerCase().includes("profile")) && (
                        <a
                          href="/profile"
                          style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 12, fontWeight: 600, color: "var(--accent)", textDecoration: "none", padding: "5px 12px", borderRadius: 7, background: "var(--accent-light)", border: "1px solid var(--border)" }}
                        >
                          Go to Profile → fix this
                        </a>
                      )}
                    </div>
                  </div>
                )}

                {!emailsLoading && emailsResult && (
                  <EmailBrainResult result={emailsResult} />
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}


// ─── Markdown section parsing & rendering ──────────────────────────────────

/**
 * Split a markdown report into sections keyed by lowercased H2 heading text.
 * The H2 heading itself is dropped from the body so callers can render their
 * own styled section header.
 */

function parseMarkdownSections(md: string): Record<string, string> {
  const out: Record<string, string> = {};
  if (!md) return out;
  // Match `## Heading` lines and split on them.
  const re = /^##\s+(.+?)\s*$/gm;
  const indices: { title: string; start: number; bodyStart: number }[] = [];
  let m: RegExpExecArray | null;
  while ((m = re.exec(md)) !== null) {
    indices.push({ title: m[1].trim(), start: m.index, bodyStart: m.index + m[0].length });
  }
  for (let i = 0; i < indices.length; i++) {
    const { title, bodyStart } = indices[i];
    const end = i + 1 < indices.length ? indices[i + 1].start : md.length;
    const body = md.slice(bodyStart, end).trim();
    out[title.toLowerCase()] = body;
  }
  return out;
}

const _SECTION_TITLE_STYLE: React.CSSProperties = {
  fontSize: 11, fontWeight: 800, color: "var(--accent)",
  textTransform: "uppercase", letterSpacing: 0.6,
  paddingBottom: 6, marginBottom: 10,
  borderBottom: "1px solid var(--border)",
};

function Section({ title, body }: { title: string; body: string }) {
  return (
    <div>
      <div style={_SECTION_TITLE_STYLE}>{title}</div>
      <RichMarkdown text={body} />
    </div>
  );
}

function severityStyle(sev?: string): { bg: string; fg: string; label: string } {
  switch ((sev ?? "").toLowerCase()) {
    case "high":   return { bg: "#ef44441a", fg: "#ef4444", label: "HIGH" };
    case "medium": return { bg: "#f59e0b1a", fg: "#f59e0b", label: "MEDIUM" };
    case "low":    return { bg: "#22c55e1a", fg: "#16a34a", label: "LOW" };
    default:       return { bg: "var(--border)", fg: "var(--text-muted)", label: "—" };
  }
}

function IndustryTrendsSection({ trends, companyName }: {
  trends: IndustryTrend[];
  companyName: string;
}) {
  const title = `Recent Trends that would impact ${companyName}`;
  return (
    <div>
      <div style={_SECTION_TITLE_STYLE}>{title}</div>
      <div style={{ fontSize: 11, color: "var(--text-muted)", marginBottom: 10, lineHeight: 1.5 }}>
        Fresh macro trends affecting the sector — use these to open the pitch when company-specific news is stale, or to reinforce existing signals.
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {trends.slice(0, 6).map((t, i) => {
          const sev = severityStyle(t.severity);
          return (
            <div key={i} style={{
              padding: "12px 14px", borderRadius: 8,
              background: "var(--surface-raised)", border: "1px solid var(--border)",
              display: "flex", flexDirection: "column", gap: 6,
            }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text-primary)", flex: 1, minWidth: 0 }}>
                  {t.trend_title}
                </div>
                <span style={{
                  fontSize: 9, fontWeight: 700, padding: "2px 7px", borderRadius: 999,
                  background: sev.bg, color: sev.fg, letterSpacing: 0.4,
                }}>{sev.label}</span>
                {t.trend_type && (
                  <span style={{
                    fontSize: 9, fontWeight: 600, padding: "2px 7px", borderRadius: 999,
                    background: "var(--border)", color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 0.4,
                  }}>{t.trend_type.replace(/_/g, " ")}</span>
                )}
              </div>
              {t.trend_summary && (
                <div style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.55 }}>
                  {t.trend_summary}
                </div>
              )}
              {t.sample_headlines && t.sample_headlines.length > 0 && (
                <details style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  <summary style={{ cursor: "pointer", padding: "2px 0" }}>Headlines</summary>
                  <ul style={{ margin: "4px 0 0 16px", padding: 0 }}>
                    {t.sample_headlines.slice(0, 3).map((h, j) => (
                      <li key={j} style={{ marginBottom: 2 }}>
                        <a
                          href={`https://news.google.com/search?q=${encodeURIComponent(h)}&hl=en-IN&gl=IN&ceid=IN:en`}
                          target="_blank"
                          rel="noopener noreferrer"
                          style={{ color: "var(--accent)", textDecoration: "none" }}
                          onMouseEnter={(e) => (e.currentTarget.style.textDecoration = "underline")}
                          onMouseLeave={(e) => (e.currentTarget.style.textDecoration = "none")}
                        >
                          {h}
                        </a>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ─── Products & Services parser + renderer ─────────────────────────────────

/**
 * Parse an LLM-generated Products & Services markdown section into rows.
 * Handles the common patterns the LLM produces:
 *   - **Name** — Description
 *   - **Name**: Description
 *   - - Name — Description   (no bold)
 *   - - Name
 */
function parseProductsMarkdown(md: string): { name: string; description: string }[] {
  const items: { name: string; description: string }[] = [];
  for (const raw of md.split("\n")) {
    const line = raw.trim().replace(/^[-*•]\s*/, "");
    if (!line || line.startsWith("#")) continue;

    // **Name** — Description  or  **Name** – Description
    const m1 = line.match(/^\*\*(.+?)\*\*\s*[—–-]\s*(.+)/);
    if (m1) { items.push({ name: m1[1].trim(), description: m1[2].trim() }); continue; }

    // **Name**: Description  or  **Name** Description
    const m2 = line.match(/^\*\*(.+?)\*\*:?\s+(.+)/);
    if (m2) { items.push({ name: m2[1].trim(), description: m2[2].trim() }); continue; }

    // Name — Description  (em dash, no bold)
    const m3 = line.match(/^(.+?)\s*[—–]\s*(.+)/);
    if (m3) { items.push({ name: m3[1].trim(), description: m3[2].trim() }); continue; }

    // Plain name only
    if (line.length > 1) items.push({ name: line, description: "" });
  }
  return items.filter(i => i.name.length > 0);
}

/**
 * Unified Products & Services renderer.
 * Priority: LLM markdown (parsed to table) → structured smart_crawl data → key_products fallback.
 */
function ProductsSection({ llmMarkdown, productsDetail, servicesDetail, fallbackNames }: {
  llmMarkdown: string;
  productsDetail?: ProductDetail[];
  servicesDetail?: ServiceDetail[];
  fallbackNames: string[];
}) {
  // Priority: structured smart_crawl extraction > LLM markdown > names-only.
  // The structured data is pulled directly from the company's site/profile
  // by smart_crawl, so it's closer to ground truth than the LLM's narration.
  const hasStructured = (productsDetail?.length ?? 0) > 0 || (servicesDetail?.length ?? 0) > 0;
  if (hasStructured) {
    return (
      <RichProductsTable
        productsDetail={productsDetail}
        servicesDetail={servicesDetail}
        fallbackNames={fallbackNames}
      />
    );
  }

  const parsed = llmMarkdown ? parseProductsMarkdown(llmMarkdown) : [];

  if (parsed.length > 0) {
    const hasDesc = parsed.some(i => i.description);
    return (
      <div>
        <div style={_SECTION_TITLE_STYLE}>Products &amp; Services</div>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
          <thead>
            <tr style={{ background: "var(--surface-raised)" }}>
              <th style={{ textAlign: "left", padding: "7px 10px", fontWeight: 700, color: "var(--text-muted)", borderBottom: "1px solid var(--border)", fontSize: 11, textTransform: "uppercase", letterSpacing: 0.3, whiteSpace: "nowrap" }}>Name</th>
              {hasDesc && <th style={{ textAlign: "left", padding: "7px 10px", fontWeight: 700, color: "var(--text-muted)", borderBottom: "1px solid var(--border)", fontSize: 11, textTransform: "uppercase", letterSpacing: 0.3 }}>Description</th>}
            </tr>
          </thead>
          <tbody>
            {parsed.map((item, i) => (
              <tr key={i} style={{ borderBottom: "1px solid var(--border)" }}>
                <td style={{ padding: "8px 10px", fontWeight: 600, color: "var(--text)", whiteSpace: "nowrap" }}>{item.name}</td>
                {hasDesc && <td style={{ padding: "8px 10px", color: "var(--text-muted)", lineHeight: 1.5 }}>{item.description}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  // Last resort — names-only fallback table.
  return (
    <RichProductsTable
      productsDetail={productsDetail}
      servicesDetail={servicesDetail}
      fallbackNames={fallbackNames}
    />
  );
}


type ProductDetail = { name: string; category: string; description: string; features: string[]; pricing: string; target_customers: string };
type ServiceDetail = { name: string; category: string; description: string; target_customers: string };

function RichProductsTable({ productsDetail, servicesDetail, fallbackNames }: {
  productsDetail?: ProductDetail[];
  servicesDetail?: ServiceDetail[];
  fallbackNames: string[];
}) {
  const hasDetail = (productsDetail?.length ?? 0) > 0 || (servicesDetail?.length ?? 0) > 0;

  if (!hasDetail) {
    // Names-only fallback — render as a clean table, not pills
    if (!fallbackNames.length) return null;
    return (
      <div>
        <div style={{
          fontSize: 11, fontWeight: 800, color: "var(--accent)",
          textTransform: "uppercase", letterSpacing: 0.6,
          paddingBottom: 6, marginBottom: 10, borderBottom: "1px solid var(--border)",
        }}>
          Products &amp; Services
        </div>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
          <thead>
            <tr style={{ background: "var(--surface-raised)" }}>
              <th style={{ textAlign: "left", padding: "7px 10px", fontWeight: 700, color: "var(--text-muted)", borderBottom: "1px solid var(--border)", fontSize: 11, textTransform: "uppercase", letterSpacing: 0.3 }}>Name</th>
            </tr>
          </thead>
          <tbody>
            {fallbackNames.map((p, i) => (
              <tr key={i} style={{ borderBottom: "1px solid var(--border)" }}>
                <td style={{ padding: "8px 10px", color: "var(--text)", fontWeight: 500 }}>{p}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  const allItems: { name: string; category: string; description: string; features?: string[]; pricing?: string; type: "product" | "service" }[] = [
    ...(productsDetail ?? []).map(p => ({ ...p, type: "product" as const })),
    ...(servicesDetail ?? []).map(s => ({ ...s, features: undefined, pricing: undefined, type: "service" as const })),
  ];

  const hasAnyCategory = allItems.some(i => i.category);
  const hasAnyDescription = allItems.some(i => i.description);

  return (
    <div>
      <div style={{
        fontSize: 11, fontWeight: 800, color: "var(--accent)",
        textTransform: "uppercase", letterSpacing: 0.6,
        paddingBottom: 6, marginBottom: 10, borderBottom: "1px solid var(--border)",
      }}>
        Products &amp; Services
      </div>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
        <thead>
          <tr style={{ background: "var(--surface-raised)" }}>
            <th style={{ textAlign: "left", padding: "7px 10px", fontWeight: 700, color: "var(--text-muted)", borderBottom: "1px solid var(--border)", fontSize: 11, textTransform: "uppercase", letterSpacing: 0.3, whiteSpace: "nowrap" }}>Name</th>
            {hasAnyCategory && <th style={{ textAlign: "left", padding: "7px 10px", fontWeight: 700, color: "var(--text-muted)", borderBottom: "1px solid var(--border)", fontSize: 11, textTransform: "uppercase", letterSpacing: 0.3, whiteSpace: "nowrap" }}>Category</th>}
            {hasAnyDescription && <th style={{ textAlign: "left", padding: "7px 10px", fontWeight: 700, color: "var(--text-muted)", borderBottom: "1px solid var(--border)", fontSize: 11, textTransform: "uppercase", letterSpacing: 0.3 }}>Description</th>}
          </tr>
        </thead>
        <tbody>
          {allItems.map((item, i) => (
            <tr key={i} style={{ borderBottom: "1px solid var(--border)" }}>
              <td style={{ padding: "8px 10px", color: "var(--text)", fontWeight: 600, whiteSpace: "nowrap" }}>{item.name}</td>
              {hasAnyCategory && (
                <td style={{ padding: "8px 10px", color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                  {item.category && (
                    <span style={{
                      fontSize: 10, fontWeight: 700, padding: "2px 7px", borderRadius: 10,
                      background: item.type === "product" ? "var(--accent-light)" : "rgba(99,102,241,0.1)",
                      color: item.type === "product" ? "var(--accent)" : "#6366f1",
                    }}>
                      {item.category}
                    </span>
                  )}
                </td>
              )}
              {hasAnyDescription && (
                <td style={{ padding: "8px 10px", color: "var(--text-muted)", lineHeight: 1.5 }}>{item.description}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ─── Email brain result renderer ────────────────────────────────────────────

function BrainUnderstandingBlock({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ padding: "10px 14px", background: "var(--bg-secondary)", borderRadius: 8, borderLeft: "3px solid var(--accent)" }}>
      <button
        onClick={() => setOpen((v) => !v)}
        style={{ display: "flex", alignItems: "center", gap: 6, background: "none", border: "none", padding: 0, cursor: "pointer", textAlign: "left", marginBottom: open ? 4 : 0 }}
      >
        <ChevronDown size={12} style={{ color: "var(--accent)", transform: open ? "rotate(0deg)" : "rotate(-90deg)", transition: "transform 200ms" }} />
        <span style={{ fontSize: 9, fontWeight: 700, color: "var(--accent)", textTransform: "uppercase", letterSpacing: 0.4 }}>
          Brain&apos;s Understanding
        </span>
      </button>
      {open && (
        <div style={{ fontSize: 12, color: "var(--text-primary)", lineHeight: 1.5 }}>
          {text}
        </div>
      )}
    </div>
  );
}

function StrategyReasoningBlock({ initiatives }: { initiatives: NonNullable<OutreachEmailsResponse["inferred_initiatives"]> }) {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ padding: "12px 14px", background: "#a855f70d", borderRadius: 8, borderLeft: "3px solid #a855f7", display: "flex", flexDirection: "column", gap: 10 }}>
      <button
        onClick={() => setOpen((v) => !v)}
        style={{ display: "flex", alignItems: "center", gap: 6, background: "none", border: "none", padding: 0, cursor: "pointer", textAlign: "left" }}
      >
        <ChevronDown size={12} style={{ color: "#a855f7", transform: open ? "rotate(0deg)" : "rotate(-90deg)", transition: "transform 200ms" }} />
        <Route size={12} style={{ color: "#a855f7" }} />
        <span style={{ fontSize: 9, fontWeight: 700, color: "#a855f7", textTransform: "uppercase", letterSpacing: 0.4 }}>
          Strategy Reasoning ({initiatives.length} initiatives inferred)
        </span>
      </button>
      {open && (<>
      <div style={{ fontSize: 10, color: "var(--text-muted)", lineHeight: 1.4 }}>
        Cross-analysis across company signals, industry trends, and your product catalog. Each initiative cites ≥2 supporting signals — single-signal speculation was dropped.
      </div>
      {initiatives.map((init, i) => (
        <div key={i} style={{
          padding: "10px 12px", borderRadius: 6, background: "var(--surface)", border: "1px solid var(--border)",
          display: "flex", flexDirection: "column", gap: 8,
        }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-primary)" }}>
            {init.initiative}
          </div>
          <div style={{ fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.55 }}>
            {init.narrative}
          </div>
          {init.supporting_signals?.length > 0 && (
            <div>
              <div style={{ fontSize: 9, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 0.4, marginBottom: 3 }}>
                Supporting signals ({init.supporting_signals.length})
              </div>
              <ul style={{ margin: 0, padding: "0 0 0 16px", fontSize: 11, color: "var(--text-secondary)" }}>
                {init.supporting_signals.map((s, j) => <li key={j} style={{ marginBottom: 2 }}>{s}</li>)}
              </ul>
            </div>
          )}
          {init.downstream_needs?.length > 0 && (
            <div>
              <div style={{ fontSize: 9, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 0.4, marginBottom: 3 }}>
                Downstream needs
              </div>
              <ul style={{ margin: 0, padding: "0 0 0 16px", fontSize: 11, color: "var(--text-secondary)" }}>
                {init.downstream_needs.map((n, j) => <li key={j} style={{ marginBottom: 2 }}>{n}</li>)}
              </ul>
            </div>
          )}
          {init.product_fits?.length > 0 && (
            <div>
              <div style={{ fontSize: 9, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 0.4, marginBottom: 3 }}>
                Product fits
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                {init.product_fits.map((pf, j) => (
                  <div key={j} style={{ display: "flex", alignItems: "flex-start", gap: 6, fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.4 }}>
                    <span style={{
                      fontSize: 9, fontWeight: 700, padding: "1px 6px", borderRadius: 3,
                      background: pf.directness === "direct" ? "#22c55e20" : "#f59e0b20",
                      color: pf.directness === "direct" ? "#16a34a" : "#d97706",
                      textTransform: "uppercase", letterSpacing: 0.4, flexShrink: 0, marginTop: 1,
                    }}>
                      {pf.directness}
                    </span>
                    <span><strong>{pf.product}</strong> — {pf.fit_reason}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          {init.owning_personas?.length > 0 && (
            <div style={{ fontSize: 10, color: "var(--text-muted)" }}>
              <strong style={{ color: "var(--text-secondary)" }}>Owned by:</strong>{" "}
              {init.owning_personas.join(" · ")}
            </div>
          )}
        </div>
      ))}
      </>)}
    </div>
  );
}


function EmailBrainResult({ result }: { result: OutreachEmailsResponse }) {
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  function copyEmail(email: OutreachEmail, idx: number) {
    const text = `Subject: ${email.subject}\n\n${email.body}`;
    navigator.clipboard.writeText(text).then(() => {
      setCopiedIdx(idx);
      setTimeout(() => setCopiedIdx(null), 2000);
    });
  }

  // Defensive: brain may return an error response without validation_summary
  if (result.error && (!result.emails || result.emails.length === 0)) {
    return (
      <div style={{ display: "flex", alignItems: "flex-start", gap: 10, padding: "14px 16px", background: "#f59e0b15", border: "1px solid #f59e0b", borderRadius: 8 }}>
        <AlertTriangle size={16} style={{ color: "#f59e0b", flexShrink: 0, marginTop: 2 }} />
        <div>
          <div style={{ fontSize: 12, fontWeight: 700, color: "#f59e0b", marginBottom: 2 }}>No emails generated</div>
          <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{result.error}</div>
        </div>
      </div>
    );
  }

  const summary = result.validation_summary ?? { total_emails: 0, passed: 0, failed: 0, retry_attempted: false };
  const passed = summary.passed;
  const failed = summary.failed;
  const emails = result.emails ?? [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Mail size={14} style={{ color: "var(--accent)" }} />
          <span style={{ fontSize: 13, fontWeight: 700, color: "var(--text-primary)" }}>
            Outreach Emails ({emails.length})
          </span>
          <span style={{ fontSize: 10, color: "var(--text-muted)" }}>
            · {result.stakeholders_found} stakeholders found · {result.products_used} products in catalog
          </span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          {passed > 0 && (
            <span style={{ display: "flex", alignItems: "center", gap: 3, fontSize: 10, fontWeight: 700, padding: "3px 8px", borderRadius: 999, background: "#22c55e20", color: "#22c55e" }}>
              <Check size={10} /> {passed} validated
            </span>
          )}
          {failed > 0 && (
            <span style={{ display: "flex", alignItems: "center", gap: 3, fontSize: 10, fontWeight: 700, padding: "3px 8px", borderRadius: 999, background: "#f59e0b20", color: "#f59e0b" }}>
              <AlertTriangle size={10} /> {failed} flagged
            </span>
          )}
        </div>
      </div>

      {/* Company understanding */}
      {result.company_understanding && (
        <BrainUnderstandingBlock text={result.company_understanding} />
      )}

      {/* Strategy reasoning — output of the cross-analysis agent. Shows WHY emails pitch
          what they pitch: each initiative cites ≥2 supporting signals and names product
          fits with concrete mechanisms (direct vs indirect). */}
      {result.inferred_initiatives && result.inferred_initiatives.length > 0 && (
        <StrategyReasoningBlock initiatives={result.inferred_initiatives} />
      )}

      {/* Transfer to Desktop */}
      <TransferToDesktopButton result={result} />

      {/* Email cards */}
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {emails.map((email, idx) => (
          <EmailCard
            key={`${email.stakeholder_name}-${idx}`}
            email={email}
            idx={idx}
            copied={copiedIdx === idx}
            onCopy={() => copyEmail(email, idx)}
          />
        ))}
      </div>

      {/* Skipped stakeholders */}
      {result.skipped_stakeholders && result.skipped_stakeholders.length > 0 && (
        <div style={{ padding: "10px 14px", background: "var(--bg-secondary)", borderRadius: 8 }}>
          <div style={{ fontSize: 9, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 0.4, marginBottom: 6 }}>
            Skipped ({result.skipped_stakeholders.length})
          </div>
          {result.skipped_stakeholders.map((s, i) => (
            <div key={i} style={{ fontSize: 11, color: "var(--text-secondary)", marginBottom: 2 }}>
              <strong>{s.name}</strong> ({s.role}) — {s.reason}
            </div>
          ))}
        </div>
      )}

      {/* Footer meta */}
      <div style={{ fontSize: 10, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 8 }}>
        <Timer size={10} /> Generated in {result.total_time_sec}s
        {summary.retry_attempted && (
          <span>· auto-retried for hallucination</span>
        )}
        {result.cached && <span style={{ color: "var(--accent)" }}>· cached</span>}
      </div>
    </div>
  );
}


// ─── Single email card ─────────────────────────────────────────────────────

function EmailCard({ email, idx, copied, onCopy }: { email: OutreachEmail; idx: number; copied: boolean; onCopy: () => void }) {
  const [expanded, setExpanded] = useState(false);
  const passed = email.validation?.passed ?? true;

  return (
    <div className="card" style={{ padding: "14px 16px", display: "flex", flexDirection: "column", gap: 8 }}>
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0, flex: 1 }}>
          <Users size={13} style={{ color: "var(--accent)", flexShrink: 0 }} />
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text-primary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {email.stakeholder_name}
            </div>
            <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{email.stakeholder_role}</div>
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
          {passed ? (
            <span title="All claims grounded in source data" style={{ display: "flex", alignItems: "center", gap: 3, fontSize: 9, fontWeight: 700, padding: "2px 6px", borderRadius: 4, background: "#22c55e20", color: "#22c55e" }}>
              <Check size={9} /> VALIDATED
            </span>
          ) : (
            <span title={email.validation?.errors.join("; ")} style={{ display: "flex", alignItems: "center", gap: 3, fontSize: 9, fontWeight: 700, padding: "2px 6px", borderRadius: 4, background: "#f59e0b20", color: "#f59e0b" }}>
              <AlertTriangle size={9} /> CHECK CLAIMS
            </span>
          )}
          <button
            onClick={onCopy}
            style={{ display: "flex", alignItems: "center", gap: 3, fontSize: 10, padding: "3px 8px", borderRadius: 5, border: "1px solid var(--border)", background: "var(--surface)", color: "var(--text-secondary)", cursor: "pointer" }}
          >
            {copied ? <><Check size={10} /> Copied</> : <><Copy size={10} /> Copy</>}
          </button>
        </div>
      </div>

      {/* Matched products — shown prominently on top of every email */}
      {email.matched_products && email.matched_products.length > 0 && (
        <div style={{
          padding: "8px 10px",
          background: "var(--bg-secondary)",
          borderRadius: 6,
          border: "1px solid var(--border)",
        }}>
          <div style={{ fontSize: 9, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 0.4, marginBottom: 6 }}>
            Pitching {email.matched_products.length} product{email.matched_products.length > 1 ? "s" : ""} · from your catalog
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
            {email.matched_products.map((mp, i) => {
              const score = Math.max(0, Math.min(100, mp.score || 0));
              const color = score >= 70 ? "#22c55e" : score >= 50 ? "#3b82f6" : score >= 30 ? "#f59e0b" : "#94a3b8";
              return (
                <div key={i} style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 11, fontWeight: 600, color: "var(--text-primary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {mp.product}
                    </div>
                    {mp.reason && (
                      <div style={{ fontSize: 10, color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {mp.reason}
                      </div>
                    )}
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 5, flexShrink: 0 }}>
                    <div style={{ width: 60, height: 5, background: "var(--border)", borderRadius: 3, overflow: "hidden" }}>
                      <div style={{ width: `${score}%`, height: "100%", background: color }} />
                    </div>
                    <span style={{ fontSize: 10, fontWeight: 700, color, width: 26, textAlign: "right" }}>{score}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Subject */}
      <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-primary)" }}>
        <span style={{ fontSize: 9, color: "var(--text-muted)", marginRight: 6 }}>SUBJECT</span>
        {email.subject}
      </div>

      {/* Body — collapsible */}
      <button
        onClick={() => setExpanded((v) => !v)}
        style={{ background: "none", border: "none", padding: 0, fontSize: 10, color: "var(--accent)", cursor: "pointer", textAlign: "left" }}
      >
        {expanded ? "▼ Hide email body" : "▶ Show email body"}
      </button>
      {expanded && (
        <div style={{ padding: "12px 14px", background: "var(--bg-secondary)", borderRadius: 6, fontSize: 12, lineHeight: 1.6, color: "var(--text-primary)", whiteSpace: "pre-wrap" }}>
          {email.body}
        </div>
      )}

      {/* Cited signals (collapsed) */}
      {expanded && email.cited_signals && email.cited_signals.length > 0 && (
        <div style={{ marginTop: 4, fontSize: 10, color: "var(--text-muted)" }}>
          <strong>Grounded in:</strong> {email.cited_signals.slice(0, 3).join(" · ")}
        </div>
      )}
    </div>
  );
}

function TransferToDesktopButton({ result }: { result: OutreachEmailsResponse }) {
  // Seed local state from the backend's auto-transfer — when the user has a
  // desktop PAT, /generate-emails queues the batch automatically and returns
  // `desktop_batch` on the response. The manual button then flips to an
  // "Already auto-queued" status chip; we still keep a "Send another" affordance
  // in case they want to re-transfer after editing drafts.
  const auto = result.desktop_batch;
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<{ batch_id: string; queued_emails: number; auto?: boolean } | null>(
    auto ? { batch_id: auto.batch_id, queued_emails: auto.queued_emails, auto: true } : null
  );
  const [error, setError] = useState<string | null>(null);

  const sendable = (result.emails || []).filter(e => (e.recipient_email || "").trim());
  const skipped = (result.emails || []).length - sendable.length;

  const transfer = async () => {
    setBusy(true); setError(null); setDone(null);
    try {
      const r = await api.transferToDesktop({
        company_name: result.company_name,
        target_industry: result.target_industry,
        payload: result,
      });
      setDone(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Transfer failed");
    } finally { setBusy(false); }
  };

  if (done) {
    return (
      <div style={{
        padding: "12px 14px", borderRadius: 8,
        background: "rgba(34,197,94,0.10)", border: "1px solid #22c55e",
        display: "flex", alignItems: "center", gap: 10,
      }}>
        <Check size={16} style={{ color: "#22c55e", flexShrink: 0 }} />
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: "#22c55e" }}>
            {done.auto ? "Auto-synced to desktop" : "Transferred to desktop"} · {done.queued_emails} email{done.queued_emails === 1 ? "" : "s"} queued
          </div>
          <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 2 }}>
            {done.auto
              ? "Fired automatically — desktop client will pick up on its next poll."
              : "Open the desktop client → Web Sync tab."}{" "}
            Batch ID: <code>{done.batch_id.slice(0, 8)}…</code>
          </div>
        </div>
        <button
          onClick={() => setDone(null)}
          style={{ fontSize: 11, padding: "4px 10px", borderRadius: 5, border: "1px solid var(--border)", background: "transparent", color: "var(--text-muted)", cursor: "pointer" }}
        >
          Re-transfer
        </button>
      </div>
    );
  }

  return (
    <div style={{
      padding: "12px 14px", borderRadius: 8,
      border: "1px solid var(--border)", background: "var(--bg-secondary)",
      display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap",
    }}>
      <div style={{ flex: 1, minWidth: 220 }}>
        <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-primary)" }}>
          Send through Outlook (Desktop Client)
        </div>
        <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 2 }}>
          {sendable.length} email{sendable.length === 1 ? "" : "s"} ready to transfer
          {skipped > 0 && (
            <span style={{ color: "#f59e0b" }}>
              {" · "}{skipped} skipped (no email address found)
            </span>
          )}
        </div>
      </div>
      <button
        onClick={transfer}
        disabled={busy || sendable.length === 0}
        style={{
          display: "flex", alignItems: "center", gap: 6,
          padding: "8px 14px", borderRadius: 7, border: "none",
          background: sendable.length === 0 ? "var(--surface-raised)" : "var(--accent)",
          color: sendable.length === 0 ? "var(--text-muted)" : "white",
          fontSize: 12, fontWeight: 700,
          cursor: busy || sendable.length === 0 ? "not-allowed" : "pointer",
          opacity: busy ? 0.6 : 1,
        }}
      >
        {busy ? <Loader2 size={12} style={{ animation: "spin 1s linear infinite" }} /> : <ExternalLink size={12} />}
        {busy ? "Transferring…" : "Transfer to Desktop"}
      </button>
      {error && (
        <div style={{ width: "100%", fontSize: 11, color: "#ef4444" }}>
          {error}
        </div>
      )}
    </div>
  );
}
