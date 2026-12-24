"use client";
import clsx from "clsx";
import { AlertTriangle, CheckCircle2, CircleAlert, Clock, Info, Loader2, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useRef } from "react";

const btn = "inline-flex items-center justify-center gap-2 rounded-md px-3.5 min-h-10 text-sm font-medium transition-colors disabled:opacity-55 disabled:cursor-not-allowed whitespace-nowrap";
const kinds = {
  primary: "bg-accent text-accent-ink hover:brightness-110",
  secondary: "bg-panel border border-line text-ink hover:bg-sunk",
  quiet: "text-ink hover:bg-sunk",
  danger: "bg-panel border border-bad text-bad hover:bg-bad-soft",
};
type BP = React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: keyof typeof kinds; busy?: boolean; small?: boolean };
export function Button({ kind = "primary", busy, small, className, children, disabled, ...p }: BP) {
  return <button type="button" {...p} disabled={disabled || busy} aria-busy={busy || undefined} className={clsx(btn, kinds[kind], small && "min-h-8! px-2.5! text-[13px]", className)}>{busy && <Loader2 size={15} className="animate-spin" aria-hidden />}{children}</button>;
}
export function LinkButton({ href, kind = "primary", small, children, className }: { href: string; kind?: keyof typeof kinds; small?: boolean; children: React.ReactNode; className?: string }) {
  return <Link href={href} className={clsx(btn, kinds[kind], small && "min-h-8! px-2.5! text-[13px]", className)}>{children}</Link>;
}

export function Panel({ title, action, children, className, pad = true }: { title?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={clsx("rounded-lg border border-line bg-panel min-w-0", className)}>
      {title && <header className="flex flex-wrap items-center justify-between gap-2 px-4 pt-3.5 pb-1"><h2 className="text-base font-semibold">{title}</h2>{action}</header>}
      <div className={pad ? "p-4 pt-2.5" : ""}>{children}</div>
    </section>
  );
}

const tones = { bad: ["bg-bad-soft text-bad", CircleAlert], warn: ["bg-warn-soft text-warn", AlertTriangle], good: ["bg-good-soft text-good", CheckCircle2], info: ["bg-sunk text-dim", Info], wait: ["bg-warn-soft text-warn", Clock], run: ["bg-accent-soft text-ink", Loader2] } as const;
export type Tone = keyof typeof tones;
export function Badge({ tone = "info", children }: { tone?: Tone; children: React.ReactNode }) {
  const [c, I] = tones[tone];
  return <span className={clsx("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[13px] font-medium whitespace-nowrap", c)}><I size={13} aria-hidden className={tone === "run" ? "animate-spin" : ""} />{children}</span>;
}
export function Notice({ tone = "info", title, children, className }: { tone?: Tone; title?: string; children?: React.ReactNode; className?: string }) {
  const [c, I] = tones[tone];
  return <div role={tone === "bad" ? "alert" : undefined} className={clsx("flex gap-2.5 rounded-md px-3 py-2.5 text-sm", c, className)}><I size={17} className="mt-0.5 shrink-0" aria-hidden /><div className="min-w-0">{title && <p className="font-semibold">{title}</p>}{children && <div className="text-ink">{children}</div>}</div></div>;
}
export function ErrorText({ children }: { children?: string | null }) { return children ? <Notice tone="bad">{children}</Notice> : null; }

const STATUS: Record<string, [Tone, string]> = {
  queued: ["run", "Queued"], running: ["run", "Running"], awaiting_review: ["wait", "Needs review"], completed: ["good", "Completed"], stopped: ["info", "Stopped"], failed: ["bad", "Failed"],
  draft: ["wait", "Not approved"], approved: ["good", "Approved"], rejected: ["bad", "Rejected"], pending: ["wait", "Pending"], accepted: ["good", "Accepted"], active: ["good", "Active"], disabled: ["info", "Disabled"],
  adequate: ["good", "Adequate quality"], limited: ["warn", "Limited quality"], insufficient: ["bad", "Insufficient quality"], succeeded: ["good", "Done"],
  current: ["good", "Current"], superseded: ["warn", "Superseded"], not_loaded: ["warn", "Not loaded"],
  larger: ["warn", "Larger"], smaller: ["good", "Smaller"], stable: ["info", "Stable"], new: ["warn", "New"], not_seen: ["good", "No longer seen"],
};
export function Status({ value }: { value: string }) { const [t, l] = STATUS[value] ?? ["info", value.replaceAll("_", " ")]; return <Badge tone={t as Tone}>{l}</Badge>; }

