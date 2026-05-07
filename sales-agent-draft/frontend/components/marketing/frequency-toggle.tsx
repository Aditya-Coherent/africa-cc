"use client";
import { motion } from "motion/react";
import type React from "react";

export type FREQUENCY = "monthly" | "yearly";

type FrequencyToggleProps = React.ComponentProps<"div"> & {
	frequency: FREQUENCY;
	setFrequency: React.Dispatch<React.SetStateAction<FREQUENCY>>;
	frequencies?: FREQUENCY[];
};

export function FrequencyToggle({
	frequency,
	setFrequency,
	frequencies = ["monthly", "yearly"],
	...props
}: FrequencyToggleProps) {
	return (
		<div
			style={{
				display: "flex",
				width: "fit-content",
				borderRadius: 12,
				border: "1px solid var(--border)",
				background: "var(--surface)",
				padding: 4,
			}}
			{...props}
		>
			{frequencies.map((freq) => (
				<button
					key={freq}
					onClick={() => setFrequency(freq)}
					type="button"
					style={{ position: "relative", padding: "6px 18px", fontSize: 13, fontWeight: 500, cursor: "pointer", background: "none", border: "none" }}
				>
					<span style={{ position: "relative", zIndex: 1, color: frequency === freq ? "var(--text-on-accent)" : "var(--text-muted)", textTransform: "capitalize", transition: "color 200ms" }}>
						{freq}
					</span>
					{frequency === freq && (
						<motion.span
							layoutId="frequency"
							style={{
								position: "absolute", inset: 0, zIndex: 0,
								borderRadius: 8,
								background: "var(--accent)",
							}}
							transition={{ type: "spring", duration: 0.4 }}
						/>
					)}
				</button>
			))}
		</div>
	);
}
