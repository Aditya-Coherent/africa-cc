"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ChevronRight, User, ChevronsUpDown, Zap, Loader2, XCircle, MessageSquare, HelpCircle, Sun, Moon, Settings, LogOut } from "lucide-react";
import { NAV_ITEMS, APP_NAME, APP_TAGLINE, SUPPORT_EMAIL } from "@/lib/config";
import { useProfile } from "@/contexts/profile-context";
import { usePipelineContext } from "@/contexts/pipeline-context";
import { useRunModal } from "@/contexts/run-modal-context";
import { SmartTips } from "@/components/dashboard/smart-tips";
import { usePlanUsage } from "@/hooks/usePlan";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { LS_KEYS } from "@/lib/config";
import { storage } from "@/lib/storage";

export function Sidebar({
  userSlot,
  isMobile,
  sidebarOpen,
  onClose,
}: {
  userSlot?: React.ReactNode;
  isMobile?: boolean;
  sidebarOpen?: boolean;
  onClose?: () => void;
}) {
  const pathname = usePathname();
  const { activeProfile } = useProfile();
  const { status, forceCancel } = usePipelineContext();
  const { openModal } = useRunModal();
  const handleNavClick = () => {
    onClose?.();
  };

  return (
    <aside
      style={{
        width: 220,
        minWidth: 220,
        background: "var(--surface)",
        borderRight: "1px solid var(--border)",
        display: "flex",
        flexDirection: "column",
        padding: "14px 10px",
        gap: 0,
        height: "100vh",
        overflowY: "auto",
        position: isMobile ? "fixed" : "sticky",
        top: 0,
        left: 0,
        zIndex: isMobile ? 50 : undefined,
        transform: isMobile && !sidebarOpen ? "translateX(-100%)" : "translateX(0)",
        transition: "transform 250ms ease",
      }}
    >

      {/* Logo */}
      <div style={{ padding: "2px 4px 12px" }}>
        <Link
          href="/"
          onClick={handleNavClick}
          style={{ display: "flex", alignItems: "center", gap: 8, textDecoration: "none" }}
        >
          <img src="/cc-logo.png" alt="CoherentConnect" width={36} height={36} style={{ flexShrink: 0, display: "block", objectFit: "contain" }} />
          <div>
            <div className="font-display" style={{ fontSize: 15, color: "var(--text)", lineHeight: 1.2 }}>
              {APP_NAME}
            </div>
            <div style={{ fontSize: 10, color: "var(--text-muted)", letterSpacing: "0.05em" }}>
              {APP_TAGLINE}
            </div>
          </div>
        </Link>
      </div>

      {/* Run Scan Button */}
      <div style={{ padding: "0 2px 10px" }}>
        <RunScanButton status={status} onClick={openModal} onStop={forceCancel} />
      </div>

      {/* Divider */}
      <div style={{ height: 1, background: "var(--border)", marginBottom: 6 }} />

      {/* Nav */}
      <div style={{ display: "flex", flexDirection: "column", gap: 1, flex: 1, paddingTop: 4 }}>

        {NAV_ITEMS.map(({ id, label, href, icon: Icon }) => {
          const isActive = pathname === href || pathname.startsWith(href + "/");
          return (
            <Link
              key={id}
              href={href}
              onClick={handleNavClick}
              className={`nav-item ${isActive ? "active" : ""}`}
            >
              <Icon
                size={15}
                style={{ color: isActive ? "var(--text)" : "var(--text-muted)", flexShrink: 0 }}
              />
              <span>{label}</span>
              {isActive && (
                <ChevronRight size={12} style={{ marginLeft: "auto", color: "var(--text-muted)" }} />
              )}
            </Link>
          );
        })}
      </div>

      {/* Bottom section */}
      <div style={{ display: "flex", flexDirection: "column" }}>
        <SmartTips />
        <CompanyUsageWidget />

        {/* Footer nav links */}
        <div style={{ display: "flex", flexDirection: "column", gap: 1, marginTop: 4 }}>
          {[
            { label: "Feedback", icon: MessageSquare, href: `mailto:${SUPPORT_EMAIL}` },
            { label: "Help Center", icon: HelpCircle, href: "#" },
          ].map(({ label, icon: Icon, href }) => (
            <a
              key={label}
              href={href}
              onClick={handleNavClick}
              className="nav-item"
              style={{ textDecoration: "none", fontSize: 12, color: "var(--text-muted)" }}
            >
              <Icon size={13} style={{ flexShrink: 0 }} />
              <span>{label}</span>
            </a>
          ))}
        </div>

        {/* Divider */}
        <div style={{ height: 1, background: "var(--border)", margin: "6px 0 4px" }} />

        {/* User profile card — replaced by auth UserMenu when logged in */}
        {userSlot ?? <ProfileDropdown activeProfile={activeProfile} onClose={onClose} />}
      </div>

    </aside>
  );
}

