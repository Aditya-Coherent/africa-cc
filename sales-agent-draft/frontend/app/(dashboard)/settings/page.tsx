"use client";

import { useState, useEffect } from "react";
import { Sun, Moon } from "lucide-react";
import { api } from "@/lib/api";
import { LS_KEYS } from "@/lib/config";
import { storage } from "@/lib/storage";
import { PageHeader } from "@/components/ui/page-header";

type Tab = "appearance" | "advanced";

const TABS: { id: Tab; label: string }[] = [
  { id: "appearance", label: "Appearance" },
  { id: "advanced",   label: "Advanced" },
];

// -- Reusable primitives --

function SectionTitle({ children }: { children: React.ReactNode }) {
  return (
    <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-xmuted)", letterSpacing: "0.08em", marginBottom: 12, marginTop: 4 }}>
      {children}
    </div>
  );
}

function SettingRow({ label, description, children }: { label: string; description?: string; children: React.ReactNode }) {
  return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 24, padding: "14px 0", borderBottom: "1px solid var(--border)" }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 13, fontWeight: 500, color: "var(--text)", marginBottom: description ? 2 : 0 }}>{label}</div>
        {description && <div style={{ fontSize: 11, color: "var(--text-muted)", lineHeight: 1.5 }}>{description}</div>}
      </div>
      <div style={{ flexShrink: 0 }}>{children}</div>
    </div>
  );
}

// -- Appearance Tab --

function AppearanceTab() {
  const [dark, setDark] = useState(false);

  useEffect(() => {
    const stored = storage.get(LS_KEYS.darkMode);
    setDark(stored === "true" || (!stored && document.documentElement.classList.contains("dark")));
  }, []);

  const toggleDark = (val: boolean) => {
    setDark(val);
    document.documentElement.classList.toggle("dark", val);
    storage.set(LS_KEYS.darkMode, String(val));
  };

  return (
    <div style={{ maxWidth: 560 }}>
      <SectionTitle>THEME</SectionTitle>
      <SettingRow label="Colour mode" description="Switch between light and dark interface">
        <div style={{ display: "flex", gap: 6 }}>
          {[{ val: false, Icon: Sun, label: "Light" }, { val: true, Icon: Moon, label: "Dark" }].map(({ val, Icon, label }) => (
            <button
              key={label}
              onClick={() => toggleDark(val)}
              style={{
                display: "flex", alignItems: "center", gap: 5,
                padding: "6px 12px", borderRadius: 7, fontSize: 12, fontWeight: 500,
                cursor: "pointer", border: "1px solid var(--border)",
                background: dark === val ? "var(--surface-hover)" : "var(--surface)",
                color: dark === val ? "var(--text)" : "var(--text-muted)",
                transition: "background 150ms, color 150ms",
              }}
            >
              <Icon size={12} />
              {label}
            </button>
          ))}
        </div>
      </SettingRow>

      <div style={{ marginTop: 24 }}>
        <SectionTitle>TERMINAL</SectionTitle>
        <TerminalVerbositySetting />
      </div>
    </div>
  );
}

function TerminalVerbositySetting() {
  const [verbosity, setVerbosity] = useState("standard");

  useEffect(() => {
    setVerbosity(storage.get(LS_KEYS.terminalVerbosity) ?? "standard");
  }, []);

  const update = (v: string) => {
    setVerbosity(v);
    storage.set(LS_KEYS.terminalVerbosity, v);
    window.dispatchEvent(new Event("cc_verbosity_change"));
  };

  return (
    <SettingRow label="Log verbosity" description="How much detail shows in the pipeline terminal">
      <div style={{ display: "flex", gap: 4 }}>
        {["minimal", "standard", "verbose"].map(v => (
          <button
            key={v}
            onClick={() => update(v)}
            style={{
              padding: "5px 12px", borderRadius: 6, fontSize: 11, fontWeight: 500,
              cursor: "pointer", border: "1px solid var(--border)",
              background: verbosity === v ? "var(--surface-hover)" : "var(--surface)",
              color: verbosity === v ? "var(--text)" : "var(--text-muted)",
              textTransform: "capitalize",
            }}
          >
            {v}
          </button>
        ))}
      </div>
    </SettingRow>
  );
}

// -- Advanced Tab --

function AdvancedTab() {
  return (
    <div style={{ maxWidth: 560 }}>
      <SectionTitle>DESKTOP CLIENT</SectionTitle>
      <DesktopPatPanel />
    </div>
  );
}

