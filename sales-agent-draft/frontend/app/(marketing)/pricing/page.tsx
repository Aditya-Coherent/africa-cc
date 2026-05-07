import type { Metadata } from "next"
import { headers } from "next/headers"
import { PricingSection } from "@/components/marketing/pricing-section"
import { FaqsSection } from "@/components/marketing/faqs-section"
import type { PlanInfo } from "@/lib/types"
import { BACKEND_URL } from "@/lib/config"
import { currencyFromHeaders } from "@/lib/region"
import { currencyFromIp } from "@/lib/geo.server"
import { PricingShell } from "./PricingClient"

export const metadata: Metadata = {
  title: "Pricing — CoherentConnect",
  description: "Simple pricing for AI-powered B2B pipeline generation. Start free, scale as you grow.",
}

async function getPlans(): Promise<PlanInfo[]> {
  const base = BACKEND_URL
  try {
    const res = await fetch(`${base}/api/v1/billing/plans`, { cache: "no-store" })
    if (!res.ok) return []
    return res.json()
  } catch {
    return []
  }
}

export default async function PricingPage({ searchParams }: { searchParams: Promise<Record<string, string>> }) {
  const [plans, h, sp] = await Promise.all([getPlans(), headers(), searchParams])

  // Detect currency: cookie override → platform geo header → IP geolocation → fallback USD.
  // currencyFromHeaders handles the first two tiers. If it returns USD, try IP-based lookup
  // (geoip-lite — offline MaxMind DB, no external API call).
  // Caddy forwards the real client IP as X-Real-IP.
  let currency = currencyFromHeaders(h)
  if (currency === "USD") {
    const ip = h.get("x-real-ip") ?? h.get("x-forwarded-for")?.split(",")[0]?.trim() ?? null
    currency = currencyFromIp(ip)
  }
  const needsUpgrade = sp.upgrade === "1"

  return (
    <PricingShell>
      {/* ── Upgrade nudge banner — shown when redirected from dashboard ── */}
      {needsUpgrade && (
        <div style={{
          background: "var(--accent)", color: "#fff",
          padding: "12px 24px", textAlign: "center",
          fontSize: 14, fontWeight: 500,
        }}>
          Choose a plan to access your dashboard and start generating leads.
        </div>
      )}

      {/* ── Hero ── */}
      <section className="section-header" style={{
        maxWidth: "min(1800px, 100%)", margin: "0 auto",
        padding: "clamp(72px,10vh,120px) clamp(24px,5vw,120px) 0",
        textAlign: "center",
      }}>
        <span className="badge badge-amber" style={{ marginBottom: 20 }}>Pricing</span>
        <h1 className="font-display" style={{
          margin: "0 0 16px",
          fontSize: "clamp(36px, 5vw, 64px)",
          lineHeight: 1.05, letterSpacing: "-0.03em",
          color: "var(--text)",
        }}>
          Simple, transparent<br />
          <span className="gradient-text">pricing.</span>
        </h1>
        <p style={{ fontSize: 16, color: "var(--text-secondary)", lineHeight: 1.7, maxWidth: 480, margin: "0 auto" }}>
          Whether you&apos;re just starting out or growing fast — no hidden costs, no per-call surprises.
        </p>
      </section>

      {/* ── Pricing cards ── */}
      <div className="reveal-up" style={{ maxWidth: "min(1800px, 100%)", margin: "0 auto", padding: "48px clamp(24px, 5vw, 120px)" }}>
        <PricingSection plans={plans} currency={currency} />
      </div>

      {/* ── FAQ ── */}
      <section id="faq" style={{
        maxWidth: "min(1800px, 100%)", margin: "0 auto",
        padding: "clamp(40px,6vh,80px) clamp(24px,5vw,120px) 72px",
        borderTop: "1px solid var(--border)",
      }}>
        <div className="section-header" style={{ textAlign: "center", marginBottom: 40 }}>
          <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.12em", color: "var(--accent)", textTransform: "uppercase", marginBottom: 12 }}>FAQ</div>
          <h2 className="font-display" style={{ fontSize: "clamp(24px,3vw,36px)", color: "var(--text)", letterSpacing: "-0.015em", margin: 0 }}>
            Common questions
          </h2>
        </div>
        <FaqsSection />
      </section>
    </PricingShell>
  )
}
