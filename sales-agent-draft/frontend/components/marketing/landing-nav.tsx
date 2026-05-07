"use client"

import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties } from "react"
import { createPortal } from "react-dom"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { ChevronRight, Menu, X } from "lucide-react"
import { gsap } from "gsap"
import { ScrollTrigger } from "gsap/ScrollTrigger"
import { OpenAppNavButton } from "@/components/ui/open-app-button"
import { ScrollSmoother } from "gsap/ScrollSmoother"

gsap.registerPlugin(ScrollTrigger)

/** Below this width: drawer + hamburger, no scroll-hide (same in ScrollTrigger).
 *  1150 missed common tablet landscape (~1180–1280px), so nav felt “half desktop”. */
const DRAWER_BP = 1280

interface LandingNavProps {
  /** Whether to enable smooth-anchor scrolling for #how / #compare links.
   *  Only true on the actual landing page where ScrollSmoother is mounted
   *  and those anchor targets exist. */
  enableAnchorScroll?: boolean
}

const TEXT_LINK_STYLE: CSSProperties = { fontSize: 13, color: "var(--text-secondary)", textDecoration: "none" }

const NAV_ANCHOR = {
  how: { label: "How it works", href: "/#how" as const, id: "how" },
  compare: { label: "Compare", href: "/#compare" as const, id: "compare" },
} as const

const NAV_LINKS: { label: string; href: `/${string}`; id: string }[] = [
  { id: "pricing", label: "Pricing", href: "/pricing" },
  { id: "about", label: "About", href: "/about" },
  { id: "help", label: "Help", href: "/help" },
  { id: "contact", label: "Contact", href: "/contact" },
]

function smoothScrollTo(target: string) {
  const smoother = (ScrollSmoother as unknown as { get?: () => { scrollTo: (t: string, smooth: boolean, where: string) => void } | undefined }).get?.()
  if (smoother) {
    smoother.scrollTo(target, true, "top top")
    return
  }
  document.querySelector(target)?.scrollIntoView({ behavior: "smooth", block: "start" })
}

const drawerLink: CSSProperties = {
  display: "flex", alignItems: "center", justifyContent: "space-between",
  gap: 12, padding: "14px 2px 14px 0",
  fontSize: 15, fontWeight: 500, color: "var(--text)",
  textDecoration: "none", borderBottom: "1px solid var(--border)",
  letterSpacing: "-0.01em", width: "100%", boxSizing: "border-box",
}
const sectionLabel: CSSProperties = {
  fontSize: 10, fontWeight: 700, letterSpacing: "0.12em", textTransform: "uppercase" as const,
  color: "var(--text-muted)", marginBottom: 4, marginTop: 0,
}