function DesktopPatPanel() {
  const [hasPat, setHasPat] = useState<boolean | null>(null);
  const [createdAt, setCreatedAt] = useState<string | null>(null);
  const [newPat, setNewPat] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    api.getDesktopPatStatus()
      .then(s => { setHasPat(s.has_pat); setCreatedAt(s.created_at); })
      .catch(() => setHasPat(false));
  }, []);

  const generate = async () => {
    setBusy(true);
    try {
      const r = await api.generateDesktopPat();
      setNewPat(r.pat);
      setHasPat(true);
      setCreatedAt(r.created_at);
    } finally { setBusy(false); }
  };

  const revoke = async () => {
    if (!confirm("Revoke the current desktop PAT? The desktop client will stop working until you generate a new one.")) return;
    setBusy(true);
    try {
      await api.revokeDesktopPat();
      setHasPat(false);
      setCreatedAt(null);
      setNewPat(null);
    } finally { setBusy(false); }
  };

  const copy = () => {
    if (!newPat) return;
    navigator.clipboard.writeText(newPat).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  return (
    <>
      <SettingRow
        label="Personal Access Token"
        description="Required by the desktop client to authenticate with this account. Treat it like a password."
      >
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          {hasPat === null && <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Loading…</span>}
          {hasPat === true && !newPat && (
            <span style={{ fontSize: 11, color: "var(--green, #22c55e)", fontWeight: 600 }}>
              Active{createdAt ? ` · since ${new Date(createdAt).toLocaleDateString()}` : ""}
            </span>
          )}
          {hasPat === false && !newPat && (
            <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Not generated</span>
          )}
          <button
            onClick={generate}
            disabled={busy}
            style={{
              padding: "5px 10px", borderRadius: 6, border: "none",
              background: "var(--accent)", color: "var(--text-on-accent, white)",
              fontSize: 11, fontWeight: 600, cursor: busy ? "wait" : "pointer",
            }}
          >
            {hasPat ? "Regenerate" : "Generate"}
          </button>
          {hasPat && (
            <button
              onClick={revoke}
              disabled={busy}
              style={{
                padding: "5px 10px", borderRadius: 6,
                border: "1px solid var(--border)", background: "transparent",
                color: "var(--text-muted)", fontSize: 11, cursor: "pointer",
              }}
            >
              Revoke
            </button>
          )}
        </div>
      </SettingRow>

      {newPat && (
        <div style={{
          margin: "8px 0 16px", padding: "12px 14px", borderRadius: 8,
          border: "1px solid var(--accent)", background: "var(--accent-light, rgba(99,102,241,0.08))",
        }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: "var(--accent)", marginBottom: 6 }}>
            COPY THIS NOW — IT WON&apos;T BE SHOWN AGAIN
          </div>
          <div style={{
            display: "flex", alignItems: "center", gap: 8,
            padding: "8px 10px", borderRadius: 6, background: "var(--surface)",
            border: "1px solid var(--border)", fontFamily: "var(--font-mono)",
            fontSize: 12, wordBreak: "break-all",
          }}>
            <span style={{ flex: 1 }}>{newPat}</span>
            <button
              onClick={copy}
              style={{
                padding: "4px 10px", borderRadius: 5, border: "none",
                background: "var(--accent)", color: "white",
                fontSize: 11, fontWeight: 600, cursor: "pointer",
              }}
            >
              {copied ? "Copied!" : "Copy"}
            </button>
          </div>
          <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 6 }}>
            Paste this into the desktop client&apos;s Web Sync settings.
          </div>
        </div>
      )}
    </>
  );
}

// -- Page --

export default function SettingsPage() {
  const [activeTab, setActiveTab] = useState<Tab>("appearance");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const tab = params.get("tab") as Tab | null;
    if (tab && TABS.some(t => t.id === tab)) setActiveTab(tab);
  }, []);

  return (
    <>
      <PageHeader
        title="Settings"
        tabStrip={
          <div style={{ display: "flex", gap: 0, overflowX: "auto" }}>
            {TABS.map(({ id, label }) => (
              <button
                key={id}
                onClick={() => setActiveTab(id)}
                style={{
                  padding: "8px 16px", background: "none", border: "none",
                  borderBottom: activeTab === id ? "2px solid var(--accent)" : "2px solid transparent",
                  cursor: "pointer", fontSize: 13, whiteSpace: "nowrap",
                  fontWeight: activeTab === id ? 600 : 400,
                  color: activeTab === id ? "var(--text)" : "var(--text-muted)",
                  transition: "color 150ms, border-color 150ms",
                }}
              >
                {label}
              </button>
            ))}
          </div>
        }
      />

      <div style={{ flex: 1, overflow: "auto", padding: "24px" }}>
        {activeTab === "appearance" && <AppearanceTab />}
        {activeTab === "advanced" && <AdvancedTab />}
      </div>
    </>
  );
}
