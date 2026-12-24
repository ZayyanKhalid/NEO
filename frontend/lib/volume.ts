import { raw } from "./api";

export type Vol = { data: Uint8Array; dims: [number, number, number]; range: [number, number] };
export type Plane = "axial" | "coronal" | "sagittal" | "image";
export type P3 = [number, number, number];

export async function loadVolume(path: string, signal?: AbortSignal, onProgress?: (bytes: number) => void): Promise<Vol> {
  const r = await raw(path, { signal });
  const parts: Uint8Array[] = [];
  let n = 0;
  const rd = r.body!.getReader();
  for (;;) {
    const { value, done } = await rd.read();
    if (done) break;
    parts.push(value);
    n += value.length;
    onProgress?.(n);
  }
  const data = new Uint8Array(n);
  let o = 0;
  for (const p of parts) { data.set(p, o); o += p.length; }
  const d = r.headers.get("X-Dims")!.split(",").map(Number);
  const range = (r.headers.get("X-Range") ?? "0,255").split(",").map(Number) as [number, number];
  return { data, dims: [d[0], d[1], d[2] ?? 1], range };
}

/**
 * Volumes are stored RAS+, x fastest. Slices follow radiological convention: the patient's right is on the left of the
 * image, anterior is up on axial slices and left on sagittal slices. A plain 2D image is stored as rows by columns.
 */
export const AXES: Record<Plane, { h: number; v: number; n: number; flipH: boolean; flipV: boolean; labels: [string, string, string, string] }> = {
  axial: { h: 0, v: 1, n: 2, flipH: true, flipV: true, labels: ["R", "L", "A", "P"] },
  coronal: { h: 0, v: 2, n: 1, flipH: true, flipV: true, labels: ["R", "L", "S", "I"] },
  sagittal: { h: 1, v: 2, n: 0, flipH: true, flipV: true, labels: ["A", "P", "S", "I"] },
  image: { h: 1, v: 0, n: 2, flipH: false, flipV: false, labels: ["", "", "", ""] },
};

export const COLORS: Record<number, [number, number, number]> = { 1: [232, 64, 64], 200: [244, 154, 64] };

/** Tumour detail overlay: 1 enhancing part, 2 dark centre inside it. */
export const SIGN_COLORS: Record<number, [number, number, number]> = { 1: [70, 190, 235], 2: [222, 96, 214] };

/** Draws one slice at voxel resolution. */
export function drawSlice(img: ImageData, plane: Plane, pos: P3, vol: Vol, o: { center: number; width: number; mask?: Uint8Array; lesions: boolean; edema: boolean; opacity: number; selected?: number | null; hidden?: Set<number>; heat?: Uint8Array; second?: Uint8Array; signs?: Uint8Array }) {
  const a = AXES[plane], d = vol.dims, W = d[a.h], H = d[a.v];
  const stride = [1, d[0], d[0] * d[1]];
  const base = Math.min(Math.max(Math.round(pos[a.n]), 0), d[a.n] - 1) * stride[a.n];
  const lo = o.center - o.width / 2, k = 255 / Math.max(o.width, 1);
  const px = img.data, outline = !!(o.heat || o.second || o.signs);
  for (let y = 0; y < H; y++) {
    const row = base + (a.flipV ? H - 1 - y : y) * stride[a.v];
    for (let x = 0; x < W; x++) {
      const i = row + (a.flipH ? W - 1 - x : x) * stride[a.h];
      let r = (vol.data[i] - lo) * k, g = r, b = r;
      const mix = (c: readonly number[], t: number) => { r += (c[0] - r) * t; g += (c[1] - g) * t; b += (c[2] - b) * t; };
      r = g = b = r < 0 ? 0 : r > 255 ? 255 : r;
      if (o.heat && o.heat[i] > 24) mix([255, 236 - o.heat[i] * 0.75, 40], (o.heat[i] / 255) * o.opacity);
      if (o.second && o.second[i] >= 128) mix([84, 160, 255], o.opacity * 0.8);
      if (o.signs && SIGN_COLORS[o.signs[i]]) mix(SIGN_COLORS[o.signs[i]], o.opacity);
      const m = o.mask ? o.mask[i] : 0;
      if (m === 200 ? o.edema : m > 0 && o.lesions && !o.hidden?.has(m)) {
        // with another overlay on, masks become outlines so both can be read
        const M = o.mask!, sh = stride[a.h], sv = stride[a.v];
        const edge = outline && x > 0 && x < W - 1 && y > 0 && y < H - 1 && (M[i - sh] !== m || M[i + sh] !== m || M[i - sv] !== m || M[i + sv] !== m);
        if (!outline || edge) mix(COLORS[m === 200 ? 200 : 1], outline ? 0.9 : m === o.selected ? Math.min(1, o.opacity + 0.3) : o.opacity);
      }
      const p = (y * W + x) * 4;
      px[p] = r; px[p + 1] = g; px[p + 2] = b; px[p + 3] = 255;
    }
  }
}

export async function gzip(d: Uint8Array): Promise<Blob> {
  const s = new Blob([d as Uint8Array<ArrayBuffer>]).stream().pipeThrough(new CompressionStream("gzip"));
  return new Response(s).blob();
}

/** Paints a disc of `size` mm on one slice, in place. Returns nothing; callers bump a revision to redraw. */
export function paintDisc(mask: Uint8Array, dims: P3, spacing: P3, plane: Plane, p: P3, size: number, value: number) {
  const r = size / 2, ax = AXES[plane].n, c = p.map((v, i) => (i === ax ? Math.round(v) : v));
  const lo = c.map((v, i) => (i === ax ? v : Math.max(0, Math.floor(v - r / spacing[i])))), hi = c.map((v, i) => (i === ax ? v : Math.min(dims[i] - 1, Math.ceil(v + r / spacing[i]))));
  for (let z = lo[2]; z <= hi[2]; z++) for (let y = lo[1]; y <= hi[1]; y++) for (let x = lo[0]; x <= hi[0]; x++) {
    if (Math.hypot(...[x, y, z].map((v, i) => (v - c[i]) * spacing[i])) <= Math.max(r, 0.5 * Math.min(...spacing))) mask[x + dims[0] * (y + dims[1] * z)] = value;
  }
}
export const restore = (mask: Uint8Array, from: Uint8Array) => mask.set(from);
