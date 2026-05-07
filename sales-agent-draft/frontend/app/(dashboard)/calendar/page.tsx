"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  X,
  Building2,
  User,
  Mail,
  CalendarDays,
  Clock,
  RefreshCw,
  ArrowRight,
  CheckCircle2,
  AlertCircle,
  Circle,
  Hourglass,
  ChevronDown,
  BarChart2,
} from "lucide-react";
import { api } from "@/lib/api";
import { usePipelineContext } from "@/contexts/pipeline-context";
import { KpiCard } from "@/components/ui/kpi-card";
import { Skeleton, SkeletonRow } from "@/components/ui/skeleton";
import type { CalendarEvent, OutreachTrackerCompany, OutreachTrackerContact } from "@/lib/types";

// ── Helpers ───────────────────────────────────────────────────────────────────

function isoToDate(s: string): Date {
  return new Date(s + (s.includes("T") ? "" : "T00:00:00"));
}

function ymd(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function monthStart(year: number, month: number): Date {
  return new Date(year, month, 1);
}

function monthEnd(year: number, month: number): Date {
  return new Date(year, month + 1, 0);
}

function addMonths(d: Date, n: number): Date {
  return new Date(d.getFullYear(), d.getMonth() + n, 1);
}

const MONTH_NAMES = [
  "January","February","March","April","May","June",
  "July","August","September","October","November","December",
];
const DAY_NAMES = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];

// ── Status styling ────────────────────────────────────────────────────────────

type Status = CalendarEvent["status"];

const STATUS_META: Record<Status, { label: string; dot: string; bg: string; text: string }> = {
  sent:      { label: "Sent",      dot: "var(--green)",  bg: "var(--green-light)",  text: "var(--green)"  },
  queued:    { label: "Queued",    dot: "var(--amber)",  bg: "var(--amber-light)",  text: "var(--amber)"  },
  scheduled: { label: "Scheduled", dot: "var(--blue)",   bg: "var(--blue-light)",   text: "var(--blue)"   },
  pending:   { label: "Pending",   dot: "var(--amber)",  bg: "var(--amber-light)",  text: "var(--amber)"  },
  failed:    { label: "Failed",    dot: "var(--red)",    bg: "var(--red-light)",    text: "var(--red)"    },
  dismissed: { label: "Dismissed", dot: "var(--text-xmuted)", bg: "var(--surface-raised)", text: "var(--text-muted)" },
};

function StatusDot({ status }: { status: Status }) {
  const m = STATUS_META[status] ?? STATUS_META.pending;
  const Icon =
    status === "sent"      ? CheckCircle2 :
    status === "failed"    ? AlertCircle  :
    status === "queued"    ? Hourglass    :
    Circle;
  return <Icon size={12} style={{ color: m.dot, flexShrink: 0 }} />;
}

function StatusBadge({ status }: { status: Status }) {
  const m = STATUS_META[status] ?? STATUS_META.pending;
  return (
    <span style={{
      display: "inline-flex", alignItems: "center", gap: 4,
      padding: "2px 8px", borderRadius: 99, fontSize: 11, fontWeight: 600,
      background: m.bg, color: m.text,
    }}>
      <StatusDot status={status} />
      {m.label}
    </span>
  );
}

// ── Event detail panel ────────────────────────────────────────────────────────

