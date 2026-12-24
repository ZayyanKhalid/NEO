// Runs the production build the way the container does.
import { cpSync } from "node:fs";
cpSync(".next/static", ".next/standalone/.next/static", { recursive: true });
cpSync("public", ".next/standalone/public", { recursive: true });
await import("../.next/standalone/server.js");
