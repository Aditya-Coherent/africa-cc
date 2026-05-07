"use client";

import { useState, useEffect } from "react";
import { ExternalLink, Mail } from "lucide-react";
import { CompanyLogo } from "@/components/ui/company-logo";
import { usePipelineContext } from "@/contexts/pipeline-context";
import { confidenceColor, formatConfidencePercent, displayCompanyName, extractDomain, stripMarkdown, isGarbageTitle, isSimilarText } from "@/lib/utils";
import { PaginationBar } from "@/components/ui/pagination-bar";
import { LeadSidePanel } from "./lead-side-panel";
import type { LeadRecord } from "@/lib/types";

const PAGE_SIZE = 10;

// ── Table Row ──────────────────────────────────────

function LeadTableRow({ lead, selected, onSelect }: { lead: LeadRecord; selected: boolean; onSelect: () => void }) {
  const location = [lead.company_city, lead.company_state].filter(Boolean).join(", ");
  const confPct = formatConfidencePercent(lead.confidence);
  const cc = confidenceColor(lead.confidence);

  const p0 = lead.people?.[0];
  const personEmail = lead.contact_email || p0?.email || "";
  const extraPeople = (lead.people?.length ?? 0) > 1 ? lead.people!.length - 1 : 0;

  return (
    <tr
      onClick={onSelect}
      style={{
        cursor: "pointer",
        background: selected ? "var(--accent-light)" : "transparent",
        transition: "background 100ms",
        borderBottom: "1px solid var(--border)",
      }}
      onMouseEnter={e => { if (!selected) e.currentTarget.style.background = "var(--surface-raised)"; }}
      onMouseLeave={e => { if (!selected) e.currentTarget.style.background = "transparent"; }}
    >
      {/* Confidence dot */}
      <td style={{ padding: "10px 8px", verticalAlign: "middle", width: 24 }}>
        <div title={`${confPct}% ${confidenceColor(lead.confidence).label}`} style={{
          width: 8, height: 8, borderRadius: "50%", background: cc.text, flexShrink: 0,
        }} />
      </td>

      {/* Company */}
      <td style={{ padding: "10px 12px", verticalAlign: "middle" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <CompanyLogo domain={lead.company_domain || (lead.company_website ? extractDomain(lead.company_website) : undefined)} size={24} />
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 180 }}>
              {displayCompanyName(lead.company_name)}
            </div>
            {location && (
              <div style={{ fontSize: 10, color: "var(--text-xmuted)" }}>{location}</div>
            )}
          </div>
        </div>
      </td>

      {/* Signal */}
      <td style={{ padding: "10px 12px", verticalAlign: "middle", minWidth: 0 }}>
        <div style={{
          fontSize: 12, color: "var(--text)", maxWidth: 320,
          overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
        }}>
          {(() => {
            const title = lead.trend_title && !isGarbageTitle(lead.trend_title) ? lead.trend_title : null;
            const trigger = lead.trigger_event && !isSimilarText(lead.trigger_event, lead.company_description || "") ? lead.trigger_event : null;
            return stripMarkdown(title || trigger || lead.pain_point || "—");
          })()}
        </div>
      </td>

      {/* Match Score */}
      <td style={{ padding: "10px 12px", verticalAlign: "middle", textAlign: "center", flexShrink: 0 }}>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 1 }}>
          <span style={{
            fontSize: 11, fontWeight: 700, color: cc.text,
            padding: "2px 8px", borderRadius: 999, background: cc.bg,
          }}>
            {confPct}%
          </span>
          <span style={{ fontSize: 9, color: "var(--text-xmuted)", fontWeight: 500 }}>Match</span>
        </div>
      </td>

      {/* Actions */}
      <td style={{ padding: "10px 12px", verticalAlign: "middle", textAlign: "right", flexShrink: 0 }}>
        <div style={{ display: "flex", gap: 4, alignItems: "center", justifyContent: "flex-end" }}>
          {personEmail && (
            <a
              href={`mailto:${personEmail}`}
              onClick={e => e.stopPropagation()}
              title={`Email ${personEmail}`}
              style={{ color: "var(--accent)", display: "flex", padding: 6, borderRadius: 5, transition: "background 100ms" }}
              onMouseEnter={e => (e.currentTarget.style.background = "var(--accent-light)")}
              onMouseLeave={e => (e.currentTarget.style.background = "transparent")}
            >
              <Mail size={14} />
            </a>
          )}
          <a
            href={`/leads/${lead.id ?? 0}`}
            onClick={e => e.stopPropagation()}
            title="Full profile"
            style={{ color: "var(--text-muted)", display: "flex", padding: 6, borderRadius: 5, transition: "all 100ms" }}
            onMouseEnter={e => { e.currentTarget.style.background = "var(--surface-raised)"; e.currentTarget.style.color = "var(--text)"; }}
            onMouseLeave={e => { e.currentTarget.style.background = "transparent"; e.currentTarget.style.color = "var(--text-muted)"; }}
          >
            <ExternalLink size={14} />
          </a>
        </div>
      </td>
    </tr>
  );
}

// ── Side Panel wrapper (uses shared component) ────

function LeadSidePanelLocal({ lead, onClose }: { lead: LeadRecord; onClose: () => void }) {
  const { trends } = usePipelineContext();
  const matchedTrend = trends.find((t) => t.title === lead.trend_title);
  return <LeadSidePanel lead={lead} onClose={onClose} matchedTrend={matchedTrend} />;
}

