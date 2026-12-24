"use client";
import { ExternalLink } from "lucide-react";
import { Status } from "@/components/ui";
import type { Passage, Source } from "@/lib/types";

export function SourceLine({ s }: { s: Source }) {
  return <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-dim">{s.url ? <a href={s.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-accent underline underline-offset-4">{s.title}<ExternalLink size={12} aria-hidden /></a> : s.title}<span>{s.organisation}, {s.year}</span><span>{s.kind}</span>{s.status !== "current" && <Status value={s.status} />}</p>;
}
export function PassageItem({ p }: { p: Passage }) {
  return <div className="space-y-1"><p className="text-sm">{p.text}</p><SourceLine s={p.source} /><p className="text-[13px] text-dim">Read as: {p.source.read_level}</p></div>;
}
export function Cites({ ids, map }: { ids: string[]; map: Record<string, Passage> }) {
  const found = ids.filter((i) => map[i]);
  if (!found.length) return null;
  return <details className="inline-block align-top text-[13px]"><summary className="text-accent underline underline-offset-4">Source{found.length > 1 ? "s" : ""}</summary><div className="mt-1.5 space-y-2 rounded-md bg-sunk p-2.5">{found.map((i) => <PassageItem key={i} p={map[i]} />)}</div></details>;
}
