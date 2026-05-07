"use client";

import { useEffect, useState } from "react";
import { storage } from "@/lib/storage";
import { XIcon } from "lucide-react";

/** Visual + semantic kind. Drives the default badge label and color. */
export type LatestChangeKind = "new" | "feature" | "tip" | "beta" | "update";

const KIND_DEFAULTS: Record<LatestChangeKind, { label: string; color: string }> = {
	// "new" stays muted-gray to preserve the current visual; other kinds get a tint
	new:     { label: "NEW",     color: "var(--text-muted)" },
	feature: { label: "FEATURE", color: "var(--accent)" },
	tip:     { label: "TIP",     color: "var(--green)" },
	beta:    { label: "BETA",    color: "var(--amber)" },
	update:  { label: "UPDATE",  color: "var(--text-muted)" },
};

export interface LatestChangeProps {
	/** Hard-disable. Returns null when false. Default: true. */
	enabled?: boolean;
	/** Visual kind. Picks default badge label + color. Default: "new". */
	kind?: LatestChangeKind;
	/** Override the badge label (e.g. "LIMITED"). Falls back to KIND_DEFAULTS[kind].label. */
	badge?: string;
	title: string;
	description: string;
	/** CTA link shown at the bottom. Optional — omit for purely informational tips. */
	cta?: { href: string; label: string };
	/**
	 * If provided, dismissals persist to localStorage under this key so the widget
	 * stays hidden across navigations/reloads. Bump the suffix (e.g. _v2) when you
	 * change the message and want previously-dismissed users to see it again.
	 * If omitted, dismissal is per-mount only.
	 */
	storageKey?: string;
}

export function LatestChange({
	enabled = true,
	kind = "new",
	badge,
	title,
	description,
	cta,
	storageKey,
}: LatestChangeProps) {
	const [isOpen, setIsOpen] = useState(true);

	// Hydrate dismissal state from localStorage on mount.
	useEffect(() => {
		if (!storageKey) return;
		if (storage.get(storageKey) === "dismissed") setIsOpen(false);
	}, [storageKey]);

	if (!enabled || !isOpen) return null;

	const handleDismiss = () => {
		setIsOpen(false);
		if (storageKey) {
			storage.set(storageKey, "dismissed");
		}
	};

	const kindDefaults = KIND_DEFAULTS[kind];
	const badgeLabel = badge ?? kindDefaults.label;

	return (
		<div
			className="group/latest-change"
			style={{
				position: "relative",
				display: "flex",
				flexDirection: "column",
				gap: 3,
				padding: "10px 12px 8px",
				borderRadius: 8,
				border: "1px solid var(--border)",
				background: "var(--surface-raised)",
				overflow: "hidden",
				margin: "4px 0",
			}}
		>
			<span style={{ fontSize: 9, fontFamily: "var(--font-mono)", color: kindDefaults.color, letterSpacing: "0.08em", fontWeight: 300 }}>
				{badgeLabel}
			</span>
			<p style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", margin: 0 }}>{title}</p>
			<span style={{ fontSize: 10, color: "var(--text-muted)" }}>
				{description}
			</span>
			{cta && (
				<a
					href={cta.href}
					style={{ fontSize: 11, color: "var(--accent)", textDecoration: "none", marginTop: 2, fontWeight: 500 }}
				>
					{cta.label}
				</a>
			)}
			<button
				onClick={handleDismiss}
				style={{
					position: "absolute", top: 6, right: 6,
					width: 20, height: 20, borderRadius: "50%",
					border: "none", background: "transparent",
					cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center",
					color: "var(--text-muted)", transition: "opacity 150ms",
				}}
				className="opacity-0 group-hover/latest-change:opacity-100"
				aria-label="Dismiss"
			>
				<XIcon style={{ width: 12, height: 12 }} />
			</button>
		</div>
	);
}
