"use client";
import { Cites, PassageItem } from "@/components/evidence";
import { Provenance } from "@/components/provenance";
import { Badge, ErrorText, Empty, Loading, Notice, Panel } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Claim, Passage, Support, Treatment } from "@/lib/types";

function Claims({ title, items, map, empty }: { title: string; items: Claim[]; map: Record<string, Passage>; empty: string }) {
  return <div><h4 className="text-sm font-semibold">{title}</h4>{items.length ? <ul className="mt-1 space-y-1.5 text-sm">{items.map((c, i) => <li key={i}>{c.text} <Cites ids={c.citations} map={map} /></li>)}</ul> : <p className="mt-1 text-sm text-dim">{empty}</p>}</div>;
}

export function GuidelineItem({ t }: { t: Treatment }) {
  return (
    <li className="space-y-1.5 py-3 first:pt-0">
      <div className="flex flex-wrap items-start justify-between gap-2"><p className="max-w-[75ch] text-sm font-medium">{t.text}</p>{t.status !== "pending" && <Badge tone={t.status === "approved" ? "good" : "bad"}>{t.status === "approved" ? "In the report" : "Taken out"}</Badge>}</div>
      {t.why && <p className="text-sm text-dim">{t.why}</p>}
      <Cites ids={t.sources.map((s) => s.chunk_id)} map={Object.fromEntries(t.sources.map((s) => [s.chunk_id, s]))} />
      {t.reason && <p className="text-sm">Reason: {t.reason}</p>}
    </li>
  );
}

export function SupportPanel({ jobId, stamp }: { jobId: string; stamp: string }) {
  const { data: d, error, loading } = useApi<Support>(`/jobs/${jobId}/support?t=${encodeURIComponent(stamp)}`);
  if (loading) return <Loading />;
  if (!d) return <ErrorText>{error?.message}</ErrorText>;
  if (!d.differential && !d.evidence.length) return <Empty>Guidelines and other possible causes appear once the outline is ready.</Empty>;
  const c = d.diagnosis_steps;
  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
      <div className="space-y-5">
        <Panel title="Other possible causes" action={<Provenance kind="rules" />}>
          <p className="mb-3 text-sm text-dim">Listed in a fixed order, not by likelihood. The software does not rank causes or state how probable they are.</p>
          <div className="divide-y divide-line">{d.differential?.map((x) => (
            <details key={x.name} className="group py-2.5" open={x === d.differential![0]}><summary className="min-h-8 font-semibold">{x.name} <span className="ml-1 text-[13px] font-normal text-dim">{x.supporting.length} for, {x.conflicting.length} against, {x.needed.length} needed</span></summary>
              <div className="mt-2 grid gap-4 md:grid-cols-3"><Claims title="Findings that fit" items={x.supporting} map={d.citations} empty="None recorded." /><Claims title="Findings against" items={x.conflicting} map={d.citations} empty="None recorded." /><Claims title="Still needed" items={x.needed} map={d.citations} empty="Nothing listed." /></div></details>))}</div>
        </Panel>
        <Panel title="Guideline items to consider" action={<Provenance kind="retrieved" />}>
          <Notice tone="warn" className="mb-3">These summarise published guidance for the treating doctor. They are not prescriptions. Open the source before acting.</Notice>
          {d.treatment.length ? <ul className="divide-y divide-line">{d.treatment.map((t) => <GuidelineItem key={t.id} t={t} />)}</ul> : <Empty>No guideline item matched this case.</Empty>}
        </Panel>
      </div>
      <div className="space-y-5">
        {c && <Panel title="Steps to a diagnosis" action={<Provenance kind="rules" />}>
          <p className="text-sm text-dim">{c.note}</p>
          <ul className="mt-3 divide-y divide-line">{c.items.map((i) => <li key={i.label} className="space-y-1 py-2 text-sm"><div className="flex items-start justify-between gap-2"><span className="font-medium">{i.label}</span><Badge tone={i.state === "done" ? "good" : "wait"}>{i.state === "done" ? "Done" : "Open"}</Badge></div><div className="text-[13px] text-dim">{i.detail} <Cites ids={i.citations} map={d.citations} /></div></li>)}</ul></Panel>}
        {d.safety && <Panel title="Safety check" action={<Badge tone={d.safety.passed ? "good" : "bad"}>{d.safety.passed ? "Passed" : "Problem found"}</Badge>}><p className="text-sm text-dim">{d.safety.checked_claims} statements checked against stored records and sources.</p>{d.safety.issues.length > 0 && <ul className="mt-2 space-y-1.5 text-sm">{d.safety.issues.map((i, n) => <li key={n}><Badge tone={i.severity === "block" ? "bad" : "warn"}>{i.severity === "block" ? "Blocks report" : "Note"}</Badge> {i.text}</li>)}</ul>}</Panel>}
        <Panel title="Evidence found" action={<Provenance kind="retrieved" />}>{d.evidence.length ? <div className="space-y-3">{d.evidence.map((e) => <details key={e.query}><summary className="text-sm font-medium">{e.query} <span className="num text-dim">{e.passages.length}</span></summary><div className="mt-2 space-y-3 border-l border-line pl-3">{e.passages.map((p) => <PassageItem key={p.chunk_id} p={p} />)}</div></details>)}</div> : <Empty>No passage was relevant enough.</Empty>}</Panel>
      </div>
    </div>
  );
}
