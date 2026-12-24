"use client";
import { Button } from "@/components/ui";
export default function ErrorPage({ reset }: { error: Error; reset: () => void }) { return <main className="mx-auto max-w-lg p-8"><h1 className="text-2xl font-semibold">This page stopped working</h1><p className="mt-2 mb-5 text-dim">Your saved work is safe. Try the page again.</p><Button onClick={reset}>Try again</Button></main>; }