/* ── Company Usage Widget ────────────────────────────────────────────────── */

function CompanyUsageWidget() {
  const usage = usePlanUsage();
  if (!usage) return null;

  const { companies_used, companies_limit, plan_name } = usage;
  const unlimited = companies_limit === 0;
  const pct = unlimited ? 0 : Math.min(100, Math.round((companies_used / companies_limit) * 100));
  const nearLimit = !unlimited && pct >= 80;
  const atLimit   = !unlimited && companies_used >= companies_limit;

  const barColor = atLimit ? "var(--red, #e05252)" : nearLimit ? "var(--accent)" : "var(--text-muted)";

  return (
    <div style={{
      margin: "0 2px 8px",
      padding: "8px 10px",
      background: "var(--surface-raised, rgba(255,255,255,0.04))",
      borderRadius: 6,
      border: "1px solid var(--border)",
    }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 5 }}>
        <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500 }}>
          {plan_name}
        </span>
        <span style={{ fontSize: 11, color: atLimit ? "var(--red, #e05252)" : "var(--text-muted)" }}>
          {unlimited
            ? `${companies_used.toLocaleString()}`
            : `${companies_used} / ${companies_limit}`}
        </span>
      </div>

      {!unlimited && (
        <div style={{
          height: 3,
          background: "var(--border)",
          borderRadius: 99,
          overflow: "hidden",
        }}>
          <div style={{
            height: "100%",
            width: `${pct}%`,
            background: barColor,
            borderRadius: 99,
            transition: "width 0.4s ease",
          }} />
        </div>
      )}

      {atLimit && (
        <div style={{ marginTop: 5 }}>
          <Link href="/pricing" style={{ fontSize: 10, color: "var(--accent)", textDecoration: "none" }}>
            Upgrade to continue →
          </Link>
        </div>
      )}
    </div>
  );
}


/* ── Profile Dropdown (fallback when no Auth0 session) ────────────────────── */

