#!/usr/bin/env python3
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path


OLD = '    ("Mars", "mars", 3_389.5),'
NEW = '    ("Mars", "mars barycenter", 3_389.5),'


def find_celestial_file() -> Path:
    candidates = [Path.cwd(), *Path.cwd().parents]
    for base in candidates:
        for path in (
            base / "app" / "celestial.py",  # run from backend/
            base / "backend" / "app" / "celestial.py",  # run from project root
            base / "eclipse-web-starter" / "backend" / "app" / "celestial.py",
        ):
            if path.is_file():
                return path.resolve()
    print(
        "[ERROR] Nu gasesc backend/app/celestial.py. Ruleaza scriptul din "
        "backend/ sau din radacina proiectului.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def main() -> None:
    path = find_celestial_file()
    source = path.read_text(encoding="utf-8")

    if NEW in source:
        print("[OK] Mapping-ul DE440 pentru Marte este deja corect: MARS BARYCENTER.")
        return

    count = source.count(OLD)
    if count != 1:
        print(
            f"[ERROR] Ma asteptam la o singura linie pentru Marte, am gasit {count}. "
            "Nu am modificat fisierul.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.backup-{stamp}")
    shutil.copy2(path, backup)

    updated = source.replace(OLD, NEW, 1)
    # Syntax-check the updated source before replacing the live file.
    compile(updated, str(path), "exec")
    path.write_text(updated, encoding="utf-8")

    print("[OK] DE440 Mars target repaired.")
    print(f"File:   {path}")
    print(f"Backup: {backup}")
    print()
    print("Restart the backend so Python reloads celestial.py:")
    print("  python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000")


if __name__ == "__main__":
    main()
