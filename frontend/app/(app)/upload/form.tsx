"use client";
import clsx from "clsx";
import { FileUp } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useRef, useState } from "react";
import { Machine, type Simulator } from "@/components/machine";
import { Badge, Button, ErrorText, Field, input, LinkButton, Notice, PageHead, Panel, Status, Tabs } from "@/components/ui";
import { api, ApiError, raw } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { CaseFull, CaseRow, Job, Page, Study } from "@/lib/types";

type Up = { id: string; chunk_size: number; files: { size: number; chunks: number }[] };
const size = (n: number) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.ceil(n / 1e3)} KB`);

/** File names can hold patient names, so only the kind of MRI series is sent. */
const seriesHint = (n: string) => (/flair|t2f/i.test(n) ? "FLAIR" : /t1.?(ce|gd|c(?![a-z])|post)|post.?t1/i.test(n) ? "T1 CE" : /swi/i.test(n) ? "SWI" : /adc/i.test(n) ? "ADC" : /dwi/i.test(n) ? "DWI" : /t2/i.test(n) ? "T2" : /t1/i.test(n) ? "T1" : "file");

/** Two ways in: files from this computer, or a scan that a (simulated) MRI machine sends. */
export function UploadPage() {
  const q = useSearchParams(), pre = q.get("case") ?? "";
  const { data: sim } = useApi<Simulator>("/simulator");
  const [from, setFrom] = useState<"files" | "machine">(q.get("from") === "machine" ? "machine" : "files");
  const tabs = sim?.available && <Tabs label="Where the scan comes from" value={from} onChange={setFrom} items={[{ id: "files", label: "Upload files" }, { id: "machine", label: "MRI machine (simulated)" }]} />;
  if (from === "machine" && sim?.available) return <div className="max-w-3xl"><PageHead title="Upload scan" sub="Let the scan come straight from the MRI machine. NEO receives it and starts by itself." />{tabs}<Machine sim={sim} preset={pre} /></div>;
  return <UploadForm pre={pre} tabs={tabs} />;
}

function UploadForm({ pre, tabs }: { pre: string; tabs: React.ReactNode }) {
  const router = useRouter();
  const [caseId, setCaseId] = useState(pre);
  const { data: cases } = useApi<Page<CaseRow>>("/cases?size=100");
  const { data: c, reload } = useApi<CaseFull>(caseId ? `/cases/${caseId}` : null);
  const [files, setFiles] = useState<File[]>([]);
  const [over, setOver] = useState(false);
  const [sent, setSent] = useState(0);
  const [phase, setPhase] = useState<"form" | "sending" | "checking" | "paused">("form");
  const [done, setDone] = useState<Study | null>(null);
  const open = useRef<Up | null>(null);
  const pick = useRef<HTMLInputElement>(null);
  const act = useAction();
  const total = files.reduce((n, f) => n + f.size, 0);
  const choose = (l: FileList | null) => { if (l?.length) { setFiles([...l]); open.current = null; setDone(null); act.setError(null); setPhase("form"); } };

  const send = (form: Record<string, string>) => act.run(async () => {
    setPhase("sending");
    try {
      const up = (open.current ??= await api<Up>("/uploads", "POST", { case_id: caseId, files: files.map((f) => ({ name: seriesHint(f.name), size: f.size })), modality: "MR", sequence: form.sequence ?? "auto", study_date: form.study_date, label: form.label ?? "", consent_confirmed: true }));
      const have = (await api<{ received: number[][] }>(`/uploads/${up.id}`)).received;
      const todo = up.files.flatMap((f, i) => Array.from({ length: f.chunks }, (_, n) => ({ i, n })).filter((x) => !have[i]?.includes(x.n)));
      const len = (x: { i: number; n: number }) => Math.min(up.chunk_size, files[x.i].size - x.n * up.chunk_size);
      let ok = total - todo.reduce((a, x) => a + len(x), 0);
      setSent(ok);
      const worker = async () => {
        for (let x = todo.shift(); x; x = todo.shift()) {
          for (let t = 0; ; t++) {
            try { await raw(`/uploads/${up.id}/${x.i}/${x.n}`, { method: "PUT", body: files[x.i].slice(x.n * up.chunk_size, (x.n + 1) * up.chunk_size), headers: { "Content-Type": "application/octet-stream" } }); break; } catch (e) {
              if (t === 3 || (e instanceof ApiError && e.status >= 400 && e.status < 500)) throw e;
              await new Promise((r) => setTimeout(r, 800 * 2 ** t));
            }
          }
          setSent((ok += len(x)));
        }
      };
      await Promise.all([worker(), worker(), worker()]);
      setPhase("checking");
      setDone(await api<Study>(`/uploads/${up.id}/complete`, "POST"));
      open.current = null;
      setPhase("form");
    } catch (e) {
      const lost = !(e instanceof ApiError) || e.status === 0 || e.status >= 500;
      setPhase(lost && open.current ? "paused" : "form");
      if (!lost) open.current = null;
      throw e;
    }
  });
  const consented = !!c?.consents.clinical_ai?.granted;
  const working = phase === "sending" || phase === "checking";

  if (done) return (
    <div className="max-w-3xl">
      <PageHead title="Scan received" sub={<Link className="num hover:underline" href={`/cases/${done.case_id}`}>{c?.pseudonym}</Link>} />
      <div className="space-y-4">
        <Panel title="Privacy check"><p className="text-sm">{done.privacy.removed_tags.length ? `${done.privacy.removed_tags.length} identifying fields were removed: ${done.privacy.removed_tags.join(", ")}.` : "No identifying fields were found in the file headers."} {done.privacy.private_tags_removed > 0 && `${done.privacy.private_tags_removed} private fields were removed.`} The original file was not kept.</p>
          <p className="mt-2 flex flex-wrap items-center gap-2 text-sm">Text burned into the image: {done.privacy.burned_in === "clear" ? <Badge tone="good">None found</Badge> : <Badge tone="warn">{done.privacy.burned_in === "declared" ? "The file says there is some" : "Possible, needs a check"}</Badge>}</p><p className="mt-2 text-sm text-dim">Faces can still be recognised from a head scan. This prototype does not remove facial features.</p></Panel>
        <Panel title="Scan quality" action={<Status value={done.quality.rating} />}>{done.quality.issues.length ? <ul className="list-disc space-y-1 pl-4 text-sm">{done.quality.issues.map((i) => <li key={i.code}>{i.text}</li>)}</ul> : <p className="text-sm">No quality problem was found.</p>}
          {done.quality.missing.length > 0 && <details className="mt-3 text-sm"><summary className="font-medium">Missing series ({done.quality.missing.length})</summary><ul className="mt-1 space-y-1">{done.quality.missing.map((m) => <li key={m.sequence}><strong>{m.sequence}:</strong> {m.effect}</li>)}</ul></details>}</Panel>
        <ErrorText>{act.error}</ErrorText>
        <div className="flex flex-wrap gap-2"><Button busy={act.busy} onClick={() => act.run(async () => { const j = await api<Job>("/jobs", "POST", { study_id: done.id, second_opinion: true }); router.push(`/jobs/${j.id}`); })}>Start analysis</Button><LinkButton kind="secondary" href={`/studies/${done.id}`}>View scan</LinkButton><Button kind="quiet" onClick={() => { setDone(null); setFiles([]); }}>Upload another</Button></div>
      </div>
    </div>
  );
  return (
    <div className="max-w-3xl">
      <PageHead title="Upload scan" sub="For the best result, upload a full MRI: DICOM files, a ZIP of them, or NIfTI, with T1, T1 after contrast, T2 and FLAIR. A single PNG or JPEG picture also works, but its AI is experimental: it often marks healthy pictures and cannot give a size." />
      {tabs}
      <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); send(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>); }}>
        <Field label="Case">{(id) => <select id={id} required disabled={working || phase === "paused"} className={input} value={caseId} onChange={(e) => setCaseId(e.target.value)}><option value="">Choose a case</option>{cases?.items.map((x) => <option key={x.id} value={x.id}>{x.pseudonym}</option>)}{pre && !cases?.items.some((x) => x.id === pre) && c && <option value={pre}>{c.pseudonym}</option>}</select>}</Field>
        {c && !consented && <Notice tone="warn" title="Consent is needed"><p>Has the patient or their representative agreed to AI-assisted analysis?</p><Button small className="mt-2" busy={act.busy} onClick={() => act.run(async () => { await api(`/cases/${caseId}/consents`, "POST", { scope: "clinical_ai", granted: true, note: "Recorded at upload" }); reload(); })}>Yes, record consent</Button></Notice>}
        <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); if (!working) choose(e.dataTransfer.files); }}
          className={clsx("rounded-lg border-2 border-dashed p-8 text-center", over ? "border-accent bg-accent-soft" : "border-line bg-panel")}>
          <FileUp className="mx-auto text-dim" aria-hidden /><p className="mt-2">{files.length ? <><strong>{files.length === 1 ? files[0].name : `${files.length} files`}</strong> <span className="num text-dim">{size(total)}</span></> : "Drop files here"}</p>
          <Button kind="secondary" className="mt-3" disabled={working} onClick={() => pick.current?.click()}>{files.length ? "Choose other files" : "Choose files"}</Button>
          <input ref={pick} type="file" multiple aria-label="Scan files" className="sr-only" tabIndex={-1} accept=".dcm,.zip,.nii,.gz,.png,.jpg,.jpeg,application/dicom" onChange={(e) => choose(e.target.files)} />
        </div>
        <fieldset disabled={working || phase === "paused"} className="grid gap-4 sm:grid-cols-2">
          <Field label="Series" hint="Used only when the file does not say.">{(id, h) => <select id={id} aria-describedby={h} name="sequence" className={input}><option value="auto">Read from file</option><option value="T1">T1</option><option value="T1CE">T1 with contrast</option><option value="T2">T2</option><option value="FLAIR">FLAIR</option><option value="DWI">DWI</option><option value="ADC">ADC</option><option value="SWI">SWI</option></select>}</Field>
          <Field label="Scan date">{(id) => <input id={id} name="study_date" type="date" required max={new Date().toLocaleDateString("en-CA")} className={input} />}</Field>
          <Field label="Label" hint="For example: before treatment. No names.">{(id, h) => <input id={id} aria-describedby={h} name="label" maxLength={120} className={input} />}</Field>
        </fieldset>
        {(working || phase === "paused") && <div role="status" className="space-y-1.5"><div className="flex justify-between text-sm"><span>{phase === "sending" ? "Uploading" : phase === "checking" ? "Removing identifiers and checking quality" : "Upload paused. Parts already sent are kept."}</span><span className="num">{size(sent)} of {size(total)}</span></div><progress className="h-2 w-full accent-[var(--accent)]" max={total} value={sent} aria-label="Upload progress" /></div>}
        <ErrorText>{act.error}</ErrorText>
        <Button type="submit" busy={working || act.busy} disabled={!files.length || !consented}>{phase === "paused" ? "Resume upload" : "Upload and check"}</Button>
      </form>
    </div>
  );
}
