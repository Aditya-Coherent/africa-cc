import { redirect } from "next/navigation";
import { DashboardShell } from "@/components/dashboard/shell";
import { UserMenu } from "@/components/auth/UserMenu";
import { buildAuthHeaders } from "@/lib/server-auth";
import { auth0 } from "@/lib/auth0";
import { BACKEND_URL } from "@/lib/config";
import type { UserProfile } from "@/lib/types";

type ProfileCheckResult =
  | { ok: false }                                        // no auth headers → not our user
  | { ok: true; hasProfile: false; profiles: [] }        // authenticated, no profile yet
  | { ok: true; hasProfile: true; profiles: UserProfile[] } // authenticated, profiles loaded

/**
 * Fetches profiles from the backend. Caches for 30 seconds so navigating
 * between dashboard pages (/leads → /analytics → /dashboard) does not
 * re-fetch on every layout render.
 *
 * sync-user is NOT called here — it runs once per browser session from
 * shell.tsx via a client-side effect (sessionStorage-deduplicated).
 */
async function checkProfile(base: string, headers: Record<string, string>): Promise<ProfileCheckResult> {
  if (!headers["Authorization"] && !headers["X-User-Id"]) return { ok: false };

  try {
    const profileRes = await fetch(`${base}/api/v1/profiles`, {
      headers,
      // 30-second cache: navigating between dashboard pages reuses this response.
      // Onboarding and profile creation invalidate via router.refresh() which busts the cache.
      next: { revalidate: 30 },
    });
    if (!profileRes.ok) return { ok: true, hasProfile: true, profiles: [] };
    const data = await profileRes.json();
    const profiles: UserProfile[] = Array.isArray(data) ? data : (data.profiles ?? []);
    return profiles.length > 0
      ? { ok: true, hasProfile: true, profiles }
      : { ok: true, hasProfile: false, profiles: [] };
  } catch {
    // Backend unreachable — fail open so a down backend doesn't lock users out
    return { ok: true, hasProfile: true, profiles: [] };
  }
}

export default async function DashboardLayout({ children }: { children: React.ReactNode }) {
  const base = BACKEND_URL;

  // Build auth headers once — shared by profile check and UserMenu detection.
  // Tier 0 (x-cc-user-id) covers custom-session users; Tier 1-2 cover Auth0 users.
  const headers = await buildAuthHeaders();
  const result = await checkProfile(base, headers);

  // Can't build auth headers → middleware should have blocked this — redirect to login
  if (!result.ok) redirect("/login");

  if (!result.hasProfile) redirect("/onboarding");

  // Reuse the Auth0 session the buildAuthHeaders call already resolved (avoids a second getSession).
  // For custom-session users there is no Auth0 session; sidebar falls back to local profile card.
  const session = await auth0.getSession().catch(() => null);

  return (
    <DashboardShell
      userSlot={session?.user ? <UserMenu /> : null}
      initialProfiles={result.profiles}
    >
      {children}
    </DashboardShell>
  );
}
