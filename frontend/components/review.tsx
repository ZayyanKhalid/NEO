"use client";
import clsx from "clsx";
import { Eye, EyeOff, RotateCcw, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Cites } from "@/components/evidence";
import { FeedbackFields } from "@/components/feedback";
import { LesionFacts } from "@/components/findings";
import { Provenance } from "@/components/provenance";
import { current, SignList } from "@/components/signs";
import { Badge, Button, ErrorText, Field, input, Loading, Notice, Status } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { Feedback, Flag, Job, Lesion, ReportFull, SignAnswer, StudyFull, Support, Treatment } from "@/lib/types";

const box = "rounded-lg border border-line bg-panel p-3";

/** Everything the doctor should know but that did not stop the analysis. */
export function Flags({ job, study, issues }: { job: Job; study: StudyFull; issues: Flag[] }) {
  const rows: [string, string][] = [
    ...issues.filter((i) => i.severity === "urgent").map((i): [string, string] => ["urgent", i.text]),
    ...(job.result?.overrides ?? []).map((o): [string, string] => ["warn", `${o.title}${o.steps.length ? ` (${o.steps.join(", ")})` : ""}. Someone chose to go on: ${o.reason}`]),
    ...issues.filter((i) => i.severity === "warn" || i.severity === "block").map((i): [string, string] => ["warn", i.text]),
    ...study.quality.missing.map((m): [string, string] => ["warn", `${m.sequence} is missing: ${m.effect}.`]),
    ...study.quality.issues.map((i): [string, string] => ["info", i.text]), ...issues.filter((i) => i.severity === "info").map((i): [string, string] => ["info", i.text]),
  ];
  if (!rows.length) return <section className={box} aria-label="Flags"><h2 className="font-semibold">Flags</h2><p className="mt-1 text-sm text-dim">Nothing to flag.</p></section>;
  return (
    <section className={box} aria-label="Flags"><h2 className="font-semibold">Flags <span className="num text-sm font-normal text-dim">{rows.length}</span></h2>
      <ul className="mt-2 space-y-1.5 text-[13px]">{rows.map(([k, t]) => <li key={t} className="flex items-start gap-2"><Badge tone={k === "urgent" ? "bad" : k === "warn" ? "warn" : "info"}>{k === "urgent" ? "Urgent" : k === "warn" ? "Check" : "Note"}</Badge><span className="min-w-0">{t}</span></li>)}</ul></section>
  );
}

function Item({ t, onDone }: { t: Treatment; onDone: () => void }) {
  const [why, setWhy] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const send = (status: string, reason: string | null) => run(async () => { await api(`/treatment/${t.id}`, "POST", { status, reason }); setWhy(null); onDone(); });
  const out = t.status === "rejected";
  return (
    <li className="space-y-1 py-2 text-[13px]">
      <div className={clsx(out && "text-dim line-through")}>{t.text} <Cites ids={t.sources.map((s) => s.chunk_id)} map={Object.fromEntries(t.sources.map((s) => [s.chunk_id, s]))} /></div>
      {t.why && !out && <p className="text-dim">{t.why}</p>}
      {out ? <button type="button" disabled={busy} className="inline-flex min-h-8 items-center gap-1 font-medium text-accent" onClick={() => send("approved", null)}><RotateCcw size={13} aria-hidden />Put back</button>
        : why === null ? <button type="button" className="min-h-8 font-medium text-accent" onClick={() => setWhy("")}>Take out</button>
          : <div className="flex gap-2"><input autoFocus aria-label="Reason for taking this item out" placeholder="Reason" className={input} value={why} onChange={(e) => setWhy(e.target.value)} /><Button small kind="danger" busy={busy} disabled={!why.trim()} onClick={() => send("rejected", why)}>Take out</Button></div>}
      <ErrorText>{error}</ErrorText>
    </li>
  );
}

type Change = { remove: boolean; reason: string };

/** The one screen where the doctor approves, corrects or rejects. Nothing is final before this. */
export function FinalReview({ job, study, unsaved, selected, onSelect, hidden, onHide, onShowSign, onDone }: {
  job: Job; study: StudyFull; unsaved: boolean; selected: number | null; onSelect: (l: Lesion) => void; hidden: Set<number>; onHide: (n: number) => void; onShowSign: (a: SignAnswer) => void; onDone: () => void;
}) {
  const stamp = encodeURIComponent(job.updated_at);
  const { data: r, error: err } = useApi<ReportFull>(`/reports/${job.report_id}?t=${stamp}`);
  const { data: sup, reload } = useApi<Support>(`/jobs/${job.id}/support?t=${stamp}`);
  if (err) return <ErrorText>{err.message}</ErrorText>;
  if (!r || !sup) return <Loading label="Opening the draft report" />;
  return <Screen key={`${r.id}-${r.version}-${stamp}`} {...{ job, study, unsaved, selected, onSelect, hidden, onHide, onShowSign, onDone, r, sup }} reloadSupport={reload} />;
}

