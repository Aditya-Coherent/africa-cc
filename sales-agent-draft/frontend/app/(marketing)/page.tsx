"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Zap, CheckCircle2, Building2, Mail, XCircle, Play, Loader2 } from "lucide-react";
import { APP_NAME } from "@/lib/config";
import { listProfiles } from "@/lib/api";
import { OpenAppNavButton } from "@/components/ui/open-app-button";
import { HeroPipelineLive } from "@/components/marketing/hero/HeroPipelineLive";
import { MarketIntelMap } from "@/components/marketing/map/MarketIntelMap";
import { LogoIntroMask } from "@/components/marketing/LogoIntroMask";
import { ScrollSmootherProvider } from "@/components/marketing/gsap/ScrollSmootherProvider";
import { LandingNav } from "@/components/marketing/landing-nav";
import { SiteFooter } from "@/components/ui/site-footer";

const TICKER_ITEMS = [
  "Micro signals", "Company news", "Current geopolitical events",
];

// Component references — instantiated in StepCard render, not at module level
const HOW_IT_WORKS = [
  {
    num: "01",
    title: "Collect",
    subtitle: "Continuous signal coverage",
    description:
      "Ingests news, filings, and research feeds around the clock. Deduplicates, filters for relevance, and embeds for semantic search.",
    Visual: ScanVisual,
    tag: "Source Intel",
  },
  {
    num: "02",
    title: "Discover",
    subtitle: "Signal analysis",
    description:
      "Clusters stories into market-moving trends. Analyzes 5W1H impact, causal chains, and affected industries to pinpoint who's exposed.",
    Visual: AnalyseVisual,
    tag: "Trend Discovery",
  },
  {
    num: "03",
    title: "Generate",
    subtitle: "Leads + Emails",
    description:
      "Ranks companies by exposure, extracts decision-makers, and drafts role-specific personalized emails — ready to review.",
    Visual: DeliverVisual,
    tag: "Lead Generation",
  },
  {
    num: "04",
    title: "Email (desktop client)",
    subtitle: "Sent from your mailbox",
    description:
      "Hand off approved emails to the CoherentConnect desktop client — it sends from your own mailbox, throttled and on your schedule.",
    Visual: SendVisual,
    tag: "Send",
  },
];

const COMPARE_ROWS = [
  { aspect: "Time to full pipeline", manual: "3 to 5 hours (Mon–Fri only)", ours: "3 to 5 mins (24×7 for 365 days)" },
  { aspect: "Market developments tracked", manual: "5–10 / week", ours: "25–30 / day" },
  { aspect: "Live sources", manual: "5–10 sources", ours: "200+ live sources" },
  { aspect: "Monthly cost", manual: "₹30,000–40,000 / mo (sales rep salary)", ours: "₹5,000–10,000 / mo" },
  { aspect: "Companies identified", manual: "10–15 / day", ours: "800–1,000 / day" },
  { aspect: "Emails generated", manual: "Manual draft", ours: "AI-personalized" },
  { aspect: "Decision accuracy", manual: "Guesswork", ours: "Data-backed impact" },
];


/** Hero primary CTA — routes to dashboard if user has a profile, onboarding if signed in but no profile, login otherwise. */
function PlayButton() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);

  async function handlePlay() {
    setBusy(true);
    try {
      const result = await listProfiles();
      router.push(result.profiles.length > 0 ? "/dashboard" : "/onboarding?return=/");
    } catch {
      router.push("/login");
    } finally {
      setBusy(false);
    }
  }

  return (
    <button
      type="button"
      onClick={handlePlay}
      disabled={busy}
      style={{
        display: "flex", alignItems: "center", gap: 9, padding: "14px 32px",
        borderRadius: 10,
        background: "linear-gradient(135deg, var(--accent) 0%, color-mix(in srgb, var(--accent) 80%, #000) 100%)",
        color: "#fff",
        fontSize: 15, fontWeight: 700, border: "none", cursor: busy ? "wait" : "pointer",
        boxShadow: "0 2px 12px color-mix(in srgb, var(--accent) 40%, transparent)",
        transition: "opacity 150ms, box-shadow 150ms, transform 100ms",
        letterSpacing: "0.01em",
      }}
      onMouseEnter={e => { e.currentTarget.style.opacity = "0.92"; e.currentTarget.style.transform = "translateY(-1px)"; e.currentTarget.style.boxShadow = "0 6px 20px color-mix(in srgb, var(--accent) 50%, transparent)"; }}
      onMouseLeave={e => { e.currentTarget.style.opacity = "1"; e.currentTarget.style.transform = "translateY(0)"; e.currentTarget.style.boxShadow = "0 2px 12px color-mix(in srgb, var(--accent) 40%, transparent)"; }}
    >
      {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Play size={15} fill="currentColor" />}
      Get Started
    </button>
  );
}


