export class ApiError extends Error {
  constructor(message: string, public status: number, public fields: { field: string; message: string }[] = []) { super(message); }
}

let token: string | null = null; // memory only: never written to web storage
let refreshing: Promise<Session | null> | null = null;

export type User = {
  id: string; name: string; email: string; role: "admin" | "clinician" | "technician" | "patient"; permissions: string[]; mfa_enabled: boolean;
  organization: { id: string; name: string; low_bandwidth: boolean; retention_days: number };
};
export type Session = { access_token: string; user: User };

export function setToken(t: string | null) { token = t; }

export function refresh(): Promise<Session | null> {
  refreshing ??= fetch("/api/auth/refresh", { method: "POST", headers: { "X-Neo": "1" } })
    .then(async (r) => { const s: Session | null = r.ok ? await r.json() : null; token = s?.access_token ?? null; return s; })
    .catch(() => null)
    .finally(() => { refreshing = null; });
  return refreshing;
}

export async function raw(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  let r: Response;
  try {
    r = await fetch(`/api${path}`, { ...init, headers: { ...init.headers, ...(token ? { Authorization: `Bearer ${token}` } : {}) } });
  } catch (e) {
    if (init.signal?.aborted) throw e;
    throw new ApiError("The server cannot be reached. Check your connection and try again.", 0);
  }
  if (r.status === 401 && retry && !path.startsWith("/auth/login") && (await refresh())) return raw(path, init, false);
  if (!r.ok) {
    const e = (await r.json().catch(() => null))?.error;
    const fields = e?.fields ?? [];
    throw new ApiError(fields.length ? fields.map((f: { field: string; message: string }) => `${f.field.replaceAll("_", " ")}: ${f.message}`).join(" ") : e?.message ?? "The server is not responding. Try again in a moment.", r.status, fields);
  }
  return r;
}

export async function api<T = unknown>(path: string, method = "GET", body?: unknown, signal?: AbortSignal): Promise<T> {
  const r = await raw(path, { method, signal, ...(body !== undefined ? { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } } : {}) });
  return (r.status === 204 ? undefined : await r.json()) as T;
}

export async function download(path: string, name: string) {
  const url = URL.createObjectURL(await (await raw(path)).blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
