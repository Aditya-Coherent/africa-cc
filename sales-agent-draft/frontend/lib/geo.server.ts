import "server-only"
import type { Currency } from "./region"
import { SUPPORTED_CURRENCIES, COUNTRY_TO_CURRENCY, DEFAULT_CURRENCY } from "./region"

/**
 * Server-only IP geolocation using geoip-lite (bundled MaxMind DB — no external API call).
 * Called from pricing page server component when no platform geo-header is available.
 * Caddy forwards the real client IP as X-Real-IP.
 */
export function currencyFromIp(ip: string | null): Currency {
  if (!ip || ip === "127.0.0.1" || ip === "::1") return DEFAULT_CURRENCY
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const geoip = require("geoip-lite") as { lookup: (ip: string) => { country: string } | null }
    const geo = geoip.lookup(ip)
    if (!geo?.country) return DEFAULT_CURRENCY
    const currency = COUNTRY_TO_CURRENCY[geo.country.toUpperCase()]
    return currency && SUPPORTED_CURRENCIES.includes(currency) ? currency : DEFAULT_CURRENCY
  } catch {
    return DEFAULT_CURRENCY
  }
}
