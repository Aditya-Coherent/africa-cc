"use client"

import type { EmailTrackingEvent } from "@/lib/types"

const BADGE: Record<string, { label: string; color: string; bg: string }> = {
  replied:           { label: "Replied",           color: "var(--green)", bg: "var(--green-light)" },
  opened:            { label: "Opened",            color: "var(--blue)",  bg: "var(--blue-light)"  },
  clicked:           { label: "Clicked",           color: "var(--blue)",  bg: "var(--blue-light)"  },
  sent:              { label: "Sent",              color: "var(--text-muted)", bg: "var(--surface-raised)" },
  bounced:           { label: "Bounced",           color: "var(--red)",   bg: "var(--red-light)"   },
  failed:            { label: "Failed",            color: "var(--red)",   bg: "var(--red-light)"   },
  out_of_office:     { label: "Out of Office",     color: "var(--amber)", bg: "var(--amber-light)" },
  delivery_delayed:  { label: "Delayed",           color: "var(--amber)", bg: "var(--amber-light)" },
  forwarded:         { label: "Forwarded",         color: "var(--blue)",  bg: "var(--blue-light)"  },
}

export function EmailTrackingBadge({ eventType }: { eventType: EmailTrackingEvent["event_type"] | null }) {
  if (!eventType) return null
  const config = BADGE[eventType]
  if (!config) return null

  return (
    <span style={{
      fontSize: 10, fontWeight: 600, padding: "2px 7px",
      borderRadius: 20, letterSpacing: "0.02em",
      color: config.color, background: config.bg,
      border: `1px solid ${config.color}44`,
    }}>
      {config.label}
    </span>
  )
}
