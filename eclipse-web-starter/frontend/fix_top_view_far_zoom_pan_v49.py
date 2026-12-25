#!/usr/bin/env python3
"""V49 installer: restore responsive Top View panning at very wide zoom levels.

The previous code capped movement at 1,000 metres per CSS pixel. That made
Top View drag progressively less effective as the camera zoomed out. This patch
keeps the existing FOV/height projection and 1.35 feel multiplier, but replaces
the fixed cap with a viewport-aware angular cap. A drag across the longer
viewport dimension is limited to about 180 degrees, preventing multi-turn jumps.

Only frontend/src/App.tsx is modified. A timestamped backup is created.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import math
import re
import shutil
import sys
from pathlib import Path

MARKER = "TOP_VIEW_ADAPTIVE_PAN_ZOOM_V49"
LEGACY_BLOCK = """          // Keep the correct FOV/height-based ground footprint, with a modest
          // 35% user-facing pan boost so Top View does not feel sluggish.
          const metresPerPixel = Math.min(rawMetresPerPixel, OVERHEAD_MAP_MAX_METRES_PER_PIXEL) * 1.35;"""

REPLACEMENT_BLOCK = """          // TOP_VIEW_ADAPTIVE_PAN_ZOOM_V49
          // The old fixed 1,000 m/px cap made panning feel almost frozen at wide views.
          // Keep the true FOV/height ground scale, with a viewport-aware safety cap:
          // dragging across the longer screen dimension can move the globe by up to ~180°.
          const mapPanViewportSize = Math.max(1, currentViewer.canvas.clientWidth, canvasHeight);
          const mapPanMaxMetresPerPixel = Math.max(
            OVERHEAD_MAP_MAX_METRES_PER_PIXEL,
            (Ellipsoid.WGS84.maximumRadius * Math.PI) / (mapPanViewportSize * 1.35),
          );
          const metresPerPixel = Math.min(rawMetresPerPixel, mapPanMaxMetresPerPixel) * 1.35;"""


def patch_source(source: str) -> tuple[str, str]:
    if MARKER in source:
        return source, "already-installed"
    count = source.count(LEGACY_BLOCK)
    if count != 1:
        raise ValueError(
            "Nu am găsit exact o singură formulă Top View V47/V48 compatibilă. "
            f"Potriviri găsite: {count}. Fișierul nu a fost modificat."
        )
    return source.replace(LEGACY_BLOCK, REPLACEMENT_BLOCK, 1), "patched"


def run_self_test() -> None:
    # Near zoom: retain the existing projected sensitivity because the old
    # 1,000 m/px cap was not active at ordinary drone-level camera heights.
    earth_radius = 6_378_137.0
    boost = 1.35
    viewport = 1536
    adaptive_cap = max(1_000.0, earth_radius * math.pi / (viewport * boost))
    near_raw = 2.0  # representative close-range metres per pixel
    assert min(near_raw, adaptive_cap) * boost == near_raw * boost

    # Far zoom: old fixed cap stopped growing; the new cap grows with viewport
    # dimensions and permits a useful pan while bounding a full-screen drag.
    far_raw = 2_500_000.0
    old_far_mpp = min(far_raw, 1_000.0) * boost
    new_far_mpp = min(far_raw, adaptive_cap) * boost
    assert adaptive_cap > 1_000.0
    assert new_far_mpp > old_far_mpp * 5.0
    full_view_angle = new_far_mpp * viewport / earth_radius
    assert full_view_angle <= math.pi + 1e-12
    assert full_view_angle > 0

    # Idempotency and source-anchor protection.
    sample = "prefix\n" + LEGACY_BLOCK + "\nsuffix"
    patched, action = patch_source(sample)
    assert action == "patched" and MARKER in patched
    patched_twice, action_twice = patch_source(patched)
    assert action_twice == "already-installed" and patched_twice == patched

    print("V49 SELF-TEST: OK")
    print("- close/normal zoom keeps the existing 1.35 pan feel")
    print("- far zoom is no longer stuck at the fixed 1,000 m/px cap")
    print("- adaptive cap allows a full-screen drag of up to about 180 degrees")
    print("- no multi-revolution pan jump on very wide views")
    print("- source patch is idempotent and modifies only the Top View pan formula")


def main() -> int:
    parser = argparse.ArgumentParser(description="V49 Top View far-zoom pan sensitivity installer")
    parser.add_argument("--self-test", action="store_true", help="run the isolated formula and patch tests")
    parser.add_argument("--dry-run", action="store_true", help="show the planned change without writing files")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        if not args.dry_run:
            return 0

    app_path = Path(__file__).resolve().parent / "src" / "App.tsx"
    if not app_path.is_file():
        print(f"EROARE: Nu găsesc {app_path}", file=sys.stderr)
        print("Pune scriptul în folderul frontend, lângă directorul src/.", file=sys.stderr)
        return 2

    try:
        original = app_path.read_text(encoding="utf-8")
        updated, action = patch_source(original)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        return 2

    if action == "already-installed":
        print("V49: PATCH DEJA INSTALAT — nu este necesară nicio modificare.")
        return 0

    if args.dry_run:
        print("V49 DRY-RUN: OK")
        print(f"Fișier verificat: {app_path}")
        print("Ar fi modificat un singur fișier: src/App.tsx")
        print("Pan-ul Top View va folosi scara reală FOV/înălțime fără plafonul fix de 1.000 m/px.")
        print("Limita adaptivă previne rotirea globului cu mai multe ture la un singur drag.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = app_path.with_name(f"App.tsx.backup-top-view-pan-v49-{stamp}.bak")
    try:
        shutil.copy2(app_path, backup_path)
        app_path.write_text(updated, encoding="utf-8", newline="")
    except OSError as exc:
        # If writing failed after backup creation, keep the backup and report clearly.
        print(f"EROARE la instalare: {exc}", file=sys.stderr)
        print(f"Backup disponibil: {backup_path}", file=sys.stderr)
        return 3

    print("V49: INSTALARE REUȘITĂ")
    print(f"Fișier modificat: {app_path}")
    print(f"Backup creat: {backup_path}")
    print("Modificare: sensibilitate pan adaptivă la zoom în Top View.")
    print("FOV-ul rămâne la 90°, zoom-ul continuă să folosească înălțimea camerei.")
    print("Modul dronă, fizica, altitudinea și calculele astronomice nu sunt modificate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
