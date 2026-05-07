"use client";

import {
  X, Mail, Send, ExternalLink, Zap,
} from "lucide-react";
import { MarkdownText } from "@/components/ui/markdown-text";
import { CompanyLogo } from "@/components/ui/company-logo";
import { PersonAvatar } from "@/components/ui/person-avatar";
import { confidenceColor, formatConfidencePercent, cleanTriggerEvent, cleanOpeningLine, displayCompanyName, extractDomain, hopLabel, leadTypeLabel, eventTypeLabel, TYPE_COLORS, companyBio, isGarbageTitle } from "@/lib/utils";
import type { LeadRecord, TrendData } from "@/lib/types";

// ── Shared Lead Side Panel ────────────────────────

interface LeadSidePanelProps {
  lead: LeadRecord;
  onClose: () => void;
  matchedTrend?: TrendData | null;
  focusContactIdx?: number;
}

export function LeadSidePanel({ lead, onClose, matchedTrend, focusContactIdx }: LeadSidePanelProps) {
  const location = [lead.company_city, lead.company_state].filter(Boolean).join(", ");
  const triggerEvent = cleanTriggerEvent(lead);
  const openingLine = cleanOpeningLine(lead.opening_line);
  const confPct = formatConfidencePercent(lead.confidence);
  const cc = confidenceColor(lead.confidence);
  const tc = TYPE_COLORS[lead.lead_type] ?? { accent: "var(--text-muted)", bg: "var(--surface-raised)" };
  const ta = { color: tc.accent, bg: tc.bg };

  // Build unified contacts list
  const people = lead.people ?? [];
  const primaryName = lead.contact_name || people[0]?.person_name || "";
  const primaryEmail = lead.contact_email || people[0]?.email || "";
  const allContacts: { name: string; role: string; email: string; idx: number }[] = [];
  if (primaryName || primaryEmail) {
    allContacts.push({
      name: primaryName || "Primary Contact",
      role: lead.contact_role || people[0]?.role || "",
      email: primaryEmail,
      idx: 0,
    });
  }
  people.forEach((p, i) => {
    if (p.person_name && p.person_name === primaryName) return;
    allContacts.push({ name: p.person_name || `Contact ${allContacts.length + 1}`, role: p.role || "", email: p.email || "", idx: i });
  });
  // When a specific person is focused (from analytics tree click), show only them
  const contacts = (focusContactIdx !== undefined && focusContactIdx >= 0)
    ? allContacts.filter(c => c.idx === focusContactIdx)
    : allContacts;

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", overflow: "hidden" }}>
      {/* ── Header ── */}
      <div style={{ padding: "12px 16px 10px", borderBottom: "1px solid var(--border)", flexShrink: 0 }}>
        {/* Top row: company + score + close */}
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
          <CompanyLogo domain={lead.company_domain || (lead.company_website ? extractDomain(lead.company_website) : undefined)} size={28} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", lineHeight: 1.3 }}>
              {displayCompanyName(lead.company_name)}
            </div>
            <div style={{ fontSize: 10, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 3, flexWrap: "wrap" }}>
              {lead.company_size_band && <span>{lead.company_size_band}</span>}
              {lead.company_size_band && location && <span>·</span>}
              {location && <span>{location}</span>}
            </div>
          </div>
          <span style={{ fontSize: 12, fontWeight: 700, color: cc.text, padding: "3px 8px", borderRadius: 6, background: cc.bg, flexShrink: 0 }}>
            {confPct}%
          </span>
          <button onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", display: "flex", padding: 3, flexShrink: 0 }}>
            <X size={15} />
          </button>
        </div>
      </div>

      {/* ── Scrollable body ── */}
      <div style={{ flex: 1, overflow: "auto" }}>

        {/* Contacts section — top priority */}
        {contacts.length > 0 && (
          <Section title={focusContactIdx !== undefined && focusContactIdx >= 0 ? "CONTACT" : `CONTACTS (${allContacts.length})`}>
            <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
              {contacts.map((c, i) => {
                const row = (
                  <div style={{
                    display: "flex", alignItems: "center", gap: 9, padding: "8px 10px",
                    background: "var(--surface-raised)", borderRadius: 8,
                  }}>
                    <PersonAvatar name={c.name} size={28} />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.name}</div>
                      {c.role && <div style={{ fontSize: 10, color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.role}</div>}
                    </div>
                    <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 2, flexShrink: 0 }}>
                      {c.email ? (
                        <Mail size={11} style={{ color: "var(--blue)" }} />
                      ) : (
                        <span style={{ fontSize: 8, color: "var(--text-xmuted)" }}>no email</span>
                      )}
                    </div>
                  </div>
                );
                return c.email
                  ? <a key={i} href={`mailto:${c.email}`} style={{ textDecoration: "none" }}>{row}</a>
                  : <div key={i}>{row}</div>;
              })}
            </div>
          </Section>
        )}

        {/* Trigger event / Signal */}
        {(lead.trigger_event || lead.trend_title) && (
          <Section title="SIGNAL">
            {lead.trend_title && !isGarbageTitle(lead.trend_title) && (
              <div style={{ fontSize: 13, fontWeight: 500, color: "var(--text)", marginBottom: triggerEvent ? 6 : 0, lineHeight: 1.5 }}>
                <MarkdownText text={lead.trend_title} />
              </div>
            )}
            {triggerEvent && (
              <div style={{ display: "flex", gap: 8, alignItems: "flex-start", padding: "8px 10px", background: "var(--amber-light)", borderRadius: "0 7px 7px 0", borderLeft: "3px solid var(--amber)" }}>
                <Zap size={10} style={{ color: "var(--amber)", flexShrink: 0, marginTop: 2 }} />
                <p style={{ fontSize: 11, color: "var(--text-secondary)", margin: 0, lineHeight: 1.55 }}><MarkdownText text={triggerEvent} /></p>
              </div>
            )}
          </Section>
        )}

        {/* Pain point / opportunity */}
        {lead.pain_point && (
          <Section title={lead.lead_type === "opportunity" ? "OPPORTUNITY" : lead.lead_type === "risk" ? "RISK FACTOR" : "PAIN POINT"}>
            <div style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.65, padding: "8px 10px", borderRadius: "0 7px 7px 0", borderLeft: `3px solid ${ta.color}`, background: ta.bg }}>
              {lead.pain_point}
            </div>
          </Section>
        )}

        {/* Service pitch */}
        {lead.service_pitch && (
          <Section title="YOUR ANGLE">
            <p style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.65, margin: 0 }}>
              {lead.service_pitch}
            </p>
          </Section>
        )}

        {/* Buying signals */}
        {lead.buying_signals && (
          <Section title="BUYING SIGNALS">
            <div style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.65, padding: "8px 10px", borderRadius: "0 7px 7px 0", borderLeft: "3px solid var(--blue)", background: "var(--blue-light)" }}>
              {lead.buying_signals}
            </div>
          </Section>
        )}

        {/* Target roles */}
        {lead.target_roles && lead.target_roles.length > 0 && (
          <Section title="TARGET ROLES">
            <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
              {lead.target_roles.map((role, i) => (
                <span key={i} style={{ fontSize: 10, padding: "3px 8px", borderRadius: 99, background: "var(--accent-light)", color: "var(--accent)", fontWeight: 600, border: "1px solid var(--accent)22" }}>
                  {role}
                </span>
              ))}
            </div>
          </Section>
        )}

        {/* Causal chain */}
        {lead.causal_chain && lead.causal_chain.length > 0 && (
          <Section title="HOW WE GOT HERE">
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {lead.causal_chain.map((step, i) => (
                <div key={i} style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
                  <div style={{ width: 16, height: 16, borderRadius: "50%", background: "var(--surface-raised)", border: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 8, fontWeight: 700, color: "var(--text-muted)", flexShrink: 0, marginTop: 1 }}>
                    {i + 1}
                  </div>
                  <span style={{ fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.55 }}>{step}</span>
                </div>
              ))}
            </div>
          </Section>
        )}

        {/* Company description — first sentence only */}
        {lead.company_description && (
          <Section title="ABOUT THE COMPANY">
            <p style={{ fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.55, margin: 0 }}>
              {companyBio(lead.company_description)}
            </p>
          </Section>
        )}

        {/* Source articles (from matched trend) */}
        {matchedTrend && <InlineSourceArticles matchedTrend={matchedTrend} />}
      </div>

      {/* ── Footer actions ── */}
      {primaryEmail && (
        <div style={{ padding: "10px 14px", borderTop: "1px solid var(--border)", display: "flex", gap: 8, flexShrink: 0 }}>
          <a
            href={`mailto:${primaryEmail}`}
            style={{
              flex: 1, display: "flex", alignItems: "center", justifyContent: "center", gap: 5,
              padding: "9px 12px", borderRadius: 7, fontSize: 12, fontWeight: 600,
              border: "none", background: "var(--accent)", color: "var(--text-on-accent)", textDecoration: "none",
            }}
          >
            <Send size={11} /> Draft Email
          </a>
        </div>
      )}
    </div>
  );
}

