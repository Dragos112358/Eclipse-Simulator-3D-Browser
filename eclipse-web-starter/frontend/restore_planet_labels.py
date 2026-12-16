#!/usr/bin/env python3
"""Restore persistent, readable DE440 labels for Sun, Moon and planets.

Run from the web project root, frontend folder, or any folder below the project.
The script creates a timestamped backup and only writes App.tsx after all checks pass.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import shutil
import sys

SENTINEL = "// CELESTIAL LABEL RESTORE PATCH: keep names visible after entity reuse."

OLD_ANCHOR = """            entity.show = body.above_horizon;
          }
        }

        // Saturn's ring billboard has real metre dimensions and the projected"""

NEW_BLOCK = """            entity.show = body.above_horizon;
          }

          // CELESTIAL LABEL RESTORE PATCH: keep names visible after entity reuse.
          // Older live entities can survive a hot reload without their LabelGraphics.
          // Recreate a missing label and reassert its visibility/style on every ephemeris refresh.
          if (entity) {
            if (!entity.label) {
              entity.label = {
                text: name,
                font: 'bold 14px sans-serif',
                fillColor: Color.WHITE,
                outlineColor: Color.BLACK,
                outlineWidth: 4,
                style: LabelStyle.FILL_AND_OUTLINE,
                pixelOffset: new Cartesian2(0, -24),
                disableDepthTestDistance: Number.POSITIVE_INFINITY,
                showBackground: true,
                backgroundColor: new Color(0.02, 0.04, 0.08, 0.82),
                backgroundPadding: new Cartesian2(5, 3),
              };
            } else {
              entity.label.text = name;
              entity.label.show = true;
              entity.label.font = 'bold 14px sans-serif';
              entity.label.fillColor = Color.WHITE;
              entity.label.outlineColor = Color.BLACK;
              entity.label.outlineWidth = 4;
              entity.label.style = LabelStyle.FILL_AND_OUTLINE;
              entity.label.pixelOffset = new Cartesian2(0, -24);
              entity.label.disableDepthTestDistance = Number.POSITIVE_INFINITY;
              entity.label.showBackground = true;
              entity.label.backgroundColor = new Color(0.02, 0.04, 0.08, 0.82);
              entity.label.backgroundPadding = new Cartesian2(5, 3);
            }
          }
        }

        // Saturn's ring billboard has real metre dimensions and the projected"""


def find_frontend(current: Path) -> Path:
    candidates = [current, *current.parents]
    for base in candidates:
        direct = base / "src" / "App.tsx"
        nested = base / "frontend" / "src" / "App.tsx"
        if direct.is_file() and base.name.lower() == "frontend":
            return direct
        if nested.is_file():
            return nested
        if direct.is_file():
            return direct
    raise FileNotFoundError(
        "Nu gasesc frontend/src/App.tsx. Ruleaza scriptul din folderul frontend, "
        "din eclipse-web-starter sau dintr-un subfolder al proiectului."
    )


def main() -> int:
    try:
        app_path = find_frontend(Path.cwd().resolve())
    except FileNotFoundError as exc:
        print(f"[EROARE] {exc}")
        return 2

    source = app_path.read_text(encoding="utf-8")
    if SENTINEL in source:
        print("[OK] Patch-ul pentru etichetele planetelor este deja instalat.")
        return 0

    if source.count(OLD_ANCHOR) != 1:
        print("[EROARE] Nu recunosc exact structura actuala din App.tsx.")
        print("Nu am modificat niciun fisier. Trimite-mi mesajul acesta si versiunea App.tsx.")
        return 3

    updated = source.replace(OLD_ANCHOR, NEW_BLOCK, 1)

    backup_root = Path.home() / ".eclipse-simulator-backups"
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = backup_root / f"planet-labels-{timestamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / "App.tsx"
    shutil.copy2(app_path, backup_path)

    temp_path = app_path.with_suffix(app_path.suffix + ".tmp")
    temp_path.write_text(updated, encoding="utf-8", newline="")
    os.replace(temp_path, app_path)

    print("[OK] Etichetele pentru Soare, Luna si planete au fost restaurate.")
    print("[OK] Numele sunt fortate vizibile si primesc fundal discret pentru contrast.")
    print(f"[OK] Backup: {backup_path}")
    print("Urmatorul pas: ruleaza npm run build in folderul frontend.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
