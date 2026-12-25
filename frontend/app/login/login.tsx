"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, ErrorText, Field, input, Mark, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { home, useSession } from "@/lib/session";

type Mode = "signin" | "register" | "verify" | "forgot" | "reset";
const TITLE: Record<Mode, string> = { signin: "Welcome back", register: "Request an account", verify: "Verify your email", forgot: "Reset your password", reset: "Choose a new password" };

const SUB: Record<Mode, string> = {
  signin: "Sign in to review your cases.", register: "An administrator at your hospital approves new accounts.", verify: "Enter the token we sent you.", forgot: "We will send you a reset message.", reset: "Enter the token we sent you, then your new password.",
};

export function Login() {
  const { user, ready, signIn } = useSession();
  const router = useRouter();
  const q = useSearchParams();
  const [mode, setMode] = useState<Mode>("signin");
  const [msg, setMsg] = useState<string | null>(null);
  const [mfa, setMfa] = useState(false);
  const { busy, error, run, setError } = useAction();
  const go = (m: Mode, note: string | null = null) => { setMode(m); setMsg(note); setError(null); setMfa(false); };
  useEffect(() => {
    if (!ready || !user) return;
    const n = q.get("next");
    router.replace(n && /^\/(?![/\\])/.test(n) ? n : home(user));
  }, [ready, user, router, q]);

  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    run(async () => {
      if (mode === "signin") {
        try { await signIn(f.email, f.password, f.code); } catch (x) {
          if (x instanceof Error && x.message === "mfa_required") return setMfa(true);
          throw x;
        }
      }
      if (mode === "register") go("verify", (await api<{ message: string }>("/auth/register", "POST", f)).message);
      if (mode === "verify") go("signin", (await api<{ message: string }>("/auth/verify-email", "POST", f)).message);
      if (mode === "forgot") go("reset", (await api<{ message: string }>("/auth/forgot-password", "POST", f)).message);
      if (mode === "reset") go("signin", (await api<{ message: string }>("/auth/reset-password", "POST", f)).message);
    });
  };
  const text = (name: string, label: string, p: React.InputHTMLAttributes<HTMLInputElement> = {}, hint?: string) =>
    <Field label={label} hint={hint}>{(id, h) => <input id={id} aria-describedby={h} name={name} required className={input} {...p} />}</Field>;
  const password = (hint?: string) => text("password", mode === "reset" ? "New password" : "Password", { type: "password", autoComplete: mode === "signin" ? "current-password" : "new-password" }, hint);
  const rule = "At least 12 characters.";

  return (
    <main className="grid min-h-screen place-items-center px-4 py-10">
      <div className="w-full max-w-md">
        <div className="rounded-2xl border border-line bg-panel p-6 shadow-[0_12px_40px_-16px_rgb(16_34_47/0.25)] sm:p-9">
          <Link href="/" className="mb-7 inline-flex items-center gap-2 text-lg font-semibold"><Mark />NEO</Link>
          <h1 className="text-2xl font-semibold tracking-tight">{TITLE[mode]}</h1>
          <p className="mt-1 mb-6 text-dim">{SUB[mode]}</p>
          <form key={mode} onSubmit={submit} className="space-y-4">
            {msg && <Notice>{msg}</Notice>}
            {(mode === "verify" || mode === "reset") && <Notice tone="warn">This prototype has no email service. Messages are saved on the server in data/outbox.</Notice>}
            <ErrorText>{error}</ErrorText>
            {mode === "register" && text("name", "Full name", { autoComplete: "name" })}
            {(mode === "signin" || mode === "register" || mode === "forgot") && text("email", "Email", { type: "email", autoComplete: "username" })}
            {mode === "register" && text("organization", "Hospital name", {}, "Must match a hospital that already uses NEO.")}
            {(mode === "verify" || mode === "reset") && text("token", "Token from the message", { autoComplete: "off" })}
            {mode === "signin" && password()}
            {(mode === "register" || mode === "reset") && password(rule)}
            {mfa && text("code", "6-digit code", { inputMode: "numeric", autoComplete: "one-time-code", autoFocus: true, maxLength: 6 }, "From your authenticator app.")}
            <Button type="submit" busy={busy} className="w-full">{{ signin: "Sign in", register: "Request account", verify: "Verify email", forgot: "Send reset message", reset: "Change password" }[mode]}</Button>
          </form>
          <div className="mt-5 flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {(mode === "signin" ? [["register", "Request an account"], ["forgot", "Forgot password"], ["verify", "Verify email"]] : [["signin", "Back to sign in"]]).map(([m, l]) =>
              <button key={m} type="button" className="min-h-8 font-medium text-accent underline underline-offset-4" onClick={() => go(m as Mode)}>{l}</button>)}
          </div>
          {mode === "signin" && <p className="mt-6 border-t border-line pt-4 text-sm text-dim">Trying the demo? The fictional accounts are listed in <code className="num">demo/accounts.json</code>.</p>}
        </div>
        <p className="mt-5 text-center text-[13px] text-dim">Research prototype, not a medical device.</p>
      </div>
    </main>
  );
}
