"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { SourceLine } from "@/components/evidence";
import { FeedbackPanel } from "@/components/feedback";
import { doctorSaid, SIGN_STATE } from "@/components/signs";
import { GuidelineItem } from "@/components/support";
import { Badge, Button, Dialog, Empty, ErrorText, Field, input, LinkButton, Loading, Notice, PageHead, Panel, Status, Table, when } from "@/components/ui";
import { api, download, raw } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { ReportFull, Support } from "@/lib/types";

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const { data: r, error, setData } = useApi<ReportFull>(`/reports/${id}`);
  const { data: sup, error: supErr } = useApi<Support>(r ? `/jobs/${r.job_id}/support?t=${r.status}` : null);
  const [share, setShare] = useState(false);
  const [shared, setShared] = useState<string | null>(null);
  const act = useAction();
  if (error) return <ErrorText>{error.message}</ErrorText>;
  if (!r) return <Loading />;
  const c = r.content, f = c.findings, change = c.comparison;
  const file = `${r.number}-v${r.version}.pdf`;
  const print = () => act.run(async () => {
    const url = URL.createObjectURL(await (await raw(`/reports/${id}/pdf`)).blob());
    const w = Object.assign(document.createElement("iframe"), { src: url, title: "Print" });
    w.style.cssText = "position:fixed;width:0;height:0;border:0";
    w.onload = () => { w.contentWindow?.focus(); w.contentWindow?.print(); };
    document.body.append(w);
    setTimeout(() => { w.remove(); URL.revokeObjectURL(url); }, 120_000);
  });
  return (
    <>
      <PageHead title={<span className="num">{r.number}</span>} sub={<span className="flex flex-wrap items-center gap-2"><Status value={r.status} />Version {r.version}, case <Link href={`/cases/${r.case_id}`} className="num hover:underline">{r.case}</Link></span>}>
        <Button kind="secondary" busy={act.busy} onClick={() => act.run(() => download(`/reports/${id}/pdf`, file))}>Download PDF</Button><Button kind="secondary" onClick={print}>Print</Button>
        {r.status === "approved" && can("report.approve") && <Button kind="secondary" onClick={() => { setShared(null); setShare(true); }}>Share</Button>}<LinkButton kind="secondary" href={`/studies/${r.study_id}`}>Open scan</LinkButton></PageHead>
      {!share && <div className="mb-3"><ErrorText>{act.error}</ErrorText></div>}
      <Notice tone={r.status === "approved" ? "info" : "warn"} className="mb-5" title={r.status === "approved" ? "Approved by a doctor. Prepared with AI assistance; not a confirmed diagnosis." : c.disclaimer}>{c.provenance}. {c.origin}</Notice>
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          <Panel title="Impression and comments"><div className="max-w-[75ch] space-y-3"><p>{c.impression}</p>{c.clinician_comments && <div><h3 className="text-sm font-semibold">Doctor&apos;s comments</h3><p>{c.clinician_comments}</p></div>}</div></Panel>
          <Panel title="Imaging findings" pad={false}>{f.lesions.length && f.picture ? <Table label="Outlined tumour areas" head={["Area", "Where", "Share of the head shown"]}>{f.lesions.map((l) => <tr key={l.id}><td className="num">{l.label}</td><td>{l.location}</td><td className="num">{(l.features.share_pct ?? 0).toFixed(1)}%</td></tr>)}</Table>
            : f.lesions.length ? <Table label="Outlined tumour areas" head={["Area", "Location", "Volume", "Longest diameter"]}>{f.lesions.map((l) => <tr key={l.id}><td className="num">{l.label}</td><td>{l.location}</td><td className="num">{l.volume_ml.toFixed(2)} mL</td><td className="num">{l.max_diameter_mm.toFixed(1)} mm</td></tr>)}</Table> : <div className="px-4"><Empty>No tumour area is outlined.</Empty></div>}
            <p className="px-4 pb-3 text-sm text-dim">{f.picture ? "A single picture has no scale, so no size is given." : <>Swelling <span className="num">{f.edema_ml.toFixed(2)} mL</span>.</>} {f.rejected > 0 && `${f.rejected} taken out by the doctor.`}</p></Panel>
          {!!f.imaging_signs?.length && !f.picture && <Panel title="Tumour findings" pad={false}><Table label="Tumour findings" head={["Finding", "AI answer", "Measurement", "Doctor"]}>{f.imaging_signs.map((x) => <tr key={x.label}><td>{x.label}</td><td>{x.ai ? SIGN_STATE[x.ai][1] : "Not checked"}</td><td className="num">{x.measure ?? ""}</td><td className="font-medium">{doctorSaid(x, r.status === "approved")}</td></tr>)}</Table><p className="px-4 pb-3 text-sm text-dim">The doctor&apos;s answer counts. The AI measures these findings on the outline, using fixed rules.</p></Panel>}
          {change && <Panel title={`Change since ${change.earlier_date}`}><p className="num text-lg font-semibold">{change.change_pct == null ? "Not calculated" : `${change.change_pct > 0 ? "+" : ""}${change.change_pct.toFixed(0)}%`}</p><p className="text-sm">{change.summary}</p><p className="mt-1 text-sm text-dim">{change.note}</p></Panel>}
          <Panel title="Guideline items">{sup?.treatment.length ? <ul className="divide-y divide-line">{sup.treatment.map((t) => <GuidelineItem key={t.id} t={t} />)}</ul> : <Empty>{supErr ? "This report was shared from another hospital. Its guideline items are in the PDF." : "None for this case."}</Empty>}</Panel>
          <Panel title="Limits of this report"><ul className="list-disc space-y-1 pl-4 text-sm">{[...c.imaging.limitations, ...c.missing_information.map((m) => `Missing: ${m}`)].map((x) => <li key={x}>{x}</li>)}</ul></Panel>
          <Panel title="References"><ul className="space-y-2">{c.references.map((s) => <li key={s.id}><SourceLine s={s} /></li>)}</ul></Panel>
        </div>
        <div className="space-y-5">
          {r.status === "draft" && (r.can_decide && can("report.approve") ? <Notice tone="wait" title="Waiting for your review"><p>You decide on the final screen, next to the scan.</p><div className="mt-2"><LinkButton href={`/studies/${r.study_id}`}>Open the final review</LinkButton></div></Notice> : <Notice tone="wait">Waiting for a doctor to approve.</Notice>)}
          {r.approvals.length > 0 && <Panel title="Sign-off">{r.approvals.map((a) => <div key={a.at} className="text-sm"><Badge tone={a.decision === "approved" ? "good" : "bad"}>{a.decision === "approved" ? "Approved" : "Rejected"}</Badge> version {a.version} by {a.by}<p className="text-dim">{when(a.at)}</p>{a.comment && <p>{a.comment}</p>}</div>)}</Panel>}
          {r.can_rate && f.models.length > 0 && (r.feedback || can("report.approve")) && <Panel title="Feedback on the AI"><FeedbackPanel report={r.id} saved={r.feedback} onSaved={(feedback) => setData({ ...r, feedback })} /></Panel>}
          <Panel title="Version history"><ol className="space-y-2 text-sm">{r.versions.map((v) => <li key={v.version}><span className="num font-medium">v{v.version}</span> {v.by}<p className="text-[13px] text-dim">{when(v.at)}{v.note && `. ${v.note}`}</p></li>)}</ol></Panel>
          <Panel title="Clinical details used"><p className="text-sm text-dim">{c.patient.automatic ? "Started automatically when the scan arrived" : `Requested by ${c.patient.clinician}`}</p>{c.patient.history.length ? <ul className="mt-2 list-disc space-y-0.5 pl-4 text-sm">{c.patient.history.map((h) => <li key={h}>{h}</li>)}</ul> : <p className="mt-2 text-sm">No clinical history was recorded.</p>}</Panel>
        </div>
      </div>
      <Dialog open={share} onClose={() => setShare(false)} title="Share this report">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); const email = new FormData(e.currentTarget).get("email"); act.run(async () => setShared((await api<{ shared_with: string }>(`/reports/${id}/share`, "POST", { email })).shared_with)); }}>
          <p className="text-sm">Gives one clinician read access to this report only, not to the scan. They need an account.</p><Field label="Clinician email">{(i) => <input id={i} name="email" type="email" required className={input} />}</Field>
          <ErrorText>{act.error}</ErrorText>{shared && <Notice tone="good">Shared with {shared}.</Notice>}<Button type="submit" busy={act.busy}>Share report</Button></form></Dialog>
    </>
  );
}
