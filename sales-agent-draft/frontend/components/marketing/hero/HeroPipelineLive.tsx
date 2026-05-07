"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  AnimatePresence,
  motion,
  animate,
  useMotionValue,
  useTransform,
} from "motion/react";

/* ──────────────────────────────────────────────────────────────
   HeroPipelineLive — autonomous agent showcase (v3).

   Single-stage video cycler with a slower, more cinematic pace.
   Four stages, ~9s each, each with a rich bespoke scene.
   Business-friendly content only — no URLs, HTTP codes, worker counts.

   Polls /public-latest-run for live numbers; falls back to demo loop.
   Theme-aware via CSS vars. All animation via `motion/react`.
   ────────────────────────────────────────────────────────────── */

interface LatestRun {
  run_id: string | null;
  status: string;
  current_step: string;
  progress_pct: number;
  elapsed_seconds: number;
  trends_detected: number;
  companies_found: number;
  leads_generated: number;
  log_tail: { event: string; message: string }[];
  is_live: boolean;
}

const STAGE_DURATION_MS = 14000;

const DISCOVER_TRENDS = [
  {
    id: "mfg",
    title: "Manufacturing surge",
    tags: ["CAPEX", "EXPANSION"],
    baseCount: 6,
    maxCount: 12,
    strength: 82,
    delay: 0.1,
    signals: [
      "Manufacturer opens second India facility — Pune",
      "Auto OEM accelerates domestic production shift",
      "Factory workforce expansion signals Q1 ramp",
    ],
  },
  {
    id: "bfsi",
    title: "BFSI compliance reset",
    tags: ["REGULATION", "MANDATE"],
    baseCount: 4,
    maxCount: 8,
    strength: 74,
    delay: 0.85,
    signals: [
      "Policy shift unlocks new NBFC segment — Mumbai",
      "New compliance framework lands for BFSI — Delhi",
    ],
  },
  {
    id: "tier2",
    title: "Tier-2 digital push",
    tags: ["EXPANSION", "FUNDING"],
    baseCount: 8,
    maxCount: 15,
    strength: 91,
    delay: 1.6,
    signals: [
      "Fintech enters 40 Tier-2 cities this quarter",
      "Logistics scale-up closes fresh capital round — Bengaluru",
      "SaaS firm targets mid-market with Tier-2 pricing",
    ],
  },
] as const;

const STAGES = [
  {
    id: "collect",
    label: "Reading the market",
    sub: "Live signals across India, 24×7",
    counter: "signals read",
  },
  {
    id: "discover",
    label: "Finding what matters",
    sub: "Noise clustered into market-moving trends",
    counter: "trends formed",
  },
  {
    id: "generate",
    label: "Matching buyers",
    sub: "Decision-makers + fully personalised pitch",
    counter: "leads matched",
  },
  {
    id: "send",
    label: "Reaching out",
    sub: "Sent · opened · replied — from your mailbox",
    counter: "emails sent",
  },
] as const;

const SOURCES = [
  { tag: "FUNDING",    text: "Logistics scale-up closes a fresh capital round",   city: "Bengaluru",   time: "just now" },
  { tag: "HIRING",     text: "Consumer brand scales leadership team",              city: "Mumbai",      time: "2m ago"   },
  { tag: "EXPANSION",  text: "Fintech enters 40 Tier-2 cities this quarter",       city: "Gurugram",    time: "4m ago"   },
  { tag: "REGULATION", text: "New compliance framework lands for BFSI",            city: "Delhi",       time: "6m ago"   },
  { tag: "CAPEX",      text: "Manufacturer opens second India facility",           city: "Pune",        time: "9m ago"   },
  { tag: "PARTNERSHIP",text: "SaaS firm partners with enterprise giant",           city: "Hyderabad",   time: "12m ago"  },
  { tag: "EARNINGS",   text: "Retail group beats guidance, expansion signalled",   city: "Chennai",     time: "15m ago"  },
  { tag: "MANDATE",    text: "Policy shift unlocks new NBFC segment",              city: "Mumbai",      time: "18m ago"  },
];


const BUYERS = [
  { role: "VP Sales",       first: "Ramesh",  name: "Ramesh Iyer",   city: "Mumbai",    co: "Consumer brand",  score: 92, email: "ramesh@consumerbrand.in",  tenure: "3.2 yrs",  team: "12 SDRs · growing", post: "\"Scaling outbound without diluting signal\"", stack: "HubSpot · Salesforce · Gong" },
  { role: "Head of Growth", first: "Ananya",  name: "Ananya Desai",  city: "Bengaluru", co: "SaaS platform",   score: 88, email: "ananya@saasplatform.in",   tenure: "2.1 yrs",  team: "8 growth · hiring",  post: "\"Tier-2 is where the real CAC math works\"",  stack: "Mixpanel · Webflow · Clay" },
  { role: "CRO",            first: "Vikram",  name: "Vikram Khanna", city: "Gurugram",  co: "Fintech",         score: 94, email: "vikram@fintech.co",        tenure: "4.8 yrs",  team: "40 across GTM",      post: "\"NBFC shift opens a whole new segment\"",      stack: "Salesforce · Outreach · Gong" },
  { role: "Director Mktg",  first: "Priya",   name: "Priya Sharma",  city: "Pune",      co: "Manufacturing",   score: 81, email: "priya@manufacturing.in",   tenure: "5.5 yrs",  team: "6 marketers",        post: "\"Second facility lands Q1 — ramp plan time\"", stack: "HubSpot · Apollo · Clay" },
];

type PitchTok = false | "role" | "co" | "signal";
const PITCH_TOKENS: Array<{ t: string; tok: PitchTok }> = [
  { t: "Noticed ",                         tok: false    },
  { t: "{co}",                             tok: "co"     },
  { t: "'s recent push into ",             tok: false    },
  { t: "Tier-2 markets",                   tok: "signal" },
  { t: " — most ",                         tok: false    },
  { t: "{role}",                           tok: "role"   },
  { t: " folks at your stage hit the same wall: scaling outbound without diluting signal. Worth a 15-min chat?", tok: false },
];

const SEND_EVENTS: Array<{
  initials: string;
  name: string;
  role: string;
  co: string;
  city: string;
  status: "sent" | "opened" | "replied";
}> = [
  { initials: "RI", name: "Ramesh Iyer",   role: "VP Sales",       co: "Consumer brand",   city: "Mumbai",    status: "replied"  },
  { initials: "AD", name: "Ananya Desai",  role: "Head of Growth", co: "SaaS platform",    city: "Bengaluru", status: "opened"   },
  { initials: "VK", name: "Vikram Khanna", role: "CRO",            co: "Fintech",          city: "Gurugram",  status: "sent"     },
  { initials: "PS", name: "Priya Sharma",  role: "Director Mktg",  co: "Manufacturing",    city: "Pune",      status: "opened"   },
  { initials: "AK", name: "Arjun Kapoor",  role: "Head of Sales",  co: "Retail group",     city: "Chennai",   status: "replied"  },
  { initials: "NR", name: "Neha Reddy",    role: "VP Marketing",   co: "Healthcare",       city: "Hyderabad", status: "sent"     },
  { initials: "SS", name: "Siddharth Shah",role: "Founder",        co: "Logistics",        city: "Kolkata",   status: "opened"   },
  { initials: "MJ", name: "Meera Joshi",   role: "CEO",            co: "EdTech",           city: "Delhi",     status: "replied"  },
];

