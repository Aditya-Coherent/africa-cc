"use client";

import { useEffect, useMemo, useState } from "react";
import { geoMercator, geoPath } from "d3-geo";

/* Minimal India map for the trends section.
   No floating cards, no signal pills — just outline + dotted grid +
   amber city pins for the cities we've detected activity in. */

type Feature = { type: "Feature"; geometry: unknown; properties?: Record<string, unknown> };
type FC = { type: "FeatureCollection"; features: Feature[] };

const CITY_COORDS: Record<string, [number, number]> = {
  Nairobi:         [36.82, -1.29],
  Mombasa:         [39.67, -4.05],
  Lagos:           [ 3.38,  6.46],
  Abuja:           [ 7.49,  9.06],
  Kano:            [ 8.52, 12.00],
  Ibadan:          [ 3.90,  7.38],
  Johannesburg:    [28.05,-26.20],
  "Cape Town":     [18.42,-33.93],
  Pretoria:        [28.19,-25.75],
  Durban:          [30.95,-29.86],
  Accra:           [-0.20,  5.56],
  Kumasi:          [-1.62,  6.69],
  Cairo:           [31.24, 30.06],
  Casablanca:      [-7.59, 33.59],
  "Addis Ababa":   [38.75,  9.03],
  Kampala:         [32.58,  0.32],
  "Dar es Salaam": [39.27, -6.81],
  Zanzibar:        [39.20, -6.17],
  Kigali:          [30.06, -1.94],
  Abidjan:         [-4.01,  5.36],
  Dakar:           [-17.44,14.69],
  Lusaka:          [28.29,-15.42],
  Harare:          [31.03,-17.83],
  Maputo:          [32.59,-25.97],
  Gaborone:        [25.91,-24.65],
  Windhoek:        [17.08,-22.56],
  "Port Elizabeth":[25.57,-33.96],
};

interface Props {
  /** City names that have activity — will be highlighted as amber pins */
  activeCities?: string[];
  /** Currently hovered / focused city (brighter) */
  focusCity?: string | null;
  /** Fired when the user hovers/leaves a pin (for cross-highlighting cards + connectors) */
  onPinHover?: (city: string | null) => void;
  width?: number;
  height?: number;
}

