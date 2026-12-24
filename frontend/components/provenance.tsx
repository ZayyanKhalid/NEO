import { Badge } from "./ui";

/** Tells the reader where each piece of output comes from, as required for every demo component. */
export function Provenance({ kind, prepared }: { kind: "live" | "rules" | "retrieved" | "human"; prepared?: boolean }) {
  return <Badge>{{ live: prepared ? "Prepared in advance" : "Live model output", rules: "Fixed rules on recorded facts", retrieved: "Summarised from cited sources", human: "Doctor's decision" }[kind]}</Badge>;
}
