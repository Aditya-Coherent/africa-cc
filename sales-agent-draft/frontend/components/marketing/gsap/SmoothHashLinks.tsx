"use client";
import { useEffect } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { ScrollSmoother } from "gsap/ScrollSmoother";

gsap.registerPlugin(ScrollTrigger, ScrollSmoother);

/**
 * Intercepts hash-anchor clicks and routes them through ScrollSmoother
 * so TOC links don't cause a jarring native-scroll jump.
 * Render once anywhere inside a ScrollSmootherProvider tree.
 */
export function SmoothHashLinks() {
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      const a = (e.target as HTMLElement).closest("a");
      if (!a) return;
      const href = a.getAttribute("href");
      if (!href?.startsWith("#")) return;
      const target = document.getElementById(href.slice(1));
      if (!target) return;
      const smoother = ScrollSmoother.get();
      if (!smoother) return;
      e.preventDefault();
      smoother.scrollTo(target, true, "top 90px");
    };
    document.addEventListener("click", handler);
    return () => document.removeEventListener("click", handler);
  }, []);
  return null;
}