export function TrendsMap({ activeCities = [], focusCity, onPinHover, width = 520, height = 560 }: Props) {
  const [geo, setGeo] = useState<FC | null>(null);

  useEffect(() => {
    let alive = true;
    fetch("/africa-outline.json")
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => { if (alive && j) setGeo(j as FC); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  // Unique, known city names → coords
  const pins = useMemo(() => {
    const seen = new Set<string>();
    return (activeCities || [])
      .map((c) => c?.trim())
      .filter((c): c is string => !!c)
      .map((c) => {
        const key = Object.keys(CITY_COORDS).find((k) => k.toLowerCase() === c.toLowerCase());
        return key ? { name: key, coords: CITY_COORDS[key] } : null;
      })
      .filter((p): p is { name: string; coords: [number, number] } => {
        if (!p) return false;
        if (seen.has(p.name)) return false;
        seen.add(p.name);
        return true;
      });
  }, [activeCities]);

  const projection = useMemo(() => {
    // Centered on Africa continent
    return geoMercator().center([20, 0]).scale(width * 0.85).translate([width / 2, height / 2]);
  }, [width, height]);

  const pathFn = useMemo(() => geoPath(projection), [projection]);

  return (
    <div style={{ position: "relative", width: "100%", aspectRatio: `${width} / ${height}`, maxWidth: width }}>
      {/* Corner brackets */}
      {[
        { top: 12, left: 12, borders: "1px 0 0 1px" },
        { top: 12, right: 12, borders: "1px 1px 0 0" },
        { bottom: 12, left: 12, borders: "0 0 1px 1px" },
        { bottom: 12, right: 12, borders: "0 1px 1px 0" },
      ].map((b, i) => (
        <div key={i} style={{
          position: "absolute",
          width: 18, height: 18,
          borderStyle: "solid",
          borderColor: "var(--accent-mid, rgba(176,112,48,0.45))",
          borderWidth: b.borders,
          ...b,
        }} />
      ))}

      {/* Region eyebrow */}
      <div style={{
        position: "absolute", top: 14, left: 38,
        fontSize: 9, letterSpacing: "0.24em", fontWeight: 700,
        color: "var(--accent)",
      }}>
        AFRICA · LIVE
      </div>

      {/* Live count chip */}
      <div style={{
        position: "absolute", top: 14, right: 38,
        fontSize: 9, letterSpacing: "0.16em", fontWeight: 700,
        color: "var(--text-muted)",
      }}>
        {pins.length} ACTIVE CIT{pins.length === 1 ? "Y" : "IES"}
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: "100%", height: "100%", display: "block" }}
      >
        <defs>
          {/* Dotted pattern */}
          <pattern id="tm-dots" width="8" height="8" patternUnits="userSpaceOnUse">
            <circle cx="1" cy="1" r="0.8" fill="var(--accent-mid, rgba(176,112,48,0.35))" opacity="0.55" />
          </pattern>
          {/* Radial mask — dots fade near the edges */}
          <radialGradient id="tm-mask" cx="50%" cy="50%" r="65%">
            <stop offset="0%"  stopColor="#fff" stopOpacity="1" />
            <stop offset="80%" stopColor="#fff" stopOpacity="0.4" />
            <stop offset="100%" stopColor="#fff" stopOpacity="0" />
          </radialGradient>
          <mask id="tm-dot-mask">
            <rect width="100%" height="100%" fill="url(#tm-mask)" />
          </mask>
          <filter id="tm-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="2.2" result="b" />
            <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
        </defs>

        {/* Dotted background (clipped to India outline if we have it) */}
        {geo && geo.features && geo.features[0] && (
          <>
            <clipPath id="tm-clip">
              <path d={pathFn(geo.features[0] as never) ?? ""} />
            </clipPath>
            <g mask="url(#tm-dot-mask)" clipPath="url(#tm-clip)">
              <rect width={width} height={height} fill="url(#tm-dots)" />
            </g>
            {/* Outline */}
            <path
              d={pathFn(geo.features[0] as never) ?? ""}
              fill="none"
              stroke="var(--accent-mid, rgba(176,112,48,0.5))"
              strokeWidth={1.1}
              strokeLinejoin="round"
            />
          </>
        )}

        {/* City pins */}
        {pins.map((p) => {
          const [x, y] = projection(p.coords) ?? [0, 0];
          const isFocus = focusCity && focusCity.toLowerCase() === p.name.toLowerCase();
          return (
            <g
              key={p.name}
              data-pin-city={p.name}
              transform={`translate(${x}, ${y})`}
              onMouseEnter={() => onPinHover?.(p.name)}
              onMouseLeave={() => onPinHover?.(null)}
              style={{ cursor: "pointer" }}
            >
              {/* Invisible hit area so hover picks up around the pin + label */}
              <rect x={-14} y={-14} width={120} height={28} fill="transparent" pointerEvents="all" />
              {/* Outer slow pulse — always visible */}
              <circle
                r={isFocus ? 18 : 10}
                fill="none"
                stroke="var(--accent)"
                strokeWidth={isFocus ? 1.5 : 1}
                opacity={isFocus ? 0.5 : 0.2}
                style={{ animation: `tm-pulse 2.8s ease-out infinite` }}
              />
              {/* Inner fast pulse */}
              <circle
                r={isFocus ? 11 : 6}
                fill="none"
                stroke="var(--accent)"
                strokeWidth={1}
                opacity={isFocus ? 0.7 : 0.35}
                style={{ animation: `tm-pulse 1.8s ease-out infinite 0.4s` }}
              />
              {/* Solid dot */}
              <circle
                r={isFocus ? 5.5 : 3.8}
                fill="var(--accent)"
                filter="url(#tm-glow)"
              />
              {/* Bold city label — always legible */}
              <text
                x={10} y={4}
                fontSize={isFocus ? 11 : 10}
                fontWeight={700}
                fill={isFocus ? "var(--text)" : "var(--accent)"}
                style={{ letterSpacing: "0.04em" }}
                paintOrder="stroke"
                stroke="var(--bg)"
                strokeWidth={3}
                strokeLinejoin="round"
              >
                {p.name.toUpperCase()}
              </text>
            </g>
          );
        })}
      </svg>

      <style>{`
        @keyframes tm-pulse {
          0%   { transform: scale(0.6); opacity: 0.8; }
          100% { transform: scale(2.2); opacity: 0; }
        }
      `}</style>
    </div>
  );
}
