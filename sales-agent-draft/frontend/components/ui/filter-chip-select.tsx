"use client";

import { cn } from "@/lib/utils";

interface FilterChipSelectProps {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { label: string; count?: number }[];
}

export function FilterChipSelect({ label, value, onChange, options }: FilterChipSelectProps) {
  const isActive = value !== "all";
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={cn(
        "py-0.5 pl-2 pr-5 rounded border text-[11px] cursor-pointer outline-none appearance-none",
        "bg-[url('data:image/svg+xml,%3Csvg%20xmlns=%27http://www.w3.org/2000/svg%27%20width=%2710%27%20height=%2710%27%20viewBox=%270%200%2024%2024%27%20fill=%27none%27%20stroke=%27%238A8878%27%20stroke-width=%272%27%20stroke-linecap=%27round%27%20stroke-linejoin=%27round%27%3E%3Cpath%20d=%27m6%209%206%206%206-6%27/%3E%3C/svg%3E')] bg-no-repeat bg-[right_5px_center]",
        isActive
          ? "border-primary bg-primary/5 text-primary font-semibold"
          : "border-border bg-card text-muted-foreground font-normal"
      )}
    >
      <option value="all">{label}</option>
      {options.map((o, i) => (
        <option key={i} value={o.label}>
          {o.label}{o.count != null ? ` (${o.count})` : ""}
        </option>
      ))}
    </select>
  );
}
