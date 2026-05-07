import type { ReactNode } from "react"
import Link from "next/link"
import { LandingNav } from "@/components/marketing/landing-nav"
import { SiteFooter } from "@/components/ui/site-footer"
import { OpenAppNavButton } from "@/components/ui/open-app-button"
import { ScrollSmootherProvider } from "@/components/marketing/gsap/ScrollSmootherProvider"
import { SmoothHashLinks } from "@/components/marketing/gsap/SmoothHashLinks"
import { StickyScrollPin } from "@/components/marketing/gsap/StickyScrollPin"
import { ScrollReveal } from "@/components/marketing/gsap/ScrollReveal"

export interface TocItem {
  id: string
  num: string
  title: string
}

interface LegalDocPageProps {
  title: string
  intro: ReactNode
  toc: TocItem[]
  sidebarNote?: ReactNode
  children: ReactNode
}

export function LegalDocPage({ title, intro, toc, sidebarNote, children }: LegalDocPageProps) {
  return (
    <ScrollSmootherProvider>
    <SmoothHashLinks />
    <ScrollReveal targets={[{ selector: ".legal-section", y: 24, start: "top 88%" }]}>
    <div style={{ background: "var(--bg)", minHeight: "100vh", fontFamily: "var(--font-sans)" }}>

      <style>{`
        .toc-link { transition: background 120ms, color 120ms; }
        .toc-link:hover { background: var(--surface-raised) !important; color: var(--text) !important; }
        .legal-toc-mobile { display: none; }
        @media (max-width: 768px) {
          .legal-grid { grid-template-columns: 1fr !important; gap: 0 !important; padding-left: clamp(16px, 4vw, 24px) !important; padding-right: clamp(16px, 4vw, 24px) !important; padding-bottom: 80px !important; }
          .legal-doc-hero { padding-left: clamp(16px, 4vw, 24px) !important; padding-right: clamp(16px, 4vw, 24px) !important; padding-top: clamp(36px, 8vw, 52px) !important; padding-bottom: clamp(28px, 5vw, 40px) !important; }
          .legal-sidebar { display: none !important; }
          .legal-toc-mobile { display: block !important; margin-bottom: 32px; }
          .legal-toc-mobile summary {
            cursor: pointer; list-style: none; display: flex; align-items: center;
            justify-content: space-between; padding: 12px 14px;
            border-radius: 8px; border: 1px solid var(--border);
            background: var(--surface); font-size: 12px; font-weight: 700;
            letter-spacing: 0.06em; color: var(--text-muted); text-transform: uppercase;
            user-select: none;
          }
          .legal-toc-mobile summary::-webkit-details-marker { display: none; }
          .legal-toc-mobile summary::after { content: "▾"; font-size: 14px; color: var(--accent); }
          .legal-toc-mobile[open] summary::after { content: "▴"; }
          .legal-toc-mobile ol {
            margin: 6px 0 0; padding: 0; list-style: none;
            border: 1px solid var(--border); border-radius: 8px;
            background: var(--surface); overflow: hidden;
          }
          .legal-toc-mobile ol li a {
            display: flex; align-items: baseline; gap: 7px;
            padding: 9px 14px; font-size: 13px; color: var(--text-secondary);
            text-decoration: none; border-bottom: 1px solid var(--border);
          }
          .legal-toc-mobile ol li:last-child a { border-bottom: none; }
        }
      `}</style>

      <LandingNav />

      <div className="legal-doc-hero" style={{
        borderBottom: "1px solid var(--border)",
        padding: "52px clamp(24px, 5vw, 120px) 40px",
      }}>
        <div style={{ maxWidth: "min(1800px, 100%)", margin: "0 auto" }}>
          <p style={{
            margin: "0 0 10px",
            fontSize: 11, fontWeight: 700, letterSpacing: "0.12em",
            color: "var(--accent)", textTransform: "uppercase",
          }}>Legal</p>
          <h1 className="font-display" style={{
            margin: "0 0 14px",
            fontSize: "clamp(30px, 4vw, 46px)",
            color: "var(--text)", lineHeight: 1.1, letterSpacing: "-0.02em",
          }}>
            {title}
          </h1>
          <div style={{
            margin: 0,
            fontSize: 14, color: "var(--text-secondary)",
            maxWidth: 900, lineHeight: 1.75,
          }}>
            {intro}
          </div>
        </div>
      </div>

      <div className="legal-grid" style={{
        maxWidth: "min(1800px, 100%)", margin: "0 auto",
        display: "grid",
        gridTemplateColumns: "220px minmax(0, 1fr)",
        gap: "0 56px",
        padding: "52px clamp(24px, 5vw, 120px) 140px",
        alignItems: "start",
      }}>

        <StickyScrollPin top={80} endSelector=".legal-grid">
        <aside className="legal-sidebar">
          <p style={{
            margin: "0 0 10px",
            fontSize: 10, fontWeight: 700, letterSpacing: "0.1em",
            color: "var(--text-xmuted)", textTransform: "uppercase",
          }}>On this page</p>
          <ol style={{ margin: 0, padding: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 1 }}>
            {toc.map(({ id, num, title }) => (
              <li key={id}>
                <a
                  href={`#${id}`}
                  className="toc-link"
                  style={{
                    display: "flex", alignItems: "baseline", gap: 7,
                    padding: "5px 8px", borderRadius: 6,
                    fontSize: 12.5, lineHeight: 1.45,
                    color: "var(--text-secondary)", textDecoration: "none",
                  }}
                >
                  <span style={{
                    minWidth: 20, fontSize: 10.5,
                    color: "var(--text-xmuted)",
                    fontVariantNumeric: "tabular-nums", flexShrink: 0,
                  }}>{num}.</span>
                  {title}
                </a>
              </li>
            ))}
          </ol>

          {sidebarNote && (
            <div style={{
              marginTop: 24, padding: "14px",
              borderRadius: 8, border: "1px solid var(--border)",
              background: "var(--surface)",
            }}>
              {sidebarNote}
            </div>
          )}
        </aside>
        </StickyScrollPin>

        <main style={{ minWidth: 0, maxWidth: 1100 }}>

          <details className="legal-toc-mobile">
            <summary>On this page</summary>
            <ol>
              {toc.map(({ id, num, title }) => (
                <li key={id}>
                  <a href={`#${id}`}>
                    <span style={{ minWidth: 20, fontSize: 11, color: "var(--text-xmuted)", fontVariantNumeric: "tabular-nums", flexShrink: 0 }}>{num}.</span>
                    {title}
                  </a>
                </li>
              ))}
            </ol>
          </details>

          {children}

          <div style={{
            display: "flex", alignItems: "center", justifyContent: "space-between",
            flexWrap: "wrap", gap: 12, paddingTop: 8,
          }}>
            <Link href="/" style={{ fontSize: 13, color: "var(--text-muted)", textDecoration: "none" }}>
              ← Back to home
            </Link>
            <div style={{ display: "flex", gap: 20 }}>
              <Link href="/pricing" style={{ fontSize: 13, color: "var(--text-secondary)", textDecoration: "none" }}>Pricing</Link>
              <OpenAppNavButton variant="link" />
            </div>
          </div>

        </main>
      </div>

      <SiteFooter />
    </div>
    </ScrollReveal>
    </ScrollSmootherProvider>
  )
}
