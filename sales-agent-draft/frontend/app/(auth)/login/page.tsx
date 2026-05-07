"use client"

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { motion, AnimatePresence } from "motion/react"

import { useUser } from "@auth0/nextjs-auth0/client"

/* ── Shape SVGs ─────────────────────────────────────────────────────────────── */
function ShapeHalfCircle({ color }: { color: string }) {
  return (
    <svg viewBox="0 0 200 200" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
      <path d="M10,200 A90,90 0 0,1 190,200 Z" fill={color} />
    </svg>
  )
}
function ShapeBlob({ color }: { color: string }) {
  return (
    <svg viewBox="0 0 200 200" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
      <path d="M138,38 C172,38 194,72 192,108 C190,148 158,188 116,190 C74,192 32,164 18,126 C4,88 24,44 60,28 C80,18 104,38 138,38 Z" fill={color} />
    </svg>
  )
}
function ShapeStar({ color }: { color: string }) {
  const pts = Array.from({ length: 16 }, (_, i) => {
    const a = (i * Math.PI) / 8 - Math.PI / 2
    const r = i % 2 === 0 ? 86 : 36
    return `${100 + r * Math.cos(a)},${100 + r * Math.sin(a)}`
  }).join(" ")
  return (
    <svg viewBox="0 0 200 200" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
      <polygon points={pts} fill={color} />
    </svg>
  )
}
function ShapeSteps({ color }: { color: string }) {
  return (
    <svg viewBox="0 0 200 200" width="100%" height="100%" preserveAspectRatio="xMidYMid slice">
      <path d="M200,0 L200,200 L0,200 L0,158 L42,158 L42,116 L84,116 L84,74 L126,74 L126,32 L164,32 L164,0 Z" fill={color} />
    </svg>
  )
}
function ShapeCircle({ color }: { color: string }) {
  return (
    <svg viewBox="0 0 200 200" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
      <circle cx="100" cy="100" r="88" fill={color} />
    </svg>
  )
}

const SHAPES = { halfcircle: ShapeHalfCircle, blob: ShapeBlob, star: ShapeStar, steps: ShapeSteps, circle: ShapeCircle }
type ShapeName = keyof typeof SHAPES

/* ── Cell data ──────────────────────────────────────────────────────────────── */
type Cell =
  | { t: "shape"; s: ShapeName; c: "accent" | "dark" }
  | { t: "text";  l1: string; l2: string }
  | { t: "empty" }

const A = (s: ShapeName): Cell => ({ t: "shape", s, c: "accent" })
const D = (s: ShapeName): Cell => ({ t: "shape", s, c: "dark" })
const E: Cell = { t: "empty" }
const T = (l1: string, l2: string): Cell => ({ t: "text", l1, l2 })

const SLIDES: Cell[][] = [
  [A("halfcircle"), E,             D("steps"),
   A("star"),       D("blob"),     E,
   T("From signal","to sale."), E, A("circle")],

  [D("blob"),       E,             A("star"),
   E,               A("circle"),   D("halfcircle"),
   T("AI-powered","B2B leads."), D("steps"), E],

  [A("circle"),     D("steps"),    E,
   E,               D("blob"),     A("star"),
   T("Your outreach,","automated."), E, D("halfcircle")],
]