export function LandingNav({ enableAnchorScroll = false }: LandingNavProps = {}) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const pathname = usePathname()
  const menuId = useId()
  const titleId = useId()
  const close = useCallback(() => setMobileOpen(false), [])
  const burgerRef = useRef<HTMLButtonElement>(null)
  const drawerRef = useRef<HTMLElement | null>(null)
  const firstFocusableRef = useRef<HTMLButtonElement>(null)
  const hadDrawerOpen = useRef(false)
  /** After closing the drawer, ignore scroll-down-hide briefly so the bar doesn’t snap off again. */
  const suppressHideNavUntil = useRef(0)

  function handleAnchor(e: React.MouseEvent<HTMLAnchorElement>, target: string) {
    if (enableAnchorScroll) {
      e.preventDefault()
      smoothScrollTo(target)
    }
    close()
  }

  useEffect(() => {
    close()
  }, [pathname, close])

  /* Drawer open/close: always bring the sticky bar back — scroll-hide can leave
     y:-100% while data-menu skips onUpdate, so the “navbar” looked missing. */
  useEffect(() => {
    if (typeof window === "undefined") return
    if (!mobileOpen) {
      suppressHideNavUntil.current = Date.now() + 900
    }
    const nav = document.querySelector<HTMLElement>(".landing-nav")
    if (!nav) return
    gsap.to(nav, {
      y: "0%",
      duration: 0.38,
      ease: "power3.out",
      overwrite: "auto",
    })
  }, [mobileOpen])

  // Sticky nav: hide when scrolling down (past hero), show as soon as user scrolls up — works with ScrollSmoother + native scroll.
  useEffect(() => {
    if (typeof window === "undefined") return
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return

    let lastScrollY = 0
    const ctx = gsap.context(() => {
      ScrollTrigger.create({
        start: 0,
        end: "max",
        onUpdate(self) {
          const nav = document.querySelector<HTMLElement>(".landing-nav")
          if (!nav || nav.getAttribute("data-menu") === "open") return

          const scrollY = self.scroll()
          const pastHero = scrollY > 72
          nav.style.background = pastHero ? "var(--nav-bg-scrolled, var(--nav-bg))" : "var(--nav-bg)"
          nav.style.boxShadow = pastHero ? "0 1px 0 var(--border), 0 4px 24px rgba(0,0,0,0.06)" : "none"

          const showNav = () => {
            gsap.to(nav, {
              y: "0%",
              duration: 0.52,
              ease: "power3.out",
              overwrite: "auto",
            })
          }
          const hideNav = () => {
            gsap.to(nav, {
              y: "-100%",
              duration: 0.48,
              ease: "power3.inOut",
              overwrite: "auto",
            })
          }

          /* Hamburger layout: keep bar visible — use set, not to(): onUpdate fires
             every tick; showNav() spawned endless 0.52s tweens and broke motion. */
          if (window.matchMedia(`(max-width: ${DRAWER_BP}px)`).matches) {
            gsap.set(nav, { y: "0%" })
            lastScrollY = scrollY
            return
          }

          // Near top: always visible
          if (scrollY < 88) {
            showNav()
            lastScrollY = scrollY
            return
          }

          // Upward scroll → ease bar back in
          if (self.direction === -1) {
            showNav()
          } else if (
            self.direction === 1 &&
            scrollY > lastScrollY + 6 &&
            Date.now() >= suppressHideNavUntil.current
          ) {
            hideNav()
          }

          lastScrollY = scrollY
        },
      })
    })

    const refreshSoon = window.setTimeout(() => ScrollTrigger.refresh(), 400)
    return () => {
      window.clearTimeout(refreshSoon)
      ctx.revert()
    }
  }, [])

  useEffect(() => {
    if (!mobileOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close()
    }
    const prev = document.body.style.overflow
    document.body.style.overflow = "hidden"
    document.documentElement.setAttribute("data-landing-menu-open", "true")
    document.addEventListener("keydown", onKey)
    return () => {
      document.body.style.overflow = prev
      document.documentElement.removeAttribute("data-landing-menu-open")
      document.removeEventListener("keydown", onKey)
    }
  }, [mobileOpen, close])

  // Focus: move into drawer on open; on close, return to burger (not on first paint)
  useLayoutEffect(() => {
    if (mobileOpen) {
      const t = window.setTimeout(() => {
        firstFocusableRef.current?.focus({ preventScroll: true })
      }, 0)
      hadDrawerOpen.current = true
      return () => clearTimeout(t)
    }
    if (hadDrawerOpen.current) {
      burgerRef.current?.focus({ preventScroll: true })
      hadDrawerOpen.current = false
    }
  }, [mobileOpen])

  // Click-outside / focus trap: keep Tab within drawer
  useEffect(() => {
    if (!mobileOpen) return
    const drawer = drawerRef.current
    if (!drawer) return
    const focusables = () =>
      drawer.querySelectorAll<HTMLElement>([
        "a[href]", "button:not([disabled])", "input", "select", "textarea", "[tabindex]:not([tabindex='-1'])",
      ].join(", "))

    const onTab = (e: KeyboardEvent) => {
      if (e.key !== "Tab") return
      const list = focusables()
      if (list.length === 0) return
      const first = list[0]
      const last = list[list.length - 1]
      if (e.shiftKey) {
        if (document.activeElement === first) {
          e.preventDefault()
          last.focus()
        }
      } else {
        if (document.activeElement === last) {
          e.preventDefault()
          first.focus()
        }
      }
    }
    document.addEventListener("keydown", onTab)
    return () => document.removeEventListener("keydown", onTab)
  }, [mobileOpen])

  const mobileLayer = mobileOpen
    ? createPortal(
        <div className="landing-nav-layer-root" style={{ position: "fixed", inset: 0, zIndex: 300, pointerEvents: "auto" }}>
          <button
            type="button"
            aria-hidden
            className="landing-nav-backdrop"
            tabIndex={-1}
            onClick={close}
            style={{
              position: "absolute", inset: 0,
              background: "rgba(0,0,0,0.45)", border: "none", padding: 0, cursor: "pointer",
            }}
          />
          <aside
            ref={drawerRef}
            id={menuId}
            role="dialog"
            aria-modal
            aria-labelledby={titleId}
            className="landing-nav-drawer"
            style={{
              position: "absolute", top: 0, right: 0, height: "100dvh", maxWidth: 400, width: "100%",
              background: "var(--surface)",
              boxShadow: "-8px 0 32px rgba(0,0,0,0.1)",
              borderLeft: "1px solid var(--border)",
              display: "flex", flexDirection: "column",
              boxSizing: "border-box",
            }}
            onKeyDown={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: "flex", alignItems: "center", justifyContent: "space-between",
                gap: 12, padding: "18px 20px", borderBottom: "1px solid var(--border)",
                flexShrink: 0, background: "var(--nav-bg, var(--surface))",
                paddingTop: "max(18px, env(safe-area-inset-top, 0px))",
              }}
            >
              <span id={titleId} className="font-display" style={{ fontSize: 16, color: "var(--text)" }}>
                Menu
              </span>
              <button
                type="button"
                ref={firstFocusableRef}
                aria-label="Close menu"
                onClick={close}
                style={{
                  display: "flex", alignItems: "center", justifyContent: "center",
                  width: 40, height: 40, borderRadius: 10, border: "1px solid var(--border)",
                  background: "var(--surface-raised)", color: "var(--text)", cursor: "pointer", flexShrink: 0,
                }}
              >
                <X size={20} strokeWidth={2.25} aria-hidden />
              </button>
            </div>

            <div
              style={{
                flex: 1, overflowY: "auto", overflowX: "hidden",
                padding: "8px 20px 20px", paddingBottom: "max(24px, env(safe-area-inset-bottom, 0px))",
                WebkitOverflowScrolling: "touch",
              }}
            >
              <p style={sectionLabel}>On this page</p>
              <a
                href={NAV_ANCHOR.how.href}
                className="nav-link-landing"
                style={drawerLink}
                onClick={(e) => handleAnchor(e, "#how")}
              >
                {NAV_ANCHOR.how.label}
                <ChevronRight size={18} strokeWidth={1.75} style={{ color: "var(--text-xmuted)", flexShrink: 0 }} aria-hidden />
              </a>
              <a
                href={NAV_ANCHOR.compare.href}
                className="nav-link-landing"
                style={{ ...drawerLink, borderBottom: "1px solid var(--border)" }}
                onClick={(e) => handleAnchor(e, "#compare")}
              >
                {NAV_ANCHOR.compare.label}
                <ChevronRight size={18} strokeWidth={1.75} style={{ color: "var(--text-xmuted)", flexShrink: 0 }} aria-hidden />
              </a>

              <p style={{ ...sectionLabel, marginTop: 20, marginBottom: 6 }}>Site</p>
              {NAV_LINKS.map((l, i) => (
                <Link
                  key={l.id}
                  href={l.href}
                  className="nav-link-landing"
                  style={{
                    ...drawerLink,
                    borderBottom: i === NAV_LINKS.length - 1 ? "none" : "1px solid var(--border)",
                  }}
                  onClick={close}
                >
                  {l.label}
                </Link>
              ))}

              <div
                style={{
                  marginTop: 24, paddingTop: 20, borderTop: "1px solid var(--border)",
                  display: "flex", flexDirection: "column", gap: 10,
                }}
              >
                <a
                  href="https://calendly.com/aditya-jha-coherentmarketinsights/30min"
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{
                    display: "flex", alignItems: "center", justifyContent: "center", gap: 7,
                    width: "100%", padding: "12px 20px", borderRadius: 9, boxSizing: "border-box",
                    border: "1px solid var(--accent-border)", background: "var(--accent-light)",
                    color: "var(--accent)", fontSize: 14, fontWeight: 600, textDecoration: "none",
                  }}
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
                  Book a demo
                </a>
                <OpenAppNavButton
                  className="landing-btn-primary landing-nav-drawer-cta"
                  style={{ width: "100%", justifyContent: "center", boxSizing: "border-box" } as CSSProperties}
                />
              </div>
            </div>
          </aside>
        </div>,
        document.body,
      )
    : null

  return (
    <>
      <nav
        data-menu={mobileOpen ? "open" : undefined}
        className="landing-nav landing-nav-root"
        style={{
          position: "fixed", top: 0, left: 0, right: 0, zIndex: 200,
          background: "var(--nav-bg)", backdropFilter: "blur(14px)",
          borderBottom: "1px solid var(--border)",
          willChange: "transform",
        }}
      >
        <div
          className="landing-nav-inner"
          style={{
            maxWidth: "min(1800px, 100%)", margin: "0 auto",
            padding: "14px clamp(24px, 5vw, 120px)",
            display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12,
            minHeight: 52,
          }}
        >
          <Link
            href="/"
            onClick={close}
            style={{ display: "flex", alignItems: "center", gap: 8, textDecoration: "none", minWidth: 0, flexShrink: 0 }}
          >
            <img src="/cc-logo.png" alt="CoherentConnect" width={40} height={40} style={{ flexShrink: 0, display: "block", objectFit: "contain" }} />
            <span className="font-display" style={{ fontSize: 15, whiteSpace: "nowrap" }}>
              <span style={{ color: "var(--text)" }}>Coherent</span>
              <span style={{ color: "var(--accent)" }}>Connect</span>
            </span>
          </Link>
          <div
            className="landing-nav-links landing-nav-desktop"
            style={{ display: "flex", alignItems: "center", justifyContent: "flex-end", gap: 20, flex: 1, minWidth: 0 }}
          >
            <a
              href={NAV_ANCHOR.how.href}
              className="nav-link-landing landing-nav-text-link"
              style={TEXT_LINK_STYLE}
              onClick={(e) => handleAnchor(e, "#how")}
            >{NAV_ANCHOR.how.label}</a>
            <a
              href={NAV_ANCHOR.compare.href}
              className="nav-link-landing landing-nav-text-link"
              style={TEXT_LINK_STYLE}
              onClick={(e) => handleAnchor(e, "#compare")}
            >{NAV_ANCHOR.compare.label}</a>
            {NAV_LINKS.map((l) => (
              <Link key={l.id} href={l.href} className="nav-link-landing landing-nav-text-link" style={TEXT_LINK_STYLE}>{l.label}</Link>
            ))}
            <a
              href="https://calendly.com/aditya-jha-coherentmarketinsights/30min"
              target="_blank"
              rel="noopener noreferrer"
              style={{
                display: "inline-flex", alignItems: "center", gap: 6,
                padding: "7px 16px", borderRadius: 8,
                border: "1px solid var(--accent-border)",
                background: "var(--accent-light)",
                color: "var(--accent)", fontSize: 13, fontWeight: 600,
                textDecoration: "none", whiteSpace: "nowrap",
                transition: "background 150ms, border-color 150ms",
              }}
              onMouseEnter={e => { e.currentTarget.style.background = "color-mix(in srgb, var(--accent) 15%, transparent)"; e.currentTarget.style.borderColor = "var(--accent)"; }}
              onMouseLeave={e => { e.currentTarget.style.background = "var(--accent-light)"; e.currentTarget.style.borderColor = "var(--accent-border)"; }}
            >
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
              Book a demo
            </a>
            <OpenAppNavButton />
          </div>

          <div className="landing-nav-mobile-actions" style={{ display: "none", alignItems: "center", gap: 8, flexShrink: 0 }}>
            <button
              type="button"
              ref={burgerRef}
              className="landing-nav-burger"
              aria-expanded={mobileOpen}
              aria-controls={menuId}
              aria-label={mobileOpen ? "Close menu" : "Open menu"}
              onClick={() => setMobileOpen((o) => !o)}
              style={{
                display: "flex", alignItems: "center", justifyContent: "center",
                width: 44, height: 44, borderRadius: 10, border: "1px solid var(--border)",
                background: "var(--surface-raised)", color: "var(--text)", cursor: "pointer",
              }}
            >
              {mobileOpen ? <X size={20} strokeWidth={2.25} /> : <Menu size={20} strokeWidth={2.25} />}
            </button>
          </div>
        </div>

        <style>{/* css */`
        @media (max-width: ${DRAWER_BP}px) {
          .landing-nav-root .landing-nav-inner { padding: 12px 20px !important; min-height: 48px; }
          .landing-nav-root .landing-nav-desktop { display: none !important; }
          .landing-nav-root .landing-nav-mobile-actions { display: flex !important; }
        }
        @media (max-width: 640px) {
          .landing-nav-root .landing-nav-inner { padding: 10px 16px !important; }
        }
        @keyframes landingNavBackdropIn {
          from { opacity: 0; } to { opacity: 1; }
        }
        @keyframes landingNavDrawerIn {
          from { transform: translate3d(100%, 0, 0); }
          to { transform: translate3d(0, 0, 0); }
        }
        @media (prefers-reduced-motion: no-preference) {
          .landing-nav-backdrop { animation: landingNavBackdropIn 0.2s ease-out both; }
          .landing-nav-drawer { animation: landingNavDrawerIn 0.28s cubic-bezier(0.32, 0.72, 0, 1) both; }
        }
        @media (prefers-reduced-motion: reduce) {
          .landing-nav-backdrop, .landing-nav-drawer { animation: none; opacity: 1; transform: none; }
        }
        .landing-nav-drawer-cta { min-height: 44px; }
      `}</style>
      </nav>
      {mobileLayer}
    </>
  )
}
