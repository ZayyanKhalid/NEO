"""Builds NEO.zip without private or generated files: python scripts/package.py [output.zip]"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".venv", "node_modules", ".next", "data", ".claude", "__pycache__", ".pytest_cache", ".ruff_cache", "test-results", "playwright-report", ".git"}
SECRET = {".env", ".env.local", "secrets.env"}

out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT.parent / "NEO.zip")
n = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if p.is_dir() or SKIP & set(rel.parts) or p.name in SECRET or p.suffix in {".key", ".pem", ".db", ".tsbuildinfo"} or p.name in {".DS_Store", ".registry.lock"} or p.name.endswith(".last.pt"):
            continue
        z.write(p, Path("NEO") / rel)  # keeps the executable bit on scripts
        n += 1
print(f"{out}: {n} files, {out.stat().st_size / 1e6:.1f} MB")
