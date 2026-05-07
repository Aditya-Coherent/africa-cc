import type { Metadata } from "next"
import Link from "next/link"
import {
  Rocket, CreditCard, KeyRound, Search, Bug, Lightbulb, ArrowRight,
} from "lucide-react"
import { LandingNav } from "@/components/marketing/landing-nav"
import { SiteFooter } from "@/components/ui/site-footer"
import {
  Accordion, AccordionContent, AccordionItem, AccordionTrigger,
} from "@/components/ui/accordion"
import { MAX_W, H_PAD, CONTACT_EMAIL } from "@/lib/marketing-data"
import { ScrollSmootherProvider } from "@/components/marketing/gsap/ScrollSmootherProvider"
import { ScrollReveal } from "@/components/marketing/gsap/ScrollReveal"

export const metadata: Metadata = {
  title: "Help Center — CoherentConnect",
  description: "Pick a topic and we'll get you to the right place — or just send us a message.",
}

const INQUIRIES = [
  {
    icon: <Rocket size={18} />,
    title: "Getting started",
    desc: "Set up your account, first steps, onboarding help.",
    href: "/contact?topic=getting-started",
  },
  {
    icon: <CreditCard size={18} />,
    title: "Billing & plans",
    desc: "Plans, pricing, invoices, and subscription changes.",
    href: "/contact?topic=billing",
  },
  {
    icon: <KeyRound size={18} />,
    title: "Account & access",
    desc: "Login issues, password reset, account settings.",
    href: "/contact?topic=account",
  },
  {
    icon: <Search size={18} />,
    title: "Data quality",
    desc: "Data questions, accuracy issues, missing information.",
    href: "/contact?topic=crawl-quality",
  },
  {
    icon: <Bug size={18} />,
    title: "Bug report",
    desc: "Something's not working. Let us know the details.",
    href: "/contact?topic=bug",
  },
  {
    icon: <Lightbulb size={18} />,
    title: "Feature request",
    desc: "Tell us what you'd like to see — we listen.",
    href: "/contact?topic=feature",
  },
]

const FAQS = [
  {
    q: "Is there a free trial?",
    a: "Yes. Every new account gets free credits to explore the platform. No credit card required — upgrade only when you're ready.",
  },
  {
    q: "How does pricing work?",
    a: "We offer simple, predictable monthly plans. You get a fixed allowance each month — no surprise per-use charges.",
  },
  {
    q: "Can I change plans anytime?",
    a: "Yes. Upgrade or downgrade from your account settings at any time. Changes take effect at the start of your next billing cycle.",
  },
  {
    q: "How do I export my leads and data?",
    a: "All your data can be exported as CSV or JSON from the dashboard whenever you need it. Your work belongs to you.",
  },
  {
    q: "Can I use SSO or must I use a password?",
    a: "Both. We support Google Sign-In and standard email/password login. You can switch between them anytime from Settings.",
  },
  {
    q: "Is my outreach email routed through CoherentConnect?",
    a: "No. Emails are sent directly from your mailbox using your credentials. We never intercept or relay your mail.",
  },
  {
    q: "How do I delete my account?",
    a: "Go to Settings → Account → Delete. Your data is permanently removed within 30 days. Contact support if you need help.",
  },
  {
    q: "Who should I contact for billing questions?",
    a: "Use the 'Billing & plans' option above to get in touch. We typically reply within one business day.",
  },
]

