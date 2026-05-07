"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

// ── Helpers ───────────────────────────────────────────────────────────────────

export function buildPageRange(current: number, total: number): (number | "…")[] {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const range: (number | "…")[] = [1];
  const left = Math.max(2, current - 1);
  const right = Math.min(total - 1, current + 1);
  if (left > 2) range.push("…");
  for (let i = left; i <= right; i++) range.push(i);
  if (right < total - 1) range.push("…");
  range.push(total);
  return range;
}

// ── Props ─────────────────────────────────────────────────────────────────────

export interface PaginationBarProps {
  page: number;
  totalPages: number;
  /** Total item count — used for "1–10 of 46" label */
  total: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  /** Show skeleton placeholders instead of real controls */
  loading?: boolean;
  /**
   * "footer" — inside a card (surface-raised bg, top border only, no outer rounding)
   * "bar"    — standalone floating bar (full border, surface bg)
   * @default "footer"
   */
  variant?: "footer" | "bar";
  /** Extra content aligned to the left (e.g. "46 leads") */
  label?: string;
}

// ── Component ─────────────────────────────────────────────────────────────────

export function PaginationBar({
  page,
  totalPages,
  total,
  pageSize,
  onPageChange,
  loading = false,
  variant = "footer",
  label,
}: PaginationBarProps) {
  const isFooter = variant === "footer";

  const containerClass = cn(
    "flex items-center gap-1.5 border-t border-border",
    isFooter ? "bg-muted px-4 py-2.5" : "shrink-0 h-[49px] bg-card px-6"
  );

  if (loading) {
    return (
      <div className={cn(containerClass, "justify-center")}>
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className={cn("skeleton rounded-lg h-8", i === 2 ? "w-11" : "w-8")} />
        ))}
      </div>
    );
  }

  const start = (page - 1) * pageSize;
  const pageRange = buildPageRange(page, totalPages);

  return (
    <div className={containerClass}>
      {label && (
        <span className="text-[11px] text-muted-foreground/60 mr-auto">{label}</span>
      )}

      {totalPages <= 1 ? (
        <span className="text-[11px] text-muted-foreground/60 mx-auto">
          {total} item{total !== 1 ? "s" : ""}
        </span>
      ) : (
        <>
          <div className="flex-1 flex items-center justify-center gap-1.5">
            <button
              className={cn(
                "flex items-center justify-center w-8 h-8 rounded-lg border border-border transition-colors",
                page === 1
                  ? "bg-transparent text-muted-foreground/40 opacity-40 cursor-default"
                  : "bg-card text-muted-foreground cursor-pointer"
              )}
              onClick={() => page > 1 && onPageChange(page - 1)}
              disabled={page === 1}
            >
              <ChevronLeft size={13} />
            </button>

            <div className="flex items-center gap-0.5 w-[220px] justify-center">
              {pageRange.map((item, idx) =>
                item === "…" ? (
                  <span key={`dot-${idx}`} className="text-[11px] text-muted-foreground/60 w-5 text-center">…</span>
                ) : (
                  <button
                    key={item}
                    className={cn(
                      "min-w-[32px] h-8 px-1 rounded-lg border text-xs flex items-center justify-center transition-colors",
                      item === page
                        ? "border-primary bg-primary text-primary-foreground font-bold cursor-default"
                        : "border-border bg-card text-muted-foreground font-normal cursor-pointer"
                    )}
                    onClick={() => item !== page && onPageChange(item as number)}
                  >
                    {item}
                  </button>
                )
              )}
            </div>

            <button
              className={cn(
                "flex items-center justify-center w-8 h-8 rounded-lg border border-border transition-colors",
                page === totalPages
                  ? "bg-transparent text-muted-foreground/40 opacity-40 cursor-default"
                  : "bg-card text-muted-foreground cursor-pointer"
              )}
              onClick={() => page < totalPages && onPageChange(page + 1)}
              disabled={page === totalPages}
            >
              <ChevronRight size={13} />
            </button>
          </div>

          <span className="text-[10px] text-muted-foreground/60">
            {start + 1}–{Math.min(start + pageSize, total)} of {total}
          </span>
        </>
      )}
    </div>
  );
}
