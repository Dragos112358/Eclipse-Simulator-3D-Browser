from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    ephemeris: str
    finals_file: str
    allow_ephemeris_download: bool
    cors_origins: tuple[str, ...]


def get_settings() -> Settings:
    data_dir = Path(os.getenv("ECLIPSE_DATA_DIR", "./data")).expanduser().resolve()
    origins = tuple(
        item.strip()
        for item in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if item.strip()
    )
    return Settings(
        data_dir=data_dir,
        ephemeris=os.getenv("ECLIPSE_EPHEMERIS", "de441.bsp"),
        finals_file=os.getenv("ECLIPSE_FINALS_FILE", "finals2000A.all"),
        allow_ephemeris_download=os.getenv("ECLIPSE_ALLOW_DOWNLOAD", "0").lower() in {"1", "true", "yes"},
        cors_origins=origins,
    )