export default function HelpPage() {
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
          <span className="badge badge-amber" style={{ marginBottom: 24 }}>Help Center</span>
          <h1 className="font-display" style={{
            fontSize: "clamp(40px, 6vw, 72px)",
            lineHeight: 1.05, letterSpacing: "-0.025em",
            color: "var(--text)", margin: "0 0 20px",
          }}>
            We&apos;re here to <span className="gradient-text">help.</span>
          </h1>
          <p style={{
            fontSize: "clamp(15px, 1.4vw, 18px)", lineHeight: 1.6,
            color: "var(--text-secondary)",
            maxWidth: 640, margin: "0 auto",
          }}>
            Pick the topic that fits — we&apos;ll route you to the right place. Or skip ahead and check the FAQ below.
          </p>
        </div>
      </section>

      {/* ── Inquiry cards ──────────────────────────── */}
      <section style={{ padding: `clamp(40px, 5vh, 64px) 0 clamp(72px, 9vh, 112px)` }}>
        <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}` }}>
          <div style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))",
            gap: 16,
          }}>
            {INQUIRIES.map(item => (
              <Link
                key={item.title}
                href={item.href}
                className="card card-hover"
                style={{
                  display: "block",
                  padding: "24px 22px",
                  textDecoration: "none",
                  color: "inherit",
                }}
              >
                <div style={{
                  display: "inline-flex", alignItems: "center", justifyContent: "center",
                  width: 36, height: 36, borderRadius: 8,
                  background: "var(--accent-light)", color: "var(--accent)",
                  marginBottom: 14,
                }}>
                  {item.icon}
                </div>
                <h3 style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", margin: "0 0 6px", letterSpacing: "-0.01em" }}>
                  {item.title}
                </h3>
                <p style={{ fontSize: 13.5, lineHeight: 1.6, color: "var(--text-secondary)", margin: "0 0 14px" }}>
                  {item.desc}
                </p>
                <span style={{ fontSize: 12, fontWeight: 600, color: "var(--accent)", display: "inline-flex", alignItems: "center", gap: 4 }}>
                  Get help <ArrowRight size={12} />
                </span>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* ── FAQ ────────────────────────────────────── */}
      <section style={{
        padding: `clamp(72px, 10vh, 120px) 0`,
        background: "var(--surface-raised)",
        borderTop: "1px solid var(--border)",
      }}>
        <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}` }}>
          <div className="section-header" style={{ textAlign: "center", marginBottom: 48 }}>
            <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.12em", color: "var(--accent)", textTransform: "uppercase", marginBottom: 12 }}>
              FAQ
            </div>
            <h2 className="font-display" style={{ fontSize: "clamp(28px, 3vw, 40px)", color: "var(--text)", letterSpacing: "-0.015em", margin: 0 }}>
              Frequently asked questions
            </h2>
          </div>
          <div style={{ maxWidth: 760, margin: "0 auto" }}>
            <Accordion type="single" collapsible className="w-full">
              {FAQS.map((faq, i) => (
                <AccordionItem key={i} value={`item-${i}`}>
                  <AccordionTrigger style={{ fontSize: 15, fontWeight: 600, color: "var(--text)", textAlign: "left" }}>
                    {faq.q}
                  </AccordionTrigger>
                  <AccordionContent style={{ fontSize: 14, lineHeight: 1.7, color: "var(--text-secondary)" }}>
                    {faq.a}
                  </AccordionContent>
                </AccordionItem>
              ))}
            </Accordion>
          </div>
        </div>
      </section>

      {/* ── Still need help ────────────────────────── */}
      <section style={{
        padding: `clamp(56px, 8vh, 96px) 0`,
        borderTop: "1px solid var(--border)",
      }}>
        <div className="cta-copy" style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}`, textAlign: "center" }}>
          <h2 className="font-display" style={{
            fontSize: "clamp(24px, 2.6vw, 32px)", letterSpacing: "-0.015em",
            color: "var(--text)", margin: "0 0 12px",
          }}>
            Still need help?
          </h2>
          <p style={{ fontSize: 14, color: "var(--text-secondary)", margin: "0 0 24px" }}>
            Send us a note — we typically reply within one business day.
          </p>
          <Link
            href="/contact"
            className="landing-btn-primary"
            style={{
              display: "inline-flex", alignItems: "center", gap: 6,
              padding: "10px 20px", borderRadius: 8,
              background: "var(--text)", color: "var(--bg)",
              fontSize: 13, fontWeight: 600, letterSpacing: "0.02em",
              textDecoration: "none",
            }}
          >
            Contact us <ArrowRight size={14} />
          </Link>
        </div>
      </section>

      <SiteFooter />
    </div>
    </ScrollReveal>
    </ScrollSmootherProvider>
    </>
  )
}