function EventPanel({
  event,
  onClose,
  onSendFollowup,
  onDismissFollowup,
}: {
  event: CalendarEvent;
  onClose: () => void;
  onSendFollowup: (id: string) => void;
  onDismissFollowup: (id: string) => void;
}) {
  const isFollowup = event.type === "followup";
  const subject = isFollowup ? (event.followup_subject ?? event.original_subject) : event.original_subject;
  const body    = isFollowup ? (event.followup_body    ?? event.original_body)    : event.original_body;
  const recordId = event.id.replace(/_outreach$|_followup$/, "");

  return (
    <div style={{
      position: "fixed", inset: 0, zIndex: 50,
      display: "flex", alignItems: "flex-start", justifyContent: "flex-end",
    }} onClick={onClose}>
      {/* Backdrop */}
      <div style={{
        position: "absolute", inset: 0,
        background: "rgba(0,0,0,0.25)", backdropFilter: "blur(2px)",
      }} />

      {/* Panel */}
      <div
        onClick={e => e.stopPropagation()}
        style={{
          position: "relative", zIndex: 1,
          width: "min(560px, 94vw)", height: "100dvh",
          background: "var(--surface)", borderLeft: "1px solid var(--border)",
          display: "flex", flexDirection: "column", overflowY: "auto",
        }}
      >
        {/* Header */}
        <div style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          padding: "20px 24px 16px", borderBottom: "1px solid var(--border)",
          position: "sticky", top: 0, background: "var(--surface)", zIndex: 2,
        }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <CalendarDays size={18} style={{ color: "var(--accent)" }} />
            <span style={{ fontWeight: 700, fontSize: 15, color: "var(--text)" }}>
              {isFollowup ? "Follow-up" : "Outreach"} — {event.company_name}
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <StatusBadge status={event.status} />
            <button onClick={onClose} style={{
              background: "none", border: "none", cursor: "pointer",
              color: "var(--text-muted)", padding: 4, borderRadius: 6,
              display: "flex", alignItems: "center",
            }}>
              <X size={18} />
            </button>
          </div>
        </div>

        {/* Contact + company */}
        <div style={{
          margin: "20px 24px 0",
          background: "var(--surface-raised)", borderRadius: 10,
          padding: "14px 16px",
        }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
            <Building2 size={14} style={{ color: "var(--accent)" }} />
            <span style={{ fontWeight: 600, color: "var(--text)", fontSize: 13 }}>
              {event.company_name}
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
            <User size={13} style={{ color: "var(--text-muted)" }} />
            <span style={{ fontSize: 13, color: "var(--text)" }}>
              {event.contact_name || "(unknown)"}{event.contact_role ? ` · ${event.contact_role}` : ""}
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
            <Mail size={13} style={{ color: "var(--text-muted)" }} />
            <span style={{ fontSize: 12, color: "var(--text-secondary)", fontFamily: "monospace" }}>
              {event.contact_email}
            </span>
          </div>
          {event.trigger_title && (
            <div style={{
              marginTop: 10, padding: "6px 10px",
              background: "var(--accent-light)", borderRadius: 6,
              fontSize: 12, color: "var(--accent)",
            }}>
              <strong>Trigger:</strong> {event.trigger_title}
            </div>
          )}
        </div>

        {/* Timeline */}
        {isFollowup && event.original_sent_at && (
          <div style={{ margin: "16px 24px 0", display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{
              fontSize: 11, color: "var(--text-muted)", display: "flex",
              alignItems: "center", gap: 6,
            }}>
              <Clock size={11} />
              Original sent {new Date(event.original_sent_at).toLocaleDateString()}
            </div>
            <ArrowRight size={12} style={{ color: "var(--text-xmuted)" }} />
            <div style={{ fontSize: 11, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
              <Clock size={11} />
              Follow-up {event.followup_mode === "new_signal" ? "(new signal)" : "(thread reply)"}
              {event.followup_due_at ? ` due ${new Date(event.followup_due_at).toLocaleDateString()}` : ""}
            </div>
          </div>
        )}

        {/* Email content */}
        <div style={{ margin: "20px 24px", flex: 1 }}>
          <div style={{
            background: "var(--surface)", border: "1px solid var(--border)",
            borderRadius: 10, overflow: "hidden",
          }}>
            {/* Subject */}
            <div style={{
              padding: "12px 16px", borderBottom: "1px solid var(--border)",
              background: "var(--surface-raised)",
            }}>
              <div style={{ fontSize: 10, color: "var(--text-muted)", marginBottom: 2, textTransform: "uppercase", letterSpacing: "0.05em" }}>Subject</div>
              <div style={{ fontSize: 14, fontWeight: 600, color: "var(--text)" }}>{subject}</div>
            </div>
            {/* Body */}
            <div style={{ padding: "16px" }}>
              <div style={{ fontSize: 10, color: "var(--text-muted)", marginBottom: 8, textTransform: "uppercase", letterSpacing: "0.05em" }}>Body</div>
              <pre style={{
                fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.7,
                whiteSpace: "pre-wrap", wordBreak: "break-word",
                fontFamily: "inherit", margin: 0,
              }}>{body}</pre>
            </div>
          </div>
        </div>

        {/* Actions for pending followup */}
        {isFollowup && event.status === "pending" && (
          <div style={{
            padding: "16px 24px", borderTop: "1px solid var(--border)",
            display: "flex", gap: 10, position: "sticky", bottom: 0,
            background: "var(--surface)",
          }}>
            <button
              onClick={() => onSendFollowup(recordId)}
              style={{
                flex: 1, padding: "10px 0", borderRadius: 8, border: "none",
                background: "var(--accent)", color: "#fff", fontWeight: 600,
                fontSize: 13, cursor: "pointer",
              }}
            >
              Send Follow-up via Outlook
            </button>
            <button
              onClick={() => onDismissFollowup(recordId)}
              style={{
                padding: "10px 16px", borderRadius: 8,
                border: "1px solid var(--border)", background: "none",
                color: "var(--text-secondary)", fontSize: 13, cursor: "pointer",
              }}
            >
              Dismiss
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

// ── Status Ticker (marquee) ───────────────────────────────────────────────────

function StatusTicker({ events, onEventClick }: { events: CalendarEvent[]; onEventClick: (e: CalendarEvent) => void }) {
  const recent = useMemo(() => {
    const today = ymd(new Date());
    const sevenDaysAgo = ymd(new Date(Date.now() - 7 * 86400000));
    return [...events]
      .filter(e => e.date >= sevenDaysAgo && e.date <= today)
      .sort((a, b) => b.date.localeCompare(a.date))
      .slice(0, 20);
  }, [events]);

  const trackRef = useRef<HTMLDivElement>(null);
  const dragState = useRef({
    active: false,
    startX: 0,
    baseOffset: 0,    // animation translateX at drag start (px)
    currentDx: 0,
    moved: false,
  });
  const [paused, setPaused] = useState(false);

  const duration = `${Math.max(30, recent.length * 4)}s`;

  function applyTransform(dx: number) {
    const track = trackRef.current;
    if (!track) return;
    track.style.transform = `translateX(${dragState.current.baseOffset + dx}px)`;
  }

  function startDrag(clientX: number) {
    const track = trackRef.current;
    if (!track) return;
    // Freeze animation at current frame: read computed transform, then pause
    const cs = window.getComputedStyle(track);
    let baseOffset = 0;
    if (cs.transform && cs.transform !== "none") {
      try { baseOffset = new DOMMatrix(cs.transform).m41; } catch { baseOffset = 0; }
    }
    dragState.current = { active: true, startX: clientX, baseOffset, currentDx: 0, moved: false };
    track.style.animationPlayState = "paused";
    track.style.transform = `translateX(${baseOffset}px)`;
    setPaused(true);
  }

  function moveDrag(clientX: number) {
    if (!dragState.current.active) return;
    const dx = clientX - dragState.current.startX;
    dragState.current.currentDx = dx;
    if (Math.abs(dx) > 4) dragState.current.moved = true;
    applyTransform(dx);
  }

  function endDrag() {
    if (!dragState.current.active) return;
    const track = trackRef.current;
    dragState.current.active = false;
    if (track) {
      // Bake offset back into a fresh CSS animation so it resumes from current position
      const finalOffset = dragState.current.baseOffset + dragState.current.currentDx;
      track.style.transform = "";
      track.style.setProperty("--ticker-start", `${finalOffset}px`);
      // Clear the inline pause and restart animation from the new origin
      track.style.animationPlayState = "";
      track.style.animation = "none";
      void track.offsetWidth; // force reflow
      track.style.animation = "";
    }
    setPaused(false);
  }

  // Pointer events — works for mouse + touch on modern browsers
  useEffect(() => {
    const track = trackRef.current;
    if (!track) return;

    function onPointerDown(e: PointerEvent) {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      // Prevent browser native drag (image/text drag) from hijacking the gesture.
      e.preventDefault();
      // Capture on the track itself so subsequent moves are guaranteed to fire
      // the pointermove listener even if the cursor leaves the element.
      try { track!.setPointerCapture(e.pointerId); } catch { /* not all targets support it */ }
      startDrag(e.clientX);
    }
    function onPointerMove(e: PointerEvent) {
      if (!dragState.current.active) return;
      moveDrag(e.clientX);
      e.preventDefault();
    }
    function onPointerUp(e: PointerEvent) {
      if (!dragState.current.active) return;
      try { track!.releasePointerCapture(e.pointerId); } catch { /* may already be released */ }
      endDrag();
    }
    function onDragStart(e: Event) { e.preventDefault(); }

    // Attach pointer listeners to the track (pointer capture routes follow-ups here)
    track.addEventListener("pointerdown", onPointerDown);
    track.addEventListener("pointermove", onPointerMove);
    track.addEventListener("pointerup", onPointerUp);
    track.addEventListener("pointercancel", onPointerUp);
    // Window fallback in case capture isn't supported (older Safari, etc.)
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    // Block the browser's native HTML5 drag (which would otherwise start a "drag image" gesture)
    track.addEventListener("dragstart", onDragStart);
    return () => {
      track.removeEventListener("pointerdown", onPointerDown);
      track.removeEventListener("pointermove", onPointerMove);
      track.removeEventListener("pointerup", onPointerUp);
      track.removeEventListener("pointercancel", onPointerUp);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      track.removeEventListener("dragstart", onDragStart);
    };
  }, []);

  if (!recent.length) return null;

  const items = recent.map(e => (
    <button
      key={e.id}
      onClick={(ev) => {
        // Suppress click after drag
        if (dragState.current.moved) { ev.preventDefault(); ev.stopPropagation(); return; }
        onEventClick(e);
      }}
      style={{
        display: "inline-flex", alignItems: "center", gap: 5,
        marginRight: 36, fontSize: 12, flexShrink: 0,
        background: "none", border: "none", cursor: paused ? "grabbing" : "pointer", padding: 0,
        userSelect: "none",
      }}
    >
      <StatusDot status={e.status} />
      <span style={{ color: "var(--text)", fontWeight: 500 }}>{e.company_name}</span>
      {e.contact_name && <span style={{ color: "var(--text-muted)" }}>— {e.contact_name}</span>}
      <span style={{ fontSize: 10, color: e.type === "followup" ? "var(--blue)" : "var(--accent)" }}>
        {e.type === "followup" ? "↩ followup" : "→ outreach"}
      </span>
    </button>
  ));

  return (
    <div
      style={{
        borderBottom: "1px solid var(--border)",
        background: "var(--surface-raised)",
        minHeight: 36, overflow: "hidden",
        display: "flex", alignItems: "center",
        position: "relative",
        cursor: paused ? "grabbing" : "grab",
      }}
    >
      <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 40, background: "linear-gradient(to right, var(--surface-raised), transparent)", zIndex: 1, pointerEvents: "none" }} />
      <div style={{ position: "absolute", right: 0, top: 0, bottom: 0, width: 40, background: "linear-gradient(to left, var(--surface-raised), transparent)", zIndex: 1, pointerEvents: "none" }} />

      <div
        ref={trackRef}
        className="ticker-track"
        style={{
          display: "flex", alignItems: "center", whiteSpace: "nowrap",
          animationDuration: duration,
          willChange: "transform",
          // none = we handle every gesture on the track ourselves; without this
          // the browser swallows horizontal swipes on touch devices.
          touchAction: "none",
          userSelect: "none",
          WebkitUserSelect: "none",
          cursor: paused ? "grabbing" : "grab",
        }}
      >
        {items}{items}
      </div>

      <style>{`
        .ticker-track {
          animation: ticker-scroll linear infinite;
        }
        .ticker-track:hover {
          animation-play-state: paused;
        }
        /* Children are buttons but we want all pointer events to bubble to the track
           for unified drag handling. Buttons still receive 'click' so onClick works. */
        .ticker-track > button { touch-action: none; }
        @keyframes ticker-scroll {
          0%   { transform: translateX(var(--ticker-start, 0)); }
          100% { transform: translateX(calc(var(--ticker-start, 0px) - 50%)); }
        }
      `}</style>
    </div>
  );
}

// ── Day cell ──────────────────────────────────────────────────────────────────

function DayCell({
  date,
  events,
  isToday,
  isCurrentMonth,
  onEventClick,
}: {
  date: Date;
  events: CalendarEvent[];
  isToday: boolean;
  isCurrentMonth: boolean;
  onEventClick: (e: CalendarEvent) => void;
}) {
  const dayNum = date.getDate();
  const grouped = useMemo(() => {
    const out: Record<string, CalendarEvent[]> = {};
    for (const e of events) {
      const key = e.company_name;
      (out[key] ??= []).push(e);
    }
    return Object.entries(out);
  }, [events]);

  return (
    <div style={{
      minHeight: 90, padding: "6px 6px 4px",
      borderBottom: "1px solid var(--border)", borderRight: "1px solid var(--border)",
      background: isToday ? "var(--accent-light)" : isCurrentMonth ? "var(--surface)" : "var(--surface-raised)",
      overflowY: "auto",
    }}>
      {/* Day number */}
      <div style={{
        fontSize: 12, fontWeight: isToday ? 700 : 400,
        color: isToday ? "var(--accent)" : isCurrentMonth ? "var(--text)" : "var(--text-xmuted)",
        marginBottom: 4,
        display: "flex", alignItems: "center",
        ...(isToday ? {
          width: 22, height: 22, borderRadius: "50%",
          background: "var(--accent)", color: "#fff",
          justifyContent: "center",
        } : {}),
      }}>
        {dayNum}
      </div>

      {/* Event chips — grouped by company */}
      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        {grouped.slice(0, 4).map(([company, evts]) => {
          const primary = evts[0];
          const hasFollowup = evts.some(e => e.type === "followup");
          const m = STATUS_META[primary.status] ?? STATUS_META.pending;
          return (
            <button
              key={company}
              onClick={() => onEventClick(primary)}
              title={`${company} — ${evts.map(e => e.contact_name || e.contact_email).join(", ")}`}
              style={{
                display: "flex", alignItems: "center", gap: 4,
                padding: "2px 5px", borderRadius: 4, border: "none", cursor: "pointer",
                background: m.bg, textAlign: "left", width: "100%",
                fontSize: 10, color: m.text, fontWeight: 500, lineHeight: 1.3,
              }}
            >
              <span style={{
                width: 6, height: 6, borderRadius: "50%",
                background: m.dot, flexShrink: 0,
              }} />
              <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {company}
              </span>
              {evts.length > 1 && (
                <span style={{ opacity: 0.7, flexShrink: 0 }}>×{evts.length}</span>
              )}
              {hasFollowup && (
                <span style={{ flexShrink: 0 }}>↩</span>
              )}
            </button>
          );
        })}
        {grouped.length > 4 && (
          <span style={{ fontSize: 10, color: "var(--text-muted)", paddingLeft: 4 }}>
            +{grouped.length - 4} more
          </span>
        )}
      </div>
    </div>
  );
}

// ── Upcoming sidebar ──────────────────────────────────────────────────────────

function UpcomingPanel({
  events,
  onEventClick,
  loading,
}: {
  events: CalendarEvent[];
  onEventClick: (e: CalendarEvent) => void;
  loading?: boolean;
}) {
  const today = ymd(new Date());

  // Sent today — show separately at the top so user can see what went out
  const sentToday = useMemo(() =>
    [...events]
      .filter(e => e.date === today && e.status === "sent")
      .sort((a, b) => (b.original_sent_at ?? "").localeCompare(a.original_sent_at ?? "")),
    [events, today]
  );

  // Upcoming = not yet sent, date >= today
  const upcoming = useMemo(() =>
    [...events]
      .filter(e => e.date >= today && e.status !== "sent")
      .sort((a, b) => a.date.localeCompare(b.date))
      .slice(0, 30),
    [events, today]
  );

  const byDate = useMemo(() => {
    const m: Record<string, CalendarEvent[]> = {};
    for (const e of upcoming) (m[e.date] ??= []).push(e);
    return Object.entries(m).slice(0, 10);
  }, [upcoming]);

  return (
    <div style={{
      width: 240, flexShrink: 0, borderRight: "1px solid var(--border)",
      overflowY: "auto", background: "var(--surface)",
    }}>
      <div style={{ padding: "16px 16px 10px", borderBottom: "1px solid var(--border)" }}>
        <span style={{ fontSize: 12, fontWeight: 700, color: "var(--text)", textTransform: "uppercase", letterSpacing: "0.06em" }}>
          Upcoming
        </span>
      </div>

      {/* Loading skeleton */}
      {loading && events.length === 0 && (
        <div style={{ padding: "10px 16px", display: "flex", flexDirection: "column", gap: 14 }}>
          {[0,1,2,3,4,5].map(i => (
            <div key={i}>
              <Skeleton h={11} w="30%" radius={4} className="mb-1.5" />
              <Skeleton h={13} w="75%" radius={4} className="mb-1" />
              <Skeleton h={10} w="55%" radius={4} />
            </div>
          ))}
        </div>
      )}

      {/* Sent Today section */}
      {sentToday.length > 0 && (
        <div style={{ borderBottom: "1px solid var(--border)" }}>
          <div style={{
            padding: "8px 16px 4px",
            fontSize: 11, fontWeight: 600,
            color: "var(--green)",
            textTransform: "uppercase", letterSpacing: "0.05em",
          }}>
            Sent Today
          </div>
          {sentToday.map(e => {
            const m = STATUS_META[e.status] ?? STATUS_META.sent;
            return (
              <button
                key={e.id}
                onClick={() => onEventClick(e)}
                style={{
                  width: "100%", textAlign: "left", border: "none",
                  background: "none", cursor: "pointer",
                  padding: "6px 16px 6px 12px",
                  display: "flex", alignItems: "flex-start", gap: 8,
                  borderLeft: `3px solid ${m.dot}`,
                }}
              >
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{
                    fontSize: 12, fontWeight: 600, color: "var(--text)",
                    overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                  }}>
                    {e.company_name}
                  </div>
                  <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 1 }}>
                    {e.contact_name || e.contact_email}
                  </div>
                  {e.original_sent_at && (
                    <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 1 }}>
                      {new Date(e.original_sent_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
                    </div>
                  )}
                  <div style={{ display: "flex", alignItems: "center", gap: 4, marginTop: 3 }}>
                    <StatusDot status={e.status} />
                    <span style={{ fontSize: 10, color: m.text }}>{m.label}</span>
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {byDate.length === 0 && sentToday.length === 0 ? (
        <div style={{ padding: 16, fontSize: 12, color: "var(--text-muted)" }}>
          No upcoming events. Generate outreach in Worklist to see them here.
        </div>
      ) : byDate.length === 0 ? null : (
        byDate.map(([date, evts]) => {
          const d = isoToDate(date);
          const isToday = date === today;
          return (
            <div key={date} style={{ borderBottom: "1px solid var(--border)" }}>
              <div style={{
                padding: "8px 16px 4px",
                fontSize: 11, fontWeight: 600,
                color: isToday ? "var(--accent)" : "var(--text-muted)",
                textTransform: "uppercase", letterSpacing: "0.05em",
              }}>
                {isToday ? "Today" : d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}
              </div>
              {evts.map(e => {
                const m = STATUS_META[e.status] ?? STATUS_META.pending;
                return (
                  <button
                    key={e.id}
                    onClick={() => onEventClick(e)}
                    style={{
                      width: "100%", textAlign: "left", border: "none",
                      background: "none", cursor: "pointer",
                      padding: "6px 16px 6px 12px",
                      display: "flex", alignItems: "flex-start", gap: 8,
                      borderLeft: `3px solid ${m.dot}`,
                    }}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{
                        fontSize: 12, fontWeight: 600, color: "var(--text)",
                        overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                      }}>
                        {e.company_name}
                      </div>
                      <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 1 }}>
                        {e.contact_name || e.contact_email}
                      </div>
                      {e.followup_due_at && (
                        <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 1 }}>
                          {new Date(e.followup_due_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
                        </div>
                      )}
                      <div style={{ display: "flex", alignItems: "center", gap: 4, marginTop: 3 }}>
                        <StatusDot status={e.status} />
                        <span style={{ fontSize: 10, color: m.text }}>{m.label}</span>
                        {e.type === "followup" && (
                          <span style={{ fontSize: 10, color: "var(--blue)", marginLeft: 2 }}>↩ follow-up</span>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          );
        })
      )}
    </div>
  );
}

// ── Outreach Tracker Tab ──────────────────────────────────────────────────────

function OutreachTrackerTab({
  data,
  loading,
}: {
  data: OutreachTrackerCompany[];
  loading: boolean;
}) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  function toggle(name: string) {
    setExpanded(prev => ({ ...prev, [name]: !prev[name] }));
  }

  const followupStatusColor: Record<string, string> = {
    sent:      "var(--green)",
    pending:   "var(--amber)",
    queued:    "var(--blue)",
    failed:    "var(--red)",
    dismissed: "var(--text-muted)",
  };

  if (loading) return (
    <div style={{ padding: "20px 24px" }}>
      {/* KPI cards — render real KpiCard in loading state for perfect proportions */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 10, marginBottom: 16 }}>
        {["Companies","Contacts","Sent","Due"].map(label => (
          <KpiCard key={label} label={label} value="" loading />
        ))}
      </div>
      {/* Company row skeletons */}
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {[0,1,2,3,4].map(i => <SkeletonRow key={i} avatar lines={2} />)}
      </div>
    </div>
  );

  if (!data.length) return (
    <div style={{ padding: 48, textAlign: "center", color: "var(--text-muted)", fontSize: 14 }}>
      No outreach recorded yet. Run a scan and send emails to see them here.
    </div>
  );

  return (
    <div style={{ padding: "20px 24px", overflowY: "auto", flex: 1 }}>
      {/* Summary bar */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 10, marginBottom: 16 }}>
        <KpiCard label="Companies" value={data.length}                                                                                        color="var(--accent)" />
        <KpiCard label="Contacts"  value={data.reduce((s, c) => s + c.total_contacts, 0)}                                                    color="var(--blue)"   />
        <KpiCard label="Sent"      value={data.reduce((s, c) => s + c.total_followups_sent, 0)}                                              color="var(--green)"  />
        <KpiCard label="Due"       value={data.reduce((s, c) => s + c.contacts.filter(ct => ct.followup_status === "pending").length, 0)}    color="var(--amber)"  />
      </div>

      {/* Company rows */}
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {data.map(company => {
          const isOpen = expanded[company.company_name] ?? false;
          const pendingCount = company.contacts.filter(c => c.followup_status === "pending").length;

          return (
            <div key={company.company_name} style={{
              border: `1px solid ${isOpen ? "var(--accent)" : "var(--border)"}`,
              borderRadius: 10,
              background: "var(--surface)",
              overflow: "hidden",
              boxShadow: isOpen ? "0 2px 12px rgba(0,0,0,0.04)" : "none",
              transition: "border-color 0.15s ease, box-shadow 0.15s ease",
            }}>
              {/* ── Parent: company header — visually elevated when open ── */}
              <button
                onClick={() => toggle(company.company_name)}
                style={{
                  width: "100%", display: "flex", alignItems: "center", gap: 12,
                  padding: "14px 16px",
                  background: isOpen ? "var(--accent-light)" : "var(--surface)",
                  border: "none", cursor: "pointer", textAlign: "left",
                  transition: "background 0.15s ease",
                }}
              >
                {/* Logo container — distinguishes parent visually */}
                <div style={{
                  width: 34, height: 34, borderRadius: 8,
                  background: isOpen ? "var(--surface)" : "var(--accent-light)",
                  border: `1px solid ${isOpen ? "var(--accent)" : "transparent"}`,
                  display: "flex", alignItems: "center", justifyContent: "center",
                  flexShrink: 0,
                }}>
                  <Building2 size={17} style={{ color: "var(--accent)" }} />
                </div>
                {/* Name + meta stacked */}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <span style={{ fontWeight: 700, fontSize: 14, color: "var(--text)", display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", letterSpacing: "-0.005em" }}>
                    {company.company_name}
                  </span>
                  <div style={{ display: "flex", gap: 6, alignItems: "center", marginTop: 3, flexWrap: "wrap" }}>
                    <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500 }}>
                      {company.total_contacts} contact{company.total_contacts !== 1 ? "s" : ""}
                    </span>
                    <span style={{ fontSize: 10, color: "var(--text-xmuted)" }}>·</span>
                    <span style={{ fontSize: 10, color: "var(--text-xmuted)" }}>
                      since {company.first_contacted}
                      {company.next_followup_due ? ` · next ${company.next_followup_due}` : ""}
                    </span>
                  </div>
                </div>
                {/* Status pills cluster — right side */}
                <div style={{ display: "inline-flex", gap: 5, flexShrink: 0, alignItems: "center" }}>
                  {pendingCount > 0 && (
                    <span style={{
                      fontSize: 10, padding: "3px 8px", borderRadius: 99,
                      background: "var(--amber-light)", color: "var(--amber)", fontWeight: 700,
                    }}>
                      {pendingCount} due
                    </span>
                  )}
                  {company.total_followups_sent > 0 && (
                    <span style={{
                      fontSize: 10, padding: "3px 8px", borderRadius: 99,
                      background: "var(--green-light)", color: "var(--green)", fontWeight: 700,
                    }}>
                      {company.total_followups_sent} sent
                    </span>
                  )}
                  <ChevronDown
                    size={15}
                    style={{
                      color: isOpen ? "var(--accent)" : "var(--text-muted)",
                      marginLeft: 4,
                      transform: isOpen ? "rotate(180deg)" : "rotate(0)",
                      transition: "transform 0.15s",
                    }}
                  />
                </div>
              </button>

              {/* ── Children: contact rows — nested, indented, left rail ── */}
              {isOpen && (
                <div style={{
                  background: "var(--bg)",
                  borderTop: "1px solid var(--accent)",
                  position: "relative",
                  padding: "6px 0 6px 24px",
                }}>
                  {/* Vertical "child-of" rail — anchors children to parent visually */}
                  <div style={{
                    position: "absolute", left: 24, top: 14, bottom: 14,
                    width: 2, borderRadius: 2,
                    background: "var(--accent)",
                    opacity: 0.35,
                  }} />
                  {company.contacts.map((ct: OutreachTrackerContact, i: number) => (
                    <div
                      key={ct.outreach_record_id}
                      style={{
                        position: "relative",
                        margin: "4px 14px 4px 14px",
                        padding: "10px 14px",
                        borderRadius: 8,
                        background: ct.replied ? "var(--green-light)" : "var(--surface)",
                        border: `1px solid ${ct.replied ? "var(--green)" : "var(--border)"}`,
                        display: "flex", alignItems: "center", gap: 10,
                        transition: "border-color 0.12s ease, transform 0.12s ease",
                      }}
                      onMouseEnter={e => { if (!ct.replied) e.currentTarget.style.borderColor = "var(--accent)"; }}
                      onMouseLeave={e => { if (!ct.replied) e.currentTarget.style.borderColor = "var(--border)"; }}
                    >
                      {/* Tick connecting child to rail */}
                      <span aria-hidden="true" style={{
                        position: "absolute", left: -14, top: "50%",
                        width: 10, height: 2, background: "var(--accent)",
                        opacity: 0.35, transform: "translateY(-50%)",
                      }} />
                      {/* Left: name + role */}
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                            {ct.name || "—"}
                          </span>
                          {ct.replied && (
                            <span title="Replied" style={{
                              fontSize: 9, padding: "1px 6px", borderRadius: 99,
                              background: "var(--green)", color: "var(--text-on-accent, #fff)",
                              fontWeight: 700, flexShrink: 0, letterSpacing: 0.3,
                            }}>↩ REPLIED</span>
                          )}
                        </div>
                        <div style={{ fontSize: 10, color: "var(--text-xmuted)", marginTop: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {ct.role && <span>{ct.role}</span>}
                          {ct.role && ct.email && <span style={{ margin: "0 4px" }}>·</span>}
                          {ct.email && <span style={{ fontFamily: "monospace" }}>{ct.email}</span>}
                        </div>
                      </div>
                      {/* Right: status pill + date stacked */}
                      <div style={{ flexShrink: 0, textAlign: "right", display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 2 }}>
                        <span style={{
                          fontSize: 9, padding: "2px 8px", borderRadius: 99,
                          background: ct.replied ? "var(--green)" : `color-mix(in srgb, ${followupStatusColor[ct.followup_status] ?? "var(--text-muted)"} 18%, transparent)`,
                          color: ct.replied ? "var(--text-on-accent, #fff)" : (followupStatusColor[ct.followup_status] ?? "var(--text-muted)"),
                          fontWeight: 700, letterSpacing: 0.3, textTransform: "uppercase",
                        }}>
                          {ct.followup_status}
                        </span>
                        {ct.followup_due_at && ct.followup_status === "pending" && (
                          <div style={{ fontSize: 10, color: "var(--text-xmuted)" }}>due {ct.followup_due_at}</div>
                        )}
                        {ct.sent_at && ct.followup_status !== "pending" && (
                          <div style={{ fontSize: 10, color: "var(--text-xmuted)" }}>sent {ct.sent_at}</div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}


// ── Main page ─────────────────────────────────────────────────────────────────

export default function CalendarPage() {
  const today = new Date();
  const [isMobile, setIsMobile] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 767px)");
    const update = (e: MediaQueryList | MediaQueryListEvent) => setIsMobile(e.matches);
    update(mq);
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  const [activeTab, setActiveTab] = useState<"calendar" | "tracker">("calendar");
  const { dataVersion } = usePipelineContext();
  const [currentMonth, setCurrentMonth] = useState(new Date(today.getFullYear(), today.getMonth(), 1));
  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<CalendarEvent | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const actionTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Tracker data — fetched once on first tab open, never refetched on tab switch
  const [trackerData, setTrackerData] = useState<OutreachTrackerCompany[]>([]);
  const [trackerLoading, setTrackerLoading] = useState(false);
  const trackerFetched = useRef(false);

  function openTracker() {
    setActiveTab("tracker");
    if (trackerFetched.current) return;
    trackerFetched.current = true;
    setTrackerLoading(true);
    api.getOutreachTracker()
      .then(d => { setTrackerData(d); setTrackerLoading(false); })
      .catch(() => setTrackerLoading(false));
  }

  const fetchEvents = useCallback(async (anchorMonth: Date) => {
    setLoading(true);
    try {
      const start = ymd(monthStart(anchorMonth.getFullYear(), anchorMonth.getMonth()));
      // Fetch 3 months centred on current to populate prev/next without extra calls
      const startD = new Date(anchorMonth.getFullYear(), anchorMonth.getMonth() - 1, 1);
      const endD   = new Date(anchorMonth.getFullYear(), anchorMonth.getMonth() + 2, 0);
      const data = await api.getCalendarEvents(ymd(startD), ymd(endD));
      setEvents(data);
    } catch {
      setEvents([]);
    } finally {
      setLoading(false);
    }
  }, []);

  // Refetch on mount, on month change, and whenever pipeline-context bumps dataVersion.
  useEffect(() => { fetchEvents(currentMonth); }, [currentMonth, fetchEvents, dataVersion]);

  // Background auto-refresh so sent emails appear without manual reload.
  useEffect(() => {
    const id = setInterval(() => fetchEvents(currentMonth), 30_000);
    return () => clearInterval(id);
  }, [currentMonth, fetchEvents]);

  // Build calendar grid
  const grid = useMemo(() => {
    const year = currentMonth.getFullYear();
    const month = currentMonth.getMonth();
    const first = monthStart(year, month);
    const last  = monthEnd(year, month);

    // Monday-aligned start: find Monday on or before first day
    const startPad = (first.getDay() + 6) % 7; // Mon=0..Sun=6
    const gridStart = new Date(first);
    gridStart.setDate(gridStart.getDate() - startPad);

    // End: find Sunday on or after last day
    const endPad = (7 - ((last.getDay() + 6) % 7 + 1)) % 7;
    const gridEnd = new Date(last);
    gridEnd.setDate(gridEnd.getDate() + endPad);

    const days: Date[] = [];
    const cur = new Date(gridStart);
    while (cur <= gridEnd) {
      days.push(new Date(cur));
      cur.setDate(cur.getDate() + 1);
    }
    return days;
  }, [currentMonth]);

  const eventsByDate = useMemo(() => {
    const m: Record<string, CalendarEvent[]> = {};
    for (const e of events) (m[e.date] ??= []).push(e);
    return m;
  }, [events]);

  function flash(msg: string) {
    setActionMsg(msg);
    if (actionTimer.current) clearTimeout(actionTimer.current);
    actionTimer.current = setTimeout(() => setActionMsg(null), 3500);
  }

  async function handleSendFollowup(recordId: string) {
    try {
      await api.sendFollowup(recordId);
      flash("Follow-up queued for Outlook delivery.");
      setSelected(null);
      fetchEvents(currentMonth);
    } catch (e: unknown) {
      flash(`Error: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function handleDismissFollowup(recordId: string) {
    try {
      await api.dismissFollowup(recordId);
      flash("Follow-up dismissed.");
      setSelected(null);
      fetchEvents(currentMonth);
    } catch (e: unknown) {
      flash(`Error: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  const todayStr = ymd(today);
  const year  = currentMonth.getFullYear();
  const month = currentMonth.getMonth();

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", minHeight: 0, background: "var(--bg)" }}>

      {/* ── Header ── */}
      <div style={{
        display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap",
        padding: isMobile ? "10px 12px" : "16px 24px",
        borderBottom: "1px solid var(--border)",
        background: "var(--surface)", flexShrink: 0,
      }}>
        {!isMobile && <CalendarDays size={18} style={{ color: "var(--accent)", flexShrink: 0 }} />}
        {!isMobile && (
          <h1 style={{ fontSize: 16, fontWeight: 700, color: "var(--text)", margin: 0, whiteSpace: "nowrap" }}>
            Outreach Calendar
          </h1>
        )}

        {/* Tab switcher */}
        <div style={{ display: "flex", gap: 2, background: "var(--surface-raised)", borderRadius: 8, padding: 3, border: "1px solid var(--border)", flexShrink: 0 }}>
          {([
            { id: "calendar", label: "Calendar", icon: CalendarDays },
            { id: "tracker",  label: "Tracker",  icon: BarChart2   },
          ] as const).map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => id === "tracker" ? openTracker() : setActiveTab(id)}
              style={{
                display: "flex", alignItems: "center", gap: 4,
                padding: isMobile ? "5px 10px" : "5px 12px",
                borderRadius: 6, border: "none", cursor: "pointer",
                fontSize: 12, fontWeight: 600,
                background: activeTab === id ? "var(--accent)" : "none",
                color: activeTab === id ? "#fff" : "var(--text-muted)",
                transition: "background 0.15s, color 0.15s",
              }}
            >
              <Icon size={12} />
              {label}
            </button>
          ))}
        </div>

        <div style={{ flex: 1 }} />

        {/* Month nav — only on calendar tab */}
        {activeTab === "calendar" && (
          <>
            <button
              onClick={() => setCurrentMonth(m => addMonths(m, -1))}
              style={{ background: "none", border: "1px solid var(--border)", borderRadius: 7, padding: "4px 8px", cursor: "pointer", display: "flex", alignItems: "center", flexShrink: 0 }}
            >
              <ChevronLeft size={15} style={{ color: "var(--text-secondary)" }} />
            </button>
            <span style={{ fontWeight: 600, fontSize: isMobile ? 13 : 14, color: "var(--text)", whiteSpace: "nowrap" }}>
              {isMobile ? `${MONTH_NAMES[month].slice(0,3)} ${year}` : `${MONTH_NAMES[month]} ${year}`}
            </span>
            <button
              onClick={() => setCurrentMonth(m => addMonths(m, 1))}
              style={{ background: "none", border: "1px solid var(--border)", borderRadius: 7, padding: "4px 8px", cursor: "pointer", display: "flex", alignItems: "center", flexShrink: 0 }}
            >
              <ChevronRight size={15} style={{ color: "var(--text-secondary)" }} />
            </button>
            {!isMobile && (
              <button
                onClick={() => setCurrentMonth(new Date(today.getFullYear(), today.getMonth(), 1))}
                style={{ padding: "5px 10px", borderRadius: 7, border: "1px solid var(--border)", background: "none", fontSize: 12, color: "var(--text-secondary)", cursor: "pointer", flexShrink: 0 }}
              >
                Today
              </button>
            )}
            <button
              onClick={() => fetchEvents(currentMonth)}
              style={{ padding: 6, borderRadius: 7, border: "1px solid var(--border)", background: "none", cursor: "pointer", display: "flex", alignItems: "center", flexShrink: 0 }}
            >
              <RefreshCw size={13} style={{ color: "var(--text-muted)", ...(loading ? { animation: "spin 1s linear infinite" } : {}) }} />
            </button>
          </>
        )}
      </div>

      {/* ── Action flash ── */}
      {actionMsg && (
        <div style={{
          padding: "8px 24px", background: "var(--accent-light)",
          color: "var(--accent)", fontSize: 13, fontWeight: 500,
          borderBottom: "1px solid var(--border)", flexShrink: 0,
        }}>
          {actionMsg}
        </div>
      )}

      {/* ── Tracker tab ── */}
      {activeTab === "tracker" && (
        <div style={{ display: "flex", flex: 1, flexDirection: "column", minHeight: 0, overflow: "hidden" }}>
          <OutreachTrackerTab data={trackerData} loading={trackerLoading} />
        </div>
      )}

      {/* ── Calendar tab ── */}
      {activeTab === "calendar" && <>

      {/* ── Ticker ── */}
      <StatusTicker events={events} onEventClick={setSelected} />

      {/* ── Body: sidebar + grid ── */}
      <div style={{ display: "flex", flex: 1, minHeight: 0, overflow: "hidden" }}>

        {/* Upcoming sidebar — hidden on mobile */}
        {!isMobile && <UpcomingPanel events={events} onEventClick={setSelected} loading={loading} />}

        {/* Calendar grid */}
        <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "auto" }}>

          {/* Mobile upcoming strip — horizontal scroll above grid */}
          {isMobile && (() => {
            const todayStr2 = ymd(new Date());
            const upcoming = [...events]
              .filter(e => e.date >= todayStr2 && e.status !== "sent")
              .sort((a, b) => a.date.localeCompare(b.date))
              .slice(0, 10);
            if (!upcoming.length) return null;
            return (
              <div style={{
                display: "flex", gap: 8, overflowX: "auto", padding: "8px 10px",
                borderBottom: "1px solid var(--border)", flexShrink: 0,
                scrollbarWidth: "none",
              }}>
                {upcoming.map(e => {
                  const m = STATUS_META[e.status] ?? STATUS_META.pending;
                  return (
                    <button
                      key={e.id}
                      onClick={() => setSelected(e)}
                      style={{
                        flexShrink: 0, padding: "6px 10px", borderRadius: 8,
                        border: `1px solid ${m.dot}44`, background: m.bg,
                        textAlign: "left", cursor: "pointer",
                      }}
                    >
                      <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text)", whiteSpace: "nowrap" }}>{e.company_name}</div>
                      <div style={{ fontSize: 10, color: "var(--text-muted)", whiteSpace: "nowrap" }}>{e.contact_name || e.contact_email}</div>
                      <div style={{ fontSize: 10, color: m.text, marginTop: 2, fontWeight: 600 }}>{e.date}</div>
                    </button>
                  );
                })}
              </div>
            );
          })()}

          {/* Day-of-week header */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", flexShrink: 0 }}>
            {DAY_NAMES.map(d => (
              <div key={d} style={{
                padding: "8px 0", textAlign: "center",
                fontSize: 11, fontWeight: 600, color: "var(--text-muted)",
                borderBottom: "1px solid var(--border)", borderRight: "1px solid var(--border)",
                textTransform: "uppercase", letterSpacing: "0.06em",
              }}>
                {d}
              </div>
            ))}
          </div>

          {loading && events.length === 0 ? (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", gridAutoRows: "minmax(90px, 1fr)", flex: 1 }}>
              {Array.from({ length: grid.length }).map((_, i) => (
                <div key={i} style={{
                  borderRight: "1px solid var(--border)",
                  borderBottom: "1px solid var(--border)",
                  padding: 6,
                  display: "flex", flexDirection: "column", gap: 4,
                }}>
                  <Skeleton h={11} w={18} radius={4} />
                  {i % 3 === 0 && <Skeleton h={14} w="80%" radius={4} />}
                  {i % 5 === 0 && <Skeleton h={14} w="60%" radius={4} />}
                </div>
              ))}
            </div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", flex: 1 }}>
              {grid.map(date => {
                const ds = ymd(date);
                return (
                  <DayCell
                    key={ds}
                    date={date}
                    events={eventsByDate[ds] ?? []}
                    isToday={ds === todayStr}
                    isCurrentMonth={date.getMonth() === month}
                    onEventClick={setSelected}
                  />
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* ── Event detail panel ── */}
      {selected && (
        <EventPanel
          event={selected}
          onClose={() => setSelected(null)}
          onSendFollowup={handleSendFollowup}
          onDismissFollowup={handleDismissFollowup}
        />
      )}

      </> /* end calendar tab */}

      <style>{`
        @keyframes spin { to { transform: rotate(360deg); } }
      `}</style>
    </div>
  );
}
