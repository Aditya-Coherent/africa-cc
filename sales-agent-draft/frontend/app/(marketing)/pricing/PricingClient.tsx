"use client"
import { LandingNav } from "@/components/marketing/landing-nav"
import { SiteFooter } from "@/components/ui/site-footer"
import { ScrollSmootherProvider } from "@/components/marketing/gsap/ScrollSmootherProvider"
import { ScrollReveal } from "@/components/marketing/gsap/ScrollReveal"
import type { ReactNode } from "react"

export function PricingShell({ children }: { children: ReactNode }) {
  return (
    <>
      <LandingNav />
      <ScrollSmootherProvider>
        <ScrollReveal targets={[".section-header", ".card", ".cta-copy", ".reveal-up"]}>
          <div style={{ background: "var(--bg)", minHeight: "100vh", fontFamily: "var(--font-sans)" }}>
            {children}
            <SiteFooter />
          </div>
        </ScrollReveal>
      </ScrollSmootherProvider>
    </>
  )
}
