"use client";
import clsx from "clsx";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { LesionFacts } from "@/components/findings";
import { SignList } from "@/components/signs";
import { Provenance } from "@/components/provenance";
import { SupportPanel } from "@/components/support";
import { PROVENANCE } from "@/lib/labels";
import { Badge, Button, Empty, ErrorText, input, LinkButton, Loading, Notice, PageHead, Panel, Status, Tabs, when } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi, useJob } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Job, StudyFull } from "@/lib/types";

const DOT: Record<string, string> = { succeeded: "bg-good", running: "bg-accent animate-pulse", failed: "bg-bad" };
const STOP: Record<string, string> = {
  privacy_review: "Text may be burned into the image. Open the scan and look for names or numbers.",
  results_conflict: "The two models outline different areas, even after a second look. Open the scan before you decide.",
  model_unsure: "The model is not sure about this scan. Open it before you decide. If you go on, the draft is marked with this flag.",
};

/** The early stops. Everything else waits for the one final review. */
function GateForm({ job, study, onDone }: { job: Job; study?: StudyFull; onDone: () => void }) {
  const { can } = useSession();
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();
  if (job.status !== "awaiting_review" || !job.ask) return null;
  const { kind, steps, can_skip, manual } = job.ask, failed = kind === "step_failed";
  const send = (action: string) => run(async () => { await api(`/jobs/${job.id}/review`, "POST", { action, reason }); onDone(); });
  if (kind === "final_review") return (
    <Notice tone="wait" title="The draft is ready for your review" className="mb-5"><p>The scan, outline, measurements, 3D view and draft report are on one screen.</p>
      {can("review.decide") ? <div className="mt-2"><LinkButton href={`/studies/${job.study_id}`}>Open the final review</LinkButton></div> : <p>A doctor must decide.</p>}</Notice>);
  const why = job.agents.filter((x) => x.status === "failed" && steps.includes(x.title)).slice(-1)[0]?.error;
  return (
    <Notice tone="wait" title={`Stopped early: ${(job.gate_title ?? "needs a decision").replace(/^./, (x) => x.toLowerCase())}`} className="mb-5">
      <ul className="mb-2 list-disc pl-4 text-sm">{failed ? <li>{steps.join(", ")} did not work, even after another try. {why}</li> : kind === "quality_review" ? <>{manual && <li>{job.mode_reason} If you go on, you draw the outline on the final screen.</li>}{study?.quality.issues.map((i) => <li key={i.code}>{i.text}</li>)}{study?.quality.missing.map((m) => <li key={m.sequence}>{m.sequence} is missing: {m.effect}.</li>)}</> : <li>{STOP[kind]}</li>}</ul>
      {!can("review.decide") ? <p>A doctor must decide before the analysis can go on.</p> : <>
        <div className="flex max-w-3xl flex-wrap gap-2"><input aria-label="Reason" placeholder="Reason for your decision" className={`${input} flex-1 basis-60`} value={reason} onChange={(e) => setReason(e.target.value)} />
          {failed && <Button busy={busy} onClick={() => send("retry")}>Try again</Button>}{(!failed || can_skip) && <Button kind={failed ? "secondary" : "primary"} busy={busy} disabled={!reason.trim()} onClick={() => send("continue")}>{failed ? "Go on without it" : "Go on"}</Button>}
          <Button kind="danger" busy={busy} disabled={!reason.trim()} onClick={() => send("stop")}>Stop</Button><LinkButton kind="secondary" href={`/studies/${job.study_id}`}>Open scan</LinkButton></div>
        <div className="mt-2"><ErrorText>{error}</ErrorText></div></>}
    </Notice>
  );
}

