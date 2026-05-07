"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { TrendsMap } from "./TrendsMap";

interface PublicTrend {
  id: number;
  title: string;
  summary: string;
  severity: string;
  industries: string[];
  keywords: string[];
  articles: number;
  source_links: unknown[];
  created_at: string | null;
}

interface EnrichedTrend extends PublicTrend { city: string }

const SEV_COLOR: Record<string, string> = {
  high:   "#C8543A",
  medium: "var(--accent)",
  low:    "#4A9A72",
};

const KNOWN_CITIES = [
  "Nairobi","Lagos","Johannesburg","Cape Town","Accra","Cairo","Casablanca",
  "Kampala","Dar es Salaam","Kigali","Addis Ababa","Abidjan","Dakar",
  "Lusaka","Harare","Maputo","Gaborone","Windhoek","Durban","Pretoria",
  "Port Elizabeth","Kumasi","Ibadan","Abuja","Kano","Mombasa","Zanzibar",
];

const INDUSTRY_CITY: Record<string, string> = {
  "Printing":              "Johannesburg",
  "printing industry":     "Johannesburg",
  "Packaging":             "Johannesburg",
  "Packaging Manufacturing":"Johannesburg",
  "SaaS":                  "Nairobi",
  "Fintech":               "Lagos",
  "FinTech":               "Lagos",
  "Financial Services":    "Lagos",
  "Banking & Finance":     "Lagos",
  "Mobile Money":          "Nairobi",
  "Telecom":               "Lagos",
  "IT Services":           "Nairobi",
  "E-Commerce":            "Lagos",
  "Retail":                "Johannesburg",
  "Logistics":             "Nairobi",
  "Healthcare":            "Nairobi",
  "Pharma & Healthcare":   "Cairo",
  "Agriculture":           "Accra",
  "Agritech":              "Nairobi",
  "Energy":                "Cape Town",
  "Renewable Energy":      "Cape Town",
  "Mining":                "Johannesburg",
  "Manufacturing":         "Johannesburg",
  "Media & Entertainment": "Lagos",
  "Education & Edtech":    "Nairobi",
};

// Deterministic spread fallback — gives every trend a city even if industry is unmapped
const SPREAD_CITIES = [
  "Johannesburg","Nairobi","Lagos","Cape Town","Accra",
  "Cairo","Kampala","Dar es Salaam","Kigali","Abidjan",
  "Dakar","Pretoria","Durban","Mombasa","Abuja",
];

function assignCity(t: PublicTrend, idx: number): string {
  const haystack = `${t.title} ${t.summary} ${(t.keywords || []).join(" ")}`;
  const lower = haystack.toLowerCase();
  for (const city of KNOWN_CITIES) {
    if (lower.includes(city.toLowerCase())) return city;
  }
  for (const ind of (t.industries || [])) {
    const mapped = INDUSTRY_CITY[ind] ?? INDUSTRY_CITY[ind.trim()];
    if (mapped) return mapped;
  }
  return SPREAD_CITIES[idx % SPREAD_CITIES.length];
}

async function fetchTrends(): Promise<EnrichedTrend[]> {
  try {
    const res = await fetch("/api/proxy/api/v1/pipeline/public-trends?limit=25", { cache: "no-store" });
    if (res.ok) {
      const data = await res.json() as { trends: PublicTrend[] };
      if (data.trends?.length) return data.trends.map((t, i) => ({ ...t, city: assignCity(t, i) }));
    }
  } catch { /* fall through */ }
  try {
    const res = await fetch("/api/proxy/api/v1/pipeline/globe-signals", { cache: "no-store" });
    if (res.ok) {
      const data = await res.json() as {
        signals: Array<{
          city: string; trend_title: string; headline: string; severity: string;
          articles: number; industries: string[]; source_links: unknown[]; count: number;
        }>;
      };
      if (data.signals?.length) {
        return data.signals.map((s, i) => ({
          id: i, title: s.headline || s.trend_title,
          summary: `${s.count} companies identified · ${s.city}`,
          severity: s.severity || "medium", industries: s.industries || [],
          keywords: [s.city], articles: s.articles ?? s.count,
          source_links: s.source_links || [], created_at: null,
          city: s.city || SPREAD_CITIES[i % SPREAD_CITIES.length],
        }));
      }
    }
  } catch { /* fall through */ }
  return [];
}

const NUM_SLOTS = 10; // 5 left + 5 right
const FADE_MS   = 350;

