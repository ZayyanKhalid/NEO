import Link from "next/link";
import { Preview } from "@/components/preview";
import { ThemeButton } from "@/components/theme";
import { LinkButton, Mark } from "@/components/ui";

const STEPS: { doctor?: boolean; title: string; text: string }[] = [
  { title: "Protect", text: "Checks the file and the consent, and removes patient identifiers." },
  { title: "Prepare", text: "Checks scan quality and flags missing MRI sequences." },
  { title: "Detect and outline", text: "Our trained model outlines the suspected tumour and swelling. A published model, nnU-Net, gives a second opinion." },
  { title: "Rebuild in 3D", text: "Builds the 3D view from that outline. Nothing is invented by generative AI." },
  { title: "Find evidence", text: "Searches approved guidelines and lists other possible causes with their sources." },
  { title: "Check and draft", text: "Writes the report, then checks it and takes out claims without a source." },
  { doctor: true, title: "Doctor review", text: "One screen with the scan, outline, measurements, 3D view and draft. Approve, correct or reject." },
  { title: "Follow-up", text: "Compares the next scan with this one and shows how the volume changed." },
];
const DOES: [string, string][] = [
  ["The plan follows the scan", "A coordinator agent decides which agents run. It changes the plan when results are unclear, and keeps a reason for every decision."],
  ["Corrections are cheap", "Take out an area or redraw it, and only the steps that depend on it run again. Your report is redrafted in place."],
  ["Doubt is visible", "If the two models disagree or are unsure, they look a second time. If doubt remains, the analysis stops and asks."],
  ["Sources you can open", "Every guidance statement is a short summary with its publisher, year and link. If nothing fits the question, it says so."],
];
const STOPS = ["Consent is missing", "A name may be visible in the image", "The scan is poor or incomplete", "The model is unsure", "Results conflict", "A step still fails after a retry"];

