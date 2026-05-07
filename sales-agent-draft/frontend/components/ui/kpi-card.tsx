"use client";

import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

interface KpiCardProps {
  value: string | number;
  label: string;
  description?: string;
  color?: string;
  loading?: boolean;
}

export function KpiCard({ value, label, description, color, loading }: KpiCardProps) {
  return (
    <Card className="p-4 px-[18px] flex flex-col gap-1">
      {loading ? (
        <>
          <Skeleton className="h-[24px] w-[40%] mb-[3px]" />
          <Skeleton className="h-[11px] w-[55%] mb-[3px]" />
          {description !== undefined && <Skeleton className="h-[10px] w-[70%]" />}
        </>
      ) : (
        <>
          <div
            className="num text-[26px] font-bold leading-none tracking-tight"
            style={color ? { color } : undefined}
          >
            {value}
          </div>
          <div className="text-xs font-semibold text-foreground mt-0.5">
            {label}
          </div>
          {description && (
            <div className="text-[11px] text-muted-foreground leading-snug">
              {description}
            </div>
          )}
        </>
      )}
    </Card>
  );
}
