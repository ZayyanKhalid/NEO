"""AES-256-GCM encrypted object storage and keyed derivations."""
import hashlib
import hmac
import os
import re
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings

MAGIC = b"NEO1"


def derive(purpose: str) -> bytes:
    return HKDF(SHA256(), 32, salt=None, info=b"neo/" + purpose.encode()).derive(settings().key)


def encrypt(data: bytes, aad: str) -> bytes:
    n = os.urandom(12)
    return MAGIC + n + AESGCM(derive("files")).encrypt(n, data, aad.encode())


def decrypt(blob: bytes, aad: str) -> bytes:
    if blob[:4] != MAGIC:
        raise ValueError("not an encrypted object")
    return AESGCM(derive("files")).decrypt(blob[4:16], blob[16:], aad.encode())


def pseudo_uid(org_id: str, value: str) -> str:
    """Stable, non-reversible replacement for DICOM UIDs."""
    return hmac.new(derive("uid"), f"{org_id}|{value}".encode(), hashlib.sha256).hexdigest()[:32]


class Storage:
    """Local encrypted object store. The storage key is authenticated, so files cannot be swapped."""

    def __init__(self, root: Path | None = None):
        self.root = root or settings().data_dir / "objects"

    def _p(self, key: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-.]+)+", key) or ".." in key:
            raise ValueError("bad storage key")
        return self.root / key

    def put(self, key: str, data: bytes) -> str:
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.{os.urandom(4).hex()}.tmp")
        tmp.write_bytes(encrypt(data, key))
        os.replace(tmp, p)
        return hashlib.sha256(data).hexdigest()

    def get(self, key: str) -> bytes:
        return decrypt(self._p(key).read_bytes(), key)

    def exists(self, key: str) -> bool:
        return self._p(key).exists()

    def delete(self, key: str) -> None:
        self._p(key).unlink(missing_ok=True)


storage = Storage()
