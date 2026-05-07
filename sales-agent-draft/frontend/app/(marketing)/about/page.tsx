import type { Metadata } from "next"
import { LandingNav } from "@/components/marketing/landing-nav"
import { SiteFooter } from "@/components/ui/site-footer"
import { OpenAppNavButton } from "@/components/ui/open-app-button"
import { MAX_W, H_PAD } from "@/lib/marketing-data"
import { Search, BookOpen, Gauge, ShieldCheck, Coins, Workflow, UserRoundCheck } from "lucide-react"
import { ScrollSmootherProvider } from "@/components/marketing/gsap/ScrollSmootherProvider"
import { ScrollReveal } from "@/components/marketing/gsap/ScrollReveal"

export const metadata: Metadata = {
  title: "About — CoherentConnect",
  description: "Sales intelligence, made coherent. The mission and principles behind CoherentConnect.",
}

const WHAT_WE_DO = [
  {
    icon: <Search size={18} />,
    title: "Smart web intelligence",
    body: "Comprehensive data collection from multiple sources. Not a generic search — we surface signals other tools miss.",
  },
  {
    icon: <BookOpen size={18} />,
    title: "Deep company research",
    body: "Structured intelligence from fragmented data: who they are, what they're building, what's new this quarter, who to contact.",
  },
  {
    icon: <Workflow size={18} />,
    title: "Transparent pipeline",
    body: "See how every lead was ranked. Sources are visible, reasoning is auditable. No black-box scores.",
  },
]

const PRINCIPLES = [
  {
    icon: <ShieldCheck size={16} />,
    title: "Verifiable data",
    body: "Every insight is traceable. We show sources or we don't ship it.",
  },
  {
    icon: <Coins size={16} />,
    title: "Predictable pricing",
    body: "No surprise per-call charges. You pay a flat monthly quota — that's it.",
  },
  {
    icon: <Gauge size={16} />,
    title: "Built for operators",
    body: "Made by people who actually run outbound. Speed and usability matter.",
  },
  {
    icon: <UserRoundCheck size={16} />,
    title: "Human-driven",
    body: "Tools assist. Humans decide. No automated actions without your approval.",
  },
]