function Screen({ job, study, unsaved, selected, onSelect, hidden, onHide, onShowSign, onDone, r, sup, reloadSupport }: Parameters<typeof FinalReview>[0] & { r: ReportFull; sup: Support; reloadSupport: () => void }) {
  const c = r.content, change = c.comparison;
  const [impression, setImpression] = useState(c.impression);
  const [comments, setComments] = useState(c.clinician_comments);
  const [areas, setAreas] = useState<Record<string, Change>>({});
  const [mine, setMine] = useState<Record<string, boolean | null>>({}); // null puts the AI's answer back
  const [sure, setSure] = useState(false);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [next, setNext] = useState("");
  const [rejecting, setRejecting] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const out = (l: Lesion) => areas[l.id]?.remove ?? l.review === "rejected";
  const edits = study.lesions.filter((l) => areas[l.id] && areas[l.id].remove !== (l.review === "rejected"));
  const corrections = edits.length + Object.keys(mine).length;
  const wordy = impression !== c.impression || comments !== c.clinician_comments;
  const blocked = edits.some((l) => areas[l.id].remove && !areas[l.id].reason.trim());
  const save = async () => (wordy ? (await api<ReportFull>(`/reports/${r.id}`, "PUT", { base_version: r.version, impression, clinician_comments: comments })).version : r.version);
  const correct = () => run(async () => {
    await save();
    await api(`/jobs/${job.id}/correct`, "POST", { areas: edits.map((l) => ({ id: l.id, ...areas[l.id] })), findings: Object.fromEntries(Object.entries(mine).filter(([, v]) => v !== null)), reset: Object.keys(mine).filter((k) => mine[k] === null) });
    onDone();
  });
  const decide = (decision: "approve" | "reject") => run(async () => {
    const version = decision === "approve" ? await save() : r.version;
    await api(`/reports/${r.id}/decision`, "POST", { decision, version, comment: decision === "reject" ? rejecting : "", followup_date: next || null, feedback });
    onDone();
  });
  const doctor = Object.fromEntries((c.findings.imaging_signs ?? []).filter((x) => x.clinician !== null).map((x) => [x.key, x.clinician]));
  const rate = job.result?.detection?.available ? <FeedbackFields value={feedback} onChange={setFeedback} /> : null;
  const answer = (k: string) => (k in mine ? mine[k] : doctor[k] ?? null);
  return (
    <div className="space-y-3">
      <Notice tone="warn" title={c.disclaimer}>{c.provenance}. {c.origin}</Notice>
      <Flags job={job} study={study} issues={c.safety} />
      <section className={box} aria-label="Draft report">
        <div className="flex items-center justify-between gap-2"><h2 className="font-semibold">Draft report</h2><span className="num text-[13px] text-dim">{r.number}, version {r.version}</span></div>
        <div className="mt-2 space-y-3">
          <Field label="Impression">{(i) => <textarea id={i} rows={7} maxLength={4000} className={`${input} py-2`} value={impression} onChange={(e) => setImpression(e.target.value)} />}</Field>
          <p className="text-[13px] text-dim">{c.wording?.used ? `Worded by a language model (${c.wording.model}) from the measured facts, then checked.` : "Fixed wording filled in from the measurements."}</p>
          {change && <div className="rounded-md bg-sunk p-2.5 text-sm"><h3 className="font-semibold">Change since {change.earlier_date}</h3><p className="num mt-0.5 text-lg font-semibold">{change.change_pct == null ? "Not calculated" : `${change.change_pct > 0 ? "+" : ""}${change.change_pct.toFixed(0)}%`}</p><p>{change.baseline_total_ml.toFixed(2)} mL to {change.current_total_ml.toFixed(2)} mL</p><p className="mt-1 text-[13px] text-dim">{change.aligned ? "" : "The scans could not be lined up, so compare them side by side. "}{change.note}</p></div>}
          <Field label="Your comments (optional)">{(i) => <textarea id={i} rows={2} maxLength={4000} className={`${input} py-2`} value={comments} onChange={(e) => setComments(e.target.value)} />}</Field>
          {!!sup.differential?.length && <details><summary className="min-h-8 text-sm font-semibold">Other possible causes <span className="num font-normal text-dim">{sup.differential.length}</span></summary><p className="text-[13px] text-dim">In a fixed order, not by likelihood.</p>
            <ul className="mt-1 divide-y divide-line">{sup.differential.map((d) => <li key={d.name} className="py-2 text-[13px]"><p className="font-medium">{d.name}</p>{([["For", d.supporting], ["Against", d.conflicting], ["Would help", d.needed]] as const).filter(([, x]) => x.length).map(([t, x]) => <div key={t}><span className="text-dim">{t}: </span>{x.map((y, i) => <span key={i}>{y.text} <Cites ids={y.citations} map={sup.citations} /> </span>)}</div>)}</li>)}</ul></details>}
          {!!sup.treatment.length && <details><summary className="min-h-8 text-sm font-semibold">Guideline items <span className="num font-normal text-dim">{sup.treatment.filter((t) => t.status !== "rejected").length} in the report</span></summary><p className="text-[13px] text-dim">Published guidance, not a prescription. Take out what does not apply.</p>
            <ul className="mt-1 divide-y divide-line">{sup.treatment.map((t) => <Item key={t.id} t={t} onDone={reloadSupport} />)}</ul></details>}
          <details><summary className="min-h-8 text-sm font-semibold">Limits and sources</summary><ul className="mt-1 list-disc space-y-1 pl-4 text-[13px]">{c.imaging.limitations.map((x) => <li key={x}>{x}</li>)}</ul><ul className="mt-2 space-y-1 text-[13px]">{c.references.map((s) => <li key={s.id}><a className="text-accent underline underline-offset-4" href={s.url} target="_blank" rel="noreferrer">{s.title}</a>, {s.organisation}, {s.year}</li>)}</ul></details>
        </div>
      </section>
      <section className={box} aria-label="Measurements"><div className="flex items-center justify-between gap-2"><h2 className="font-semibold">Measurements</h2>{job.result?.detection?.available && study.segmentation?.source !== "clinician" && <Provenance kind="live" prepared={job.result?.prepared} />}</div>
        {!study.lesions.length && <p className="mt-1 text-sm">No tumour area is outlined. This does not exclude disease. To mark one, choose Paint tumour above the scan.</p>}
        <ul className="mt-2 space-y-2">{study.lesions.map((l) => (
          <li key={l.id} className={clsx("rounded-md border p-2.5", selected === l.label ? "border-accent bg-accent-soft" : "border-line")}>
            <div className="flex items-start justify-between gap-2"><button type="button" aria-pressed={selected === l.label} className="min-h-8 text-left text-sm font-semibold" onClick={() => onSelect(l)}><span className={clsx(out(l) && "line-through")}>Area {l.label}</span><span className="block text-[13px] font-normal text-dim">{l.location}</span></button>
              <button type="button" className="grid size-8 place-items-center rounded text-dim hover:bg-sunk" aria-label={`${hidden.has(l.label) ? "Show" : "Hide"} area ${l.label}`} onClick={() => onHide(l.label)}>{hidden.has(l.label) ? <EyeOff size={16} /> : <Eye size={16} />}</button></div>
            {!out(l) && <LesionFacts l={l} />}
            {out(l) ? <div className="mt-1.5 flex items-center gap-2">{l.review === "rejected" && !areas[l.id] ? <p className="flex-1 text-[13px] text-dim">Taken out: {l.review_reason}</p> : <input aria-label={`Reason for taking out area ${l.label}`} placeholder="Reason, for example blood vessel" className={input} value={areas[l.id]?.reason ?? ""} onChange={(e) => setAreas({ ...areas, [l.id]: { remove: true, reason: e.target.value } })} />}
              <button type="button" className="inline-flex min-h-8 shrink-0 items-center gap-1 text-[13px] font-medium text-accent" onClick={() => setAreas({ ...areas, [l.id]: { remove: false, reason: "" } })}><RotateCcw size={13} aria-hidden />Put back</button></div>
              : <button type="button" className="mt-1 inline-flex min-h-8 items-center gap-1 text-[13px] font-medium text-accent" onClick={() => setAreas({ ...areas, [l.id]: { remove: true, reason: "" } })}><X size={13} aria-hidden />Not a tumour, take out</button>}
          </li>))}</ul>
        {job.result?.signs && <div className="mt-3"><SignList job={job} lesions={study.lesions} rejected={(id) => out(study.lesions.find((l) => l.id === id)!)} onShow={onShowSign} doctor={answer}
          onChange={(k, v) => { const ai = current(job.result?.signs?.answers[k], study.lesions, () => false)?.state; setMine((m) => { const x = { ...m }; if (v === null) { delete x[k]; if (k in doctor) x[k] = null; } else if (doctor[k] === v || (!(k in doctor) && ((ai === "seen" && v) || (ai === "not_seen" && !v)))) delete x[k]; else x[k] = v; return x; }); }} /></div>}
      </section>
      <section className={`${box} sticky bottom-0 border-accent shadow-lg`} aria-label="Your decision"><h2 className="font-semibold">Your decision</h2>
        {unsaved ? <p className="mt-1 text-sm">Save or discard your changes to the outline first.</p>
          : corrections > 0 ? <><p className="mt-1 text-sm">You made {corrections} correction{corrections > 1 ? "s" : ""}. The measurements, 3D view and draft are updated before you approve.</p><Button className="mt-2 w-full" busy={busy} disabled={blocked} onClick={correct}>{blocked ? "Give a reason for each area you take out" : "Update the draft"}</Button></>
          : rejecting !== null ? <div className="mt-2 space-y-2"><input autoFocus aria-label="Reason for rejecting the report" placeholder="Reason" className={input} value={rejecting} onChange={(e) => setRejecting(e.target.value)} />{rate}<div className="flex gap-2"><Button kind="danger" busy={busy} disabled={!rejecting.trim()} onClick={() => decide("reject")}>Reject the report</Button><Button kind="quiet" onClick={() => setRejecting(null)}>Cancel</Button></div></div>
          : <div className="mt-2 space-y-2.5">
            <label className="flex gap-2 text-sm"><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} className="mt-1 size-4 shrink-0 accent-[var(--accent)]" />I checked the scan, the outline and this report.</label>
            {rate}
            <label className="flex items-center justify-between gap-2 text-sm">Next scan (optional)<input type="date" min={new Date().toLocaleDateString("en-CA")} className={`${input} max-w-44`} value={next} onChange={(e) => setNext(e.target.value)} /></label>
            <div className="flex gap-2"><Button className="flex-1" busy={busy} disabled={!sure || impression.trim().length < 5} onClick={() => decide("approve")}>Approve report</Button><Button kind="danger" onClick={() => setRejecting("")}>Reject</Button></div>
            <p className="text-[13px] text-dim">To correct: paint on the scan, change an answer or edit the text above.</p></div>}
        <div className="mt-2 empty:hidden"><ErrorText>{error}</ErrorText></div>
      </section>
    </div>
  );
}

