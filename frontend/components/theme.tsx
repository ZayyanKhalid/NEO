"use client";
import { Moon, Sun } from "lucide-react";

export function ThemeButton({ className }: { className?: string }) {
  const flip = () => {
    const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("theme", t); } catch {}
  };
  return <button type="button" onClick={flip} className={className} aria-label="Switch between light and dark theme"><Sun size={17} aria-hidden className="hidden dark:block" /><Moon size={17} aria-hidden className="dark:hidden" /></button>;
}
