"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, raw } from "./api";
import type { Job } from "./types";

/** Loads JSON and keeps the previous data on screen while reloading. */
export function useApi<T>(path: string | null) {
  const [s, set] = useState<{ path: string | null; data?: T; error?: ApiError }>({ path: null });
  const [n, bump] = useState(0);
  useEffect(() => {
    if (!path) return;
    const c = new AbortController();
    api<T>(path, "GET", undefined, c.signal).then(
      (data) => !c.signal.aborted && set({ path, data }),
      (error) => !c.signal.aborted && set((o) => ({ path, data: o.path === path ? o.data : undefined, error })),
    );
    return () => c.abort();
  }, [path, n]);
  const fresh = s.path === path;
  return { data: fresh ? s.data : undefined, error: fresh ? s.error : undefined, loading: !!path && !fresh, reload: useCallback(() => bump((x) => x + 1), []), setData: useCallback((data: T) => set({ path, data }), [path]) };
}

/** Runs an action once at a time and keeps its error message for display. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const lock = useRef(false);
  const run = useCallback(async <R,>(f: () => Promise<R>): Promise<R | undefined> => {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError(null);
    try { return await f(); } catch (e) { setError(e instanceof Error ? e.message : "Something went wrong. Try again."); } finally { lock.current = false; setBusy(false); }
  }, []);
  return { busy, error, run, setError };
}

/** Follows real workflow state over server-sent events, and falls back to polling if the stream drops. */
export function useJob(id: string | null) {
  const { data, error, reload, setData, loading } = useApi<Job>(id ? `/jobs/${id}` : null);
  const active = data?.status === "queued" || data?.status === "running";
  useEffect(() => {
    if (!id || !active) return;
    const c = new AbortController();
    (async () => {
      while (!c.signal.aborted) {
        try {
          const r = await raw(`/jobs/${id}/events`, { signal: c.signal });
          const rd = r.body!.pipeThrough(new TextDecoderStream()).getReader();
          let buf = "";
          for (;;) {
            const { value, done } = await rd.read();
            if (done) break;
            const parts = (buf += value).split("\n\n");
            buf = parts.pop()!;
            const last = parts.filter((p) => p.startsWith("data: ")).pop();
            if (last) setData(JSON.parse(last.slice(6)));
          }
          return reload();
        } catch {
          if (c.signal.aborted) return;
          await new Promise((f) => setTimeout(f, 1500));
          const j = await api<Job>(`/jobs/${id}`).catch(() => null);
          if (j && !c.signal.aborted) { setData(j); if (j.status !== "queued" && j.status !== "running") return; }
        }
      }
    })();
    return () => c.abort();
  }, [id, active, reload, setData]);
  return { job: data, error, reload, loading };
}
