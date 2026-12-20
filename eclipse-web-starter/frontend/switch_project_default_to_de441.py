#!/usr/bin/env python3
"""Switch the Eclipse Simulator browser project to JPL DE441 by default.

Place this script in eclipse-web-starter/frontend/ and run:
    python3 switch_project_default_to_de441.py

It updates backend defaults, the API year range, Skyfield's minimum version,
frontend historical-event gating, the ephemeris download helper, Compose/.env
examples, and the repository README. It intentionally does NOT edit the pinned
backend/original/Server.py (engine.py verifies its Git blob SHA).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import sys


BACKUP_TAG = "backup-de441-default"


def find_project_root() -> Path:
    here = Path(__file__).resolve().parent
    candidates = [here, here.parent, here.parent.parent, Path.cwd().resolve()]
    for candidate in candidates:
        if (candidate / "backend/app/settings.py").is_file() and (candidate / "frontend/src/App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Place this script in its frontend/ folder "
        "or run it from inside eclipse-web-starter/."
    )


def read_normalized(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    return raw.decode("utf-8").replace("\r\n", "\n"), newline


def write_with_backup(path: Path, new_text: str, newline: str) -> bool:
    original_raw = path.read_bytes()
    old_text = original_raw.decode("utf-8").replace("\r\n", "\n")
    if new_text == old_text:
        try:
            display_path = str(path.relative_to(PROJECT_ROOT))
        except ValueError:
            display_path = str(path)
        print(f"DEJA ACTUALIZAT: {display_path}")
        return False
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.{BACKUP_TAG}-{stamp}")
    suffix = 1
    while backup.exists():
        backup = path.with_name(f"{path.name}.{BACKUP_TAG}-{stamp}-{suffix}")
        suffix += 1
    backup.write_bytes(original_raw)
    rendered = new_text.replace("\n", newline).encode("utf-8")
    path.write_bytes(rendered)
    try:
        display_path = str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        display_path = str(path)
    print(f"MODIFICAT: {display_path}")
    print(f"  backup: {backup.name}")
    return True


def replace_once(text: str, old: str, new: str, description: str) -> str:
    if old not in text:
        if new in text:
            return text
        raise RuntimeError(f"Nu gasesc fragmentul asteptat pentru: {description}")
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"Fragment ambiguu pentru {description}: {count} aparitii; nu modific automat.")
    return text.replace(old, new, 1)


def patch_file(path: Path, patches: list[tuple[str, str, str]]) -> bool:
    if not path.is_file():
        raise FileNotFoundError(f"Fisier lipsa: {path}")
    text, newline = read_normalized(path)
    updated = text
    for old, new, description in patches:
        updated = replace_once(updated, old, new, description)
    return write_with_backup(path, updated, newline)


def patch_optional_env(path: Path) -> bool:
    if not path.is_file():
        return False
    text, newline = read_normalized(path)
    updated, count = re.subn(
        r"(?m)^(\s*ECLIPSE_EPHEMERIS\s*=\s*)de440\.bsp(\s*)$",
        r"\1de441.bsp\2",
        text,
        flags=re.IGNORECASE,
    )
    if not count:
        return False
    return write_with_backup(path, updated, newline)


def main() -> int:
    global PROJECT_ROOT
    PROJECT_ROOT = find_project_root()
    repo_root = PROJECT_ROOT.parent
    changed = 0

    changes: list[tuple[str, list[tuple[str, str, str]]]] = [
        (
            "backend/app/settings.py",
            [("os.getenv(\"ECLIPSE_EPHEMERIS\", \"de440.bsp\")",
              "os.getenv(\"ECLIPSE_EPHEMERIS\", \"de441.bsp\")",
              "default ECLIPSE_EPHEMERIS")],
        ),
        (
            "backend/app/engine.py",
            [("self.ephemeris_name = \"de440.bsp\"",
              "self.ephemeris_name = \"de441.bsp\"",
              "engine fallback ephemeris name")],
        ),
        (
            "backend/app/celestial.py",
            [("ephemeris_name: str = \"de440.bsp\"",
              "ephemeris_name: str = \"de441.bsp\"",
              "celestial position fallback ephemeris name")],
        ),
        (
            "backend/app/main.py",
            [("# JPL DE440 covers 1550 through 2650; reject dates outside its actual span.\nyear: int = Field(ge=1550, le=2650)",
              "# JPL DE441 coverage, expressed with astronomical year numbering.\nyear: int = Field(ge=-13200, le=17191)",
              "celestial positions API year validation")],
        ),
        (
            "backend/requirements.txt",
            [("skyfield>=1.49,<2", "skyfield>=1.51,<2",
              "Skyfield 1.51+ multi-segment DE441 support")],
        ),
        (
            "docker-compose.yml",
            [("ECLIPSE_EPHEMERIS: de440.bsp", "ECLIPSE_EPHEMERIS: de441.bsp",
              "Docker Compose ephemeris default")],
        ),
        (
            "backend/.env.example",
            [("# Folder mounted on the server/cluster with de440.bsp and finals2000A.all",
              "# Folder mounted on the server/cluster with de441.bsp and finals2000A.all",
              "backend env example comment"),
             ("ECLIPSE_EPHEMERIS=de440.bsp", "ECLIPSE_EPHEMERIS=de441.bsp",
              "backend env example default")],
        ),
        (
            "scripts/fetch-ephemerides.py",
            [("de440.bsp and finals2000A.all", "de441.bsp and finals2000A.all",
              "ephemeris downloader help text"),
             ('("de440.bsp", "finals2000A.all")',
              '("de441.bsp", "finals2000A.all")',
              "ephemeris downloader file list")],
        ),
    ]

    try:
        for relative, patches in changes:
            path = PROJECT_ROOT / relative
            before = path.read_bytes()
            did_change = patch_file(path, patches)
            if did_change:
                changed += 1

        # Display text/comments in the frontend should match the configured kernel.
        app_path = PROJECT_ROOT / "frontend/src/App.tsx"
        app_text, app_newline = read_normalized(app_path)
        app_updated = app_text.replace(
            "event.year >= 1550 && event.year <= 2650",
            "event.year >= -13200 && event.year <= 17191",
        )
        app_updated = app_updated.replace("DE440", "DE441")
        app_updated = app_updated.replace(
            "NASA JPL DE441/DE441 SPICE kernels supplied by NASA NAIF.",
            "NASA JPL DE441 SPICE kernel supplied by NASA NAIF.",
        )
        if app_updated != app_text and write_with_backup(app_path, app_updated, app_newline):
            changed += 1

        # Update the checked-in project documentation, if this is the repository's web starter.
        readme = repo_root / "README.md"
        if readme.is_file():
            doc, doc_newline = read_normalized(readme)
            doc_updated = doc.replace("de440.bsp", "de441.bsp").replace("DE440", "DE441")
            doc_updated = doc_updated.replace("1550–2650", "-13200–17191")
            doc_updated = doc_updated.replace("1550-2650", "-13200–17191")
            doc_updated = doc_updated.replace(
                "The request contains UTC date/time and observer latitude, longitude and elevation. The year is validated against the configured DE441 range (-13200–17191).",
                "The request contains UTC date/time and observer latitude, longitude and elevation. The year is validated against the DE441 range (-13200–17191, astronomical year numbering; year 0 = 1 BCE).",
            )
            doc_updated = doc_updated.replace(
                "The browser starter defaults to DE441 and validates celestial-position requests to **-13200–17191**. Do not advertise the browser edition as supporting the full 13,000 BC–17,000 AD desktop Full Edition range without changing the configured kernel, validation rules and data pipeline.",
                "The browser starter defaults to DE441 and validates celestial-position requests to **-13200–17191** using astronomical year numbering. The ephemeris file and supported date bounds must both be configured accordingly.",
            )
            if doc_updated != doc and write_with_backup(readme, doc_updated, doc_newline):
                changed += 1

        # Respect an existing local override; only change it when it explicitly selects DE440.
        for candidate in (PROJECT_ROOT / ".env", PROJECT_ROOT / "backend/.env", repo_root / ".env"):
            if patch_optional_env(candidate):
                changed += 1

    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        print("Nu continua cu build-ul pana nu verifici fisierele mentionate.", file=sys.stderr)
        return 2

    print("\nConfigurare DE441 aplicata.")
    print(f"Fisiere modificate: {changed}")
    print("Range API: -13200 .. 17191 (numerotare astronomica; anul 0 = 1 BCE).")
    print("Skyfield minim: 1.51 (necesar pentru segmentele multiple din de441.bsp).")
    print("ATENTIE: backend/original/Server.py nu a fost modificat; engine.py verifica SHA-ul sursei pinned.")
    print("\nVerifica apoi ca data_dir contine de441.bsp si finals2000A.all.")
    print("Fisierul DE441 are aproximativ 3.1 GB; vechiul de440.bsp poate ramane in folder.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
