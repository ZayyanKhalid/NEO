"use client";
import clsx from "clsx";
import { Activity, BookOpen, ClipboardCheck, FileText, LayoutDashboard, LogOut, Menu, ShieldCheck, Upload, User, Users, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ThemeButton } from "@/components/theme";
import { Loading, Mark } from "@/components/ui";
import { home, useSession } from "@/lib/session";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, perm: "case.read" },
  { href: "/cases", label: "Cases", icon: Users, perm: "case.read" },
  { href: "/upload", label: "Upload scan", icon: Upload, perm: "study.upload" },
  { href: "/jobs", label: "Analyses", icon: Activity, perm: "case.read" },
  { href: "/reports", label: "Reports", icon: FileText, perm: "case.read" },
  { href: "/feedback", label: "AI feedback", icon: ClipboardCheck, perm: "case.read" },
  { href: "/guidelines", label: "Guidelines", icon: BookOpen, perm: "kb.read" },
  { href: "/admin", label: "Administration", icon: ShieldCheck, perm: "system.read" },
  { href: "/portal", label: "My care", icon: FileText, perm: "portal.read" },
  { href: "/account", label: "Account", icon: User, perm: null },
];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { user, ready, signOut, can } = useSession();
  const path = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  useEffect(() => { if (ready && !user) router.replace(`/login?next=${encodeURIComponent(path)}`); }, [ready, user, router, path]);
  const title = NAV.find((n) => path.startsWith(n.href))?.label ?? (path.startsWith("/studies") ? "Workstation" : "");
  useEffect(() => { document.title = title ? `${title} | NEO` : "NEO"; }, [title, path]);
  if (!user) return <main className="grid min-h-screen place-items-center"><Loading label="Checking your session" /></main>;
  const here = NAV.find((n) => path.startsWith(n.href));
  const allowed = !here?.perm || can(here.perm);
  const item = "flex min-h-10 w-full items-center gap-2.5 rounded-md px-3 text-sm font-medium";
  return (
    <div className="lg:grid lg:min-h-screen lg:grid-cols-[13.5rem_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-panel focus:p-3">Skip to content</a>
      <aside className="bg-nav text-nav-ink lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <div className="flex items-center justify-between px-4 py-3 lg:py-5">
          <Link href={home(user)} className="flex items-center gap-2 text-[17px] font-semibold text-white"><Mark size={24} />NEO</Link>
          <button type="button" className="rounded p-2 lg:hidden" aria-expanded={open} aria-controls="nav" aria-label={open ? "Close menu" : "Open menu"} onClick={() => setOpen(!open)}>{open ? <X size={20} /> : <Menu size={20} />}</button>
        </div>
        <nav id="nav" aria-label="Main" className={clsx("flex-1 flex-col gap-0.5 px-2 pb-3 lg:flex", open ? "flex" : "hidden")}>
          {NAV.filter((n) => !n.perm || can(n.perm)).map(({ href, label, icon: I }) => {
            const on = path.startsWith(href);
            return <Link key={href} href={href} onClick={() => setOpen(false)} aria-current={on ? "page" : undefined} className={clsx(item, on ? "bg-white/12 text-white" : "text-nav-ink hover:bg-white/7")}><I size={17} aria-hidden />{label}</Link>;
          })}
          <div className="mt-auto space-y-1 pt-4">
            <div className="px-3 text-[13px] leading-snug"><p className="truncate font-medium text-white">{user.name}</p><p className="text-nav-dim">{user.organization.name}</p></div>
            <div className="flex items-center gap-1">
              <button type="button" className={clsx(item, "hover:bg-white/7")} onClick={async () => { await signOut(); router.replace("/login"); }}><LogOut size={17} aria-hidden />Sign out</button>
              <ThemeButton className="grid size-10 shrink-0 place-items-center rounded-md hover:bg-white/7" />
            </div>
          </div>
        </nav>
      </aside>
      <div className="min-w-0">
        <p className="border-b border-line bg-warn-soft px-4 py-1.5 text-[13px] text-ink lg:px-6">Research prototype, not a medical device. Do not use it for patient care.</p>
        <main id="main" className="mx-auto max-w-[100rem] p-4 lg:p-6">{allowed ? children : <div><h1 className="text-2xl font-semibold">Your role cannot open this page</h1><p className="mt-1 text-dim">Ask an administrator if you need access.</p></div>}</main>
      </div>
    </div>
  );
}
