/**
 * Fetches live globe signal data from the dedicated /pipeline/globe-signals
 * endpoint (single DB query, server-side aggregation).
 *
 * All requests go through /api/proxy/ so the session cookie / Bearer token
 * is injected server-side — no credentials are ever exposed to the browser.
 */

export interface CompanyEntry {
  name:   string;
  domain: string;
}

export interface GlobeSignal {
  lat:       number;
  lng:       number;
  label:     string;
  color:     readonly [number, number, number];
  tag:       string;
  headline:  string;
  companies: CompanyEntry[];
  severity:  string;
  industry:  string;
  status:    string;
  count:     number;
  meta:      string;
}

export interface GlobeSignalResult {
  runId:         string;
  runStartedAt:  string | null;
  signals:       GlobeSignal[];
}

// ── City → [lat, lng] ────────────────────────────────────────────────────────
// India-focused (pipeline is India-centric) + major global hubs.
const CITY_COORDS: Record<string, [number, number]> = {
  // India — Tier 1
  "Mumbai":              [19.08,  72.88],
  "Delhi":               [28.70,  77.10],
  "New Delhi":           [28.70,  77.10],
  "Bangalore":           [12.97,  77.59],
  "Bengaluru":           [12.97,  77.59],
  "Hyderabad":           [17.38,  78.49],
  "Chennai":             [13.08,  80.27],
  "Kolkata":             [22.57,  88.36],
  "Pune":                [18.52,  73.86],
  "Ahmedabad":           [23.03,  72.59],
  // India — Tier 2
  "Surat":               [21.19,  72.83],
  "Jaipur":              [26.91,  75.79],
  "Lucknow":             [26.85,  80.95],
  "Kanpur":              [26.44,  80.33],
  "Nagpur":              [21.15,  79.09],
  "Indore":              [22.72,  75.86],
  "Thane":               [19.22,  72.98],
  "Bhopal":              [23.26,  77.41],
  "Visakhapatnam":       [17.69,  83.22],
  "Patna":               [25.59,  85.14],
  "Vadodara":            [22.31,  73.19],
  "Ghaziabad":           [28.67,  77.44],
  "Ludhiana":            [30.90,  75.85],
  "Agra":                [27.18,  78.02],
  "Nashik":              [20.01,  73.79],
  "Faridabad":           [28.41,  77.31],
  "Meerut":              [28.98,  77.71],
  "Rajkot":              [22.30,  70.80],
  "Varanasi":            [25.32,  83.01],
  "Srinagar":            [34.09,  74.80],
  "Amritsar":            [31.63,  74.87],
  "Ranchi":              [23.34,  85.31],
  "Coimbatore":          [11.00,  76.96],
  "Jodhpur":             [26.29,  73.03],
  "Madurai":             [ 9.92,  78.12],
  "Raipur":              [21.25,  81.63],
  "Chandigarh":          [30.73,  76.78],
  "Guwahati":            [26.14,  91.74],
  "Hubli":               [15.36,  75.12],
  "Dharwad":             [15.46,  75.01],
  "Bareilly":            [28.37,  79.42],
  "Mysore":              [12.30,  76.65],
  "Mysuru":              [12.30,  76.65],
  "Gurgaon":             [28.46,  77.03],
  "Gurugram":            [28.46,  77.03],
  "Noida":               [28.54,  77.39],
  "Navi Mumbai":         [19.03,  73.03],
  "Thiruvananthapuram":  [ 8.51,  76.95],
  "Tiruchirappalli":     [10.81,  78.69],
  "Bhubaneswar":         [20.30,  85.84],
  "Kochi":               [ 9.93,  76.26],
  "Cochin":              [ 9.93,  76.26],
  "Jalandhar":           [31.33,  75.58],
  "Vijayawada":          [16.51,  80.62],
  "Warangal":            [17.97,  79.59],
  "Aurangabad":          [19.88,  75.34],
  "Udaipur":             [24.58,  73.69],
  "Mangalore":           [12.87,  74.84],
  "Mangaluru":           [12.87,  74.84],
  "Tiruppur":            [11.11,  77.34],
  "Guntur":              [16.30,  80.44],
  "Siliguri":            [26.71,  88.43],
  "Gorakhpur":           [26.76,  83.37],
  "Dehradun":            [30.32,  78.04],
  "Kolhapur":            [16.70,  74.24],
  "Bikaner":             [28.02,  73.31],
  "Amravati":            [20.93,  77.77],
  "Nellore":             [14.44,  79.99],
  "Prayagraj":           [25.44,  81.84],
  "Allahabad":           [25.44,  81.84],
  "Solapur":             [17.68,  75.91],
  "Vizag":               [17.69,  83.22],
  "Kota":                [25.18,  75.85],
  "Bhilai":              [21.20,  81.43],
  "Howrah":              [22.58,  88.31],
  // Global hubs
  "London":              [51.50,  -0.12],
  "New York":            [40.71, -74.01],
  "Tokyo":               [35.68, 139.69],
  "Singapore":           [ 1.35, 103.82],
  "Dubai":               [25.20,  55.27],
  "Shanghai":            [31.23, 121.47],
  "Hong Kong":           [22.32, 114.17],
  "Paris":               [48.85,   2.35],
  "Berlin":              [52.52,  13.40],
  "Frankfurt":           [50.11,   8.68],
  "San Francisco":       [37.77,-122.42],
  "Los Angeles":         [34.05,-118.24],
  "Chicago":             [41.88, -87.63],
  "Toronto":             [43.65, -79.38],
  "Sydney":              [-33.87, 151.21],
  "Melbourne":           [-37.81, 144.96],
  "Seoul":               [37.57, 126.98],
  "Beijing":             [39.91, 116.39],
  "Kuala Lumpur":        [ 3.14, 101.69],
  "Jakarta":             [-6.21, 106.85],
  "Bangkok":             [13.75, 100.50],
  "Riyadh":              [24.69,  46.72],
  "Abu Dhabi":           [24.47,  54.37],
  "Cairo":               [30.06,  31.25],
  "Amsterdam":           [52.37,   4.89],
  "Zurich":              [47.38,   8.54],
  "Nairobi":             [-1.29,  36.82],
  "Johannesburg":        [-26.20,  28.04],
  "Tel Aviv":            [32.08,  34.78],
  "Istanbul":            [41.01,  28.95],
};