/* ────────────── main ────────────── */

export function HeroPipelineLive() {
  const [run, setRun] = useState<LatestRun | null>(null);
  const [stage, setStage] = useState(0);
  // Live tick — increments on every new signal/email so header counters feel alive
  const [collectTick, setCollectTick] = useState(0);
  const [sendTick, setSendTick] = useState(0);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const res = await fetch("/api/proxy/api/v1/pipeline/public-latest-run", { cache: "no-store" });
        if (!res.ok) return;
        const data = (await res.json()) as LatestRun;
        if (alive) setRun(data);
      } catch { /* ignore */ }
    };
    load();
    const id = setInterval(load, 3500);
    return () => { alive = false; clearInterval(id); };
  }, []);

  useEffect(() => {
    const id = setInterval(() => setStage((s) => (s + 1) % STAGES.length), STAGE_DURATION_MS);
    return () => clearInterval(id);
  }, []);

  const isLive = !!run?.is_live && run?.status === "running";
  const activeStage = isLive
    ? Math.min(STAGES.length - 1, Math.floor((run!.progress_pct || 0) / (100 / STAGES.length)))
    : stage;

  const stageInfo = STAGES[activeStage];

  const counterTarget = useMemo(() => {
    if (isLive && run) {
      return [
        250 + Math.floor((run.progress_pct || 0) * 12) + collectTick,
        run.trends_detected,
        run.leads_generated,
        Math.floor(run.leads_generated * 0.78) + sendTick,
      ][activeStage];
    }
    return [1248 + collectTick, 26, 184, 142 + sendTick][activeStage];
  }, [isLive, run, activeStage, collectTick, sendTick]);

  return (
    <div className="hpl-panel" style={{
      width: "100%", maxWidth: 820,
      borderRadius: 14,
      background: "var(--surface)",
      border: "1px solid var(--border)",
      boxShadow: "var(--shadow-lg)",
      overflow: "hidden",
      position: "relative",
      color: "var(--text)",
      fontFamily: "var(--font-sans)",
    }}>
      {/* Soft diagonal scan beam */}
      <div style={{
        position: "absolute", inset: 0, pointerEvents: "none",
        background: "linear-gradient(115deg, transparent 40%, color-mix(in srgb, var(--accent) 9%, transparent) 50%, transparent 60%)",
        backgroundSize: "250% 250%",
        animation: "hpl-scan 9s linear infinite",
      }} />

      <Hud isLive={isLive} elapsed={run?.elapsed_seconds ?? 0} stage={activeStage} total={STAGES.length} />

      {/* Stage header */}
      <div style={{
        padding: "20px 24px 16px",
        borderBottom: "1px solid var(--border)",
        background: "linear-gradient(180deg, color-mix(in srgb, var(--accent-light) 38%, var(--surface)) 0%, var(--surface) 100%)",
        position: "relative",
      }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16 }}>
          <AnimatePresence mode="wait">
            <motion.div
              key={`head-${activeStage}`}
              initial={{ opacity: 0, y: 10, filter: "blur(5px)" }}
              animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
              exit={{ opacity: 0, y: -8, filter: "blur(3px)" }}
              transition={{ duration: 0.65, ease: [0.16, 1, 0.3, 1] }}
              style={{ minWidth: 0, flex: 1 }}
            >
              <h3 className="font-display" style={{
                fontSize: 28, color: "var(--text)",
                letterSpacing: "-0.025em", lineHeight: 1.05, margin: 0,
                fontWeight: 500,
              }}>
                {stageInfo.label}
              </h3>
              <div style={{
                fontSize: 13, color: "var(--text-secondary)",
                marginTop: 6, lineHeight: 1.5,
              }}>
                {stageInfo.sub}
              </div>
            </motion.div>
          </AnimatePresence>

          <AnimatePresence mode="wait">
            <motion.div
              key={`count-${activeStage}`}
              initial={{ opacity: 0, y: 12, scale: 0.92 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -8, scale: 0.96 }}
              transition={{ duration: 0.65, ease: [0.16, 1, 0.3, 1], delay: 0.08 }}
              style={{ textAlign: "right" }}
            >
              <SmoothNumber value={counterTarget} />
              <div style={{
                fontSize: 9, letterSpacing: "0.14em", fontWeight: 700,
                color: "var(--text-muted)", marginTop: 4,
                fontFamily: "var(--font-mono)", textTransform: "uppercase",
              }}>
                {stageInfo.counter}
              </div>
            </motion.div>
          </AnimatePresence>
        </div>
      </div>

      {/* Stage body — fixed height, no jumping between stages */}
      <div style={{
        position: "relative",
        height: 460,
        padding: "22px 22px 22px",
        overflow: "hidden",
      }}>
        <AnimatePresence mode="wait">
          <motion.div
            key={`body-${activeStage}`}
            initial={{ opacity: 0, y: 14, filter: "blur(6px)" }}
            animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
            exit={{ opacity: 0, y: -10, filter: "blur(4px)" }}
            transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}
            style={{ height: "100%" }}
          >
            {activeStage === 0 && <CollectScene onTick={() => setCollectTick((t) => t + 3)} />}
            {activeStage === 1 && <DiscoverScene />}
            {activeStage === 2 && <GenerateScene />}
            {activeStage === 3 && <SendScene onTick={() => setSendTick((t) => t + 1)} />}
          </motion.div>
        </AnimatePresence>
      </div>

      <ProgressRail activeStage={activeStage} />

      <style>{HPL_STYLES}</style>
    </div>
  );
}

/* ────────────── HUD + Narration ────────────── */

