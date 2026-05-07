"use client";

import { Mail, Newspaper, Building2, Globe, Users, DollarSign, TrendingUp, Microscope, Loader2, Send, CheckCircle2 } from "lucide-react";
import { CompanyLogo } from "@/components/ui/company-logo";
import type { EnrichedCompany } from "@/lib/types";
import type { AutochainCompanyRow } from "@/hooks/use-pipeline";

function scoreTier(n: number): { bg: string; color: string } {
  if (n >= 55) return { bg: "#22c55e20", color: "#16a34a" };  // green
  if (n >= 30) return { bg: "#f59e0b20", color: "#d97706" };  // amber
  return { bg: "#ef444420", color: "#ef4444" };                // red
}

interface Props {
  company: EnrichedCompany;
  index?: number;
  onClick?: () => void;
  /** True when deep research has already been run for this company. */
  isResearched?: boolean;
  /** True when outreach emails have been generated. */
  hasEmails?: boolean;
  /** Number of news/signal articles. */
  articleCount?: number;
  /** Live per-company autochain row (research/emails/batch state). */
  autochain?: AutochainCompanyRow;
}

function autochainStatusText(row: AutochainCompanyRow): string {
  if (row.batch === "sent")    return "✓ Sent";
  if (row.batch === "claimed") return "Drafting in Outlook…";
  if (row.batch === "queued")  return "Queued for desktop";
  if (row.emails === "done")   return `${row.email_count || "✓"} emails drafted`;
  if (row.emails === "in_progress") return "Drafting emails…";
  if (row.research === "done")        return "Researched";
  if (row.research === "in_progress") return "Researching…";
  return "In pipeline queue";
}

/** Derive a short label + color for the autochain phase the company is in. */
function autochainBadge(row: AutochainCompanyRow): { icon: React.ReactNode; label: string; bg: string; color: string } | null {
  // Batch terminal wins (user can see work "landed")
  if (row.batch === "sent")    return { icon: <CheckCircle2 size={8} />, label: "Sent", bg: "var(--green-light)", color: "var(--green)" };
  if (row.batch === "claimed") return { icon: <Send size={8} />, label: "Drafting in Outlook", bg: "#3b82f620", color: "#3b82f6" };
  if (row.batch === "queued")  return { icon: <Send size={8} />, label: "Queued for desktop", bg: "#0ea5e920", color: "#0ea5e9" };
  if (row.batch === "failed")  return { icon: <Mail size={8} />, label: "Batch failed", bg: "var(--red-light)", color: "var(--red)" };
  // Then email phase
  if (row.emails === "done")        return { icon: <Mail size={8} />, label: `${row.email_count || "✓"} drafted`, bg: "var(--green-light)", color: "var(--green)" };
  if (row.emails === "in_progress") return { icon: <Loader2 size={8} className="spin" />, label: "Drafting emails", bg: "#a855f720", color: "#a855f7" };
  // Then research phase
  if (row.research === "done")        return { icon: <Microscope size={8} />, label: "Researched", bg: "var(--accent-light)", color: "var(--accent)" };
  if (row.research === "in_progress") return { icon: <Loader2 size={8} className="spin" />, label: "Researching", bg: "var(--accent-light)", color: "var(--accent)" };
  // Still waiting for the fan-out to pick it up
  return { icon: <Loader2 size={8} className="spin" />, label: "In queue", bg: "var(--surface-raised)", color: "var(--text-muted)" };
}

