"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Pager } from "@/components/pager";
import { Empty, ErrorText, input, Loading, PageHead, Panel, Status, Table, when } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { GATE } from "@/lib/labels";
import type { Job, Page } from "@/lib/types";

export function Jobs() {
  const q = useSearchParams().get("status") ?? "";
  const [status, setStatus] = useState(q);
  const [p, setP] = useState(1);
  const { data: d, error, loading } = useApi<Page<Job>>(`/jobs?p=${p}${status ? `&status=${status}` : ""}`);
  return (
    <>
      <PageHead title="Analyses"><select aria-label="Filter by status" className={`${input} w-auto`} value={status} onChange={(e) => { setStatus(e.target.value); setP(1); }}><option value="">All</option><option value="running">Running</option><option value="awaiting_review">Needs review</option><option value="completed">Completed</option><option value="stopped">Stopped</option><option value="failed">Failed</option></select></PageHead>
      <ErrorText>{error?.message}</ErrorText>
      {loading ? <Loading /> : d && (d.items.length ? <Panel pad={false}><Table label="Analyses" head={["Case", "Status", "Waiting for", "Started"]}>{d.items.map((j) => <tr key={j.id}><td><Link className="num font-medium text-accent underline underline-offset-4" href={`/jobs/${j.id}`}>{j.case}</Link></td><td><Status value={j.status} /></td><td>{j.status === "awaiting_review" ? GATE[j.gate ?? ""] ?? "" : j.error ?? ""}</td><td className="whitespace-nowrap">{when(j.created_at)}</td></tr>)}</Table><Pager page={d.page} size={d.size} total={d.total} onPage={setP} /></Panel> : <Empty>No analyses match. Start one from a case.</Empty>)}
    </>
  );
}
