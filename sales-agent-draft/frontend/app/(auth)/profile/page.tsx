"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { listProfiles, getProfile } from "@/lib/api";
import { OnboardingWizard } from "@/app/(auth)/onboarding/page";
import type { UserProfile } from "@/lib/types";
import { LS_KEYS } from "@/lib/config";
import { storage } from "@/lib/storage";

/**
 * /profile — View/edit the user's profile.
 * Clean URL, no query params. One user = one profile.
 * Standalone page (no dashboard shell) — the wizard has its own layout.
 */
export default function ProfilePage() {
  const router = useRouter();
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setLoading(true);
    setError(null);
    listProfiles()
      .then(async (res) => {
        if (res.profiles.length === 0) {
          router.replace("/onboarding");
          return;
        }
        const stored = storage.get(LS_KEYS.activeProfileId);
        const id = (stored && res.profiles.find(p => p.profile_id === stored))
          ? stored
          : res.profiles[0].profile_id;
        const full = await getProfile(id);
        setProfile(full);
        setLoading(false);
      })
      .catch((err) => {
        const msg = err?.message || "";
        if (msg.includes("401") || msg.includes("403")) {
          router.replace("/login");
        } else {
          setLoading(false);
          setError("Could not load your profile. Is the server running?");
        }
      });
  };

  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (loading) {
    return (
      <div style={{
        display: "flex", alignItems: "center", justifyContent: "center",
        height: "100vh", background: "var(--bg)",
      }}>
        <div style={{ textAlign: "center" }}>
          <div style={{
            width: 24, height: 24, border: "2.5px solid var(--border)",
            borderTopColor: "var(--accent)", borderRadius: "50%",
            animation: "spin 0.8s linear infinite", margin: "0 auto 10px",
          }} />
          <div style={{ fontSize: 13, color: "var(--text-muted)" }}>Loading profile…</div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div style={{
        display: "flex", alignItems: "center", justifyContent: "center",
        height: "100vh", background: "var(--bg)",
      }}>
        <div style={{ textAlign: "center", maxWidth: 320 }}>
          <div style={{ fontSize: 13, color: "var(--text-muted)", marginBottom: 16 }}>{error}</div>
          <div style={{ display: "flex", gap: 8, justifyContent: "center" }}>
            <button onClick={load} style={{
              padding: "6px 16px", background: "var(--accent)", color: "#fff",
              border: "none", borderRadius: 6, cursor: "pointer", fontSize: 13,
            }}>Retry</button>
            <button onClick={() => router.push("/dashboard")} style={{
              padding: "6px 16px", background: "transparent", color: "var(--text-muted)",
              border: "1px solid var(--border)", borderRadius: 6, cursor: "pointer", fontSize: 13,
            }}>Dashboard</button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <OnboardingWizard
      existingProfile={profile ?? undefined}
      initialViewOnly={true}
      showViewOnlySignOut
      onBack={() => router.push("/dashboard")}
      backLabel="Dashboard"
      onComplete={async (profileId: string) => {
        storage.set(LS_KEYS.activeProfileId, profileId);
        router.push("/dashboard");
      }}
    />
  );
}
