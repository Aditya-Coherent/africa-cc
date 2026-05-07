"use client";

import { ArrowUpDown } from "lucide-react";
import { cn } from "@/lib/utils";

export interface SortOption<K extends string = string> {
  key: K;
  label: string;
}

export interface SortButtonGroupProps<K extends string = string> {
  options: SortOption<K>[];
  activeKey: K;
  onSort: (key: K) => void;
  /** When defined, shows direction arrow on active button (Leads pattern) */
  sortAsc?: boolean;
  /** "outlined" = Leads (border per button), "pill" = Companies (filled active) */
  variant?: "outlined" | "pill";
}

export function SortButtonGroup<K extends string>({
  options,
  activeKey,
  onSort,
  sortAsc,
  variant = "outlined",
}: SortButtonGroupProps<K>) {
  if (variant === "pill") {
    return (
      <div className="flex items-center gap-[3px]">
        <ArrowUpDown size={11} className="text-muted-foreground" />
        {options.map((opt) => (
          <button
            key={opt.key}
            onClick={() => onSort(opt.key)}
            className={cn(
              "px-2 py-[3px] rounded-[5px] border-none text-[11px] cursor-pointer transition-all duration-150",
              activeKey === opt.key
                ? "bg-primary text-primary-foreground font-semibold"
                : "bg-transparent text-muted-foreground font-normal"
            )}
          >
            {opt.label}
          </button>
        ))}
      </div>
    );
  }

  return (
    <div className="flex gap-1">
      {options.map((opt) => (
        <button
          key={opt.key}
          onClick={() => onSort(opt.key)}
          className={cn(
            "flex items-center gap-1 px-2.5 py-[5px] rounded-[7px] text-[11px] font-medium cursor-pointer border",
            activeKey === opt.key
              ? "bg-muted border-border text-foreground"
              : "bg-card border-border text-muted-foreground"
          )}
        >
          <ArrowUpDown size={10} />
          {opt.label}
          {activeKey === opt.key && sortAsc !== undefined && (
            <span className="text-[9px]">{sortAsc ? "↑" : "↓"}</span>
          )}
        </button>
      ))}
    </div>
  );
}