export function TrendsSection() {
  const [trends, setTrends]               = useState<EnrichedTrend[] | null>(null);
  const [slotIndices, setSlotIndices]     = useState<number[]>([]);
  const [slotOpacities, setSlotOpacities] = useState<number[]>(Array(NUM_SLOTS).fill(1));
  const [focusCity, setFocusCity]         = useState<string | null>(null);
  const hoveredSlotRef = useRef<number | null>(null);
  const timersRef      = useRef<number[]>([]);
  const gridRef = useRef<HTMLDivElement>(null);
  const [connectors, setConnectors] = useState<Array<{slotI: number; city: string; path: string}>>([]);

  useEffect(() => {
    let alive = true;
    fetchTrends().then((t) => { if (alive) setTrends(t); });
    return () => { alive = false; };
  }, []);

  // Per-slot independent cycling — each card fades on its own random timer
  useEffect(() => {
    if (!trends?.length) return;
    const n = trends.length;
    const initial = Array.from({ length: NUM_SLOTS }, (_, i) => (i * 3) % n);
    setSlotIndices(initial);
    setSlotOpacities(Array(NUM_SLOTS).fill(1));

    const scheduleNext = (slotI: number): number => {
      const delay = 4000 + Math.random() * 4000; // 4–8 s per slot
      return window.setTimeout(() => {
        if (hoveredSlotRef.current === slotI) {
          timersRef.current[slotI] = scheduleNext(slotI); // frozen — reschedule
          return;
        }
        setSlotOpacities((prev) => { const a = [...prev]; a[slotI] = 0; return a; });
        window.setTimeout(() => {
          setSlotIndices((prev) => { const a = [...prev]; a[slotI] = (a[slotI] + NUM_SLOTS) % n; return a; });
          setSlotOpacities((prev) => { const a = [...prev]; a[slotI] = 1; return a; });
          timersRef.current[slotI] = scheduleNext(slotI);
        }, FADE_MS);
      }, delay);
    };

    timersRef.current.forEach((t) => window.clearTimeout(t));
    timersRef.current = Array.from({ length: NUM_SLOTS }, (_, i) => scheduleNext(i));
    return () => { timersRef.current.forEach((t) => window.clearTimeout(t)); };
  }, [trends]);

  const activeCities = useMemo(() => {
    if (!trends?.length || !slotIndices.length) return [];
    return [...new Set(slotIndices.map((i) => trends[i]?.city).filter((c): c is string => !!c))];
  }, [trends, slotIndices]);

  const handleHover = useCallback((slotI: number | null, city: string | null) => {
    hoveredSlotRef.current = slotI;
    setFocusCity(city);
  }, []);

  // Measure all card→pin connectors after slots settle
  const measureAll = useCallback(() => {
    const grid = gridRef.current;
    if (!grid) return;
    const gridRect = grid.getBoundingClientRect();
    const results: Array<{slotI: number; city: string; path: string}> = [];
    grid.querySelectorAll<HTMLElement>("[data-card-slot]").forEach((card) => {
      const slotI = Number(card.getAttribute("data-card-slot"));
      const city  = card.getAttribute("data-card-city") ?? "";
      const pin   = Array.from(grid.querySelectorAll<HTMLElement>("[data-pin-city]"))
        .find(el => el.getAttribute("data-pin-city")?.toLowerCase() === city.toLowerCase());
      if (!pin) return;
      const cr = card.getBoundingClientRect();
      const pr = pin.getBoundingClientRect();
      if (!cr.width || !pr.width) return;
      const isLeft = slotI < 5;
      const cx = (isLeft ? cr.right : cr.left) - gridRect.left;
      const cy = cr.top + cr.height / 2 - gridRect.top;
      const px = pr.left + pr.width / 2 - gridRect.left;
      const py = pr.top  + pr.height / 2 - gridRect.top;
      const dx   = Math.abs(px - cx);
      const ctrl = Math.max(60, dx * 0.55);
      const c1x  = isLeft ? cx + ctrl : cx - ctrl;
      const c2x  = isLeft ? px - ctrl : px + ctrl;
      results.push({ slotI, city, path: `M ${cx} ${cy} C ${c1x} ${cy}, ${c2x} ${py}, ${px} ${py}` });
    });
    setConnectors(results);
  }, []);

  useLayoutEffect(() => {
    const t1 = window.setTimeout(measureAll, 120);
    const t2 = window.setTimeout(measureAll, 500);
    return () => { window.clearTimeout(t1); window.clearTimeout(t2); };
  }, [slotIndices, measureAll]);

  const todayLabel = new Date().toLocaleDateString("en-IN", {
    weekday: "long", day: "2-digit", month: "long",
  });

  return (
    <section id="india-trends" style={{ padding: "96px 0 120px", background: "var(--bg)", position: "relative" }}>
      <div style={{ maxWidth: "min(1800px, 100%)", margin: "0 auto", padding: "0 clamp(24px, 5vw, 120px)" }}>

        <div style={{ textAlign: "center", marginBottom: 56 }}>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "4px 10px", borderRadius: 999, border: "1px solid rgba(176,112,48,0.25)", background: "var(--accent-light)", marginBottom: 20 }}>
            <span style={{ width: 6, height: 6, borderRadius: "50%", background: "var(--accent)", display: "inline-block", animation: "pulse-dot 1.5s ease-in-out infinite" }} />
            <span style={{ fontSize: 11, color: "var(--accent)", fontWeight: 600, letterSpacing: "0.08em" }}>LIVE · INDIA · {todayLabel.toUpperCase()}</span>
          </div>
          <h2 className="font-display" style={{ fontSize: "clamp(32px, 4vw, 52px)", color: "var(--text)", letterSpacing: "-0.03em", lineHeight: 1.1, margin: 0 }}>
            The right signal,<br />
            <span style={{ color: "var(--accent)" }}>at the right time</span>
          </h2>
          <p style={{ maxWidth: 600, margin: "20px auto 0", fontSize: 15, color: "var(--text-secondary)", lineHeight: 1.8 }}>
            Every card is a real market signal from the latest autonomous run — funding, hiring, expansion, regulation.
            Hover a card to see exactly where it&apos;s happening.
          </p>
        </div>

        {/* 3-col grid */}
        <div ref={gridRef} className="trends-grid" style={{
          display: "grid",
          gridTemplateColumns: "minmax(0, 1fr) minmax(0, 2.4fr) minmax(0, 1fr)",
          gap: 24, alignItems: "center", position: "relative",
        }}>
          {/* Dotted bezier connectors — faint always, bright on hover */}
          {connectors.length > 0 && (
            <svg aria-hidden style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none", zIndex: 5, overflow: "visible" }}>
              <defs>
                <filter id="conn-glow" x="-80%" y="-80%" width="260%" height="260%">
                  <feGaussianBlur stdDeviation="2.5" result="b" />
                  <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
                </filter>
              </defs>
              {connectors.map((c) => {
                const focused = !!focusCity && focusCity.toLowerCase() === c.city.toLowerCase();
                const cx0 = Number(c.path.match(/^M ([\d.]+)/)?.[1] ?? 0);
                const cy0 = Number(c.path.match(/^M [\d.]+ ([\d.]+)/)?.[1] ?? 0);
                return (
                  <g key={c.slotI}>
                    {/* Soft halo under the dots — lifts them off both light and dark backgrounds */}
                    <path d={c.path} fill="none" stroke="var(--accent)"
                      strokeWidth={focused ? 5 : 3.5}
                      strokeLinecap="round"
                      opacity={focused ? 0.18 : 0.08} />
                    <path d={c.path} fill="none" stroke="var(--accent)"
                      strokeWidth={focused ? 1.8 : 1.2}
                      strokeDasharray={focused ? "4 7" : "1.5 6"}
                      strokeLinecap="round"
                      opacity={focused ? 0.95 : 0.22}
                      filter={focused ? "url(#conn-glow)" : undefined}
                      style={focused ? { animation: "conn-dash 1.2s linear infinite" } : undefined} />
                    <circle cx={cx0} cy={cy0}
                      r={focused ? 4 : 2.4}
                      fill="var(--accent)"
                      opacity={focused ? 1 : 0.28}
                      filter={focused ? "url(#conn-glow)" : undefined} />
                    <circle cx={cx0} cy={cy0}
                      r={focused ? 7 : 4}
                      fill="none"
                      stroke="var(--accent)"
                      strokeWidth={1}
                      opacity={focused ? 0.4 : 0.12} />
                  </g>
                );
              })}
            </svg>
          )}

          {/* LEFT column — slots 0–4 */}
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {trends === null
              ? Array.from({ length: 5 }).map((_, i) => <SkeletonCard key={i} delay={i * 0.08} />)
              : [0, 1, 2, 3, 4].map((slotI) => {
                  const t = slotIndices.length ? trends[slotIndices[slotI]] : undefined;
                  if (!t) return <SkeletonCard key={slotI} delay={0} />;
                  return (
                    <TrendCard
                      key={slotI}
                      slotI={slotI}
                      trend={t}
                      side="left"
                      opacity={slotOpacities[slotI] ?? 1}
                      focusCity={focusCity}
                      onHover={() => handleHover(slotI, t.city)}
                      onLeave={() => handleHover(null, null)}
                    />
                  );
                })}
          </div>

          {/* Center — India map */}
          <div className="trends-map-wrap" style={{ display: "flex", alignItems: "center", justifyContent: "center" }}>
            <TrendsMap
              activeCities={activeCities}
              focusCity={focusCity}
              onPinHover={(city) => handleHover(null, city)}
            />
          </div>

          {/* RIGHT column — slots 5–9 */}
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {trends === null
              ? Array.from({ length: 5 }).map((_, i) => <SkeletonCard key={i} delay={i * 0.08} />)
              : [5, 6, 7, 8, 9].map((slotI) => {
                  const t = slotIndices.length ? trends[slotIndices[slotI]] : undefined;
                  if (!t) return <SkeletonCard key={slotI} delay={0} />;
                  return (
                    <TrendCard
                      key={slotI}
                      slotI={slotI}
                      trend={t}
                      side="right"
                      opacity={slotOpacities[slotI] ?? 1}
                      focusCity={focusCity}
                      onHover={() => handleHover(slotI, t.city)}
                      onLeave={() => handleHover(null, null)}
                    />
                  );
                })}
          </div>
        </div>
      </div>

      <style>{`
        @keyframes trends-skeleton {
          0%, 100% { background-position: 200% 0; }
          50%       { background-position: -50% 0; }
        }
        @keyframes conn-dash {
          from { stroke-dashoffset: 0; }
          to   { stroke-dashoffset: -44; }
        }
        @media (max-width: 1024px) {
          #india-trends .trends-grid { grid-template-columns: 1fr !important; gap: 32px !important; }
        }
      `}</style>
    </section>
  );
}

