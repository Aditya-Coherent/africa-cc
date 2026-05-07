"use client"

import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { motion } from "motion/react"
import { SUPPORT_EMAIL } from "@/lib/config"

const RESEND_COOLDOWN_S = 60
const POLL_INTERVAL_MS = 10_000

export default function VerifyEmailClient({ email }: { email: string }) {
  const router = useRouter()
  const [resendState, setResendState] = useState<"idle" | "sending" | "sent" | "error">("idle")
  const [resendError, setResendError] = useState<string>("")
  const [cooldown, setCooldown] = useState(0)

  // Poll /api/auth/refresh-session for fresh ID-token claims; redirect once
  // email_verified flips true. The poll path uses /userinfo (no refresh-token
  // rotation) so we don't burn through RTs on every tick.
  useEffect(() => {
    let cancelled = false

    async function poll() {
      try {
        const res = await fetch("/api/auth/refresh-session", { method: "POST", cache: "no-store" })
        if (!res.ok) return
        const data = (await res.json()) as { email_verified?: boolean }
        if (data?.email_verified === true && !cancelled) {
          router.replace("/dashboard")
        }
      } catch { /* ignore — try again next tick */ }
    }

    const t = setInterval(poll, POLL_INTERVAL_MS)
    poll() // initial check
    return () => { cancelled = true; clearInterval(t) }
  }, [router])

  // Cooldown countdown for the resend button.
  useEffect(() => {
    if (cooldown <= 0) return
    const t = setTimeout(() => setCooldown(c => c - 1), 1000)
    return () => clearTimeout(t)
  }, [cooldown])

  async function handleResend() {
    if (cooldown > 0 || resendState === "sending") return
    setResendState("sending")
    setResendError("")
    try {
      const res = await fetch("/api/auth/resend-verification", { method: "POST" })
      if (res.ok) {
        setResendState("sent")
        setCooldown(RESEND_COOLDOWN_S)
      } else if (res.status === 429) {
        const data = await res.json().catch(() => ({}))
        // Clamp to a sane range so a buggy/hostile server can't park the
        // button in a year-long cooldown.
        const raw = Number(data.retry_after)
        const safe = Number.isFinite(raw) ? Math.min(Math.max(raw, 1), 600) : RESEND_COOLDOWN_S
        setCooldown(safe)
        setResendState("idle")
      } else if (res.status === 503) {
        setResendError("Resend is not configured on this environment.")
        setResendState("error")
      } else {
        setResendError("Couldn't send the email — please try again.")
        setResendState("error")
      }
    } catch {
      setResendError("Network error — please try again.")
      setResendState("error")
    }
  }

  async function handleManualRefresh() {
    // ?manual=1 opts into refresh-token rotation, which forces a fresh ID
    // token from Auth0 — useful if /userinfo is briefly stale.
    try {
      const res = await fetch("/api/auth/refresh-session?manual=1", { method: "POST", cache: "no-store" })
      if (res.ok) {
        const data = (await res.json()) as { email_verified?: boolean }
        if (data?.email_verified === true) {
          router.replace("/dashboard")
          return
        }
      }
    } catch { /* fall through */ }
    setResendError("Still unverified. Click the link in your email and try again.")
    setResendState("error")
  }

  return (
    <div className="verify-email-root" style={{ display: "flex", height: "100vh", background: "var(--bg)", overflow: "hidden" }}>
      {/* Left card */}
      <motion.div
        className="verify-email-card"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.3, ease: "easeOut" }}
        style={{
          width: "38%", minWidth: "min(340px, calc(100vw - 32px))", maxWidth: 480,
          display: "flex", flexDirection: "column",
          margin: "clamp(12px, 3vw, 20px) clamp(12px, 4vw, 40px) clamp(12px, 3vw, 20px) clamp(12px, 4vw, 40px)",
          padding: "clamp(24px, 5vw, 40px) clamp(18px, 4vw, 44px)",
          background: "var(--surface)",
          borderRadius: 20,
          boxShadow: "var(--shadow-lg)",
          position: "relative", zIndex: 2,
          boxSizing: "border-box",
        }}
      >
        <Link href="/" style={{ display: "flex", alignItems: "center", gap: 10, textDecoration: "none", marginBottom: 0 }}>
          <img src="/cc-logo.png" alt="CoherentConnect" width={28} height={28} style={{ flexShrink: 0, display: "block", objectFit: "contain" }} />
          <span style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.01em" }}>CoherentConnect</span>
        </Link>

        <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", padding: "40px 0" }}>
          <div style={{ marginBottom: 28 }}>
            <div style={{ marginBottom: 18 }}>
              <MailIcon />
            </div>
            <h1 style={{ margin: "0 0 10px", fontSize: 28, fontWeight: 800, color: "var(--text)", letterSpacing: "-0.02em" }}>
              Check your inbox
            </h1>
            <p style={{ margin: 0, fontSize: 14, color: "var(--text-muted)", lineHeight: 1.55 }}>
              We sent a verification link to{" "}
              <strong style={{ color: "var(--text)" }}>{email || "your email"}</strong>.
              Click the link to activate your account.
            </p>
          </div>

          {resendState === "sent" && (
            <div style={{
              padding: "10px 14px", marginBottom: 14,
              borderRadius: 8, fontSize: 13,
              background: "rgba(34, 197, 94, 0.12)", color: "rgb(21, 128, 61)",
              border: "1px solid rgba(34, 197, 94, 0.3)",
            }}>
              Verification email sent. Check your inbox (and spam folder).
            </div>
          )}
          {resendState === "error" && resendError && (
            <div style={{
              padding: "10px 14px", marginBottom: 14,
              borderRadius: 8, fontSize: 13,
              background: "rgba(239, 68, 68, 0.10)", color: "rgb(185, 28, 28)",
              border: "1px solid rgba(239, 68, 68, 0.25)",
            }}>
              {resendError}
            </div>
          )}

          <button
            onClick={handleResend}
            disabled={cooldown > 0 || resendState === "sending"}
            style={{
              display: "flex", alignItems: "center", justifyContent: "center", gap: 8,
              width: "100%", boxSizing: "border-box",
              padding: "13px 20px", marginBottom: 10,
              borderRadius: 999, border: "1.5px solid var(--accent)",
              background: "var(--accent)", color: "var(--bg)",
              fontSize: 14, fontWeight: 600,
              cursor: cooldown > 0 || resendState === "sending" ? "default" : "pointer",
              opacity: cooldown > 0 || resendState === "sending" ? 0.6 : 1,
              transition: "opacity 150ms",
              boxShadow: "var(--shadow-sm)",
            }}
          >
            {resendState === "sending"
              ? "Sending…"
              : cooldown > 0
                ? `Resend email (${cooldown}s)`
                : "Resend verification email"}
          </button>

          <button
            onClick={handleManualRefresh}
            style={{
              display: "flex", alignItems: "center", justifyContent: "center", gap: 8,
              width: "100%", boxSizing: "border-box",
              padding: "12px 20px", marginBottom: 10,
              borderRadius: 999, border: "1.5px solid var(--border)",
              background: "var(--surface)", color: "var(--text)",
              fontSize: 14, fontWeight: 600,
              cursor: "pointer",
            }}
          >
            I&apos;ve verified — refresh
          </button>

          <a
            href="/auth/logout?returnTo=/login"
            style={{
              display: "flex", alignItems: "center", justifyContent: "center", gap: 8,
              width: "100%", boxSizing: "border-box",
              padding: "12px 20px",
              borderRadius: 999,
              fontSize: 13, fontWeight: 500,
              color: "var(--text-muted)", textDecoration: "none",
            }}
          >
            Sign out and use a different email
          </a>
        </div>

        <p style={{ margin: 0, fontSize: 11, color: "var(--text-xmuted)", lineHeight: 1.8 }}>
          Didn&apos;t get the email? Check your spam folder, or{" "}
          <a href={`mailto:${SUPPORT_EMAIL}`} style={{ color: "var(--text-muted)", textDecoration: "underline" }}>
            contact support
          </a>.
        </p>
      </motion.div>

      {/* Right — minimal accent panel (no slideshow on this page; keep it calm) */}
      <div className="verify-email-hero" style={{
        flex: 1, position: "relative", overflow: "hidden", minWidth: 0,
        display: "flex", alignItems: "center", justifyContent: "center",
        padding: "clamp(20px, 4vw, 32px)",
      }}>
        <div style={{
          maxWidth: 420, textAlign: "center",
          color: "var(--text-muted)", fontSize: 14, lineHeight: 1.7,
        }}>
          <p style={{
            margin: "0 0 12px",
            fontSize: "clamp(22px, 2.4vw, 36px)",
            fontWeight: 800,
            color: "var(--text)",
            lineHeight: 1.15,
            letterSpacing: "-0.02em",
          }}>
            One quick step.
          </p>
          <p style={{ margin: 0 }}>
            We verify every email so the leads, signals, and outreach you build on top stay clean.
          </p>
        </div>
      </div>

      <style>{/* css */`
        @media (max-width: 900px) {
          .verify-email-root {
            flex-direction: column !important;
            height: auto !important;
            min-height: 100dvh !important;
            overflow-x: hidden !important;
            overflow-y: auto !important;
          }
          .verify-email-card {
            width: 100% !important;
            max-width: 480px !important;
            min-width: 0 !important;
            margin-left: auto !important;
            margin-right: auto !important;
            flex-shrink: 0 !important;
          }
          .verify-email-hero {
            min-height: min(36dvh, 280px) !important;
            flex: 1 1 auto !important;
          }
        }
      `}</style>
    </div>
  )
}

function MailIcon() {
  return (
    <div style={{
      width: 44, height: 44, borderRadius: 12,
      background: "rgba(0,0,0,0.05)",
      display: "flex", alignItems: "center", justifyContent: "center",
    }}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" style={{ color: "var(--text)" }}>
        <rect x="2" y="4" width="20" height="16" rx="3"/>
        <path d="m22,7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2,7"/>
      </svg>
    </div>
  )
}
