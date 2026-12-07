import os
from functools import lru_cache
from pathlib import Path


def _load_local_env() -> None:
    """Small .env loader so the prototype stays runnable without an extra package."""
    env_file = Path(__file__).resolve().parents[2] / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))


class Settings:
    def __init__(self) -> None:
        _load_local_env()
        self.app_name = os.getenv("APP_NAME", "GridSync AI")
        self.database_url = os.getenv("DATABASE_URL", "sqlite:///./gridsync.db")
        self.simulator_interval_seconds = float(os.getenv("SIMULATOR_INTERVAL_SECONDS", "3"))
        seed = os.getenv("SIMULATOR_SEED", "42")
        self.simulator_seed = int(seed) if seed else None
        self.stale_telemetry_seconds = int(os.getenv("STALE_TELEMETRY_SECONDS", "20"))
        self.allowed_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")

    @property
    def origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
