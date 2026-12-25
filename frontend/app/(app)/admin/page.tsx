"use client";
import { useState } from "react";
import { Pager } from "@/components/pager";
import { SourceLine } from "@/components/evidence";
import { Badge, Button, Dialog, Empty, ErrorText, Field, input, Loading, Notice, PageHead, Panel, Status, Table, Tabs, when } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Page, Source } from "@/lib/types";

type U = { id: string; name: string; email: string; role: string; status: string; email_verified: boolean; mfa_enabled: boolean };
type Sys = {
  environment: string; database: string; device: string; worker: string; disk_free_gb: number; queue: Record<string, number>; models: { name: string; loaded: boolean; error?: string; version?: string }[];
  agents: { agent: string; title: string; tools: string[] }[]; gates: Record<string, string>; language_model: Record<string, unknown>; receiving: { on: boolean; title: string; address: string; senders: string[] }; retention: { days: number; cases_past_retention: number; note: string };
  security: Record<string, string | boolean>; model_versions: { name: string; version: string; training_data: string; metrics: Record<string, unknown>; active: boolean; sha256: string }[];
};
type Doc = Source & { license: string; passages: number; flags: string[]; preview: string[] };
const ROLES = ["clinician", "technician", "admin", "patient"];
const words = (k: string) => { const t = k.replaceAll("_", " "); return (t[0].toUpperCase() + t.slice(1)).replace(/\btls\b/i, "TLS").replace(/\bai\b/i, "AI").replace(/\biou\b/, "IoU").replace("dice", "Dice").replace("hd95 mm", "HD95 (mm)").replace("error ml mean abs", "error, mean (mL)").replace("p10", "10th percentile"); };
const show = (v: unknown): string => (typeof v === "boolean" ? (v ? "Yes" : "No") : typeof v === "number" ? String(+v.toFixed(3)) : v === null ? "None" : Array.isArray(v) ? v.map(show).join(" to ") : typeof v === "object" ? Object.entries(v as object).map(([a, b]) => `${words(a)} ${show(b)}`).join(", ") : String(v));

function Users() {
  const { user } = useSession();
  const [p, setP] = useState(1);
  const { data: d, error, reload } = useApi<Page<U>>(`/admin/users?p=${p}`);
  const [open, setOpen] = useState(false);
  const act = useAction();
  const patch = (id: string, b: object) => act.run(async () => { await api(`/admin/users/${id}`, "PATCH", b); reload(); });
  if (!d) return error ? <ErrorText>{error.message}</ErrorText> : <Loading />;
  return (
    <Panel title="Users" action={<Button small onClick={() => setOpen(true)}>Add user</Button>} pad={false}>
      {!open && <div className="px-4"><ErrorText>{act.error}</ErrorText></div>}
      <Table label="Users" head={["Name", "Role", "Status", "Two-step", ""]}>{d.items.map((u) => <tr key={u.id}><td>{u.name}<p className="text-[13px] text-dim">{u.email}</p></td>
        <td><select aria-label={`Role of ${u.name}`} className="min-h-8 rounded border border-line bg-panel px-1.5" value={u.role} disabled={u.id === user?.id || act.busy} onChange={(e) => patch(u.id, { role: e.target.value })}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></td>
        <td><Status value={u.status} />{u.status === "pending" && !u.email_verified && <p className="text-[13px] text-dim">Email not verified</p>}</td><td>{u.mfa_enabled ? "On" : "Off"}</td>
        <td className="text-right">{u.id !== user?.id && <Button small kind="secondary" busy={act.busy} onClick={() => patch(u.id, { status: u.status === "active" ? "disabled" : "active" })}>{u.status === "active" ? "Disable" : "Activate"}</Button>}</td></tr>)}</Table>
      <Pager page={d.page} size={d.size} total={d.total} onPage={setP} />
      <Dialog open={open} onClose={() => setOpen(false)} title="Add user"><form className="space-y-4" onSubmit={(e) => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.currentTarget)); act.run(async () => { await api("/admin/users", "POST", f); setOpen(false); reload(); }); }}>
        <Field label="Full name">{(i) => <input id={i} name="name" required className={input} />}</Field><Field label="Email">{(i) => <input id={i} name="email" type="email" required className={input} />}</Field>
        <Field label="Role">{(i) => <select id={i} name="role" className={input}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select>}</Field><Field label="First password" hint="At least 12 characters. Ask the user to change it with the reset link.">{(i, h) => <input id={i} aria-describedby={h} name="password" type="password" autoComplete="new-password" required className={input} />}</Field>
        <ErrorText>{act.error}</ErrorText><Button type="submit" busy={act.busy}>Add user</Button></form></Dialog>
    </Panel>
  );
}

