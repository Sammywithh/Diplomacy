from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    db_path: Path = Path("diplomacy.db")

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            host=os.getenv("DIPLOMACY_HOST", "127.0.0.1"),
            port=int(os.getenv("DIPLOMACY_PORT", "8000")),
            db_path=Path(os.getenv("DIPLOMACY_DB_PATH", "diplomacy.db")),
        )


settings = Settings.from_env()
