import type { Lesion } from "@/lib/types";

export function LesionFacts({ l }: { l: Lesion }) {
  const u = l.uncertainty, f = l.features;
  return (
    <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[13px]">
      {([...(f.picture ? [["Share of the head shown", `${(f.share_pct ?? 0).toFixed(1)}%`], ["Real size", "Unknown, a picture has no scale"]] : [["Volume", `${l.volume_ml.toFixed(2)} mL`], ["Longest diameter", `${l.max_diameter_mm.toFixed(1)} mm`], ["Extent", l.extent_mm?.map((x) => x.toFixed(0)).join(" × ") + " mm"]]),
        f.rim_to_core != null && ["Rim-to-core signal", `${f.rim_to_core.toFixed(2)}${f.ring_like ? ", ring-like" : ""}`],
        u.mean_score != null && ["Mean model score", `${u.mean_score.toFixed(2)} (not a chance of tumour)`], u.pass_std != null && ["Spread between passes", u.pass_std.toFixed(3)], u.second_model_dice != null && ["Second-model overlap", `Dice ${u.second_model_dice.toFixed(2)}`]].filter(Boolean) as [string, string][])
        .map(([k, v]) => <div key={k} className="contents"><dt className="text-dim">{k}</dt><dd className="num">{v}</dd></div>)}
    </dl>
  );
}
