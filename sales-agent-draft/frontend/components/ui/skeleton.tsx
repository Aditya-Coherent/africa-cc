import { cn } from "@/lib/utils"

/**
 * Single source of truth for skeleton loading anywhere in the app.
 * Uses the global `.skeleton` shimmer from globals.css.
 *
 * Usage:
 *   <Skeleton className="h-4 w-32" />              // any shape, any size
 *   <Skeleton w="60%" h={14} />                    // raw style props (px or %)
 *   <Skeleton circle size={36} />                  // circular
 *   <SkeletonText lines={3} />                     // multi-line text block
 *   <SkeletonCard />                               // generic card row (logo + text)
 *   <SkeletonGrid count={6} columns={3} />         // grid of cards
 *   <SkeletonRow />                                // single row (avatar + 2 lines)
 */

interface SkeletonProps extends Omit<React.ComponentProps<"div">, "color"> {
  /** Width: number = px, string = passed through ("60%", "10rem") */
  w?: number | string;
  /** Height: number = px, string = passed through */
  h?: number | string;
  /** Render as a circle (size sets both w/h) */
  circle?: boolean;
  /** Diameter for circle, in px */
  size?: number;
  /** Border-radius override (number = px) */
  radius?: number | string;
}

export function Skeleton({
  className, style, w, h, circle, size, radius, ...rest
}: SkeletonProps) {
  const inline: React.CSSProperties = { ...style };
  if (circle) {
    const s = size ?? 32;
    inline.width = s; inline.height = s; inline.borderRadius = "50%";
  } else {
    if (w !== undefined) inline.width = typeof w === "number" ? `${w}px` : w;
    if (h !== undefined) inline.height = typeof h === "number" ? `${h}px` : h;
    if (radius !== undefined) inline.borderRadius = typeof radius === "number" ? `${radius}px` : radius;
  }
  return <div data-slot="skeleton" className={cn("skeleton", className)} style={inline} {...rest} />;
}

/** Multi-line text skeleton — last line is shorter for natural look */
export function SkeletonText({
  lines = 3, className, lineHeight = 11, gap = 6,
}: {
  lines?: number; className?: string; lineHeight?: number; gap?: number;
}) {
  return (
    <div className={className} style={{ display: "flex", flexDirection: "column", gap }}>
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton
          key={i}
          h={lineHeight}
          w={i === lines - 1 ? "60%" : i === 0 ? "85%" : "95%"}
          radius={4}
        />
      ))}
    </div>
  );
}

/** Generic card row: small icon/avatar + title line + meta line. Use for lists. */
export function SkeletonRow({
  avatar = true, lines = 2, className, padding = "12px 14px",
}: {
  avatar?: boolean; lines?: number; className?: string; padding?: string;
}) {
  return (
    <div className={cn("card", className)} style={{ padding, display: "flex", alignItems: "center", gap: 10 }}>
      {avatar && <Skeleton circle size={32} />}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 6 }}>
        {Array.from({ length: lines }).map((_, i) => (
          <Skeleton
            key={i}
            h={i === 0 ? 13 : 10}
            w={i === 0 ? "55%" : "35%"}
            radius={4}
          />
        ))}
      </div>
    </div>
  );
}

/** Card-shaped block — rectangular padded container with text rows. */
export function SkeletonCard({
  className, lines = 3, header = true, padding = "14px 16px",
}: {
  className?: string; lines?: number; header?: boolean; padding?: string;
}) {
  return (
    <div className={cn("card", className)} style={{ padding }}>
      {header && (
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 10 }}>
          <Skeleton circle size={36} />
          <div style={{ flex: 1 }}>
            <Skeleton h={13} w="60%" radius={4} className="mb-1.5" />
            <Skeleton h={10} w="40%" radius={4} />
          </div>
        </div>
      )}
      <SkeletonText lines={lines} />
    </div>
  );
}

/** Grid of card skeletons — useful for list/grid loading states. */
export function SkeletonGrid({
  count = 6, columns = 3, gap = 10, minColWidth = 280, variant = "card",
}: {
  count?: number; columns?: number; gap?: number; minColWidth?: number;
  variant?: "card" | "row";
}) {
  const Item = variant === "row" ? SkeletonRow : SkeletonCard;
  return (
    <div style={{
      display: "grid",
      gridTemplateColumns: `repeat(auto-fill, minmax(${minColWidth}px, 1fr))`,
      gap,
    }}>
      {Array.from({ length: count }).map((_, i) => <Item key={i} />)}
    </div>
  );
}
