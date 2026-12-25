import { defineConfig } from "@playwright/test";

const api = "http://127.0.0.1:8010", web = "http://127.0.0.1:3010";
const py = process.env.PYTHON ?? (process.env.CI ? "python" : "../.venv/bin/python");

const slow = process.env.CI ? 4 : 1; // no graphics chip there, so an analysis takes longer

/** Starts its own server with a throwaway data folder, so tests never touch your data. */
export default defineConfig({
  testDir: "e2e", timeout: 180_000 * slow, expect: { timeout: 20_000 * slow }, workers: process.env.CI ? 1 : 3, fullyParallel: true, retries: 0, reporter: [["list"], ["html", { open: "never" }], ...(process.env.CI ? [["github"] as const] : [])],
  use: { contextOptions: { reducedMotion: "reduce" }, actionTimeout: 30_000 * slow, baseURL: web, viewport: { width: 1440, height: 900 }, trace: "retain-on-failure", acceptDownloads: true, launchOptions: { ...(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {}), args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] } },
  webServer: [
    { command: `${py} e2e/server.py`, url: `${api}/api/health`, timeout: 300_000 * slow, reuseExistingServer: false },
    { command: `npm run build && node e2e/web.mjs`, url: web, timeout: 180_000, reuseExistingServer: false, env: { BACKEND_URL: api, PORT: "3010", HOSTNAME: "127.0.0.1" } },
  ],
});
