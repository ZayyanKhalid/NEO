"use client";
import { useState } from "react";
import { Button, Empty, ErrorText, Loading, Notice, PageHead, Panel, when } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { ConsentMap } from "@/lib/types";

type L = "en" | "ur" | "roman_ur";
type Portal = { name: string; summary: { texts: Record<L, string[]>; at: string } | null; terms: Record<L, [string, string]>[]; consents: ConsentMap; followups: string[] };
/** Interface wording awaits review by a professional medical translator, like the summaries. */
const T: Record<L, Record<string, string>> = {
  en: { title: "My care", summary: "About your scan", none: "Your doctor has not shared a summary yet.", next: "Next visits", nonext: "No visit is planned yet. Ask your doctor when to come back.", words: "What the words mean", consent: "Your permissions", clinical_ai: "Computer-assisted reading of my scan", research: "Use of my scans for research and to improve the AI", patient_portal: "Show my summary here", give: "Allow", take: "Withdraw", yes: "Allowed", no: "Not allowed", urgent: "If you suddenly feel much worse, go to the nearest hospital. Do not wait for a message here.", note: "This page explains your scan. It does not replace your doctor." },
  ur: { title: "میری دیکھ بھال", summary: "آپ کے اسکین کے بارے میں", none: "آپ کے ڈاکٹر نے ابھی خلاصہ شیئر نہیں کیا۔", next: "اگلے معائنے", nonext: "ابھی کوئی معائنہ طے نہیں ہوا۔ اپنے ڈاکٹر سے پوچھیں۔", words: "الفاظ کے معنی", consent: "آپ کی اجازتیں", clinical_ai: "کمپیوٹر کی مدد سے اسکین دیکھنا", research: "تحقیق اور اے آئی کو بہتر بنانے میں میری معلومات کا استعمال", patient_portal: "میرا خلاصہ یہاں دکھانا", give: "اجازت دیں", take: "اجازت واپس لیں", yes: "اجازت ہے", no: "اجازت نہیں", urgent: "اگر طبیعت اچانک بہت خراب ہو تو فوراً قریبی ہسپتال جائیں۔ یہاں پیغام کا انتظار نہ کریں۔", note: "یہ صفحہ آپ کے اسکین کی وضاحت کرتا ہے۔ یہ ڈاکٹر کا متبادل نہیں ہے۔" },
  roman_ur: { title: "Meri dekh bhaal", summary: "Aap ke scan ke baare mein", none: "Aap ke doctor ne abhi khulasa share nahin kiya.", next: "Aglay muainay", nonext: "Abhi koi muaina tay nahin hua. Apne doctor se poochein.", words: "Alfaaz ke maani", consent: "Aap ki ijazatein", clinical_ai: "Computer ki madad se scan dekhna", research: "Tehqeeq aur AI ko behtar banane mein meri maloomat ka istemal", patient_portal: "Mera khulasa yahan dikhana", give: "Ijazat dein", take: "Ijazat wapas lein", yes: "Ijazat hai", no: "Ijazat nahin", urgent: "Agar tabiyat achanak bohat kharab ho to foran qareebi hospital jayen. Yahan paigham ka intezar na karein.", note: "Yeh safha aap ke scan ki wazahat karta hai. Yeh doctor ka mutabadil nahin hai." },
};

export default function PortalPage() {
  const { data: d, error, reload } = useApi<Portal>("/portal");
  const [l, setL] = useState<L>("en");
  const { busy, error: actErr, run } = useAction();
  const t = T[l];
  if (error) return <ErrorText>{error.message}</ErrorText>;
  if (!d) return <Loading />;
  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-4 flex gap-1.5" role="group" aria-label="Language">{([["en", "English"], ["ur", "اردو"], ["roman_ur", "Roman Urdu"]] as const).map(([k, n]) => <Button key={k} kind={l === k ? "primary" : "secondary"} aria-pressed={l === k} onClick={() => setL(k)}>{n}</Button>)}</div>
      <div lang={l === "roman_ur" ? "ur-Latn" : l} dir={l === "ur" ? "rtl" : "ltr"} className={l === "ur" ? "urdu space-y-5" : "space-y-5"}>
        <PageHead title={t.title} sub={t.note} />
        <Notice tone="warn">{t.urgent}</Notice>
        <Panel title={t.summary}>{d.summary ? <div className="space-y-3 text-base">{d.summary.texts[l].map((x) => <p key={x}>{x}</p>)}<p className="text-sm text-dim">{when(d.summary.at)}</p></div> : <Empty>{t.none}</Empty>}</Panel>
        <Panel title={t.next}>{d.followups.length ? <ul className="space-y-1">{d.followups.map((x) => <li key={x} className="num" dir="ltr">{new Date(`${x}T00:00`).toLocaleDateString(undefined, { dateStyle: "long" })}</li>)}</ul> : <p className="text-dim">{t.nonext}</p>}</Panel>
        <Panel title={t.words}><dl className="space-y-3">{d.terms.map((x) => <div key={x.en[0]}><dt className="font-semibold">{x[l][0]}</dt><dd>{x[l][1]}</dd></div>)}</dl></Panel>
        <Panel title={t.consent}><ErrorText>{actErr}</ErrorText><ul className="divide-y divide-line">{["clinical_ai", "research", "patient_portal"].map((s) => { const on = !!d.consents[s]?.granted; return <li key={s} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0"><div><p>{t[s]}</p><p className="text-sm text-dim">{on ? t.yes : t.no}</p></div><Button kind="secondary" busy={busy} aria-label={`${on ? t.take : t.give}: ${t[s]}`} onClick={() => run(async () => { await api(`/portal/consents/${s}/${on ? "withdraw" : "grant"}`, "POST"); reload(); })}>{on ? t.take : t.give}</Button></li>; })}</ul></Panel>
        {l !== "en" && <p dir="ltr" lang="en" className="text-sm text-dim" style={{ fontFamily: "var(--font-sans)" }}>A professional translator has not yet checked this wording.</p>}
      </div>
    </div>
  );
}