// Severity → color. Only 3 meaningful values keeps the globe cohesive.
const SEVERITY_COLORS: Record<string, readonly [number, number, number]> = {
  high:   [200, 132,  58],  // warm amber
  medium: [ 74, 154, 114],  // teal
  low:    [ 90, 138, 200],  // steel blue
};
const DEFAULT_COLOR: readonly [number, number, number] = [200, 132, 58];

function extractSource(link: unknown): string {
  if (!link) return "";
  if (typeof link === "string") {
    try { return new URL(link).hostname.replace(/^www\./, ""); } catch { return ""; }
  }
  if (typeof link === "object" && link !== null) {
    const l = link as Record<string, string>;
    return l.source || l.title || (l.url ? (() => {
      try { return new URL(l.url).hostname.replace(/^www\./, ""); } catch { return ""; }
    })() : "");
  }
  return "";
}

/** Single request to the dedicated endpoint — returns null on any error/empty. */
export async function fetchGlobeSignals(): Promise<GlobeSignalResult | null> {
  try {
    const res = await fetch("/api/proxy/api/v1/pipeline/globe-signals", {
      credentials: "same-origin",
      cache: "no-store",
    });
    if (!res.ok) return null;

    const data = await res.json() as {
      run_id: string | null;
      run_started_at: string | null;
      signals: Array<{
        city: string;
        count: number;
        companies: Array<{ name: string; domain: string } | string>;
        trend_title: string;
        headline: string;
        severity: string;
        articles: number;
        industries: string[];
        source_links: unknown[];
        status: string;
      }>;
    };

    if (!data?.signals?.length) return null;

    const signals: GlobeSignal[] = [];
    for (const s of data.signals) {
      const coords = CITY_COORDS[s.city];
      if (!coords) continue;
      const [lat, lng] = coords;
      const color    = SEVERITY_COLORS[s.severity] ?? DEFAULT_COLOR;
      const industry = s.industries[0] ?? "";

      // Build a meaningful tag: prefer industry, then derive from trend_title, else INTEL
      let tag: string;
      if (industry) {
        tag = `TREND · ${industry.toUpperCase().slice(0, 12)}`;
      } else if (s.trend_title) {
        // Try to extract a short keyword from the trend title
        const words = s.trend_title.replace(/industry focus:?\s*/i, "").trim().split(/\s+/);
        const keyword = words.slice(0, 2).join(" ").toUpperCase().slice(0, 14);
        tag = keyword ? `INTEL · ${keyword}` : "INTEL";
      } else {
        tag = "INTEL";
      }

      const source   = extractSource(s.source_links[0]);
      const meta     = source
        ? `${source} · ${s.count} co${s.count === 1 ? "" : "s"}`
        : `${s.count} compan${s.count === 1 ? "y" : "ies"}`;
      const headline = s.headline || s.trend_title || "Latest market intelligence";

      const companies: CompanyEntry[] = (s.companies || []).map((c) =>
        typeof c === "string" ? { name: c, domain: "" } : { name: c.name || "", domain: c.domain || "" }
      );

      signals.push({
        lat, lng,
        label:     s.city,
        color,
        tag,
        headline,
        companies,
        severity:  s.severity || "medium",
        industry:  industry,
        status:    s.status || "researched",
        count:     s.count,
        meta,
      });
    }

    if (signals.length < 1) return null;
    return { runId: data.run_id ?? "", runStartedAt: data.run_started_at ?? null, signals };
  } catch {
    return null;
  }
}
