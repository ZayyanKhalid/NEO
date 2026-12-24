"use client";
import Link from "next/link";
import { useState } from "react";
import { Pager } from "@/components/pager";
import { Empty, ErrorText, input, Loading, PageHead, Panel, Status, Table, when } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Page, ReportRow } from "@/lib/types";

const Rows = ({ items }: { items: ReportRow[] }) => <Table label="Reports" head={["Report", "Case", "Scan date", "Status", "Version", "Created"]}>{items.map((r) => <tr key={r.id}><td><Link href={`/reports/${r.id}`} className="num font-medium text-accent underline underline-offset-4">{r.number}</Link></td><td className="num">{r.case}</td><td className="num">{r.study_date}</td><td><Status value={r.status} /></td><td className="num">{r.version}</td><td className="whitespace-nowrap">{when(r.created_at)}</td></tr>)}</Table>;

export default function Reports() {
  const { can } = useSession();
  const [status, setStatus] = useState("");
  const [p, setP] = useState(1);
  const { data: d, error, loading } = useApi<Page<ReportRow>>(`/reports?p=${p}${status ? `&status=${status}` : ""}`);
  const { data: shared } = useApi<ReportRow[]>(can("report.approve") ? "/shared-reports" : null);
  return (
    <>
      <PageHead title="Reports"><select aria-label="Filter by status" className={`${input} w-auto`} value={status} onChange={(e) => { setStatus(e.target.value); setP(1); }}><option value="">All</option><option value="draft">Not approved</option><option value="approved">Approved</option><option value="rejected">Rejected</option></select></PageHead>
      <ErrorText>{error?.message}</ErrorText>
      {loading ? <Loading /> : d && (d.items.length ? <Panel pad={false}><Rows items={d.items} /><Pager page={d.page} size={d.size} total={d.total} onPage={setP} /></Panel> : <Empty>No reports match. A draft appears after findings are reviewed.</Empty>)}
      {!!shared?.length && <Panel title="Shared with you by other clinicians" pad={false} className="mt-5"><Rows items={shared} /></Panel>}
    </>
  );
}