/* ── Grid cell ──────────────────────────────────────────────────────────────── */
function GridCell({ cell }: { cell: Cell }) {
  const base: React.CSSProperties = {
    background: "var(--bg)",
    overflow: "hidden",
    position: "relative",
  }

  if (cell.t === "empty") return <div style={base} />

  if (cell.t === "text") return (
    <div style={{ ...base, display: "flex", flexDirection: "column", justifyContent: "flex-end", padding: "32px 36px 60px" }}>
      <p style={{
        margin: 0,
        /* Large tagline — big and bold like the reference */
        fontSize: "clamp(26px, 2.8vw, 44px)",
        fontWeight: 800,
        color: "var(--text)",
        lineHeight: 1.1,
        letterSpacing: "-0.03em",
      }}>
        {cell.l1}<br />{cell.l2}
      </p>
    </div>
  )

  const color = cell.c === "accent" ? "var(--accent)" : "var(--text)"
  const Shape = SHAPES[cell.s]
  return (
    <div style={{ ...base, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div style={{ width: "74%", height: "74%" }}>
        <Shape color={color} />
      </div>
    </div>
  )
}

/* ── Page ─────────────────────────────────────────────────────────────────── */
export default function LoginPage() {
  const { user } = useUser()
  const router = useRouter()
  const [loadingGoogle, setLoadingGoogle] = useState(false)
  const [loadingEmail, setLoadingEmail] = useState(false)
  const [slide, setSlide] = useState(0)

  const isLocked = loadingGoogle || loadingEmail

  // Unverified (or missing claim — fail closed): send straight to verify gate.
  // Verified users stay on this page so they can open another account or
  // sign out instead of being silently bounced (felt like "auto login").
  useEffect(() => {
    if (!user) return
    const verified = (user as { email_verified?: boolean }).email_verified === true
    if (!verified) router.replace("/verify-email")
  }, [user, router])

  useEffect(() => {
    const t = setInterval(() => setSlide(s => (s + 1) % SLIDES.length), 5000)
    return () => clearInterval(t)
  }, [])

  return (
    <div style={{ display: "flex", height: "100vh", background: "var(--bg)", overflow: "hidden" }}>

      {/* ── Left card — compact, rounded right edge ──────────────────────────── */}
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.3, ease: "easeOut" }}
        style={{
          width: "38%", minWidth: 340, maxWidth: 480,
          /* Three-part column: logo top / form center / footer bottom */
          display: "flex", flexDirection: "column",
          margin: "20px 0 20px 40px",
          padding: "40px 44px",
          background: "var(--surface)",
          borderRadius: 20,
          boxShadow: "var(--shadow-lg)",
          position: "relative", zIndex: 2,
        }}
      >
        {/* Logo — anchored to top */}
        <Link href="/" style={{ display: "flex", alignItems: "center", gap: 10, textDecoration: "none", marginBottom: 0 }}>
          <img src="/cc-logo.png" alt="CoherentConnect" width={28} height={28} style={{ flexShrink: 0, display: "block", objectFit: "contain" }} />
          <span style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.01em" }}>CoherentConnect</span>
        </Link>

        {/* Form area — fills remaining space, content vertically centered */}
        <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", padding: "40px 0" }}>
          {/* Heading */}
          <div style={{ marginBottom: 36 }}>
            <h1 style={{ margin: "0 0 8px", fontSize: 30, fontWeight: 800, color: "var(--text)", letterSpacing: "-0.02em" }}>Get started</h1>
            <p style={{ margin: 0, fontSize: 14, color: "var(--text-muted)", lineHeight: 1.5 }}>
              Use Google or email, new or returning. We open the app or email verification depending on your account.
            </p>
          </div>

          {user && (user as { email_verified?: boolean }).email_verified === true ? (
            <div style={{
              padding: "18px 20px", borderRadius: 14, border: "1px solid var(--border)",
              background: "var(--bg)", marginBottom: 8,
            }}>
              <p style={{ margin: "0 0 6px", fontSize: 13, color: "var(--text-muted)" }}>You&apos;re signed in as</p>
              <p style={{ margin: "0 0 16px", fontSize: 14, fontWeight: 600, color: "var(--text)", wordBreak: "break-all" }}>
                {user.email ?? user.name ?? "your account"}
              </p>
              <button
                type="button"
                onClick={() => router.push("/dashboard")}
                style={{
                  display: "flex", alignItems: "center", justifyContent: "center", gap: 8,
                  width: "100%", boxSizing: "border-box", padding: "12px 20px", marginBottom: 10,
                  borderRadius: 999, border: "none", background: "var(--accent)", color: "var(--bg)",
                  fontSize: 14, fontWeight: 600, cursor: "pointer",
                  boxShadow: "var(--shadow-sm)",
                }}
              >
                Continue to app
              </button>
              <a
                href="/auth/logout?returnTo=/login"
                style={{
                  display: "block", textAlign: "center", fontSize: 13, fontWeight: 500,
                  color: "var(--text-muted)", textDecoration: "underline",
                }}
              >
                Sign out and use a different account
              </a>
            </div>
          ) : user ? (
            <p style={{ margin: 0, fontSize: 14, color: "var(--text-muted)" }}>Taking you to email verification…</p>
          ) : (
            <>
              {/* Google */}
              <a
                href="/auth/login?returnTo=/dashboard&connection=google-oauth2"
                onClick={() => { if (!isLocked) setLoadingGoogle(true) }}
                style={{
                  display: "flex", alignItems: "center", justifyContent: "center", gap: 10,
                  width: "100%", boxSizing: "border-box",
                  padding: "13px 20px", marginBottom: 12,
                  borderRadius: 999, border: "1.5px solid var(--border)",
                  background: "var(--bg)", color: "var(--text)",
                  fontSize: 14, fontWeight: 600, textDecoration: "none",
                  cursor: isLocked ? "default" : "pointer",
                  opacity: isLocked ? (loadingGoogle ? 0.85 : 0.4) : 1,
                  pointerEvents: isLocked ? "none" : "auto",
                  transition: "opacity 150ms",
                  boxShadow: "var(--shadow-sm)",
                }}
              >
                {loadingGoogle ? <Spinner /> : <GoogleIcon />}
                {loadingGoogle ? "Redirecting…" : "Continue with Google"}
              </a>

              {/* Divider */}
              <div style={{ display: "flex", alignItems: "center", gap: 14, margin: "4px 0" }}>
                <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
                <span style={{ fontSize: 11, color: "var(--text-xmuted)", letterSpacing: "0.06em" }}>OR</span>
                <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
              </div>

              {/* Email — single Auth0 Universal Login entry (sign-in + sign-up as
                  configured there). No screen_hint so Auth0 owns the UX.
                  prompt=login reduces silent SSO so users can pick credentials. */}
              <a
                href="/auth/login?returnTo=/dashboard&prompt=login"
                onClick={() => { if (!isLocked) setLoadingEmail(true) }}
                style={{
                  display: "flex", alignItems: "center", justifyContent: "center", gap: 10,
                  width: "100%", boxSizing: "border-box",
                  padding: "13px 20px", marginTop: 12,
                  borderRadius: 999, border: "1.5px solid var(--accent)",
                  background: "var(--accent)", color: "var(--bg)",
                  fontSize: 14, fontWeight: 600, textDecoration: "none",
                  cursor: isLocked ? "default" : "pointer",
                  opacity: isLocked ? (loadingEmail ? 0.85 : 0.4) : 1,
                  pointerEvents: isLocked ? "none" : "auto",
                  transition: "opacity 150ms",
                  boxShadow: "var(--shadow-sm)",
                }}
              >
                {loadingEmail ? <Spinner /> : <EmailIcon />}
                {loadingEmail ? "Redirecting…" : "Continue with Email"}
              </a>
            </>
          )}
        </div>

        {/* Footer — anchored to bottom */}
        <p style={{ margin: 0, fontSize: 11, color: "var(--text-xmuted)", lineHeight: 1.8 }}>
          By continuing, you agree to our{" "}
          <a href="/terms" style={{ color: "var(--text-muted)", textDecoration: "underline" }}>Terms and Conditions</a>.
        </p>
      </motion.div>

      {/* ── Right — full-panel tic-tac-toe shape grid ────────────────────────── */}
      <div style={{ flex: 1, position: "relative", overflow: "hidden" }}>

        {/* Slide counter */}
        <div style={{
          position: "absolute", top: 22, right: 28,
          fontSize: 11, fontWeight: 600, color: "var(--text-xmuted)",
          letterSpacing: "0.1em", zIndex: 10,
        }}>
          {String(slide + 1).padStart(2, "0")} / {String(SLIDES.length).padStart(2, "0")}
        </div>

        {/* Grid area — inset from all edges so lines don't touch viewport borders */}
        <div style={{ position: "absolute", inset: "24px 24px 24px 0" }}>

          {/* Static grid lines — NOT inside AnimatePresence, so they never blink */}
          <div style={{ position: "absolute", inset: 0, pointerEvents: "none", zIndex: 5 }}>
            <div style={{ position: "absolute", left: "33.333%", top: 0, bottom: 0, width: 3, background: "rgba(0,0,0,0.18)" }} />
            <div style={{ position: "absolute", left: "66.666%", top: 0, bottom: 0, width: 3, background: "rgba(0,0,0,0.18)" }} />
            <div style={{ position: "absolute", top: "33.333%", left: 0, right: 0, height: 3, background: "rgba(0,0,0,0.18)" }} />
            <div style={{ position: "absolute", top: "66.666%", left: 0, right: 0, height: 3, background: "rgba(0,0,0,0.18)" }} />
          </div>

          {/* Only shapes/content animate — lines stay still */}
          <AnimatePresence mode="wait">
            <motion.div
              key={slide}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.45, ease: "easeInOut" }}
              style={{
                position: "absolute", inset: 0,
                display: "grid",
                gridTemplateColumns: "repeat(3, 1fr)",
                gridTemplateRows: "repeat(3, 1fr)",
              }}
            >
              {SLIDES[slide].map((cell, i) => <GridCell key={i} cell={cell} />)}
            </motion.div>
          </AnimatePresence>
        </div>

        {/* Page dots — pill shape, wider for active */}
        <div style={{
          position: "absolute", bottom: 28, left: 36,
          display: "flex", gap: 8, zIndex: 10,
          alignItems: "center",
        }}>
          {SLIDES.map((_, i) => (
            <button
              key={i}
              onClick={() => setSlide(i)}
              style={{
                width: slide === i ? 40 : 24,
                height: 8,
                borderRadius: 4,
                background: slide === i ? "var(--accent)" : "rgba(0,0,0,0.2)",
                border: "none", cursor: "pointer", padding: 0,
                flexShrink: 0,
                transition: "width 300ms ease, background 300ms ease",
              }}
            />
          ))}
        </div>
      </div>
    </div>
  )
}

/* ── Icons ────────────────────────────────────────────────────────────────── */
function Spinner() {
  return (
    <svg width="15" height="15" viewBox="0 0 16 16" fill="none" style={{ animation: "spin 0.7s linear infinite", flexShrink: 0 }}>
      <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="2" strokeDasharray="28" strokeDashoffset="10" strokeLinecap="round" />
      <style>{`@keyframes spin{to{transform:rotate(360deg)}}`}</style>
    </svg>
  )
}
function GoogleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" fill="none" style={{ flexShrink: 0 }}>
      <path d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844c-.209 1.125-.843 2.078-1.796 2.717v2.258h2.908c1.702-1.567 2.684-3.875 2.684-6.615z" fill="#4285F4"/>
      <path d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18z" fill="#34A853"/>
      <path d="M3.964 10.71A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.042l3.007-2.332z" fill="#FBBC05"/>
      <path d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58z" fill="#EA4335"/>
    </svg>
  )
}
function EmailIcon() {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" style={{ flexShrink: 0 }}>
      <rect x="2" y="4" width="20" height="16" rx="3"/>
      <path d="m22,7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2,7"/>
    </svg>
  )
}
