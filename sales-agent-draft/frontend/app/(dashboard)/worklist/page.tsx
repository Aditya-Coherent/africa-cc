"use client";

import { Suspense, useState, useMemo, useEffect, useRef, useCallback } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import {
  X, Globe, Loader2, Newspaper, RefreshCw, ArrowRight,
  MapPin, SlidersHorizontal,
  Building2,
} from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { SearchInput } from "@/components/ui/search-input";
import { SortButtonGroup } from "@/components/ui/sort-button-group";
import { FilterChipSelect } from "@/components/ui/filter-chip-select";
import { CompanyLogo } from "@/components/ui/company-logo";
import { PaginationBar } from "@/components/ui/pagination-bar";
import { CompanyDetailPanel } from "@/components/dashboard/company-detail-panel";
import { CompanyDeepResearchModal } from "@/components/dashboard/company-deep-research-modal";
import { EnrichedCompanyCard } from "@/components/dashboard/enriched-company-card";
import { SkeletonCard } from "@/components/ui/skeleton";
import { isGarbageTitle } from "@/lib/utils";
import { api } from "@/lib/api";
import { savedToEnriched, leadToEnriched, mergeLeadHints, searchResultToEnriched } from "@/lib/company-utils";
import { usePipelineContext } from "@/contexts/pipeline-context";
import type { SavedCompany, CompanySearchResult, EnrichedCompany, DeepResearchReport, OutreachEmailsResponse } from "@/lib/types";

/* ── Helpers ─────────────────────────────────────────────── */

function parseEmployeeCount(raw: string): number {
  if (!raw) return 0;
  const nums = raw.replace(/[,\s]/g, "").match(/\d+/g);
  if (!nums) return 0;
  return Math.max(...nums.map(Number));
}

const SIZE_BUCKETS = [
  { label: "1–50",    min: 1,     max: 50       },
  { label: "51–200",  min: 51,    max: 200       },
  { label: "201–1K",  min: 201,   max: 1000      },
  { label: "1K–10K",  min: 1001,  max: 10000     },
  { label: "10K+",    min: 10001, max: Infinity  },
] as const;

const _STRIP_SUFFIXES = /\s+(industry|sector|services|solutions|market|companies|firms)$/i;
const _IT_PATTERN     = /^information[- ]?technology/i;
const _EDTECH_PATTERN = /^edu?tech$/i;

function normalizeIndustry(raw: string): string {
  if (!raw) return "";
  let s = raw.trim();
  if (s.includes(","))    s = s.split(",")[0].trim();
  if (s.includes(" - "))  s = s.split(" - ")[0].trim();
  if (_IT_PATTERN.test(s)) return "IT Services";
  if (/^it\b/i.test(s) && s.length < 30) return "IT Services";
  if (_EDTECH_PATTERN.test(s)) return "Edtech";
  s = s.replace(_STRIP_SUFFIXES, "").trim();
  if (!s) return raw.trim();
  return s.replace(/\b\w/g, (c) => c.toUpperCase());
}

const CITY_ALIASES: Record<string, string> = {
  bangalore: "Bengaluru", gurgaon: "Gurugram", "new delhi": "Delhi",
  "san fran": "San Francisco", sf: "San Francisco", nyc: "New York", la: "Los Angeles",
};

function extractCity(hq: string): string {
  if (!hq) return "";
  const lower = hq.toLowerCase();
  for (const [alias, canonical] of Object.entries(CITY_ALIASES)) {
    if (lower.includes(alias)) return canonical;
  }
  const parts = hq.split(",").map((s) => s.trim());
  for (const p of parts) {
    if (/\d/.test(p) && /(floor|rd|main|cross|layout|sector|plot|marg|no\.?|sco|phase)/i.test(p)) continue;
    if (/^\d{5,6}$/.test(p.replace(/\s/g, ""))) continue;
    if (/^(above|near|behind|opposite|next to)/i.test(p)) continue;
    if (p.length >= 3 && p.length <= 35 && /^[A-Z]/.test(p)) return p;
  }
  return hq.slice(0, 25);
}

type SortKey = "name" | "employees" | "articles" | "newest";