export default function LandingPage() {
  return (
    <>
      {process.env.NEXT_PUBLIC_INTRO_DISABLED !== 'true' && <LogoIntroMask />}

      {/* ── Nav ──────────────────────────────────────────── */}
      <LandingNav enableAnchorScroll />

      <ScrollSmootherProvider>
        <div style={{ background: "var(--bg)", minHeight: "100vh", fontFamily: "var(--font-sans)" }}>

          {/* ── Hero ─────────────────────────────────────────── */}
          <section style={{
            background: "var(--bg)", position: "relative", overflow: "hidden",
            minHeight: "100vh",
            display: "flex", flexDirection: "column", justifyContent: "center",
            paddingTop: "clamp(40px, 6vh, 72px)",
            paddingBottom: "clamp(88px, 10vh, 120px)",
          }}>
            {/* Warm glow */}
            <div style={{ position: "absolute", top: -100, left: "40%", width: 700, height: 700, borderRadius: "50%", background: "radial-gradient(circle, var(--accent-tint) 0%, transparent 65%)", pointerEvents: "none" }} />
            <div style={{ position: "absolute", top: 60, right: "5%", width: 400, height: 400, borderRadius: "50%", background: "radial-gradient(circle, rgba(45,106,79,0.05) 0%, transparent 65%)", pointerEvents: "none" }} />

            <div className="hero-columns" style={{
              maxWidth: "min(2000px, 100%)", margin: "0 auto", width: "100%",
              padding: "0 clamp(24px, 5vw, 120px)",
              display: "flex", alignItems: "center", gap: 32,
            }}>

              {/* Left: headline */}
              <div style={{ flex: "0 0 44%", paddingBottom: 0 }}>
                <div style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "4px 10px", borderRadius: 999, border: "1px solid var(--accent-border)", background: "var(--accent-light)", marginBottom: 32 }}>
                  <span style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--accent)", display: "inline-block", animation: "pulse-dot 1.5s ease-in-out infinite" }} />
                  <span style={{ fontSize: 11, color: "var(--accent)", fontWeight: 600, letterSpacing: "0.08em" }}>SIGNAL INTELLIGENCE</span>
                </div>

                <h1 className="font-display" style={{
                  fontSize: "clamp(48px, 5.5vw, 72px)",
                  color: "var(--text)",
                  lineHeight: 1.05,
                  letterSpacing: "-0.03em",
                  marginBottom: 28
                }}>
                  Connect Buyers
                  <br />
                  <span style={{ color: "var(--accent)" }}>24x7 Autonomous Sales AI Agent</span>
                </h1>

                <p style={{ fontSize: 16, color: "var(--text-secondary)", lineHeight: 1.8, marginBottom: 40 }}>
                  We read thousands of market signals daily — regulatory shifts, capital flows, M&A activity — and surface the exact companies that need your solution right now, with verified contacts and personalised outreach ready to send.
                </p>

                <div style={{ display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" }}>
                  <PlayButton />
                  <a
                    href="https://calendly.com/aditya-jha-coherentmarketinsights/30min"
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{
                      display: "flex", alignItems: "center", gap: 7,
                      padding: "13px 26px", borderRadius: 10,
                      border: "1px solid var(--accent-border)",
                      color: "var(--accent)", fontSize: 14, fontWeight: 600,
                      textDecoration: "none",
                      background: "var(--accent-light)",
                      transition: "background 150ms, border-color 150ms",
                    }}
                    onMouseEnter={e => { e.currentTarget.style.background = "color-mix(in srgb, var(--accent) 15%, transparent)"; e.currentTarget.style.borderColor = "var(--accent)"; }}
                    onMouseLeave={e => { e.currentTarget.style.background = "var(--accent-light)"; e.currentTarget.style.borderColor = "var(--accent-border)"; }}
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
                    Book a demo
                  </a>
                </div>
              </div>

              {/* Right: live pipeline panel — shows the agent actually running */}
              <div style={{ flex: "1 1 46%", display: "flex", justifyContent: "center", alignItems: "center", minWidth: 0 }}>
                <HeroPipelineLive />
              </div>
            </div>

            <SectionWave fill="var(--surface-raised)" variant="a" />
          </section>

          {/* ── Ticker ───────────────────────────────────────── */}
          <div style={{ background: "var(--surface-raised)", padding: "12px 0 88px", overflow: "hidden", position: "relative" }}>
            <div style={{ display: "flex", gap: 0, animation: "ticker 60s linear infinite", width: "max-content" }}>
              {Array.from({ length: 16 }, (_, rep) => TICKER_ITEMS.map((item, j) => ({ item, k: rep * TICKER_ITEMS.length + j }))).flat().map(({ item, k }) => (
                <span key={k} style={{ display: "inline-flex", alignItems: "center", gap: 12, padding: "0 24px", fontSize: 11, color: "var(--text-muted)", fontWeight: 500, letterSpacing: "0.06em", whiteSpace: "nowrap" }}>
                  <span style={{ width: 4, height: 4, borderRadius: "50%", background: "var(--accent)", display: "inline-block", flexShrink: 0 }} />
                  {item.toUpperCase()}
                </span>
              ))}
            </div>
            <style>{`@keyframes ticker { from { transform: translateX(0); } to { transform: translateX(-50%); } }`}</style>
            <SectionWave fill="var(--bg)" variant="b" />
          </div>

          {/* ── India trends — live from latest run ──────────── */}
          <MarketIntelMap />

          {/* ── Problem + Comparison ─────────────────────────── */}
          <section id="compare" style={{ background: "var(--bg)", padding: "60px 0 100px", position: "relative" }}>
            <div style={{ maxWidth: "min(1800px, 100%)", margin: "0 auto", padding: "0 clamp(24px, 5vw, 120px)" }}>
              <div style={{ textAlign: "center", marginBottom: 60 }}>
                <div style={{ fontSize: 11, color: "var(--red)", letterSpacing: "0.12em", fontWeight: 800, marginBottom: 16, background: "linear-gradient(135deg, var(--red), #D62828)", backgroundClip: "text", WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent" }}>
                  THE PROBLEM
                </div>
                <h2 className="font-display" style={{ fontSize: "clamp(32px, 4vw, 52px)", color: "var(--text)", letterSpacing: "-0.03em", lineHeight: 1.1, marginBottom: 20 }}>
                  The manual pipeline<br />is costing you deals.
                </h2>
                <p style={{ fontSize: 16, color: "var(--text-secondary)", lineHeight: 1.8, maxWidth: 620, margin: "0 auto" }}>
                  Every day your team spends hours on research, timing is missed, and outreach goes ignored.
                  The problem isn&apos;t effort — it&apos;s the system.
                </p>
              </div>

              <div className="compare-table" style={{ background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 16, overflow: "hidden", boxShadow: "var(--shadow-lg)", borderCollapse: "collapse" }}>
                <div className="compare-row compare-header" style={{ display: "grid", gridTemplateColumns: "2fr 1px 1.5fr 1px 1.5fr", background: "linear-gradient(135deg, var(--surface-raised) 0%, rgba(255,255,255,0.02) 100%)", borderBottom: "2px solid var(--border)" }}>
                  {["", "Manual prospecting", APP_NAME].map((h, i) => (
                    <React.Fragment key={i}>
                      <div className={`compare-cell ${i === 0 ? "compare-cell-aspect" : i === 1 ? "compare-cell-manual" : "compare-cell-ours"}`} style={{ padding: "16px 24px", fontSize: 12, fontWeight: 800, letterSpacing: "0.1em", color: i === 2 ? "var(--term-accent)" : "var(--text-muted)", textAlign: "left" }}>
                        {h.toUpperCase()}
                      </div>
                      {i < 2 && <div className="compare-divider" style={{ background: "var(--border)" }} />}
                    </React.Fragment>
                  ))}
                </div>
                {COMPARE_ROWS.map(({ aspect, manual, ours }, i) => (
                  <div key={aspect} className="compare-row" style={{ display: "grid", gridTemplateColumns: "2fr 1px 1.5fr 1px 1.5fr", borderBottom: i < COMPARE_ROWS.length - 1 ? "1px solid var(--border)" : "none", background: i % 2 === 1 ? "rgba(255,255,255,0.01)" : "var(--surface)" }}>
                    <div className="compare-cell compare-cell-aspect" style={{ padding: "16px 24px", fontSize: 14, color: "var(--text)", fontWeight: 600 }}>{aspect}</div>
                    <div className="compare-divider" style={{ background: "var(--border)" }} />
                    <div className="compare-cell compare-cell-manual" style={{ padding: "16px 24px", display: "flex", alignItems: "center", gap: 8 }}>
                      <XCircle size={14} style={{ color: "var(--red)", flexShrink: 0 }} />
                      <span style={{ fontSize: 12, color: "var(--red)", fontWeight: 500 }}>{manual}</span>
                    </div>
                    <div className="compare-divider" style={{ background: "var(--border)" }} />
                    <div className="compare-cell compare-cell-ours" style={{ padding: "16px 24px", display: "flex", alignItems: "center", gap: 8 }}>
                      <CheckCircle2 size={16} style={{ color: "var(--green)", flexShrink: 0 }} />
                      <span style={{ fontSize: 12, color: "var(--green)", fontWeight: 600 }}>{ours}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
            <SectionWave fill="var(--surface-raised)" variant="b" />
          </section>

          {/* ── HOW IT WORKS ─────────────────────────────────── */}
          <section id="how" style={{ padding: "100px 0 140px", background: "var(--surface-raised)", position: "relative" }}>
            <div style={{ maxWidth: "min(1800px, 100%)", margin: "0 auto", padding: "0 clamp(24px, 5vw, 120px)" }}>
              <div style={{ textAlign: "center", marginBottom: 64 }}>
                <div style={{ fontSize: 10, color: "var(--text-xmuted)", letterSpacing: "0.12em", fontWeight: 700, marginBottom: 12 }}>HOW IT WORKS</div>
                <h2 className="font-display" style={{ fontSize: "clamp(28px, 3vw, 42px)", color: "var(--text)", letterSpacing: "-0.025em", lineHeight: 1.15 }}>
                  Four steps from raw news<br />to pipeline-ready leads
                </h2>
              </div>

              <div className="steps-grid" style={{ display: "grid", gridTemplateColumns: "1fr 40px 1fr 40px 1fr 40px 1fr", alignItems: "center", gap: 0 }}>
                {HOW_IT_WORKS.map((step, i) => (
                  <React.Fragment key={step.num}>
                    <StepCard num={step.num} title={step.title} subtitle={step.subtitle} description={step.description} tag={step.tag} Visual={step.Visual} />
                    {i < HOW_IT_WORKS.length - 1 && (
                      <div key={`arrow-${i}`} className="step-arrow" style={{ display: "flex", alignItems: "center", justifyContent: "center" }}>
                        <div style={{ position: "relative", width: 36, height: 2, background: "linear-gradient(90deg, var(--border), var(--accent-mid))", borderRadius: 2 }}>
                          <div className="travel-dot" />
                          <div style={{ position: "absolute", right: -5, top: "50%", transform: "translateY(-50%)", width: 0, height: 0, borderTop: "4px solid transparent", borderBottom: "4px solid transparent", borderLeft: "6px solid var(--accent-mid)" }} />
                        </div>
                      </div>
                    )}
                  </React.Fragment>
                ))}
              </div>
            </div>
          </section>

          {/* ── CTA ──────────────────────────────────────────── */}
          <section style={{ background: "var(--bg)", padding: "88px 0 140px", position: "relative" }}>
            <div className="cta-grid" style={{ maxWidth: "min(1800px, 100%)", margin: "0 auto", padding: "0 clamp(24px, 5vw, 120px)", display: "grid", gridTemplateColumns: "1fr auto", alignItems: "center", gap: 48 }}>

              {/* Left: copy */}
              <div>
                <div style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "4px 10px", borderRadius: 999, border: "1px solid var(--accent-border)", background: "var(--accent-tint)", marginBottom: 24 }}>
                  <span style={{ width: 5, height: 5, borderRadius: "50%", background: "var(--accent)", display: "inline-block", animation: "pulse-dot 1.5s ease-in-out infinite" }} />
                  <span style={{ fontSize: 10, color: "var(--accent)", fontWeight: 600, letterSpacing: "0.1em" }}>LIVE DEMO — NO SETUP</span>
                </div>

                <h2 className="font-display" style={{ fontSize: "clamp(36px, 4vw, 56px)", color: "var(--text)", letterSpacing: "-0.025em", lineHeight: 1.08, marginBottom: 20 }}>
                  Watch it work<br />
                  <span style={{ color: "var(--accent)" }}>8 pipeline stages -</span> 24*7
                </h2>

                <p style={{ fontSize: 14, color: "var(--text-secondary)", lineHeight: 1.75, maxWidth: 420, marginBottom: 36 }}>
                  Hit <span style={{ color: "var(--accent)", fontWeight: 600 }}>Run Pipeline</span> — the system ingests 1000+ articles, discovers market trends, identifies 800–1,000 companies, finds decision-makers, and generates 200+ personalized emails. All ready to send or export.
                </p>

                <div style={{ display: "flex", gap: 10 }}>
                  <Link href="/onboarding" className="landing-btn-primary"
                    style={{ display: "flex", alignItems: "center", gap: 8, padding: "12px 24px", borderRadius: 10, background: "var(--accent)", color: "var(--text-on-accent)", fontSize: 13, fontWeight: 700, textDecoration: "none" }}>
                    <Zap size={13} /> Open Dashboard
                  </Link>
                  <a
                    href="https://calendly.com/aditya-jha-coherentmarketinsights/30min"
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{
                      display: "flex", alignItems: "center", gap: 7,
                      padding: "12px 20px", borderRadius: 10,
                      border: "1px solid var(--accent-border)",
                      color: "var(--accent)", fontSize: 13, fontWeight: 600,
                      textDecoration: "none",
                      background: "var(--accent-light)",
                      transition: "background 150ms, border-color 150ms",
                    }}
                    onMouseEnter={e => { e.currentTarget.style.background = "color-mix(in srgb, var(--accent) 15%, transparent)"; e.currentTarget.style.borderColor = "var(--accent)"; }}
                    onMouseLeave={e => { e.currentTarget.style.background = "var(--accent-light)"; e.currentTarget.style.borderColor = "var(--accent-border)"; }}
                  >
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
                    Book a demo
                  </a>
                </div>
              </div>

              {/* Right: step preview */}
              <div className="cta-preview" style={{ flexShrink: 0 }}>
                <DemoStepPreview />
              </div>
            </div>
            <SectionWave fill="var(--bg-dark)" variant="d" />
          </section>

          {/* ── Footer ───────────────────────────────────────── */}
          <SiteFooter />

          <style>{`
            @media (max-width: 900px) {
              .landing-nav { padding: 12px 20px !important; }
              .landing-nav-text-link { display: none !important; }

              .compare-table .compare-row { grid-template-columns: 1fr !important; }
              .compare-table .compare-divider { display: none !important; }
              .compare-table .compare-cell { padding: 10px 16px !important; }
              .compare-table .compare-cell-aspect {
                background: var(--surface-raised);
                font-size: 11px !important;
                font-weight: 800 !important;
                letter-spacing: 0.08em !important;
                text-transform: uppercase;
                color: var(--text-muted) !important;
                padding-top: 14px !important;
              }
              .compare-table .compare-cell-manual,
              .compare-table .compare-cell-ours { padding-top: 6px !important; padding-bottom: 10px !important; }
              .compare-table .compare-cell-manual::before {
                content: "Manual"; font-size: 9px; font-weight: 700;
                letter-spacing: 0.1em; color: var(--text-xmuted);
                margin-right: 10px; min-width: 56px; text-transform: uppercase;
              }
              .compare-table .compare-cell-ours::before {
                content: "Ours"; font-size: 9px; font-weight: 700;
                letter-spacing: 0.1em; color: var(--text-xmuted);
                margin-right: 10px; min-width: 56px; text-transform: uppercase;
              }
              .compare-table .compare-row.compare-header { display: none !important; }

              .steps-grid { grid-template-columns: 1fr !important; gap: 16px !important; }
              .steps-grid .step-arrow { display: none !important; }

              .cta-grid { grid-template-columns: 1fr !important; gap: 28px !important; }
              .cta-preview { display: flex; justify-content: center; }

              .footer-utility {
                padding: 10px 20px !important;
                flex-wrap: wrap !important;
                height: auto !important;
                gap: 8px 14px;
              }
            }
            @media (max-width: 640px) {
              .landing-nav { padding: 10px 16px !important; }
              .footer-utility { justify-content: center !important; text-align: center; }
            }
          `}</style>
        </div>
      </ScrollSmootherProvider>
    </>
  );
}

// ── Section Wave ──────────────────────────────────────────────────────

const WAVE_PATHS = {
  a: "M0,80 C240,20 480,70 720,45 C960,20 1200,65 1440,30 L1440,80 L0,80 Z",
  b: "M0,55 C200,80 500,10 720,50 C940,85 1200,15 1440,45 L1440,80 L0,80 Z",
  c: "M0,40 C300,75 600,15 900,55 C1100,80 1300,20 1440,50 L1440,80 L0,80 Z",
  d: "M0,60 C360,10 600,70 900,30 C1100,5 1280,60 1440,25 L1440,80 L0,80 Z",
} as const;

function SectionWave({ fill, variant = "a", height = 80 }: {
  fill: string; variant?: keyof typeof WAVE_PATHS; height?: number;
}) {
  return (
    <div style={{ position: "absolute", bottom: 0, left: 0, right: 0, lineHeight: 0, pointerEvents: "none", zIndex: 2 }}>
      <svg viewBox={`0 0 1440 80`} xmlns="http://www.w3.org/2000/svg"
        preserveAspectRatio="none" style={{ display: "block", width: "100%", height }}>
        <path d={WAVE_PATHS[variant]} fill={fill} />
      </svg>
    </div>
  );
}

// ── Lead Results Mockup ────────────────────────────────────────────────

function LeadResultsMockup() {
  const leads = [
    { co: "Aroha Finserv", role: "Chief Compliance Officer", domain: "arohafinserv.com", score: 88, col: { bg: "var(--green-light)", text: "var(--green)" } },
    { co: "Kalpataru Systems", role: "Chief Technology Officer", domain: "kalpataru.tech", score: 84, col: { bg: "var(--accent-light)", text: "var(--accent)" } },
    { co: "Capita Finance", role: "VP Operations", domain: "capitafinance.in", score: 79, col: { bg: "var(--blue-light)", text: "var(--blue)" } },
  ];

  return (
    <div style={{
      width: "clamp(420px, 100%, 560px)",
      background: "var(--surface)",
      borderRadius: 18,
      boxShadow: "var(--shadow-lg), 0 0 0 1px var(--border)",
      overflow: "hidden",
    }}>
      {/* Header */}
      <div style={{ padding: "13px 20px", borderBottom: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "space-between", background: "var(--surface-raised)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ display: "flex", gap: 4 }}>
            {["#FF5F56", "#FFBD2E", "#27C93F"].map((c) => <div key={c} style={{ width: 9, height: 9, borderRadius: "50%", background: c, opacity: 0.9 }} />)}
          </div>
          <span style={{ fontSize: 12, color: "var(--text-muted)", fontWeight: 500 }}>Pipeline Results</span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <div style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--green)" }} />
          <span style={{ fontSize: 11, color: "var(--green)", fontWeight: 600 }}>Complete · 8 leads · 47s</span>
        </div>
      </div>

      {/* Lead rows */}
      {leads.map((l) => (
        <div key={l.co} style={{ padding: "14px 20px", borderBottom: "1px solid var(--border)", display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ width: 38, height: 38, borderRadius: 10, background: "var(--surface-raised)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
            <Building2 size={16} style={{ color: "var(--text-muted)" }} />
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text)" }}>{l.co}</div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{l.role} · {l.domain}</div>
          </div>
          <div style={{ background: l.col.bg, borderRadius: 8, padding: "6px 12px", textAlign: "center", flexShrink: 0 }}>
            <div style={{ fontSize: 18, fontFamily: "DM Serif Display, serif", color: l.col.text, lineHeight: 1, fontWeight: 600 }}>{l.score}</div>
          </div>
        </div>
      ))}

      {/* Email preview */}
      <div style={{ padding: "14px 20px", background: "var(--surface-raised)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 7, marginBottom: 10 }}>
          <Mail size={12} style={{ color: "var(--text-muted)" }} />
          <span style={{ fontSize: 10, color: "var(--text-muted)", fontWeight: 700, letterSpacing: "0.08em" }}>PERSONALISED OUTREACH READY</span>
        </div>
        <div style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.7, fontStyle: "italic", background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 10, padding: "11px 13px" }}>
          {'Hi Priya, the new RBI digital lending circular puts a 90-day implementation clock on NBFCs like Aroha…'}
        </div>
        <div style={{ marginTop: 10, display: "flex", gap: 6, flexWrap: "wrap" }}>
          <span style={{ fontSize: 10, padding: "3px 10px", borderRadius: 999, background: "var(--green-light)", color: "var(--green)", fontWeight: 600 }}>✓ Verified email</span>
          <span style={{ fontSize: 10, padding: "3px 10px", borderRadius: 999, background: "var(--accent-light)", color: "var(--accent)", fontWeight: 600 }}>82% confidence</span>
        </div>
      </div>
    </div>
  );
}

// ── Demo Step Preview ──────────────────────────────────────────────────

function DemoStepPreview() {
  const steps = [
    { label: "Scanning 200+ sources", done: true },
    { label: "Classifying events by severity", done: true },
    { label: "Causal council debating impact", done: true },
    { label: "Matching companies to signal", done: true },
    { label: "Generating outreach emails", done: false, active: true },
  ];
  return (
    <div style={{ width: 248, background: "var(--surface-raised)", border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
      <div style={{ padding: "9px 12px", borderBottom: "1px solid var(--border)", display: "flex", alignItems: "center", gap: 6 }}>
        <span style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--accent)", display: "inline-block", animation: "pulse-dot 1.5s ease-in-out infinite" }} />
        <span style={{ fontSize: 10, color: "var(--text-secondary)", fontWeight: 600 }}>Demo Run</span>
        <div style={{ marginLeft: "auto", fontSize: 10, color: "var(--accent)", fontWeight: 600 }}>73%</div>
      </div>
      <div style={{ height: 2, background: "var(--border)" }}>
        <div style={{ height: "100%", width: "73%", background: "linear-gradient(90deg, var(--accent), var(--accent-mid))", borderRadius: 1 }} />
      </div>
      <div style={{ padding: "10px 12px", display: "flex", flexDirection: "column", gap: 6 }}>
        {steps.map(({ label, done, active }) => (
          <div key={label} style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ width: 14, height: 14, borderRadius: "50%", background: done ? "var(--green-light)" : active ? "var(--accent-light)" : "var(--surface)", border: `1px solid ${done ? "var(--green)" : active ? "var(--accent)" : "var(--border)"}`, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
              {done && <div style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--green)" }} />}
              {active && <div style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--accent)", animation: "pulse-dot 1.5s ease-in-out infinite" }} />}
            </div>
            <span style={{ fontSize: 11, color: done ? "var(--green)" : active ? "var(--text)" : "var(--text-xmuted)" }}>{label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ── Step Card ─────────────────────────────────────────────────────────

function StepCard({ num, title, subtitle, description, Visual, tag }: {
  num: string; title: string; subtitle: string; description: string;
  Visual: React.ComponentType; tag: string;
}) {
  return (
    <div style={{ background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 16, overflow: "hidden", position: "relative", boxShadow: "var(--shadow-sm)" }}>
      <div className="font-display" style={{ position: "absolute", top: -8, right: 16, fontSize: 96, color: "var(--surface-raised)", lineHeight: 1, userSelect: "none", pointerEvents: "none", letterSpacing: "-0.04em" }}>
        {num}
      </div>
      <div style={{ height: 168, background: "var(--surface-raised)", display: "flex", alignItems: "center", justifyContent: "center", borderBottom: "1px solid var(--border)", position: "relative", zIndex: 1, overflow: "hidden" }}>
        <Visual />
      </div>
      <div style={{ padding: "20px 22px 24px", position: "relative", zIndex: 1 }}>
        <div style={{ display: "inline-block", fontSize: 10, color: "var(--accent)", background: "var(--accent-light)", padding: "2px 8px", borderRadius: 999, fontWeight: 600, letterSpacing: "0.04em", marginBottom: 10 }}>{tag}</div>
        <h3 className="font-display" style={{ fontSize: 22, color: "var(--text)", letterSpacing: "-0.02em", marginBottom: 4 }}>{title}</h3>
        <div style={{ fontSize: 12, color: "var(--accent)", fontWeight: 500, marginBottom: 10 }}>{subtitle}</div>
        <p style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.65 }}>{description}</p>
      </div>
    </div>
  );
}

// ── Step Visuals (clean, static with minimal motion) ──────────────────

function ScanVisual() {
  const sources = [
    { name: "rbi.org.in", w: 86, active: true },
    { name: "economictimes.com", w: 72, active: false },
    { name: "moneycontrol.com", w: 60, active: false },
    { name: "businessline.com", w: 48, active: false },
    { name: "ndtv.com/business", w: 36, active: false },
  ];
  return (
    <div style={{ padding: "14px 20px 10px", width: "100%", display: "flex", flexDirection: "column", gap: 8 }}>
      {sources.map((src) => (
        <div key={src.name} style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ width: 6, height: 6, borderRadius: "50%", flexShrink: 0, background: src.active ? "var(--green)" : "var(--accent)", ...(src.active ? { animation: "pulse-dot 1.5s ease-in-out infinite" } : { opacity: 0.5 }) }} />
          <div style={{ flex: 1, height: 6, background: "var(--border)", borderRadius: 3, overflow: "hidden" }}>
            <div style={{ height: "100%", width: `${src.w}%`, background: src.active ? "var(--green-light)" : "var(--accent-light)", borderRadius: 3, borderRight: `2px solid ${src.active ? "var(--green)" : "var(--accent)"}` }} />
          </div>
          <span style={{ fontSize: 9, color: "var(--text-xmuted)", whiteSpace: "nowrap", minWidth: 128, textAlign: "right" }}>{src.name}</span>
        </div>
      ))}
      <div style={{ marginTop: 2, display: "flex", alignItems: "center", gap: 5 }}>
        <span style={{ width: 5, height: 5, borderRadius: "50%", background: "var(--accent)", display: "inline-block", animation: "pulse-dot 1s ease-in-out infinite" }} />
        <span style={{ fontSize: 9, color: "var(--text-muted)" }}>Scanning 847 articles · 65 sources</span>
      </div>
    </div>
  );
}

function AnalyseVisual() {
  const agents = [
    { name: "Risk Analyst", color: "var(--red)", bg: "var(--red-light)", w: 78 },
    { name: "Market Expert", color: "var(--blue)", bg: "var(--blue-light)", w: 65 },
    { name: "Sales Advisor", color: "var(--green)", bg: "var(--green-light)", w: 82 },
    { name: "Moderator", color: "var(--accent)", bg: "var(--accent-light)", w: 58 },
  ];
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 7, padding: "14px 20px", width: "100%" }}>
      {agents.map(({ name, color, bg, w }) => (
        <div key={name} style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ padding: "3px 8px", borderRadius: 6, background: bg, flexShrink: 0, minWidth: 96 }}>
            <div style={{ fontSize: 9, fontWeight: 700, color, letterSpacing: "0.02em" }}>{name}</div>
          </div>
          <div style={{ flex: 1, height: 4, background: `${color}18`, borderRadius: 2, overflow: "hidden" }}>
            <div style={{ height: "100%", width: `${w}%`, background: color, borderRadius: 2, opacity: 0.75 }} />
          </div>
        </div>
      ))}
      <div style={{ fontSize: 9, color: "var(--text-xmuted)", marginTop: 2 }}>debating → consensus</div>
    </div>
  );
}

function DeliverVisual() {
  return (
    <div style={{ padding: "12px 16px", width: "100%" }}>
      <div style={{ background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 10, padding: "11px 13px", boxShadow: "var(--shadow-xs)" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text)" }}>Aroha Finserv</div>
            <div style={{ fontSize: 10, color: "var(--text-muted)" }}>NBFC · CCO · priya@arohafinserv.com</div>
          </div>
          <div style={{ background: "var(--green-light)", borderRadius: 6, padding: "3px 8px" }}>
            <span className="num" style={{ fontSize: 16, color: "var(--green)" }}>88</span>
          </div>
        </div>
        <div style={{ fontSize: 10, color: "var(--text-secondary)", padding: "7px 8px", background: "var(--surface-raised)", borderRadius: 6, fontStyle: "italic", lineHeight: 1.55 }}>
          {'Hi Priya, the new RBI digital lending circular puts a 90-day deadline on NBFCs like Aroha…'}
        </div>
        <div style={{ marginTop: 7, display: "flex", gap: 4 }}>
          <span className="badge badge-green" style={{ fontSize: 9 }}>✉ 82%</span>
          <span className="badge badge-amber" style={{ fontSize: 9 }}>Verified</span>
        </div>
      </div>
    </div>
  );
}

function SendVisual() {
  const rows = [
    { to: "priya@arohafinserv.com", t: "09:12", status: "sent" },
    { to: "raj@midcapsteel.in", t: "09:47", status: "sent" },
    { to: "nisha@velocitylogistics.co", t: "10:15", status: "queued" },
    { to: "arjun@hexanomics.io", t: "10:42", status: "queued" },
  ];
  return (
    <div style={{ padding: "12px 16px", width: "100%" }}>
      <div style={{ background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 10, padding: "10px 12px", boxShadow: "var(--shadow-xs)" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text)" }}>Send queue</div>
          <span className="badge badge-green" style={{ fontSize: 9 }}>Desktop client</span>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          {rows.map((r) => (
            <div key={r.to} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "5px 7px", background: "var(--surface-raised)", borderRadius: 6 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                <span style={{ width: 6, height: 6, borderRadius: "50%", background: r.status === "sent" ? "var(--green)" : "var(--accent-mid)", flexShrink: 0 }} />
                <span style={{ fontSize: 10, color: "var(--text-secondary)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.to}</span>
              </div>
              <span style={{ fontSize: 9, color: "var(--text-muted)", fontFamily: "var(--font-mono, monospace)", marginLeft: 8 }}>{r.t}</span>
            </div>
          ))}
        </div>
        <div style={{ marginTop: 7, fontSize: 9, color: "var(--text-muted)" }}>Throttled · sent from your mailbox</div>
      </div>
    </div>
  );
}

