export type Severity = "hi" | "md" | "lo";

export interface TrendItem {
  sev: Severity;
  count: number;
  text: string;
}

export interface RegionPanel {
  eyebrow: string;
  title: string;
  text: string;
}

export interface RegionDef {
  id: string;
  label: string;
  themeKeywords: string[];
  globe: { rotX: number; rotY: number };
  flat: { center: { longitude: number; latitude: number }; zoom: number };
  focus: string[];
  subStates: boolean;
  primaryCity: string;
  panel: RegionPanel;
  trends: { eye: string; items: TrendItem[] };
}

export const REGIONS: RegionDef[] = [
  {
    id: "credit",
    label: "Credit & Finance",
    themeKeywords: [
      "credit", "liquidity", "nbfc", "bank", "finance", "lending", "loan",
      "debt", "capital", "fund", "investment", "ipo", "equity", "rupee",
      "msme credit", "fintech",
    ],
    globe: { rotX: -72, rotY: -19 },
    flat: { center: { longitude: 72.88, latitude: 19.07 }, zoom: 6.0 },
    focus: ["IN"],
    subStates: true,
    primaryCity: "Mumbai",
    panel: {
      eyebrow: "India · Credit & Finance",
      title: "Credit, liquidity & capital flow <i>signals</i>",
      text: "Real-time intelligence on NBFC credit expansion, banking regulation shifts and capital market activity — the signals that precede deals.",
    },
    trends: {
      eye: "Credit & Finance · Live signals",
      items: [
        { sev: "hi", count: 14, text: "Credit & liquidity signals across NBFCs and banks" },
        { sev: "md", count: 9,  text: "Capital market activity picking up in Tier-1 cities" },
        { sev: "lo", count: 5,  text: "Fintech partnerships expanding into semi-urban markets" },
      ],
    },
  },
  {
    id: "regulation",
    label: "Regulation & Policy",
    themeKeywords: [
      "regulation", "policy", "compliance", "law", "rule", "legislation",
      "tax", "gst", "rbi", "sebi", "ministry", "government", "govt",
      "reform", "bill", "act", "directive", "guideline", "subsidy", "tariff",
    ],
    globe: { rotX: -77, rotY: -28 },
    flat: { center: { longitude: 77.21, latitude: 28.61 }, zoom: 5.8 },
    focus: ["IN"],
    subStates: true,
    primaryCity: "Delhi",
    panel: {
      eyebrow: "India · Regulation & Policy",
      title: "Regulatory waves shaping <i>market access</i>",
      text: "Tax reform, sector-specific rules and ministry directives that reshape who can sell what, where — tracked the moment they drop.",
    },
    trends: {
      eye: "Regulation & Policy · Live signals",
      items: [
        { sev: "hi", count: 8, text: "New tax reforms redirecting sectoral investment" },
        { sev: "md", count: 5, text: "Compliance deadlines tightening across financial services" },
        { sev: "lo", count: 3, text: "Subsidies announced for green manufacturing corridors" },
      ],
    },
  },
  {
    id: "tech",
    label: "Enterprise & Tech",
    themeKeywords: [
      "saas", "software", "platform", "ai", "cloud", "digital", "tech",
      "startup", "enterprise", "automation", "data", "analytics", "ml",
      "artificial intelligence", "adoption", "b2b", "api", "cyber",
    ],
    globe: { rotX: -77, rotY: -12 },
    flat: { center: { longitude: 77.59, latitude: 12.97 }, zoom: 6.0 },
    focus: ["IN"],
    subStates: true,
    primaryCity: "Bengaluru",
    panel: {
      eyebrow: "India · Enterprise & Tech",
      title: "Where <i>software</i> and <i>AI</i> are winning deals",
      text: "Enterprise SaaS adoption, AI rollouts, cloud migrations and platform launches — mapped across India's major tech corridors.",
    },
    trends: {
      eye: "Enterprise & Tech · Live signals",
      items: [
        { sev: "hi", count: 11, text: "Enterprise SaaS & AI adoption — Bengaluru corridor" },
        { sev: "md", count: 6,  text: "Cloud migration accelerating across BFSI in Hyderabad" },
        { sev: "lo", count: 4,  text: "B2B platforms raising follow-on rounds in Pune & Chennai" },
      ],
    },
  },
];

export interface CityDef { lng: number; lat: number; label: string; count: number; }