export function EnrichedCompanyCard({ company, index = 0, onClick, isResearched, hasEmails, articleCount, autochain }: Props) {
  const showLogo = !!company.domain;
  const scoreVal = typeof company.score === "number" ? company.score : null;
  const st = scoreVal !== null ? scoreTier(scoreVal) : null;
  const scoreTitle = scoreVal !== null
    ? `Score ${scoreVal}/100 — freshness ${company.score_freshness ?? 0}/50 + product relevance ${company.score_relevance ?? 0}/50${company.score_updated_at ? ` · updated ${new Date(company.score_updated_at).toLocaleString()}` : ""}`
    : "";

  return (
    <div
      className="card enriched-company-card"
      onClick={onClick}
      style={{
        padding: "14px 16px",
        display: "flex",
        flexDirection: "column",
        gap: 8,
        animation: "fadeIn 0.4s ease",
        animationDelay: `${Math.min(index, 12) * 0.04}s`,
        animationFillMode: "backwards",
        cursor: "pointer",
        transition: "transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease",
      }}
      onMouseEnter={(e) => {
        e.currentTarget.style.transform = "translateY(-2px)";
        e.currentTarget.style.boxShadow = "0 6px 20px rgba(0,0,0,0.12)";
        e.currentTarget.style.borderColor = "var(--accent)";
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.transform = "";
        e.currentTarget.style.boxShadow = "";
        e.currentTarget.style.borderColor = "";
      }}
    >
      {/* Header row: logo/icon + name + status badges */}
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        {showLogo
          ? <CompanyLogo domain={company.domain!} size={36} />
          : <Building2 size={14} style={{ color: "var(--accent)", flexShrink: 0 }} />
        }
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <div style={{ fontSize: showLogo ? 13 : 14, fontWeight: 700, color: "var(--text-primary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", letterSpacing: showLogo ? "-0.01em" : undefined, flex: 1, minWidth: 0 }}>
              {company.company_name}
            </div>
            {scoreVal !== null && st && (
              <span title={scoreTitle} style={{ fontSize: 12, fontWeight: 800, padding: "3px 10px", borderRadius: 999, background: st.bg, color: st.color, letterSpacing: 0.3, flexShrink: 0 }}>
                {scoreVal}
              </span>
            )}
          </div>
          {(company.industry || company.target_industry) && (
            <div style={{ fontSize: 11, color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {company.industry || company.target_industry}
              {company._loading && (
                <span style={{ marginLeft: 6, color: "var(--accent)", fontWeight: 600 }}>· enriching…</span>
              )}
            </div>
          )}
        </div>
        {/* Status badges */}
        <div style={{ display: "flex", flexDirection: "column", gap: 3, flexShrink: 0, alignItems: "flex-end" }}>
          <div style={{ display: "flex", gap: 3, flexWrap: "wrap", justifyContent: "flex-end" }}>
            {autochain && (() => {
              const b = autochainBadge(autochain);
              if (!b) return null;
              return (
                <span title={`Research: ${autochain.research} · Emails: ${autochain.emails} · Batch: ${autochain.batch}`}
                  style={{ display: "inline-flex", alignItems: "center", gap: 3, padding: "2px 6px", background: b.bg, borderRadius: 5, fontSize: 9, fontWeight: 700, color: b.color }}>
                  {b.icon}{b.label}
                </span>
              );
            })()}
            {!autochain && hasEmails && (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 2, padding: "2px 6px", background: "var(--green-light)", borderRadius: 5, fontSize: 9, fontWeight: 700, color: "var(--green)" }}>
                <Mail size={8} />Emails
              </span>
            )}
            {!autochain && isResearched && (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 2, padding: "2px 6px", background: "var(--accent-light)", borderRadius: 5, fontSize: 9, fontWeight: 700, color: "var(--accent)" }}>
                <Microscope size={8} />Researched
              </span>
            )}
            {(articleCount ?? 0) > 0 && (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 2, padding: "2px 6px", background: "var(--surface-raised)", borderRadius: 5, fontSize: 9, fontWeight: 600, color: "var(--text-muted)", border: "1px solid var(--border)" }}>
                <Newspaper size={8} />{articleCount}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Summary */}
      {company.company_summary && (
        <p className="ec-summary" style={{
          fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.45, margin: 0,
          display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden",
        }}>
          {company.company_summary}
        </p>
      )}

      {/* Key facts row */}
      <div className="ec-facts" style={{ display: "flex", flexWrap: "wrap", gap: "4px 10px", fontSize: 10, color: "var(--text-muted)" }}>
        {company.domain && (
          <span style={{ display: "flex", alignItems: "center", gap: 3, color: "var(--blue)" }}>
            <Globe size={10} /> {company.domain}
          </span>
        )}
        {company.ceo_name && (
          <span style={{ display: "flex", alignItems: "center", gap: 3 }}>
            <Users size={10} /> {company.ceo_name}
          </span>
        )}
        {company.revenue && (
          <span style={{ display: "flex", alignItems: "center", gap: 3 }}>
            <DollarSign size={10} /> {company.revenue}
          </span>
        )}
        {company.headquarters && <span>{company.headquarters}</span>}
        {company.employee_count && <span>{company.employee_count}</span>}
      </div>

      {/* Hot signals (max 2) */}
      {company.hot_signals.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
          {company.hot_signals.slice(0, 2).map((signal, i) => (
            <span key={i} style={{
              fontSize: 9, padding: "2px 6px", borderRadius: 4,
              background: "var(--accent-light, #3b82f620)", color: "var(--accent)",
              maxWidth: "100%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
            }}>
              <TrendingUp size={8} style={{ display: "inline", verticalAlign: "middle", marginRight: 3 }} />
              {signal.length > 70 ? signal.slice(0, 67) + "..." : signal}
            </span>
          ))}
          {company.hot_signals.length > 2 && (
            <span style={{ fontSize: 9, color: "var(--text-muted)" }}>+{company.hot_signals.length - 2} more</span>
          )}
        </div>
      )}

      {/* Queue / research status footer */}
      <div className="ec-click-hint" style={{ marginTop: "auto", paddingTop: 4, fontSize: 9, display: "flex", alignItems: "center", gap: 4, opacity: 0.8 }}>
        {autochain ? (
          <span style={{ color: "var(--accent)" }}>{autochainStatusText(autochain)}</span>
        ) : isResearched ? (
          <span style={{ color: "var(--green, #16a34a)" }}>✓ Research complete</span>
        ) : (
          <span style={{ color: "var(--text-muted)" }}>In pipeline queue</span>
        )}
      </div>
    </div>
  );
}