function Audit() {
  const [p, setP] = useState(1);
  const [a, setA] = useState("");
  const { data: d, error } = useApi<Page<{ seq: number; at: string; actor: string; action: string; target: string; detail: Record<string, unknown>; hash: string }> & { chain: { intact: boolean; entries: number; broken_at: number | null } }>(`/admin/audit?p=${p}&action=${a}`);
  if (!d) return error ? <ErrorText>{error.message}</ErrorText> : <Loading />;
  return (
    <div className="space-y-4">
      <Notice tone={d.chain.intact ? "good" : "bad"} title={d.chain.intact ? `The audit chain is intact (${d.chain.entries} entries checked)` : `The audit chain is broken at entry ${d.chain.broken_at}`}>Each entry contains a hash of the one before it, so a changed or deleted entry can be detected.</Notice>
      <Panel title="Audit log" pad={false} action={<select aria-label="Filter by area" className="min-h-8 rounded border border-line bg-panel px-1.5 text-sm" value={a} onChange={(e) => { setA(e.target.value); setP(1); }}><option value="">All areas</option>{["auth", "case", "consent", "study", "job", "agent", "review", "report", "treatment", "kb", "user"].map((x) => <option key={x} value={x}>{words(x)}</option>)}</select>}>
        <Table label="Audit log" head={["Entry", "Time", "Who", "Action", "Details", "Hash"]}>{d.items.map((e) => <tr key={e.seq}><td className="num">{e.seq}</td><td className="whitespace-nowrap">{when(e.at)}</td><td>{e.actor}</td><td className="num text-[13px]">{e.action}</td><td className="text-[13px]">{Object.entries(e.detail ?? {}).map(([k, v]) => `${words(k)}: ${show(v)}`).join(", ")}</td><td className="num text-[13px] text-dim">{e.hash}</td></tr>)}</Table>
        <Pager page={d.page} size={d.size} total={d.total} onPage={setP} /></Panel>
    </div>
  );
}

function System() {
  const { data: d, error } = useApi<Sys>("/admin/system");
  if (!d) return error ? <ErrorText>{error.message}</ErrorText> : <Loading />;
  const dl = (o: Record<string, unknown>) => <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-1.5 text-sm">{Object.entries(o).map(([k, v]) => <div key={k} className="contents"><dt className="text-dim">{words(k)}</dt><dd className="text-right">{show(v)}</dd></div>)}</dl>;
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Panel title="Service">{dl({ environment: d.environment, database: d.database, compute_device: d.device, worker: d.worker, free_disk_space: `${d.disk_free_gb} GB`, ...Object.fromEntries(Object.entries(d.queue).map(([k, v]) => [`analyses ${k}`, v])) })}</Panel>
      <Panel title="Security">{dl(d.security)}</Panel>
      <Panel title="Models" className="lg:col-span-2">{d.model_versions.length ? <div className="grid gap-4 md:grid-cols-2">{d.model_versions.map((m) => { const l = d.models.find((x) => x.name === m.name); return <div key={m.name + m.version} className="rounded-md border border-line p-3"><p className="flex items-center justify-between font-semibold"><span className="num">{m.name} {m.version}</span>{l && <Badge tone={l.loaded ? "good" : "bad"}>{l.loaded ? "Loaded, checksum matches" : l.error}</Badge>}</p><p className="mb-2 text-sm text-dim">{m.training_data}</p>{dl(m.metrics)}<p className="num mt-2 text-[13px] text-dim">SHA-256 {m.sha256}…</p></div>; })}</div> : <Empty>No model is registered.</Empty>}<p className="mt-3 text-sm text-dim">Scores come from computer-generated test scans. They say nothing about accuracy in patients.</p></Panel>
      <Panel title="Agents and their permissions" className="lg:col-span-2" pad={false}><Table label="Agents" head={["Agent", "Tools it may use"]}>{d.agents.map((a) => <tr key={a.agent}><td className="font-medium whitespace-nowrap">{a.title}</td><td>{a.tools.map(words).join(", ")}</td></tr>)}</Table><p className="px-4 pb-3 text-sm text-dim">A request for any other tool is refused and logged. No agent can approve, prescribe, message a patient or change access. These permissions are fixed in code.</p></Panel>
      <Panel title="Scans from MRI machines">{dl(d.receiving.on ? { receiving: "On", name_in_dicom: d.receiving.title, address: d.receiving.address, machines_allowed: d.receiving.senders.join(", ") || "None for this hospital" } : { receiving: "Off" })}</Panel>
      <Panel title="Language model">{dl(d.language_model)}</Panel>
    </div>
  );
}

