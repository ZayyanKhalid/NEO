"""One safe way to change ml/checkpoints/registry.json, so that evaluations can run side by side."""
import fcntl
import json
from pathlib import Path

CK = Path(__file__).resolve().parents[2] / "ml" / "checkpoints"


def update(**entries) -> None:
    with open(CK / ".registry.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        p = CK / "registry.json"
        p.write_text(json.dumps({**(json.loads(p.read_text()) if p.exists() else {}), **entries}, indent=1))