const SORT_OPTIONS: { key: SortKey; label: string }[] = [
  { key: "name",      label: "A–Z"       },
  { key: "employees", label: "Employees" },
  { key: "articles",  label: "Articles"  },
  { key: "newest",    label: "Founded"   },
];

/* ── Page ────────────────────────────────────────────────── */

export default function CompaniesPage() {
  return (
    <Suspense fallback={<div style={{ padding: 24, color: "var(--text-muted)", fontSize: 13 }}>Loading...</div>}>
      <CompaniesPageInner />
    </Suspense>
  );
}

function CompaniesPageInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialSearchDone = useRef(false);
  const { autochain, dataVersion, enrichedCompanies, status: pipelineStatus, desktopQueueCount } = usePipelineContext();

  const [savedCompanies, setSavedCompanies] = useState<SavedCompany[]>([]);
  const [loadingSaved, setLoadingSaved] = useState(true);

  const [webResults, setWebResults] = useState<CompanySearchResult[]>([]);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchInfo, setSearchInfo] = useState("");
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchSlow, setSearchSlow] = useState(false);
  const slowTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [query, setQuery] = useState("");
  const [industryFilter, setIndustryFilter] = useState("all");
  const [sizeFilter, setSizeFilter] = useState("all");
  const [locationFilter, setLocationFilter] = useState("all");
  const [sortBy, setSortBy] = useState<SortKey>("name");
  const [panelCompany, setPanelCompany] = useState<CompanySearchResult | null>(null);
  const [modalState, setModalState] = useState<{
    company: EnrichedCompany;
    report: DeepResearchReport | null;
    emails: OutreachEmailsResponse | null;
    pipelineManaged?: boolean;
  } | null>(null);
  const [page, setPage] = useState(1);
  const [pageTransitioning, setPageTransitioning] = useState(false);
  const PAGE_SIZE = 24;

  // Lead-sourced enriched data — used to fill gaps in SavedCompany records
  const [leadHintsMap, setLeadHintsMap] = useState<Map<string, EnrichedCompany>>(new Map());

  // Refetch on mount and whenever pipeline-context bumps dataVersion (live updates).
  useEffect(() => {
    api.getLeads({ limit: 200 }).then(({ leads }) => {
      const m = new Map<string, EnrichedCompany>();
      leads.forEach(l => m.set(l.company_name.toLowerCase(), leadToEnriched(l)));
      setLeadHintsMap(m);
    }).catch(() => {});
    api.getSavedCompanies(200)
      .then((res) => setSavedCompanies(res.companies))
      .catch(() => {})
      .finally(() => setLoadingSaved(false));
  }, [dataVersion]);

  useEffect(() => {
    if (initialSearchDone.current) return;
    const q = searchParams.get("search");
    if (q) {
      initialSearchDone.current = true;
      setQuery(q);
      setTimeout(() => handleWebSearch(q), 0);
    }
    const ind = searchParams.get("industry");
    if (ind) setIndustryFilter(ind);
  }, [searchParams]);

  const industryOptions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of savedCompanies) {
      const norm = normalizeIndustry(c.industry);
      if (norm) counts.set(norm, (counts.get(norm) || 0) + 1);
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([label, count]) => ({ label, count }));
  }, [savedCompanies]);

  const sizeOptions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of savedCompanies) {
      const n = parseEmployeeCount(c.employee_count || "");
      if (n <= 0) continue;
      for (const b of SIZE_BUCKETS) {
        if (n >= b.min && n <= b.max) { counts.set(b.label, (counts.get(b.label) || 0) + 1); break; }
      }
    }
    return SIZE_BUCKETS.filter((b) => counts.has(b.label)).map((b) => ({ label: b.label, count: counts.get(b.label) || 0 }));
  }, [savedCompanies]);

  const locationOptions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of savedCompanies) {
      const city = extractCity(c.headquarters);
      if (city) counts.set(city, (counts.get(city) || 0) + 1);
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([label, count]) => ({ label, count }));
  }, [savedCompanies]);

  const activeFilterCount =
    (industryFilter !== "all" ? 1 : 0) +
    (sizeFilter !== "all" ? 1 : 0) +
    (locationFilter !== "all" ? 1 : 0);

  const clearAllFilters = useCallback(() => {
    setIndustryFilter("all"); setSizeFilter("all"); setLocationFilter("all");
  }, []);

  const filteredSaved = useMemo(() => {
    // Strip garbage list/directory titles that slipped through backend filters
    let list = savedCompanies.filter((c) => !isGarbageTitle(c.company_name));

    if (query.trim()) {
      const q = query.toLowerCase();
      list = list.filter((c) =>
        c.company_name.toLowerCase().includes(q) ||
        (c.industry || "").toLowerCase().includes(q) ||
        (c.domain || "").toLowerCase().includes(q) ||
        (c.description || "").toLowerCase().includes(q) ||
        (c.headquarters || "").toLowerCase().includes(q) ||
        (c.ceo || "").toLowerCase().includes(q) ||
        (c.reason_relevant || "").toLowerCase().includes(q) ||
        (c.sub_industries || []).some((s) => s.toLowerCase().includes(q))
      );
    }

    if (industryFilter !== "all") {
      list = list.filter((c) => {
        const norm = normalizeIndustry(c.industry);
        if (norm === industryFilter) return true;
        const fq = industryFilter.toLowerCase();
        return (
          (c.industry || "").toLowerCase().includes(fq) ||
          (c.description || "").toLowerCase().includes(fq) ||
          (c.sub_industries || []).some((s) => s.toLowerCase().includes(fq)) ||
          (c.reason_relevant || "").toLowerCase().includes(fq)
        );
      });
    }

    if (sizeFilter !== "all") {
      const bucket = SIZE_BUCKETS.find((b) => b.label === sizeFilter);
      if (bucket) list = list.filter((c) => {
        const n = parseEmployeeCount(c.employee_count || "");
        return n >= bucket.min && n <= bucket.max;
      });
    }

    if (locationFilter !== "all") {
      list = list.filter((c) => extractCity(c.headquarters) === locationFilter);
    }

    list = [...list].sort((a, b) => {
      // Researched companies always float to the top
      const aRes = !!a.deep_research_json;
      const bRes = !!b.deep_research_json;
      if (aRes !== bRes) return bRes ? 1 : -1;
      // Within each group, apply the selected sort
      switch (sortBy) {
        case "name":      return a.company_name.localeCompare(b.company_name);
        case "employees": return parseEmployeeCount(b.employee_count || "") - parseEmployeeCount(a.employee_count || "");
        case "articles":  return (b.article_count || 0) - (a.article_count || 0);
        case "newest":    return (b.founded_year || 0) - (a.founded_year || 0);
        default:          return 0;
      }
    });

    const seen = new Set<string>();
    return list.filter((c) => {
      const key = c.company_name.toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [savedCompanies, query, industryFilter, sizeFilter, locationFilter, sortBy]);

  useEffect(() => { setPage(1); }, [filteredSaved.length, query, industryFilter, sizeFilter, locationFilter, sortBy]);

  const dedupedWebResults = useMemo(() => {
    const savedNames = new Set(savedCompanies.map((c) => c.company_name.toLowerCase()));
    const seen = new Set<string>();
    return webResults.filter((c) => {
      const key = c.company_name.toLowerCase();
      if (savedNames.has(key) || seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [webResults, savedCompanies]);

  const showWebSearchButton = query.trim().length >= 3 && !searchLoading;

  async function handleWebSearch(q?: string) {
    const searchTerm = (q || query).trim();
    if (!searchTerm) return;
    setSearchLoading(true); setSearchSlow(false); setSearchError(null);
    setWebResults([]); setSearchInfo("");

    if (slowTimerRef.current) clearTimeout(slowTimerRef.current);
    slowTimerRef.current = setTimeout(() => setSearchSlow(true), 30000);

    try {
      const res = await api.searchCompanies(searchTerm);
      setWebResults(res.companies);
      setSearchInfo(
        `${res.companies.length} results · ${res.search_type} · ${(res.search_duration_ms / 1000).toFixed(1)}s` +
        (res.cached_articles_used > 0 ? ` · ${res.cached_articles_used} cached` : "")
      );
      api.getSavedCompanies(200).then((r) => setSavedCompanies(r.companies)).catch(() => {});
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Unknown error";
      const isTimeout = msg.toLowerCase().includes("timeout") || msg.includes("504");
      setSearchError(isTimeout ? "Search timed out. Try again." : `Search failed: ${msg}`);
      setSearchInfo("");
    }
    if (slowTimerRef.current) clearTimeout(slowTimerRef.current);
    setSearchSlow(false); setSearchLoading(false);
  }

  function handleSubmit(e: React.FormEvent) { e.preventDefault(); handleWebSearch(); }

  /** Show skeleton briefly, then swap to new page cards */
  function goToPage(p: number) {
    setPageTransitioning(true);
    setTimeout(() => {
      setPage(p);
      setPageTransitioning(false);
    }, 120);
  }

  const totalPages   = Math.ceil(filteredSaved.length / PAGE_SIZE);
  const pagedSaved   = filteredSaved.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const totalDisplayed = filteredSaved.length + dedupedWebResults.length;
  const visibleEnriched = enrichedCompanies.filter(c => c.company_name && !c._loading);
  const enrichingCount  = enrichedCompanies.length - visibleEnriched.length;

  const researchedCount = savedCompanies.filter((c) => !!c.deep_research_json).length;
  const statusText = searchError ? searchError
    : searchInfo ? searchInfo
    : loadingSaved ? "Loading..."
    : filteredSaved.length !== savedCompanies.length
      ? `${filteredSaved.length} of ${savedCompanies.length} companies`
      : researchedCount > 0
        ? `${researchedCount} researched · ${savedCompanies.length} total`
        : `${savedCompanies.length} companies`;

  return (
    <>
      <style>{`
        /* Grid auto-collapses cleanly via min(100%, 260px) — no breakpoint needed */
        @media (max-width: 767px) {
          .worklist-scroll { padding: 12px !important; }
          .companies-grid { gap: 8px !important; }
          .worklist-filter-row .sort-group { order: 10; width: 100%; margin-top: 4px; }
          .worklist-clear-btn { margin-left: 0 !important; }
          .enriched-company-card { padding: 10px 12px !important; gap: 6px !important; }
          .enriched-company-card .ec-summary { display: none !important; }
          .enriched-company-card .ec-click-hint { display: none !important; }
          .company-card-desc { display: none !important; }
        }
      `}</style>
      <PageHeader
        title="Worklist"

        titleAdornment={
          <span style={{ fontSize: 12, color: searchError ? "var(--red)" : "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
            {statusText}
            {desktopQueueCount > 0 && (
              <span title="Pending items queued for the desktop client" style={{ display: "inline-flex", alignItems: "center", gap: 4, padding: "2px 8px", borderRadius: 999, background: "var(--accent-light)", color: "var(--accent)", fontSize: 11, fontWeight: 600 }}>
                Desktop queue · {desktopQueueCount}
              </span>
            )}
            {searchError && (
              <button onClick={() => handleWebSearch()} style={{ background: "none", border: "1px solid var(--red)", borderRadius: 5, padding: "2px 8px", fontSize: 11, color: "var(--red)", cursor: "pointer", display: "flex", alignItems: "center", gap: 3 }}>
                <RefreshCw size={10} /> Retry
              </button>
            )}
          </span>
        }
        searchRow={
          <form onSubmit={handleSubmit} style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 2 }}>
            <SearchInput
              value={query}
              onChange={(v) => { setQuery(v); if (!v) { setWebResults([]); setSearchInfo(""); setSearchError(null); } }}
              placeholder="Search saved companies..."
              className="max-w-[480px]"
            />
          </form>
        }
        filterRow={
          <div className="worklist-filter-row" style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <SlidersHorizontal size={12} style={{ color: "var(--text-muted)", flexShrink: 0 }} />
            {industryOptions.length > 1 && <FilterChipSelect label="Industry" value={industryFilter} onChange={setIndustryFilter} options={industryOptions} />}
            {sizeOptions.length > 0      && <FilterChipSelect label="Size"     value={sizeFilter}     onChange={setSizeFilter}     options={sizeOptions}     />}
            {locationOptions.length > 1  && <FilterChipSelect label="Location" value={locationFilter} onChange={setLocationFilter} options={locationOptions} />}
            <span style={{ width: 1, height: 16, background: "var(--border)", margin: "0 2px", flexShrink: 0 }} />
            <div className="sort-group"><SortButtonGroup options={SORT_OPTIONS} activeKey={sortBy} onSort={setSortBy} variant="pill" /></div>
            {activeFilterCount > 0 && (
              <button onClick={clearAllFilters} className="worklist-clear-btn"
                style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 3, padding: "3px 8px", borderRadius: 5, border: "1px solid var(--red)", background: "var(--red-light)", color: "var(--red)", fontSize: 10, fontWeight: 500, cursor: "pointer" }}>
                <X size={9} /> Clear {activeFilterCount} filter{activeFilterCount > 1 ? "s" : ""}
              </button>
            )}
          </div>
        }
      />

      {/* ── Content — fixed height, no page scroll ───────────────── */}
      {/*
        Layout: flex column, height = remaining viewport.
        ┌─ scrollable grid (flex: 1, overflow-y: auto) ────────┐
        │  cards                                                │
        └───────────────────────────────────────────────────────┘
        ┌─ pagination bar (flexShrink: 0, border-top) ─────────┐
        │  ← 1 2 … 9 →   1–24 of 200                          │
        └───────────────────────────────────────────────────────┘
      */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", minHeight: 0 }}>

        {/* ── Scrollable grid ── */}
        <div className="worklist-scroll" style={{ flex: 1, overflowY: "auto", overflowX: "hidden", padding: "16px 24px 0" }}>

          {/* Loading skeleton */}
          {loadingSaved ? (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 260px), 1fr))", gap: 10 }}>
              {Array.from({ length: PAGE_SIZE }).map((_, i) => <CardSkeleton key={i} />)}
            </div>

          ) : totalDisplayed === 0 && !searchLoading ? (
            /* Empty state */
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", height: "100%", gap: 14, textAlign: "center" }}>
              <div style={{ width: 56, height: 56, borderRadius: 16, background: "var(--surface-raised)", border: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "center" }}>
                <Building2 size={24} style={{ color: "var(--text-xmuted)" }} />
              </div>
              <div>
                <p style={{ fontSize: 15, fontWeight: 600, color: "var(--text)", marginBottom: 6 }}>
                  {savedCompanies.length === 0 && !query ? "No researched companies yet" : `No matches for "${query}"`}
                </p>
                <p style={{ fontSize: 13, color: "var(--text-muted)", marginBottom: 16 }}>
                  {savedCompanies.length === 0
                    ? "Go to Targeted Customers → click any company card to run deep research. It'll appear here automatically."
                    : "Try different search terms or clear your filters."}
                </p>
                {query && !searchLoading && (
                  <button onClick={() => handleWebSearch()} style={{ padding: "8px 18px", borderRadius: 8, border: "1px solid var(--accent)", background: "var(--accent)", color: "var(--text-on-accent)", fontSize: 13, fontWeight: 500, cursor: "pointer", display: "inline-flex", alignItems: "center", gap: 5 }}>
                    <Globe size={13} /> Search web for &quot;{query}&quot;
                  </button>
                )}
              </div>
            </div>

          ) : (
            <>
              {/* ── Pipeline run companies — shown live as enrichment runs ── */}
              {enrichedCompanies.length > 0 && (
                <>
                  <SectionLabel count={enrichedCompanies.length} style={{ marginBottom: 10 }}>
                    {pipelineStatus === 'running'
                      ? `Enriching Now${enrichingCount > 0 ? ` · ${enrichingCount} processing…` : ''}`
                      : 'From Last Run'}
                  </SectionLabel>
                  <div className="companies-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 260px), 1fr))", gap: 10, marginBottom: 20 }}>
                    {visibleEnriched.map((company, i) => (
                      <EnrichedCompanyCard
                        key={company.id ?? `run-${i}`}
                        company={company}
                        isResearched={false}
                        hasEmails={false}
                        articleCount={company.articles_extracted ?? 0}
                        autochain={autochain.companies[company.company_name]}
                        onClick={() => {
                          // Use pipeline-gathered data already saved to DB — no fresh API call
                          const saved = savedCompanies.find(
                            s => s.company_name.toLowerCase() === company.company_name.toLowerCase()
                          );
                          const report = saved?.deep_research_json
                            ? (JSON.parse(saved.deep_research_json) as DeepResearchReport)
                            : null;
                          const emails = saved?.generated_emails_json
                            ? (JSON.parse(saved.generated_emails_json) as OutreachEmailsResponse)
                            : null;
                          // pipelineManaged: only suppress standalone gen when autochain
                          // hasn't finished yet (no emails in DB for this company).
                          // If emails already exist, open modal normally — no suppression.
                          const autochainRow = autochain.companies[company.company_name];
                          const autochainStillWorking = !emails && (
                            pipelineStatus === 'running' &&
                            (!autochainRow || autochainRow.emails !== 'done')
                          );
                          setModalState({ company, report, emails, pipelineManaged: autochainStillWorking });
                        }}
                      />
                    ))}
                  </div>
                </>
              )}

              {/* Section label when web results also shown */}
              {(dedupedWebResults.length > 0 || searchInfo) && filteredSaved.length > 0 && (
                <SectionLabel count={filteredSaved.length}>Saved</SectionLabel>
              )}

              {/* Saved company grid — skeleton while transitioning pages */}
              {filteredSaved.length > 0 && (
                <div className="companies-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 260px), 1fr))", gap: 10, marginBottom: dedupedWebResults.length > 0 || searchLoading ? 16 : 0 }}>
                  {pageTransitioning
                    ? Array.from({ length: Math.min(pagedSaved.length || PAGE_SIZE, PAGE_SIZE) }).map((_, i) => (
                        <CardSkeleton key={i} />
                      ))
                    : pagedSaved.map((company) => (
                        <EnrichedCompanyCard
                          key={company.id}
                          company={mergeLeadHints(savedToEnriched(company), leadHintsMap)}
                          isResearched={!!company.deep_research_json}
                          hasEmails={(() => {
                            if (!company.generated_emails_json) return false;
                            try {
                              const d = JSON.parse(company.generated_emails_json) as OutreachEmailsResponse;
                              return (d.emails || []).some((e) => (e.recipient_email || '').trim().length > 0);
                            } catch { return false; }
                          })()}
                          articleCount={company.article_count ?? 0}
                          autochain={autochain.companies[company.company_name]}
                          onClick={() => {
                            let report: DeepResearchReport | null = null;
                            if (company.deep_research_json) {
                              try {
                                const r = JSON.parse(company.deep_research_json) as DeepResearchReport;
                                // Don't use failed reports — let modal re-fetch
                                const md = (r.report_markdown || '').trim();
                                if (md && !md.includes('Report generation failed') && md.length > 100) {
                                  report = r;
                                }
                              } catch { /* ignore */ }
                            }
                            const emails = company.generated_emails_json
                              ? (JSON.parse(company.generated_emails_json) as OutreachEmailsResponse)
                              : null;
                            setModalState({ company: mergeLeadHints(savedToEnriched(company), leadHintsMap), report, emails });
                          }}
                        />
                      ))
                  }
                </div>
              )}

              {/* Web search loading */}
              {searchLoading && (
                <div style={{ display: "flex", flexDirection: "column", alignItems: "center", padding: "48px 0", gap: 12 }}>
                  <Loader2 size={26} style={{ color: "var(--accent)", animation: "spin 1s linear infinite" }} />
                  <span style={{ fontSize: 13, color: "var(--text-muted)" }}>
                    {searchSlow ? "Taking longer than expected…" : "Searching web + enriching companies…"}
                  </span>
                </div>
              )}

              {/* Web results — clicking opens the full deep research modal so
                  research + email generation fire automatically, same as saved cards */}
              {dedupedWebResults.length > 0 && (
                <>
                  <SectionLabel count={dedupedWebResults.length} style={{ marginTop: filteredSaved.length > 0 ? 16 : 0 }}>Web Results</SectionLabel>
                  <div className="companies-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 260px), 1fr))", gap: 10 }}>
                    {dedupedWebResults.map((company) => (
                      <SearchCompanyCard
                        key={company.id}
                        company={company}
                        onClick={() =>
                          setModalState({
                            company: searchResultToEnriched(company),
                            report: null,
                            emails: null,
                          })
                        }
                      />
                    ))}
                  </div>
                </>
              )}
            </>
          )}

          {/* Bottom breathing room inside scroll area */}
          <div style={{ height: 16 }} />
        </div>

        {/* ── Pinned pagination bar — always rendered, never jumps ── */}
        <PaginationBar
          loading={loadingSaved}
          page={page}
          totalPages={totalPages}
          total={filteredSaved.length}
          pageSize={PAGE_SIZE}
          onPageChange={goToPage}
          variant="bar"
        />
      </div>

      <CompanyDetailPanel company={panelCompany} onClose={() => setPanelCompany(null)} />

      {modalState && (
        <CompanyDeepResearchModal
          company={modalState.company}
          onClose={() => setModalState(null)}
          preloadedReport={modalState.report}
          preloadedEmails={modalState.emails}
          pipelineManaged={modalState.pipelineManaged}
        />
      )}
    </>
  );
}

