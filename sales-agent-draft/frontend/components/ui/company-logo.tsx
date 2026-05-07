"use client";

import { useState } from "react";
import { Building2 } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Company logo with fallback chain: scraped logo (if provided) → logo.dev (real corporate
 * logo DB) → Google Favicon → Building2 icon. Shared component used in pipeline cards,
 * search results, detail pages, and the onboarding website card.
 */
export function CompanyLogo({ domain, logoUrl, size = 36, className }: { domain?: string; logoUrl?: string | null; size?: number; className?: string }) {
  const [level, setLevel] = useState<0 | 1 | 2 | 3>(0);

  const baseClasses = cn(
    "rounded-lg bg-card flex items-center justify-center shrink-0 border overflow-hidden",
    className
  );

  // Build the fallback chain: scraped logo first if available, then logo.dev (better
  // corporate logo coverage than Google), then s2/favicons (always returns *something*).
  const srcs: string[] = [];
  if (logoUrl) srcs.push(logoUrl);
  if (domain) {
    srcs.push(`https://img.logo.dev/${domain}?token=pk_anonymous&size=128&format=png`);
    srcs.push(`https://www.google.com/s2/favicons?domain=${domain}&sz=128`);
  }

  if (srcs.length === 0 || level >= srcs.length) {
    return (
      <div className={baseClasses} style={{ width: size, height: size }}>
        <Building2 size={size * 0.44} className="text-muted-foreground" />
      </div>
    );
  }

  return (
    <div className={baseClasses} style={{ width: size, height: size }}>
      <img
        src={srcs[level]}
        alt={domain}
        width={size - 8}
        height={size - 8}
        onError={() => setLevel((l) => Math.min(l + 1, srcs.length) as 0 | 1 | 2 | 3)}
        className="object-contain"
      />
    </div>
  );
}
