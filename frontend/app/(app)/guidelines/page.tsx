"use client";
import { Search } from "lucide-react";
import { useState } from "react";
import { PassageItem, SourceLine } from "@/components/evidence";
import { Provenance } from "@/components/provenance";
import { Badge, Button, Empty, ErrorText, input, Loading, Notice, PageHead, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { Passage, Source } from "@/lib/types";

type Answer = { results: Passage[]; message?: string; note?: string; synthesis: { accepted: boolean; text?: string; reason?: string } | null };
const TRY = ["When are steroids used for tumour edema?", "Which molecular markers should be tested in glioma?", "What is pseudoprogression after radiotherapy?"];

export default function Guidelines() {
  const { data: docs, error } = useApi<(Source & { license: string; region: string; passages: number })[]>("/guidelines");
  const [q, setQ] = useState("");
  const [a, setA] = useState<{ q: string; r: Answer } | null>(null);
  const act = useAction();
  const ask = (question: string) => { setQ(question); act.run(async () => setA({ q: question, r: await api<Answer>("/evidence/ask", "POST", { question }) })); };
  return (
    <>
      <PageHead title="Guidelines" sub="Search the stored guidelines and studies. Do not enter patient details." />
      <form className="flex max-w-3xl gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}><input type="search" required minLength={3} maxLength={300} aria-label="Question" placeholder="Ask a clinical question" className={input} value={q} onChange={(e) => setQ(e.target.value)} /><Button type="submit" busy={act.busy}><Search size={16} aria-hidden />Search</Button></form>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">{TRY.map((t) => <button key={t} type="button" className="min-h-8 text-left text-accent underline underline-offset-4" onClick={() => ask(t)}>{t}</button>)}</div>
      <div className="mt-4 grid items-start gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div><ErrorText>{act.error}</ErrorText>{a && <Panel title={a.q} action={<Provenance kind="retrieved" />}>{a.r.synthesis && <Notice className="mb-3" title={a.r.synthesis.accepted ? "Generated summary, checked against the passages below" : "Generated summary discarded"}>{a.r.synthesis.text ?? a.r.synthesis.reason}</Notice>}{a.r.results.length ? <><ul className="divide-y divide-line">{a.r.results.map((p) => <li key={p.chunk_id} className="max-w-[80ch] py-3 first:pt-0"><PassageItem p={p} /></li>)}</ul><p className="mt-2 text-sm text-dim">These are summaries, not the original wording. Check the source before you act.</p></> : <Notice tone="warn" title="No suitable passage found">The stored sources do not cover this question. The software does not guess an answer.</Notice>}</Panel>}{!a && !act.error && <Empty>Results show a short summary and a link to its source.</Empty>}</div>
        <Panel title="Stored sources"><ErrorText>{error?.message}</ErrorText>{docs ? <ul className="space-y-3">{docs.map((d) => <li key={d.id}><SourceLine s={d} /><p className="text-[13px] text-dim">{d.passages} {d.passages === 1 ? "passage" : "passages"}. {d.read_level}. {d.license}{d.superseded_by && <> <Badge tone="warn">Replaced by {d.superseded_by}</Badge></>}</p></li>)}</ul> : <Loading />}</Panel>
      </div>
    </>
  );
}
