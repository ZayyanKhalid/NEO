"use client";
import { OrbitControls, PerspectiveCamera } from "@react-three/drei";
import { Canvas, type ThreeEvent, useFrame, useThree } from "@react-three/fiber";
import clsx from "clsx";
import { Maximize2, RotateCcw, Ruler } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { OrbitControls as Controls } from "three-stdlib";
import { raw } from "@/lib/api";

export type Part = { name: string; geo: THREE.BufferGeometry };
export type Layers = { brain: boolean; lesions: boolean; edema: boolean };
type V3 = [number, number, number];
/** Patient space is RAS in millimetres. three.js is y-up, so superior becomes +y and anterior becomes +z. */
const VIEWS: Record<string, { dir: V3; label: string }> = {
  front: { dir: [0, 0, 1], label: "Front" }, back: { dir: [0, 0, -1], label: "Back" }, right: { dir: [-1, 0, 0], label: "Right" }, left: { dir: [1, 0, 0], label: "Left" }, top: { dir: [0, 1, 0.001], label: "Top" }, bottom: { dir: [0, -1, 0.001], label: "Below" },
};
const swap = new THREE.Matrix4().set(-1, 0, 0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 1);

export async function loadParts(url: string, authed = true): Promise<Part[]> {
  const buf = await (authed ? await raw(url) : await fetch(url)).arrayBuffer();
  const g = await new GLTFLoader().parseAsync(buf, "");
  const out: Part[] = [];
  g.scene.updateMatrixWorld(true);
  g.scene.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return;
    const geo = (o.geometry as THREE.BufferGeometry).clone().applyMatrix4(o.matrixWorld).applyMatrix4(swap);
    geo.computeVertexNormals();
    let p: THREE.Object3D | null = o, name = o.name;
    while (p && !/^(brain|edema|lesion_\d+)/.test(name)) { p = p.parent; name = p?.name ?? ""; }
    out.push({ name: /^(brain|edema|lesion_\d+)/.exec(name)?.[0] ?? "brain", geo });
  });
  return out;
}

export type Cam = { dir: V3; up: V3; dist: number; id: string } | null;
type SceneP = {
  parts: Part[]; layers: Layers; opacity: number; selected?: number | null; hidden?: Set<number>; onSelect?: (n: number) => void; clip: { axis: "x" | "y" | "z" | "none"; at: number }; view: { name: string; n: number };
  measuring: boolean; onMeasure: (mm: number | null) => void; id: string; camRef?: React.RefObject<Cam>; spin?: boolean;
};