export default function Landing() {
  const h2 = "text-2xl font-semibold tracking-tight";
  return (
    <>
      <div className="bg-[#0c1c29] text-white">
        <header className="mx-auto flex max-w-7xl items-center justify-between px-5 py-4"><span className="flex items-center gap-2 text-lg font-semibold"><Mark />NEO</span>
          <nav aria-label="Main" className="flex items-center gap-1 text-sm"><a href="#how" className="hidden min-h-10 items-center rounded px-3 hover:bg-white/10 sm:inline-flex">How it works</a><a href="#limits" className="hidden min-h-10 items-center rounded px-3 hover:bg-white/10 sm:inline-flex">Limits</a><ThemeButton className="grid size-10 place-items-center rounded hover:bg-white/10" /><LinkButton href="/login">Sign in</LinkButton></nav></header>
        <div className="mx-auto grid max-w-7xl items-center gap-8 px-5 pt-8 pb-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:pt-12 lg:pb-16">
          <div><h1 className="text-4xl leading-[1.12] font-semibold tracking-tight lg:text-5xl">Less searching, measuring and writing for the doctor</h1>
            <p className="mt-5 max-w-[52ch] text-lg text-[#c3d2dd]">NEO reads a brain MRI, outlines a suspected tumour, measures it, finds the guidance and drafts the report. The doctor checks the result once, at the end.</p>
            <div className="mt-7 flex flex-wrap gap-3"><LinkButton href="/login">Open the demo</LinkButton><a href="#how" className="inline-flex min-h-10 items-center rounded-md border border-white/30 px-3.5 text-sm font-medium hover:bg-white/10">See how it works</a></div>
            <p className="mt-7 max-w-[52ch] text-sm text-[#c3d2dd]">Research prototype. It has not been tested on patients and must not be used for care.</p></div>
          <figure><Preview className="h-[26rem] overflow-hidden rounded-lg lg:h-[33rem]" /><figcaption className="mt-2 text-sm text-[#c3d2dd]">Drag to rotate. Built from a public research scan with its expert outline. No name or date is attached to it.</figcaption></figure>
        </div>
      </div>
      <main className="mx-auto max-w-7xl space-y-20 px-5 py-16">
        <section id="how" className="scroll-mt-6"><h2 className={h2}>Seven steps for the software, one for the doctor</h2>
          <ol className="mt-7 grid gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-2 lg:grid-cols-4">{STEPS.map((s, i) => <li key={s.title} className={s.doctor ? "bg-accent-soft p-5" : "bg-panel p-5"}><p className="flex justify-between text-sm text-dim"><span className="num">{i + 1}</span>{s.doctor && <span className="font-semibold text-ink">Doctor decides</span>}</p><h3 className="mt-2 text-lg font-semibold">{s.title}</h3><p className="mt-1 text-dim">{s.text}</p></li>)}</ol></section>
        <section className="grid gap-x-16 gap-y-5 lg:grid-cols-2"><div><h2 className={h2}>It stops early only for a good reason</h2><p className="mt-3 max-w-[60ch] text-dim">Anything else is shown as a flag on the final screen, so the doctor is not interrupted.</p></div>
          <ul className="grid gap-x-8 gap-y-2.5 sm:grid-cols-2">{STOPS.map((x) => <li key={x} className="border-l-2 border-accent pl-3">{x}</li>)}</ul></section>
        <section><h2 className={h2}>How it saves work</h2><dl className="mt-6 grid gap-x-16 gap-y-7 md:grid-cols-2">{DOES.map(([t, d]) => <div key={t} className="border-t border-line pt-4"><dt className="text-lg font-semibold">{t}</dt><dd className="mt-1 max-w-[60ch] text-dim">{d}</dd></div>)}</dl></section>
        <section className="grid gap-x-16 gap-y-6 lg:grid-cols-2"><div><h2 className={h2}>Patient data stays in the hospital</h2><p className="mt-3 max-w-[60ch] text-dim">The server is designed to run inside the hospital. External AI services are blocked by default.</p></div>
          <ul className="space-y-2.5">{["Names, dates of birth and hospital numbers are removed from DICOM files on arrival, and the original file is not kept.", "Images, reports and clinical history are encrypted when stored.", "Access depends on role. Administrators cannot open patient cases.", "Every view, edit and approval goes into a log that shows if it was altered."].map((x) => <li key={x} className="border-l-2 border-accent pl-3">{x}</li>)}</ul></section>
        <section id="limits" className="scroll-mt-6 rounded-lg bg-warn-soft p-6"><h2 className={h2}>What it cannot do yet</h2><ul className="mt-4 max-w-[80ch] list-disc space-y-1.5 pl-5"><li>It gives a suspected finding, not a diagnosis. It names no tumour type or grade, gives no chance of cancer and does not prescribe.</li><li>Its 3D models learned from gliomas only. They cannot tell a glioma from a metastasis, a lymphoma or an infection.</li><li>It was tested on patients kept out of training, from the same public dataset. It has not been tested in a hospital or on healthy people.</li><li>It reads brain MRI only. CT, meningiomas and metastases are planned for later.</li><li>It is a research prototype and not an approved medical device in any country.</li></ul></section>
      </main>
      <footer className="border-t border-line"><div className="mx-auto flex max-w-7xl flex-wrap justify-between gap-3 px-5 py-6 text-sm text-dim"><p>NEO, by Twisted Minds for LUMS HackX.</p><p className="max-w-[60ch]">Demo scans: Medical Segmentation Decathlon, brain tumour set, CC-BY-SA 4.0, cropped, and LUMIERE, CC0. The scan without a tumour uses the ICBM 152 template, © 1993–2009 Louis Collins, McConnell Brain Imaging Centre, Montreal Neurological Institute, McGill University. <Link href="/login" className="underline underline-offset-4">Sign in</Link></p></div></footer>
    </>
  );
}