// ── Leads Panel (Table + Side Panel) ──────────────

interface LeadsPanelProps {
  leads: LeadRecord[];
  loading?: boolean;
  selectedId?: string;
}

export function LeadsPanel({ leads, loading, selectedId }: LeadsPanelProps) {
  const [page, setPage] = useState(1);
  const [selectedLeadId, setSelectedLeadId] = useState<number | null>(() => {
    if (selectedId) {
      const lead = leads.find((l) => String(l.id) === selectedId);
      return lead?.id ?? null;
    }
    return null;
  });

  // Reset to page 1 when leads list changes (filter/sort change)
  useEffect(() => { setPage(1); }, [leads]);

  // Sync selectedId URL param on mount
  useEffect(() => {
    if (selectedId) {
      const lead = leads.find((l) => String(l.id) === selectedId);
      if (lead?.id) setSelectedLeadId(lead.id);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const totalPages = Math.max(1, Math.ceil(leads.length / PAGE_SIZE));
  const start = (page - 1) * PAGE_SIZE;
  const pagedLeads = leads.slice(start, start + PAGE_SIZE);
  const selected = pagedLeads.find((l) => l.id === selectedLeadId) ?? null;

  const goTo = (p: number) => {
    setPage(p);
    setSelectedLeadId(null); // close side panel on page change
  };

  if (loading) {
    return (
      <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", padding: "16px 24px" }}>
        <div style={{ flex: 1, border: "1px solid var(--border)", borderRadius: 10, overflow: "hidden", display: "flex", flexDirection: "column" }}>
          <div style={{ flex: 1, overflow: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <tbody>
                {Array.from({ length: PAGE_SIZE }).map((_, i) => (
                  <tr key={i} style={{ borderBottom: "1px solid var(--border)" }}>
                    <td style={{ padding: "12px 8px", width: 24 }}><div className="skeleton" style={{ width: 8, height: 8, borderRadius: "50%" }} /></td>
                    <td style={{ padding: "12px 12px" }}><div className="skeleton" style={{ height: 13, width: "55%" }} /></td>
                    <td style={{ padding: "12px 12px" }}><div className="skeleton" style={{ height: 13, width: "75%" }} /></td>
                    <td style={{ padding: "12px 12px", width: 60 }}><div className="skeleton" style={{ height: 13, width: "80%" }} /></td>
                    <td style={{ padding: "12px 12px", width: 64 }}><div className="skeleton" style={{ height: 13, width: "60%" }} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <PaginationBar loading page={1} totalPages={1} total={0} pageSize={PAGE_SIZE} onPageChange={() => {}} />
        </div>
      </div>
    );
  }

  if (leads.length === 0) {
    return (
      <div style={{ padding: "50px 20px", textAlign: "center", color: "var(--text-muted)", fontSize: 13 }}>
        <Mail size={28} style={{ color: "var(--text-xmuted)", margin: "0 auto 10px" }} />
        <p style={{ fontWeight: 500, color: "var(--text-secondary)" }}>No leads generated yet</p>
        <p style={{ fontSize: 12, color: "var(--text-xmuted)", marginTop: 4 }}>
          Run the pipeline to start
        </p>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", height: "100%", minHeight: 0 }}>

      {/* Table column — full height, pagination pinned at bottom of card */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", padding: "16px 24px", minWidth: 0 }}>
        <div style={{ flex: 1, border: "1px solid var(--border)", borderRadius: 10, overflow: "hidden", display: "flex", flexDirection: "column" }}>
          <div style={{ flex: 1, overflow: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
              <thead>
                <tr style={{ borderBottom: "1px solid var(--border)", background: "var(--surface-raised)" }}>
                  <th style={{ padding: "12px 8px", width: 24 }} />
                  <th style={{ padding: "12px 12px", textAlign: "left", fontSize: 10, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.06em", whiteSpace: "nowrap" }}>Company</th>
                  <th style={{ padding: "12px 12px", textAlign: "left", fontSize: 10, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.06em", whiteSpace: "nowrap" }}>Signal</th>
                  <th style={{ padding: "12px 12px", textAlign: "center", fontSize: 10, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.06em", whiteSpace: "nowrap" }}>Match</th>
                  <th style={{ padding: "12px 12px", textAlign: "right", fontSize: 10, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.06em", whiteSpace: "nowrap" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {pagedLeads.map((lead, i) => (
                  <LeadTableRow
                    key={`${lead.id ?? i}`}
                    lead={lead}
                    selected={lead.id === selectedLeadId}
                    onSelect={() => setSelectedLeadId(lead.id === selectedLeadId ? null : (lead.id ?? null))}
                  />
                ))}
              </tbody>
            </table>
          </div>

          <PaginationBar
            page={page}
            totalPages={totalPages}
            total={leads.length}
            pageSize={PAGE_SIZE}
            onPageChange={goTo}
          />
        </div>
      </div>

      {/* Side panel */}
      <div style={{
        width: selected ? 380 : 0,
        minWidth: selected ? 340 : 0,
        maxWidth: 420,
        borderLeft: selected ? "1px solid var(--border)" : "none",
        overflow: "hidden",
        flexShrink: 0,
        background: "var(--surface)",
        transition: "width 250ms cubic-bezier(0.4, 0, 0.2, 1), min-width 250ms cubic-bezier(0.4, 0, 0.2, 1)",
      }}>
        {selected && <LeadSidePanelLocal lead={selected} onClose={() => setSelectedLeadId(null)} />}
      </div>
    </div>
  );
}
