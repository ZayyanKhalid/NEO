"use client";
import clsx from "clsx";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AXES, drawSlice, type P3, type Plane, type Vol } from "@/lib/volume";

export type Tool = "cross" | "window" | "pan" | "ruler" | "note" | "paint" | "erase";
export type MarkItem = { kind: "ruler" | "note"; plane: Plane; points: P3[]; text: string };
export type Look = { center: number; width: number; lesions: boolean; edema: boolean; opacity: number; selected?: number | null; hidden?: Set<number>; heat?: Uint8Array; second?: Uint8Array; signs?: Uint8Array };

type Props = {
  plane: Plane; vol: Vol; spacing: P3; mask?: Uint8Array; rev: number; look: Look; pos: P3; onPos: (p: P3) => void; onWindow: (center: number, width: number) => void;
  tool: Tool; marks: MarkItem[]; onMark: (m: MarkItem) => void; onPaint: (p: P3, plane: Plane, erase: boolean) => void; onPaintEnd?: () => void; scale: number; title: string; className?: string; brush?: number;
};

/** One orthogonal slice. All positions are voxel coordinates of the loaded volume. */
export function Slice({ plane, vol, spacing, mask, rev, look, pos, onPos, onWindow, tool, marks, onMark, onPaint, onPaintEnd, scale, title, className, brush = 4 }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const cv = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState({ zoom: 1, x: 0, y: 0 });
  const [draft, setDraft] = useState<P3[] | null>(null);
  const drag = useRef<{ x: number; y: number; mode: Tool; c: number; w: number; vx: number; vy: number; last?: P3 } | null>(null);
  const a = AXES[plane], W = vol.dims[a.h], H = vol.dims[a.v], N = vol.dims[a.n];
  const mmW = W * spacing[a.h], mmH = H * spacing[a.v];
  const fit = size.w ? Math.min(size.w / mmW, size.h / mmH) * 0.97 : 0;
  const k = fit * view.zoom, left = (size.w - mmW * k) / 2 + view.x, top = (size.h - mmH * k) / 2 + view.y;

  useLayoutEffect(() => {
    const el = box.current!;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const buf = useMemo(() => {
    if (typeof document === "undefined") return null;
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const g = c.getContext("2d")!;
    return { c, g, img: g.createImageData(W, H) };
  }, [W, H]);

  const n = Math.round(pos[a.n]);
  useEffect(() => {
    const c = cv.current;
    if (!c || !buf || !size.w) return;
    const id = requestAnimationFrame(() => {
      const p: P3 = [0, 0, 0];
      p[a.n] = n;
      drawSlice(buf.img, plane, p, vol, { ...look, mask });
      buf.g.putImageData(buf.img, 0, 0);
      const r = Math.min(devicePixelRatio || 1, 2);
      c.width = size.w * r; c.height = size.h * r;
      const g = c.getContext("2d")!;
      g.fillStyle = "#000";
      g.fillRect(0, 0, c.width, c.height);
      g.imageSmoothingEnabled = k < 6;
      g.imageSmoothingQuality = "high";
      g.drawImage(buf.c, left * r, top * r, mmW * k * r, mmH * k * r);
    });
    return () => cancelAnimationFrame(id);
  }, [a.n, buf, k, left, look, mask, mmH, mmW, n, plane, rev, size, top, vol]);

  /** Voxel position to pixel position on screen; voxel centres are at +0.5. */
  const toPx = useCallback((p: P3) => {
    const h = a.flipH ? W - 1 - p[a.h] : p[a.h], v = a.flipV ? H - 1 - p[a.v] : p[a.v];
    return [left + (h + 0.5) * spacing[a.h] * k, top + (v + 0.5) * spacing[a.v] * k] as const;
  }, [a, W, H, left, top, k, spacing]);
  const toVox = (e: { clientX: number; clientY: number }): P3 => {
    const b = box.current!.getBoundingClientRect();
    const clamp = (x: number, m: number) => Math.min(Math.max(x, 0), m - 1);
    const h = clamp((e.clientX - b.left - left) / (k * spacing[a.h]) - 0.5, W), v = clamp((e.clientY - b.top - top) / (k * spacing[a.v]) - 0.5, H);
    const p: P3 = [...pos];
    p[a.h] = a.flipH ? W - 1 - h : h;
    p[a.v] = a.flipV ? H - 1 - v : v;
    p[a.n] = n;
    return p;
  };
  const step = useCallback((d: number) => { const p: P3 = [...pos]; p[a.n] = Math.min(Math.max(n + d, 0), N - 1); onPos(p); }, [pos, a.n, n, N, onPos]);

  useEffect(() => { // non-passive so the page does not scroll while moving through slices
    const el = box.current!;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) setView((v) => ({ ...v, zoom: Math.min(Math.max(v.zoom * Math.exp(-e.deltaY / 200), 0.5), 12) }));
      else if (Math.abs(e.deltaY) > 0.5) step(e.deltaY > 0 ? -1 : 1);
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [step]);

  const down = (e: React.PointerEvent) => {
    if ((e.target as HTMLElement).closest("[data-ui]")) return;
    box.current!.setPointerCapture(e.pointerId);
    const mode: Tool = e.button === 2 ? "window" : e.button === 1 ? "pan" : tool;
    drag.current = { x: e.clientX, y: e.clientY, mode, c: look.center, w: look.width, vx: view.x, vy: view.y };
    const p = toVox(e);
    if (mode === "cross") onPos(p.map(Math.round) as P3);
    if (mode === "ruler") setDraft([p, p]);
    if (mode === "note") onMark({ kind: "note", plane, points: [p], text: "" });
    if (mode === "paint" || mode === "erase") onPaint(p, plane, mode === "erase");
  };
  const move = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (d.mode === "window") onWindow(Math.min(Math.max(d.c + dy * 0.6, 0), 255), Math.min(Math.max(d.w + dx, 4), 400));
    if (d.mode === "pan") setView((v) => ({ ...v, x: d.vx + dx, y: d.vy + dy }));
    if (d.mode === "cross") onPos(toVox(e).map(Math.round) as P3);
    if (d.mode === "ruler") { const p = toVox(e); setDraft((o) => o && [o[0], p]); }
    if (d.mode === "paint" || d.mode === "erase") onPaint(toVox(e), plane, d.mode === "erase");
  };
  const up = () => {
    if (drag.current?.mode === "ruler" && draft && length(draft, spacing) > 1) onMark({ kind: "ruler", plane, points: draft, text: "" });
    if (drag.current?.mode === "paint" || drag.current?.mode === "erase") onPaintEnd?.();
    setDraft(null);
    drag.current = null;
  };
  const [cx, cy] = toPx(pos);
  const here = marks.filter((m) => m.plane === plane && Math.abs(m.points[0][a.n] - n) < 0.75);
  const shown = draft ? [...here, { kind: "ruler" as const, plane, points: draft, text: "" }] : here;
  const cursor = { cross: "crosshair", window: "ns-resize", pan: "grab", ruler: "crosshair", note: "copy", paint: "cell", erase: "cell" }[tool];
  const edge = "pointer-events-none absolute text-[13px] font-medium text-white/80 [text-shadow:0_0_3px_#000]";

  return (
    <div ref={box} tabIndex={0} role="group" aria-label={`${title} slice`} aria-describedby={`${plane}-help`} onContextMenu={(e) => e.preventDefault()} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      onDoubleClick={() => setView({ zoom: 1, x: 0, y: 0 })} style={{ cursor }} className={clsx("relative touch-none overflow-hidden bg-black select-none focus-visible:outline-offset-[-2px]", className)}
      onKeyDown={(e) => {
        const f = { ArrowUp: () => step(1), ArrowDown: () => step(-1), PageUp: () => step(10), PageDown: () => step(-10), "+": () => setView((v) => ({ ...v, zoom: Math.min(v.zoom * 1.25, 12) })), "=": () => setView((v) => ({ ...v, zoom: Math.min(v.zoom * 1.25, 12) })), "-": () => setView((v) => ({ ...v, zoom: Math.max(v.zoom / 1.25, 0.5) })), "0": () => setView({ zoom: 1, x: 0, y: 0 }) }[e.key];
        if (f) { e.preventDefault(); f(); }
      }}>
      <span id={`${plane}-help`} className="sr-only">Up and down arrows change the slice. Plus and minus zoom. Zero resets.</span>
      <canvas ref={cv} className="absolute inset-0 size-full" />
      <svg className="pointer-events-none absolute inset-0 size-full" aria-hidden>
        {plane !== "image" && <g stroke="#3fd0c6" strokeOpacity=".65" strokeWidth="1"><path d={`M${cx} 0V${cy - 9}M${cx} ${cy + 9}V${size.h}M0 ${cy}H${cx - 9}M${cx + 9} ${cy}H${size.w}`} /></g>}
        {shown.map((m, i) => {
          const p = m.points.map(toPx);
          const label = m.kind === "ruler" ? `${length(m.points, spacing).toFixed(1)} ${plane === "image" ? "px" : "mm"}` : m.text;
          const [lx, ly] = p[p.length - 1];
          return <g key={i} stroke="#ffd65c" fill="#ffd65c">{m.kind === "ruler" ? <><line x1={p[0][0]} y1={p[0][1]} x2={lx} y2={ly} strokeWidth="1.5" /><circle cx={p[0][0]} cy={p[0][1]} r="2.5" /></> : null}<circle cx={lx} cy={ly} r="2.5" /><text x={lx + 7} y={ly - 5} fontSize="13" stroke="#000" strokeWidth="3" paintOrder="stroke" className="num">{label}</text></g>;
        })}
        {(tool === "paint" || tool === "erase") && <circle cx={cx} cy={cy} r={(brush / 2) * k} fill="none" stroke="#fff" strokeDasharray="3 3" />}
      </svg>
      <span className={`${edge} left-1.5 top-1/2 -translate-y-1/2`}>{a.labels[0]}</span><span className={`${edge} right-1.5 top-1/2 -translate-y-1/2`}>{a.labels[1]}</span>
      <span className={`${edge} left-1/2 top-1 -translate-x-1/2`}>{a.labels[2]}</span><span className={`${edge} bottom-8 left-1/2 -translate-x-1/2`}>{a.labels[3]}</span>
      <span className={`${edge} left-2 top-1.5`}>{title}</span>
      {N > 1 && <div data-ui className="absolute inset-x-2 bottom-1 flex items-center gap-2 text-[13px] text-white/85">
        <input type="range" aria-label={`${title} slice number`} min={0} max={N - 1} value={n} onChange={(e) => step(+e.target.value - n)} aria-valuetext={`Slice ${n + 1} of ${N}`} className="h-6 min-w-0 flex-1 accent-[#1fa79f]" /><span className="num w-16 text-right">{Math.round((n + 0.5) * scale)}/{Math.round(N * scale)}</span></div>}
    </div>
  );
}

export function length(p: P3[], s: P3) { return Math.hypot(...[0, 1, 2].map((i) => (p[0][i] - p[1][i]) * s[i])); }
