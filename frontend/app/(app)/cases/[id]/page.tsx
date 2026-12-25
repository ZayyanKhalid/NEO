"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { FollowUp } from "@/components/followup";
import { HistoryForm } from "@/components/history";
import { Badge, Button, Dialog, Empty, ErrorText, Field, input, LinkButton, Loading, Notice, PageHead, Panel, Status, Table, Tabs, when } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { PROVENANCE } from "@/lib/labels";
import { useSession } from "@/lib/session";
import type { CaseFull, Job } from "@/lib/types";

const SCOPES: [string, string, string][] = [["clinical_ai", "AI-assisted analysis", "Needed before any upload or analysis."], ["research", "Research and training the AI", "Kept separate from care. Needed before a corrected scan can be exported for training."], ["patient_portal", "Patient portal", "Needed before a summary is shared with the patient."]];

function PatientAccount({ c, canLink, onChanged }: { c: CaseFull; canLink: boolean; onChanged: () => void }) {
  const [email, setEmail] = useState("");
  const act = useAction();
  const link = () => act.run(async () => { await api(`/cases/${c.id}/patient`, "PUT", { email: email.trim() }); setEmail(""); onChanged(); });
  const unlink = () => act.run(async () => { await api(`/cases/${c.id}/patient`, "DELETE"); onChanged(); });
  return <Panel title="Patient account" className="mt-5">
    {c.portal_account ? <div className="flex flex-wrap items-center justify-between gap-3"><div><p className="font-medium">{c.portal_account.name}</p><p className="text-sm text-dim">{c.portal_account.email}</p><p className="mt-1 text-sm">Check that this is the right person before you release the summary.</p></div>
      {canLink && <Button kind="secondary" busy={act.busy} onClick={unlink}>Unlink account</Button>}</div>
      : canLink ? <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); link(); }}>
        <div className="min-w-64 grow"><Field label="Email of the patient's account" hint="An administrator creates patient accounts. One account opens one case.">{(i, h) => <input id={i} aria-describedby={h} type="email" required className={input} value={email} onChange={(e) => setEmail(e.target.value)} />}</Field></div>
        <Button type="submit" busy={act.busy}>Link account</Button></form> : <p className="text-sm text-dim">No patient account is linked. A doctor can link one.</p>}
    <ErrorText>{act.error}</ErrorText></Panel>;
}

