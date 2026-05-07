import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"
import { CONFIDENCE_THRESHOLDS } from "./config"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/** Strip markdown syntax for plain text display (truncated cards, tooltips, etc.) */
export function stripMarkdown(text: string): string {
  if (!text) return text;
  return text
    .replace(/\*\*(.+?)\*\*/g, "$1")           // **bold** → bold
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")   // [text](url) → text
    .replace(/\n{2,}/g, " · ")                 // paragraph breaks → separator
    .replace(/\n/g, " ")                        // single newlines → space
    .trim();
}

/** Extract first sentence as a plain-text company bio (strips markdown, URLs, citations) */
export function companyBio(text: string, maxLen = 160): string {
  if (!text) return "";
  const clean = stripMarkdown(text)
    .replace(/\([^)]{0,200}https?:\/\/[^)]+\)/g, "")  // remove (citation urls)
    .replace(/\s{2,}/g, " ")
    .trim();
  // Take first paragraph (stripMarkdown joins paragraphs with " · ")
  const firstPara = clean.split(" · ")[0].trim();
  // First sentence: require 4-char word before period so abbreviations like "Dr." "Mr." "Ltd." are skipped
  const m = firstPara.match(/^(.+?\b\w{4,}[.!?])(?:\s+[A-Z]|\s*$)/);
  const sentence = m ? m[1] : firstPara;
  if (sentence.length <= maxLen) return sentence;
  return sentence.slice(0, maxLen).replace(/\s+\S*$/, "") + "…";
}

/** Check if two strings share >60% of their content (dedup check) */
export function isSimilarText(a: string, b: string): boolean {
  if (!a || !b) return false;
  const shorter = a.length < b.length ? a : b;
  const longer  = a.length < b.length ? b : a;
  return longer.includes(shorter.slice(0, Math.min(80, shorter.length)));
}

/** Detect scraped page titles / list titles that aren't real company names or market signals */
export function isGarbageTitle(title: string): boolean {
  if (!title) return false;
  return (
    // Stock data pages
    /stock price|news[,\s]+quote|\.\w{2,4}\)|bse:\s*\d|nse:\s*\w|share price/i.test(title) ||
    // Numbered list titles: "11 Top Banking Software Companies..."
    /^\d+\s+(top|best|leading|banking|software|service|healthcare)/i.test(title) ||
    // Directory-style suffixes: "· March 2026", "in United States"
    /·\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)/i.test(title) ||
    // "N Providers Powering ...", "N Software Companies in ..."
    /\bproviders?\s+powering\b|\bsoftware\s+companies?\b|\bservice\s+providers?\b/i.test(title) ||
    // Starts with digit
    /^\d/.test(title.trimStart())
  );
}

/** Strip surrounding brackets from industry-level lead names like "[Fintech]" → "Fintech" */
export function displayCompanyName(name: string): string {
  if (!name) return name;
  return name.replace(/^\[(.+)\]$/, "$1");
}

// ── Shared lead/company UI helpers ────────────────────

/** Round confidence 0–1 to an integer percentage for display */
export function formatConfidencePercent(confidence: number): number {
  return Math.round(confidence * 100);
}

/** Map confidence 0-1 to text color + background color + label */
export function confidenceColor(c: number): { text: string; bg: string; label: string } {
  if (c >= CONFIDENCE_THRESHOLDS.high)   return { text: "var(--green)",     bg: "var(--green-light)",    label: "High"   };
  if (c >= CONFIDENCE_THRESHOLDS.medium) return { text: "var(--accent)",    bg: "var(--amber-light)",    label: "Medium" };
  return                                        { text: "var(--text-muted)", bg: "var(--surface-raised)", label: "Low"    };
}

/** Format raw snake_case industry string to Title Case */
export function formatIndustry(raw: string): string {
  return raw.replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
}

/** Pipeline mode metadata (label + accent color + background).
 *  Display labels are the single source of truth — consumers (history dropdowns,
 *  badges, cards) should read `MODE_META[mode].label` instead of hardcoding. */
export const MODE_META: Record<string, { label: string; color: string; bg: string }> = {
  industry_first: { label: "Industry First", color: "var(--green)", bg: "var(--green-light)" },
  company_first:  { label: "Customer First", color: "var(--blue)",   bg: "var(--blue-light)"   },
  product_first:  { label: "Product First",  color: "var(--purple)", bg: "var(--purple-light)" },
};


