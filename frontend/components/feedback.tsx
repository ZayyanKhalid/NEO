"use client";
import clsx from "clsx";
import { useState } from "react";
import { Badge, Button, ErrorText, input, type Tone } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { Feedback, FeedbackSaved } from "@/lib/types";

export const RATING: Record<Feedback["rating"], [Tone, string]> = { good: ["good", "Good"], small_fixes: ["warn", "Needed small fixes"], wrong: ["bad", "Wrong"] };
export const REASON: Record<string, string> = { missed: "Missed part of it", too_much: "Marked too much", wrong_place: "Wrong place", swelling: "Swelling was wrong", other: "Something else" };
export const pct = (x: number) => `${(x * 100).toFixed(x > 0.99 && x < 0.9999 ? 1 : 0)}%`;

/** One tap when the outline was good, a reason when it was not. */
export function FeedbackFields({ value, onChange }: { value: Feedback | null; onChange: (f: Feedback | null) => void }) {
  const chip = (on: boolean) => clsx("min-h-9 rounded-md border px-2.5 text-[13px] font-medium", on ? "border-accent bg-accent-soft" : "border-line hover:bg-sunk");
  return (
    <div role="group" aria-label="How was the AI's outline?" className="space-y-2">
      <p className="text-sm">How was the AI&apos;s outline? <span className="text-dim">(optional)</span></p>
      <div className="flex flex-wrap gap-1.5">{(Object.keys(RATING) as Feedback["rating"][]).map((k) => <button key={k} type="button" aria-pressed={value?.rating === k} className={chip(value?.rating === k)} onClick={() => onChange(value?.rating === k ? null : { rating: k, reasons: k === "good" ? [] : value?.reasons ?? [], comment: value?.comment ?? "" })}>{RATING[k][1]}</button>)}</div>
      {value && value.rating !== "good" && <>
        <div role="group" aria-label="What was wrong" className="flex flex-wrap gap-1.5">{Object.entries(REASON).map(([k, l]) => { const on = value.reasons.includes(k); return <button key={k} type="button" aria-pressed={on} className={chip(on)} onClick={() => onChange({ ...value, reasons: on ? value.reasons.filter((x) => x !== k) : [...value.reasons, k] })}>{l}</button>; })}</div>
        {value.reasons.includes("other") && <input aria-label="More about the outline" placeholder="What was it? No names" maxLength={400} className={input} value={value.comment} onChange={(e) => onChange({ ...value, comment: e.target.value })} />}
      </>}
    </div>
  );
}

/** On a finished report: shows the answer, or asks a doctor who skipped it. */
export function FeedbackPanel({ report, saved, onSaved }: { report: string; saved: FeedbackSaved | null; onSaved: (f: FeedbackSaved) => void }) {
  const [f, setF] = useState<Feedback | null>(null);
  const act = useAction();
  if (saved) return <div className="space-y-1.5 text-sm"><Badge tone={RATING[saved.rating][0]}>{RATING[saved.rating][1]}</Badge>{saved.reasons.length > 0 && <p>{saved.reasons.map((x) => REASON[x]).join(", ")}</p>}{saved.comment && <p>{saved.comment}</p>}{saved.overlap !== null && <p className="text-dim">The AI&apos;s outline and the approved one overlap by <span className="num text-ink">{pct(saved.overlap)}</span>.</p>}</div>;
  return <div className="space-y-3"><FeedbackFields value={f} onChange={setF} />{f && <Button small busy={act.busy} onClick={() => act.run(async () => onSaved(await api<FeedbackSaved>(`/reports/${report}/feedback`, "PUT", f)))}>Save feedback</Button>}<ErrorText>{act.error}</ErrorText></div>;
}
