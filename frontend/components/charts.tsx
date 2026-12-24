"use client";
import { Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const tick = { fill: "var(--dim)", fontSize: 13 };
const box = { background: "var(--panel)", border: "1px solid var(--line)", borderRadius: 6, color: "var(--ink)", fontSize: 13 };

export function DayBars({ values }: { values: number[] }) {
  const today = new Date();
  const data = values.map((n, i) => { const d = new Date(today); d.setDate(d.getDate() - (values.length - 1 - i)); return { day: d.toLocaleDateString(undefined, { day: "numeric", month: "short" }), n }; });
  return (
    <figure>
      <div className="h-44" aria-hidden><ResponsiveContainer><BarChart accessibilityLayer={false} data={data} margin={{ top: 8, right: 4, bottom: 0, left: -24 }} barCategoryGap={3}>
        <CartesianGrid vertical={false} stroke="var(--line)" /><XAxis dataKey="day" tick={tick} tickLine={false} axisLine={{ stroke: "var(--line)" }} interval="preserveStartEnd" minTickGap={24} /><YAxis allowDecimals={false} tick={tick} tickLine={false} axisLine={false} />
        <Tooltip contentStyle={box} itemStyle={{ color: "var(--ink)" }} cursor={{ fill: "var(--sunk)" }} formatter={(v) => [`${v}`, "Analyses"]} /><Bar dataKey="n" fill="var(--chart)" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
      </BarChart></ResponsiveContainer></div>
      <figcaption className="sr-only">Analyses started per day: {data.map((d) => `${d.day} ${d.n}`).join(", ")}</figcaption>
    </figure>
  );
}

/** One measure per chart, so volume and diameter never share an axis. */
export function TrendLine({ data, unit, name }: { data: { date: string; value: number }[]; unit: string; name: string }) {
  return (
    <figure>
      <div className="h-56" aria-hidden><ResponsiveContainer><LineChart accessibilityLayer={false} data={data} margin={{ top: 24, right: 28, bottom: 0, left: -12 }}>
        <CartesianGrid vertical={false} stroke="var(--line)" /><XAxis dataKey="date" tick={tick} tickLine={false} axisLine={{ stroke: "var(--line)" }} padding={{ left: 28, right: 28 }} /><YAxis tick={tick} tickLine={false} axisLine={false} domain={[0, "auto"]} />
        <Tooltip contentStyle={box} itemStyle={{ color: "var(--ink)" }} formatter={(v) => [`${Number(v).toFixed(2)} ${unit}`, name]} />
        <Line dataKey="value" stroke="var(--chart)" strokeWidth={2} dot={{ r: 4, fill: "var(--chart)", stroke: "var(--panel)", strokeWidth: 2 }} activeDot={{ r: 6 }} isAnimationActive={false}><LabelList dataKey="value" position="top" offset={10} formatter={(v) => Number(v).toFixed(1)} style={{ fill: "var(--ink)", fontSize: 13 }} /></Line>
      </LineChart></ResponsiveContainer></div>
      <figcaption className="sr-only">{name}: {data.map((d) => `${d.date} ${d.value.toFixed(2)} ${unit}`).join(", ")}</figcaption>
    </figure>
  );
}