export default function AboutPage() {
  return (
    <>
    <LandingNav />
    <ScrollSmootherProvider>
    <ScrollReveal>
    <div style={{ background: "var(--bg)", minHeight: "100vh", fontFamily: "var(--font-sans)" }}>

      {/* ── Hero ───────────────────────────────────── */}
      <section style={{
        position: "relative", overflow: "hidden",
        padding: `clamp(72px, 10vh, 140px) 0 clamp(48px, 6vh, 88px)`,
      }}>
        <div aria-hidden style={{
          position: "absolute", inset: 0, pointerEvents: "none",
          background: "radial-gradient(ellipse 60% 40% at 50% 20%, var(--accent-glow) 0%, transparent 70%)",
        }} />
        <div style={{
          position: "relative",
          maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}`,
          textAlign: "center",
        }}>
          <span className="badge badge-amber" style={{ marginBottom: 24 }}>About</span>
          <h1 className="font-display" style={{
            fontSize: "clamp(40px, 6vw, 72px)",
            lineHeight: 1.05, letterSpacing: "-0.025em",
            color: "var(--text)", margin: "0 0 20px",
          }}>
            Sales intelligence,{" "}
            <span className="gradient-text">made coherent.</span>
          </h1>
          <p style={{
            fontSize: "clamp(15px, 1.4vw, 18px)", lineHeight: 1.6,
            color: "var(--text-secondary)",
            maxWidth: 720, margin: "0 auto",
          }}>
            We build the sales-intelligence layer for teams that prefer evidence over opinion —
            verifiable signals, transparent costs, and pipelines you can read end-to-end.
          </p>
        </div>
      </section>

      {/* ── Mission ─────────────────────────────────── */}
      <section style={{ padding: `clamp(56px, 8vh, 96px) 0`, borderTop: "1px solid var(--border)" }}>
        <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}` }}>
          <div className="section-header" style={{ maxWidth: 760, margin: "0 auto" }}>
            <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.12em", color: "var(--accent)", textTransform: "uppercase", marginBottom: 14 }}>
              Mission
            </div>
            <h2 className="font-display" style={{
              fontSize: "clamp(28px, 3vw, 40px)",
              color: "var(--text)", lineHeight: 1.2, letterSpacing: "-0.015em",
              margin: "0 0 24px",
            }}>
              Make every signal traceable.
            </h2>
            <p style={{ fontSize: 16, lineHeight: 1.75, color: "var(--text-secondary)", margin: "0 0 16px" }}>
              Sales tools have always asked you to trust the score. We don&apos;t. CoherentConnect surfaces the
              same trends, leads, and emails as the rest — and shows you exactly where each piece came from,
              what it cost to compute, and how confident the model was.
            </p>
            <p style={{ fontSize: 16, lineHeight: 1.75, color: "var(--text-secondary)", margin: 0 }}>
              The goal is simple: a sales pipeline you can audit on a Friday afternoon and explain to your CFO
              on Monday morning. No black boxes, no per-call billing surprises, no &quot;the model said so&quot;.
            </p>
          </div>
        </div>
      </section>

      {/* ── What we do ──────────────────────────────── */}
      <section style={{ padding: `clamp(56px, 8vh, 96px) 0`, background: "var(--surface-raised)", borderTop: "1px solid var(--border)" }}>
        <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}` }}>
          <div className="section-header" style={{ textAlign: "center", marginBottom: 48 }}>
            <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.12em", color: "var(--accent)", textTransform: "uppercase", marginBottom: 12 }}>
              What we do
            </div>
            <h2 className="font-display" style={{ fontSize: "clamp(28px, 3vw, 40px)", color: "var(--text)", letterSpacing: "-0.015em", margin: 0 }}>
              Three engines, one pipeline.
            </h2>
          </div>
          <div style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
            gap: 20,
          }}>
            {WHAT_WE_DO.map(card => (
              <div key={card.title} className="card" style={{ padding: "28px 24px" }}>
                <div style={{
                  display: "inline-flex", alignItems: "center", justifyContent: "center",
                  width: 36, height: 36, borderRadius: 8,
                  background: "var(--accent-light)", color: "var(--accent)",
                  marginBottom: 16,
                }}>
                  {card.icon}
                </div>
                <h3 style={{ fontSize: 16, fontWeight: 700, color: "var(--text)", margin: "0 0 8px", letterSpacing: "-0.01em" }}>
                  {card.title}
                </h3>
                <p style={{ fontSize: 14, lineHeight: 1.65, color: "var(--text-secondary)", margin: 0 }}>
                  {card.body}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── Principles ──────────────────────────────── */}
      <section style={{ padding: `clamp(56px, 8vh, 96px) 0`, borderTop: "1px solid var(--border)" }}>
        <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}` }}>
          <div className="section-header" style={{ textAlign: "center", marginBottom: 48 }}>
            <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.12em", color: "var(--accent)", textTransform: "uppercase", marginBottom: 12 }}>
              Principles
            </div>
            <h2 className="font-display" style={{ fontSize: "clamp(28px, 3vw, 40px)", color: "var(--text)", letterSpacing: "-0.015em", margin: 0 }}>
              How we build.
            </h2>
          </div>
          <div style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
            gap: 16,
          }}>
            {PRINCIPLES.map(p => (
              <div key={p.title} className="card" style={{ padding: "22px 20px" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10, color: "var(--accent)" }}>
                  {p.icon}
                  <span style={{ fontSize: 14, fontWeight: 700, color: "var(--text)" }}>{p.title}</span>
                </div>
                <p style={{ fontSize: 13.5, lineHeight: 1.65, color: "var(--text-secondary)", margin: 0 }}>
                  {p.body}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── CTA ─────────────────────────────────────── */}
      <section style={{
        padding: `clamp(64px, 9vh, 112px) 0`,
        background: "var(--surface-raised)",
        borderTop: "1px solid var(--border)",
      }}>
        <div className="cta-copy" style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}`, textAlign: "center" }}>
          <h2 className="font-display" style={{
            fontSize: "clamp(28px, 3.4vw, 44px)", letterSpacing: "-0.02em",
            color: "var(--text)", margin: "0 0 16px",
          }}>
            Ready to try it?
          </h2>
          <p style={{ fontSize: 15, color: "var(--text-secondary)", margin: "0 0 28px", maxWidth: 560, marginLeft: "auto", marginRight: "auto" }}>
            Spin up a pipeline in minutes. No credit card. Quota-based pricing — pay only for what you actually use.
          </p>
          <div style={{ display: "inline-flex" }}>
            <OpenAppNavButton />
          </div>
        </div>
      </section>

      <SiteFooter />
    </div>
    </ScrollReveal>
    </ScrollSmootherProvider>
    </>
  )
}
