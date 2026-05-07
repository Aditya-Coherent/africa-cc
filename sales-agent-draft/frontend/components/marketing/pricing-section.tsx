"use client";
import { cn } from "@/lib/utils";
import NumberFlow from "@number-flow/react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import React from "react";
import { type FREQUENCY, FrequencyToggle } from "@/components/marketing/frequency-toggle";
import { StarIcon, CheckCircleIcon, Loader2 } from "lucide-react";
import type { PlanInfo } from "@/lib/types";
import type { Currency } from "@/lib/region";
import { CURRENCY_COOKIE } from "@/lib/region";
import { convertFromUsd, withTax, TAX_BY_CURRENCY, applyYearlyDiscount, yearlyDiscountPct, formatMoney } from "@/lib/pricing";

// ── Razorpay types ────────────────────────────────────────────────────────────
declare global {
  interface Window {
    Razorpay: new (options: Record<string, unknown>) => {
      open(): void;
      on(event: string, handler: (response: Record<string, unknown>) => void): void;
    };
  }
}

function loadRazorpayScript(): Promise<boolean> {
  return new Promise((resolve) => {
    if (typeof window !== "undefined" && window.Razorpay) { resolve(true); return; }
    // Remove any previous failed script tag before retrying
    const existing = document.getElementById("rzp-script");
    if (existing) existing.remove();
    const script = document.createElement("script");
    script.id  = "rzp-script";
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.async = true;
    script.onload  = () => resolve(true);
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

// Compare-at (list / "was") prices in USD. These are the crossed-out prices shown
// next to the current sale price. Confirm and update each quarter with the team.
// Rough translator shown under each tier's "N companies/month" line.
// One company yields ~this many outbound emails/mo across cadenced touches.
// 15 base touches × 5 cadence steps (1-way / 2-way / 3-way back-and-forth) = 75.
// Tweak in one place to adjust the marketing copy across all tiers.
const EMAILS_PER_COMPANY = 75;

const COMPARE_AT_USD: Partial<Record<string, number>> = {
	starter:      75,   // original list → now $49
	professional: 110,  // original list → now $75
	growth:       150,  // original list → now $110
};

// Marketing copy for tier features. Overrides whatever the backend API returns
// so we can iterate on the pricing page without a backend restart / re-seed.
// Lines starting with "Everything in X, plus:" render as a section divider.
// First line in each tier MUST start with "N companies/month" — that's how the
// email-count translator picks up the multiplier.
const MARKETING_FEATURES: Record<string, string[]> = {
	starter: [
		"60 companies/month",
		"All pipeline modes",
		"AI email drafts with personalization",
		"Outlook Configuration",
		"Email support",
	],
	professional: [
		"100 companies/month",
		"Everything in Starter, plus:",
		"Lead scoring & ICP matching",
		"Industry trend reports",
		"Priority email support",
	],
	growth: [
		"150 companies/month",
		"Everything in Professional, plus:",
		"API access",
		"Dedicated Account Manager",
		"1-hour priority support SLA",
	],
	enterprise: [
		"Custom volume",
		"Everything in Growth, plus:",
		"SSO & SCIM provisioning",
		"Dedicated manager & onboarding",
		"99.9% uptime SLA",
		"Custom integrations & data residency",
	],
};

type Plan = {
	slug: string;
	name: string;
	priceMonthlyLocal: number;
	priceYearlyLocal: number;
	compareAtLocal: number | null;
	features: string[];
	isPopular: boolean;
};

function toDisplayPlan(p: PlanInfo, currency: Currency): Plan {
	const monthlyUsd = p.price_monthly / 100;
	const yearlyUsd = applyYearlyDiscount(monthlyUsd, p.slug);
	const compareAtUsd = COMPARE_AT_USD[p.slug] ?? null;
	return {
		slug: p.slug,
		name: p.name,
		priceMonthlyLocal: convertFromUsd(monthlyUsd, currency),
		priceYearlyLocal: convertFromUsd(yearlyUsd, currency),
		compareAtLocal: compareAtUsd !== null ? convertFromUsd(compareAtUsd, currency) : null,
		features: MARKETING_FEATURES[p.slug] ?? p.features,
		isPopular: Boolean(p.is_popular),
	};
}

interface PricingSectionProps {
	plans: PlanInfo[];
	currency: Currency;
}

const PENDING_PLAN_KEY = "cc_pending_plan";

export function PricingSection({ plans, currency: initialCurrency }: PricingSectionProps) {
	const [frequency, setFrequency] = React.useState<"monthly" | "yearly">("monthly");
	const [isLoggedIn, setIsLoggedIn] = React.useState<boolean | null>(null); // null = loading
	const [isRegistered, setIsRegistered] = React.useState(false);
	const [currency, setCurrency] = React.useState<Currency>(initialCurrency);

	const displayPlans = plans.map((p) => toDisplayPlan(p, currency));

	function handleCurrencyChange(c: Currency) {
		setCurrency(c);
		// Persist via cookie so server picks it up on next page load
		document.cookie = `${CURRENCY_COOKIE}=${c};path=/;max-age=${60 * 60 * 24 * 365};SameSite=Lax`;
	}


	// Check auth state on mount.
	// Strategy: call /api/proxy/api/v1/billing/current normally (no redirect:manual).
	// - 200 with JSON  → logged in, has subscription
	// - 401 / network  → not logged in
	// - redirect (307) → Next.js middleware redirected us — not logged in
	// We detect the redirect case by checking if the final URL is /login.
	React.useEffect(() => {
		const controller = new AbortController();
		const timeout = setTimeout(() => { controller.abort(); setIsLoggedIn(false); }, 5000);

		fetch("/api/proxy/api/v1/billing/current", {
			cache: "no-store",
			signal: controller.signal,
			credentials: "include",
		})
			.then(r => {
				clearTimeout(timeout);
				// If we were redirected to /login the response URL contains "login"
				const redirectedToLogin = r.url?.includes("/login");
				if (r.ok && !redirectedToLogin) {
					setIsLoggedIn(true);
					setIsRegistered(true);
					return r.json();
				} else {
					setIsLoggedIn(false);
				}
			})
			.catch(() => { clearTimeout(timeout); setIsLoggedIn(false); });

		return () => { clearTimeout(timeout); controller.abort(); };
	}, []);

	// After returning from login, auto-trigger pending payment
	React.useEffect(() => {
		if (isLoggedIn !== true) return;
		const pending = localStorage.getItem(PENDING_PLAN_KEY);
		if (!pending) return;
		try {
			const { slug, cycle } = JSON.parse(pending);
			localStorage.removeItem(PENDING_PLAN_KEY);
			// Delay so Razorpay script + page fully settle before modal opens
			setTimeout(() => {
				window.dispatchEvent(new CustomEvent("cc:trigger-payment", { detail: { slug, cycle } }));
			}, 1000);
		} catch { localStorage.removeItem(PENDING_PLAN_KEY); }
	}, [isLoggedIn]);

	return (
		<div className="flex w-full flex-col items-center justify-center space-y-6">
			<FrequencyToggle frequency={frequency} setFrequency={setFrequency} />
			<div className="mx-auto grid w-full max-w-6xl grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
				{displayPlans.map((plan) => (
					<PricingCard
						frequency={frequency}
						key={plan.slug}
						plan={plan}
						currency={currency}
						isLoggedIn={isLoggedIn}
						isRegistered={isRegistered}
					/>
				))}
			</div>
		</div>
	);
}

type PricingCardProps = React.ComponentProps<"div"> & {
	plan: Plan;
	currency: Currency;
	frequency?: FREQUENCY;
	isLoggedIn?: boolean | null;
	isRegistered?: boolean;
};

export function PricingCard({
	plan,
	currency,
	className,
	frequency = "monthly",
	isLoggedIn = null,
	isRegistered = false,
	...props
}: PricingCardProps) {
	const isPopular = plan.isPopular;
	const isEnterprise = plan.slug === "enterprise";
	const price = frequency === "yearly" ? plan.priceYearlyLocal : plan.priceMonthlyLocal;
	const tax = withTax(price, currency);
	const discountPct = yearlyDiscountPct(plan.slug);
	const [paying, setPaying] = React.useState(false);
	const [payError, setPayError] = React.useState<string | null>(null);

	// Listen for auto-trigger after returning from login
	React.useEffect(() => {
		function onTrigger(e: Event) {
			const { slug, cycle } = (e as CustomEvent).detail;
			if (slug === plan.slug) triggerPayment(cycle);
		}
		window.addEventListener("cc:trigger-payment", onTrigger);
		return () => window.removeEventListener("cc:trigger-payment", onTrigger);
	// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [plan.slug, frequency]);

	async function triggerPayment(billingCycle = frequency) {
		setPayError(null);
		setPaying(true);
		try {
			const loaded = await loadRazorpayScript();
			if (!loaded) { setPayError("Payment gateway failed to load. Try again."); setPaying(false); return; }

			const orderRes = await fetch("/api/proxy/api/v1/billing/create-order", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ plan_slug: plan.slug, billing_cycle: billingCycle }),
			});
			if (!orderRes.ok) {
				const e = await orderRes.json();
				setPayError(e.detail || "Could not create order");
				setPaying(false);
				return;
			}
			const order = await orderRes.json();

			const rzp = new window.Razorpay({
				key:         order.key_id,
				amount:      order.amount,
				currency:    order.currency,
				name:        "CoherentConnect",
				description: `${order.plan_name} — ${billingCycle}`,
				order_id:    order.order_id,
				theme:       { color: "#D4812A" },
				modal: { ondismiss: () => setPaying(false) },
				handler: async (response: { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }) => {
					try {
						const verifyRes = await fetch("/api/proxy/api/v1/billing/verify-payment", {
							method: "POST",
							headers: { "Content-Type": "application/json" },
							body: JSON.stringify({
								razorpay_order_id:   response.razorpay_order_id,
								razorpay_payment_id: response.razorpay_payment_id,
								razorpay_signature:  response.razorpay_signature,
								plan_slug:           plan.slug,
								billing_cycle:       billingCycle,
							}),
						});
						if (verifyRes.ok) {
							// Plan activated — go to onboarding if new user, dashboard if existing
							window.location.href = isRegistered ? "/dashboard" : "/onboarding";
						} else {
							const e = await verifyRes.json();
							setPayError(e.detail || "Payment verification failed");
						}
					} catch {
						setPayError("Payment verification failed. Contact support.");
					} finally {
						setPaying(false);
					}
				},
			});
			// Handle payment failure — Razorpay fires this instead of handler on failure
			rzp.on("payment.failed", (response: Record<string, unknown>) => {
				setPaying(false);
				const err = response.error as Record<string, string> | undefined;
				const reason = err?.description || err?.reason || "Payment failed";
				const code   = err?.code || "";
				// Map common Razorpay error codes to user-friendly messages
				const MSG: Record<string, string> = {
					"BAD_REQUEST_ERROR":    "Payment was declined. Please try a different card or UPI.",
					"GATEWAY_ERROR":        "Bank gateway error. Please try again in a moment.",
					"SERVER_ERROR":         "Payment server error. Please try again.",
					"PAYMENT_CANCELLED":    "Payment was cancelled.",
					"PAYMENT_TIMEOUT":      "Payment timed out. Please try again.",
					"BAD_REQUEST":          "Invalid payment details. Please check and retry.",
				};
				setPayError(MSG[code] || reason);
			});

			rzp.open();
		} catch {
			setPayError("Something went wrong. Please try again.");
			setPaying(false);
		}
	}

	async function handlePayment() {
		if (isEnterprise) return;

		// If auth state is still loading, wait briefly then retry
		if (isLoggedIn === null) return;

		if (!isLoggedIn) {
			// Save plan intent to localStorage so we auto-trigger after login returns
			localStorage.setItem(PENDING_PLAN_KEY, JSON.stringify({ slug: plan.slug, cycle: frequency }));
			// Redirect to login — returnTo brings them back to /pricing
			// Don't force google-oauth2 so they can also use email login
			window.location.href = `/auth/login?returnTo=${encodeURIComponent("/pricing")}`;
			return;
		}

		triggerPayment();
	}

	return (
		<div
			className={cn(
				"relative flex w-full flex-col overflow-hidden rounded-2xl",
				className,
			)}
			style={{
				background: "var(--surface)",
				border: isPopular ? "2px solid var(--accent)" : "1px solid var(--border)",
				boxShadow: isPopular ? "0 0 0 4px var(--accent-light), var(--shadow-sm)" : "var(--shadow-sm)",
			}}
			key={plan.slug}
			{...props}
		>
			<div
				style={{
					padding: 16,
					borderBottom: "1px solid var(--border)",
					background: isPopular ? "var(--surface-raised)" : undefined,
					minHeight: 130,
				}}
			>
				<AnimatePresence mode="wait">
					<div className="absolute top-2 right-2 z-10 flex items-center gap-2">
						{isPopular && (
							<motion.div
								key="popular-badge"
								layout
								transition={{ duration: 0.1 }}
								style={{
									display: "flex", alignItems: "center", gap: 4,
									padding: "2px 8px", borderRadius: 6, fontSize: 12,
									background: "var(--accent)",
									color: "var(--text-on-accent)",
								}}
							>
								<StarIcon style={{ width: 12, height: 12 }} className="fill-current" />
								Popular
							</motion.div>
						)}

						{frequency === "yearly" && discountPct > 0 && (
							<motion.div
								animate={{ opacity: 1 }}
								exit={{ opacity: 0 }}
								initial={{ opacity: 0 }}
								key="discount-badge"
								layout
								transition={{ duration: 0.15 }}
								style={{
									display: "flex", alignItems: "center", gap: 4,
									padding: "2px 8px", borderRadius: 6, fontSize: 11,
									background: "var(--green)",
									color: "#fff",
								}}
							>
								{discountPct}% off
							</motion.div>
						)}
					</div>
				</AnimatePresence>

				<div style={{ fontSize: 16, fontWeight: 600, color: "var(--text)", marginBottom: 12 }}>{plan.name}</div>
				<h3 className="mb-1 flex items-end gap-2">
					{isEnterprise ? (
						<span style={{ fontSize: 26, fontWeight: 800, color: "var(--text)" }}>Custom</span>
					) : (
						<>
							{/* Same compare-at crossed out on both tabs — yearly just shows cheaper /mo equiv */}
							{plan.compareAtLocal !== null && (
								<span style={{ fontSize: 15, fontWeight: 500, color: "var(--text-muted)", textDecoration: "line-through", alignSelf: "center" }}>
									{formatMoney(plan.compareAtLocal, currency)}
								</span>
							)}
							<NumberFlow
								className="font-extrabold text-3xl [&::part(suffix)]:font-normal [&::part(suffix)]:text-base"
								style={{ color: "var(--text)" }}
								format={{ style: "currency", currency, notation: "compact", maximumFractionDigits: 0 }}
								suffix="/mo"
								value={price}
							/>
						</>
					)}
				</h3>
				{!isEnterprise && tax && (
					<p style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
						+{tax.label} → {formatMoney(tax.gross, currency)}/mo total
					</p>
				)}
				{isEnterprise && (
					<p style={{ fontSize: 11, color: "var(--text-muted)", marginBottom: 4 }}>
						tailored to your team
					</p>
				)}
			</div>

			<div
				style={{
					padding: "20px 16px 28px",
					display: "flex", flexDirection: "column", gap: 10,
					flexGrow: 1,
					background: isPopular ? "var(--surface-raised)" : undefined,
				}}
			>
				{plan.features.map((feature) => {
					const match = feature.match(/^(\d+)\s*companies\/month/i);
					const emails = match ? Number(match[1]) * EMAILS_PER_COMPANY : null;
					const isStackHeader = /^Everything in .+, plus:?$/i.test(feature);
					if (isStackHeader) {
						return (
							<div
								key={feature}
								style={{
									fontSize: 11,
									fontWeight: 600,
									color: "var(--text-muted)",
									textTransform: "uppercase",
									letterSpacing: "0.04em",
									marginTop: 4,
									marginBottom: 2,
									paddingTop: 6,
									borderTop: "1px dashed var(--border)",
								}}
							>
								{feature}
							</div>
						);
					}
					return (
						<div key={feature} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
							<div style={{ display: "flex", alignItems: "center", gap: 8 }}>
								<CheckCircleIcon style={{ width: 13, height: 13, color: "var(--green)", flexShrink: 0 }} />
								<span style={{ fontSize: 12, color: "var(--text-secondary)" }}>{feature}</span>
							</div>
							{emails !== null && (
								<div
									style={{
										display: "flex",
										alignItems: "baseline",
										gap: 6,
										paddingLeft: 21,
										marginTop: 1,
									}}
								>
									<span
										style={{
											fontSize: 18,
											fontWeight: 700,
											letterSpacing: "-0.01em",
											color: "var(--accent)",
											lineHeight: 1,
										}}
									>
										{emails.toLocaleString()}
									</span>
									<span style={{ fontSize: 11, color: "var(--text-muted)" }}>
										emails/mo
									</span>
								</div>
							)}
						</div>
					);
				})}
			</div>

			<div
				style={{
					marginTop: "auto",
					padding: 12,
					borderTop: "1px solid var(--border)",
					background: isPopular ? "var(--surface-raised)" : undefined,
				}}
			>
				{/* Already registered — go straight to dashboard */}
				{isRegistered ? (
					<Link
						href="/dashboard"
						style={{
							display: "flex", alignItems: "center", justifyContent: "center",
							width: "100%", padding: "10px 16px", borderRadius: 8,
							fontSize: 13, fontWeight: 600, textDecoration: "none",
							transition: "opacity 150ms",
							...(isPopular
								? { background: "var(--accent)", color: "var(--text-on-accent)" }
								: { background: "var(--surface-raised)", color: "var(--text)", border: "1px solid var(--border)" }
							),
						}}
						onMouseEnter={(e) => e.currentTarget.style.opacity = "0.85"}
						onMouseLeave={(e) => e.currentTarget.style.opacity = "1"}
					>
						Open App
					</Link>
				) : isEnterprise ? (
					<a
						href="https://calendly.com/aditya-jha-coherentmarketinsights/30min"
						target="_blank"
						rel="noopener noreferrer"
						style={{
							display: "flex", alignItems: "center", justifyContent: "center",
							width: "100%", padding: "10px 16px", borderRadius: 8,
							fontSize: 13, fontWeight: 600, textDecoration: "none",
							background: "var(--surface-raised)", color: "var(--text)", border: "1px solid var(--border)",
							transition: "opacity 150ms",
						}}
						onMouseEnter={(e) => e.currentTarget.style.opacity = "0.85"}
						onMouseLeave={(e) => e.currentTarget.style.opacity = "1"}
					>
						Contact sales
					</a>
				) : (
					<>
						<button
							onClick={handlePayment}
							disabled={paying}
							style={{
								display: "flex", alignItems: "center", justifyContent: "center", gap: 6,
								width: "100%", padding: "10px 16px", borderRadius: 8,
								fontSize: 13, fontWeight: 600, cursor: paying ? "wait" : "pointer",
								border: "none", transition: "opacity 150ms",
								opacity: paying ? 0.7 : 1,
								...(isPopular
									? { background: "var(--accent)", color: "var(--text-on-accent)" }
									: { background: "var(--surface-raised)", color: "var(--text)", border: "1px solid var(--border)" }
								),
							}}
							onMouseEnter={(e) => { if (!paying) e.currentTarget.style.opacity = "0.85"; }}
							onMouseLeave={(e) => { if (!paying) e.currentTarget.style.opacity = "1"; }}
						>
							{paying || isLoggedIn === null ? <Loader2 size={13} style={{ animation: "spin 1s linear infinite" }} /> : null}
							{paying ? "Processing…" : isLoggedIn === null ? "Loading…" : "Get started"}
						</button>
						{payError && (
							<p style={{ fontSize: 11, color: "var(--red, #e05252)", marginTop: 6, textAlign: "center" }}>
								{payError}
							</p>
						)}
					</>
				)}
			</div>
		</div>
	);
}

