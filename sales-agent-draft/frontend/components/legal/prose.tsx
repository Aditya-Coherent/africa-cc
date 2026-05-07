import type { ReactNode } from "react"
import { CONTACT_EMAIL } from "@/lib/marketing-data"

export function Section({ id, num, title, children }: {
  id: string; num: string; title: string; children: ReactNode
}) {
  return (
    <section id={id} className="legal-section" style={{ marginBottom: 48, scrollMarginTop: 96 }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 10, marginBottom: 14 }}>
        <span style={{
          fontSize: 11, fontWeight: 700, letterSpacing: "0.06em",
          color: "var(--accent)", minWidth: 22, fontVariantNumeric: "tabular-nums",
        }}>{num}.</span>
        <h2 style={{
          margin: 0,
          fontSize: 18, fontWeight: 700,
          color: "var(--text)", letterSpacing: "-0.01em",
        }}>{title}</h2>
      </div>
      <div style={{ paddingLeft: 32 }}>{children}</div>
      <div style={{ marginTop: 40, height: 1, background: "var(--border)" }} />
    </section>
  )
}

export function P({ children }: { children: ReactNode }) {
  return (
    <p style={{
      margin: "0 0 14px",
      fontSize: 14, lineHeight: 1.75,
      color: "var(--text-secondary)",
    }}>{children}</p>
  )
}

export function Ul({ items }: { items: ReactNode[] }) {
  return (
    <ul style={{ margin: "0 0 14px", padding: "0 0 0 18px", display: "flex", flexDirection: "column", gap: 6 }}>
      {items.map((item, i) => (
        <li key={i} style={{ fontSize: 14, lineHeight: 1.7, color: "var(--text-secondary)" }}>{item}</li>
      ))}
    </ul>
  )
}

export function Ol({ items }: { items: ReactNode[] }) {
  return (
    <ol style={{ margin: "0 0 14px", padding: "0 0 0 20px", display: "flex", flexDirection: "column", gap: 8 }}>
      {items.map((item, i) => (
        <li key={i} style={{ fontSize: 14, lineHeight: 1.7, color: "var(--text-secondary)" }}>{item}</li>
      ))}
    </ol>
  )
}

export function Strong({ children }: { children: ReactNode }) {
  return <strong style={{ fontWeight: 600, color: "var(--text)" }}>{children}</strong>
}

export function LegalContactCard() {
  return (
    <div style={{
      marginTop: 4, padding: "20px 24px",
      borderRadius: 10, border: "1px solid var(--border)",
      background: "var(--surface)",
    }}>
      <p style={{ margin: "0 0 2px", fontSize: 14, fontWeight: 600, color: "var(--text)" }}>
        Coherent Market Insights
      </p>
      <p style={{ margin: "0 0 10px", fontSize: 13, color: "var(--text-muted)" }}>
        Pune, Maharashtra, India
      </p>
      <p style={{ margin: 0, fontSize: 13, color: "var(--text-secondary)" }}>
        <a href={`mailto:${CONTACT_EMAIL}`} style={{ color: "var(--accent)" }}>{CONTACT_EMAIL}</a>
      </p>
    </div>
  )
}
