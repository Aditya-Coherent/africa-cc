"use client";

import { createContext, useContext, useState, useEffect, useCallback } from "react";
import { listProfiles } from "@/lib/api";
import type { UserProfile } from "@/lib/types";
import { LS_KEYS } from "@/lib/config";

const STORAGE_KEY = LS_KEYS.activeProfileId;

interface ProfileContextValue {
  activeProfile: UserProfile | null;
  profiles: UserProfile[];
  loading: boolean;
  fetchFailed: boolean;
  setActiveProfileId: (id: string) => void;
  refreshProfiles: () => Promise<void>;
}

const ProfileContext = createContext<ProfileContextValue>({
  activeProfile: null,
  profiles: [],
  loading: true,
  fetchFailed: false,
  setActiveProfileId: () => {},
  refreshProfiles: async () => {},
});

export function ProfileProvider({
  children,
  initialProfiles = [],
}: {
  children: React.ReactNode;
  initialProfiles?: UserProfile[];
}) {
  const [profiles, setProfiles] = useState<UserProfile[]>(initialProfiles);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [loading, setLoading] = useState(initialProfiles.length === 0);
  const [fetchFailed, setFetchFailed] = useState(false);

  const refreshProfiles = useCallback(async () => {
    try {
      setFetchFailed(false);
      // Hard 5-second timeout — if the backend is down, fail fast and show
      // the "Could not reach the server" UI instead of a forever spinner.
      const res = await Promise.race([
        listProfiles(),
        new Promise<never>((_, reject) =>
          setTimeout(() => reject(new Error("backend unreachable (5s timeout)")), 5000),
        ),
      ]);
      setProfiles(res.profiles);
      // Auto-select: restore stored id, or pick first if only one
      const stored = typeof window !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
      const ids = res.profiles.map((p) => p.profile_id);
      if (stored && ids.includes(stored)) {
        setActiveId(stored);
      } else if (res.profiles.length === 1) {
        setActiveId(res.profiles[0].profile_id);
      }
    } catch { setFetchFailed(true); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => {
    // Skip client fetch if server already provided profiles via initialProfiles.
    // refreshProfiles() is still available for explicit refresh (e.g. after profile creation).
    if (initialProfiles.length > 0) {
      // Auto-select from server-provided profiles
      const stored = typeof window !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
      const ids = initialProfiles.map((p) => p.profile_id);
      if (stored && ids.includes(stored)) setActiveId(stored);
      else if (initialProfiles.length === 1) setActiveId(initialProfiles[0].profile_id);
      return;
    }
    refreshProfiles();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const setActiveProfileId = useCallback((id: string) => {
    setActiveId(id);
    if (typeof window !== "undefined") localStorage.setItem(STORAGE_KEY, id);
  }, []);

  const activeProfile = profiles.find((p) => p.profile_id === activeId) ?? null;

  return (
    <ProfileContext.Provider value={{ activeProfile, profiles, loading, fetchFailed, setActiveProfileId, refreshProfiles }}>
      {children}
    </ProfileContext.Provider>
  );
}

export function useProfile() {
  return useContext(ProfileContext);
}
