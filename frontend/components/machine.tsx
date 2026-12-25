"use client";
import clsx from "clsx";
import { Cable, Check, Loader2, ScanLine } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, ErrorText, Field, input, LinkButton, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";

type Run = { case_id: string; case: string; state: "starting" | "sending" | "sent" | "started" | "failed"; sent: number; total: number; series: { name: string; n: number; of: number }[]; error: string | null; job_id: string | null };
export type Simulator = { available: boolean; machine: string; scans: { id: string; title: string }[]; cases: { id: string; pseudonym: string; consent: boolean }[]; run: Run | null };

const SERIES = ["T1 after contrast", "FLAIR", "T1", "T2"];

/** The console of a simulated MRI machine. The images really travel over the DICOM connection; only the machine and the patient are made up. */
export function Machine({ sim, preset }: { sim: Simulator; preset: string }) {
  const [run, setRun] = useState<Run | null>(sim.run && ["starting", "sending", "sent"].includes(sim.run.state) ? sim.run : null);
  const [target, setTarget] = useState(sim.cases.some((c) => c.id === preset) ? preset : "");
  const [scan, setScan] = useState(sim.scans[1]?.id ?? "demo-b");
  const [agreed, setAgreed] = useState(false);
  const act = useAction();
  const { data, reload } = useApi<Simulator>(run ? "/simulator" : null);
  const live = data?.run && run && data.run.case_id === run.case_id ? data.run : run;
  const moving = !!live && ["starting", "sending", "sent"].includes(live.state);
  useEffect(() => {
    if (!moving) return;
    const t = setInterval(reload, 400);
    return () => clearInterval(t);
  }, [moving, reload]);
  const chosen = sim.cases.find((c) => c.id === target);
  const send = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    act.run(async () => setRun(await api<Run>("/simulator/send", "POST", { ...(target ? { case_id: target } : { new_case: { pseudonym: f.pseudonym.trim().toUpperCase(), age: f.age ? +f.age : null, sex: f.sex || null } }), scan, consent_confirmed: agreed || !!chosen?.consent })));
  };
  const head = (
    <div className="flex flex-wrap items-center justify-between gap-3 bg-nav px-5 py-4 text-nav-ink">
      <div className="flex items-center gap-3"><ScanLine size={24} aria-hidden /><div><h2 className="text-lg font-semibold">MRI machine</h2><p className="num text-[13px] text-nav-dim">{sim.machine}</p></div></div>
      <div className="flex flex-wrap items-center gap-2 text-[13px]"><span className="inline-flex items-center gap-1.5"><Cable size={15} aria-hidden />Connected to NEO over DICOM</span><span className="rounded bg-warn-soft px-2 py-0.5 font-semibold text-warn">Simulated</span></div>
    </div>);
  const step = (done: boolean, busy: boolean, text: React.ReactNode) => <li className={clsx("flex items-center gap-2", !done && !busy && "text-dim")}>{done ? <Check size={17} className="text-good" aria-hidden /> : busy ? <Loader2 size={17} className="animate-spin text-accent" aria-hidden /> : <span className="size-[17px]" aria-hidden />}{text}</li>;

  if (live) return (
    <section aria-label="Simulated MRI machine" className="overflow-hidden rounded-lg border border-line bg-panel">{head}
      <div className="space-y-5 p-5">
        <p>Patient ID <Link className="num font-semibold hover:underline" href={`/cases/${live.case_id}`}>{live.case}</Link></p>
        <ul className="space-y-3">{SERIES.map((s) => { const x = live.series.find((y) => y.name === s); return <li key={s} className="grid grid-cols-[9rem_minmax(0,1fr)_5.5rem] items-center gap-3 text-sm"><span>{s}</span><progress className="h-2 w-full appearance-none overflow-hidden rounded-full border-0 bg-line [&::-moz-progress-bar]:bg-accent [&::-webkit-progress-bar]:bg-line [&::-webkit-progress-value]:bg-accent" aria-label={`${s} sent`} max={x?.of ?? 1} value={x?.n ?? 0} /><span className="num text-right text-dim">{x ? `${x.n} of ${x.of}` : "waiting"}</span></li>; })}</ul>
        {live.state === "failed" ? <ErrorText>{live.error ?? "The scan could not be sent."}</ErrorText>
          : <ol className="space-y-1.5 text-sm" aria-live="polite">
            {step(live.state !== "starting", live.state === "starting", "Machine connected to NEO")}
            {step(["sent", "started"].includes(live.state), live.state === "sending", live.state === "started" || live.state === "sent" ? `${live.sent} images sent` : "Sending images")}
            {step(live.state === "started", live.state === "sent", live.state === "started" ? "Identifiers removed, scan checked" : "NEO removes identifiers and checks the scan")}
            {step(live.state === "started", false, live.state === "started" ? "The agents started by themselves" : "The agents start")}</ol>}
        {!moving && <div className="flex flex-wrap gap-2">{live.job_id && <LinkButton href={`/jobs/${live.job_id}`}>Watch the agents</LinkButton>}<Button kind="secondary" onClick={() => { setRun(null); setTarget(""); setAgreed(false); }}>Send another scan</Button></div>}
      </div>
    </section>);

  return (
    <section aria-label="Simulated MRI machine" className="overflow-hidden rounded-lg border border-line bg-panel">{head}
      <form className="space-y-5 p-5" onSubmit={send}>
        <Notice>For demonstrations. The machine and the patient are made up and the images are public research scans. The connection is real: the images travel to NEO by the method real MRI machines use.</Notice>
        <Field label="Patient">{(id) => <select id={id} className={input} value={target} onChange={(e) => { setTarget(e.target.value); setAgreed(false); }}><option value="">New case</option>{sim.cases.map((c) => <option key={c.id} value={c.id}>{c.pseudonym}</option>)}</select>}</Field>
        {!target && <div className="grid gap-4 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
          <Field label="Case ID" hint="A made-up code, no names.">{(id, h) => <input id={id} aria-describedby={h} name="pseudonym" required pattern="[A-Za-z0-9][A-Za-z0-9\-]{2,30}" placeholder="MRI-001" className={`${input} num uppercase placeholder:normal-case`} />}</Field>
          <Field label="Age">{(id) => <input id={id} name="age" type="number" min={0} max={120} className={input} />}</Field>
          <Field label="Sex">{(id) => <select id={id} name="sex" className={input}><option value="">Not recorded</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option></select>}</Field></div>}
        <Field label="Scan">{(id) => <select id={id} className={input} value={scan} onChange={(e) => setScan(e.target.value)}>{sim.scans.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}</select>}</Field>
        {chosen?.consent ? <p className="text-sm text-dim">Consent for AI-assisted analysis is recorded for this case.</p>
          : <label className="flex gap-2 text-sm"><input type="checkbox" required checked={agreed} onChange={(e) => setAgreed(e.target.checked)} className="mt-1 size-4 shrink-0 accent-[var(--accent)]" />The patient has agreed to AI-assisted analysis.</label>}
        <ErrorText>{act.error}</ErrorText>
        <Button type="submit" busy={act.busy}>Send to NEO</Button>
      </form>
    </section>);
}
