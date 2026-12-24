"use client";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, refresh, setToken, type Session, type User } from "./api";

type Ctx = { user: User | null; ready: boolean; signIn: (email: string, password: string, code?: string) => Promise<User>; signOut: () => Promise<void>; reload: () => Promise<void>; can: (p: string) => boolean };
const C = createContext<Ctx | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const publicPage = usePathname() === "/"; // the landing page needs no session
  useEffect(() => {
    if (publicPage || ready) return;
    refresh().then((s) => { setUser(s?.user ?? null); setReady(true); });
  }, [publicPage, ready]);
  const signIn = useCallback(async (email: string, password: string, code?: string) => {
    const s = await api<Session>("/auth/login", "POST", { email, password, ...(code ? { code } : {}) });
    setToken(s.access_token);
    setUser(s.user);
    return s.user;
  }, []);
  const signOut = useCallback(async () => {
    await api("/auth/logout", "POST").catch(() => {});
    setToken(null);
    setUser(null);
  }, []);
  const reload = useCallback(async () => setUser(await api<User>("/auth/me")), []);
  const v = useMemo(() => ({ user, ready, signIn, signOut, reload, can: (p: string) => !!user?.permissions.includes(p) }), [user, ready, signIn, signOut, reload]);
  return <C.Provider value={v}>{children}</C.Provider>;
}

export function useSession() {
  const c = useContext(C);
  if (!c) throw new Error("SessionProvider is missing");
  return c;
}

export const home = (u: User) => (u.role === "patient" ? "/portal" : u.role === "admin" ? "/admin" : "/dashboard");
