"use client";
import { useRef, type ReactNode } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";

gsap.registerPlugin(ScrollTrigger);

/**
 * Pins children via ScrollTrigger instead of CSS position:sticky.
 * Required inside ScrollSmootherProvider — transform-based scroll
 * breaks native CSS sticky entirely.
 *
 * endSelector: a CSS selector for the container whose bottom edge
 * marks where the pin should release (e.g. ".legal-grid").
 */
export function StickyScrollPin({
  children,
  top = 80,
  endSelector,
  endPosition = "bottom bottom",
}: {
  children: ReactNode;
  top?: number;
  endSelector?: string;
  endPosition?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useGSAP(() => {
    if (!ref.current) return;
    const endEl = endSelector ? document.querySelector(endSelector) : null;
    const st = ScrollTrigger.create({
      trigger: ref.current,
      pin: true,
      start: `top ${top}px`,
      ...(endEl
        ? {
            endTrigger: endEl,
            end: () => {
              const pinEl = ref.current!;
              const pinHeight = pinEl.offsetHeight;
              const endRect = endEl.getBoundingClientRect();
              const endBottomDoc = endRect.bottom + window.scrollY;
              return endBottomDoc - pinHeight - top;
            },
          }
        : { end: "max" }),
      pinSpacing: false,
    });
    return () => st.kill();
  });

  return <div ref={ref}>{children}</div>;
}
