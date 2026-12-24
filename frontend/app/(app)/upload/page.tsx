import type { Metadata } from "next";
import { Suspense } from "react";
import { UploadForm } from "./form";

export const metadata: Metadata = { title: "Upload scan" };
export default function Page() { return <Suspense><UploadForm /></Suspense>; }
