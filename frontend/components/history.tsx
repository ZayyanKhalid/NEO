"use client";
import { useState } from "react";
import { Button, ErrorText, Field, input, Notice, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { History } from "@/lib/types";

const GROUPS: [string, [string, string][]][] = [
  ["Symptoms", [["seizures", "Seizures"], ["raised_pressure", "Headache with vomiting, or other signs of raised pressure"], ["focal_deficit", "Focal neurological deficit"], ["cognitive_change", "Change in thinking or behavior"], ["altered_consciousness", "Altered consciousness"], ["rapid_worsening", "Rapid worsening"]]],
  ["Other possible causes", [["prior_cancer", "Previous cancer elsewhere in the body"], ["fever_infection", "Fever or recent infection"], ["immunosuppression", "Weakened immune system"]]],
  ["Treatment so far", [["prior_surgery", "Previous brain surgery"], ["prior_radiotherapy", "Previous radiotherapy to the brain"], ["recent_radiotherapy", "Radiotherapy ended within the last 3 months"], ["prior_chemotherapy", "Previous chemotherapy"], ["steroids_now", "Taking steroids now"], ["diabetes", "Diabetes"]]],
];
type Pick = [string, string, string[]];
const TISSUE: Pick[] = [["tissue", "Tissue result", ["unknown", "not done", "glioblastoma", "astrocytoma", "oligodendroglioma", "glioma, type not settled", "other tumor", "not a tumor"]], ["idh", "IDH", ["unknown", "mutant", "wild-type"]], ["codel_1p19q", "1p/19q codeletion", ["unknown", "yes", "no"]], ["mgmt", "MGMT promoter", ["unknown", "methylated", "unmethylated"]], ["cdkn2ab", "CDKN2A/B", ["unknown", "deleted", "not deleted"]]];
const TESTS: Pick[] = [["liver", "Liver function", ["unknown", "normal", "impaired"]], ["kidney", "Kidney function", ["unknown", "normal", "impaired"]], ["blood_count", "Blood count", ["unknown", "normal", "abnormal"]]];

export function HistoryForm({ caseId, initial, onSaved }: { caseId: string; initial: History; onSaved: () => void }) {
  const [h, setH] = useState<History>(initial);
  const [ok, setOk] = useState(false);
  const { busy, error, run } = useAction();
  const set = (k: string, v: History[string]) => { setH({ ...h, [k]: v }); setOk(false); };
  const save = (e: React.FormEvent) => { e.preventDefault(); run(async () => { await api(`/cases/${caseId}/history`, "PUT", Object.fromEntries(Object.entries(h).filter(([, v]) => v !== null && v !== "" && v !== undefined))); setOk(true); onSaved(); }); };
  const picks = (list: Pick[]) => list.map(([k, l, o]) => <Field key={k} label={l}>{(id) => <select id={id} className={input} value={(h[k] as string) ?? "unknown"} onChange={(e) => set(k, e.target.value)}>{o.map((x) => <option key={x} value={x}>{x[0].toUpperCase() + x.slice(1)}</option>)}</select>}</Field>);
  return (
    <form onSubmit={save} className="space-y-5">
      <div className="grid items-start gap-5 lg:grid-cols-2">
        {GROUPS.map(([t, items]) => <Panel key={t} title={t}><div className="divide-y divide-line">{items.map(([k, label]) => (
          <fieldset key={k} className="flex flex-wrap items-center justify-between gap-2 py-1.5"><legend className="float-left text-sm">{label}</legend>
            <div className="ml-auto flex gap-3 text-sm">{([["Yes", true], ["No", false], ["Unknown", null]] as const).map(([l, v]) => <label key={l} className="inline-flex min-h-8 items-center gap-1.5"><input type="radio" name={k} checked={(h[k] ?? null) === v} onChange={() => set(k, v)} className="accent-[var(--accent)]" />{l}</label>)}</div></fieldset>))}</div></Panel>)}
        <Panel title="Tissue and molecular tests"><div className="grid gap-3 sm:grid-cols-2">{picks(TISSUE)}</div></Panel>
        <Panel title="Other details"><div className="grid gap-3 sm:grid-cols-2">
          {picks(TESTS)}
          <Field label="Karnofsky score" hint="0 to 100, in steps of 10">{(id, d) => <input id={id} aria-describedby={d} type="number" step={10} min={0} max={100} className={input} value={(h.kps as number) ?? ""} onChange={(e) => set("kps", e.target.value ? +e.target.value : null)} />}</Field>
          <Field label="Weight (kg)">{(id) => <input id={id} type="number" step="0.1" min={0.5} max={400} className={input} value={(h.weight_kg as number) ?? ""} onChange={(e) => set("weight_kg", e.target.value ? +e.target.value : null)} />}</Field>
          <Field label="Allergies">{(id) => <input id={id} maxLength={300} className={input} value={(h.allergies as string) ?? ""} onChange={(e) => set("allergies", e.target.value)} />}</Field>
          <div className="sm:col-span-2"><Field label="Current medicines">{(id) => <input id={id} maxLength={500} className={input} value={(h.medications as string) ?? ""} onChange={(e) => set("medications", e.target.value)} />}</Field></div>
          <div className="sm:col-span-2"><Field label="Notes" hint="Stored encrypted. Do not enter names or contact details.">{(id, d) => <textarea id={id} aria-describedby={d} maxLength={2000} rows={3} className={`${input} py-2`} value={(h.notes as string) ?? ""} onChange={(e) => set("notes", e.target.value)} />}</Field></div></div></Panel>
      </div>
      <ErrorText>{error}</ErrorText>{ok && <Notice tone="good">History saved. Start a new analysis to use it.</Notice>}
      <Button type="submit" busy={busy}>Save history</Button>
    </form>
  );
}
