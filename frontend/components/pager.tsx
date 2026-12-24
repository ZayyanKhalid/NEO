import { Button } from "./ui";

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (p: number) => void }) {
  if (total <= size) return null;
  return <div className="flex items-center justify-end gap-2 px-4 py-2.5 text-sm"><span className="num text-dim">{(page - 1) * size + 1} to {Math.min(page * size, total)} of {total}</span><Button small kind="secondary" disabled={page === 1} onClick={() => onPage(page - 1)}>Previous</Button><Button small kind="secondary" disabled={page * size >= total} onClick={() => onPage(page + 1)}>Next</Button></div>;
}
