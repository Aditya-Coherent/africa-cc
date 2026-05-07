import {
  LayoutDashboard,
  Building2,
  BarChart3,
  CalendarDays,
} from "lucide-react";

export const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";
export const APP_NAME = "CoherentConnect";
export const APP_TAGLINE = "Signal Intelligence";
export const CURRENCY = "INR" as const;

/**
 * Hero visual on the landing page. Defaults to the India map; set
 * NEXT_PUBLIC_HERO_VARIANT=globe to re-enable the original 3D globe.
 */
export const HERO_VARIANT: "globe" | "india" =
  process.env.NEXT_PUBLIC_HERO_VARIANT === "globe" ? "globe" : "india";

/** Centralized localStorage key prefix — all keys go through this */
const LS_PREFIX = "cc_";

/** Type-safe localStorage keys used across the app */
export const LS_KEYS = {
  darkMode: `${LS_PREFIX}dark`,
  activeProfileId: `${LS_PREFIX}active_profile_id`,
  lastMode: `${LS_PREFIX}last_mode`,
  pipelineMode: `${LS_PREFIX}pipeline_mode`,
  terminalOpen: `${LS_PREFIX}terminal_open`,
  terminalHeight: `${LS_PREFIX}terminal_height`,
  terminalVerbosity: `${LS_PREFIX}terminal_verbosity`,
  disabledProviders: `${LS_PREFIX}disabled_providers`,
  country: `${LS_PREFIX}country`,
  maxTrends: `${LS_PREFIX}max_trends`,
  hoursWindow: `${LS_PREFIX}hours_window`,
} as const;

export const NAV_ITEMS = [
  { id: "dashboard",  label: "Dashboard",         href: "/dashboard",  icon: LayoutDashboard },
  { id: "companies",  label: "Worklist",           href: "/worklist",   icon: Building2 },
  { id: "calendar",   label: "Calendar",           href: "/calendar",   icon: CalendarDays },
  { id: "analytics",  label: "Analytics",          href: "/analytics",  icon: BarChart3 },
] as const;

export type NavId = (typeof NAV_ITEMS)[number]["id"] | "settings";

/** Single support email — import this everywhere instead of hardcoding */
export const SUPPORT_EMAIL = "support@coherentconnect.ai";

/** Default page size for list endpoints */
export const DEFAULT_PAGE_LIMIT = 200;

/** Default lookback window (hours) for pipeline runs */
export const DEFAULT_LOOKBACK_HOURS = 120;

/** Max pipeline runs fetched for analytics deep-dive */
export const ANALYTICS_PIPELINE_LIMIT = 50;

/** Max pipeline runs fetched for dashboard / leads list */
export const DASHBOARD_PIPELINE_LIMIT = 10;

/** Confidence score thresholds for high/medium/low classification */
export const CONFIDENCE_THRESHOLDS = { high: 0.75, medium: 0.50 } as const;
