"use client";

import { useEffect, useRef } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(ScrollTrigger);

const SVG_W = 1440;

function buildPath(ys: number[], h: number): string {
  const n    = ys.length;
  const step = SVG_W / (n - 1);
  let d = `M0,${ys[0].toFixed(2)}`;
  for (let i = 0; i < n - 1; i++) {
    const x0 = i * step, x1 = (i + 1) * step;
    d += ` Q${x0.toFixed(2)},${ys[i].toFixed(2)} ${((x0 + x1) / 2).toFixed(2)},${((ys[i] + ys[i + 1]) / 2).toFixed(2)}`;
  }
  d += ` Q${((n - 2) * step).toFixed(2)},${ys[n - 2].toFixed(2)} ${SVG_W},${ys[n - 1].toFixed(2)}`;
  d += ` L${SVG_W},${h} L0,${h} Z`;
  return d;
}

export function BounceWave({
  fill,
  height = 44,
}: {
  fill: string;
  variant?: string;
  height?: number;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const svgRef  = useRef<SVGSVGElement>(null);

  useEffect(() => {
    const pathEl = svgRef.current?.querySelector("path");
    if (!pathEl) return;

    const N         = 14;
    const REST_Y    = height * 0.5;
    const STIFFNESS = 0.08;
    const COUPLING  = 0.02;
    const DAMPING   = 0.72;
    const MAX_DEF   = height * 0.32;

    const pos = Array<number>(N).fill(REST_Y);
    const vel = Array<number>(N).fill(0);

    pathEl.setAttribute("d", buildPath(pos, height));

    const tick = gsap.ticker.add(() => {
      pos[0]     = REST_Y;
      pos[N - 1] = REST_Y;
      vel[0]     = 0;
      vel[N - 1] = 0;

      for (let i = 1; i < N - 1; i++) {
        const restoring = (REST_Y - pos[i]) * STIFFNESS;
        const coupling  = ((pos[i - 1] + pos[i + 1]) * 0.5 - pos[i]) * COUPLING;
        vel[i] = (vel[i] + restoring + coupling) * DAMPING;

        const next = pos[i] + vel[i];
        if ((pos[i] - REST_Y) !== 0 && Math.sign(next - REST_Y) !== Math.sign(pos[i] - REST_Y)) {
          pos[i] = REST_Y;
          vel[i] = 0;
        } else {
          pos[i] = Math.max(REST_Y - MAX_DEF, Math.min(REST_Y + MAX_DEF, next));
        }
      }

      pathEl.setAttribute("d", buildPath(pos, height));
    });

    // Fire as soon as the element is within the viewport (not 20% below)
    const st = ScrollTrigger.create({
      trigger: wrapRef.current!,
      start: "top bottom",
      end: "bottom top",
      onUpdate(self) {
        const rawVel = self.getVelocity();
        if (Math.abs(rawVel) < 15) return;
        const impulse = rawVel / 80;
        for (let i = 1; i < N - 1; i++) {
          const w = Math.sin((i / (N - 1)) * Math.PI);
          vel[i] += impulse * w;
        }
      },
    });

    return () => {
      gsap.ticker.remove(tick);
      st.kill();
    };
  }, [height]);

  return (
    <div
      ref={wrapRef}
      style={{
        position: "absolute",
        bottom: 0,
        left: 0,
        right: 0,
        lineHeight: 0,
        pointerEvents: "none",
        zIndex: 2,
      }}
    >
      <svg
        ref={svgRef}
        viewBox={`0 0 ${SVG_W} ${height}`}
        xmlns="http://www.w3.org/2000/svg"
        preserveAspectRatio="none"
        style={{ display: "block", width: "100%", height }}
      >
        <path fill={fill} />
      </svg>
    </div>
  );
}