/** What stays visible on the scan page before and after the review. */
export function Marked({ job, study, selected, onSelect, hidden, onHide, onShowSign }: Omit<Parameters<typeof FinalReview>[0], "unsaved" | "onDone" | "job"> & { job?: Job }) {
  return (
    <section className={box}><h2 className="mb-2 font-semibold">Findings</h2>
      {job && ["queued", "running"].includes(job.status) && <Loading label="NEO is working on this scan" />}
      {!study.segmentation ? <p className="text-sm text-dim">Nothing is outlined yet.</p> : !study.lesions.length && <p className="text-sm text-dim">No tumour area is outlined. This does not exclude disease.</p>}
      <ul className="space-y-2">{study.lesions.map((l) => <li key={l.id} className={clsx("rounded-md border p-2.5", selected === l.label ? "border-accent bg-accent-soft" : "border-line")}>
        <div className="flex items-start justify-between gap-2"><button type="button" aria-pressed={selected === l.label} className="min-h-8 text-left text-sm font-semibold" onClick={() => onSelect(l)}>Area {l.label}<span className="block text-[13px] font-normal text-dim">{l.location}</span></button>
          <div className="flex items-center gap-1"><Status value={l.review} /><button type="button" className="grid size-8 place-items-center rounded text-dim hover:bg-sunk" aria-label={`${hidden.has(l.label) ? "Show" : "Hide"} area ${l.label}`} onClick={() => onHide(l.label)}>{hidden.has(l.label) ? <EyeOff size={16} /> : <Eye size={16} />}</button></div></div>
        <LesionFacts l={l} />{l.review_reason && <p className="mt-1.5 text-[13px]">Reason: {l.review_reason}</p>}</li>)}</ul>
      {job?.result?.signs && <div className="mt-3"><SignList job={job} lesions={study.lesions} rejected={(id) => study.lesions.find((l) => l.id === id)?.review === "rejected"} onShow={onShowSign} doctor={(k) => job.result?.doctor_findings?.[k] ?? null} /></div>}
      {job && job.status !== "queued" && job.status !== "running" && <p className="mt-3 text-sm"><Link className="font-medium text-accent underline underline-offset-4" href={job.gate || !job.report_id ? `/jobs/${job.id}` : `/reports/${job.report_id}`}>{job.gate ? job.gate_title : job.report_id ? "Open the report" : "See the analysis"}</Link></p>}
    </section>
  );
}
