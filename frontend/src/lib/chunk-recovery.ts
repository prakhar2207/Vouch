const CHUNK_RELOAD_KEY = "srilekh_chunk_reload_at";
const CHUNK_RELOAD_COOLDOWN_MS = 15_000;

/**
 * Returns true when an error was caused by a stale Next.js / dynamic-import chunk
 * after a new deployment invalidated old chunk hashes.
 */
export function isChunkLoadError(error: unknown): boolean {
  if (!error || typeof error !== "object") return false;
  const err = error as { name?: string; message?: string };
  if (err.name === "ChunkLoadError") return true;
  const msg = typeof err.message === "string" ? err.message : "";
  return /Loading chunk [\w-]+ failed|Loading CSS chunk|Failed to fetch dynamically imported module|Importing a module script failed/i.test(
    msg
  );
}

/**
 * Clears CacheStorage and Service Worker registrations, then reloads the app.
 */
export async function clearCachesAndReload(targetUrl?: string): Promise<void> {
  if (typeof window === "undefined") return;
  try {
    if ("caches" in window) {
      const keys = await caches.keys();
      await Promise.all(keys.map((k) => caches.delete(k)));
    }
    if ("serviceWorker" in navigator) {
      const regs = await navigator.serviceWorker.getRegistrations();
      await Promise.all(regs.map((reg) => reg.unregister()));
    }
  } catch {
    // Best-effort cleanup before reload
  }

  if (targetUrl) {
    window.location.href = targetUrl;
  } else {
    window.location.reload();
  }
}

/**
 * Automatically clears stale caches and reloads once when a ChunkLoadError occurs
 * while online, with a 15s cooldown in sessionStorage to prevent reload loops.
 */
export function attemptAutoChunkRecovery(error: unknown): boolean {
  if (typeof window === "undefined") return false;
  if (!isChunkLoadError(error)) return false;
  if (typeof navigator !== "undefined" && navigator.onLine === false) return false;

  try {
    const lastAttempt = Number(window.sessionStorage.getItem(CHUNK_RELOAD_KEY) || "0");
    const now = Date.now();
    if (lastAttempt && now - lastAttempt < CHUNK_RELOAD_COOLDOWN_MS) {
      return false;
    }
    window.sessionStorage.setItem(CHUNK_RELOAD_KEY, String(now));
  } catch {
    // If sessionStorage is unavailable, skip auto-reload to avoid looping
    return false;
  }

  void clearCachesAndReload();
  return true;
}
