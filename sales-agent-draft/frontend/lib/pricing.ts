/**
 * Pricing helpers — single source of truth for FX conversion, tax, and formatting.
 *
 * Prices in the backend are stored in USD cents. Everything client-side derives
 * from that number. FX_RATES_VS_USD is a static table; review quarterly and
 * bump any rate that has drifted > ~3%.
 */
import type { Currency } from "./region";

// Exchange rates: 1 USD = N <currency>. Updated 2026-04-20.
export const FX_RATES_VS_USD: Record<Currency, number> = {
  USD: 1,
  INR: 93,
  EUR: 0.92,
  GBP: 0.79,
  CAD: 1.36,
  AUD: 1.52,
  SGD: 1.34,
  AED: 3.67,
  JPY: 150,
  BRL: 5.1,
  MXN: 17.2,
  CHF: 0.89,
};

/**
 * Local indirect-tax shown on pricing page. Only countries we've configured
 * render a tax line. Others show bare price — regional VAT/GST registration
 * is a business decision, not a display default.
 */
export const TAX_BY_CURRENCY: Partial<Record<Currency, { label: string; pct: number }>> = {
  INR: { label: "GST", pct: 18 },
};

// Yearly-discount policy by tier slug.
export const YEARLY_DISCOUNT_BY_SLUG: Record<string, number> = {
  starter: 0.10,
  professional: 0.15,
  growth: 0.20,
};

export function convertFromUsd(usd: number, currency: Currency): number {
  const rate = FX_RATES_VS_USD[currency] ?? 1;
  return Math.round(usd * rate);
}

export function withTax(
  amount: number,
  currency: Currency,
): { net: number; tax: number; gross: number; label: string } | null {
  const tax = TAX_BY_CURRENCY[currency];
  if (!tax) return null;
  const taxAmount = Math.round((amount * tax.pct) / 100);
  return { net: amount, tax: taxAmount, gross: amount + taxAmount, label: `${tax.pct}% ${tax.label}` };
}

export function yearlyDiscountPct(slug: string): number {
  return Math.round((YEARLY_DISCOUNT_BY_SLUG[slug] ?? 0) * 100);
}

export function applyYearlyDiscount(monthlyUsd: number, slug: string): number {
  const discount = YEARLY_DISCOUNT_BY_SLUG[slug] ?? 0;
  return Math.round(monthlyUsd * (1 - discount));
}

const JPY_LIKE: ReadonlySet<Currency> = new Set(["JPY"]);

export function formatMoney(amount: number, currency: Currency, locale?: string): string {
  const fallbackLocale = currency === "INR" ? "en-IN" : "en-US";
  return new Intl.NumberFormat(locale ?? fallbackLocale, {
    style: "currency",
    currency,
    maximumFractionDigits: JPY_LIKE.has(currency) ? 0 : 0,
  }).format(amount);
}