export const DEMO_CITIES: CityDef[] = [
  { lng: 72.88, lat: 19.07, label: "Mumbai",             count: 14 },
  { lng: 77.21, lat: 28.61, label: "Delhi",              count: 9  },
  { lng: 77.59, lat: 12.97, label: "Bengaluru",          count: 11 },
  { lng: 80.27, lat: 13.08, label: "Chennai",            count: 6  },
  { lng: 88.36, lat: 22.57, label: "Kolkata",            count: 5  },
  { lng: 78.49, lat: 17.39, label: "Hyderabad",          count: 7  },
  { lng: 73.86, lat: 18.52, label: "Pune",               count: 6  },
  { lng: 77.32, lat: 28.57, label: "Noida",              count: 5  },
  { lng: 77.03, lat: 28.46, label: "Gurugram",           count: 5  },
  { lng: 72.57, lat: 23.02, label: "Ahmedabad",          count: 4  },
  { lng: 75.79, lat: 26.92, label: "Jaipur",             count: 3  },
  { lng: 80.94, lat: 26.85, label: "Lucknow",            count: 3  },
  { lng: 72.83, lat: 21.17, label: "Surat",              count: 3  },
  { lng: 75.86, lat: 22.72, label: "Indore",             count: 3  },
  { lng: 77.41, lat: 23.26, label: "Bhopal",             count: 3  },
  { lng: 79.09, lat: 21.15, label: "Nagpur",             count: 3  },
  { lng: 76.96, lat: 11.02, label: "Coimbatore",         count: 3  },
  { lng: 76.27, lat: 9.93,  label: "Kochi",              count: 3  },
  { lng: 83.30, lat: 17.69, label: "Visakhapatnam",      count: 3  },
  { lng: 76.78, lat: 30.73, label: "Chandigarh",         count: 3  },
  { lng: 85.83, lat: 20.30, label: "Bhubaneswar",        count: 3  },
  { lng: 85.13, lat: 25.59, label: "Patna",              count: 3  },
  { lng: 85.34, lat: 23.36, label: "Ranchi",             count: 3  },
  { lng: 91.74, lat: 26.14, label: "Guwahati",           count: 3  },
  { lng: 77.31, lat: 28.41, label: "Faridabad",          count: 3  },
  { lng: 77.45, lat: 28.67, label: "Ghaziabad",          count: 3  },
  { lng: 72.97, lat: 19.22, label: "Thane",              count: 3  },
  { lng: 72.99, lat: 19.04, label: "Navi Mumbai",        count: 3  },
  { lng: 76.65, lat: 12.30, label: "Mysuru",             count: 3  },
  { lng: 76.71, lat: 30.70, label: "Mohali",             count: 3  },
  { lng: 80.62, lat: 16.51, label: "Vijayawada",         count: 3  },
  { lng: 75.71, lat: 26.85, label: "Kanpur",             count: 3  },
  { lng: 73.18, lat: 22.30, label: "Vadodara",           count: 3  },
  { lng: 70.80, lat: 22.30, label: "Rajkot",             count: 3  },
  { lng: 76.95, lat: 8.52,  label: "Thiruvananthapuram", count: 3  },
];

/** Backend trend shape (from /api/v1/pipeline/public-trends) */
export interface PublicTrend {
  id: number;
  title: string;
  summary: string;
  severity: string;
  industries: string[];
  keywords: string[];
  articles: number;
  source_links?: string[];
  cities?: { name: string; count: number }[];
  companies?: { name: string; city?: string; state?: string }[];
  actionable_insight?: string;
  pitch_angle?: string;
}

/**
 * Classify a backend trend into a scene id by matching its title/keywords/
 * industries against each scene's theme keywords.
 */
export function classifyTrend(t: PublicTrend): string {
  const hay = [
    t.title || "",
    (t.keywords || []).join(" "),
    (t.industries || []).join(" "),
    t.summary || "",
  ].join(" ").toLowerCase();

  let best = REGIONS[0].id;
  let bestScore = -1;
  for (const r of REGIONS) {
    let score = 0;
    for (const kw of r.themeKeywords) {
      if (hay.includes(kw)) score += kw.length > 4 ? 2 : 1;
    }
    if (score > bestScore) { bestScore = score; best = r.id; }
  }
  return best;
}

export function sevClass(severity: string): Severity {
  const s = (severity || "").toLowerCase();
  if (s === "high" || s === "hi") return "hi";
  if (s === "low" || s === "lo") return "lo";
  return "md";
}
