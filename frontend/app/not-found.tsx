import { LinkButton } from "@/components/ui";
export default function NotFound() { return <main className="mx-auto max-w-lg p-8"><h1 className="text-2xl font-semibold">This page does not exist</h1><p className="mt-2 mb-5 text-dim">The link may be old, or the record may have been deleted.</p><LinkButton href="/dashboard">Go to the dashboard</LinkButton></main>; }