function Knowledge() {
  const { data: d, error, reload } = useApi<Doc[]>("/admin/guidelines");
  const [open, setOpen] = useState(false);
  const act = useAction();
  const set = (id: string, s: string) => act.run(async () => { await api(`/admin/guidelines/${id}/${s}`, "POST"); reload(); });
  if (!d) return error ? <ErrorText>{error.message}</ErrorText> : <Loading />;
  return (
    <Panel title="Clinical knowledge base" action={<Button small onClick={() => setOpen(true)}>Add document</Button>}>
      <p className="mb-3 text-sm text-dim">New documents stay out of search until you approve them. Text that looks like instructions to software blocks approval.</p>
      {!open && <ErrorText>{act.error}</ErrorText>}
      <ul className="divide-y divide-line">{d.map((x) => <li key={x.id} className="flex flex-wrap items-start justify-between gap-3 py-3"><div className="min-w-0 max-w-3xl"><SourceLine s={x} /><p className="text-[13px] text-dim">{x.passages} {x.passages === 1 ? "passage" : "passages"}. {x.read_level}. {x.license}</p>{x.flags.length > 0 && <Badge tone="bad">Instruction-like text found</Badge>}
        {x.preview.length > 0 && <details className="mt-1 text-sm"><summary className="text-dim">Preview</summary>{x.preview.map((t) => <p key={t} className="mt-1">{t}</p>)}</details>}</div>
        <div className="flex gap-2">{x.status !== "current" && x.passages > 0 && <Button small kind="secondary" busy={act.busy} onClick={() => set(x.id, "current")}>Approve</Button>}{x.status === "current" && <Button small kind="secondary" busy={act.busy} onClick={() => set(x.id, "superseded")}>Mark superseded</Button>}{x.status === "pending" && <Button small kind="danger" busy={act.busy} onClick={() => set(x.id, "rejected")}>Reject</Button>}</div></li>)}</ul>
      <Dialog open={open} onClose={() => setOpen(false)} title="Add document"><form className="space-y-3" onSubmit={(e) => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.currentTarget)); act.run(async () => { await api("/admin/guidelines", "POST", { ...f, year: +f.year }); setOpen(false); reload(); }); }}>
        <Field label="Title">{(i) => <input id={i} name="title" required minLength={5} className={input} />}</Field><div className="grid grid-cols-2 gap-3"><Field label="Organisation">{(i) => <input id={i} name="organisation" required className={input} />}</Field><Field label="Year">{(i) => <input id={i} name="year" type="number" min={1990} max={2100} required className={input} />}</Field></div>
        <Field label="Link">{(i) => <input id={i} name="url" type="url" required className={input} />}</Field><div className="grid grid-cols-2 gap-3"><Field label="Licence">{(i) => <input id={i} name="license" required className={input} />}</Field><Field label="Type">{(i) => <select id={i} name="kind" className={input}><option value="guideline">Guideline</option><option value="institutional protocol">Hospital protocol</option><option value="review">Review</option><option value="study">Study</option></select>}</Field></div>
        <Field label="Text" hint="Add only text you may store and quote.">{(i, h) => <textarea id={i} aria-describedby={h} name="text" rows={7} required minLength={40} className={`${input} py-2`} />}</Field><ErrorText>{act.error}</ErrorText><Button type="submit" busy={act.busy}>Submit for approval</Button></form></Dialog>
    </Panel>
  );
}

function Settings() {
  const { user, reload } = useSession();
  const { data: d } = useApi<Sys>("/admin/system");
  const [ok, setOk] = useState(false);
  const act = useAction();
  if (!user) return null;
  return (
    <Panel title="Hospital settings" className="max-w-2xl"><form className="space-y-4" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); act.run(async () => { await api("/admin/organization", "PATCH", { retention_days: +f.get("days")!, low_bandwidth: f.get("low") === "on" }); await reload(); setOk(true); }); }}>
      <Field label="Keep cases for (days)" hint={d ? `${d.retention.cases_past_retention} cases are past this limit. ${d.retention.note}` : undefined}>{(i, h) => <input id={i} aria-describedby={h} name="days" type="number" min={30} max={36500} defaultValue={user.organization.retention_days} className={`${input} num max-w-40`} />}</Field>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" name="low" defaultChecked={user.organization.low_bandwidth} className="mt-1 size-4 accent-[var(--accent)]" /><span>Low-bandwidth mode<span className="block text-dim">Scans open at reduced detail, about one eighth of the data. Users can still load full detail.</span></span></label>
      <ErrorText>{act.error}</ErrorText>{ok && <Notice tone="good">Settings saved.</Notice>}<Button type="submit" busy={act.busy}>Save settings</Button></form></Panel>
  );
}

export default function Admin() {
  const [tab, setTab] = useState<"users" | "audit" | "system" | "kb" | "settings">("users");
  return <><PageHead title="Administration" sub="Administrators manage the system. They cannot open patient cases." /><Tabs label="Administration sections" value={tab} onChange={setTab} items={[{ id: "users", label: "Users" }, { id: "audit", label: "Audit log" }, { id: "system", label: "System and models" }, { id: "kb", label: "Knowledge base" }, { id: "settings", label: "Settings" }]} />{{ users: <Users />, audit: <Audit />, system: <System />, kb: <Knowledge />, settings: <Settings /> }[tab]}</>;
}
