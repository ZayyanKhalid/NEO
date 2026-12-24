"use client";
import { useRef, useState } from "react";
import type { Cam } from "@/components/brain3d";
import { TrendLine } from "@/components/charts";
import { Brain3D, useParts } from "@/components/lazy3d";
import { Provenance } from "@/components/provenance";
import { Badge, Button, Empty, ErrorText, input, Loading, Notice, Panel, Status, Table, when } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { actionLabel } from "@/lib/labels";
import type { CaseFull, Comparison, Timeline } from "@/lib/types";

function Model({ id, study, cam, title }: { id: string; study: string; cam: React.RefObject<Cam>; title: string }) {
  const { parts, error } = useParts(`/studies/${study}/mesh?format=glb`);
  return parts ? <Brain3D parts={parts} id={id} camRef={cam} title={title} minimal className="h-96" /> : <div className="grid h-96 place-items-center bg-[#060d13] p-4 text-center text-sm text-white/75">{error ?? "Loading"}</div>;
}

export function FollowUp({ c }: { c: CaseFull }) {
  const { data: t, error, loading, reload } = useApi<Timeline>(`/cases/${c.id}/timeline`);
  const ready = [...c.studies].filter((s) => s.segmentation && s.series.some((x) => x.is_primary && x.is_volume)).sort((a, b) => a.study_date.localeCompare(b.study_date));
  const [a, setA] = useState(ready[0]?.id ?? "");
  const [b, setB] = useState(ready[ready.length - 1]?.id ?? "");
  const [shown, setShown] = useState<string | null>(null);
  const cam = useRef<Cam>(null);
  const act = useAction();
  if (loading) return <Loading />;
  if (!t) return <ErrorText>{error?.message}</ErrorText>;
  const cmp = t.comparisons.find((x) => x.id === shown) ?? t.comparisons[0];
  const date = (id: string) => c.studies.find((s) => s.id === id)?.study_date ?? "";
  const go = () => act.run(async () => { const r = await api<Comparison>(`/cases/${c.id}/compare`, "POST", { baseline_study_id: a, current_study_id: b }); setShown(r.id); reload(); });
  const pick = (v: string, f: (v: string) => void, label: string) => <label className="text-sm font-medium">{label}<select className={`${input} mt-1`} value={v} onChange={(e) => f(e.target.value)}>{ready.map((s) => <option key={s.id} value={s.id}>{s.study_date} {s.label}</option>)}</select></label>;
  return (
    <div className="space-y-5">
      <Panel title="Compare two scans">
        {ready.length < 2 ? <Empty>Two analysed 3D scans are needed. Single pictures have no scale, so they cannot be compared. This case has {ready.length}.</Empty> : <div className="flex flex-wrap items-end gap-3">{pick(a, setA, "Earlier scan")}{pick(b, setB, "Later scan")}<Button busy={act.busy} disabled={a === b} onClick={go}>{act.busy ? "Aligning scans" : "Compare"}</Button></div>}
        <div className="mt-2"><ErrorText>{act.error}</ErrorText></div>
      </Panel>
      {cmp && <Panel title={<span>Change from <span className="num">{date(cmp.baseline_study_id)}</span> to <span className="num">{date(cmp.current_study_id)}</span></span>} action={cmp.at && <span className="text-[13px] text-dim">Compared {when(cmp.at)}</span>}>
        <div className="space-y-4">
          <p className="font-medium">{cmp.summary}</p>
          {cmp.concerning && <Notice tone="warn" title="Needs clinical review">{cmp.note}</Notice>}
          {!cmp.approved_inputs && <Notice tone="warn">At least one mask is not approved yet, so these numbers may change.</Notice>}
          <p className="text-sm text-dim">Rigid alignment, brain overlap <span className="num">{cmp.registration.brain_overlap.toFixed(2)}</span>, image similarity <span className="num">{cmp.registration.similarity.toFixed(2)}</span>. {cmp.registration.acceptable ? "" : "Alignment was not good enough to match lesions."}</p>
          {cmp.lesions.length > 0 && <Table label="Lesion changes" head={["Lesion", "Change", "Volume before", "Volume after", "Difference", "Diameter", "Location"]}>{cmp.lesions.map((l, i) => <tr key={i}><td className="num">{l.baseline_label ?? "–"} → {l.current_label ?? "–"}</td><td><Status value={l.status} /></td><td className="num">{l.baseline_ml.toFixed(2)} mL</td><td className="num">{l.current_ml.toFixed(2)} mL</td><td className="num">{l.change_pct == null ? "–" : `${l.change_pct > 0 ? "+" : ""}${l.change_pct.toFixed(0)}%`}</td><td className="num whitespace-nowrap">{l.baseline_mm.toFixed(0)} → {l.current_mm.toFixed(0)} mm</td><td>{l.location}</td></tr>)}</Table>}
          <div className="grid gap-0.5 overflow-hidden rounded-lg bg-line lg:grid-cols-2"><Model id="a" study={cmp.baseline_study_id} cam={cam} title={`Earlier, ${date(cmp.baseline_study_id)}`} /><Model id="b" study={cmp.current_study_id} cam={cam} title={`Later, ${date(cmp.current_study_id)}`} /></div>
          <p className="text-[13px] text-dim">Turning one model turns the other.</p>
        </div></Panel>}
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <Panel title="Total tumour volume (mL)" action={<Provenance kind="human" />}>{t.points.length > 1 ? <TrendLine name="Total tumour volume" unit="mL" data={t.points.map((p) => ({ date: p.date, value: p.total_ml }))} /> : <Empty>A trend needs two approved scans. There {t.points.length === 1 ? "is 1" : "are none"} so far.</Empty>}</Panel>
        <Panel title="Largest diameter (mm)" action={<Provenance kind="human" />}>{t.points.length > 1 ? <TrendLine name="Largest diameter" unit="mm" data={t.points.map((p) => ({ date: p.date, value: Math.max(0, ...p.lesions.map((l) => l.max_diameter_mm)) }))} /> : <Empty>Shown with the volume trend.</Empty>}</Panel>
      </div>
      <Panel title="Approved measurements">{t.points.length ? <Table label="Approved measurements" head={["Scan", "Tumour areas", "Total volume", "Swelling", "Largest diameter"]}>{t.points.map((p) => <tr key={p.study_id}><td className="num">{p.date} {p.label}</td><td className="num">{p.lesions.length}</td><td className="num">{p.total_ml.toFixed(2)} mL</td><td className="num">{p.edema_ml.toFixed(2)} mL</td><td className="num">{Math.max(0, ...p.lesions.map((l) => l.max_diameter_mm)).toFixed(1)} mm</td></tr>)}</Table> : <Empty>Nothing is approved yet.</Empty>}<p className="mt-2 text-sm text-dim">{t.note}</p></Panel>
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <Panel title="Timeline"><ol className="space-y-2 text-sm">{t.events.map((e, i) => <li key={i} className="flex justify-between gap-3"><span>{actionLabel(e.action)} case</span><span className="text-[13px] text-dim">{when(e.at)}</span></li>)}</ol></Panel>
        <Panel title="Follow-up reminders">{c.reminders.length ? <ul className="space-y-2 text-sm">{c.reminders.map((n) => <li key={n.id} className="flex justify-between gap-2"><span>{n.text}</span><Badge tone={n.done ? "good" : "wait"}>{n.done ? "Done" : `Due ${n.due_date}`}</Badge></li>)}</ul> : <Empty>Set a follow-up date when you approve a report.</Empty>}</Panel>
      </div>
    </div>
  );
}