function SkeletonCard({ delay }: { delay: number }) {
  return (
    <div style={{
      height: 90, borderRadius: 12,
      background: "linear-gradient(110deg, var(--surface-raised) 30%, color-mix(in srgb, var(--accent-light) 50%, var(--surface-raised)) 50%, var(--surface-raised) 70%)",
      backgroundSize: "200% 100%", border: "1px solid var(--border)",
      animation: `trends-skeleton 1.6s ease-in-out ${delay}s infinite`,
    }} />
  );
}

function TrendCard({ trend: t, side, slotI, opacity, focusCity, onHover, onLeave }: {
  trend: EnrichedTrend;
  side: "left" | "right";
  slotI: number;
  opacity: number;
  focusCity: string | null;
  onHover: () => void;
  onLeave: () => void;
}) {
  const sev        = (t.severity || "medium").toLowerCase();
  const color      = SEV_COLOR[sev] ?? SEV_COLOR.medium;
  const primaryInd = (t.industries || [])[0] || "Signal";
  const isFocused  = focusCity?.toLowerCase() === t.city.toLowerCase();

  return (
    <article
      data-card-id={String(t.id)}
      data-card-city={t.city}
      data-card-slot={slotI}
      data-side={side}
      onMouseEnter={onHover}
      onMouseLeave={onLeave}
      style={{
        border: `1px solid ${isFocused ? "var(--accent)" : "var(--border)"}`,
        borderRadius: 12, background: "var(--surface)",
        padding: "11px 13px",
        display: "flex", flexDirection: "column", gap: 5,
        opacity,
        transition: `opacity ${FADE_MS}ms ease, border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease`,
        boxShadow: isFocused ? "0 4px 20px -8px rgba(176,112,48,0.55)" : "none",
        transform: isFocused ? "scale(1.018)" : "scale(1)",
        cursor: "pointer",
      }}
    >
      <header style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: 9, color: "var(--text-muted)", letterSpacing: "0.07em", fontWeight: 700 }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
          <span style={{ width: 5, height: 5, borderRadius: "50%", background: color, flexShrink: 0, display: "inline-block" }} />
          {primaryInd.toUpperCase().slice(0, 16)}
        </span>
        <span style={{ color: isFocused ? "var(--accent)" : "var(--text-muted)", fontWeight: 700, transition: "color 0.2s ease" }}>
          {t.city.toUpperCase()}
        </span>
      </header>
      <h3 style={{ fontSize: 12.5, fontWeight: 700, color: "var(--text)", lineHeight: 1.38, margin: 0, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
        {t.title}
      </h3>
      {t.summary && (
        <p style={{ fontSize: 10.5, color: "var(--text-secondary)", lineHeight: 1.5, margin: 0, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
          {t.summary}
        </p>
      )}
    </article>
  );
}