/** Lead type to accent color + background + badge class mapping */
export const TYPE_COLORS: Record<string, { badge: string; accent: string; bg: string }> = {
  pain:         { badge: "badge-red",   accent: "var(--red)",   bg: "var(--red-light)"   },
  opportunity:  { badge: "badge-green", accent: "var(--green)", bg: "var(--green-light)" },
  risk:         { badge: "badge-amber", accent: "var(--amber)", bg: "var(--amber-light)" },
  intelligence: { badge: "badge-blue",  accent: "var(--blue)",  bg: "var(--blue-light)"  },
};

// ── Text cleanup helpers ─────────────────────────

import type { LeadRecord } from "./types";

/** Clean up trigger_event: remove if it's just the trend_title repeated/truncated */
export function cleanTriggerEvent(lead: LeadRecord): string | null {
  if (!lead.trigger_event) return null;
  const trigger = lead.trigger_event.trim();
  const title = lead.trend_title.trim();
  if (trigger === title) return null;
  if (trigger.startsWith(title + " — " + title.substring(0, 20))) return null;
  if (trigger.startsWith(title + " —")) return null;
  return trigger;
}

/** Clean up opening_line: fix common template issues */
export function cleanOpeningLine(line: string): string {
  if (!line) return "";
  let cleaned = line;
  cleaned = cleaned.replace(/ for Your /g, " for your ");
  cleaned = cleaned.replace(/\.\./g, ".");
  cleaned = cleaned.replace(/^"?The recent (.+?) creates/, (match, title) => {
    const capitalized = title.charAt(0).toUpperCase() + title.slice(1);
    return match.replace(title, capitalized);
  });
  return cleaned;
}

// ── Friendly label helpers (no jargon) ───────────

/** Convert hop number to customer-friendly label */
export function hopLabel(hop: number | undefined | null): string {
  if (hop === 1) return "Direct";
  if (hop === 2) return "Related";
  if (hop && hop >= 3) return "Extended";
  return "Direct";
}


/** Convert severity to customer-friendly impact label */
export function impactLabel(severity: string): string {
  const map: Record<string, string> = { high: "High Impact", medium: "Medium Impact", low: "Low Impact", negligible: "Minor" };
  return map[severity?.toLowerCase()] ?? severity;
}

/** Convert raw lead_type to customer-friendly label */
export function leadTypeLabel(type: string): string {
  const map: Record<string, string> = { pain: "Pain Point", opportunity: "Opportunity", risk: "Risk", intelligence: "Insight" };
  return map[type?.toLowerCase()] ?? type;
}

/** Convert raw event_type to customer-friendly label */
export function eventTypeLabel(eventType: string): string {
  if (!eventType) return "";
  const map: Record<string, string> = {
    regulatory_milestone: "Regulation Change",
    product_launch: "Product Launch",
    company_acquisition: "Acquisition",
    funding_round: "Funding Round",
    partnership_announcement: "New Partnership",
    leadership_change: "Leadership Change",
    market_expansion: "Market Expansion",
    earnings_report: "Earnings Report",
    layoffs_restructuring: "Restructuring",
    ipo_filing: "IPO Filing",
  };
  return map[eventType] ?? eventType.replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
}

/** Format city + state into a location string */
export function formatLocation(city?: string, state?: string): string {
  return [city, state].filter(Boolean).join(", ");
}

// ── URL / display helpers ────────────────────────

/** Extract hostname from URL for display, e.g. "livemint.com" */
export function extractDomain(url: string): string {
  try { return new URL(url).hostname.replace(/^www\./, ""); }
  catch { return url.substring(0, 40); }
}

/** Parse a snippet "Title: body..." into parts */
export function parseSnippet(snippet: string): { title: string; body: string } {
  const colonIdx = snippet.indexOf(":");
  if (colonIdx > 0 && colonIdx < 120)
    return { title: snippet.substring(0, colonIdx).trim(), body: snippet.substring(colonIdx + 1).trim() };
  return { title: snippet.substring(0, 100), body: "" };
}

// ── Date formatting ──────────────────────────────

type DateStyle = "short" | "medium" | "long";

const DATE_FORMATS: Record<DateStyle, Intl.DateTimeFormatOptions> = {
  short:  { month: "short", day: "numeric" },
  medium: { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" },
  long:   { month: "short", day: "numeric", year: "numeric" },
};

/** Locale-aware date formatting — uses browser locale instead of hardcoded "en-IN" */
export function formatDate(dateStr: string | null | undefined, style: DateStyle = "short"): string {
  if (!dateStr) return "";
  try {
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return "";
    return d.toLocaleDateString(undefined, DATE_FORMATS[style]);
  } catch {
    return "";
  }
}