function Scene({ parts, layers, opacity, selected, hidden, onSelect, clip, view, measuring, onMeasure, id, camRef, spin }: SceneP) {
  const { camera } = useThree();
  const ctl = useRef<Controls>(null);
  const [pts, setPts] = useState<THREE.Vector3[]>([]);
  const box = useMemo(() => { const b = new THREE.Box3(); parts.forEach((p) => { p.geo.computeBoundingBox(); b.union(p.geo.boundingBox!); }); return b; }, [parts]);
  const mid = useMemo(() => box.getCenter(new THREE.Vector3()), [box]);
  const radius = useMemo(() => box.getSize(new THREE.Vector3()).length() / 2 || 100, [box]);
  const planes = useMemo(() => {
    if (clip.axis === "none") return [];
    const axis = { x: 0, y: 2, z: 1 }[clip.axis]; // patient axis to scene axis
    const n = new THREE.Vector3().setComponent(axis, -1); // keeps everything below the cut
    const lo = box.min.getComponent(axis), hi = box.max.getComponent(axis);
    return [new THREE.Plane(n, lo + clip.at * (hi - lo))];
  }, [clip, box]);
  useEffect(() => {
    const v = VIEWS[view.name];
    const d = v ? new THREE.Vector3(...v.dir) : new THREE.Vector3(0.75, 0.45, 1).normalize();
    camera.position.copy(mid).addScaledVector(d, radius * 2.7);
    camera.up.set(0, 1, 0);
    if (ctl.current) { ctl.current.target.copy(mid); ctl.current.update(); }
  }, [view, mid, radius, camera]);
  useFrame(() => {
    const s = camRef?.current;
    const c = ctl.current;
    if (!s || !c || s.id === id) return;
    camera.position.copy(c.target).addScaledVector(new THREE.Vector3(...s.dir), s.dist);
    camera.lookAt(c.target);
  });
  const publish = () => {
    if (!camRef || !ctl.current) return;
    const d = camera.position.clone().sub(ctl.current.target);
    camRef.current = { dir: d.clone().normalize().toArray(), up: [0, 1, 0], dist: d.length(), id };
  };
  const pick = (e: ThreeEvent<MouseEvent>, n: number | null) => {
    if (planes.length && planes[0].distanceToPoint(e.point) < 0) return;
    if (measuring) {
      e.stopPropagation();
      const next = pts.length === 2 ? [e.point.clone()] : [...pts, e.point.clone()];
      setPts(next);
      onMeasure(next.length === 2 ? next[0].distanceTo(next[1]) : null);
    } else if (n !== null && e.delta < 4) { e.stopPropagation(); onSelect?.(n); }
  };
  const line = useMemo(() => new THREE.BufferGeometry().setFromPoints(pts), [pts]);
  return (
    <>
      <PerspectiveCamera makeDefault fov={32} near={1} far={radius * 12} />
      <ambientLight intensity={0.75} /><directionalLight position={[200, 300, 400]} intensity={1.7} /><directionalLight position={[-300, 100, -300]} intensity={0.8} />
      {parts.map((p) => {
        const n = p.name.startsWith("lesion_") ? +p.name.slice(7) : null;
        const kind = n !== null ? "lesions" : (p.name as "brain" | "edema");
        if (!layers[kind] || (n !== null && hidden?.has(n))) return null;
        const see = kind === "brain" ? opacity : kind === "edema" ? 0.42 : 1;
        return (
          <mesh key={p.name} geometry={p.geo} renderOrder={kind === "lesions" ? 1 : kind === "edema" ? 2 : 3} onClick={(e) => pick(e, n)}>
            <meshStandardMaterial key={`${see < 1}`} color={kind === "brain" ? "#aeb9c3" : kind === "edema" ? "#f0963c" : n === selected ? "#ff5a4f" : "#d83a3a"} emissive={n !== null && n === selected ? "#7a1710" : "#000"} roughness={0.75} transparent={see < 1} opacity={see} depthWrite={see === 1} side={planes.length ? THREE.DoubleSide : THREE.FrontSide} clippingPlanes={planes} />
          </mesh>
        );
      })}
      {measuring && pts.map((p, i) => <mesh key={i} position={p} renderOrder={9}><sphereGeometry args={[1.6, 16, 12]} /><meshBasicMaterial color="#ffd65c" depthTest={false} transparent /></mesh>)}
      {measuring && pts.length === 2 && <lineSegments geometry={line} renderOrder={9}><lineBasicMaterial color="#ffd65c" depthTest={false} transparent /></lineSegments>}
      <OrbitControls ref={ctl} makeDefault enableDamping={false} minDistance={radius * 0.5} maxDistance={radius * 6} onChange={publish} onStart={() => { if (camRef) camRef.current = { ...(camRef.current ?? { dir: [0, 0, 1], up: [0, 1, 0], dist: radius * 2.7 }), id }; }} autoRotate={spin} autoRotateSpeed={0.7} />
      <Compass />
    </>
  );
}

/** Keeps patient direction labels in step with the camera. */
function Compass() {
  const { camera, gl } = useThree();
  const els = useRef<Record<string, HTMLSpanElement>>({});
  useEffect(() => {
    const host = gl.domElement.parentElement!;
    const box = document.createElement("div");
    box.className = "pointer-events-none absolute bottom-3 left-3 size-20 text-[13px] font-medium text-white/85";
    box.setAttribute("aria-hidden", "true");
    for (const t of ["R", "L", "A", "P", "S", "I"]) { const s = document.createElement("span"); s.textContent = t; s.style.cssText = "position:absolute;left:50%;top:50%"; box.append(s); els.current[t] = s; }
    host.append(box);
    return () => box.remove();
  }, [gl]);
  useFrame(() => {
    const q = camera.quaternion.clone().invert();
    const put = (t: string, v: V3) => { const p = new THREE.Vector3(...v).applyQuaternion(q); const s = els.current[t]; if (s) { s.style.transform = `translate(calc(-50% + ${p.x * 32}px), calc(-50% + ${-p.y * 32}px))`; s.style.opacity = String(0.35 + 0.65 * Math.max(0, (p.z + 1) / 2)); } };
    put("R", [-1, 0, 0]); put("L", [1, 0, 0]); put("A", [0, 0, 1]); put("P", [0, 0, -1]); put("S", [0, 1, 0]); put("I", [0, -1, 0]);
  });
  return null;
}

