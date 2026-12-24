"use client";
import clsx from "clsx";
import { Crosshair, Eraser, Hand, MessageSquare, Paintbrush, Ruler, SunMedium, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Brain3D, useParts } from "@/components/lazy3d";
import { FinalReview, Marked } from "@/components/review";
import { length, type MarkItem, Slice, type Tool } from "@/components/slice";
import { Badge, Button, ErrorText, input, LinkButton, Loading, Notice, Status } from "@/components/ui";
import { api, download, raw } from "@/lib/api";
import { useAction, useApi, useJob } from "@/lib/hooks";
import { PROVENANCE, SOURCE } from "@/lib/labels";
import { useSession } from "@/lib/session";
import type { Lesion, SignAnswer, StudyFull } from "@/lib/types";
import { gzip, loadVolume, paintDisc, restore, type P3, type Plane, type Vol } from "@/lib/volume";

const TOOLS: { id: Tool; label: string; icon: typeof Hand; key: string }[] = [
  { id: "cross", label: "Crosshair", icon: Crosshair, key: "c" }, { id: "window", label: "Window and level", icon: SunMedium, key: "w" }, { id: "pan", label: "Pan", icon: Hand, key: "h" }, { id: "ruler", label: "Measure", icon: Ruler, key: "m" }, { id: "note", label: "Note", icon: MessageSquare, key: "n" },
];
const EDIT = [{ id: "paint", label: "Paint tumour", icon: Paintbrush }, { id: "erase", label: "Erase", icon: Eraser }] as const;
type Over = "none" | "heatmap" | "uncertainty" | "second" | "signs";

