"use client"
import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { Sun, Moon, LogOut, Zap, Settings, User } from "lucide-react"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar"
import { usePlan } from "@/hooks/usePlan"
import { useProfile } from "@/contexts/profile-context"
import { LS_KEYS } from "@/lib/config"
import { storage } from "@/lib/storage"

interface Props {
  name: string | null | undefined
  email: string | null | undefined
  picture: string | null | undefined
  initials: string
}

const MOBILE_BP = 768

const ITEM = {
  borderRadius: 6, padding: "6px 10px", cursor: "pointer",
  outline: "none", display: "flex", alignItems: "center", gap: 8,
  fontSize: 12, color: "var(--text)",
} as const

const ICON = { size: 13, style: { flexShrink: 0, color: "var(--text-muted)" } }

export function UserMenuClient({ name, email, picture, initials }: Props) {
  const [open, setOpen] = useState(false)
  const [dark, setDark] = useState(false)
  // Defer Radix DropdownMenu mount to after hydration: Radix's auto-generated
  // ids (radix-_R_*) differ between SSR and the first client render under
  // Next 16 / React 19, which produces a hydration mismatch warning. Rendering
  // the trigger as a plain button on first paint and swapping in the real
  // DropdownMenu after mount avoids it without affecting UX.
  const [mounted, setMounted] = useState(false)
  const skipFirstSync = useRef(true)
  const plan = usePlan()
  const { activeProfile } = useProfile()
  const isFree = !plan || plan.plan_slug === "free"

  // Prefer the user's profile-set name over the Auth0 account display name.
  // Auth0 name is often the auto-generated account label (e.g. "Coherent 2026")
  // while activeProfile.user_name is what they typed in onboarding.
  const displayName = activeProfile?.user_name?.trim() || name || email
  const profileInitials = activeProfile?.user_name
    ? activeProfile.user_name.split(" ").map(w => w[0]).slice(0, 2).join("").toUpperCase()
    : initials

  useEffect(() => { setMounted(true) }, [])

  useEffect(() => {
    const stored = storage.get(LS_KEYS.darkMode)
    setDark(stored === "true" || (!stored && document.documentElement.classList.contains("dark")))
  }, [])

  useEffect(() => {
    if (skipFirstSync.current) { skipFirstSync.current = false; return }
    document.documentElement.classList.toggle("dark", dark)
    storage.set(LS_KEYS.darkMode, String(dark))
  }, [dark])

  useEffect(() => {
    const mq = window.matchMedia(`(max-width: ${MOBILE_BP - 1}px)`)
    const handler = (e: MediaQueryListEvent) => { if (e.matches) setOpen(false) }
    mq.addEventListener("change", handler)
    return () => mq.removeEventListener("change", handler)
  }, [])

  const avatarBase = {
    borderRadius: 8,
    background: "var(--accent)",
    border: "1px solid color-mix(in srgb, var(--accent) 40%, transparent)",
    fontSize: 11, fontWeight: 700 as const, color: "var(--text-on-accent)",
    letterSpacing: "-0.02em",
  }

  const triggerInner = (
    <>
      <Avatar style={{ ...avatarBase, width: 30, height: 30, flexShrink: 0 }}>
        <AvatarImage src={picture ?? ""} referrerPolicy="no-referrer" style={{ borderRadius: 8 }} />
        <AvatarFallback style={{ ...avatarBase, width: 30, height: 30, display: "flex", alignItems: "center", justifyContent: "center" }}>
          {profileInitials}
        </AvatarFallback>
      </Avatar>
      <div style={{ flex: 1, minWidth: 0, textAlign: "left" }}>
        <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", lineHeight: 1.25, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {displayName}
        </div>
        <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 1 }}>{plan?.plan_name ?? "—"} plan</div>
      </div>
    </>
  )
  const triggerBtnStyle = {
    display: "flex", alignItems: "center", gap: 9,
    padding: "6px 8px", borderRadius: 8, cursor: "pointer",
    width: "100%", border: "none", background: "transparent", outline: "none",
  } as const

  // Pre-hydration: render an inert placeholder with the same visual layout so
  // the slot doesn't shift when the real menu mounts.
  if (!mounted) {
    return (
      <button type="button" style={triggerBtnStyle} className="hover:bg-[var(--surface-raised)] transition-colors">
        {triggerInner}
      </button>
    )
  }

  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          style={triggerBtnStyle}
          className="hover:bg-[var(--surface-raised)] transition-colors"
        >
          {triggerInner}
        </button>
      </DropdownMenuTrigger>

      <DropdownMenuContent
        side="right" align="end" sideOffset={8}
        style={{
          background: "var(--surface)", border: "1px solid var(--border)",
          boxShadow: "var(--shadow-lg)", borderRadius: 10,
          padding: 4, minWidth: 220, color: "var(--text)",
        }}
        className="z-[200]"
      >
        {/* Header */}
        <DropdownMenuLabel style={{ padding: 0, fontWeight: "normal" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 10px 10px", borderBottom: "1px solid var(--border)", marginBottom: 3 }}>
            <Avatar style={{ ...avatarBase, width: 36, height: 36, flexShrink: 0 }}>
              <AvatarImage src={picture ?? ""} referrerPolicy="no-referrer" style={{ borderRadius: 8 }} />
              <AvatarFallback style={{ ...avatarBase, width: 36, height: 36, display: "flex", alignItems: "center", justifyContent: "center" }}>
                {profileInitials}
              </AvatarFallback>
            </Avatar>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{displayName}</div>
              {email && <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{email}</div>}
            </div>
          </div>
        </DropdownMenuLabel>

        {/* Upgrade CTA — only shown on free plan */}
        {isFree && (
          <>
            <DropdownMenuItem asChild style={{ ...ITEM, fontWeight: 600, color: "var(--accent)", background: "color-mix(in srgb, var(--accent) 10%, transparent)" }}>
              <Link href="/pricing"><Zap size={13} style={{ flexShrink: 0 }} />Upgrade to Pro</Link>
            </DropdownMenuItem>
            <DropdownMenuSeparator style={{ background: "var(--border)", margin: "3px 0" }} />
          </>
        )}

        {/* Account */}
        <DropdownMenuGroup>
          <DropdownMenuItem asChild style={ITEM}>
            <Link href="/profile"><User {...ICON} />Profile</Link>
          </DropdownMenuItem>
        </DropdownMenuGroup>

        <DropdownMenuSeparator style={{ background: "var(--border)", margin: "3px 0" }} />

        {/* Workspace */}
        <DropdownMenuGroup>
<DropdownMenuItem asChild style={ITEM}>
            <Link href="/settings"><Settings {...ICON} />Settings</Link>
          </DropdownMenuItem>
        </DropdownMenuGroup>

        <DropdownMenuSeparator style={{ background: "var(--border)", margin: "3px 0" }} />

        {/* Theme */}
        <DropdownMenuGroup>
          <DropdownMenuItem
            onSelect={(e) => { e.preventDefault(); setDark(v => !v) }}
            style={{ ...ITEM, color: "var(--text-muted)" }}
          >
            {dark ? <Sun size={13} style={{ flexShrink: 0 }} /> : <Moon size={13} style={{ flexShrink: 0 }} />}
            {dark ? "Light mode" : "Dark mode"}
          </DropdownMenuItem>
        </DropdownMenuGroup>

        <DropdownMenuSeparator style={{ background: "var(--border)", margin: "3px 0" }} />

        {/* Sign out */}
        <DropdownMenuItem asChild style={{ ...ITEM, color: "var(--red)" }}>
          <a href="/auth/logout?returnTo=/login"><LogOut size={13} style={{ flexShrink: 0 }} />Log out</a>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
