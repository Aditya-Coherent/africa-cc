"use client"
import { Suspense, useEffect, useState, type FormEvent } from "react"
import { useSearchParams } from "next/navigation"
import { Mail, MapPin, Phone, Linkedin, Send, CheckCircle2, AlertCircle } from "lucide-react"
import { LandingNav } from "@/components/marketing/landing-nav"
import { SiteFooter } from "@/components/ui/site-footer"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Button } from "@/components/ui/button"
import { OFFICES, CONTACT_EMAIL, LINKEDIN_URL, MAX_W, H_PAD } from "@/lib/marketing-data"
import { ScrollSmootherProvider } from "@/components/marketing/gsap/ScrollSmootherProvider"
import { ScrollReveal } from "@/components/marketing/gsap/ScrollReveal"

const TOPIC_LABELS: Record<string, string> = {
  "getting-started": "Getting started",
  billing: "Quota & billing",
  account: "Account & login",
  "crawl-quality": "Crawl & research quality",
  bug: "Bug report",
  feature: "Feature request",
}

type Status = "idle" | "submitting" | "success" | "error"

export default function ContactPage() {
  return (
    <Suspense fallback={null}>
      <ContactPageInner />
    </Suspense>
  )
}

function ContactPageInner() {
  const searchParams = useSearchParams()
  const topic = searchParams.get("topic") || ""

  const [name, setName] = useState("")
  const [email, setEmail] = useState("")
  const [subject, setSubject] = useState("")
  const [message, setMessage] = useState("")
  const [status, setStatus] = useState<Status>("idle")
  const [errorMsg, setErrorMsg] = useState("")

  useEffect(() => {
    if (topic && TOPIC_LABELS[topic]) setSubject(TOPIC_LABELS[topic])
  }, [topic])

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setStatus("submitting")
    setErrorMsg("")
    try {
      const res = await fetch("/api/proxy/api/v1/contact", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, email, subject, message }),
      })
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data?.detail || data?.error || `Request failed (${res.status})`)
      }
      setStatus("success")
    } catch (err) {
      setStatus("error")
      setErrorMsg(err instanceof Error ? err.message : "Something went wrong. Please try again.")
    }
  }

  return (
    <>
    <LandingNav />
    <ScrollSmootherProvider>
    <ScrollReveal>
    <div style={{ background: "var(--bg)", minHeight: "100vh", fontFamily: "var(--font-sans)" }}>

      {/* ── Hero ───────────────────────────────────── */}
      <section style={{
        position: "relative", overflow: "hidden",
        padding: `clamp(72px, 10vh, 140px) 0 clamp(40px, 5vh, 64px)`,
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
          <span className="badge badge-amber" style={{ marginBottom: 24 }}>Contact</span>
          <h1 className="font-display" style={{
            fontSize: "clamp(40px, 6vw, 72px)",
            lineHeight: 1.05, letterSpacing: "-0.025em",
            color: "var(--text)", margin: "0 0 20px",
          }}>
            Let&apos;s <span className="gradient-text">talk.</span>
          </h1>
          <p style={{
            fontSize: "clamp(15px, 1.4vw, 18px)", lineHeight: 1.6,
            color: "var(--text-secondary)",
            maxWidth: 640, margin: "0 auto",
          }}>
            Questions, feedback, or just exploring? Drop us a note — we typically reply within one business day.
          </p>
        </div>
      </section>

      {/* ── Two-column form + info ─────────────────── */}
      <section style={{ padding: `clamp(32px, 4vh, 48px) 0 clamp(72px, 9vh, 112px)` }}>
        <div style={{ maxWidth: MAX_W, margin: "0 auto", padding: `0 ${H_PAD}` }}>
          <div className="contact-grid" style={{
            display: "grid",
            gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)",
            gap: "clamp(24px, 4vw, 64px)",
            alignItems: "start",
          }}>

            {/* Form */}
            <div className="card" style={{ padding: "clamp(24px, 3vw, 36px)" }}>
              {status === "success" ? (
                <div style={{ textAlign: "center", padding: "clamp(24px, 4vw, 48px) 0" }}>
                  <div style={{
                    display: "inline-flex", alignItems: "center", justifyContent: "center",
                    width: 56, height: 56, borderRadius: 999,
                    background: "var(--accent-light)", color: "var(--accent)",
                    marginBottom: 18,
                  }}>
                    <CheckCircle2 size={28} />
                  </div>
                  <h2 className="font-display" style={{ fontSize: 24, color: "var(--text)", margin: "0 0 8px", letterSpacing: "-0.01em" }}>
                    Message sent.
                  </h2>
                  <p style={{ fontSize: 14, color: "var(--text-secondary)", margin: "0 0 24px", lineHeight: 1.6 }}>
                    Thanks {name || "for reaching out"} — we&apos;ll get back to you at{" "}
                    <span style={{ color: "var(--text)", fontWeight: 600 }}>{email}</span> shortly.
                  </p>
                  <Button
                    variant="outline"
                    onClick={() => {
                      setStatus("idle"); setName(""); setEmail(""); setSubject(""); setMessage("")
                    }}
                  >
                    Send another message
                  </Button>
                </div>
              ) : (
                <form onSubmit={onSubmit} style={{ display: "flex", flexDirection: "column", gap: 18 }}>
                  <div className="contact-form-name-email" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
                    <Field label="Name">
                      <Input
                        value={name}
                        onChange={e => setName(e.target.value)}
                        required maxLength={120}
                        placeholder="Jane Cooper"
                        disabled={status === "submitting"}
                      />
                    </Field>
                    <Field label="Email">
                      <Input
                        type="email"
                        value={email}
                        onChange={e => setEmail(e.target.value)}
                        required maxLength={200}
                        placeholder="jane@company.com"
                        disabled={status === "submitting"}
                      />
                    </Field>
                  </div>
                  <Field label="Subject">
                    <Input
                      value={subject}
                      onChange={e => setSubject(e.target.value)}
                      required maxLength={200}
                      placeholder="What can we help with?"
                      disabled={status === "submitting"}
                    />
                  </Field>
                  <Field label="Message">
                    <Textarea
                      value={message}
                      onChange={e => setMessage(e.target.value)}
                      required maxLength={5000}
                      placeholder="Share a few details so we can route this to the right person."
                      rows={6}
                      disabled={status === "submitting"}
                      style={{ resize: "vertical", minHeight: 140 }}
                    />
                  </Field>

                  {status === "error" && (
                    <div style={{
                      display: "flex", alignItems: "flex-start", gap: 8,
                      padding: "10px 12px", borderRadius: 8,
                      background: "color-mix(in srgb, var(--destructive, #b91c1c) 8%, transparent)",
                      border: "1px solid color-mix(in srgb, var(--destructive, #b91c1c) 25%, transparent)",
                      color: "var(--destructive, #b91c1c)",
                      fontSize: 13, lineHeight: 1.5,
                    }}>
                      <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 1 }} />
                      <span>{errorMsg}</span>
                    </div>
                  )}

                  <div className="contact-form-actions" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 14, marginTop: 4 }}>
                    <span className="contact-form-privacy" style={{ fontSize: 12, color: "var(--text-muted)", flex: "1 1 200px", minWidth: 0 }}>
                      We&apos;ll never share your email.
                    </span>
                    <Button type="submit" disabled={status === "submitting"} className="contact-form-submit" style={{ gap: 6, flexShrink: 0 }}>
                      <Send size={14} />
                      {status === "submitting" ? "Sending…" : "Send message"}
                    </Button>
                  </div>
                </form>
              )}
            </div>

            {/* Info column */}
            <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
              <div>
                <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.12em", color: "var(--accent)", textTransform: "uppercase", marginBottom: 12 }}>
                  Direct
                </div>
                <a href={`mailto:${CONTACT_EMAIL}`} style={{
                  display: "inline-flex", alignItems: "flex-start", gap: 8,
                  fontSize: 15, color: "var(--text)", textDecoration: "none",
                  marginBottom: 10, maxWidth: "100%", overflowWrap: "anywhere", wordBreak: "break-word",
                }}>
                  <Mail size={15} style={{ color: "var(--accent)", flexShrink: 0, marginTop: 2 }} />
                  <span>{CONTACT_EMAIL}</span>
                </a>
                <br />
                <a href={LINKEDIN_URL} target="_blank" rel="noopener noreferrer" style={{
                  display: "inline-flex", alignItems: "center", gap: 8,
                  fontSize: 14, color: "var(--text-secondary)", textDecoration: "none",
                }}>
                  <Linkedin size={14} style={{ color: "var(--accent)" }} />
                  Follow us on LinkedIn
                </a>
              </div>

              <div style={{ borderTop: "1px solid var(--border)", paddingTop: 20, display: "flex", flexDirection: "column", gap: 14 }}>
                <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.12em", color: "var(--accent)", textTransform: "uppercase" }}>
                  Offices
                </div>
                {OFFICES.map(office => (
                  <div key={office.title} style={{
                    borderLeft: "2px solid var(--accent)",
                    paddingLeft: 14, paddingTop: 8, paddingBottom: 8,
                  }}>
                    <div style={{
                      fontSize: 10, fontWeight: 700, color: "var(--accent)", letterSpacing: "0.06em", marginBottom: 8,
                      lineHeight: 1.35, wordBreak: "break-word",
                    }}>
                      {office.title}
                    </div>
                    <div style={{ display: "flex", gap: 8, marginBottom: 6, alignItems: "flex-start", minWidth: 0 }}>
                      <MapPin size={12} style={{ color: "var(--text-muted)", flexShrink: 0, marginTop: 2 }} />
                      <span style={{
                        fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.6, whiteSpace: "pre-line",
                        overflowWrap: "anywhere", wordBreak: "break-word", minWidth: 0,
                      }}>
                        {office.address}
                      </span>
                    </div>
                    <div style={{ display: "flex", gap: 8, alignItems: "flex-start", minWidth: 0 }}>
                      <Phone size={12} style={{ color: "var(--text-muted)", flexShrink: 0, marginTop: 2 }} />
                      <span style={{ fontSize: 12, color: "var(--text-secondary)", overflowWrap: "anywhere", wordBreak: "break-word", minWidth: 0, lineHeight: 1.45 }}>
                        {office.phone}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

          </div>
        </div>

        <style jsx>{`
          @media (max-width: 900px) {
            .contact-grid { grid-template-columns: 1fr !important; }
          }
          @media (max-width: 560px) {
            .contact-form-name-email { grid-template-columns: 1fr !important; }
            .contact-form-actions {
              flex-direction: column !important;
              align-items: stretch !important;
              /* Row used space-between; in column that spreads children vertically — huge gap */
              justify-content: flex-start !important;
            }
            .contact-form-privacy {
              flex: none !important;
            }
            .contact-form-submit { width: 100%; justify-content: center; }
          }
        `}</style>
      </section>

      <SiteFooter />
    </div>
    </ScrollReveal>
    </ScrollSmootherProvider>
    </>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", letterSpacing: "0.01em" }}>
        {label}
      </span>
      {children}
    </label>
  )
}
