"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */

import { useEffect, useLayoutEffect, useRef, useState, useCallback } from "react";
import styles from "./MarketIntelMap.module.css";
import {
  REGIONS, DEMO_CITIES,
  classifyTrend, sevClass,
  type CityDef, type PublicTrend, type Severity,
} from "./regions";

// Dynamic geocoder — resolves any place name (city, state, country) to lat/lng
// via Nominatim (OpenStreetMap, free, no API key). Cached in localStorage so we
// don't rate-limit the user. Static seed = the 7 canonical metros so the map
// has dots instantly while distant geocodes resolve in the background.
const CITY_COORDS: Record<string, { lng: number; lat: number; label: string }> = {};
for (const c of DEMO_CITIES) {
  CITY_COORDS[c.label.toLowerCase()] = { lng: c.lng, lat: c.lat, label: c.label };
}

const GEO_CACHE_KEY = "mim_geocache_v1";
type GeoEntry = { lng: number; lat: number; label: string } | null;

function loadGeoCache(): Record<string, GeoEntry> {
  if (typeof window === "undefined") return {};
  try {
    const raw = localStorage.getItem(GEO_CACHE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch { return {}; }
}
function saveGeoCache(cache: Record<string, GeoEntry>) {
  if (typeof window === "undefined") return;
  try { localStorage.setItem(GEO_CACHE_KEY, JSON.stringify(cache)); } catch { /* quota */ }
}

// India-only: restrict Nominatim to country=in so foreign places never resolve.
async function geocode(place: string, hintState: string): Promise<GeoEntry> {
  const query = hintState ? `${place}, ${hintState}, India` : `${place}, India`;
  const url = `https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=in&q=${encodeURIComponent(query)}`;
  try {
    const res = await fetch(url, { headers: { "Accept": "application/json" } });
    if (!res.ok) return null;
    const arr = await res.json();
    if (!Array.isArray(arr) || !arr.length) return null;
    const r = arr[0];
    return { lng: parseFloat(r.lon), lat: parseFloat(r.lat), label: place };
  } catch { return null; }
}

// Cheap upstream filter — drop entries whose state is clearly non-India.
const NON_INDIA_HINTS = new Set([
  "vietnam", "china", "usa", "us", "united states", "uk", "united kingdom",
  "japan", "korea", "south korea", "germany", "france", "singapore",
  "indonesia", "thailand", "malaysia", "philippines", "australia", "canada",
  "uae", "united arab emirates", "saudi arabia", "qatar", "russia", "brazil",
  "mexico", "spain", "italy", "netherlands", "switzerland", "sweden",
]);

const SOURCE_MAP: Array<[RegExp, string]> = [
  [/economictimes|economic[-.]times|\bet\b/i, "Economic Times"],
  [/livemint|\bmint\b/i, "Mint"],
  [/business[-.\s]?standard|bsindia/i, "Business Standard"],
  [/techcircle/i, "TechCircle"],
  [/inc42/i, "Inc42"],
  [/moneycontrol/i, "Moneycontrol"],
  [/cnbctv18|\bcnbc\b/i, "CNBC TV18"],
  [/bloomberg/i, "Bloomberg"],
  [/reuters/i, "Reuters"],
  [/yourstory/i, "YourStory"],
  [/financial[-.\s]?express/i, "Financial Express"],
  [/ndtv/i, "NDTV"],
  [/the[-.\s]?hindu/i, "The Hindu"],
  [/hindustan[-.\s]?times/i, "Hindustan Times"],
  [/entrackr/i, "Entrackr"],
  [/vccircle/i, "VCCircle"],
  [/dealstreetasia/i, "DealStreetAsia"],
];

function prettifySource(url?: string): string {
  if (!url) return "";
  for (const [rx, name] of SOURCE_MAP) if (rx.test(url)) return name;
  try {
    const u = new URL(url);
    const host = u.hostname.replace(/^www\./, "").split(".")[0];
    return host.replace(/^\w/, ch => ch.toUpperCase());
  } catch { return ""; }
}

/** Normalise city names so map dots match backend payloads (Bangalore vs Bengaluru, etc.). */
const CITY_CANON: Record<string, string> = {
  bangalore: "bengaluru",
  bengaluru: "bengaluru",
  bombay: "mumbai",
  calcutta: "kolkata",
  "new delhi": "delhi",
  "navi mumbai": "mumbai",
  thane: "mumbai",
};

function canonCityLabel(name: string): string {
  const t = name.trim().toLowerCase().replace(/\s+/g, " ");
  return CITY_CANON[t] || t;
}

/** First trend that cites this city, or whose classified region primary matches the dot. */
function trendIndexForCityMarker(label: string, list: PublicTrend[]): number {
  const norm = canonCityLabel(label);
  if (!norm) return -1;
  for (let i = 0; i < list.length; i++) {
    const tr = list[i];
    for (const ci of tr.cities || []) {
      const nm = (ci?.name || "").trim();
      if (nm && canonCityLabel(nm) === norm) return i;
    }
    for (const co of (tr as { companies?: { city?: string }[] }).companies || []) {
      const ct = (co?.city || "").trim();
      if (ct && canonCityLabel(ct) === norm) return i;
    }
  }
  for (let i = 0; i < list.length; i++) {
    const rid = classifyTrend(list[i]);
    const r = REGIONS.find((x) => x.id === rid);
    if (r && canonCityLabel(r.primaryCity) === norm) return i;
  }
  return -1;
}

/** Map click lat/lng → nearest editorial region hub, then first trend classified to that scene (else nearest city dot). */
function trendIndexForGeoPoint(lat: number, lng: number, list: PublicTrend[], cities: CityDef[]): number {
  if (!list.length) return -1;
  let bestR = REGIONS[0];
  let bestD = Infinity;
  for (const r of REGIONS) {
    const c = r.flat.center;
    const d = (c.longitude - lng) ** 2 + (c.latitude - lat) ** 2;
    if (d < bestD) {
      bestD = d;
      bestR = r;
    }
  }
  const rid = bestR.id;
  let idx = list.findIndex((t) => classifyTrend(t) === rid);
  if (idx >= 0) return idx;
  const pool = cities.length ? cities : DEMO_CITIES;
  let near = pool[0];
  bestD = Infinity;
  for (const cc of pool) {
    const d = (cc.lng - lng) ** 2 + (cc.lat - lat) ** 2;
    if (d < bestD) {
      bestD = d;
      near = cc;
    }
  }
  const j = trendIndexForCityMarker(near.label, list);
  return j >= 0 ? j : 0;
}

/** One map point per trend — each dot carries `trendIndex` for direct picks. */
type TrendMapPlot = {
  lng: number;
  lat: number;
  label: string;
  count: number;
  trendIndex: number;
};

function lookupCityCoords(rawLabel: string, pool: CityDef[]): { lng: number; lat: number } | null {
  const n = canonCityLabel(rawLabel);
  const seed = CITY_COORDS[n] ?? CITY_COORDS[rawLabel.trim().toLowerCase()];
  if (seed) return { lng: seed.lng, lat: seed.lat };
  const hit = pool.find((c) => canonCityLabel(c.label) === n);
  if (hit) return { lng: hit.lng, lat: hit.lat };
  return null;
}

function coordsForTrend(t: PublicTrend, pool: CityDef[]): Omit<TrendMapPlot, "trendIndex"> | null {
  for (const ci of t.cities || []) {
    const name = (ci?.name || "").trim();
    if (!name) continue;
    const pt = lookupCityCoords(name, pool);
    if (pt) {
      return {
        lng: pt.lng,
        lat: pt.lat,
        label: name,
        count: Math.max(1, ci.count || 1),
      };
    }
  }
  for (const co of (t as { companies?: { city?: string }[] }).companies || []) {
    const name = (co?.city || "").trim();
    if (!name) continue;
    const pt = lookupCityCoords(name, pool);
    if (pt) return { lng: pt.lng, lat: pt.lat, label: name, count: 1 };
  }
  const r = REGIONS.find((x) => x.id === classifyTrend(t));
  if (!r) return null;
  const pt = lookupCityCoords(r.primaryCity, pool);
  if (pt) {
    return {
      lng: pt.lng,
      lat: pt.lat,
      label: r.primaryCity,
      count: Math.max(3, t.articles || 3),
    };
  }
  return null;
}

/** Nudge overlapping trend dots so stacked cities stay individually tappable. */
function spreadOverlappingPlots(plots: TrendMapPlot[]): TrendMapPlot[] {
  const seen = new Map<string, number>();
  return plots.map((p) => {
    const k = `${p.lng.toFixed(3)},${p.lat.toFixed(3)}`;
    const slot = (seen.get(k) || 0) + 1;
    seen.set(k, slot);
    if (slot === 1) return { ...p };
    const ring = Math.floor((slot - 2) / 8) + 1;
    const step = (slot - 2) % 8;
    const ang = (step / 8) * Math.PI * 2;
    const r = 0.042 * ring;
    return {
      ...p,
      lng: p.lng + Math.cos(ang) * r,
      lat: p.lat + Math.sin(ang) * r * 0.88,
    };
  });
}

function buildTrendMapPlots(list: PublicTrend[], pool: CityDef[]): TrendMapPlot[] {
  const raw: TrendMapPlot[] = [];
  for (let i = 0; i < list.length; i++) {
    const c = coordsForTrend(list[i], pool);
    if (!c) continue;
    raw.push({ ...c, trendIndex: i });
  }
  return spreadOverlappingPlots(raw);
}

const C_LIGHT = { AMBER: 0xB07030, VEIL: 0xF8F7F2, SURF: 0xF2F1EB, OCEAN: 0xE8DCCA, BORDER: 0xB07030, DARK: 0x18170F, TOOLTIP_BG: 0xffffff, CITY_BG: 0xffffff, INDIA_FILL: 0xB07030, INDIA_FILL_OP: 0.32, COUNTRY_FILL: 0xF2F1EB, GRAT_OP: 0.06 } as const;
const C_DARK  = { AMBER: 0xD4923F, VEIL: 0x0E0D09, SURF: 0x1C1B13, OCEAN: 0x131209, BORDER: 0xD4923F, DARK: 0xF5EFE0, TOOLTIP_BG: 0x1E1D15, CITY_BG: 0x1E1D15, INDIA_FILL: 0xD4923F, INDIA_FILL_OP: 0.55, COUNTRY_FILL: 0x232218, GRAT_OP: 0.10 } as const;
function getC() { return (typeof document !== "undefined" && document.documentElement.classList.contains("dark")) ? C_DARK : C_LIGHT; }

type ChartRefs = {
  root: any; chart: any; polySeries: any;
  sigSeries: any; bgSeries: any;
};

const EASE_MS  = 900;
const CYCLE_MS = 7000;
const FADE_MS  = 320;
/** After a map dot / region pick we pause briefly, then resume auto-advance. */
const MAP_PICK_RESUME_MS = 2800;

export function MarketIntelMap() {
  const stageRef          = useRef<HTMLElement | null>(null);
  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const refsRef           = useRef<ChartRefs | null>(null);
  const isGlobeRef        = useRef<boolean>(true);
  const cycleTimerRef     = useRef<number | null>(null);
  const fadeTimerRef      = useRef<number | null>(null);
  const progRafRef        = useRef<number | null>(null);
  const cycleStartRef     = useRef<number | null>(null);
  /** Seeded metros so the map never renders empty while fetch / geocode runs. */
  const citySigsRef       = useRef<CityDef[]>(DEMO_CITIES.slice(0, 8).map((c) => ({ ...c })));
  const trendIdxRef       = useRef<number>(0);
  const trendsLenRef      = useRef<number>(0);
  const lastSceneRef      = useRef<number>(-1);
  const trendsRef         = useRef<PublicTrend[]>([]);
  const paintMapMarkersRef = useRef<() => void>(() => {});
  const markerPickRef     = useRef<(arg: number | string) => void>(() => {});
  const regionPickRef     = useRef<(lat: number, lng: number) => void>(() => {});
  /** Shared debounce so marker + land clicks don’t double-fire one gesture. */
  const mapPickThrottleRef = useRef(0);
  const pausedRef                   = useRef(false);
  const autoResumeAfterPickRef      = useRef<number | null>(null);

  const [paused, setPaused]           = useState(false);
  const [isGlobe, setIsGlobe]         = useState(true);
  const [progPct, setProgPct]         = useState(0);
  const [trends, setTrends]           = useState<PublicTrend[]>([]);
  const [trendIdx, setTrendIdx]       = useState(0);
  const [cardOpacity, setCardOpacity] = useState(1);
  const [, forceRender]               = useState(0);

  useEffect(() => {
    trendsLenRef.current = trends.length;
  }, [trends.length]);

  useEffect(() => {
    trendsRef.current = trends;
  }, [trends]);

  useEffect(() => () => {
    if (autoResumeAfterPickRef.current != null) {
      window.clearTimeout(autoResumeAfterPickRef.current);
      autoResumeAfterPickRef.current = null;
    }
  }, []);

  const activeTrend = trends[trendIdx];
  const sceneIdx = activeTrend
    ? Math.max(0, REGIONS.findIndex(r => r.id === classifyTrend(activeTrend)))
    : 0;
  const activeSev: Severity = activeTrend ? sevClass(activeTrend.severity) : "md";
  const activeSource = activeTrend?.source_links?.[0]
    ? prettifySource(activeTrend.source_links[0])
    : "";
  const activeIndustry = activeTrend?.industries?.[0] || REGIONS[sceneIdx].label;
  // Pill shows places that actually got plotted (so we never advertise a city
  // the user can't see as a dot). If foreign, append country in parentheses.
  const activeCityList = (() => {
    const plotted = new Set(citySigsRef.current.map(c => c.label.toLowerCase()));
    const out: string[] = [];
    for (const c of activeTrend?.cities || []) {
      const name = (c?.name || "").trim();
      if (!name || !plotted.has(name.toLowerCase())) continue;
      const state = ((c as any).state || "").trim();
      const isForeign = state && state.toLowerCase() !== "india";
      out.push(isForeign ? `${name} (${state})` : name);
      if (out.length >= 2) break;
    }
    return out;
  })();

  // ── Focus a scene's region (globe rotate / flat zoom) ──────────────
  const focusScene = useCallback((i: number, animate = true) => {
    const r = REGIONS[i];
    const refs = refsRef.current;
    if (!refs) return;
    const { chart, sigSeries } = refs;

    if (isGlobeRef.current) {
      chart.animate({ key: "rotationX", to: r.globe.rotX, duration: animate ? EASE_MS : 0 });
      chart.animate({ key: "rotationY", to: r.globe.rotY, duration: animate ? EASE_MS : 0 });
    } else {
      chart.zoomToGeoPoint(r.flat.center, r.flat.zoom, true, animate ? EASE_MS : 0);
      chart.set("homeGeoPoint", r.flat.center);
      chart.set("homeZoomLevel", r.flat.zoom);
    }

    if (sigSeries) paintMapMarkersRef.current();
  }, []);

  // breath-fade swap to next trend index — ref + state update immediately so
  // progress math and "Signal k of n" never disagree with the bar fill.
  const swapTo = useCallback((nextIdx: number) => {
    if (fadeTimerRef.current) window.clearTimeout(fadeTimerRef.current);
    trendIdxRef.current = nextIdx;
    setTrendIdx(nextIdx);
    setCardOpacity(0);
    fadeTimerRef.current = window.setTimeout(() => {
      setCardOpacity(1);
    }, FADE_MS);
  }, []);

  // ── Auto-cycle ──────────────────────
  const stopCycle = useCallback(() => {
    if (cycleTimerRef.current) { window.clearTimeout(cycleTimerRef.current); cycleTimerRef.current = null; }
    if (progRafRef.current) { cancelAnimationFrame(progRafRef.current); progRafRef.current = null; }
    cycleStartRef.current = null;
  }, []);

  // Bar fill = position in carousel + dwell progress within current slide
  // (slot k runs from k/N → (k+1)/N over CYCLE_MS), matching "Signal k+1 of N".
  const tickProgress = useCallback(() => {
    if (!cycleStartRef.current) return;
    const len = trendsLenRef.current;
    if (len <= 0) return;
    const elapsed = performance.now() - cycleStartRef.current;
    const frac = Math.min(1, elapsed / CYCLE_MS);
    const idx = trendIdxRef.current;
    const pct = Math.min(100, ((idx + frac) / len) * 100);
    setProgPct(pct);
    if (elapsed < CYCLE_MS) {
      progRafRef.current = requestAnimationFrame(tickProgress);
    }
  }, []);

  const startCycle = useCallback(() => {
    stopCycle();
    if (pausedRef.current || trends.length === 0) return;
    trendsLenRef.current = trends.length;
    cycleStartRef.current = performance.now();
    const len = trends.length;
    setProgPct((trendIdxRef.current / len) * 100);
    progRafRef.current = requestAnimationFrame(tickProgress);
    cycleTimerRef.current = window.setTimeout(() => {
      const next = (trendIdxRef.current + 1) % trends.length;
      swapTo(next);
      startCycle();
    }, CYCLE_MS);
  }, [trends.length, stopCycle, tickProgress, swapTo]);

  /** One dot per trend (with `trendIndex`); loading state falls back to city pool without picks. */
  const paintMapMarkers = useCallback(() => {
    const refs = refsRef.current;
    if (!refs?.sigSeries) return;
    const list = trendsRef.current;
    const pool = citySigsRef.current;
    if (!list.length) {
      if (!pool.length) {
        refs.sigSeries.data.setAll([]);
        return;
      }
      refs.sigSeries.data.setAll(
        pool.map((c) => ({
          geometry: { type: "Point", coordinates: [c.lng, c.lat] },
          label: c.label,
          count: c.count,
          trendIndex: -1,
          __primary: false,
        })),
      );
      return;
    }
    const plots = buildTrendMapPlots(list, pool);
    if (!plots.length) {
      refs.sigSeries.data.setAll([]);
      return;
    }
    const activeTi = trendIdxRef.current;
    refs.sigSeries.data.setAll(
      plots.map((p) => ({
        geometry: { type: "Point", coordinates: [p.lng, p.lat] },
        label: p.label,
        count: p.count,
        trendIndex: p.trendIndex,
        __primary: p.trendIndex === activeTi,
      })),
    );
  }, []);

  useLayoutEffect(() => {
    paintMapMarkersRef.current = paintMapMarkers;
  }, [paintMapMarkers]);

  // when active trend's scene changes, re-focus map
  useEffect(() => {
    if (!activeTrend) return;
    if (sceneIdx !== lastSceneRef.current) {
      lastSceneRef.current = sceneIdx;
      focusScene(sceneIdx);
    }
  }, [trendIdx, sceneIdx, activeTrend, focusScene]);

  // Keep marker rings + primary pill in sync with the active trend card
  useEffect(() => {
    paintMapMarkers();
  }, [trendIdx, activeTrend?.id, sceneIdx, paintMapMarkers]);

  const clearPickAutoResume = useCallback(() => {
    if (autoResumeAfterPickRef.current != null) {
      window.clearTimeout(autoResumeAfterPickRef.current);
      autoResumeAfterPickRef.current = null;
    }
  }, []);

  const applyTrendPick = useCallback((idx: number) => {
    if (idx < 0) return;
    const list = trendsRef.current;
    if (!list.length || idx >= list.length) return;
    trendIdxRef.current = idx;
    setTrendIdx(idx);
    clearPickAutoResume();
    setPaused(true);
    setCardOpacity(1);
    paintMapMarkersRef.current();
    autoResumeAfterPickRef.current = window.setTimeout(() => {
      autoResumeAfterPickRef.current = null;
      setPaused(false);
    }, MAP_PICK_RESUME_MS);
    if (typeof window !== "undefined" && window.matchMedia?.("(max-width: 767px)").matches) {
      requestAnimationFrame(() => {
        try {
          stageRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
        } catch { /* ignore */ }
      });
    }
  }, [clearPickAutoResume]);

  const tryMapPickThrottle = useCallback(() => {
    const now = performance.now();
    if (now - mapPickThrottleRef.current < 280) return false;
    mapPickThrottleRef.current = now;
    return true;
  }, []);

  // Tap a dot → that dot’s trend (by index); legacy city label only before trends load
  useEffect(() => {
    markerPickRef.current = (arg: number | string) => {
      if (!tryMapPickThrottle()) return;
      const list = trendsRef.current;
      if (!list.length) return;
      if (typeof arg === "number") {
        if (arg < 0 || arg >= list.length) return;
        applyTrendPick(arg);
        return;
      }
      const idx = trendIndexForCityMarker(arg, list);
      if (idx < 0) return;
      applyTrendPick(idx);
    };
  }, [applyTrendPick, tryMapPickThrottle]);

  // Tap India land (not on a dot) → nearest region hub / trend for that area
  useEffect(() => {
    regionPickRef.current = (lat: number, lng: number) => {
      if (!tryMapPickThrottle()) return;
      const list = trendsRef.current;
      if (!list.length) return;
      const idx = trendIndexForGeoPoint(lat, lng, list, citySigsRef.current);
      applyTrendPick(idx);
    };
  }, [applyTrendPick, tryMapPickThrottle]);

  // ── amCharts init ────────────────────────────────────────────────
  useEffect(() => {
    let cancelled = false;
    (async () => {
      // `worldIndiaLow` is amCharts' purpose-built Survey-of-India compliant
      // world map — `worldLow` but with India's outline replaced (J&K, Ladakh,
      // Aksai Chin, full Kutch). Single layer, single source of truth, no
      // splicing or overlay hacks. See:
      // https://www.amcharts.com/docs/v5/tutorials/country-specific-world-maps
      const [am5Mod, am5mapMod, animatedThemeMod, worldMod] = await Promise.all([
        import("@amcharts/amcharts5"),
        import("@amcharts/amcharts5/map"),
        import("@amcharts/amcharts5/themes/Animated"),
        import("@amcharts/amcharts5-geodata/worldIndiaLow"),
      ]);
      if (cancelled || !chartContainerRef.current) return;

      const am5: any           = am5Mod;
      const am5map: any        = am5mapMod;
      const am5themes_Animated = (animatedThemeMod as any).default;
      const worldLow: any      = (worldMod as any).default;

      const C = getC();

      const root = am5.Root.new(chartContainerRef.current);
      root.setThemes([am5themes_Animated.new(root)]);
      root.container.set("background", am5.Rectangle.new(root, {
        fill: am5.color(C.VEIL), fillOpacity: 1,
      }));

      const chart = root.container.children.push(am5map.MapChart.new(root, {
        panX: "rotateX", panY: "rotateY", wheelY: "none",
        projection: am5map.geoOrthographic(),
        rotationX: REGIONS[0].globe.rotX,
        rotationY: REGIONS[0].globe.rotY,
        minZoomLevel: 0.5, maxZoomLevel: 16, zoomLevel: 0.95,
      }));
      chart.set("zoomControl", am5map.ZoomControl.new(root, { visible: false }));

      const applyOffset = () => {
        const w = window.innerWidth || 1200;
        chart.set("dx", w >= 1024 ? Math.round(w * 0.16) : 0);
      };
      applyOffset();
      window.addEventListener("resize", applyOffset);

      const bgSeries = chart.series.push(am5map.MapPolygonSeries.new(root, {}));
      bgSeries.mapPolygons.template.setAll({
        fill: am5.color(C.OCEAN), fillOpacity: 1, strokeOpacity: 0,
      });
      bgSeries.data.push({ geometry: am5map.getGeoRectangle(90, 180, -90, -180) });

      const grat = chart.series.push(am5map.GraticuleSeries.new(root, {}));
      grat.mapLines.template.setAll({
        stroke: am5.color(C.BORDER), strokeOpacity: C.GRAT_OP, strokeWidth: 0.35,
      });

      const polySeries = chart.series.push(am5map.MapPolygonSeries.new(root, { geoJSON: worldLow }));
      polySeries.mapPolygons.template.setAll({
        fill: am5.color(C.COUNTRY_FILL), stroke: am5.color(C.AMBER),
        strokeWidth: 0.4, strokeOpacity: 0.30,
        tooltipText: "", interactive: false,
      });
      // Highlight India (id="IN") on the same layer — single feature, single
      // fill, no overlay. `worldIndiaLow` already has the SI-compliant outline,
      // so we just paint the IN polygon amber instead of the neutral cream.
      polySeries.events.on("datavalidated", () => {
        am5.array.each(polySeries.dataItems, (di: any) => {
          const id = di.get("id");
          const poly = di.get("mapPolygon");
          if (!poly) return;
          if (id !== "IN") {
            poly.set("interactive", false);
            return;
          }
          poly.setAll({
            fill: am5.color(C.INDIA_FILL),
            fillOpacity: C.INDIA_FILL_OP,
            stroke: am5.color(C.AMBER),
            strokeOpacity: 0.60,
            strokeWidth: 0.55,
            interactive: true,
            cursorOverStyle: "pointer",
            tooltipText: "[fontSize:11px]Tap for signals in this area[/]",
          });
          if ((poly as { __ccRegionPick?: boolean }).__ccRegionPick) return;
          (poly as { __ccRegionPick?: boolean }).__ccRegionPick = true;
          poly.events.on("click", (ev: any) => {
            try {
              ev?.originalEvent?.stopPropagation?.();
            } catch { /* noop */ }
            let geo: { latitude?: number; longitude?: number };
            try {
              geo = chart.invert(ev.point);
            } catch {
              try {
                const g = poly.toGlobal(ev.point);
                const local = chart.seriesContainer.toLocal(g);
                geo = chart.invert(local);
              } catch {
                return;
              }
            }
            if (geo?.latitude == null || geo?.longitude == null) return;
            if (Number.isNaN(geo.latitude) || Number.isNaN(geo.longitude)) return;
            regionPickRef.current(geo.latitude, geo.longitude);
          });
        });
      });

      const sigSeries = chart.series.push(am5map.MapPointSeries.new(root, {}));

      // Custom tooltip — cream/white surface, amber border, dark text — to match
      // the active-marker pill so the hover affordance feels native to the design.
      const sigTooltip = am5.Tooltip.new(root, {
        getFillFromSprite: false,
        getStrokeFromSprite: false,
        autoTextColor: false,
        labelText: "{label} · {count} signals",
        pointerOrientation: "vertical",
      });
      sigTooltip.get("background")!.setAll({
        fill: am5.color(C.TOOLTIP_BG),
        fillOpacity: 0.96,
        stroke: am5.color(C.AMBER),
        strokeWidth: 1,
        strokeOpacity: 0.55,
        shadowColor: am5.color(C.DARK),
        shadowBlur: 12,
        shadowOpacity: 0.12,
        shadowOffsetY: 2,
      });
      sigTooltip.label.setAll({
        fill: am5.color(C.DARK),
        fontSize: 10.5,
        fontWeight: "600",
        paddingTop: 4, paddingBottom: 4, paddingLeft: 8, paddingRight: 8,
      });
      sigSeries.set("tooltip", sigTooltip);
      sigSeries.bullets.push((_r2: any, _s: any, di: any) => {
        const c = di.dataContext as CityDef & { __primary?: boolean; trendIndex?: number };
        const isPrimary = !!c.__primary;
        const col = am5.color(C.AMBER);
        const isDark = C === C_DARK;
        const countN = Math.max(3, Math.min(15, c.count));
        const coreR = 4.5 + (countN / 15) * 4.5;
        const rMax = coreR + (isDark ? 14 : 10) + (isPrimary ? 6 : 0);
        const off = Math.random() * 1400;
        const wrap = am5.Container.new(root, {
          cursorOverStyle: "pointer",
          tooltipText: "{label} · {count} signals",
          interactive: true,
        });
        wrap.states.create("hover", { scale: 1.15 });
        wrap.children.push(am5.Circle.new(root, {
          radius: coreR + 8, fill: col,
          fillOpacity: isPrimary ? (isDark ? 0.35 : 0.22) : (isDark ? 0.20 : 0.1), strokeOpacity: 0,
        }));
        const ring2 = wrap.children.push(am5.Circle.new(root, {
          radius: coreR + 1.5, fill: am5.color(0), fillOpacity: 0,
          stroke: col, strokeWidth: isPrimary ? 1.1 : 0.85, strokeOpacity: isDark ? 0.55 : 0.45,
        }));
        const ring = wrap.children.push(am5.Circle.new(root, {
          radius: coreR, fill: am5.color(0), fillOpacity: 0,
          stroke: col, strokeWidth: isPrimary ? (isDark ? 2.5 : 2) : (isDark ? 1.6 : 1.35), strokeOpacity: 1,
        }));
        // Inner filled dot — use surface background as separator so the outer
        // ring and inner core read as distinct shapes (no amber blob in dark mode).
        wrap.children.push(am5.Circle.new(root, {
          radius: coreR - 2.5,
          fill: am5.color(isDark ? C.SURF : C.VEIL),
          fillOpacity: 1,
          strokeOpacity: 0,
        }));
        wrap.children.push(am5.Circle.new(root, {
          radius: coreR - 5,
          fill: col,
          fillOpacity: isPrimary ? 1 : 0.85,
          strokeOpacity: 0,
        }));

        if (isPrimary) {
          const labelBg = am5.RoundedRectangle.new(root, {
            cornerRadiusTL: 999, cornerRadiusTR: 999,
            cornerRadiusBL: 999, cornerRadiusBR: 999,
            fill: am5.color(C.CITY_BG), fillOpacity: 0.96,
            stroke: col, strokeWidth: 1.2, strokeOpacity: 0.75,
            shadowColor: am5.color(C.AMBER), shadowBlur: 8, shadowOpacity: 0.18,
          });
          wrap.children.push(am5.Label.new(root, {
            text: c.label,
            fontSize: 11.5, fontWeight: "700",
            fill: am5.color(C.DARK),
            centerX: am5.p50, centerY: am5.p100,
            dy: -coreR - 10,
            paddingTop: 6, paddingBottom: 6,
            paddingLeft: 11, paddingRight: 11,
            background: labelBg,
          }));
        }

        const hitPad = am5.Circle.new(root, {
          radius: coreR + 22,
          fill: am5.color(0),
          fillOpacity: 0.001,
          interactive: true,
          cursorOverStyle: "pointer",
          tooltipText: "{label} · {count} signals",
        });
        wrap.children.push(hitPad);

        const baseDur = isDark ? 1800 : 2200;
        const runPulse = (sprite: any, delay: number, fromR: number, fromOp: number) => {
          window.setTimeout(() => {
            const dur = baseDur + Math.random() * 600;
            sprite.animate({
              key: "radius",
              from: fromR,
              to: rMax,
              duration: dur,
              loops: Infinity,
              easing: am5.ease.out(am5.ease.cubic),
            });
            sprite.animate({
              key: "strokeOpacity",
              from: fromOp,
              to: 0,
              duration: dur,
              loops: Infinity,
              easing: am5.ease.out(am5.ease.cubic),
            });
          }, delay);
        };
        runPulse(ring, off, coreR, isPrimary ? 1 : 0.8);
        runPulse(ring2, off + 380, coreR + 1.5, isDark ? 0.55 : 0.42);

        const sigPick = () => {
          try {
            if (typeof c.trendIndex === "number" && c.trendIndex >= 0) {
              markerPickRef.current(c.trendIndex);
            } else {
              markerPickRef.current(c.label);
            }
          } catch { /* ignore */ }
        };
        const blockMapDrag = (ev: any) => {
          try {
            ev?.originalEvent?.stopPropagation?.();
          } catch { /* noop */ }
        };
        wrap.events.on("pointerdown", blockMapDrag);
        hitPad.events.on("pointerdown", blockMapDrag);
        wrap.events.on("click", sigPick);
        hitPad.events.on("click", sigPick);
        wrap.events.on("pointerup", sigPick);
        hitPad.events.on("pointerup", sigPick);

        return am5.Bullet.new(root, { sprite: wrap });
      });

      refsRef.current = { root, chart, polySeries, sigSeries, bgSeries };
      paintMapMarkersRef.current();
      chart.appear(1400, 200);
      focusScene(0, false);
      (root as any)._extCleanup = () => window.removeEventListener("resize", applyOffset);
    })();

    return () => {
      cancelled = true;
      const refs = refsRef.current;
      if (refs?.root) {
        try { (refs.root as any)._extCleanup?.(); } catch {}
        try { refs.root.dispose(); } catch {}
      }
      refsRef.current = null;
      if (fadeTimerRef.current) window.clearTimeout(fadeTimerRef.current);
    };
  }, [focusScene]);

  // ── Smart scroll snap ────────────────────────────────────────────
  //
  // Behavior contract:
  //   • Snap exactly once per approach, and only when the user has
  //     *paused* near the section (dwell ≥ 220ms) with ≥ 65% on screen.
  //   • Never snap while the user is actively scrolling — any direction.
  //   • Never snap when scrolling away (downward past the section, or
  //     upward back into it after they've already passed). One snap, ever,
  //     per page load is enough to "introduce" the map without trapping.
  useEffect(() => {
    const el = stageRef.current;
    if (!el || typeof window === "undefined" || !("IntersectionObserver" in window)) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    // Skip scroll-snap entirely on mobile — touch users can't escape it and
    // it fights with native momentum scroll. Mobile layout is already stacked
    // (map + sheet in normal flow) so there's no need to pin the section.
    if (window.matchMedia?.("(max-width: 767px)").matches) return;

    // Velocity + direction tracking
    let lastY = window.scrollY, lastT = performance.now();
    let velocity = 0;   // px/ms, exponential moving average

    // Snap state
    let currentRatio = 0;
    let snappedThisApproach = false;
    let cooldownUntil = 0;   // don't re-snap until this timestamp
    let approachVelocityAtMid = Infinity; // velocity when ratio crossed 0.4

    const onScroll = () => {
      const now = performance.now();
      const dy = window.scrollY - lastY;
      const dt = Math.max(1, now - lastT);
      velocity = velocity * 0.7 + (Math.abs(dy) / dt) * 0.3;
lastY = window.scrollY; lastT = now;
    };
    window.addEventListener("scroll", onScroll, { passive: true });

    let smoother: any = null;
    (async () => {
      try {
        const mod = await import("gsap/ScrollSmoother");
        smoother = (mod as any).ScrollSmoother.get();
      } catch { /* no smoother */ }
    })();

    const doSnap = () => {
      snappedThisApproach = true;
      cooldownUntil = performance.now() + 1400;
      try {
        if (smoother && typeof smoother.scrollTo === "function") {
          smoother.scrollTo(el, true, "top top");
        } else {
          (el as HTMLElement).scrollIntoView({ behavior: "smooth", block: "start" });
        }
      } catch { /* ignore */ }
    };

    let dwellTimer: number | null = null;
    const trySnap = () => {
      if (snappedThisApproach) return;
      if (currentRatio < 0.65) return;
      if (performance.now() < cooldownUntil) return;
      // Already flush — mark done silently
      if (Math.abs(el.getBoundingClientRect().top) < 8) { snappedThisApproach = true; return; }
      // Fast flick through — user is passing, not pausing
      if (approachVelocityAtMid > 1.8) return;
      // Still scrolling fast right now
      if (velocity > 1.2) {
        // Re-arm — maybe they slow down
        if (dwellTimer) window.clearTimeout(dwellTimer);
        dwellTimer = window.setTimeout(trySnap, 180);
        return;
      }
      doSnap();
    };

    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        const prev = currentRatio;
        currentRatio = e.intersectionRatio;

        // Fully left → reset for next approach
        if (currentRatio < 0.08 && performance.now() > cooldownUntil) {
          snappedThisApproach = false;
          approachVelocityAtMid = Infinity;
          if (dwellTimer) { window.clearTimeout(dwellTimer); dwellTimer = null; }
          continue;
        }

        if (snappedThisApproach) continue;

        // Capture approach velocity as section crosses ~40% visibility
        if (prev < 0.4 && currentRatio >= 0.4) {
          approachVelocityAtMid = velocity;
        }

        if (currentRatio >= 0.65 && e.isIntersecting) {
          if (dwellTimer) window.clearTimeout(dwellTimer);
          // Short dwell check — fires if user slows/stops
          dwellTimer = window.setTimeout(trySnap, 200);
        }
      }
    }, { threshold: [0, 0.08, 0.2, 0.4, 0.5, 0.65, 0.8, 0.95] });

    io.observe(el);

    return () => {
      io.disconnect();
      window.removeEventListener("scroll", onScroll);
      if (dwellTimer) window.clearTimeout(dwellTimer);
    };
  }, []);

  // ── Start / stop cycle ───────────────────────────────────────────
  useEffect(() => {
    pausedRef.current = paused;
    if (paused) stopCycle();
    else startCycle();
    return stopCycle;
  }, [paused, startCycle, stopCycle]);

  // ── Fetch real backend trends ────────────────────────────────────
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const res = await fetch("/api/proxy/api/v1/pipeline/public-trends?limit=25", { cache: "no-store" });
        if (!res.ok || !alive) return;
        const data = await res.json();
        const fresh: PublicTrend[] = (data?.trends || []) as PublicTrend[];
        if (!fresh.length || !alive) return;
        setTrends(fresh);

        // Aggregate (city, state) pairs from trends — counts only, no filtering.
        const totals = new Map<string, { count: number; state: string; label: string }>();
        const bump = (rawCity?: string, rawState?: string, n = 1) => {
          const city = (rawCity || "").trim();
          if (!city) return;
          const state = (rawState || "").trim();
          // India-only: drop entries whose state is a known foreign country.
          if (state && NON_INDIA_HINTS.has(state.toLowerCase())) return;
          const key = `${city.toLowerCase()}|${state.toLowerCase()}`;
          const cur = totals.get(key);
          if (cur) cur.count += n;
          else totals.set(key, { count: n, state, label: city });
        };
        for (const t of fresh) {
          for (const c of t.cities || []) {
            if (!c?.name) continue;
            bump(c.name, (c as any).state, c.count || 1);
          }
          for (const co of (t as any).companies || []) {
            if (co?.city) bump(co.city, co.state, 1);
          }
        }

        // Resolve coords for each unique place — try static seed first, then geocoder.
        const cache = loadGeoCache();
        const newCities: CityDef[] = [];
        const pending: Array<{ key: string; label: string; state: string; count: number }> = [];
        for (const [key, info] of totals) {
          const seed = CITY_COORDS[info.label.toLowerCase()];
          if (seed) {
            newCities.push({ lng: seed.lng, lat: seed.lat, label: seed.label, count: info.count });
            continue;
          }
          if (cache[key] !== undefined) {
            const hit = cache[key];
            if (hit) newCities.push({ lng: hit.lng, lat: hit.lat, label: hit.label, count: info.count });
            continue;
          }
          pending.push({ key, label: info.label, state: info.state, count: info.count });
        }

        const pushAndPaint = () => {
          citySigsRef.current = newCities.slice();
          paintMapMarkersRef.current();
          forceRender((n) => n + 1);
        };

        if (!newCities.length && fresh.length) {
          newCities.push(...DEMO_CITIES.slice(0, 8).map((c) => ({ ...c })));
        }
        if (newCities.length) pushAndPaint();

        // Geocode unresolved places sequentially (Nominatim asks ≤1 req/sec).
        for (const p of pending) {
          if (!alive) break;
          const hit = await geocode(p.label, p.state);
          cache[p.key] = hit;
          if (hit) {
            newCities.push({ lng: hit.lng, lat: hit.lat, label: hit.label, count: p.count });
            pushAndPaint();
          }
          await new Promise(r => setTimeout(r, 1100));
        }
        saveGeoCache(cache);
        if (!alive) return;
      } catch { /* stay silent */ }
    })();
    return () => { alive = false; };
  }, []);

  // ── Handlers ─────────────────────────────────────────────────────
  const onPrev = () => {
    if (!trends.length) return;
    clearPickAutoResume();
    pausedRef.current = false;
    setPaused(false);
    const next = (trendIdxRef.current - 1 + trends.length) % trends.length;
    swapTo(next);
    startCycle();
  };
  const onNext = () => {
    if (!trends.length) return;
    clearPickAutoResume();
    pausedRef.current = false;
    setPaused(false);
    const next = (trendIdxRef.current + 1) % trends.length;
    swapTo(next);
    startCycle();
  };
  const onPauseToggle = () => {
    clearPickAutoResume();
    setPaused((p) => !p);
  };

  const onToggleMode = async () => {
    const refs = refsRef.current;
    if (!refs) return;
    const next = !isGlobeRef.current;
    isGlobeRef.current = next;
    setIsGlobe(next);
    const { chart, bgSeries } = refs;
    const am5map: any = await import("@amcharts/amcharts5/map");

    chart.seriesContainer.animate({ key: "opacity", to: 0, duration: 380 });
    window.setTimeout(() => {
      const sIdx = lastSceneRef.current >= 0 ? lastSceneRef.current : 0;
      if (next) {
        chart.set("translateX", 0); chart.set("translateY", 0); chart.set("zoomLevel", 0.95);
        const g = REGIONS[sIdx].globe;
        chart.set("rotationX", g.rotX); chart.set("rotationY", g.rotY);
        chart.set("projection", am5map.geoOrthographic());
        chart.set("panX", "rotateX"); chart.set("panY", "rotateY");
        bgSeries.mapPolygons.template.set("fillOpacity", 1);
        chart.set("minZoomLevel", 0.5); chart.set("maxZoomLevel", 16);
      } else {
        chart.set("rotationX", 0); chart.set("rotationY", 0);
        chart.set("translateX", 0); chart.set("translateY", 0);
        chart.set("projection", am5map.geoMercator());
        chart.set("panX", "translateX"); chart.set("panY", "translateY");
        bgSeries.mapPolygons.template.set("fillOpacity", 0);
        chart.set("minZoomLevel", 1); chart.set("maxZoomLevel", 16);
        window.setTimeout(() => {
          chart.animate({ key: "zoomLevel", to: 1.0, duration: EASE_MS });
          window.setTimeout(() => focusScene(sIdx, true), EASE_MS + 200);
        }, 100);
      }
      window.setTimeout(() =>
        chart.seriesContainer.animate({ key: "opacity", to: 1, duration: 600 }),
      460);
    }, 400);
  };

  return (
    <section ref={stageRef} className={styles.stage} aria-label="Market intelligence map">
      <div className={styles.mapArea}>
        <div ref={chartContainerRef} className={styles.chartdiv} />
        <span className={styles.disclaimer} aria-hidden="true">
          Representational map, not for scale
        </span>
      </div>
      <div className={styles.veilLeft} />

      {/* mobileSheet: display:contents on desktop (transparent), white bottom card on mobile */}
      <div className={styles.mobileSheet}>
        {/* Drag handle — visible on mobile only */}
        <div className={styles.mobileHandle}>
          <div className={styles.mobileHandleBar} />
        </div>

        <div className={styles.leftPanel}>
          <div
            className={styles.lpBreath}
            style={{ opacity: cardOpacity, transition: `opacity ${FADE_MS}ms ease` }}
          >
            {activeTrend && (
              <div className={styles.lpEyebrow}>
                <div className={`${styles.lpDot} ${styles[`dot_${activeSev}`] || ""}`} />
                {activeSource ? (
                  <>
                    <span>{activeSource}</span>
                    <span className={styles.lpEyeSep}>·</span>
                    <span>{activeIndustry}</span>
                  </>
                ) : (
                  <span>India · {activeIndustry}</span>
                )}
              </div>
            )}

            <h3 className={`font-display ${styles.lpTitle}`}>
              {activeTrend?.title || "Listening for live signals…"}
            </h3>

            {activeTrend?.summary && (
              <p className={styles.lpText}>{activeTrend.summary}</p>
            )}

            {activeCityList.length > 0 && (
              <div className={styles.lpMeta}>
                <span className={styles.lpMetaPill}>{activeCityList.join(" · ")}</span>
                {activeTrend?.articles ? (
                  <span className={styles.lpMetaPill}>{activeTrend.articles} articles</span>
                ) : null}
              </div>
            )}
          </div>

          {/* Progress row */}
          <div className={styles.lpProgress}>
            <div className={styles.lpProgressTrack}>
              <div className={styles.lpProgressFill} style={{ width: `${progPct}%` }} />
            </div>
            <div className={styles.lpProgressLabel}>
              <span>{trends.length ? `Signal ${trendIdx + 1} of ${trends.length}` : " "}</span>
              {paused && <span style={{ opacity: 0.6 }}>PAUSED</span>}
            </div>
          </div>
        </div>

        {/* Controls — pill on desktop, inline row inside sheet on mobile */}
        <div className={styles.controls}>
          <button className={styles.ctrlBtn} onClick={onPrev} aria-label="Previous signal">
            <svg width="11" height="11" viewBox="0 0 12 12" fill="none">
              <path fillRule="evenodd" clipRule="evenodd" d="M2.17 6.83C1.92 6.59 2.1 6.16 2.45 6.16H11.51c.22 0 .4-.18.4-.4s-.18-.4-.4-.4H2.52c-.35 0-.53-.42-.28-.67L5.31 1.62a.56.56 0 0 0 0-.79.56.56 0 0 0-.79 0L.3 5.52a.56.56 0 0 0 0 .79l4.22 4.22a.56.56 0 0 0 .79 0 .56.56 0 0 0 0-.79L2.17 6.83Z" fill="currentColor" />
            </svg>
          </button>
          <button
            className={`${styles.ctrlBtn} ${paused ? styles.paused : ""}`}
            onClick={onPauseToggle}
            aria-label={paused ? "Play" : "Pause"}
          >
            {paused ? (
              <svg width="13" height="13" viewBox="0 0 256 256" fill="currentColor">
                <path d="M240 128a16 16 0 0 1-7.6 13.51L88.32 229.65a16 16 0 0 1-24.32-13.65V39.87a16 16 0 0 1 24.32-13.65l144.08 88.14A16 16 0 0 1 240 128" />
              </svg>
            ) : (
              <svg width="11" height="14" viewBox="0 0 12 16" fill="currentColor">
                <path d="M7.56.84c0-.46.38-.84.84-.84h2.52c.46 0 .84.38.84.84v13.44c0 .46-.38.84-.84.84H8.4c-.46 0-.84-.38-.84-.84V.84ZM0 .84C0 .38.38 0 .84 0h2.52c.46 0 .84.38.84.84v13.44c0 .46-.38.84-.84.84H.84C.38 15.13 0 14.75 0 14.28V.84Z" />
              </svg>
            )}
          </button>
          <button className={styles.ctrlBtn} onClick={onNext} aria-label="Next signal">
            <svg width="11" height="11" viewBox="0 0 12 12" fill="none">
              <path fillRule="evenodd" clipRule="evenodd" d="M9.83 6.83c.25-.24.07-.67-.28-.67H.49a.4.4 0 0 1-.4-.4c0-.22.18-.4.4-.4h9c.35 0 .53-.42.28-.67L6.69 1.62a.56.56 0 0 1 .79-.79l4.22 4.45a.56.56 0 0 1 0 .79L7.48 10.54a.56.56 0 0 1-.79 0 .56.56 0 0 1 0-.79L9.83 6.83Z" fill="currentColor" />
            </svg>
          </button>

          <div className={styles.ctrlSep} />
          <button
            type="button"
            className={`${styles.ctrlBtn} ${!isGlobe ? styles.active : ""}`}
            onClick={onToggleMode}
            aria-label={isGlobe ? "Switch to flat map" : "Switch to globe"}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="10" />
              <line x1="2" y1="12" x2="22" y2="12" />
              <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
            </svg>
          </button>
        </div>
      </div>

    </section>
  );
}
