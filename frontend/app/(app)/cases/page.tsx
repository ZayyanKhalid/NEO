"use client";
import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Pager } from "@/components/pager";
import { Badge, Button, Dialog, Empty, ErrorText, Field, input, Loading, PageHead, Panel, Status, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { CaseRow, Page } from "@/lib/types";

export default function Cases() {
  const router = useRouter();
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [p, setP] = useState(1);
  const [open, setOpen] = useState(false);
  const { busy, error, run } = useAction();
  const { data: d, error: loadErr, loading } = useApi<Page<CaseRow>>(`/cases?p=${p}&q=${encodeURIComponent(q)}`);
  useEffect(() => { const t = setTimeout(() => { setQ(text); setP(1); }, 250); return () => clearTimeout(t); }, [text]);
  const add = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    run(async () => { const c = await api<CaseRow>("/cases", "POST", { pseudonym: f.pseudonym.toUpperCase(), age: f.age ? +f.age : null, sex: f.sex || null }); router.push(`/cases/${c.id}`); });
  };
  return (
    <>
      <PageHead title="Cases"><input type="search" aria-label="Search by case ID" placeholder="Search case ID" className={clsx(input, "w-52!")} value={text} onChange={(e) => setText(e.target.value)} /><Button onClick={() => setOpen(true)}>New case</Button></PageHead>
      <ErrorText>{loadErr?.message}</ErrorText>
      {loading && !d ? <Loading /> : d && (d.items.length ? <Panel pad={false}><Table label="Cases" head={["Case ID", "Age", "Sex", "Scans", "Last scan", "Latest analysis"]}>{d.items.map((c) => <tr key={c.id}><td><Link className="num font-medium text-accent underline underline-offset-4" href={`/cases/${c.id}`}>{c.pseudonym}</Link> {c.is_demo && <Badge>Fictional</Badge>}</td><td className="num">{c.age ?? "–"}</td><td className="capitalize">{c.sex ?? "–"}</td><td className="num">{c.studies}</td><td className="num whitespace-nowrap">{c.last_study ?? "–"}</td><td>{c.job ? <Link href={`/jobs/${c.job.id}`}><Status value={c.job.status} /></Link> : <span className="text-dim">None</span>}</td></tr>)}</Table><Pager page={d.page} size={d.size} total={d.total} onPage={setP} /></Panel>
        : <Empty>{q ? `No case ID contains “${q}”.` : "No cases yet. Create one to upload a scan."}</Empty>)}
      <Dialog open={open} onClose={() => setOpen(false)} title="New case">
        <form onSubmit={add} className="space-y-4">
          <Field label="Case ID" hint="Use a code from your own register. Do not enter a name, phone number or hospital number.">{(id, h) => <input id={id} aria-describedby={h} name="pseudonym" required pattern="[A-Za-z0-9][A-Za-z0-9\-]{2,30}" placeholder="CNS-0142" className={`${input} num uppercase placeholder:normal-case`} />}</Field>
          <div className="grid grid-cols-2 gap-3"><Field label="Age">{(id) => <input id={id} name="age" type="number" min={0} max={120} className={input} />}</Field><Field label="Sex">{(id) => <select id={id} name="sex" className={input}><option value="">Not recorded</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option></select>}</Field></div>
          <ErrorText>{error}</ErrorText><Button type="submit" busy={busy}>Create case</Button>
        </form>
      </Dialog>
    </>
  );
}