function Hud({ isLive, elapsed, stage, total }: {
  isLive: boolean; elapsed: number; stage: number; total: number;
}) {
  const [now, setNow] = useState(elapsed);
  useEffect(() => {
    setNow(elapsed);
    const id = setInterval(() => setNow((n) => n + 1), 1000);
    return () => clearInterval(id);
  }, [elapsed]);
  const m = String(Math.floor(now / 60)).padStart(2, "0");
  const s = String(now % 60).padStart(2, "0");

  return (
    <div className="hpl-hud" style={{
      display: "flex", alignItems: "center", justifyContent: "space-between",
      padding: "11px 18px",
      borderBottom: "1px solid var(--border)",
      background: "color-mix(in srgb, var(--accent-light) 55%, var(--surface))",
      fontSize: 10, letterSpacing: "0.1em", fontWeight: 700,
      fontFamily: "var(--font-mono)",
      position: "relative",
      flexWrap: "wrap", gap: 8,
    }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <motion.span
          animate={{ opacity: [1, 0.4, 1], scale: [1, 0.82, 1] }}
          transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut" }}
          style={{
            width: 8, height: 8, borderRadius: "50%",
            background: "var(--green)", boxShadow: "0 0 10px var(--green)",
            display: "inline-block", flexShrink: 0,
          }}
        />
        <span style={{ color: "var(--green)", fontWeight: 800, letterSpacing: "0.14em" }}>
          {isLive ? "LIVE" : "ACTIVE"}
        </span>
        <span className="hpl-hud-sep" style={{ color: "var(--text-xmuted)" }}>│</span>
        <span style={{ color: "var(--text-muted)" }}>
          STEP {String(stage + 1).padStart(2, "0")}/{String(total).padStart(2, "0")}
        </span>
        <span className="hpl-hud-sep" style={{ color: "var(--text-xmuted)" }}>│</span>
        <span style={{ color: "var(--text-muted)", fontVariantNumeric: "tabular-nums" }}>{m}:{s}</span>
      </div>
      <div className="hpl-hud-auto" style={{ color: "var(--accent)", fontWeight: 800, letterSpacing: "0.2em" }}>
        AUTONOMOUS · 24×7
      </div>
    </div>
  );
}

function SmoothNumber({ value }: { value: number }) {
  const mv = useMotionValue(0);
  const rounded = useTransform(mv, (v) => Math.round(v).toLocaleString("en-IN"));
  useEffect(() => {
    const controls = animate(mv, value, { duration: 1.6, ease: [0.22, 1, 0.36, 1] });
    return controls.stop;
  }, [value, mv]);
  return (
    <motion.div className="font-display" style={{
      fontSize: 38, color: "var(--accent)",
      letterSpacing: "-0.02em", lineHeight: 1, fontWeight: 500,
      fontVariantNumeric: "tabular-nums",
    }}>
      {rounded}
    </motion.div>
  );
}

/* ────────────── Progress rail ────────────── */

function ProgressRail({ activeStage }: { activeStage: number }) {
  const pct = ((activeStage + 1) / STAGES.length) * 100;
  return (
    <div style={{
      padding: "14px 18px 16px",
      borderTop: "1px solid var(--border)",
      background: "color-mix(in srgb, var(--accent-light) 20%, var(--surface))",
    }}>
      <div style={{
        position: "relative",
        height: 4, borderRadius: 2,
        background: "color-mix(in srgb, var(--text) 10%, transparent)",
        overflow: "hidden",
        marginBottom: 10,
      }}>
        <motion.div
          animate={{ width: `${pct}%` }}
          transition={{ duration: 0.9, ease: [0.16, 1, 0.3, 1] }}
          style={{
            position: "absolute", top: 0, bottom: 0, left: 0,
            background: "linear-gradient(90deg, var(--accent-mid), var(--accent))",
            borderRadius: 2,
            boxShadow: "0 0 14px color-mix(in srgb, var(--accent) 60%, transparent)",
          }}
        />
      </div>

      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
        {STAGES.map((s, i) => {
          const isActive = i === activeStage;
          const isDone = i < activeStage;
          return (
            <div key={s.id} style={{
              display: "flex", alignItems: "center", gap: 6,
              opacity: isActive ? 1 : isDone ? 0.75 : 0.38,
              transition: "opacity 0.5s",
            }}>
              <motion.span
                animate={isActive ? { scale: [1, 1.25, 1] } : { scale: 1 }}
                transition={isActive ? { duration: 1.6, repeat: Infinity, ease: "easeInOut" } : { duration: 0 }}
                style={{
                  width: 7, height: 7, borderRadius: "50%",
                  background: isActive || isDone ? "var(--accent)" : "var(--text-xmuted)",
                  boxShadow: isActive ? "0 0 10px var(--accent)" : "none",
                  display: "inline-block",
                }}
              />
              <span style={{
                fontSize: 9, letterSpacing: "0.14em", fontWeight: 700,
                color: isActive ? "var(--accent)" : "var(--text-muted)",
                fontFamily: "var(--font-mono)",
              }}>
                {["COLLECT", "DISCOVER", "GENERATE", "SEND"][i]}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ────────────── Stage 01 — COLLECT ────────────── */

type LogItem = (typeof SOURCES)[number] & { _k: number };

function CollectScene({ onTick }: { onTick?: () => void }) {
  const cursorRef = useRef(3);
  const [items, setItems] = useState<LogItem[]>(() =>
    SOURCES.slice(0, 3).map((s, i) => ({ ...s, _k: i }))
  );

  useEffect(() => {
    const id = setInterval(() => {
      const next = SOURCES[cursorRef.current % SOURCES.length];
      cursorRef.current += 1;
      // Keep a healthy backlog so user can scroll back through history
      setItems((prev) => [{ ...next, _k: cursorRef.current }, ...prev].slice(0, 40));
      onTick?.();
    }, 1600);
    return () => clearInterval(id);
  }, [onTick]);

  const ROW_H = 44, GAP = 8;

  return (
    <div className="hpl-collect">
      <RadarSweep />
      <div className="hpl-collect-feed">
        <div style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          fontSize: 10, letterSpacing: "0.14em", fontWeight: 700,
          color: "var(--text-muted)", marginBottom: 10,
          fontFamily: "var(--font-mono)",
        }}>
          <span>LIVE INCOMING SIGNALS</span>
          <motion.span
            animate={{ opacity: [1, 0.4, 1] }}
            transition={{ duration: 1.6, repeat: Infinity, ease: "easeInOut" }}
            style={{ color: "var(--green)", letterSpacing: "0.18em" }}
          >
            ● STREAMING
          </motion.span>
        </div>
        <div className="hpl-scroll" style={{
          flex: 1, minHeight: 0,
          overflowY: "auto", overflowX: "hidden",
          paddingRight: 4,
        }}>
          <div style={{
            position: "relative",
            height: Math.max(ROW_H + GAP, items.length * (ROW_H + GAP) - GAP),
          }}>
          <AnimatePresence initial={false}>
            {items.map((h, i) => (
              <motion.div
                key={h._k}
                initial={{ top: -(ROW_H + GAP), opacity: 0, scale: 0.96, filter: "blur(4px)" }}
                animate={{
                  top: i * (ROW_H + GAP),
                  opacity: i < 4 ? 1 - i * 0.05 : 0.75,
                  scale: 1,
                  filter: "blur(0px)",
                }}
                exit={{ opacity: 0, scale: 0.98, filter: "blur(3px)" }}
                transition={{ duration: 0.55, ease: [0.16, 1, 0.3, 1] }}
                style={{
                  position: "absolute", left: 0, right: 0,
                  height: ROW_H,
                  display: "flex", alignItems: "center", gap: 10,
                  padding: "0 12px",
                  background: "var(--surface)",
                  border: `1px solid ${i === 0 ? "color-mix(in srgb, var(--accent) 45%, var(--border))" : "var(--border)"}`,
                  borderRadius: 8,
                  boxShadow: i === 0 ? "0 4px 14px -10px color-mix(in srgb, var(--accent) 60%, transparent)" : "none",
                }}
              >
                <span style={{
                  fontSize: 9, fontWeight: 800, letterSpacing: "0.14em",
                  color: "var(--accent)",
                  padding: "3px 7px", borderRadius: 3,
                  background: "color-mix(in srgb, var(--accent) 15%, transparent)",
                  border: "1px solid color-mix(in srgb, var(--accent) 30%, transparent)",
                  fontFamily: "var(--font-mono)", flexShrink: 0,
                }}>
                  {h.tag}
                </span>
                <span style={{
                  flex: 1, fontSize: 12.5, color: "var(--text)",
                  fontWeight: 500, lineHeight: 1.35,
                  overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                }}>
                  {h.text}
                </span>
                <span style={{
                  fontSize: 9.5, color: "var(--text-muted)",
                  fontWeight: 600, flexShrink: 0,
                  fontFamily: "var(--font-mono)",
                }}>
                  {h.city} · {h.time}
                </span>
              </motion.div>
            ))}
          </AnimatePresence>
          </div>
        </div>
      </div>
    </div>
  );
}

function RadarSweep() {
  return (
    <div className="hpl-radar" style={{
      position: "relative",
      width: "100%", aspectRatio: "1 / 1",
      maxWidth: 108,
      borderRadius: "50%",
      background: "radial-gradient(circle, color-mix(in srgb, var(--accent) 10%, var(--surface)) 0%, var(--surface) 72%)",
      border: "1px solid var(--border)",
      overflow: "hidden",
      margin: "4px 0",
      boxShadow: "inset 0 0 16px color-mix(in srgb, var(--accent) 10%, transparent)",
    }}>
      {[0.35, 0.65, 0.95].map((r, i) => (
        <div key={i} style={{
          position: "absolute", inset: `${(1 - r) * 50}%`,
          border: "1px dashed color-mix(in srgb, var(--accent) 28%, transparent)",
          borderRadius: "50%",
        }} />
      ))}
      <motion.div
        animate={{ rotate: 360 }}
        transition={{ duration: 5, repeat: Infinity, ease: "linear" }}
        style={{
          position: "absolute", top: "50%", left: "50%",
          width: "50%", height: "50%",
          transformOrigin: "top left",
          background: "conic-gradient(from 0deg, color-mix(in srgb, var(--accent) 55%, transparent), transparent 38%)",
        }}
      />
      {[
        { x: "64%", y: "28%", d: 0.6 },
        { x: "28%", y: "58%", d: 1.4 },
        { x: "70%", y: "70%", d: 2.2 },
      ].map((b, i) => (
        <motion.div key={i}
          animate={{ opacity: [0, 1, 0], scale: [0.5, 1.5, 0.5] }}
          transition={{ duration: 2.2, delay: b.d, repeat: Infinity, ease: "easeOut" }}
          style={{
            position: "absolute", left: b.x, top: b.y,
            width: 6, height: 6, borderRadius: "50%",
            background: "var(--accent)",
            boxShadow: "0 0 6px var(--accent)",
            translate: "-50% -50%",
          }}
        />
      ))}
      <motion.div
        animate={{ scale: [1, 1.08, 1], opacity: [0.9, 1, 0.9] }}
        transition={{ duration: 2, repeat: Infinity, ease: "easeInOut" }}
        style={{
          position: "absolute", top: "50%", left: "50%",
          width: 8, height: 8, borderRadius: "50%",
          background: "var(--accent)",
          boxShadow: "0 0 10px var(--accent)",
          translate: "-50% -50%",
        }}
      />
    </div>
  );
}

/* ────────────── Stage 02 — DISCOVER ────────────── */

function DiscoverScene() {
  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", gap: 11 }}>
      {/* Header */}
      <div style={{
        display: "flex", alignItems: "center", justifyContent: "space-between",
        fontSize: 10, letterSpacing: "0.14em", fontWeight: 700,
        color: "var(--text-muted)", fontFamily: "var(--font-mono)", flexShrink: 0,
      }}>
        <span>TREND EMERGENCE</span>
        <motion.span
          animate={{ opacity: [1, 0.4, 1] }}
          transition={{ duration: 1.6, repeat: Infinity, ease: "easeInOut" }}
          style={{ color: "var(--green)", letterSpacing: "0.18em" }}
        >
          ● CLUSTERING
        </motion.span>
      </div>

      {/* 3 live trend cards */}
      <div style={{ display: "flex", flexDirection: "column", gap: 9, flex: 1, minHeight: 0 }}>
        {DISCOVER_TRENDS.map((trend) => (
          <TrendCard key={trend.id} trend={trend} />
        ))}

        {/* Forming ghost */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 2.4, duration: 0.5 }}
          style={{
            padding: "9px 12px 9px 14px",
            border: "1px dashed color-mix(in srgb, var(--border) 65%, transparent)",
            borderRadius: 8,
            display: "flex", alignItems: "center", justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <motion.span
              animate={{ opacity: [0.25, 0.75, 0.25] }}
              transition={{ duration: 1.4, repeat: Infinity }}
              style={{
                width: 6, height: 6, borderRadius: "50%",
                background: "var(--text-muted)", display: "inline-block",
              }}
            />
            <span style={{
              fontSize: 12, fontWeight: 600,
              color: "var(--text-muted)",
            }}>
              Tech hiring cycle
            </span>
          </div>
          <motion.span
            animate={{ opacity: [0.4, 1, 0.4] }}
            transition={{ duration: 1.2, repeat: Infinity }}
            style={{
              fontSize: 9, fontWeight: 700, letterSpacing: "0.12em",
              color: "var(--text-muted)", fontFamily: "var(--font-mono)",
            }}
          >
            4 signals · forming...
          </motion.span>
        </motion.div>
      </div>

      {/* Footer */}
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 2.8, duration: 0.5 }}
        style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          flexShrink: 0,
          fontSize: 9, letterSpacing: "0.12em", fontWeight: 700,
          color: "var(--text-muted)", fontFamily: "var(--font-mono)",
          paddingTop: 8,
          borderTop: "1px dashed color-mix(in srgb, var(--text) 10%, transparent)",
        }}
      >
        <span>3 TRENDS READY · 1 FORMING</span>
        <motion.span
          animate={{ opacity: [1, 0.4, 1] }}
          transition={{ duration: 1.8, repeat: Infinity }}
          style={{ color: "var(--accent)" }}
        >
          ↳ PASSING TO GENERATE
        </motion.span>
      </motion.div>
    </div>
  );
}

function TrendCard({ trend }: { trend: (typeof DISCOVER_TRENDS)[number] }) {
  const [count, setCount] = useState(trend.baseCount);
  const [sigIdx, setSigIdx] = useState(0);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setVisible(true), trend.delay * 1000);
    return () => clearTimeout(t);
  }, [trend.delay]);

  useEffect(() => {
    if (!visible) return;
    const steps = trend.maxCount - trend.baseCount;
    const interval = 4200 / steps;
    const id = setInterval(() => {
      setCount((c) => {
        if (c >= trend.maxCount) { clearInterval(id); return c; }
        return (c + 1) as 4 | 6 | 8;
      });
    }, interval);
    return () => clearInterval(id);
  }, [visible, trend.baseCount, trend.maxCount]);

  useEffect(() => {
    if (!visible) return;
    const id = setInterval(() => setSigIdx((i) => (i + 1) % trend.signals.length), 2600);
    return () => clearInterval(id);
  }, [visible, trend.signals.length]);

  if (!visible) return null;

  return (
    <motion.div
      initial={{ opacity: 0, x: -16, filter: "blur(5px)" }}
      animate={{ opacity: 1, x: 0, filter: "blur(0px)" }}
      transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
      style={{
        padding: "10px 12px 10px 14px",
        background: "var(--surface)",
        border: "1px solid var(--border)",
        borderLeft: "3px solid var(--accent)",
        borderRadius: "0 9px 9px 0",
        display: "flex", flexDirection: "column", gap: 7,
        boxShadow: "0 2px 12px -6px color-mix(in srgb, var(--accent) 20%, transparent)",
      }}
    >
      {/* Row 1 — title + live count badge */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
        <span style={{ fontSize: 13, fontWeight: 700, color: "var(--text)", lineHeight: 1 }}>
          {trend.title}
        </span>
        <motion.span
          key={count}
          initial={{ scale: 1.3, color: "var(--green)" }}
          animate={{ scale: 1, color: "var(--accent)" }}
          transition={{ duration: 0.35, ease: [0.34, 1.56, 0.64, 1] }}
          style={{
            fontSize: 9.5, fontWeight: 800, letterSpacing: "0.1em",
            fontFamily: "var(--font-mono)", flexShrink: 0,
            padding: "2px 8px", borderRadius: 999,
            background: "color-mix(in srgb, var(--accent) 12%, transparent)",
            border: "1px solid color-mix(in srgb, var(--accent) 28%, transparent)",
          }}
        >
          {count} signals
        </motion.span>
      </div>

      {/* Row 2 — tag pills + confidence bar */}
      <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
        <div style={{ display: "flex", gap: 4, flexShrink: 0 }}>
          {trend.tags.map((tag) => (
            <span key={tag} style={{
              fontSize: 8, fontWeight: 800, letterSpacing: "0.1em",
              color: "var(--accent)", fontFamily: "var(--font-mono)",
              padding: "2px 5px", borderRadius: 3,
              background: "color-mix(in srgb, var(--accent) 10%, transparent)",
              border: "1px solid color-mix(in srgb, var(--accent) 22%, transparent)",
            }}>
              {tag}
            </span>
          ))}
        </div>
        <div style={{
          flex: 1, height: 3, borderRadius: 2,
          background: "color-mix(in srgb, var(--text) 8%, transparent)", overflow: "hidden",
        }}>
          <motion.div
            initial={{ width: 0 }}
            animate={{ width: `${trend.strength}%` }}
            transition={{ duration: 1.0, delay: 0.2, ease: [0.16, 1, 0.3, 1] }}
            style={{
              height: "100%", borderRadius: 2,
              background: "linear-gradient(90deg, var(--accent-mid), var(--accent))",
            }}
          />
        </div>
        <span style={{
          fontSize: 9, fontWeight: 800, color: "var(--accent)",
          fontFamily: "var(--font-mono)", flexShrink: 0,
        }}>
          {trend.strength}%
        </span>
      </div>

      {/* Row 3 — rotating matched signal headline */}
      <AnimatePresence mode="wait">
        <motion.div
          key={sigIdx}
          initial={{ opacity: 0, y: 5 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -5 }}
          transition={{ duration: 0.28 }}
          style={{
            display: "flex", alignItems: "center", gap: 5,
            fontSize: 10.5, color: "var(--text-secondary)",
            whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
          }}
        >
          <span style={{
            color: "var(--green)", fontSize: 9, fontWeight: 700,
            fontFamily: "var(--font-mono)", flexShrink: 0,
          }}>↳</span>
          {trend.signals[sigIdx]}
        </motion.div>
      </AnimatePresence>
    </motion.div>
  );
}