/* ── Section label ───────────────────────────────────────── */

function SectionLabel({ children, count, style }: { children: React.ReactNode; count: number; style?: React.CSSProperties }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10, ...style }}>
      <span style={{ fontSize: 11, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.06em" }}>{children}</span>
      <span style={{ fontSize: 10, padding: "1px 6px", borderRadius: 999, background: "var(--surface-raised)", color: "var(--text-xmuted)", fontWeight: 600 }}>{count}</span>
      <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
    </div>
  );
}

/* ── Card Skeleton ─────────── single source of truth from /ui/skeleton ── */

function CardSkeleton() {
  return <SkeletonCard lines={2} />;
}

/* ── Search Company Card ─────────────────────────────────── */

function SearchCompanyCard({ company, onClick }: { company: CompanySearchResult; onClick: () => void }) {
  const router       = useRouter();
  const industry     = normalizeIndustry(company.industry);
  const city         = extractCity(company.headquarters);
  const totalSignals = (company.live_news?.length ?? 0) + (company.recent_articles?.length ?? 0);

  return (
    <div className="card card-hover enriched-company-card" onClick={onClick} style={{ padding: "14px 16px", cursor: "pointer" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <CompanyLogo domain={company.domain} size={36} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", letterSpacing: "-0.01em", marginBottom: 2 }}>
            {company.company_name}
          </div>
          <div style={{ fontSize: 11, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
            {company.domain && (
              <span style={{ color: "var(--blue)", display: "inline-flex", alignItems: "center", gap: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                <Globe size={9} />{company.domain}
              </span>
            )}
            {company.domain && (city || industry) && <span style={{ color: "var(--border-strong)" }}>·</span>}
            {city && <span style={{ display: "inline-flex", alignItems: "center", gap: 2, flexShrink: 0 }}><MapPin size={9} />{city}</span>}
            {!city && industry && <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{industry}</span>}
          </div>
        </div>
        <div style={{ display: "flex", gap: 4, flexShrink: 0, alignItems: "center" }}>
          {totalSignals > 0 && (
            <span style={{ display: "inline-flex", alignItems: "center", gap: 3, padding: "2px 7px", background: "var(--accent-light)", borderRadius: 5, fontSize: 11, fontWeight: 700, color: "var(--accent)" }}>
              <Newspaper size={9} />{totalSignals}
            </span>
          )}
          <button
            onClick={(e) => { e.stopPropagation(); router.push(`/worklist/${company.id}`); }}
            style={{ display: "inline-flex", alignItems: "center", gap: 2, fontSize: 10, fontWeight: 600, color: "var(--accent)", background: "none", border: "none", cursor: "pointer", padding: 0, flexShrink: 0 }}
          >
            <ArrowRight size={11} />
          </button>
        </div>
      </div>
      {company.description && (
        <p className="company-card-desc" style={{ fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.55, margin: "8px 0 0", display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
          {company.description}
        </p>
      )}
    </div>
  );
}
