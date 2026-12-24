"use client";
import { useState } from "react";
import { ThemeButton } from "@/components/theme";
import { Badge, Button, ErrorText, Field, input, PageHead, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { useSession } from "@/lib/session";

export default function Account() {
  const { user: u, reload } = useSession();
  const [setup, setSetup] = useState<{ secret: string; uri: string } | null>(null);
  const { busy, error, run } = useAction();
  if (!u) return null;
  return (
    <div className="max-w-2xl space-y-5">
      <PageHead title="Account" />
      <Panel title="Your details"><dl className="grid grid-cols-[8rem_1fr] gap-y-1.5 text-sm">{[["Name", u.name], ["Email", u.email], ["Role", u.role], ["Hospital", u.organization.name]].map(([k, v]) => <div key={k} className="contents"><dt className="text-dim">{k}</dt><dd>{v}</dd></div>)}</dl></Panel>
      <Panel title="Two-step sign-in" action={u.mfa_enabled ? <Badge tone="good">On</Badge> : <Badge tone="warn">Off</Badge>}>
        {u.mfa_enabled ? <p className="text-sm">You need a code from your authenticator app each time you sign in.</p> : !setup ? <><p className="mb-3 text-sm">Protect your account with a code from an authenticator app.</p><Button busy={busy} onClick={() => run(async () => setSetup(await api("/auth/mfa/setup", "POST")))}>Set up</Button></> : (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); const code = new FormData(e.currentTarget).get("code"); run(async () => { await api("/auth/mfa/enable", "POST", { code }); setSetup(null); await reload(); }); }}>
            <p className="text-sm">Add this key to your authenticator app, then enter the code it shows.</p><p className="num rounded bg-sunk p-3 break-all select-all">{setup.secret.match(/.{1,4}/g)?.join(" ")}</p><a className="text-sm text-accent underline underline-offset-4" href={setup.uri}>Open in an app on this device</a>
            <Field label="6-digit code">{(id) => <input id={id} name="code" required inputMode="numeric" autoComplete="one-time-code" maxLength={6} className={`${input} num max-w-40`} />}</Field><Button type="submit" busy={busy}>Turn on</Button></form>)}
        <div className="mt-2"><ErrorText>{error}</ErrorText></div>
      </Panel>
      <Panel title="Appearance"><p className="flex items-center gap-3 text-sm">Light or dark theme<ThemeButton className="grid size-10 place-items-center rounded-md border border-line hover:bg-sunk" /></p></Panel>
    </div>
  );
}