/* ────────────── Stage 03 — GENERATE ────────────── */

function GenerateScene() {
  const [buyerIdx, setBuyerIdx] = useState(0);
  const [activeTok, setActiveTok] = useState<PitchTok>(false);
  useEffect(() => {
    const id = setInterval(() => setBuyerIdx((i) => (i + 1) % BUYERS.length), 6000);
    return () => clearInterval(id);
  }, []);
  const p = BUYERS[buyerIdx];

  return (
    <div className="hpl-generate">
      <div className="hpl-scroll" style={{ maxHeight: 260, overflowY: "auto", overflowX: "hidden", paddingRight: 4 }}>
        <ProfileExtractor buyer={p} buyerIdx={buyerIdx} activeTok={activeTok} />
      </div>

      <div style={{
        padding: "12px 14px",
        background: "var(--surface)",
        border: "1px solid var(--border)",
        borderRadius: 10,
        minHeight: 200,
        display: "flex", flexDirection: "column", gap: 8,
        position: "relative",
      }}>
        <div style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          fontSize: 9, letterSpacing: "0.16em", fontWeight: 800,
          color: "var(--accent)",
          fontFamily: "var(--font-mono)",
        }}>
          <span>COMPOSING EMAIL</span>
          <motion.span
            animate={{ opacity: [1, 0.3, 1] }}
            transition={{ duration: 1.2, repeat: Infinity }}
            style={{ color: "var(--green)", letterSpacing: "0.18em" }}
          >
            ◉ LIVE
          </motion.span>
        </div>

        {/* Email meta — To / Subject / ETA */}
        <AnimatePresence mode="wait">
          <motion.div
            key={`meta-${p.role}`}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.35 }}
            style={{
              display: "grid", gridTemplateColumns: "56px 1fr",
              rowGap: 4, columnGap: 8,
              fontSize: 10.5, fontFamily: "var(--font-mono)",
              paddingBottom: 8,
              borderBottom: "1px dashed color-mix(in srgb, var(--text) 14%, transparent)",
            }}
          >
            <span style={{ color: "var(--text-muted)" }}>To</span>
            <span style={{ color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {p.email}
            </span>
            <span style={{ color: "var(--text-muted)" }}>Subject</span>
            <span style={{ color: "var(--text)", fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              Your Tier-2 expansion · quick thought
            </span>
            <span style={{ color: "var(--text-muted)" }}>ETA</span>
            <Eta key={`eta-${p.role}`} />
          </motion.div>
        </AnimatePresence>

        <AnimatePresence mode="wait">
          <motion.div
            key={p.role}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.3 }}
            style={{
              fontSize: 12, lineHeight: 1.65,
              color: "var(--text-secondary)",
              fontFamily: "var(--font-sans)",
            }}
          >
            <div style={{
              fontSize: 12, color: "var(--text)", fontWeight: 600,
              marginBottom: 6,
            }}>
              Hi {p.first},
            </div>
            <PitchTyper buyer={p} onTok={setActiveTok} />
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}

function PitchTyper({ buyer, onTok }: { buyer: (typeof BUYERS)[number]; onTok?: (tok: PitchTok) => void }) {
  const full = PITCH_TOKENS.map((t) =>
    t.tok === "role" ? buyer.role :
    t.tok === "co"   ? buyer.co :
    t.t
  ).join("");

  const [n, setN] = useState(0);
  const done = n >= full.length;
  useEffect(() => {
    setN(0);
    const id = setInterval(() => {
      setN((x) => {
        if (x >= full.length) { clearInterval(id); return x; }
        return x + 2;
      });
    }, 32);
    return () => clearInterval(id);
  }, [full]);

  let acc = 0;
  const parts: Array<{ text: string; tok: PitchTok }> = [];
  let currentTok: PitchTok = false;
  for (const t of PITCH_TOKENS) {
    const text = t.tok === "role" ? buyer.role : t.tok === "co" ? buyer.co : t.t;
    const remaining = Math.max(0, n - acc);
    const slice = text.slice(0, remaining);
    if (slice) parts.push({ text: slice, tok: t.tok });
    // The tok currently being typed is the last partial segment
    if (remaining > 0 && remaining < text.length) currentTok = t.tok;
    else if (remaining >= text.length && t.tok && remaining - text.length < 10) currentTok = t.tok;
    acc += text.length;
    if (acc > n) break;
  }

  useEffect(() => { onTok?.(currentTok); }, [currentTok, onTok]);

  return (
    <span>
      {parts.map((p, i) => (
        <motion.span key={i}
          initial={p.tok ? { background: "color-mix(in srgb, var(--accent) 35%, transparent)" } : false}
          animate={p.tok ? { background: "color-mix(in srgb, var(--accent) 0%, transparent)" } : {}}
          transition={{ duration: 0.8, delay: 0.1 }}
          style={{
            color: p.tok ? "var(--accent)" : undefined,
            fontWeight: p.tok ? 700 : undefined,
            padding: p.tok ? "0 2px" : 0,
            borderRadius: 2,
          }}
        >
          {p.text}
        </motion.span>
      ))}
      {done ? (
        <motion.span
          initial={{ opacity: 0, scale: 0.85 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.35, ease: [0.34, 1.56, 0.64, 1] }}
          style={{
            display: "inline-block", marginLeft: 5,
            fontSize: 9, fontWeight: 800, letterSpacing: "0.1em",
            color: "var(--green)", fontFamily: "var(--font-mono)",
            verticalAlign: "middle",
            padding: "1px 5px", borderRadius: 3,
            background: "color-mix(in srgb, var(--green) 12%, transparent)",
            border: "1px solid color-mix(in srgb, var(--green) 28%, transparent)",
          }}
        >
          READY ✓
        </motion.span>
      ) : (
        <motion.span
          animate={{ opacity: [1, 0] }}
          transition={{ duration: 0.6, repeat: Infinity, repeatType: "reverse" }}
          style={{
            display: "inline-block", width: 6, height: 14,
            background: "var(--accent)", marginLeft: 2,
            verticalAlign: "middle",
          }}
        />
      )}
    </span>
  );
}

/* Profile card — left panel of GENERATE.
   Simple inline rows (X · Y format), no nested cards, no outer border.
   Rows light up when the email composer is typing a matching token. */
function ProfileExtractor({
  buyer, buyerIdx, activeTok,
}: { buyer: typeof BUYERS[number]; buyerIdx: number; activeTok: PitchTok }) {
  const hot = (tok: PitchTok) => activeTok === tok && !!tok;
  const section = (title: string) => (
    <div style={{
      fontSize: 8, letterSpacing: "0.18em", fontWeight: 800,
      color: "var(--text-muted)", fontFamily: "var(--font-mono)",
      textTransform: "uppercase",
      display: "flex", alignItems: "center", gap: 6,
    }}>
      <span style={{
        width: 4, height: 4, borderRadius: "50%",
        background: "var(--accent)", display: "inline-block",
      }} />
      {title}
    </div>
  );
  const ctx: Array<{ k: string; v: string; mono?: boolean }> = [
    { k: "Team",    v: buyer.team              },
    { k: "Stack",   v: buyer.stack, mono: true },
    { k: "Tenure",  v: buyer.tenure            },
    { k: "Mutual",  v: "2 connections"         },
  ];
  return (
    <AnimatePresence mode="wait">
      <motion.div
        key={buyerIdx}
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -8 }}
        transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
        style={{
          padding: "2px 0",
          display: "flex", flexDirection: "column", gap: 12,
          position: "relative",
        }}
      >
        {/* Identity — minimal: flat circular avatar + name + role */}
        <motion.div
          initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.05 }}
          style={{ display: "flex", alignItems: "center", gap: 10 }}
        >
          <div style={{
            width: 36, height: 36, borderRadius: "50%",
            background: "color-mix(in srgb, var(--accent) 14%, var(--surface))",
            border: "1px solid color-mix(in srgb, var(--accent) 28%, transparent)",
            display: "flex", alignItems: "center", justifyContent: "center",
            color: "var(--accent)", fontSize: 11.5, fontWeight: 700,
            fontFamily: "var(--font-mono)",
            flexShrink: 0,
          }}>
            {buyer.name.split(" ").map((w) => w[0]).join("").slice(0, 2)}
          </div>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={{
              fontSize: 13, fontWeight: 700, color: "var(--text)",
              whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
              lineHeight: 1.2,
            }}>
              {buyer.name}
            </div>
            <div style={{
              fontSize: 10.5, marginTop: 2,
              color: "var(--text-secondary)",
              whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
            }}>
              <span style={{
                color: hot("role") ? "var(--accent)" : "var(--text-secondary)",
                fontWeight: hot("role") ? 700 : 500,
                transition: "color 0.25s ease",
              }}>{buyer.role}</span>
              <span style={{ color: "var(--text-muted)" }}>{" · "}</span>
              <span style={{
                color: hot("co") ? "var(--accent)" : "var(--text-secondary)",
                fontWeight: hot("co") ? 700 : 500,
                transition: "color 0.25s ease",
              }}>{buyer.co}</span>
            </div>
            <div style={{
              fontSize: 9.5, color: "var(--text-muted)",
              marginTop: 2,
            }}>
              {buyer.city} · {buyer.tenure}
            </div>
          </div>
        </motion.div>

        {/* Intent verdict chip */}
        <motion.div
          initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.12 }}
          style={{
            display: "flex", alignItems: "center", gap: 6,
            padding: "6px 10px",
            borderRadius: 8,
            background: "color-mix(in srgb, var(--green) 10%, transparent)",
            border: "1px solid color-mix(in srgb, var(--green) 28%, transparent)",
          }}
        >
          <motion.span
            animate={{ opacity: [1, 0.4, 1] }}
            transition={{ duration: 1.4, repeat: Infinity }}
            style={{
              width: 6, height: 6, borderRadius: "50%",
              background: "var(--green)", boxShadow: "0 0 6px var(--green)",
            }}
          />
          <span style={{
            fontSize: 9, letterSpacing: "0.16em", fontWeight: 800,
            color: "var(--green)", fontFamily: "var(--font-mono)",
          }}>
            HOT LEAD · BUYING WINDOW
          </span>
        </motion.div>

        {/* Recent post — quoted */}
        <motion.div
          initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.2 }}
        >
          {section("Recent post")}
          <div style={{
            marginTop: 6,
            padding: "8px 10px 8px 11px",
            borderLeft: "2px solid var(--accent)",
            background: "color-mix(in srgb, var(--accent) 7%, transparent)",
            borderRadius: "0 6px 6px 0",
            fontSize: 10.5, lineHeight: 1.5,
            color: "var(--text)", fontStyle: "italic",
          }}>
            {buyer.post}
          </div>
        </motion.div>

        {/* Key signals — pills, accent-highlighted, react to tok */}
        <motion.div
          initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.28 }}
        >
          {section("Key signals")}
          <div style={{ marginTop: 6, display: "flex", flexWrap: "wrap", gap: 5 }}>
            {[
              { label: "Tier-2 expansion", tok: "signal" as PitchTok },
              { label: "Q4 ramp · now",    tok: "signal" as PitchTok },
              { label: "Hiring GTM",       tok: false    as PitchTok },
            ].map((s) => {
              const isHot = !!s.tok && activeTok === s.tok;
              return (
                <motion.span key={s.label}
                  animate={isHot ? { scale: [1, 1.05, 1] } : { scale: 1 }}
                  transition={{ duration: 0.4 }}
                  style={{
                    padding: "4px 9px",
                    fontSize: 9.5, fontWeight: 700,
                    color: isHot ? "#FFF" : "var(--accent)",
                    background: isHot
                      ? "var(--accent)"
                      : "color-mix(in srgb, var(--accent) 12%, transparent)",
                    border: `1px solid color-mix(in srgb, var(--accent) ${isHot ? 80 : 30}%, transparent)`,
                    borderRadius: 999,
                    whiteSpace: "nowrap",
                    transition: "background 0.25s ease, color 0.25s ease, border-color 0.25s ease",
                    boxShadow: isHot ? "0 0 10px color-mix(in srgb, var(--accent) 40%, transparent)" : "none",
                  }}>
                  {s.label}
                </motion.span>
              );
            })}
          </div>
        </motion.div>

        {/* Context grid — 2-col facts */}
        <motion.div
          initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, delay: 0.36 }}
        >
          {section("Context")}
          <div style={{
            marginTop: 6,
            display: "grid", gridTemplateColumns: "1fr 1fr",
            gap: 5,
          }}>
            {ctx.map((c) => (
              <div key={c.k} style={{
                padding: "5px 8px",
                borderRadius: 6,
                background: "color-mix(in srgb, var(--text) 3.5%, transparent)",
                border: "1px solid color-mix(in srgb, var(--text) 7%, transparent)",
                minWidth: 0,
              }}>
                <div style={{
                  fontSize: 7.5, letterSpacing: "0.14em", fontWeight: 800,
                  color: "var(--text-muted)", fontFamily: "var(--font-mono)",
                  textTransform: "uppercase", marginBottom: 1,
                }}>{c.k}</div>
                <div style={{
                  fontSize: c.mono ? 9.5 : 10, fontWeight: 600,
                  color: "var(--text)",
                  fontFamily: c.mono ? "var(--font-mono)" : "var(--font-sans)",
                  whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
                  lineHeight: 1.3,
                }}>{c.v}</div>
              </div>
            ))}
          </div>
        </motion.div>

        {/* Sources footer */}
        <motion.div
          initial={{ opacity: 0 }} animate={{ opacity: 1 }}
          transition={{ duration: 0.4, delay: 0.5 }}
          style={{
            display: "flex", alignItems: "center", gap: 6,
            fontSize: 8.5, letterSpacing: "0.12em", fontWeight: 700,
            color: "var(--text-muted)", fontFamily: "var(--font-mono)",
            paddingTop: 6,
            borderTop: "1px dashed color-mix(in srgb, var(--text) 10%, transparent)",
          }}
        >
          <span style={{
            width: 5, height: 5, borderRadius: "50%",
            background: "var(--green)", boxShadow: "0 0 6px var(--green)",
          }} />
          LINKEDIN · NEWS · FILINGS · 12 DOCS
        </motion.div>
      </motion.div>
    </AnimatePresence>
  );
}

