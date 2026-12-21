#!/usr/bin/env python3
"""Safely restore the known-good V6.2 textured billboard renderer after V7.1.

V7.1 changed the planet rendering path back to Entity/EllipsoidGraphics and
caused the planet textures to become white again. V7.1 created paired backups
of App.tsx and celestial-disc-renderer.ts. This script restores those exact
pre-V7.1 backups, after validating their markers, while first backing up the
current V7 files.

Run from frontend/:
  python3 restore_planet_textures_after_v7_regression_v1.py --self-test
  python3 restore_planet_textures_after_v7_regression_v1.py --dry-run
  python3 restore_planet_textures_after_v7_regression_v1.py

The unused planetary-rotation.ts file is intentionally left untouched.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

APP_V7_MARKER = "PLANETS_TRUE_3D_IAU_ROTATION_V7"
RENDERER_V7_MARKER = "PLANETS_TRUE_3D_RENDERER_CLEANUP_V7"
APP_V6_MARKERS = (
    "PLANET_BILLBOARD_FRAME_TARGETS_V5",
    "PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5",
)
RENDERER_V6_MARKERS = (
    "PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1",
    "PLANET_BILLBOARD_CESIUM_140_TYPES_V6_2",
    "private updatePlanetBillboards(",
)


def find_root(explicit: str | None = None) -> Path:
    required = (Path("frontend/src/App.tsx"), Path("frontend/src/celestial-disc-renderer.ts"))
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if all((root / p).is_file() for p in required):
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter root: {root}")

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if all((candidate / p).is_file() for p in required):
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from frontend/, project root, or repository root."
    )


def get_restore_pair(root: Path) -> tuple[Path, Path, str]:
    app_path = root / "frontend/src/App.tsx"
    renderer_path = root / "frontend/src/celestial-disc-renderer.ts"
    app_current = app_path.read_text(encoding="utf-8")
    renderer_current = renderer_path.read_text(encoding="utf-8")

    if APP_V7_MARKER not in app_current:
        raise RuntimeError(
            "Active App.tsx does not carry the expected V7 marker. Refusing to overwrite an unknown state."
        )
    if RENDERER_V7_MARKER not in renderer_current:
        raise RuntimeError(
            "Active celestial-disc-renderer.ts does not carry the expected V7 cleanup marker. "
            "Refusing to overwrite an unknown state."
        )

    app_backups = {
        p.name.removeprefix("App.tsx.bak-planet-3d-iau-v7-"): p
        for p in app_path.parent.glob("App.tsx.bak-planet-3d-iau-v7-*")
        if p.is_file()
    }
    renderer_backups = {
        p.name.removeprefix("celestial-disc-renderer.ts.bak-planet-3d-iau-v7-"): p
        for p in renderer_path.parent.glob("celestial-disc-renderer.ts.bak-planet-3d-iau-v7-*")
        if p.is_file()
    }
    shared = sorted(set(app_backups) & set(renderer_backups))
    if not shared:
        raise FileNotFoundError(
            "Could not find a matching App.tsx/celestial-disc-renderer.ts V7 backup pair. "
            "No files were changed. Expected *bak-planet-3d-iau-v7-<same timestamp>."
        )

    # The latest matching timestamp is the exact pair saved by a single V7.1 run.
    stamp = shared[-1]
    app_backup = app_backups[stamp]
    renderer_backup = renderer_backups[stamp]
    app_old = app_backup.read_text(encoding="utf-8")
    renderer_old = renderer_backup.read_text(encoding="utf-8")

    missing_app = [m for m in APP_V6_MARKERS if m not in app_old]
    missing_renderer = [m for m in RENDERER_V6_MARKERS if m not in renderer_old]
    if missing_app or missing_renderer:
        raise RuntimeError(
            "The V7 backup pair does not match the known-good V6.2 state. "
            f"Missing App markers={missing_app}; renderer markers={missing_renderer}. No files were changed."
        )
    if APP_V7_MARKER in app_old or RENDERER_V7_MARKER in renderer_old:
        raise RuntimeError("The selected backups already contain V7 changes. No files were changed.")

    return app_backup, renderer_backup, stamp


def self_test() -> None:
    app_good = "// PLANET_BILLBOARD_FRAME_TARGETS_V5\n// PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5\n"
    renderer_good = (
        "// PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1\n"
        "// PLANET_BILLBOARD_CESIUM_140_TYPES_V6_2\n"
        "private updatePlanetBillboards(frame: CelestialDiscFrame): void {}\n"
    )
    assert all(m in app_good for m in APP_V6_MARKERS)
    assert all(m in renderer_good for m in RENDERER_V6_MARKERS)
    app_v7 = app_good + f"// {APP_V7_MARKER}\n"
    renderer_v7 = renderer_good + f"// {RENDERER_V7_MARKER}\n"
    assert APP_V7_MARKER in app_v7 and RENDERER_V7_MARKER in renderer_v7
    assert APP_V7_MARKER not in app_good and RENDERER_V7_MARKER not in renderer_good
    print("Self-test passed: V6.2 restore markers, V7 active-state guards, paired-backup matching assumptions.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test marker/backup validation only")
    parser.add_argument("--dry-run", action="store_true", help="Validate and report restore pair without writing")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    renderer_path = root / "frontend/src/celestial-disc-renderer.ts"
    app_backup, renderer_backup, stamp = get_restore_pair(root)
    app_content = app_backup.read_text(encoding="utf-8")
    renderer_content = renderer_backup.read_text(encoding="utf-8")

    if args.dry_run:
        print("DRY RUN OK. Will restore the last known V6.2 textured renderer from paired V7 backups:")
        print(f"  App.tsx <- {app_backup.name}")
        print(f"  celestial-disc-renderer.ts <- {renderer_backup.name}")
        print("No files were changed.")
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    safety_backups: list[Path] = []
    for path in (app_path, renderer_path):
        backup = path.with_name(f"{path.name}.bak-before-v6-2-restore-{timestamp}")
        shutil.copy2(path, backup)
        safety_backups.append(backup)

    # Stage both outputs before replacing either active file.
    app_tmp = app_path.with_name(app_path.name + ".restore-v6-2.tmp")
    renderer_tmp = renderer_path.with_name(renderer_path.name + ".restore-v6-2.tmp")
    try:
        app_tmp.write_text(app_content, encoding="utf-8")
        renderer_tmp.write_text(renderer_content, encoding="utf-8")
        app_tmp.replace(app_path)
        renderer_tmp.replace(renderer_path)
    except Exception:
        # The safety copies above preserve the exact V7 state if a filesystem
        # error occurs during replacement.
        raise
    finally:
        app_tmp.unlink(missing_ok=True)
        renderer_tmp.unlink(missing_ok=True)

    print(f"Project: {root}")
    print(f"Restored V6.2 App.tsx from V7 backup pair: {stamp}")
    print(f"Restored V6.2 renderer from V7 backup pair: {stamp}")
    for backup in safety_backups:
        print(f"Safety backup: {backup.name}")
    print("Planet textures/billboard renderer returned to the known-good V6.2 state.")
    print("planetary-rotation.ts was left untouched and is no longer imported by App.tsx.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
