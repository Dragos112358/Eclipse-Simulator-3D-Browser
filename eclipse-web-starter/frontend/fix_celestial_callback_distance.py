#!/usr/bin/env python3
"""Hotfix the undefined distanceM reference in the Cesium callback-render patch.

Run from frontend/:
    python3 fix_celestial_callback_distance.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

OLD = "const angularRadius = Math.asin(clamp(bodyData.physical_radius_km * 1000 / distanceM, 0, 1));"
NEW = "const angularRadius = Math.asin(clamp(bodyData.physical_radius_km * 1000 / cameraDistance, 0, 1));"


def find_frontend(start: Path) -> Path:
    for candidate in (start, *start.parents):
        direct = candidate / "src" / "App.tsx"
        if candidate.name == "frontend" and direct.is_file():
            return candidate
        nested = candidate / "frontend" / "src" / "App.tsx"
        if nested.is_file():
            return candidate / "frontend"
        starter = candidate / "eclipse-web-starter" / "frontend" / "src" / "App.tsx"
        if starter.is_file():
            return candidate / "eclipse-web-starter" / "frontend"
    raise FileNotFoundError(
        "Nu gasesc frontend/src/App.tsx. Ruleaza scriptul din folderul frontend al proiectului."
    )


def main() -> int:
    try:
        frontend = find_frontend(Path.cwd().resolve())
        app_path = frontend / "src" / "App.tsx"
        original = app_path.read_text(encoding="utf-8")

        if "CELESTIAL_DYNAMIC_CALLBACK_RENDER_FIX" not in original:
            raise ValueError(
                "Nu gasesc patch-ul CallbackPositionProperty in App.tsx. "
                "Nu am modificat fisierul."
            )
        if "const cameraDistance = Cartesian3.magnitude(cameraToBody);" not in original:
            raise ValueError(
                "Nu gasesc variabila cameraDistance in blocul de randare. "
                "Versiunea App.tsx nu corespunde hotfix-ului. Nu am modificat fisierul."
            )
        count = original.count(OLD)
        if count != 1:
            raise ValueError(
                f"Asteptam exact o referinta angularRadius cu distanceM, am gasit {count}. "
                "Nu am modificat fisierul."
            )

        patched = original.replace(OLD, NEW, 1)
        if OLD in patched or NEW not in patched:
            raise RuntimeError("Verificarea post-modificare a esuat.")

        backup_root = Path.home() / ".eclipse-simulator-backups"
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_dir = backup_root / f"celestial-callback-distance-{timestamp}"
        backup_dir.mkdir(parents=True, exist_ok=False)
        backup_path = backup_dir / "App.tsx"
        backup_path.write_text(original, encoding="utf-8")

        fd, temp_name = tempfile.mkstemp(prefix="App.tsx.", suffix=".tmp", dir=app_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(patched)
            os.replace(temp_name, app_path)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

        print("[OK] Am inlocuit distanceM cu cameraDistance in calculul razei unghiulare.")
        print("[OK] cameraDistance este distanta fizica ECEF camera-obiect deja calculata in acelasi bloc.")
        print(f"[OK] Backup: {backup_path}")
        print("Urmatorul pas: npm run build in frontend.")
        return 0
    except Exception as exc:
        print(f"[EROARE] {exc}", file=sys.stderr)
        print("Nu am modificat fisierele proiectului.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