// ── Section helper (centered label with border lines) ────────

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div style={{ padding: "12px 16px" }}>
      <div style={{
        fontSize: 9, fontWeight: 700, letterSpacing: "0.08em", color: "var(--text-xmuted)",
        textTransform: "uppercase", marginBottom: 9, display: "flex", alignItems: "center", gap: 6,
      }}>
        <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
        {title}
        <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
      </div>
      {children}
    </div>
  );
}

// ── Inline source articles ────────────────────────

function InlineSourceArticles({ matchedTrend }: { matchedTrend: TrendData }) {
  const snippets = matchedTrend.article_snippets;
  const links = matchedTrend.source_links;
  if ((!snippets || snippets.length === 0) && (!links || links.length === 0)) return null;

  const count = Math.max(snippets?.length ?? 0, links?.length ?? 0);
  return (
    <Section title={`SOURCE ARTICLES (${count})`}>
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        {snippets?.map((snippet, i) => {
          const colonIdx = snippet.indexOf(":");
          const title = colonIdx > 0 && colonIdx < 120 ? snippet.substring(0, colonIdx).trim() : snippet.substring(0, 80);
          const linkItem = links?.[i];
          const linkUrl = typeof linkItem === "string" ? linkItem : linkItem?.url;
          const domain = linkUrl ? extractDomain(linkUrl) : null;
          return (
            <a
              key={i}
              href={linkUrl || "#"}
              target={linkUrl ? "_blank" : undefined}
              rel={linkUrl ? "noopener noreferrer" : undefined}
              style={{
                display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6,
                padding: "6px 9px", background: "var(--surface-raised)", borderRadius: "0 6px 6px 0",
                borderLeft: "2px solid var(--blue)", textDecoration: "none", transition: "background 150ms",
              }}
              onMouseEnter={e => { if (linkUrl) e.currentTarget.style.background = "var(--surface-hover)"; }}
              onMouseLeave={e => { e.currentTarget.style.background = "var(--surface-raised)"; }}
            >
              <span style={{ fontSize: 11, fontWeight: 600, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {title}
              </span>
              {domain && (
                <span style={{ display: "flex", alignItems: "center", gap: 3, fontSize: 10, color: "var(--blue)", flexShrink: 0 }}>
                  {domain} <ExternalLink size={9} />
                </span>
              )}
            </a>
          );
        })}
      </div>
    </Section>
  );
}
