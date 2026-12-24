"use client";
import clsx from "clsx";
import { Provenance } from "@/components/provenance";
import { Badge, Notice } from "@/components/ui";
import type { Tone } from "@/components/ui";
import type { Job, Lesion, SignAnswer, SignState } from "@/lib/types";
import { SIGN_COLORS } from "@/lib/volume";

export const SIGNS: [string, string][] = [["enhancement", "Contrast enhancement"], ["dark_centre", "Dark centre (possible necrosis)"], ["swelling", "Swelling around the tumour"], ["midline", "Tumour on both sides of the midline"], ["multifocal", "More than one separate tumour area"]];
export const SIGN_STATE: Record<SignState, [Tone, string]> = { seen: ["warn", "Seen"], not_seen: ["info", "Not seen"], unclear: ["wait", "Unclear"], not_assessable: ["info", "Cannot assess"] };
/** Every answer is measured on the marked areas, so all of them fall away when the clinician rejects every area. */
export function current(a: SignAnswer | undefined, lesions: Lesion[], rejected: (id: string) => boolean): SignAnswer | undefined {
  if (!a || a.state === "not_assessable" || !lesions.length || lesions.some((l) => !rejected(l.id))) return a;
  return { ...a, state: "not_assessable", reason: "You rejected every marked area, so there is nothing to measure.", measure: null, at: null };
}

/** What the AI found. During the final review the doctor can change any answer. */
export function SignList({ job, lesions, rejected, doctor, onChange, onShow }: {
  job: Job; lesions: Lesion[]; rejected: (id: string) => boolean; doctor: (k: string) => boolean | null; onChange?: (k: string, v: boolean | null) => void; onShow?: (a: SignAnswer) => void;
}) {
  const s = job.result?.signs;
  return (
    <section aria-label="AI tumour findings" className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-semibold">What the AI found</h3>{s?.available && <Provenance kind="live" prepared={job.result?.prepared} />}</div>
      {!s?.available && <Notice tone="warn">{s?.reason ?? "The AI did not analyse this scan."}{onChange && " Set the answers yourself."}</Notice>}
      <ul className="divide-y divide-line rounded-md border border-line">
        {SIGNS.map(([k, label]) => {
          const a = current(s?.answers[k], lesions, rejected), [tone, word] = a ? SIGN_STATE[a.state] : (["info", "Not checked"] as [Tone, string]);
          const v = doctor(k), rgb = a?.overlay && a.at ? SIGN_COLORS[a.overlay] : null;
          return (
            <li key={k} className="space-y-1 p-2.5">
              <div className="flex items-start justify-between gap-2"><p className="text-sm font-medium">{label}</p><Badge tone={tone}><span className="sr-only">AI answer: </span>{word}</Badge></div>
              {a && <p className="text-[13px] text-dim">{a.measure && <span className="num text-ink">{a.measure}. </span>}{a.reason}</p>}
              <div className="flex flex-wrap items-center gap-2 empty:hidden">
                {a?.at && onShow && <button type="button" className="inline-flex min-h-8 items-center gap-1.5 rounded text-[13px] font-medium text-accent underline underline-offset-4" onClick={() => onShow(a)} aria-label={`Show on scan: ${label}`}>{rgb && <i aria-hidden className="size-2.5 rounded-sm" style={{ background: `rgb(${rgb.join(",")})` }} />}Show on scan</button>}
                {onChange ? <label className="ml-auto flex items-center gap-1.5 text-[13px]"><span className="sr-only">{label}, </span>Your answer
                  <select className={clsx("min-h-8 rounded border bg-panel px-1.5 text-[13px]", v !== null ? "border-accent" : "border-line")} value={v === null ? "" : v ? "yes" : "no"} onChange={(e) => onChange(k, e.target.value === "" ? null : e.target.value === "yes")}><option value="">Same as the AI</option><option value="yes">Present</option><option value="no">Absent</option></select></label>
                  : v !== null && <p className="ml-auto text-[13px]">Doctor changed this to <span className="font-medium">{v ? "present" : "absent"}</span></p>}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** The doctor's column in a report. */
export const doctorSaid = (x: { ai: SignState | null; clinician: boolean | null }, approved: boolean) =>
  x.clinician !== null ? `Changed to ${x.clinician ? "present" : "absent"}` : x.ai === "seen" || x.ai === "not_seen" ? (approved ? "Accepted" : "Not reviewed yet") : "Not assessed";
