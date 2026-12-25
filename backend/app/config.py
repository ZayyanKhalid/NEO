"""Settings. Every secret comes from the environment; development generates its own local key."""
import base64
import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_prefix="NEO_", extra="ignore")
    env: str = "development"  # development | demo | production
    data_dir: Path = ROOT / "data"
    database_url: str = ""
    master_key: str = ""  # base64, 32 bytes
    access_minutes: int = 20
    refresh_days: int = 7
    cors_origins: list[str] = ["http://localhost:3000"]
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "testserver", "backend"]
    max_upload_mb: int = 512
    max_archive_ratio: int = 120
    max_archive_files: int = 3000
    embedded_worker: bool = True
    login_rate_per_minute: int = 10
    device: str = "auto"
    mc_passes: int = 5
    retention_days: int = 365
    # Receiving scans from MRI machines or a hospital image store (DICOM C-STORE). 0 keeps it off.
    dicom_port: int = 0
    dicom_host: str = "127.0.0.1"
    dicom_ae_title: str = "NEO"
    dicom_senders: dict[str, str] = {}  # the name each machine sends under -> its hospital in NEO. Nobody else may connect
    dicom_quiet_seconds: float = 4  # a scan is complete when nothing more has arrived for this long
    # Optional language model. "none" keeps every sentence template- or evidence-derived.
    llm_provider: str = "none"  # none | openai_compatible
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_model: str = ""
    llm_api_key: str = ""
    allow_external_llm: bool = False

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir / 'neo.db'}"

    @property
    def key(self) -> bytes:
        if self.master_key:
            k = base64.b64decode(self.master_key)
            if len(k) != 32:
                raise RuntimeError("NEO_MASTER_KEY must be 32 bytes, base64 encoded")
            return k
        if self.env == "production":
            raise RuntimeError("NEO_MASTER_KEY is required in production")
        p = self.data_dir / "keys" / "dev_master.key"
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.write(fd, base64.b64encode(secrets.token_bytes(32)))
            os.close(fd)
        return base64.b64decode(p.read_bytes())


@lru_cache
def settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    return s
