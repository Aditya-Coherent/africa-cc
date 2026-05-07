/**
 * Safe localStorage wrapper — all methods are no-ops in environments where
 * localStorage is unavailable (Safari private mode, Firefox strict privacy,
 * some iOS WebViews) instead of throwing SecurityError.
 */
export const storage = {
  get: (key: string): string | null => {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set: (key: string, value: string): void => {
    try { localStorage.setItem(key, value); } catch { /* private mode */ }
  },
  remove: (key: string): void => {
    try { localStorage.removeItem(key); } catch { /* private mode */ }
  },
};
