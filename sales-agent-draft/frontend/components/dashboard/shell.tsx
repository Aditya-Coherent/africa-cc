"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Menu } from "lucide-react";
import { NAV_ITEMS } from "@/lib/config";
import { PipelineProvider } from "@/contexts/pipeline-context";
import { ProfileProvider } from "@/contexts/profile-context";
import { RunModalProvider } from "@/contexts/run-modal-context";
import { Sidebar } from "@/components/dashboard/sidebar";
import { TerminalPanel } from "@/components/dashboard/terminal-panel";
import { RunPipelineModal } from "@/components/dashboard/run-pipeline-modal";
import { FeedbackFab } from "@/components/ui/feedback-fab";


const MOBILE_BP = 768;


function OnboardingGuard({ children }: { children: React.ReactNode }) {
  // Server layout (DashboardLayout) runs syncAndCheckProfile() on every navigation and redirects
  // server-side if no profile exists. No client-side redirect needed — it only causes race conditions.
  return <>{children}</>;
}

export function DashboardShell({
  children,
  userSlot,
  initialProfiles = [],
}: {
  children: React.ReactNode;
  userSlot?: React.ReactNode;
  initialProfiles?: import("@/lib/types").UserProfile[];
}) {
  const pathname = usePathname();
  const [isMobile, setIsMobile] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  // Call sync-user once per browser session — not on every page navigation.
  // sessionStorage flag survives tab navigation but resets on new tab/session.
  useEffect(() => {
    if (typeof sessionStorage === "undefined") return;
    if (sessionStorage.getItem("cc_synced")) return;
    fetch("/api/proxy/api/v1/auth/sync-user", { method: "POST" })
      .then(() => sessionStorage.setItem("cc_synced", "1"))
      .catch(() => {});
  }, []);

  // Derive current page label for mobile top bar
  const currentPageLabel = NAV_ITEMS.find(
    n => pathname === n.href || pathname.startsWith(n.href + "/")
  )?.label ?? "";

  // Drive isMobile from matchMedia — reliable on resize
  useEffect(() => {
    const mq = window.matchMedia(`(max-width: ${MOBILE_BP - 1}px)`);
    const update = (e: MediaQueryListEvent | MediaQueryList) => {
      setIsMobile(e.matches);
      if (e.matches) setSidebarOpen(false); // auto-collapse when going mobile
    };
    update(mq); // set initial value
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  // Close sidebar on route change (mobile only)
  useEffect(() => {
    if (isMobile) setSidebarOpen(false);
  }, [pathname, isMobile]);

  return (
    <ProfileProvider initialProfiles={initialProfiles}>
    <PipelineProvider>
    <RunModalProvider>
      <OnboardingGuard>
        <div style={{ display: "flex", flexDirection: "column", height: "100vh", overflow: "hidden" }}>

          {/* Mobile top bar — one unified bar: [☰] [Page Title] [Bell] */}
          {isMobile && (
            <div style={{
              height: 48, flexShrink: 0,
              background: "var(--surface)",
              borderBottom: "1px solid var(--border)",
              display: "flex", alignItems: "center",
              padding: "0 4px 0 0",
              zIndex: 30,
            }}>
              <button
                onClick={() => setSidebarOpen(true)}
                aria-label="Open menu"
                style={{
                  background: "transparent", border: "none", cursor: "pointer",
                  color: "var(--text-muted)", padding: "0 14px", height: "100%",
                  display: "flex", alignItems: "center", justifyContent: "center",
                }}
              >
                <Menu size={18} />
              </button>

              {/* Current page title — replaces the separate PageHeader title on mobile */}
              {currentPageLabel && (
                <span className="font-display" style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.02em" }}>
                  {currentPageLabel}
                </span>
              )}

              <div style={{ marginLeft: "auto" }} />
            </div>
          )}

          {/* Backdrop */}
          {isMobile && sidebarOpen && (
            <div
              onClick={() => setSidebarOpen(false)}
              style={{ position: "fixed", inset: 0, zIndex: 40, background: "rgba(0,0,0,0.45)" }}
            />
          )}

          <div style={{ display: "flex", flex: 1, background: "var(--bg)", overflow: "hidden", minHeight: 0 }}>
            <Sidebar
              userSlot={userSlot}
              isMobile={isMobile}
              sidebarOpen={sidebarOpen}
              onClose={() => setSidebarOpen(false)}
            />
            <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", minWidth: 0 }}>
              <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", minHeight: 0 }}>
                {children}
              </div>
              <TerminalPanel />
            </div>
          </div>

          <FeedbackFab />
          <RunPipelineModal />
        </div>
      </OnboardingGuard>
    </RunModalProvider>
    </PipelineProvider>
    </ProfileProvider>
  );
}