function Workflow({ job }: { job: Job }) {
  const { data } = useApi<{ stages: string[]; agents: { agent: string; title: string; tools: string[]; stage: string | null }[] }>("/agents");
  if (!data) return <Loading />;
  const left = Object.fromEntries((job.result?.plan ?? []).flatMap((p) => p.skipped.map((x) => [x.agent, x.why])));
  return (
    <ol className="divide-y divide-line rounded-lg border border-line bg-panel" aria-label="Workflow steps" aria-live="polite">
      {data.stages.map((stage, n) => (
        <li key={stage} className="grid gap-x-4 gap-y-2 px-4 py-3 md:grid-cols-[11rem_minmax(0,1fr)]"><h3 className="font-semibold"><span className="num mr-2 text-dim">{n + 1}</span>{stage}</h3>
          {stage === "Doctor review" ? <p className="text-sm">{job.gate === "final_review" ? "Waiting for the doctor." : job.status === "completed" && job.report_id ? "Approved by the doctor." : job.status === "stopped" ? "Stopped or rejected by the doctor." : <span className="text-dim">Not reached yet.</span>}</p>
            : <ul className="space-y-2.5">{data.agents.filter((a) => a.stage === stage).map((a) => {
              const all = job.agents.filter((x) => x.agent === a.agent), last = all[all.length - 1];
              return <li key={a.agent} className="text-sm"><p className="flex items-center gap-2"><span aria-hidden className={clsx("size-2.5 shrink-0 rounded-full", last ? DOT[last.status] ?? "bg-dim" : left[a.title] ? "bg-dim" : "border border-line")} /><span className="font-medium">{a.title}</span><span className="text-[13px] text-dim">{last ? { succeeded: "Done", running: "Running", failed: "Failed" }[last.status] ?? last.status : left[a.title] ? "Left out" : "Not started"}{last?.seconds != null && <span className="num">, {last.seconds} s</span>}{all.length > 1 && `, ran ${all.length} times`}</span></p>
                {last ? <p className="pl-[1.125rem]">{last.error ?? last.summary}</p> : left[a.title] && <p className="pl-[1.125rem] text-dim">Reason: {left[a.title]}.</p>}</li>; })}</ul>}
        </li>))}
    </ol>
  );
}

/** Every decision of the coordinator, in order, with its reason. */
function Plan({ job }: { job: Job }) {
  const plan = job.result?.plan;
  if (!plan?.length) return null;
  return (
    <Panel title="What the coordinator decided" action={<Provenance kind="rules" />}>
      <p className="mb-2 text-sm text-dim">After each step it looks at the results and plans again.</p>
      <ol className="divide-y divide-line">{plan.map((p, i) => <li key={p.at + i} className="py-2 text-sm"><p className="flex flex-wrap items-center gap-2"><span className="num text-dim">{i + 1}</span>{p.changed && <Badge tone="warn">Plan changed</Badge>}{p.run.length ? <span className="font-medium">{p.run.join(", ")}</span> : <span className="font-medium">{p.waits ? "Ask the doctor" : "Finish"}</span>}</p><p className="text-[13px] text-dim">{p.why}{p.skipped.map((x) => ` Left out ${x.agent}: ${x.why}.`).join("")}</p></li>)}</ol>
    </Panel>
  );
}