export default function CasePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { can } = useSession();
  const { data: c, error, reload } = useApi<CaseFull>(`/cases/${id}`);
  const [tab, setTab] = useState<"scans" | "history" | "follow" | "consent" | "patient">("scans");
  const [del, setDel] = useState(false);
  const [typed, setTyped] = useState("");
  const act = useAction();
  if (error) return <ErrorText>{error.message}</ErrorText>;
  if (!c) return <Loading />;
  const ai = c.consents.clinical_ai?.granted;
  const start = (study_id: string) => act.run(async () => { const j = await api<Job>("/jobs", "POST", { study_id, second_opinion: true }); router.push(`/jobs/${j.id}`); });
  const consent = (scope: string, granted: boolean) => act.run(async () => { await api(`/cases/${id}/consents`, "POST", { scope, granted, note: "Recorded in the case page" }); reload(); });
  const busyJob = (s: string) => ["queued", "running", "awaiting_review"].includes(s);
  return (
    <>
      <PageHead title={<span className="num">{c.pseudonym}</span>} sub={<span className="flex flex-wrap items-center gap-2">{[c.age != null && `${c.age} years`, c.sex].filter(Boolean).join(", ") || "Age and sex not recorded"}{c.is_demo && <Badge>Fictional patient</Badge>}</span>}><LinkButton href={`/upload?case=${id}`}>Upload scan</LinkButton></PageHead>
      {!ai && <Notice tone="warn" className="mb-4" title="Consent is missing">Record consent for AI-assisted analysis before you upload or analyse a scan. <button type="button" className="font-medium underline" onClick={() => setTab("consent")}>Record consent</button></Notice>}
      <div className="mb-3"><ErrorText>{act.error}</ErrorText></div>
      <Tabs label="Case sections" value={tab} onChange={setTab} items={[{ id: "scans", label: "Scans and reports", count: c.studies.length }, { id: "history", label: "Clinical history" }, { id: "follow", label: "Follow-up" }, { id: "consent", label: "Consent" }, { id: "patient", label: "Patient summary" }]} />
      {tab === "scans" && <div className="space-y-5">
        <Panel title="Scans" pad={false}>{c.studies.length ? <Table label="Scans" head={["Date", "Scan", "Quality", "Tumour areas", "Analysis", ""]}>{c.studies.map((s) => <tr key={s.id}><td className="num whitespace-nowrap">{s.study_date}</td><td><Link href={`/studies/${s.id}`} className="font-medium text-accent underline underline-offset-4">{s.modality} {s.series.map((x) => x.sequence).join(", ")}</Link><p className="text-[13px] text-dim">{s.label} {PROVENANCE[s.provenance]}</p></td><td><Status value={s.quality.rating} /></td><td className="num">{s.segmentation ? `${s.segmentation.lesions}, ${s.segmentation.total_ml.toFixed(2)} mL` : "–"}</td>
          <td>{s.job ? <Link href={`/jobs/${s.job.id}`}><Status value={s.job.status} /></Link> : <span className="text-dim">None</span>}</td><td className="text-right">{(!s.job || !busyJob(s.job.status)) && can("analysis.run") && <Button small kind={s.job ? "secondary" : "primary"} disabled={!ai} busy={act.busy} onClick={() => start(s.id)}>{s.job ? "Analyse again" : "Analyse"}</Button>}</td></tr>)}</Table> : <div className="px-4"><Empty>No scans yet.</Empty></div>}</Panel>
        <Panel title="Reports" pad={false}>{c.reports.length ? <Table label="Reports" head={["Report", "Scan date", "Status", "Version", "Created"]}>{c.reports.map((r) => <tr key={r.id}><td><Link href={`/reports/${r.id}`} className="num font-medium text-accent underline underline-offset-4">{r.number}</Link></td><td className="num">{r.study_date}</td><td><Status value={r.status} /></td><td className="num">{r.version}</td><td>{when(r.created_at)}</td></tr>)}</Table> : <div className="px-4"><Empty>Reports appear after findings are reviewed.</Empty></div>}</Panel>
        {can("report.approve") && <Button kind="danger" onClick={() => { setTyped(""); setDel(true); }}>Delete this case</Button>}
      </div>}
      {tab === "history" && <HistoryForm caseId={id} initial={c.history} onSaved={reload} />}
      {tab === "follow" && <FollowUp c={c} />}
      {tab === "consent" && <Panel><ul className="divide-y divide-line">{SCOPES.map(([k, t, d]) => { const x = c.consents[k]; return <li key={k} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0"><div><p className="font-medium">{t}</p><p className="text-sm text-dim">{d}</p><p className="mt-1 text-[13px]">{x ? `${x.granted ? "Given" : "Withdrawn"} ${when(x.at)}${x.note ? `. ${x.note}` : ""}` : "Not recorded"}</p></div>{x?.granted ? <Button kind="secondary" busy={act.busy} onClick={() => consent(k, false)}>Withdraw</Button> : <Button busy={act.busy} onClick={() => consent(k, true)}>Record consent</Button>}</li>; })}</ul><p className="mt-2 text-sm text-dim">Record consent only after the patient or their representative has agreed. Every change is kept in the audit log.</p></Panel>}
      {tab === "patient" && <Panel title="Plain-language summary">{c.education.length ? c.education.slice(0, 1).map((e) => <div key={e.id} className="space-y-4">
        <Notice tone="warn">A professional translator has not yet checked the Urdu and Roman Urdu wording.</Notice>
        <div className="grid gap-5 lg:grid-cols-3">{([["en", "English"], ["ur", "اردو"], ["roman_ur", "Roman Urdu"]] as const).map(([l, n]) => <div key={l} lang={l === "roman_ur" ? "ur-Latn" : l} dir={l === "ur" ? "rtl" : "ltr"} className={l === "ur" ? "urdu" : ""}><h3 className="mb-1 font-semibold">{n}</h3><ul className="space-y-2 text-sm">{e.texts[l]?.map((t) => <li key={t}>{t}</li>)}</ul></div>)}</div>
        {e.released ? <Badge tone="good">Released to the patient portal</Badge> : can("report.approve") && <Button busy={act.busy} disabled={!c.consents.patient_portal?.granted || !c.portal_linked} onClick={() => act.run(async () => { await api(`/education/${e.id}/release`, "POST"); reload(); })}>Release to patient</Button>}
        {!e.released && !c.consents.patient_portal?.granted && <p className="text-sm text-dim">Record patient portal consent first.</p>}{!c.portal_linked && <p className="text-sm text-dim">Link a patient account below first.</p>}</div>) : <Empty>A summary is drafted after a report is approved.</Empty>}</Panel>}
      {tab === "patient" && <PatientAccount c={c} canLink={can("report.approve")} onChanged={reload} />}
      <Dialog open={del} onClose={() => setDel(false)} title="Delete this case permanently?">
        <div className="space-y-4"><p>This removes every image, result and report for <span className="num">{c.pseudonym}</span>. It cannot be undone. The audit log keeps a record that the case was deleted.</p>
          <Field label={`Type ${c.pseudonym} to confirm`}>{(i) => <input id={i} className={`${input} num`} value={typed} onChange={(e) => setTyped(e.target.value)} />}</Field><ErrorText>{act.error}</ErrorText>
          <Button kind="danger" busy={act.busy} disabled={typed !== c.pseudonym} onClick={() => act.run(async () => { await api(`/cases/${id}?confirm=${encodeURIComponent(typed)}`, "DELETE"); router.push("/cases"); })}>Delete case</Button></div>
      </Dialog>
    </>
  );
}
