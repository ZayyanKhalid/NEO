"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import type { Part } from "./brain3d";
import { Loading } from "./ui";

export const Brain3D = dynamic(() => import("./brain3d"), { ssr: false, loading: () => <Loading label="Loading the 3D viewer" /> });

/** Loads the reconstruction and re-loads it when the segmentation version changes. */
export function useParts(url: string | null, authed = true) {
  const [s, set] = useState<{ url: string | null; parts?: Part[]; error?: string }>({ url: null });
  useEffect(() => {
    if (!url) return;
    let live = true;
    import("./brain3d").then((m) => m.loadParts(url, authed)).then((parts) => live && set({ url, parts }), (e: Error) => live && set({ url, error: e.message }));
    return () => { live = false; };
  }, [url, authed]);
  return s.url === url ? s : { url };
}