function Results({ job, study }: { job: Job; study?: StudyFull }) {
  const d = job.result?.detection;
  if (!study || !d) return <Empty>Results appear once the models have run.</Empty>;
  const parts = study.artifacts.mesh_glb?.meta.parts?.filter((p) => p.name !== "brain") ?? [];
  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
      <div className="space-y-5">
        <Panel title={`Marked tumour areas (${study.lesions.length})`} action={d.available ? <Provenance kind="live" prepared={job.result?.prepared} /> : undefined}>
          {study.lesions.length ? <div className="grid gap-3 sm:grid-cols-2">{study.lesions.map((l) => <div key={l.id} className="rounded-md border border-line p-3"><div className="flex items-center justify-between"><p className="font-semibold">Area {l.label}</p><Status value={l.review} /></div><p className="text-[13px] text-dim">{l.location}</p><LesionFacts l={l} /></div>)}</div> : <Empty>No tumour area was marked. This does not exclude disease.</Empty>}
          <div className="mt-4"><LinkButton kind="secondary" href={`/studies/${study.id}`}>Open in the workstation</LinkButton></div>
        </Panel>
        {job.result?.signs && <Panel title="Tumour findings"><SignList job={job} lesions={study.lesions} rejected={(id) => study.lesions.find((l) => l.id === id)?.review === "rejected"} doctor={(k) => job.result?.doctor_findings?.[k] ?? null} /></Panel>}
        {job.result?.assessment && <Panel title="Suspected finding" action={<Provenance kind="rules" />}><ul className="list-disc space-y-1 pl-4 text-sm">{job.result.assessment.observations.map((o) => <li key={o}>{o}</li>)}</ul><p className="mt-2 text-sm font-medium">{job.result.assessment.statement}</p></Panel>}
      </div>
      <div className="space-y-5">
        <Panel title="How far to trust this">
          {!d.available ? <Notice tone="warn">{d.reason ?? "No model could run."} A doctor must outline the tumour by hand.</Notice> : <div className="space-y-3 text-sm">
            <Notice tone="warn">{d.picture ? "This network learned from public pictures of gliomas, meningiomas and pituitary tumours. It cannot say which kind it is, or tell a tumour from another lesion." : "These networks learned from gliomas in one public research dataset. They cannot tell a glioma from another kind of lesion."}</Notice>
            <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5">{!d.picture && <><dt>Agreement between the two models, tumour plus swelling{d.second_look && " (second look)"}</dt><dd className="num">{d.agreement_dice == null ? "not run" : `Dice ${d.agreement_dice.toFixed(2)}`}</dd></>}<dt>{d.picture ? "Picture" : "Scan"} resembles training data</dt><dd>{d.ood?.out_of_distribution ? <Badge tone="bad">No, treat as unreliable</Badge> : <Badge tone="good">Yes</Badge>}</dd><dt>Scan quality</dt><dd><Status value={study.quality.rating} /></dd></dl></div>}
        </Panel>
        {d.available && <Panel title="Models used"><ul className="space-y-2 text-sm">{d.models?.map((m) => <li key={m.name}><span className="num">{m.name}</span> {m.version}<p className="text-[13px] text-dim">{m.training_data}</p></li>)}</ul></Panel>}
        {parts.length > 0 && <Panel title="3D surface check"><p className="mb-2 text-sm text-dim">Smoothing changes a surface slightly. Reports use the voxel volume.</p><table className="w-full text-sm"><thead><tr className="text-left text-[13px] text-dim"><th className="font-medium">Surface</th><th className="text-right font-medium">Voxels</th><th className="text-right font-medium">Mesh</th><th className="text-right font-medium">Difference</th></tr></thead><tbody>{parts.map((p) => <tr key={p.name}><td>{p.name.replace("_", " ")}</td><td className="num text-right">{p.voxel_ml.toFixed(2)}</td><td className="num text-right">{p.mesh_ml.toFixed(2)}</td><td className="num text-right">{p.difference_pct}%</td></tr>)}</tbody></table></Panel>}
      </div>
    </div>
  );
}

export default function JobPage() {
  const { id } = useParams<{ id: string }>();
  const { job, error, reload } = useJob(id);
  const { data: study } = useApi<StudyFull>(job ? `/studies/${job.study_id}?t=${encodeURIComponent(job.status + job.gate)}` : null);
  const [tab, setTab] = useState<"flow" | "results" | "support">("flow");
  if (error) return <ErrorText>{error.message}</ErrorText>;
  if (!job) return <Loading />;
  return (
    <>
      <PageHead title={<>Analysis of <Link href={`/cases/${job.case_id}`} className="num hover:underline">{job.case}</Link></>} sub={<span className="flex flex-wrap items-center gap-2"><Status value={job.status} />Started {when(job.created_at)}{study && study.provenance !== "uploaded" && <Badge>{PROVENANCE[study.provenance] ?? study.provenance}</Badge>}</span>}>
        <LinkButton kind="secondary" href={`/studies/${job.study_id}`}>Open scan</LinkButton>{job.report_id && job.gate !== "final_review" && <LinkButton kind="secondary" href={`/reports/${job.report_id}`}>Open report</LinkButton>}
      </PageHead>
      {job.error && <div className="mb-5"><ErrorText>{job.error}</ErrorText></div>}
      <GateForm job={job} study={study} onDone={reload} />
      <Tabs label="Analysis sections" value={tab} onChange={setTab} items={[{ id: "flow", label: "Workflow" }, { id: "results", label: "AI results", count: study?.lesions.length }, { id: "support", label: "Decision support" }]} />
      {tab === "flow" && <><p className="mb-3 text-sm text-dim">{job.result?.prepared ? "Prepared in advance with the same workflow and models." : "Live state from the server."} {job.mode_reason}</p><div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]"><Workflow job={job} /><Plan job={job} /></div></>}
      {tab === "results" && <Results job={job} study={study} />}
      {tab === "support" && <SupportPanel jobId={id} stamp={job.updated_at + job.status} />}
    </>
  );
}
