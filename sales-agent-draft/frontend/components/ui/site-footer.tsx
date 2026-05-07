"use client"
import Link from "next/link"
import { Linkedin, MapPin, Phone, Mail } from "lucide-react"
import { SUPPORT_EMAIL } from "@/lib/config"

const COMPANY_LINKS = [
  { label: "Contact Us",  href: "/contact" },
  { label: "About Us",    href: "/about"   },
  { label: "Help Center", href: "/help"    },
]

const LEGAL_LINKS = [
  { label: "Terms & Conditions", href: "/terms-and-conditions" },
  { label: "Privacy Policy",     href: "/privacy-policy"      },
  { label: "Disclaimer",         href: "/disclaimer"           },
  { label: "Return Policy",      href: "/return-policy"        },
]

const OFFICES = [
  {
    title: "SALES OFFICE (U.S.)",
    address: "533 Airport Blvd, Suite 400, Burlingame, CA 94010, United States",
    phone: "+1-252-477-1362",
  },
  {
    title: "SALES OFFICE (U.K.)",
    address: "Office 15811, 182–184 High Street North, East Ham, London E6 2JA, UK",
    phone: "+44-203-957-8553 / +44-203-949-5508",
  },
  {
    title: "APAC INTELLIGENCE CENTER (INDIA)",
    address: "401-402, Bremen Business Center, University Road, Aundh, Pune – 411007",
    phone: "8482850837",
  },
]

const H_PAD = "clamp(24px, 5vw, 120px)"
const MAX_W = "min(1800px, 100%)"

function NavLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      style={{
        fontSize: 13,
        color: "var(--text-muted)",
        textDecoration: "none",
        display: "block",
        marginBottom: 12,
        transition: "color 150ms",
      }}
      onMouseEnter={e => (e.currentTarget.style.color = "var(--text)")}
      onMouseLeave={e => (e.currentTarget.style.color = "var(--text-muted)")}
    >
      {children}
    </Link>
  )
}

function ColHeader({ children }: { children: React.ReactNode }) {
  return (
    <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text)", marginBottom: 18, letterSpacing: "0.01em" }}>
      {children}
    </div>
  )
}

export function SiteFooter() {
  return (
    <footer style={{ background: "var(--surface-raised)", borderTop: "1px solid var(--border)" }}>

      {/* ── Main grid ── */}
      <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `56px ${H_PAD} 40px` }}>
        <div style={{ display: "grid", gridTemplateColumns: "1.6fr 1fr 1.2fr", gap: "clamp(24px, 4vw, 64px)", alignItems: "start" }}>

          {/* Brand column */}
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
              <img
                src="/cc-logo.png"
                alt="CoherentConnect"
                width={32}
                height={32}
                style={{ borderRadius: 8, background: "var(--surface-hover)", padding: 4, objectFit: "contain" }}
              />
              <span className="font-display" style={{ fontSize: 17, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.01em" }}>
                CoherentConnect
              </span>
            </div>

            <p style={{ fontSize: 13, color: "var(--text-muted)", lineHeight: 1.65, marginBottom: 20, maxWidth: 320 }}>
              AI-powered B2B sales intelligence for the Indian market. A venture of Coherent Market Insights Pvt Ltd.
            </p>

            <a
              href="https://www.linkedin.com/company/coherent-market-insights"
              target="_blank"
              rel="noopener noreferrer"
              style={{
                display: "inline-flex", alignItems: "center", justifyContent: "center",
                width: 34, height: 34, borderRadius: 6,
                border: "1px solid var(--border)", color: "var(--text-muted)",
                transition: "border-color 150ms, color 150ms",
              }}
              onMouseEnter={e => { e.currentTarget.style.borderColor = "var(--accent)"; e.currentTarget.style.color = "var(--accent)"; }}
              onMouseLeave={e => { e.currentTarget.style.borderColor = "var(--border)"; e.currentTarget.style.color = "var(--text-muted)"; }}
            >
              <Linkedin size={15} />
            </a>

            <div style={{ borderTop: "1px solid var(--border)", marginTop: 24, paddingTop: 24 }}>
              <a href={`mailto:${SUPPORT_EMAIL}`} style={{ fontSize: 12, color: "var(--text-muted)", textDecoration: "none", display: "flex", alignItems: "center", gap: 5 }}>
                <Mail size={11} style={{ flexShrink: 0 }} /> {SUPPORT_EMAIL}
              </a>
            </div>
          </div>

          {/* Company */}
          <div>
            <ColHeader>Company</ColHeader>
            {COMPANY_LINKS.map(l => <NavLink key={l.label} href={l.href}>{l.label}</NavLink>)}
          </div>

          {/* Legal */}
          <div>
            <ColHeader>Legal</ColHeader>
            {LEGAL_LINKS.map(l => <NavLink key={l.label} href={l.href}>{l.label}</NavLink>)}
          </div>
        </div>
      </div>

      {/* ── Office cards ── */}
      <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD} 48px` }}>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 12 }}>
          {OFFICES.map(office => (
            <div
              key={office.title}
              style={{
                borderLeft: "2px solid var(--accent)",
                paddingLeft: 12,
                paddingTop: 10,
                paddingBottom: 10,
                paddingRight: 10,
                background: "var(--surface)",
                borderRadius: "0 6px 6px 0",
              }}
            >
              <div style={{ fontSize: 9, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.07em", marginBottom: 8 }}>
                {office.title}
              </div>
              <div style={{ display: "flex", gap: 6, marginBottom: 6, alignItems: "flex-start" }}>
                <MapPin size={10} style={{ color: "var(--text-muted)", flexShrink: 0, marginTop: 2 }} />
                <span style={{ fontSize: 11, color: "var(--text-secondary)", lineHeight: 1.5 }}>
                  {office.address}
                </span>
              </div>
              <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <Phone size={10} style={{ color: "var(--text-muted)", flexShrink: 0 }} />
                <span style={{ fontSize: 11, color: "var(--text-secondary)" }}>{office.phone}</span>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ── Copyright bar ── */}
      <div style={{ borderTop: "1px solid var(--border)" }}>
        <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `16px ${H_PAD}` }}>
          <p style={{ fontSize: 12, color: "var(--text-muted)", textAlign: "center" }}>
            © 2026 CoherentConnect — All rights reserved. A venture of Coherent Market Insights Pvt. Ltd.
          </p>
        </div>
      </div>

    </footer>
  )
}
