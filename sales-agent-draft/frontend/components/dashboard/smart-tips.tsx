"use client";

import { useEffect, useState } from "react";
import { XIcon, Lightbulb, ChevronRight } from "lucide-react";
import Link from "next/link";
import { storage } from "@/lib/storage";

interface Tip {
  title: string;
  body: string;
  cta?: { href: string; label: string };
}

const TIPS_EMAIL_NOT_CONNECTED: Tip[] = [
  {
    title: "Set up email sending",
    body: "Email is sent from the CoherentConnect desktop client. Generate a PAT token in Advanced Settings, then paste it into the desktop app.",
    cta: { href: "/settings?tab=advanced", label: "Open Advanced Settings →" },
  },
];

const TIPS_EMAIL_CONNECTED: Tip[] = [
  {
    title: "Run a scan first",
    body: "Hit Play to enrich your leads before sending — better data means better personalisation.",
    cta: { href: "/dashboard", label: "Go to dashboard →" },
  },
  {
    title: "Build a pipeline",
    body: "Chain a Research step with an Email step so outreach fires automatically after enrichment.",
    cta: { href: "/pipeline", label: "Open pipeline →" },
  },
  {
    title: "Check email previews",
    body: "Review drafted emails before they send — edit the subject or body right in the pipeline canvas.",
    cta: { href: "/pipeline", label: "Open pipeline →" },
  },
  {
    title: "Track opens & replies",
    body: "Email events (opened, replied, clicked) show up on each lead row in real time.",
    cta: { href: "/leads", label: "View leads →" },
  },
  {
    title: "Upload a lead list",
    body: "Drop a CSV of companies on the Leads page — CoherentConnect will enrich each one automatically.",
    cta: { href: "/leads", label: "Upload leads →" },
  },
  {
    title: "Use deep research",
    body: "Enable the Research node in your pipeline to get a full company brief before crafting the email.",
    cta: { href: "/pipeline", label: "Open pipeline →" },
  },
];

const LS_SEEN_KEY = "cc_smart_tips_seen_v2";
const LS_DISMISSED_KEY = "cc_smart_tips_dismissed_v2";
const LS_CURRENT_KEY = "cc_smart_tips_current_v2";

function getSeenSet(): Set<number> {
  try {
    const raw = storage.get(LS_SEEN_KEY);
    if (!raw) return new Set();
    return new Set(JSON.parse(raw) as number[]);
  } catch {
    return new Set();
  }
}

function saveSeenSet(seen: Set<number>) {
  storage.set(LS_SEEN_KEY, JSON.stringify([...seen]));
}

function pickNextIndex(pool: Tip[], seen: Set<number>): number {
  const unseen = pool.map((_, i) => i).filter(i => !seen.has(i));
  if (unseen.length > 0) {
    return unseen[Math.floor(Math.random() * unseen.length)];
  }
  // All seen — reset and pick fresh
  seen.clear();
  return Math.floor(Math.random() * pool.length);
}

export function SmartTips() {
  const [patConnected, setPatConnected] = useState<boolean | null>(null);
  const [tipIndex, setTipIndex] = useState<number | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    if (storage.get(LS_DISMISSED_KEY) === "1") {
      setDismissed(true);
      return;
    }

    fetch("/api/proxy/api/desktop/pat")
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        const connected = !!(data?.has_pat);
        setPatConnected(connected);

        const pool = connected ? TIPS_EMAIL_CONNECTED : TIPS_EMAIL_NOT_CONNECTED;
        const seen = getSeenSet();
        // Restore persisted index if it's still valid for this pool
        const persisted = storage.get(LS_CURRENT_KEY);
        let idx: number;
        if (persisted !== null) {
          const parsed = parseInt(persisted, 10);
          idx = !isNaN(parsed) && parsed < pool.length ? parsed : pickNextIndex(pool, seen);
        } else {
          idx = pickNextIndex(pool, seen);
        }
        seen.add(idx);
        saveSeenSet(seen);
        storage.set(LS_CURRENT_KEY, String(idx));
        setTipIndex(idx);
      })
      .catch(() => {
        // Backend unreachable — skip setup tip, show a general tip
        setPatConnected(true);
        const seen = getSeenSet();
        const idx = pickNextIndex(TIPS_EMAIL_CONNECTED, seen);
        seen.add(idx);
        saveSeenSet(seen);
        setTipIndex(idx);
      });
  }, []);

  function handleNext() {
    const pool = patConnected ? TIPS_EMAIL_CONNECTED : TIPS_EMAIL_NOT_CONNECTED;
    const seen = getSeenSet();
    const next = pickNextIndex(pool, seen);
    seen.add(next);
    saveSeenSet(seen);
    storage.set(LS_CURRENT_KEY, String(next));
    setTipIndex(next);
  }

  function handleDismiss() {
    setDismissed(true);
    storage.set(LS_DISMISSED_KEY, "1");
  }

  if (dismissed || tipIndex === null || patConnected === null) return null;

  const pool = patConnected ? TIPS_EMAIL_CONNECTED : TIPS_EMAIL_NOT_CONNECTED;
  const tip = pool[tipIndex];

  return (
    <div
      className="group/smart-tips"
      style={{
        position: "relative",
        display: "flex",
        flexDirection: "column",
        gap: 4,
        padding: "10px 12px 8px",
        borderRadius: 8,
        border: "1px solid var(--border)",
        background: "var(--surface-raised)",
        margin: "0 0 8px",
      }}
    >
      {/* Header row */}
      <div style={{ display: "flex", alignItems: "center", gap: 5, marginBottom: 1 }}>
        <Lightbulb size={10} style={{ color: "var(--accent)", flexShrink: 0 }} />
        <span style={{ fontSize: 9, fontFamily: "var(--font-mono)", color: "var(--accent)", letterSpacing: "0.08em", fontWeight: 300 }}>
          TIP
        </span>
      </div>

      <p style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", margin: 0 }}>
        {tip.title}
      </p>
      <span style={{ fontSize: 10, color: "var(--text-muted)", lineHeight: 1.5 }}>
        {tip.body}
      </span>

      {/* CTA + next */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginTop: 3 }}>
        {tip.cta ? (
          <Link
            href={tip.cta.href}
            style={{ fontSize: 11, color: "var(--accent)", textDecoration: "none", fontWeight: 500 }}
          >
            {tip.cta.label}
          </Link>
        ) : <span />}

        {pool.length > 1 && (
          <button
            onClick={handleNext}
            title="Next tip"
            style={{
              display: "inline-flex", alignItems: "center", gap: 2,
              background: "transparent", border: "none", cursor: "pointer",
              color: "var(--text-xmuted)", fontSize: 10, padding: 0,
            }}
          >
            next <ChevronRight size={10} />
          </button>
        )}
      </div>

      {/* Dismiss */}
      <button
        onClick={handleDismiss}
        style={{
          position: "absolute", top: 6, right: 6,
          width: 20, height: 20, borderRadius: "50%",
          border: "none", background: "transparent",
          cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center",
          color: "var(--text-muted)", transition: "opacity 150ms",
        }}
        className="opacity-0 group-hover/smart-tips:opacity-100"
        aria-label="Dismiss tips"
      >
        <XIcon style={{ width: 12, height: 12 }} />
      </button>
    </div>
  );
}
