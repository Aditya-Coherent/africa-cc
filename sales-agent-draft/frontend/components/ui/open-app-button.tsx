"use client"
import { useState, useEffect } from "react"
import type { CSSProperties } from "react"
import { useRouter } from "next/navigation"
import { ArrowRight, Loader2 } from "lucide-react"
import { listProfiles } from "@/lib/api"

/** One in-flight/resolved listProfiles auth check for the whole tab; every OpenAppNavButton reuses it. */
let sessionLoggedInPromise: Promise<boolean> | null = null
function getSessionLoggedIn() {
  if (!sessionLoggedInPromise) {
    sessionLoggedInPromise = listProfiles()
      .then(() => true)
      .catch(() => false)
  }
  return sessionLoggedInPromise
}

interface Props {
  /** "nav" (default) — filled pill button. "link" — plain text link style. */
  variant?: "nav" | "link"
  className?: string
  style?: CSSProperties
}

const NAV_STYLE: CSSProperties = {
  display: "flex", alignItems: "center", gap: 5,
  padding: "7px 16px", borderRadius: 8,
  background: "var(--text)", color: "var(--bg)",
  fontSize: 12, fontWeight: 600, letterSpacing: "0.02em",
  border: "none",
}

const LINK_STYLE: CSSProperties = {
  display: "inline-flex", alignItems: "center", gap: 4,
  background: "transparent", border: "none",
  fontSize: 13, fontWeight: 500, color: "var(--accent)",
  padding: 0, textDecoration: "none",
}

export function OpenAppNavButton({ variant = "nav", className = "landing-btn-primary", style }: Props) {
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  // null = still resolving session (do not show a misleading label)
  const [loggedIn, setLoggedIn] = useState<boolean | null>(null)

  useEffect(() => {
    getSessionLoggedIn().then(setLoggedIn)
  }, [])

  async function handleClick() {
    setBusy(true)
    try {
      const result = await listProfiles()
      router.push(result.profiles.length > 0 ? "/dashboard" : "/onboarding?return=/")
    } catch {
      router.push("/login")
    } finally {
      setBusy(false)
    }
  }

  const baseStyle = variant === "link" ? LINK_STYLE : NAV_STYLE
  const resolved = loggedIn !== null
  const label = resolved ? (loggedIn === true ? "Open App" : "Get Started") : null

  return (
    <button
      type="button"
      onClick={handleClick}
      disabled={busy}
      aria-busy={!resolved || busy}
      className={variant === "link" ? undefined : className}
      style={{
        ...baseStyle,
        cursor: busy ? "wait" : "pointer",
        minWidth: !resolved && variant === "nav" ? 120 : baseStyle.minWidth,
        ...style,
      }}
    >
      {!resolved ? (
        <Loader2 size={12} style={{ animation: "spin 1s linear infinite", opacity: 0.9 }} aria-label="Loading" />
      ) : (
        <>
          {label}
          {busy
            ? <Loader2 size={12} style={{ animation: "spin 1s linear infinite" }} />
            : <ArrowRight size={12} />}
        </>
      )}
    </button>
  )
}