export default function Workstation() {
  const { id } = useParams<{ id: string }>();
  const { user, can } = useSession();
  const { data: s, error, reload } = useApi<StudyFull>(`/studies/${id}`);
  const { job, reload: reloadJob } = useJob(s?.job?.id ?? null);
  const [full, setFull] = useState(false);
  const low = !!user?.organization.low_bandwidth && !full;
  const [series, setSeries] = useState<string>("");
  const shape = useRef(""); // keeps the position when another series of the same size is shown
  const [vol, setVol] = useState<Vol | null>(null);
  const [bytes, setBytes] = useState(0);
  const [volErr, setVolErr] = useState<string | null>(null);
  const [mask, setMask] = useState<Uint8Array | null>(null);
  const [maskErr, setMaskErr] = useState<string | null>(null);
  const [rev, setRev] = useState(0);
  const [over, setOver] = useState<Over>("none");
  const [heat, setHeat] = useState<Uint8Array | null>(null);
  const [cross, setCross] = useState<P3 | null>(null);
  const [win, setWin] = useState({ center: 128, width: 255 });
  const [tool, setTool] = useState<Tool>("cross");
  const [brush, setBrush] = useState(4);
  const [show, setShow] = useState({ lesions: true, edema: true, opacity: 0.45 });
  const [selected, setSelected] = useState<number | null>(null);
  const [hidden, setHidden] = useState<Set<number>>(new Set());
  const [marks, setMarks] = useState<MarkItem[]>([]);
  const [dirty, setDirty] = useState(false);
  const [marksDirty, setMarksDirty] = useState(false);
  const saved = useRef<Uint8Array | null>(null);
  const act = useAction();
  const jobState = job?.status;
  useEffect(() => { if (jobState) reload(); }, [jobState, reload]); // the outline and the 3D model change while the coordinator works
  const flag = low ? "?low=true" : "";
  const segId = s?.segmentation?.id;
  const primary = s?.series.find((x) => x.is_primary);
  const current = s?.series.find((x) => x.id === series) ?? primary;
  // Series on the same voxel grid as the analysed one can show its masks too.
  const grid = (x?: { dims: number[]; affine: number[][] | null }) => JSON.stringify([x?.dims, x?.affine]);
  const onPrimary = !!current && (current.id === primary?.id || (!!current.affine && grid(current) === grid(primary)));
  const { parts, error: meshErr } = useParts(s?.artifacts.mesh_glb ? `/studies/${id}/mesh?format=glb&v=${s.artifacts.mesh_glb.id}` : null);

  const seriesId = current?.id;
  useEffect(() => {
    if (!seriesId) return;
    const c = new AbortController();
    loadVolume(`/studies/${id}/volume?series=${seriesId}${low ? "&low=true" : ""}`, c.signal, setBytes).then((v) => { setVol(v); const size = v.dims.join(), first = !shape.current, f = low && v.dims[2] > 1 ? 2 : 1; if (size !== shape.current) setCross((c) => v.dims.map((n, i) => (first && c ? Math.min(Math.round(c[i] / f), n - 1) : Math.floor(n / 2))) as P3); /* a finding chosen while the images were loading stays chosen */ shape.current = size; setVolErr(null); }, (e: Error) => !c.signal.aborted && setVolErr(e.message));
    return () => c.abort();
  }, [id, seriesId, low]);
  useEffect(() => {
    if (!segId) return;
    const c = new AbortController();
    loadVolume(`/studies/${id}/mask${flag}`, c.signal).then((v) => { saved.current = v.data.slice(); setMask(v.data); setDirty(false); setRev((r) => r + 1); }, (e: Error) => !c.signal.aborted && setMaskErr(e.message));
    return () => c.abort();
  }, [id, segId, flag]);
  useEffect(() => {
    if (over === "none") return;
    const c = new AbortController();
    loadVolume(`/studies/${id}/overlay/${over}${flag}`, c.signal).then((v) => setHeat(v.data), (e: Error) => { if (!c.signal.aborted) { act.setError(e.message); setOver("none"); } });
    return () => { c.abort(); setHeat(null); };
  }, [id, over, flag, act.setError]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api<{ items: MarkItem[] }>(`/studies/${id}/annotations`).then((r) => setMarks(r.items), () => {}); }, [id]);
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).closest("input:not([type=range]),select,textarea,dialog")) return;
      const t = TOOLS.find((x) => x.key === e.key.toLowerCase());
      if (t) setTool(t.id);
    };
    addEventListener("keydown", f);
    return () => removeEventListener("keydown", f);
  }, []);
  useEffect(() => {
    if (!dirty && !marksDirty) return;
    const f = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", f);
    return () => removeEventListener("beforeunload", f);
  }, [dirty, marksDirty]);

  const scale = low && vol && vol.dims[2] > 1 ? 2 : 1; // voxels were halved, so convert back to native coordinates
  const spacing = useMemo<P3>(() => { const q = current?.spacing ?? [1, 1, 1]; return [(q[0] ?? 1) * scale, (q[1] ?? 1) * scale, (q[2] ?? 1) * scale]; }, [current, scale]);
  const go = useCallback((l: Lesion) => { setSelected(l.label); setCross(l.centroid_vox.map((v) => Math.round(v / scale)) as P3); }, [scale]);
  const look = useMemo(() => ({ ...win, ...show, selected, hidden, heat: over === "heatmap" || over === "uncertainty" ? heat ?? undefined : undefined, second: over === "second" ? heat ?? undefined : undefined, signs: over === "signs" ? heat ?? undefined : undefined }), [win, show, selected, hidden, over, heat]);
  const paint = useCallback((p: P3, plane: Plane, erase: boolean) => {
    if (!mask || !vol) return;
    paintDisc(mask, vol.dims, spacing, plane, p, brush, erase ? 0 : selected ?? 1);
    setDirty(true);
    setRev((q) => q + 1);
  }, [mask, vol, brush, spacing, selected]);

  if (error) return <ErrorText>{error.message}</ErrorText>;
  if (!s) return <Loading label="Opening the study" />;
  const editing = job?.gate === "final_review" && job.status === "awaiting_review" && can("review.decide");
  const canPaint = editing && !low && onPrimary && !!mask;
  const flat = !!primary && !primary.is_volume; // a single picture has no scale
  const unit = flat ? "px" : "mm";
  const saveMask = () => act.run(async () => { await raw(`/studies/${id}/segmentation`, { method: "PUT", body: await gzip(mask!) }); setTool("cross"); setSelected(null); reloadJob(); reload(); });
  const undo = () => { restore(mask!, saved.current!); setDirty(false); setRev((r) => r + 1); };
  const saveMarks = () => act.run(async () => { await api(`/studies/${id}/annotations`, "PUT", { items: marks.map((m) => ({ ...m, points: m.points.map((p) => p.map((v) => +(v * scale).toFixed(2))) })) }); setMarksDirty(false); });
  const setM = (m: MarkItem[]) => { setMarks(m); setMarksDirty(true); };
  const shownMarks = scale === 1 ? marks : marks.map((m) => ({ ...m, points: m.points.map((p) => p.map((v) => v / scale) as P3) }));
  const [r0, r1] = vol?.range ?? [0, 255];
  const real = (v: number) => (r0 + (v / 255) * (r1 - r0)).toFixed(0);
  const tbtn = (on: boolean) => clsx("inline-flex min-h-9 items-center gap-1.5 rounded px-2.5 text-[13px] font-medium", on ? "bg-accent text-accent-ink" : "hover:bg-sunk");
  const view = (plane: Plane, title: string) => vol && cross && (
    <Slice key={plane} {...{ plane, title, vol, spacing, rev, look, tool, scale, brush }} mask={onPrimary ? mask ?? undefined : undefined} pos={cross} onPos={setCross} onWindow={(center, width) => setWin({ center, width })} marks={shownMarks}
      onMark={(m) => setM([...marks, { ...m, points: m.points.map((p) => p.map((v) => v * scale) as P3) }])} onPaint={paint} className={flat ? "h-full" : "min-h-72 lg:min-h-0"} />);

  const shared = {
    study: s, selected, onSelect: go, hidden, onHide: (n: number) => setHidden((h) => { const x = new Set(h); if (!x.delete(n)) x.add(n); return x; }),
    onShowSign: (a: SignAnswer) => { setSelected(null); setCross(a.at!.map((v) => Math.round(v / scale)) as P3); if (a.overlay) setOver("signs"); },
  };
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="text-xl font-semibold">{editing && "Final review: "}<Link href={`/cases/${s.case_id}`} className="num hover:underline">{s.case}</Link> {s.modality} {s.label}</h1>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-dim"><span className="num">{s.study_date}</span><Badge>{PROVENANCE[s.provenance] ?? s.provenance}</Badge><Status value={s.quality.rating} />{s.segmentation && <Badge tone={s.segmentation.approved ? "good" : "wait"}>Outline v{s.segmentation.version}: {SOURCE[s.segmentation.source] ?? s.segmentation.source}{s.segmentation.approved ? ", approved" : ", not approved"}</Badge>}</p></div>
        <div className="flex flex-wrap gap-2">
          {s.job ? <LinkButton kind="secondary" href={`/jobs/${s.job.id}`}>Open analysis</LinkButton> : <LinkButton href={`/cases/${s.case_id}`}>Start an analysis from the case</LinkButton>}
          {s.segmentation && <Button kind="secondary" onClick={() => act.run(() => download(`/studies/${id}/seg.nii.gz`, flat ? "segmentation.png" : "segmentation.nii.gz"))}>Export mask</Button>}
        </div>
      </div>
      <ErrorText>{act.error}</ErrorText>
      {maskErr && <Notice tone="bad" title="The tumour overlay could not load">Slices are shown without marks. Reload the page before you review. ({maskErr})</Notice>}
      <div className="flex flex-wrap items-center gap-x-1 gap-y-1.5 rounded-lg border border-line bg-panel px-2 py-1.5" role="toolbar" aria-label="Viewer tools">
        {TOOLS.map(({ id: t, label, icon: I, key }) => <button key={t} type="button" aria-pressed={tool === t} title={`${label} (${key.toUpperCase()})`} className={tbtn(tool === t)} onClick={() => setTool(t)}><I size={16} aria-hidden />{label}</button>)}
        {canPaint && <><span className="mx-1 h-6 w-px bg-line" aria-hidden />{EDIT.map(({ id: t, label, icon: I }) => <button key={t} type="button" aria-pressed={tool === t} className={tbtn(tool === t)} onClick={() => setTool(t)}><I size={16} aria-hidden />{label}</button>)}
          {(tool === "paint" || tool === "erase") && <label className="inline-flex items-center gap-1.5 text-[13px]">Brush <input type="range" min={1} max={24} value={brush} onChange={(e) => setBrush(+e.target.value)} className="w-20 accent-[var(--accent)]" /><span className="num">{brush} {unit}</span></label>}</>}
        {dirty && <><Button small busy={act.busy} onClick={saveMask}>Save the outline</Button><Button small kind="quiet" onClick={undo}>Discard edits</Button></>}
        <span className="mx-1 h-6 w-px bg-line" aria-hidden />
        <label className="inline-flex min-h-9 items-center gap-1.5 px-1 text-[13px]">Overlay
          <select className="min-h-8 rounded border border-line bg-panel px-1.5" value={over} onChange={(e) => setOver(e.target.value as Over)} disabled={!onPrimary}>
            <option value="none">None</option>{s.artifacts.signs && <option value="signs">Enhancing part and dark centre</option>}{s.artifacts.heatmap && <option value="heatmap">Attention map (HiResCAM)</option>}{s.artifacts.probability && <><option value="uncertainty">Uncertainty</option>{!flat && <option value="second">Second model, with swelling</option>}</>}</select></label>
        {s.segmentation && (["lesions", "edema"] as const).filter((k) => k === "lesions" || !flat).map((k) => <label key={k} className="inline-flex min-h-9 items-center gap-1.5 px-1 text-[13px]"><input type="checkbox" checked={show[k]} onChange={() => setShow({ ...show, [k]: !show[k] })} className="accent-[var(--accent)]" /><i aria-hidden className={clsx("size-2.5 rounded-sm", k === "lesions" ? "bg-[#e84040]" : "bg-[#f49a40]")} />{k === "lesions" ? "Tumour" : "Swelling"}</label>)}
        <label className="inline-flex min-h-9 items-center gap-1.5 px-1 text-[13px]">Opacity<input type="range" min={0.1} max={1} step={0.05} value={show.opacity} onChange={(e) => setShow({ ...show, opacity: +e.target.value })} className="w-20 accent-[var(--accent)]" /></label>
        <span className="ml-auto inline-flex items-center gap-2 text-[13px] text-dim"><span className="num">{s.modality === "CT" ? "W" : "Width"} {(+real(win.width) - +real(0))} {s.modality === "CT" ? "L" : "Level"} {real(win.center)}</span><button type="button" className="min-h-8 rounded px-1.5 text-ink hover:bg-sunk" onClick={() => setWin({ center: 128, width: 255 })}>Reset</button>
          {s.series.length > 1 && <select aria-label="Series" className="min-h-8 rounded border border-line bg-panel px-1.5" value={current?.id} onChange={(e) => setSeries(e.target.value)}>{s.series.map((x) => <option key={x.id} value={x.id}>{x.sequence}{x.is_primary ? " (main)" : ""}</option>)}</select>}</span>
      </div>
      {low && <Notice>Reduced detail to save data. Mask editing needs full detail. <button type="button" className="font-medium underline" onClick={() => setFull(true)}>Load full detail</button></Notice>}
      {!onPrimary && <Notice>This series has a different voxel grid from the main one, so masks and overlays are hidden here.</Notice>}
      <div className={clsx("grid gap-3 xl:grid-cols-[minmax(0,1fr)_21rem]", editing && "xl:grid-cols-[minmax(0,1fr)_27rem]")}>
        {volErr ? <ErrorText>{volErr}</ErrorText> : !vol || !cross ? <div className="grid min-h-96 place-items-center rounded-lg bg-black text-white"><p role="status">Loading images{bytes ? `, ${(bytes / 1e6).toFixed(1)} MB` : ""}</p></div>
          : flat ? <div className="h-[70vh] overflow-hidden rounded-lg">{view("image", "Image")}</div>
          : <div className="grid gap-0.5 overflow-hidden rounded-lg bg-line lg:h-[calc(100vh-13rem)] lg:min-h-[36rem] lg:grid-cols-2 lg:grid-rows-2">
              {view("axial", "Axial")}{view("coronal", "Coronal")}{view("sagittal", "Sagittal")}
              {parts ? <Brain3D parts={parts} selected={selected} hidden={hidden} className="min-h-96 lg:min-h-0" title="3D from this scan" onSelect={(n) => { const l = s.lesions.find((x) => x.label === n); if (l) go(l); }} />
                : <div className="grid min-h-72 place-items-center bg-[#060d13] p-6 text-center text-sm text-white/75">{meshErr ?? (s.artifacts.mesh_glb ? "Loading the 3D model" : "The 3D model appears after segmentation. It is built only from this scan.")}</div>}
            </div>}
        <aside className="space-y-3 xl:max-h-[calc(100vh-13rem)] xl:overflow-y-auto" aria-label="Findings and annotations">
          {editing && job.report_id ? <FinalReview {...shared} job={job} unsaved={dirty} onDone={() => { reloadJob(); reload(); }} /> : <Marked {...shared} job={job} />}
          <section className="rounded-lg border border-line bg-panel p-3"><div className="flex items-center justify-between"><h2 className="font-semibold">Rulers and notes</h2>{marksDirty && can("case.write") && <Button small busy={act.busy} onClick={saveMarks}>Save</Button>}</div>
            {marks.length ? <ul className="mt-2 space-y-1.5">{marks.map((m, i) => <li key={i} className="flex items-center gap-1.5 text-sm"><button type="button" className="shrink-0 rounded px-1 text-[13px] text-accent underline underline-offset-4" onClick={() => setCross(m.points[0].map((v) => Math.round(v / scale)) as P3)}>{m.plane}</button>
              {m.kind === "ruler" ? <span className="num flex-1">{length(m.points, spacing.map((v) => v / scale) as P3).toFixed(1)} {unit}</span> : <input aria-label="Note text" maxLength={200} autoFocus={!m.text} placeholder="Write a note, no names" className={clsx(input, "min-h-8!")} value={m.text} onChange={(e) => setM(marks.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />}
              <button type="button" aria-label="Delete" className="grid size-8 place-items-center rounded text-dim hover:bg-sunk" onClick={() => setM(marks.filter((_, j) => j !== i))}><Trash2 size={15} /></button></li>)}</ul> : <p className="mt-1 text-sm text-dim">{flat ? "Pick Measure or Note, then use the picture. Lengths are in pixels." : "Pick Measure or Note, then use any slice."}</p>}</section>
          {s.artifacts.mesh_glb && <section className="rounded-lg border border-line bg-panel p-3"><h2 className="font-semibold">3D model files</h2><div className="mt-2 flex gap-2">{["glb", "stl", "obj"].map((f) => <Button key={f} small kind="secondary" onClick={() => act.run(() => download(`/studies/${id}/mesh?format=${f}`, `model.${f}`))}>{f.toUpperCase()}</Button>)}</div><p className="mt-2 text-[13px] text-dim">Surfaces are smoothed. Use the voxel volumes above for measurements.</p></section>}
          {!editing && (s.quality.issues.length > 0 || s.warnings.length > 0) && <section className="rounded-lg border border-line bg-panel p-3"><h2 className="font-semibold">Scan limits</h2><ul className="mt-1.5 list-disc space-y-1 pl-4 text-[13px]">{[...s.quality.issues.map((i) => i.text), ...s.warnings].map((t) => <li key={t}>{t}</li>)}</ul></section>}
        </aside>
      </div>
      <p className="text-[13px] text-dim">{flat ? "Shown as uploaded. The software does not know which side is the patient's left." : "Radiological view: the patient's right is on the left of the image. Scroll moves through slices."} Ctrl or ⌘ with scroll zooms, right-drag changes window and level, double-click resets the view.</p>
    </div>
  );
}