export const input = "w-full rounded-md border border-line bg-panel px-3 min-h-10 text-sm text-ink placeholder:text-dim";
export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string, hintId?: string) => React.ReactNode }) {
  const id = useId();
  return <div className="space-y-1"><label htmlFor={id} className="block text-sm font-medium">{label}</label>{children(id, hint ? `${id}-h` : undefined)}{hint && <p id={`${id}-h`} className="text-[13px] text-dim">{hint}</p>}</div>;
}

export function Loading({ label = "Loading" }: { label?: string }) { return <p role="status" className="flex items-center gap-2 py-8 text-dim"><Loader2 size={16} className="animate-spin" aria-hidden />{label}</p>; }
export function Empty({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) { return <div className="py-6 text-sm text-dim">{children}{action && <div className="mt-3">{action}</div>}</div>; }

export function PageHead({ title, sub, children }: { title: React.ReactNode; sub?: React.ReactNode; children?: React.ReactNode }) {
  return <div className="mb-5 flex flex-wrap items-end justify-between gap-3"><div className="min-w-0"><h1 className="text-2xl font-semibold tracking-tight">{title}</h1>{sub && <div className="mt-0.5 text-sm text-dim">{sub}</div>}</div>{children && <div className="flex flex-wrap items-center gap-2">{children}</div>}</div>;
}

export function Table({ head, children, label }: { head: string[]; children: React.ReactNode; label: string }) {
  return <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={label}><table className="w-full text-left text-sm"><thead><tr className="border-b border-line text-[13px] text-dim">{head.map((h, i) => <th key={i} className="px-3 py-2 font-medium first:pl-4 last:pr-4">{h}</th>)}</tr></thead><tbody className="[&_td]:px-3 [&_td]:py-2.5 [&_td:first-child]:pl-4 [&_td:last-child]:pr-4 [&_tr]:border-b [&_tr]:border-line [&_tr:last-child]:border-0">{children}</tbody></table></div>;
}

export function Tabs<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: { id: T; label: string; count?: number }[]; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const move = (d: number) => {
    const i = (items.findIndex((x) => x.id === value) + d + items.length) % items.length;
    onChange(items[i].id);
    ref.current?.querySelectorAll("button")[i]?.focus();
  };
  return (
    <div ref={ref} role="tablist" aria-label={label} className="mb-4 flex gap-1 overflow-x-auto border-b border-line" onKeyDown={(e) => { if (e.key === "ArrowRight") move(1); if (e.key === "ArrowLeft") move(-1); }}>
      {items.map((t) => <button key={t.id} role="tab" type="button" aria-selected={t.id === value} tabIndex={t.id === value ? 0 : -1} onClick={() => onChange(t.id)}
        className={clsx("min-h-10 whitespace-nowrap border-b-2 px-3 text-sm font-medium", t.id === value ? "border-accent text-ink" : "border-transparent text-dim hover:text-ink")}>{t.label}{!!t.count && <span className="num ml-1.5 text-[13px] text-dim">{t.count}</span>}</button>)}
    </div>
  );
}

export function Dialog({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => { const d = ref.current; if (open && !d?.open) d?.showModal(); if (!open && d?.open) d.close(); }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby={id} className="m-auto w-[min(34rem,calc(100vw-2rem))] rounded-lg border border-line bg-panel p-0 text-ink backdrop:bg-black/50">
      {open && <div className="p-5"><div className="mb-3 flex items-start justify-between gap-3"><h2 id={id} className="text-lg font-semibold">{title}</h2><button type="button" aria-label="Close" onClick={onClose} className="-m-1.5 rounded p-1.5 text-dim hover:bg-sunk"><X size={18} /></button></div>{children}</div>}
    </dialog>
  );
}

export const when = (s: string) => new Date(s).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const ml = (n: number) => `${n.toFixed(2)} mL`;
export function Mark({ size = 28 }: { size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden><path d="M7 17a9 9 0 1 1 9 9" fill="none" stroke="#1fa79f" strokeWidth="3" strokeLinecap="round" /><circle cx="16" cy="16.5" r="3.6" fill="currentColor" /></svg>;
}