function ProfileDropdown({
  activeProfile,
  onClose,
}: {
  activeProfile: { user_name?: string; own_company?: string } | null;
  onClose?: () => void;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [dark, setDark] = useState(() => {
    if (typeof window === "undefined") return false;
    return storage.get(LS_KEYS.darkMode) === "true" || document.documentElement.classList.contains("dark");
  });

  function toggleDark() {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    storage.set(LS_KEYS.darkMode, String(next));
  }

  const initials = activeProfile?.user_name
    ? activeProfile.user_name.split(" ").map((w: string) => w[0]).slice(0, 2).join("").toUpperCase()
    : null;

  const ITEM: React.CSSProperties = {
    borderRadius: 6, padding: "6px 10px", cursor: "pointer",
    outline: "none", display: "flex", alignItems: "center", gap: 8,
    fontSize: 12, color: "var(--text)",
  };
  const ICON_STYLE = { size: 13, style: { flexShrink: 0, color: "var(--text-muted)" } as React.CSSProperties };

  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <button
          style={{
            width: "100%", display: "flex", alignItems: "center", gap: 9,
            padding: "7px 10px", borderRadius: 7, border: "none",
            background: "transparent", cursor: "pointer", textAlign: "left",
            transition: "background 150ms",
          }}
          className="hover:bg-[var(--surface-raised)]"
        >
          <div style={{
            width: 30, height: 30, borderRadius: 8, flexShrink: 0,
            background: activeProfile ? "var(--accent)" : "var(--surface-raised)",
            border: `1px solid ${activeProfile ? "var(--accent)44" : "var(--border)"}`,
            display: "flex", alignItems: "center", justifyContent: "center",
            fontSize: 11, fontWeight: 700, color: activeProfile ? "var(--text-on-accent)" : "var(--text-muted)",
            letterSpacing: "-0.02em",
          }}>
            {initials ?? <User size={13} />}
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", lineHeight: 1.25, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {activeProfile?.user_name ?? "No profile set up"}
            </div>
            <div style={{ fontSize: 10, color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", marginTop: 1 }}>
              {activeProfile?.own_company ?? "Click to get started"}
            </div>
          </div>
          <ChevronsUpDown size={12} style={{ color: "var(--text-xmuted)", flexShrink: 0 }} />
        </button>
      </DropdownMenuTrigger>

      <DropdownMenuContent
        side="right" align="end" sideOffset={8}
        style={{
          background: "var(--surface)", border: "1px solid var(--border)",
          boxShadow: "var(--shadow-lg)", borderRadius: 10,
          padding: 4, minWidth: 200, color: "var(--text)",
        }}
        className="z-[200]"
      >
        <DropdownMenuLabel style={{ padding: "8px 10px 10px", borderBottom: "1px solid var(--border)", marginBottom: 3, fontWeight: "normal" }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text)" }}>{activeProfile?.user_name ?? "—"}</div>
          {activeProfile?.own_company && (
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 1 }}>{activeProfile.own_company}</div>
          )}
        </DropdownMenuLabel>

        <DropdownMenuGroup>
          <DropdownMenuItem asChild style={ITEM} onSelect={() => onClose?.()}>
            <Link href="/profile"><User {...ICON_STYLE} />Profile</Link>
          </DropdownMenuItem>
        </DropdownMenuGroup>

        <DropdownMenuSeparator style={{ background: "var(--border)", margin: "3px 0" }} />

        <DropdownMenuGroup>
          <DropdownMenuItem asChild style={ITEM} onSelect={() => onClose?.()}>
            <Link href="/settings"><Settings {...ICON_STYLE} />Settings</Link>
          </DropdownMenuItem>
        </DropdownMenuGroup>

        <DropdownMenuSeparator style={{ background: "var(--border)", margin: "3px 0" }} />

        <DropdownMenuGroup>
          <DropdownMenuItem
            onSelect={(e) => { e.preventDefault(); toggleDark(); }}
            style={{ ...ITEM, color: "var(--text-muted)" }}
          >
            {dark ? <Sun size={13} style={{ flexShrink: 0 }} /> : <Moon size={13} style={{ flexShrink: 0 }} />}
            {dark ? "Light mode" : "Dark mode"}
          </DropdownMenuItem>
        </DropdownMenuGroup>

        <DropdownMenuSeparator style={{ background: "var(--border)", margin: "3px 0" }} />

        <DropdownMenuItem asChild style={{ ...ITEM, color: "var(--red)" }}>
          <a href="/auth/logout"><LogOut size={13} style={{ flexShrink: 0 }} />Log out</a>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/* ── Run Scan Button ─────────────────────────────── */

function RunScanButton({
  status,
  onClick,
  onStop,
}: {
  status: string;
  onClick: () => void;
  onStop: () => void;
}) {
  const isRunning = status === "running";

  return (
    <div style={{ display: "flex", gap: 6, width: "100%" }}>
      {isRunning && (
        <button
          onClick={onStop}
          title="Stop scanning"
          style={{
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "8px 10px",
            borderRadius: 8,
            background: "var(--red-light)",
            color: "var(--red)",
            border: "1px solid var(--red)",
            cursor: "pointer",
            transition: "all 150ms",
            flexShrink: 0,
          }}
          onMouseEnter={e => { e.currentTarget.style.background = "var(--red)"; e.currentTarget.style.color = "var(--text-on-accent)"; }}
          onMouseLeave={e => { e.currentTarget.style.background = "var(--red-light)"; e.currentTarget.style.color = "var(--red)"; }}
        >
          <XCircle size={14} />
        </button>
      )}
      <button
        onClick={onClick}
        disabled={isRunning}
        title={isRunning ? "Scanning..." : "Click to run scan"}
        style={{
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          gap: 6,
          padding: "8px 14px",
          borderRadius: 8,
          fontSize: 13,
          fontWeight: 600,
          background: isRunning ? "var(--surface-raised)" : "var(--accent)",
          color: isRunning ? "var(--text-muted)" : "var(--text-on-accent)",
          border: "none",
          cursor: isRunning ? "not-allowed" : "pointer",
          transition: "all 150ms",
          flex: 1,
        }}
        onMouseEnter={e => { if (!isRunning) e.currentTarget.style.opacity = "0.9"; }}
        onMouseLeave={e => { if (!isRunning) e.currentTarget.style.opacity = "1"; }}
      >
        {isRunning ? <Loader2 size={13} style={{ animation: "spin 1s linear infinite" }} /> : <Zap size={13} />}
        {isRunning ? "Running…" : "Play"}
      </button>
    </div>
  );
}
