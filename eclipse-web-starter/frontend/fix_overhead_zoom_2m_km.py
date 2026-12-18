#!/usr/bin/env python3
"""Set Eclipse Simulator's overhead camera maximum height to 2,000,000 km.

Run from eclipse-web-starter/frontend:
    python3 fix_overhead_zoom_2m_km.py

This intentionally updates only OVERHEAD_CAMERA_MAX_HEIGHT_M in src/App.tsx.
It supports both the original source and the previously installed pan/zoom patch.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

TARGET_METRES = 2_000_000_000  # 2,000,000 km
CONSTANT_RE = re.compile(
    r"^(?P<prefix>\s*const\s+OVERHEAD_CAMERA_MAX_HEIGHT_M\s*=\s*)"
    r"(?P<value>[0-9][0-9_]*)(?P<suffix>\s*;[^\n]*?)$",
    re.MULTILINE,
)


def locate_frontend() -> Path:
    here = Path(__file__).resolve().parent
    cwd = Path.cwd()
    candidates = [here, cwd, here.parent / "frontend", cwd / "frontend"]
    for candidate in candidates:
        candidate = candidate.resolve()
        if (candidate / "src" / "App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Nu gasesc src/App.tsx. Pune scriptul in eclipse-web-starter/frontend "
        "si ruleaza-l de acolo."
    )


def main() -> int:
    frontend = locate_frontend()
    app_path = frontend / "src" / "App.tsx"
    source = app_path.read_text(encoding="utf-8")
    matches = list(CONSTANT_RE.finditer(source))

    if len(matches) != 1:
        raise RuntimeError(
            "Nu pot identifica in siguranta constanta OVERHEAD_CAMERA_MAX_HEIGHT_M: "
            f"am gasit {len(matches)} definitii. Niciun fisier nu a fost modificat. "
            "Trimite-mi linia actuala din App.tsx."
        )

    match = matches[0]
    current = int(match.group("value").replace("_", ""))
    if current == TARGET_METRES:
        print("Overhead maximum is already 2,000,000 km. No files changed.")
        return 0

    replacement = (
        match.group("prefix")
        + f"{TARGET_METRES:,}".replace(",", "_")
        + match.group("suffix")
    )
    updated = source[:match.start()] + replacement + source[match.end():]

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(
        app_path.name + f".backup-overhead-2m-km-{timestamp}"
    )
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")

    print("Overhead camera maximum updated successfully.")
    print(f"Previous maximum: {current / 1000:,.0f} km")
    print("New maximum:      2,000,000 km")
    print(f"Updated: {app_path}")
    print(f"Backup:  {backup}")
    print("Drag-to-pan and all other camera controls are left unchanged.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
