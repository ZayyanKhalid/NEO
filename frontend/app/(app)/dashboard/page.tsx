"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { DayBars } from "@/components/charts";
import { Button, Empty, ErrorText, LinkButton, Loading, Notice, PageHead, Panel, when } from "@/components/ui";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { gateHref, GATE, actionLabel } from "@/lib/labels";
import { useSession } from "@/lib/session";
import type { CaseRow, Note } from "@/lib/types";

type Dash = {
  cases: number; running: number; awaiting_review: number; approved_reports: number; failed: number; analyses_per_day: number[]; median_minutes_to_sign_off: number | null;
  queue: (CaseRow & { study_id: string; study_date?: string; waiting_since: string })[]; notifications: Note[]; activity: { at: string; action: string; actor: string; case_id: string; case: string | null }[];
};

export default function Dashboard() {
  const { user } = useSession();
  const { data: d, error, loading, reload } = useApi<Dash>("/dashboard");
  const [gone, setGone] = useState<string[]>([]);
  useEffect(() => { // a scan can arrive from a machine at any time
    const t = setInterval(() => { if (!document.hidden) reload(); }, 5000);
    return () => clearInterval(t);
  }, [reload]);
  if (loading) return <Loading />;
  if (!d) return <ErrorText>{error?.message}</ErrorText>;
  const facts: [string, React.ReactNode, string][] = [["Active cases", d.cases, "/cases"], ["Running now", d.running, "/jobs"], ["Failed", d.failed, "/jobs?status=failed"], ["Approved reports", d.approved_reports, "/reports"]];
  return (
    <>
      <PageHead title="Dashboard" sub={user?.organization.name}><LinkButton href="/upload">Upload scan</LinkButton></PageHead>
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          <Panel title={`Waiting for a doctor (${d.awaiting_review})`} pad={false}>
            {d.queue.length ? <ul className="divide-y divide-line">{d.queue.map((c) => (
              <li key={c.study_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div><p className="font-medium"><Link href={`/cases/${c.id}`} className="num hover:underline">{c.pseudonym}</Link></p><p className="text-sm text-dim">{GATE[c.job?.gate ?? ""] ?? "Needs a decision"}{c.study_date && `, scan of ${c.study_date}`}, waiting since {when(c.waiting_since)}</p></div>
                <LinkButton small kind="secondary" href={gateHref(c.job!, c.study_id)}>Open</LinkButton>
              </li>))}</ul> : <div className="px-4"><Empty>Nothing is waiting. Analyses appear here when they need a decision.</Empty></div>}
          </Panel>
          <Panel title="Analyses started, last 14 days"><DayBars values={d.analyses_per_day} />
            {d.median_minutes_to_sign_off !== null && <p className="mt-2 text-sm text-dim">Median time from start to sign-off, last completed analyses: <span className="num text-ink">{d.median_minutes_to_sign_off} min</span></p>}</Panel>
          <Panel title="Recent activity">
            {d.activity.length ? <ul className="space-y-2 text-sm">{d.activity.map((a, i) => <li key={i}><span className="text-ink">{actionLabel(a.action)}</span> <Link href={`/cases/${a.case_id}`} className="num hover:underline">{a.case ?? "deleted case"}</Link><p className="text-[13px] text-dim">{a.actor}, {when(a.at)}</p></li>)}</ul> : <Empty>No activity yet.</Empty>}
          </Panel>
        </div>
        <div className="space-y-5">
          <dl className="grid grid-cols-2 overflow-hidden rounded-lg border border-line bg-line [gap:1px]">
            {facts.map(([l, v, h]) => <div key={l} className="relative bg-panel px-4 py-3 hover:bg-sunk"><dt className="text-sm text-dim"><Link href={h} className="after:absolute after:inset-0">{l}</Link></dt><dd className="num text-xl">{v}</dd></div>)}
          </dl>
          <Panel title="Reminders and alerts">
            {d.notifications.filter((n) => !gone.includes(n.id)).length ? <ul className="space-y-3">{d.notifications.filter((n) => !gone.includes(n.id)).map((n) => (
              <li key={n.id} className="flex items-start justify-between gap-3 text-sm"><div>{n.case_id ? <Link className="hover:underline" href={`/cases/${n.case_id}`}>{n.text}</Link> : n.text}{n.due_date && <p className="text-dim">Due {n.due_date}</p>}</div>
                <Button small kind="quiet" onClick={async () => { setGone((g) => [...g, n.id]); await api(`/notifications/${n.id}/done`, "POST").catch(() => { setGone((g) => g.filter((x) => x !== n.id)); reload(); }); }}>Done</Button></li>))}</ul> : <Empty>No open reminders.</Empty>}
          </Panel>
          {user?.organization.low_bandwidth && <Notice>Low-bandwidth mode is on for your hospital. Scans load at reduced detail unless you choose full detail.</Notice>}
        </div>
      </div>
    </>
  );
}
