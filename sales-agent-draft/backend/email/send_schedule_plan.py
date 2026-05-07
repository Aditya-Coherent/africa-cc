"""Human-mimicking email send scheduler.

Computes UTC send timestamps for a queue of outbound emails such that:
  • Mon–Fri only — Sat/Sun produce zero sends.
  • 9 AM – 9 PM IST send window with realistic break blocks.
  • Cold-start ramp Week 1 (Mon→Fri): 100, 150, 200, 250, 300 emails/day.
  • Warm plateau Week 2+: 500/day (HARD CAP, never exceeded).
  • Within-day rhythm: log-normal gaps, ~30s floor, ~75s median, 4 min ceiling.
  • Lunch (13:00–14:00 IST), tea breaks (11:00 + 16:30 IST, 15 min each),
    evening taper (gaps 2–3× longer after 18:30 IST).

Pure function — no I/O. Caller persists the planned timestamps.

Use ``plan_send_schedule(total_messages, anchor_utc, is_cold_start, rng)``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Protocol, runtime_checkable


# ── Hard policy constants — never exceed these ────────────────────────────────

DAILY_HARD_CAP        = 500   # absolute max per day, even when warm
COLD_RAMP_DAYS        = [100, 150, 200, 250, 300]  # Week-1 Mon→Fri
WARM_DAILY_CAP        = 500   # Week-2+ plateau

# Send window in IST (UTC+5:30). Converted to UTC at runtime.
SEND_WINDOW_START_IST = time(9, 0)
SEND_WINDOW_END_IST   = time(21, 0)
IST_OFFSET            = timedelta(hours=5, minutes=30)

# Break blocks expressed in IST minutes-from-midnight. During these, no sends.
_BREAKS_IST: list[tuple[time, time]] = [
    (time(11, 0), time(11, 15)),  # morning tea
    (time(13, 0), time(14, 0)),   # lunch
    (time(16, 30), time(16, 45)), # afternoon tea
]

# Tapering blocks — gaps multiplied by these factors during these IST windows.
_TAPER_BLOCKS_IST: list[tuple[time, time, float]] = [
    (time(18, 30), time(19, 0), 2.0),   # post-dinner slowdown
    (time(19, 0),  time(21, 0), 3.0),   # evening dribble
]

# Within-day gap distribution — log-normal in seconds.
_GAP_FLOOR_SEC    = 30
_GAP_MEDIAN_SEC   = 75
_GAP_CEILING_SEC  = 240
_GAP_SIGMA        = 0.50


# ── Public types ──────────────────────────────────────────────────────────────

@runtime_checkable
class IRNG(Protocol):
    def random(self) -> float: ...
    def gauss(self, mu: float, sigma: float) -> float: ...


@dataclass(frozen=True)
class ScheduledSend:
    send_at_utc: datetime
    message_index: int
    day_index: int   # 0-based day offset from anchor (skipping weekends)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_ist(dt_utc: datetime) -> datetime:
    return dt_utc + IST_OFFSET


def _from_ist(dt_ist_naive: datetime) -> datetime:
    """dt_ist_naive is a naive datetime representing wall-clock IST."""
    return (dt_ist_naive - IST_OFFSET).replace(tzinfo=timezone.utc)


def _is_weekend(dt_ist: datetime) -> bool:
    return dt_ist.weekday() >= 5  # 5=Sat, 6=Sun


def _next_business_day_9am_utc(after_utc: datetime) -> datetime:
    """Return the UTC timestamp for 09:00 IST on the next business day strictly
    after ``after_utc``.
    """
    ist = _to_ist(after_utc)
    nxt = (ist + timedelta(days=1)).replace(
        hour=SEND_WINDOW_START_IST.hour,
        minute=SEND_WINDOW_START_IST.minute,
        second=0, microsecond=0, tzinfo=None,
    )
    while _is_weekend(nxt):
        nxt = nxt + timedelta(days=1)
    return _from_ist(nxt)


def _move_to_window(dt_utc: datetime) -> datetime:
    """If dt_utc falls outside the 9–21 IST window or on a weekend, advance to
    the next valid send moment. If it falls inside a break block, advance to
    the end of that break.
    """
    ist = _to_ist(dt_utc)
    ist_naive = ist.replace(tzinfo=None)

    # Weekend → next Monday 9 AM IST
    if _is_weekend(ist_naive):
        return _next_business_day_9am_utc(dt_utc)

    t = ist_naive.time()
    # Before 9 AM today
    if t < SEND_WINDOW_START_IST:
        ist_naive = ist_naive.replace(
            hour=SEND_WINDOW_START_IST.hour,
            minute=SEND_WINDOW_START_IST.minute,
            second=0, microsecond=0,
        )
        return _from_ist(ist_naive)
    # After 9 PM today → next business day 9 AM
    if t >= SEND_WINDOW_END_IST:
        return _next_business_day_9am_utc(dt_utc)

    # Inside a break block → jump to its end
    for b_start, b_end in _BREAKS_IST:
        if b_start <= t < b_end:
            ist_naive = ist_naive.replace(
                hour=b_end.hour, minute=b_end.minute,
                second=0, microsecond=0,
            )
            return _from_ist(ist_naive)

    return dt_utc


def _ist_time(dt_utc: datetime) -> time:
    return _to_ist(dt_utc).time()


def _taper_factor(dt_utc: datetime) -> float:
    """Returns a multiplier on the gap when in a taper block, else 1.0."""
    t = _ist_time(dt_utc)
    for b_start, b_end, factor in _TAPER_BLOCKS_IST:
        if b_start <= t < b_end:
            return factor
    return 1.0


def _draw_gap_seconds(rng: IRNG) -> int:
    """Log-normal gap with the configured floor / ceiling."""
    mu = math.log(_GAP_MEDIAN_SEC)
    val = math.exp(rng.gauss(mu, _GAP_SIGMA))
    return int(max(_GAP_FLOOR_SEC, min(val, _GAP_CEILING_SEC)))


def _day_caps_for_run(total_messages: int, is_cold_start: bool) -> list[int]:
    """Return the sequence of per-day caps, in order, until the queue clears.

    On a cold start, week 1 (Mon→Fri) follows COLD_RAMP_DAYS; subsequent weeks
    plateau at WARM_DAILY_CAP. On a warm start, every weekday is WARM_DAILY_CAP.
    """
    caps: list[int] = []
    remaining = total_messages
    day_in_run = 0  # counts only weekdays we've allocated for

    if is_cold_start:
        for c in COLD_RAMP_DAYS:
            if remaining <= 0:
                return caps
            cap = min(DAILY_HARD_CAP, c, remaining)
            caps.append(cap)
            remaining -= cap
            day_in_run += 1

    # Plateau weeks
    while remaining > 0:
        cap = min(DAILY_HARD_CAP, WARM_DAILY_CAP, remaining)
        caps.append(cap)
        remaining -= cap
        day_in_run += 1
        # Defensive infinite-loop guard — should be impossible
        if day_in_run > 365:
            break
    return caps


# ── Public API ────────────────────────────────────────────────────────────────

def plan_send_schedule(
    total_messages: int,
    anchor_utc: datetime,
    is_cold_start: bool,
    rng: IRNG,
) -> list[ScheduledSend]:
    """Compute send timestamps for ``total_messages`` emails.

    The first send is on or after ``anchor_utc`` (rounded forward to the next
    legal send moment). Returns one ScheduledSend per message in chronological
    order.

    is_cold_start: when True, week 1 follows the cold ramp (100→300). When
    False (account already warm), every weekday is at WARM_DAILY_CAP.
    """
    if total_messages <= 0:
        return []

    anchor_utc = _ensure_utc(anchor_utc)
    day_caps = _day_caps_for_run(total_messages, is_cold_start)

    out: list[ScheduledSend] = []
    msg_index = 0

    # Cursor: first valid send moment ≥ anchor
    cursor_utc = _move_to_window(anchor_utc)

    for day_index, cap_today in enumerate(day_caps):
        # The day on which `cursor_utc` currently sits (in IST).
        # Cap reduction applies to whatever weekday we're on, regardless of
        # whether anchor itself was Mon (start-of-week) or any other weekday.
        day_remaining = cap_today
        # Track which IST date we're currently in — when the cursor crosses
        # midnight (or hits 9 PM), we move to next business day 9 AM.
        current_ist_date = _to_ist(cursor_utc).date()

        while day_remaining > 0 and msg_index < total_messages:
            # Make sure the cursor hasn't drifted out of window
            cursor_utc = _move_to_window(cursor_utc)
            cursor_ist_date = _to_ist(cursor_utc).date()
            # If the move crossed into a new day, this message belongs to the
            # new day's quota — break out so the outer loop picks up that
            # day's cap from day_caps.
            if cursor_ist_date != current_ist_date:
                break

            out.append(ScheduledSend(
                send_at_utc=cursor_utc,
                message_index=msg_index,
                day_index=day_index,
            ))
            msg_index += 1
            day_remaining -= 1

            if msg_index >= total_messages:
                break

            # Advance the cursor by a human-realistic gap
            gap = _draw_gap_seconds(rng) * _taper_factor(cursor_utc)
            cursor_utc = cursor_utc + timedelta(seconds=int(gap))

        # End of this day's quota — move cursor to next business day 9 AM
        if msg_index < total_messages:
            cursor_utc = _next_business_day_9am_utc(cursor_utc)

    return out
