/**
 * Region + currency detection.
 *
 * Detection order (first hit wins):
 *   1. `cc_currency` cookie override set by the UI toggle.
 *   2. Edge geo-IP header: x-vercel-ip-country (Vercel) or cf-ipcountry (Cloudflare).
 *   3. Accept-Language country subtag (e.g. "en-IN" → IN).
 *   4. Fallback: US / USD.
 *
 * Supported currencies are the keys of COUNTRY_TO_CURRENCY. Any unknown country
 * silently falls through to USD — the page still renders correctly.
 */

export type Currency =
  | "USD" | "INR" | "EUR" | "GBP" | "CAD" | "AUD"
  | "SGD" | "AED" | "JPY" | "BRL" | "MXN" | "CHF";

export const SUPPORTED_CURRENCIES: readonly Currency[] = [
  "USD", "INR", "EUR", "GBP", "CAD", "AUD",
  "SGD", "AED", "JPY", "BRL", "MXN", "CHF",
] as const;

export const CURRENCY_COOKIE = "cc_currency";

// Country (ISO 3166-1 alpha-2) → currency. EU countries mapped to EUR.
const EU = [
  "AT", "BE", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT",
  "LT", "LU", "LV", "MT", "NL", "PT", "SI", "SK",
] as const;

export const COUNTRY_TO_CURRENCY: Record<string, Currency> = {
  US: "USD",
  IN: "INR",
  GB: "GBP",
  CA: "CAD",
  AU: "AUD",
  SG: "SGD",
  AE: "AED",
  JP: "JPY",
  BR: "BRL",
  MX: "MXN",
  CH: "CHF",
  ...Object.fromEntries(EU.map((c) => [c, "EUR"] as const)),
};

export const DEFAULT_CURRENCY: Currency = "USD";

function parseCookieOverride(cookieHeader: string | null | undefined): Currency | null {
  if (!cookieHeader) return null;
  const match = new RegExp(`(?:^|;\\s*)${CURRENCY_COOKIE}=([A-Z]{3})`).exec(cookieHeader);
  const candidate = match?.[1] as Currency | undefined;
  return candidate && SUPPORTED_CURRENCIES.includes(candidate) ? candidate : null;
}

function currencyFromCountry(country: string): Currency {
  return COUNTRY_TO_CURRENCY[country.toUpperCase()] ?? DEFAULT_CURRENCY;
}

function countryFromAcceptLanguage(accept: string): string | null {
  // e.g. "en-IN,en;q=0.9" → "IN"; "fr-CA" → "CA"; "en" → null
  const first = accept.split(",")[0]?.trim() ?? "";
  const parts = first.split("-");
  if (parts.length < 2) return null;
  const tag = parts[parts.length - 1].toUpperCase();
  return /^[A-Z]{2}$/.test(tag) ? tag : null;
}

export function currencyFromHeaders(h: Headers): Currency {
  const override = parseCookieOverride(h.get("cookie"));
  if (override) return override;

  // Vercel / Cloudflare geo header (platform-level detection)
  const geo = (h.get("x-vercel-ip-country") ?? h.get("cf-ipcountry") ?? "").trim();
  if (geo) return currencyFromCountry(geo);

  // Accept-Language country subtag (e.g. en-IN → IN)
  const accept = h.get("accept-language") ?? "";
  const country = countryFromAcceptLanguage(accept);
  if (country) return currencyFromCountry(country);

  return DEFAULT_CURRENCY;
}

