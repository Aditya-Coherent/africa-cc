"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import {
	Empty,
	EmptyContent,
	EmptyDescription,
	EmptyHeader,
	EmptyTitle,
} from "@/components/ui/empty";
import { HomeIcon, LayoutDashboardIcon } from "lucide-react";
import { listProfiles } from "@/lib/api";

export function NotFoundPage() {
	const [loggedIn, setLoggedIn] = useState<boolean | null>(null);

	useEffect(() => {
		listProfiles()
			.then(() => setLoggedIn(true))
			.catch(() => setLoggedIn(false));
	}, []);

	return (
		<div
			className="relative flex min-h-screen w-full items-center justify-center overflow-hidden"
			style={{ background: "var(--bg)" }}
		>
			<div
				aria-hidden
				className="pointer-events-none absolute inset-0"
				style={{
					background:
						"radial-gradient(ellipse 80% 60% at 50% 40%, var(--accent-glow) 0%, transparent 70%)",
				}}
			/>
			<Empty className="relative max-w-none gap-10">
				<EmptyHeader className="max-w-2xl gap-3">
					<EmptyTitle
						className="font-display mask-b-from-20% mask-b-to-80% gradient-text font-extrabold tracking-tight text-[clamp(10rem,28vw,24rem)] leading-[0.95]"
					>
						404
					</EmptyTitle>
					<EmptyDescription
						className="-mt-12 text-nowrap text-xl md:text-2xl"
						style={{ color: "var(--text-secondary)" }}
					>
						The page you're looking for might have been <br />
						moved or doesn't exist.
					</EmptyDescription>
				</EmptyHeader>
				<EmptyContent>
					<div className="flex gap-3">
						<Button asChild size="lg" className="landing-btn-primary text-base h-12 px-6">
							<Link href="/">
								<HomeIcon data-icon="inline-start" />
								Go Home
							</Link>
						</Button>

						{loggedIn && (
							<Button asChild size="lg" variant="outline" className="landing-btn-light text-base h-12 px-6">
								<Link href="/dashboard">
									<LayoutDashboardIcon data-icon="inline-start" />
									Dashboard
								</Link>
							</Button>
						)}
					</div>
				</EmptyContent>
			</Empty>
		</div>
	);
}