/* ETA countdown — resets each time key changes (per buyer) */
function Eta() {
  const [eta, setEta] = useState(2.4);
  useEffect(() => {
    const id = setInterval(() => {
      setEta((v) => (v <= 0.1 ? 2.4 : +(v - 0.1).toFixed(1)));
    }, 220);
    return () => clearInterval(id);
  }, []);
  return (
    <span style={{
      color: eta <= 0.4 ? "var(--green)" : "var(--accent)",
      fontWeight: 700,
    }}>
      {eta.toFixed(1)}s {eta <= 0.4 ? "ready ✓" : "remaining"}
    </span>
  );
}

/* ────────────── Stage 04 — SEND ────────────── */

type SendItem = (typeof SEND_EVENTS)[number] & { _k: number };

function SendScene({ onTick }: { onTick?: () => void }) {
  const cursorRef = useRef(3);
  const [items, setItems] = useState<SendItem[]>(() =>
    SEND_EVENTS.slice(0, 3).map((e, i) => ({ ...e, _k: i }))
  );
  const [replyTick, setReplyTick] = useState(0);

  useEffect(() => {
    const id = setInterval(() => {
      const next = SEND_EVENTS[cursorRef.current % SEND_EVENTS.length];
      cursorRef.current += 1;
      setItems((prev) => [{ ...next, _k: cursorRef.current }, ...prev].slice(0, 40));
      setReplyTick((t) => t + 1);
      onTick?.();
    }, 1700);
    return () => clearInterval(id);
  }, [onTick]);

  const ROW_H = 48, GAP = 7;

  return (
    <div className="hpl-send">
      <div className="hpl-send-feed">
        <div style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          fontSize: 10, letterSpacing: "0.14em", fontWeight: 700,
          color: "var(--text-muted)", marginBottom: 10,
          fontFamily: "var(--font-mono)",
        }}>
          <span>LIVE INBOX ACTIVITY</span>
          <motion.span
            animate={{ opacity: [1, 0.4, 1] }}
            transition={{ duration: 1.6, repeat: Infinity, ease: "easeInOut" }}
            style={{ color: "var(--green)", letterSpacing: "0.18em" }}
          >
            ● STREAMING
          </motion.span>
        </div>

        <div className="hpl-scroll" style={{
          flex: 1, minHeight: 0,
          overflowY: "auto", overflowX: "hidden",
          paddingRight: 4,
        }}>
          <div style={{
            position: "relative",
            height: Math.max(ROW_H + GAP, items.length * (ROW_H + GAP) - GAP),
          }}>
          <AnimatePresence initial={false}>
            {items.map((ev, i) => (
              <motion.div
                key={ev._k}
                initial={{ top: -(ROW_H + GAP), opacity: 0, scale: 0.96, filter: "blur(4px)" }}
                animate={{ top: i * (ROW_H + GAP), opacity: i < 4 ? 1 - i * 0.05 : 0.75, scale: 1, filter: "blur(0px)" }}
                exit={{ opacity: 0, scale: 0.98, filter: "blur(3px)" }}
                transition={{ duration: 0.55, ease: [0.16, 1, 0.3, 1] }}
                style={{
                  position: "absolute", left: 0, right: 0,
                  height: ROW_H,
                  display: "flex", alignItems: "center", gap: 10,
                  padding: "0 12px",
                  background: "var(--surface)",
                  border: `1px solid ${i === 0 ? "color-mix(in srgb, var(--accent) 45%, var(--border))" : "var(--border)"}`,
                  borderRadius: 10,
                  boxShadow: i === 0 ? "0 4px 16px -10px color-mix(in srgb, var(--accent) 55%, transparent)" : "none",
                }}
              >
                <div style={{
                  width: 30, height: 30, borderRadius: "50%", flexShrink: 0,
                  background: "linear-gradient(135deg, var(--accent), var(--accent-mid))",
                  color: "#FFF", fontWeight: 800, fontSize: 10.5,
                  display: "flex", alignItems: "center", justifyContent: "center",
                  fontFamily: "var(--font-mono)",
                  boxShadow: i === 0 ? "0 0 12px color-mix(in srgb, var(--accent) 45%, transparent)" : "none",
                }}>
                  {ev.initials}
                </div>
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div style={{
                    fontSize: 12.5, fontWeight: 700, color: "var(--text)",
                    whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
                    lineHeight: 1.25,
                  }}>
                    {ev.name}
                    <span style={{ color: "var(--text-muted)", fontWeight: 500 }}> · {ev.role}</span>
                  </div>
                  <div style={{
                    fontSize: 10, color: "var(--text-muted)",
                    whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis",
                    fontFamily: "var(--font-mono)", marginTop: 2,
                  }}>
                    {ev.co} · {ev.city}
                  </div>
                </div>
                <StatusPill status={ev.status} newly={i === 0} />
              </motion.div>
            ))}
          </AnimatePresence>
          </div>
        </div>
      </div>

      <div className="hpl-send-metrics">
        <FocalMetric label="Delivered"  value={98.2} suffix="%" color="var(--text)" />
        <FocalMetric label="Replies"    value={9 + (replyTick % 3)} suffix="%" color="var(--accent)" />
      </div>
    </div>
  );
}