type Props = { parts: Part[]; selected?: number | null; hidden?: Set<number>; onSelect?: (n: number) => void; className?: string; title?: string; id?: string; camRef?: React.RefObject<Cam>; minimal?: boolean };
export default function Brain3D({ parts, selected, hidden, onSelect, className, title = "3D", id = "a", camRef, minimal }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [layers, setLayers] = useState<Layers>({ brain: true, lesions: true, edema: true });
  const [opacity, setOpacity] = useState(0.28);
  const [clip, setClip] = useState<SceneP["clip"]>({ axis: "none", at: 0.5 });
  const [view, setView] = useState({ name: "home", n: 0 });
  const [measuring, setMeasuring] = useState(false);
  const [mm, setMm] = useState<number | null>(null);
  const has = (k: string) => parts.some((p) => p.name.startsWith(k));
  const b = "rounded px-1.5 min-h-7 text-[13px] text-white/85 hover:bg-white/15 inline-flex items-center gap-1.5";
  return (
    <div ref={box} className={clsx("relative isolate flex min-w-0 flex-col bg-[#060d13] text-white", className)}>
      <div className="relative min-h-0 flex-1" role="img" aria-label={`${title}: ${parts.length} surfaces. Drag to rotate, scroll to zoom, right-drag to pan.`}>
        <Canvas dpr={[1, 2]} gl={{ antialias: true, preserveDrawingBuffer: true }} onCreated={({ gl }) => { gl.localClippingEnabled = true; }}><Scene {...{ parts, layers, opacity, selected, hidden, onSelect, clip, view, measuring, id, camRef }} onMeasure={setMm} /></Canvas>
        {title && <span className="pointer-events-none absolute left-2 top-1.5 text-[13px] font-medium text-white/80">{title}</span>}
        {measuring && <p className="absolute left-1/2 top-2 -translate-x-1/2 rounded bg-black/70 px-2 py-1 text-[13px]" role="status">{mm === null ? "Click two points on a surface" : <span className="num">{mm.toFixed(1)} mm in a straight line</span>}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 border-t border-white/10 px-2 py-1.5 text-[13px]">
        {(["brain", "lesions", "edema"] as const).filter((k) => has(k === "lesions" ? "lesion" : k)).map((k) => (
          <label key={k} className={b}><input type="checkbox" checked={layers[k]} onChange={() => setLayers({ ...layers, [k]: !layers[k] })} className="accent-[#1fa79f]" /><i className="size-2.5 rounded-sm" style={{ background: { brain: "#aeb9c3", lesions: "#d83a3a", edema: "#f0963c" }[k] }} aria-hidden />{{ brain: "Brain", lesions: "Tumour", edema: "Swelling" }[k]}</label>))}
        <label className={b}>Brain opacity<input type="range" min={0.05} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(+e.target.value)} className="w-20 accent-[#1fa79f]" /></label>
        {!minimal && <>
          <label className={b}>View<select value="" onChange={(e) => setView({ name: e.target.value, n: view.n + 1 })} className="rounded bg-white/10 px-1 py-0.5 text-white [&>option]:text-black"><option value="" disabled>Choose</option>{Object.entries(VIEWS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select></label>
          <label className={b}>Clip<select value={clip.axis} onChange={(e) => setClip({ ...clip, axis: e.target.value as typeof clip.axis })} className="rounded bg-white/10 px-1 py-0.5 text-white [&>option]:text-black"><option value="none">Off</option><option value="x">Sagittal</option><option value="y">Coronal</option><option value="z">Axial</option></select></label>
          {clip.axis !== "none" && <input type="range" aria-label="Clip position" min={0.02} max={1} step={0.01} value={clip.at} onChange={(e) => setClip({ ...clip, at: +e.target.value })} className="w-24 accent-[#1fa79f]" />}
          <button type="button" className={clsx(b, measuring && "bg-white/20")} aria-pressed={measuring} onClick={() => { setMeasuring(!measuring); setMm(null); }}><Ruler size={14} aria-hidden />Measure</button>
        </>}
        <button type="button" className={b} onClick={() => setView({ name: "home", n: view.n + 1 })}><RotateCcw size={14} aria-hidden />Reset</button>
        <button type="button" className={b} aria-label="Full screen" onClick={() => (document.fullscreenElement ? document.exitFullscreen() : box.current?.requestFullscreen())}><Maximize2 size={14} aria-hidden /></button>
      </div>
    </div>
  );
}
