"use client";

import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** Reusable uppercase section label used across pages */
export function SectionLabel({ children }: { children: ReactNode }) {
  return (
    <div className="text-[11px] font-bold text-muted-foreground tracking-[0.06em] mb-2.5">
      {children}
    </div>
  );
}

export interface PageHeaderProps {
  /** Page title (h1, font-display) */
  title: string;
  /** Font size override. Default 19 */
  titleSize?: number;
  /** Inline content after the title (badges, counts) */
  titleAdornment?: ReactNode;
  /** Right-aligned actions (buttons, badges) */
  actions?: ReactNode;
  /** Row below the title (search bar + controls) */
  searchRow?: ReactNode;
  /** Row below search (filter chips) */
  filterRow?: ReactNode;
  /** Tab strip flush with the border-bottom (removes bottom padding) */
  tabStrip?: ReactNode;
  className?: string;
}

export function PageHeader({
  title,
  titleSize = 19,
  titleAdornment,
  actions,
  searchRow,
  filterRow,
  tabStrip,
  className,
}: PageHeaderProps) {
  return (
    <div
      className={cn(
        "px-6 border-b border-border bg-card shrink-0",
        !tabStrip && "pb-0",
        className
      )}
    >
      {/* Title row — hidden on mobile (shell's top bar shows title there), visible on desktop */}
      <div className="hidden md:flex items-center gap-2.5 h-12">
        <h1
          className="font-display text-foreground tracking-tight"
          style={{ fontSize: titleSize }}
        >
          {title}
        </h1>
        {titleAdornment}
        <div className="ml-auto flex items-center gap-2">
{actions}
        </div>
      </div>

      {searchRow && <div className="pt-3 md:pt-0 pb-3">{searchRow}</div>}
      {filterRow && <div className="pb-3">{filterRow}</div>}
      {tabStrip}
    </div>
  );
}