function StatusPill({ status, newly }: { status: "sent" | "opened" | "replied"; newly: boolean }) {
  const cfg =
    status === "replied" ? { label: "REPLIED",   c: "var(--green)"   } :
    status === "opened"  ? { label: "OPENED",    c: "var(--accent)"  } :
                           { label: "SENT",      c: "var(--text-muted)" };
  return (
    <motion.span
      initial={newly ? { scale: 0.8, opacity: 0 } : false}
      animate={{ scale: 1, opacity: 1 }}
      transition={{ duration: 0.4, ease: [0.34, 1.56, 0.64, 1] }}
      style={{
        padding: "3px 8px", borderRadius: 999,
        fontSize: 9, letterSpacing: "0.14em", fontWeight: 800,
        color: cfg.c, flexShrink: 0,
        background: `color-mix(in srgb, ${cfg.c} 14%, transparent)`,
        border: `1px solid color-mix(in srgb, ${cfg.c} 30%, transparent)`,
        fontFamily: "var(--font-mono)",
      }}
    >
      {cfg.label}
    </motion.span>
  );
}

function FocalMetric({ label, value, suffix, color }: { label: string; value: number; suffix: string; color: string }) {
  return (
    <div style={{
      padding: "12px 16px",
      background: "color-mix(in srgb, var(--accent-light) 40%, var(--surface))",
      border: "1px solid var(--border)",
      borderRadius: 10,
      flex: 1, minWidth: 0,
    }}>
      <AnimatedMetric value={value} color={color} suffix={suffix} />
      <div style={{
        fontSize: 9, letterSpacing: "0.18em", fontWeight: 700,
        color: "var(--text-muted)", marginTop: 6,
        fontFamily: "var(--font-mono)", textTransform: "uppercase",
      }}>
        {label}
      </div>
    </div>
  );
}

