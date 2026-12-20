from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def _parse_cors_origins(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return DEFAULT_CORS_ORIGINS
    origins = tuple(item.strip() for item in raw.split(",") if item.strip())
    return origins or DEFAULT_CORS_ORIGINS


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    db_path: Path = Path("diplomacy.db")
    cors_origins: tuple[str, ...] = field(default_factory=lambda: DEFAULT_CORS_ORIGINS)
    frontend_dist_dir: Path = Path("frontend/dist")
    discord_timeout_seconds: float = 5.0

    @classmethod
    def from_env(cls) -> Settings:
        timeout_raw = os.getenv("DIPLOMACY_DISCORD_TIMEOUT", "5.0")
        try:
            discord_timeout = max(0.5, float(timeout_raw))
        except ValueError:
            discord_timeout = 5.0
        return cls(
            host=os.getenv("DIPLOMACY_HOST", "127.0.0.1"),
            port=int(os.getenv("DIPLOMACY_PORT", "8000")),
            db_path=Path(os.getenv("DIPLOMACY_DB_PATH", "diplomacy.db")),
            cors_origins=_parse_cors_origins(os.getenv("DIPLOMACY_CORS_ORIGINS")),
            frontend_dist_dir=Path(os.getenv("DIPLOMACY_FRONTEND_DIST", "frontend/dist")),
            discord_timeout_seconds=discord_timeout,
        )


settings = Settings.from_env()
