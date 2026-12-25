"""Seeds a throwaway database through the real workflow, then serves the API for the browser tests."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix="neo-e2e-") as d:
    env = {**os.environ, "NEO_DATA_DIR": d, "NEO_ENV": "demo", "NEO_DATABASE_URL": "", "NEO_MASTER_KEY": "", "NEO_LOGIN_RATE_PER_MINUTE": "1000", "NEO_LLM_PROVIDER": "none",
           "NEO_DICOM_PORT": "11113", "NEO_DICOM_SENDERS": '{"SIMULATED-MRI": "Demo Teaching Hospital"}'}
    subprocess.run([sys.executable, str(ROOT / "demo" / "seed.py")], check=True, env=env)
    subprocess.run([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8010", "--log-level", "warning"], cwd=ROOT / "backend", env=env)
