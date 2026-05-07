"use client"

import { useEffect, useRef, type ReactNode } from "react"
import { gsap } from "gsap"
import { ScrollTrigger } from "gsap/ScrollTrigger"

gsap.registerPlugin(ScrollTrigger)

type Selector =
  | string
  | { selector: string; y?: number; stagger?: number; duration?: number; start?: string; scale?: number; x?: number }

export function ScrollReveal({
  children,
  targets = [
    ".section-header",
    { selector: ".card", y: 36, stagger: 0.08 },
    ".cta-copy",
    ".reveal-up",
  ],
}: {
  children: ReactNode
  targets?: Selector[]
}) {
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!wrapRef.current) return
    if (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return

    const ctx = gsap.context(() => {
      for (const t of targets) {
        const cfg = typeof t === "string" ? { selector: t } : t
        const els = gsap.utils.toArray<Element>(cfg.selector)
        if (!els.length) continue

        if (cfg.stagger && els.length > 1) {
          gsap.fromTo(
            els,
            { opacity: 0, y: cfg.y ?? 36, x: cfg.x ?? 0, scale: cfg.scale ?? 1 },
            {
              opacity: 1,
              y: 0,
              x: 0,
              scale: 1,
              duration: cfg.duration ?? 0.65,
              stagger: cfg.stagger,
              ease: "power3.out",
              scrollTrigger: { trigger: els[0] as Element, start: cfg.start ?? "top 82%" },
            },
          )
        } else {
          els.forEach((el) => {
            gsap.fromTo(
              el,
              { opacity: 0, y: cfg.y ?? 32, x: cfg.x ?? 0, scale: cfg.scale ?? 1 },
              {
                opacity: 1,
                y: 0,
                x: 0,
                scale: 1,
                duration: cfg.duration ?? 0.7,
                ease: "power3.out",
                scrollTrigger: { trigger: el, start: cfg.start ?? "top 82%" },
              },
            )
          })
        }
      }
    }, wrapRef)

    return () => ctx.revert()
  }, [targets])

  return <div ref={wrapRef}>{children}</div>
}
