"use client";
import { Brain3D, useParts } from "./lazy3d";

export function Preview({ className }: { className?: string }) {
  const { parts, error } = useParts("/demo-brain.glb", false);
  return parts ? <Brain3D parts={parts} title="" minimal className={className} /> : <div className={`grid place-items-center text-sm text-white/70 ${className}`}>{error ? "The 3D preview could not load. The rest of the page still works." : "Loading the 3D preview"}</div>;
}
