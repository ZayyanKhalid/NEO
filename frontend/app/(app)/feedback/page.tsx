"use client";
import Link from "next/link";
import { pct, RATING, REASON } from "@/components/feedback";
import { Badge, Button, Empty, ErrorText, Loading, PageHead, Panel, Table, when } from "@/components/ui";
import { download } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Feedback, FeedbackSaved } from "@/lib/types";

type Row = FeedbackSaved & { report_id: string; number: string; case_id: string; case: string; by: string | null; ready: boolean; why_not: string | null };
type Overview = { items: Row[]; rated: number; unrated: number; ready: number; ratings: Record<Feedback["rating"], number>; reasons: Record<string, number>; compared: number; unchanged: number; mean_overlap: number | null };

export default function FeedbackPage() {
  const { can } = useSession();
  const { data: d, error } = useApi<Overview>("/feedback");
  const act = useAction();
  if (error) return <ErrorText>{error.message}</ErrorText>;
  if (!d) return <Loading />;
  const facts: [string, React.ReactNode, string][] = [
    ["Reviews with feedback", d.rated, d.unrated ? `${d.unrated} without` : "None left out"],
    ["Rated good", d.rated ? `${d.ratings.good} of ${d.rated}` : "–", `${d.ratings.small_fixes} small fixes, ${d.ratings.wrong} wrong`],
    ["Approved without a change", d.compared ? `${d.unchanged} of ${d.compared}` : "–", "Outlines the doctor left as they were"],
    ["Average overlap", d.mean_overlap === null ? "–" : pct(d.mean_overlap), "AI's outline and the approved one"],
  ];
  return (
    <>
      <PageHead title="AI feedback" sub="What doctors thought of the AI's outlines, and the corrections that can train the next version" />
      <dl className="mb-5 grid overflow-hidden rounded-lg border border-line bg-line [gap:1px] sm:grid-cols-2 xl:grid-cols-4">{facts.map(([l, v, h]) => <div key={l} className="bg-panel px-4 py-3"><dt className="text-sm text-dim">{l}</dt><dd><span className="num block text-xl">{v}</span><span className="text-[13px] text-dim">{h}</span></dd></div>)}</dl>
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.9fr)_minmax(0,1fr)]">
        <Panel title="Reviews" pad={false}>{d.items.length ? <Table label="Reviews with feedback" head={["Report", "Outline", "Overlap", "For training", "Given"]}>{d.items.map((x) => (
          <tr key={x.report_id}><td><Link href={`/reports/${x.report_id}`} className="num font-medium text-accent underline underline-offset-4">{x.case}</Link><p className="num text-[13px] text-dim">{x.number}</p></td>
            <td><Badge tone={RATING[x.rating][0]}>{RATING[x.rating][1]}</Badge>{x.reasons.length > 0 && <p className="mt-1 text-[13px] text-dim">{x.reasons.map((r) => REASON[r]).join(", ")}</p>}</td>
            <td className="num">{x.overlap === null ? "–" : pct(x.overlap)}</td><td>{x.ready ? <Badge tone="good">Ready</Badge> : <span className="text-[13px] text-dim">{x.why_not}</span>}</td><td className="text-[13px]">{x.by}<p className="text-dim">{when(x.at)}</p></td></tr>))}</Table>
          : <div className="px-4"><Empty>No feedback yet. The question appears beside the Approve button, and on each finished report.</Empty></div>}</Panel>
        <div className="space-y-5">
          <Panel title="Ready for training"><p className="num text-2xl">{d.ready}</p><p className="mt-1 text-sm">Approved scans where the outline was good or was corrected, from patients who agreed to training.</p>
            {can("report.approve") && <Button className="mt-3" kind="secondary" busy={act.busy} disabled={!d.ready} onClick={() => act.run(() => download("/feedback/export", "neo-training-scans.zip"))}>Export for training</Button>}
            <div className="mt-3 empty:hidden"><ErrorText>{act.error}</ErrorText></div>
            <p className="mt-3 text-[13px] text-dim">The file holds the scans, the AI&apos;s outlines and the approved ones, without names, case codes or dates. The scans still show the shape of the face, so keep the file protected.</p></Panel>
          {Object.keys(d.reasons).length > 0 && <Panel title="What needed fixing"><ul className="divide-y divide-line text-sm">{Object.entries(d.reasons).sort((a, b) => b[1] - a[1]).map(([k, n]) => <li key={k} className="flex justify-between gap-3 py-1.5"><span>{REASON[k]}</span><span className="num">{n}</span></li>)}</ul></Panel>}
          <Panel title="How this improves NEO"><ol className="list-decimal space-y-1.5 pl-4 text-sm"><li>Doctors rate and correct the outlines.</li><li>Corrections are collected, with the patient&apos;s permission.</li><li>A new version is trained separately, in batches.</li><li>It replaces the old one only if it scores better on patients neither version learned from.</li></ol>
            <p className="mt-3 text-[13px] text-dim">Steps 3 and 4 are planned and not built in yet. NEO never changes by itself. Doctors start from the AI&apos;s outline, so the overlap looks higher than in an independent test.</p></Panel>
        </div>
      </div>
    </>
  );
}
