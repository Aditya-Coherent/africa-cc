"use client";

import { cn } from "@/lib/utils";

/**
 * Person avatar with initials fallback.
 * Consistent styling across leads, companies, contacts.
 */
export function PersonAvatar({
  name,
  size = 36,
  variant = "accent",
}: {
  name?: string;
  size?: number;
  variant?: "accent" | "muted";
}) {
  const initials = (name || "?")
    .split(" ")
    .slice(0, 2)
    .map((w) => w[0] || "")
    .join("")
    .toUpperCase();

  const isAccent = variant === "accent";

  return (
    <div
      className={cn(
        "flex items-center justify-center shrink-0 font-extrabold",
        isAccent
          ? "bg-primary/10 border border-primary/15 text-primary"
          : "bg-muted border border-border/15 text-muted-foreground"
      )}
      style={{
        width: size,
        height: size,
        borderRadius: size * 0.25,
        fontSize: size * 0.35,
      }}
    >
      {initials}
    </div>
  );
}
