"use client";

import Link from "next/link";
import { ArrowLeft, Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { cn } from "@/lib/utils";

// ── Tab ───────────────────────────────────────────────────────────────

export interface DetailTab {
  key: string;
  label: string;
  icon?: React.ElementType;
  count?: number;
}

// ── Action ────────────────────────────────────────────────────────────

export interface DetailAction {
  key: string;
  label: string;
  icon?: React.ElementType;
  onClick?: () => void;
  href?: string;
  target?: string;
  disabled?: boolean;
  loading?: boolean;
  variant?: "default" | "accent" | "primary" | "danger";
  hidden?: boolean;
  status?: string;
  statusColor?: "green" | "amber" | "red";
}

// ── Props ─────────────────────────────────────────────────────────────

export interface DetailPageHeaderProps {
  backHref: string;
  backLabel?: string;
  logo?: ReactNode;
  title: string;
  titleMonospace?: boolean;
  titleSize?: number;
  subtitle?: ReactNode;
  actions?: DetailAction[];
  actionsExtra?: ReactNode;
  tabs?: DetailTab[];
  activeTab?: string;
  onTabChange?: (key: string) => void;
  banner?: ReactNode;
  className?: string;
}

// ── Action variant → Tailwind classes ─────────────────────────────────

const ACTION_CLASSES: Record<string, string> = {
  default:  "border-border bg-background text-muted-foreground hover:bg-muted",
  accent:   "border-primary/25 bg-primary/5 text-primary hover:bg-primary/10",
  primary:  "border-primary bg-primary text-primary-foreground font-semibold hover:bg-primary/90",
  danger:   "border-destructive bg-destructive/10 text-destructive font-bold hover:bg-destructive/20",
};

const STATUS_COLORS: Record<string, string> = {
  green: "var(--green)",
  amber: "var(--amber)",
  red:   "var(--red)",
};

function ActionItem({ action }: { action: DetailAction }) {
  if (action.hidden) return null;

  const { label, icon: Icon, onClick, href, target, disabled, loading, variant = "default", status, statusColor } = action;
  const classes = cn(
    "inline-flex items-center gap-1 px-3 py-1.5 rounded-[7px] text-[11px] font-medium border shrink-0 no-underline transition-opacity duration-150",
    ACTION_CLASSES[variant],
    (disabled || loading) && "opacity-65 cursor-not-allowed",
    !(disabled || loading) && "cursor-pointer",
    variant === "primary" && disabled && "bg-card text-muted-foreground border-border",
  );

  const iconEl = loading
    ? <Loader2 size={11} className="animate-spin" />
    : Icon ? <Icon size={11} /> : null;

  return (
    <>
      {href ? (
        <a href={href} target={target} rel="noopener noreferrer" className={classes}>{iconEl}{label}</a>
      ) : (
        <button onClick={onClick} disabled={disabled || loading} className={classes}>{iconEl}{label}</button>
      )}
      {status && (
        <span className="text-[10px]" style={{ color: statusColor ? STATUS_COLORS[statusColor] : undefined }}>
          {status}
        </span>
      )}
    </>
  );
}

// ── Component ─────────────────────────────────────────────────────────

export function DetailPageHeader({
  backHref,
  backLabel,
  logo,
  title,
  titleMonospace = false,
  titleSize,
  subtitle,
  actions,
  actionsExtra,
  tabs,
  activeTab,
  onTabChange,
  banner,
  className,
}: DetailPageHeaderProps) {
  const resolvedTitleSize = titleSize ?? (logo ? 22 : 15);
  const hasTabs = tabs && tabs.length > 0;

  return (
    <div className={cn("shrink-0 border-b border-border bg-card", className)}>
      {/* Identity row */}
      <div className="px-6 py-3 flex items-center gap-3">
        {/* Back button */}
        {backLabel ? (
          <Button variant="outline" size="sm" asChild className="shrink-0 text-xs gap-[5px]">
            <Link href={backHref}>
              <ArrowLeft size={11} />{backLabel}
            </Link>
          </Button>
        ) : (
          <Button variant="outline" size="icon" asChild className="shrink-0 w-8 h-8">
            <Link href={backHref}>
              <ArrowLeft size={14} />
            </Link>
          </Button>
        )}

        {backLabel && <Separator orientation="vertical" className="h-[18px]" />}

        {logo}

        {/* Title + subtitle */}
        <div className="flex-1 min-w-0">
          <div
            className={cn(
              "font-bold text-foreground truncate",
              titleMonospace ? "font-mono tracking-normal" : "font-display tracking-tight",
              subtitle && "mb-[3px]"
            )}
            style={{ fontSize: resolvedTitleSize }}
          >
            {title}
          </div>
          {subtitle && (
            <div className="flex items-center gap-2.5 text-xs text-muted-foreground flex-wrap">
              {subtitle}
            </div>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {actionsExtra}
          {actions?.map((action) => <ActionItem key={action.key} action={action} />)}
        </div>
      </div>

      {/* Tab strip */}
      {hasTabs && (
        <div className="flex px-6 gap-0.5">
          {tabs.map(({ key, label, icon: Icon, count }) => {
            const active = key === activeTab;
            return (
              <button
                key={key}
                onClick={() => onTabChange?.(key)}
                className={cn(
                  "flex items-center gap-1.5 px-3.5 py-2 text-xs bg-transparent border-none cursor-pointer whitespace-nowrap -mb-px transition-colors duration-150",
                  "border-b-2",
                  active
                    ? "font-bold text-foreground border-b-primary"
                    : "font-medium text-muted-foreground border-b-transparent"
                )}
              >
                {Icon && <Icon size={12} />}
                {label}
                {count != null && (
                  <span className={cn(
                    "text-[9px] px-[5px] py-px rounded-full font-bold",
                    active
                      ? "bg-primary/10 text-primary"
                      : "bg-muted text-muted-foreground/60"
                  )}>
                    {count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Banner */}
      {banner && <div className="px-6 pb-3">{banner}</div>}
    </div>
  );
}