function AnimatedMetric({ value, color, suffix }: { value: number; color: string; suffix: string }) {
  const mv = useMotionValue(0);
  const display = useTransform(mv, (v) => `${v.toFixed(value % 1 === 0 ? 0 : 1)}${suffix}`);
  useEffect(() => {
    const c = animate(mv, value, { duration: 1.2, ease: [0.22, 1, 0.36, 1] });
    return c.stop;
  }, [value, mv]);
  return (
    <motion.div style={{
      fontSize: 20, fontWeight: 700,
      color, lineHeight: 1,
      fontFamily: "var(--font-mono)",
      fontVariantNumeric: "tabular-nums",
    }}>
      {display}
    </motion.div>
  );
}

/* ────────────── styles ────────────── */

const HPL_STYLES = `
  @keyframes hpl-scan {
    0%   { background-position: 0% 0%; }
    100% { background-position: 200% 200%; }
  }

  .hpl-panel { container-type: inline-size; }

  /* Slim scrollbars inside scene panels */
  .hpl-scroll::-webkit-scrollbar { width: 6px; }
  .hpl-scroll::-webkit-scrollbar-track { background: transparent; }
  .hpl-scroll::-webkit-scrollbar-thumb {
    background: color-mix(in srgb, var(--accent) 30%, transparent);
    border-radius: 999px;
  }
  .hpl-scroll::-webkit-scrollbar-thumb:hover {
    background: color-mix(in srgb, var(--accent) 55%, transparent);
  }
  .hpl-scroll { scrollbar-width: thin; scrollbar-color: color-mix(in srgb, var(--accent) 30%, transparent) transparent; }

  /* Scene grids — desktop defaults */
  .hpl-collect  { display: grid; grid-template-columns: 108px 1fr; gap: 16px; align-items: start; height: 100%; }
  .hpl-collect-feed { display: flex; flex-direction: column; min-height: 0; height: 100%; }
  .hpl-discover { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 14px; align-items: start; height: 100%; }
  .hpl-generate { display: grid; grid-template-columns: 200px 1fr; gap: 14px; height: 100%; }
  .hpl-send     { display: flex; flex-direction: column; gap: 12px; height: 100%; }
  .hpl-send-feed   { display: flex; flex-direction: column; min-height: 0; flex: 1; }
  .hpl-send-metrics { display: flex; gap: 8px; flex-shrink: 0; }

  /* Narrow container (panel itself narrow) — collapse two-col scenes to single */
  @container (max-width: 520px) {
    .hpl-collect  { grid-template-columns: 84px 1fr; gap: 12px; }
    .hpl-discover { grid-template-columns: 1fr; }
    .hpl-generate { grid-template-columns: 1fr; }
    .hpl-hud-run, .hpl-hud-run-sep, .hpl-hud-auto { display: none; }
  }

  /* Viewport fallbacks — in case container queries aren't supported */
  @media (max-width: 640px) {
    .hpl-collect  { grid-template-columns: 84px 1fr !important; gap: 12px !important; }
    .hpl-discover { grid-template-columns: 1fr !important; }
    .hpl-generate { grid-template-columns: 1fr !important; }
    .hpl-hud-run, .hpl-hud-run-sep, .hpl-hud-auto { display: none !important; }
    .hpl-send-metrics { flex-wrap: wrap; }
  }
`;
