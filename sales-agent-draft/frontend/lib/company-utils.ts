/**
 * Shared converters: SavedCompany → EnrichedCompany and LeadRecord → EnrichedCompany.
 *
 * Imported by both /companies and /leads pages so every card renders
 * identical data regardless of which page it appears on.
 */

import type { SavedCompany, EnrichedCompany, LeadRecord } from "@/lib/types";

// Domains that are news/social/generic — never a company's own website
const _NOISE_DOMAINS = new Set([
  "google.com", "reuters.com", "bloomberg.com", "yahoo.com", "wikipedia.org",
  "linkedin.com", "twitter.com", "facebook.com", "youtube.com", "bbc.com",
  "cnn.com", "msn.com", "forbes.com", "wsj.com", "ft.com", "cnbc.com",
  "moneycontrol.com", "livemint.com", "economictimes.com", "ndtv.com",
  "businesstoday.in", "thehindubusinessline.com", "financialexpress.com",
  "psuconnect.in", "business-standard.com", "etpharma.com",
  "github.com", "reddit.com", "medium.com", "x.com",
]);

function _extractHostname(url: string): string {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
}

// ─── SavedCompany → EnrichedCompany ────────────────────────────────────────

export function savedToEnriched(c: SavedCompany): EnrichedCompany {
  // Parse deep_research_json once — used for summary, domain, and HQ extraction
  let dr: Record<string, unknown> | null = null;
  if (c.deep_research_json) {
    try { dr = JSON.parse(c.deep_research_json); } catch { /* ignore */ }
  }

  // 1) Summary
  let summary = c.description || "";
  if (!summary) {
    try {
      const news = Array.isArray(c.live_news)
        ? c.live_news
        : (JSON.parse((c.live_news as unknown as string) || "[]") as { title?: string }[]);
      if (news.length > 0) summary = (news[0] as { title?: string })?.title || "";
    } catch { /* ignore */ }
  }
  if (!summary && dr) {
    const raw = (dr.why_flagged_explanation || dr.company_overview || dr.overview || dr.summary ||
      (dr.report_markdown as string)?.replace(/^#+\s+/gm, "").replace(/\*\*/g, "").split("\n").find(l => l.trim().length > 40) ||
      "") as string;
    summary = raw.slice(0, 200);
  }

  // 2) Domain — DB field → website column → deep_research sources → contact emails
  let domain = c.domain
    || (c.website ? c.website.replace(/^https?:\/\//, "").split("/")[0] : "")
    || "";
  if (!domain && dr) {
    const sources = (dr.sources ?? []) as string[];
    const hostnames = sources.map(_extractHostname).filter(Boolean);
    const nameSlug = c.company_name.toLowerCase().replace(/[^a-z0-9]/g, "");
    // Prefer a hostname containing the company name
    domain = hostnames.find(h => h.replace(/[.\-]/g, "").includes(nameSlug))
      || hostnames.find(h => !_NOISE_DOMAINS.has(h) && !_NOISE_DOMAINS.has(h.split(".").slice(-2).join(".")))
      || "";
  }
  if (!domain && c.contacts?.length) {
    const email = c.contacts.find(p => p.email)?.email;
    if (email) {
      const d = email.split("@")[1];
      if (d && !_NOISE_DOMAINS.has(d)) domain = d;
    }
  }

  // 3) CEO from key_people when top-level ceo column is empty
  let ceo = c.ceo || "";
  if (!ceo && c.key_people?.length) {
    const match = c.key_people.find(p => /ceo|founder|president|director/i.test(p.role || p.title || ""));
    if (match) ceo = match.name;
  }

  // 4) Headquarters — try to pull from report_markdown "Additional Information" section
  let hq = c.headquarters || "";
  if (!hq && dr?.report_markdown) {
    const md = dr.report_markdown as string;
    const hqMatch = md.match(/\*\*(?:Headquarters|HQ|Head\s*Office)\*\*[:\s]+([^\n*]+)/i);
    if (hqMatch) hq = hqMatch[1].trim();
  }

  return {
    company_name: c.company_name,
    domain,
    industry: c.industry || "",
    target_industry: c.industry || "",
    ceo_name: ceo,
    revenue: c.revenue || "",
    employee_count: c.employee_count || "",
    headquarters: hq,
    company_summary: summary,
    buying_readiness: "",
    score: c.score ?? undefined,
    score_freshness: c.score_freshness ?? undefined,
    score_relevance: c.score_relevance ?? undefined,
    score_updated_at: c.score_updated_at ?? undefined,
    key_products: c.products_services || [],
    key_people: (c.key_people || []).map(p => ({ name: p.name, role: p.role ?? p.title ?? "" })),
    hot_signals: [],
    pain_points: [],
    funding_info: "",
    news_count: c.article_count || 0,
    articles_extracted: 0,
    sources_used: [],
  };
}

// ─── LeadRecord → EnrichedCompany ──────────────────────────────────────────

export function leadToEnriched(lead: LeadRecord): EnrichedCompany {
  let intel: Record<string, unknown> = {};
  const raw = (lead as unknown as { _enrichment_json?: string | object; enrichment_json?: string | object })._enrichment_json
            ?? (lead as unknown as { enrichment_json?: string | object }).enrichment_json;
  if (raw) {
    try {
      intel = typeof raw === "string" ? JSON.parse(raw) : (raw as Record<string, unknown>);
    } catch { /* ignore */ }
  }

  const get = <T,>(k: string, fallback: T): T => (intel[k] as T) ?? fallback;

  const trendTitle = lead.trend_title || "";
  const targetIndustry = trendTitle.replace(/^(Industry Focus|Company Intelligence|Product Match):\s*/i, "").trim();

  return {
    company_name: lead.company_name,
    domain: lead.company_domain || (lead.company_website ? lead.company_website.replace(/^https?:\/\//, "").split("/")[0] : undefined),
    industry: get<string>("industry", "") || targetIndustry,
    target_industry: targetIndustry,
    ceo_name: get<string>("ceo_name", "") || get<{ name: string; role: string }[]>("key_people", []).find(p => /ceo|founder|president|director/i.test(p.role))?.name || "",
    revenue: get<string>("revenue", ""),
    employee_count: get<string>("employee_count", ""),
    headquarters: get<string>("headquarters", "") || [lead.company_city, lead.company_state].filter(Boolean).join(", "),
    company_summary: get<string>("company_summary", "") || lead.company_description || lead.reason_relevant || "",
    buying_readiness: get<string>("buying_readiness", "") || (lead.confidence > 0.75 ? "high" : lead.confidence > 0.55 ? "medium" : "low"),
    buying_readiness_reason: get<string>("buying_readiness_reason", ""),
    key_products: get<string[]>("key_products", []),
    key_people: get<{ name: string; role: string }[]>("key_people", []),
    hot_signals: get<string[]>("hot_signals", []),
    pain_points: get<string[]>("pain_points", lead.pain_point ? [lead.pain_point] : []),
    funding_info: get<string>("funding_info", ""),
    founded: get<string>("founded", ""),
    recent_partnerships: get<string[]>("recent_partnerships", []),
    expansion_signals: get<string[]>("expansion_signals", []),
    most_recent_event: get<string>("most_recent_event", "") || lead.trigger_event || "",
    most_recent_event_date: get<string>("most_recent_event_date", ""),
    news_headlines: get<{ title: string; date: string; url: string }[]>("news_headlines", []),
    news_count: 0,
    articles_extracted: 0,
    sources_used: Object.keys(intel).length > 0 ? ["Research + AI"] : ["Pipeline"],
    data_quality: get<string>("data_quality", ""),
  };
}

// ─── CompanySearchResult → EnrichedCompany ─────────────────────────────────

import type { CompanySearchResult } from "@/lib/types";

export function searchResultToEnriched(c: CompanySearchResult): EnrichedCompany {
  const domain = c.domain
    || (c.website ? c.website.replace(/^https?:\/\//, "").split("/")[0] : "");
  return ({
    id: c.id,
    company_name: c.company_name,
    domain,
    website: c.website || "",
    industry: c.industry || "",
    target_industry: c.industry || "",
    description: c.description || "",
    company_summary: c.description || "",
    headquarters: "",
    employee_count: "",
    founded: "",
    founded_year: null,
    ceo_name: "",
    revenue: "",
    funding_stage: "",
    total_funding: "",
    investors: [],
    competitors: [],
    tech_stack: [],
    sub_industries: [],
    key_people: [],
    products_services: [],
    article_count: 0,
    recent_articles: [],
    live_news: [],
    hot_signals: [],
    pain_points: [],
    key_products: [],
    most_recent_event: "",
    buying_readiness: "",
    score: undefined,
    score_freshness: undefined,
    score_relevance: undefined,
    reason_relevant: c.reason_relevant || "",
    contacts: [],
    sources_used: ["Web search"],
    data_quality: "low",
    funding_info: "",
    news_count: 0,
    articles_extracted: 0,
  }) as EnrichedCompany;
}

/**
 * Merge lead-sourced data into a SavedCompany-based EnrichedCompany,
 * filling gaps (domain, headquarters, CEO, etc.) that the saved record lacks.
 */
export function mergeLeadHints(
  enriched: EnrichedCompany,
  leadsMap: Map<string, EnrichedCompany>,
): EnrichedCompany {
  const hint = leadsMap.get(enriched.company_name.toLowerCase());
  if (!hint) return enriched;
  return {
    ...enriched,
    domain: enriched.domain || hint.domain,
    headquarters: enriched.headquarters || hint.headquarters,
    ceo_name: enriched.ceo_name || hint.ceo_name,
    revenue: enriched.revenue || hint.revenue,
    employee_count: enriched.employee_count || hint.employee_count,
    buying_readiness: enriched.buying_readiness || hint.buying_readiness,
    hot_signals: enriched.hot_signals.length ? enriched.hot_signals : hint.hot_signals,
    key_products: enriched.key_products?.length ? enriched.key_products : hint.key_products,
    company_summary: enriched.company_summary || hint.company_summary,
  };
}
