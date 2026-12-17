#!/usr/bin/env python3
"""Targeted fix for celestial proxy camera-origin calculation in App.tsx.

Run from eclipse-web-starter/frontend:
    python3 fix_planet_proxy_camera_origin_v1.py

The patch changes only the camera world-position calculation used by the
celestial proxy renderer. It leaves the globe, camera controller, ephemeris,
and backend untouched. A timestamped backup is created before writing.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import re
import sys

MARKER = "// CELESTIAL_PROXY_CAMERA_ORIGIN_ECEF_V1"
OLD = """        const cameraWorldPosition = Cartesian3.clone(camera.positionWC, new Cartesian3());"""
NEW = f"""        {MARKER}
        // The camera is expressed in the fixed local ENU anchor. Convert that
        // current local position explicitly to ECEF instead of relying on the
        // cached positionWC value during the preRender stage.
        const cameraAnchor = cameraAnchorTransformRef.current;
        const cameraWorldPosition = cameraAnchor
          ? Matrix4.multiplyByPoint(cameraAnchor, camera.position, new Cartesian3())
          : Cartesian3.clone(camera.positionWC, new Cartesian3());"""


def locate_app() -> Path:
    candidates = [
        Path.cwd() / "src" / "App.tsx",
        Path.cwd() / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "Nu gasesc src/App.tsx. Ruleaza scriptul din eclipse-web-starter/frontend."
    )


def main() -> int:
    try:
        app_path = locate_app()
        original = app_path.read_text(encoding="utf-8")
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        return 1

    if MARKER in original:
        print("Patch-ul V1 este deja instalat. Nu am modificat fisierul.")
        return 0

    if "onCelestialPreRender = () =>" not in original:
        print(
            "EROARE: Nu gasesc handlerul onCelestialPreRender. "
            "Fisierul nu pare sa corespunda versiunii asteptate; nu am scris nimic.",
            file=sys.stderr,
        )
        return 2

    occurrences = original.count(OLD)
    if occurrences != 1:
        print(
            f"EROARE: Ancora camera.positionWC trebuie sa apara exact o data; "
            f"am gasit {occurrences}. Nu am modificat fisierul.",
            file=sys.stderr,
        )
        return 3

    updated = original.replace(OLD, NEW, 1)
    if updated.count(MARKER) != 1 or OLD in updated:
        print("EROARE: Verificarea interna a patch-ului a esuat; nimic nu a fost scris.", file=sys.stderr)
        return 4

    # Verify that the exact expected local-to-world transform is present.
    required = "Matrix4.multiplyByPoint(cameraAnchor, camera.position, new Cartesian3())"
    if required not in updated:
        print("EROARE: Transformarea ECEF nu a fost inserata corect.", file=sys.stderr)
        return 5

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = app_path.with_name(f"App.tsx.backup_planet_proxy_v1_{stamp}")
    try:
        backup.write_text(original, encoding="utf-8")
        temp_path = app_path.with_name("App.tsx.patch_tmp")
        temp_path.write_text(updated, encoding="utf-8")
        os.replace(temp_path, app_path)
    except Exception as exc:
        try:
            if 'temp_path' in locals() and temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass
        print(f"EROARE la scriere: {exc}", file=sys.stderr)
        print(f"Backup-ul original este: {backup if backup.exists() else 'nu a fost creat'}", file=sys.stderr)
        return 6

    # Re-read from disk to ensure the actual saved file contains exactly one patch.
    saved = app_path.read_text(encoding="utf-8")
    if saved.count(MARKER) != 1 or required not in saved:
        app_path.write_text(original, encoding="utf-8")
        print("EROARE: Verificarea dupa scriere a esuat. Am restaurat App.tsx original.", file=sys.stderr)
        return 7

    print("OK: Patch instalat.")
    print(f"Fisier modificat: {app_path}")
    print(f"Backup: {backup}")
    print("Schimbare: pozitia ECEF a camerei pentru proxy-urile planetelor este calculata explicit din reperul ENU.")
    print("Nu s-a modificat backend-ul si nu s-au modificat coordonatele globului.")
    print("Urmatorul pas: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
