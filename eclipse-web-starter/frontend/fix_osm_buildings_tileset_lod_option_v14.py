#!/usr/bin/env python3
"""Fix Cesium OSM Buildings maximumScreenSpaceError typing.

Run from the frontend directory:
  python3 fix_osm_buildings_tileset_lod_option_v14.py --self-test
  python3 fix_osm_buildings_tileset_lod_option_v14.py --dry-run
  python3 fix_osm_buildings_tileset_lod_option_v14.py

Requires the V13 300 km/h + OSM Buildings patch to already be installed.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

MARKER = "OSM_BUILDINGS_MAX_SCREEN_SPACE_ERROR_RUNTIME_PROPERTY_V14"
OLD = """            const tileset = await createOsmBuildingsAsync({
              maximumScreenSpaceError: 8,
              enableShowOutline: true,
              showOutline: true,
            });
"""
NEW = """            const tileset = await createOsmBuildingsAsync({
              enableShowOutline: true,
              showOutline: true,
            });
            // OSM_BUILDINGS_MAX_SCREEN_SPACE_ERROR_RUNTIME_PROPERTY_V14
            // createOsmBuildingsAsync only types factory-specific options;
            // LOD quality is configured on the Cesium3DTileset it returns.
            tileset.maximumScreenSpaceError = 8;
"""


def patch_source(source: str) -> tuple[str, bool]:
    if MARKER in source:
        return source, False
    count = source.count(OLD)
    if count != 1:
        raise ValueError(
            "Could not find the unique V13 OSM Buildings factory-options block. "
            "Make sure V13 is installed and this fix has not been partially applied."
        )
    return source.replace(OLD, NEW, 1), True


def self_test() -> None:
    fixture = """import { createOsmBuildingsAsync } from 'cesium';
async function loadBuildings() {
            const tileset = await createOsmBuildingsAsync({
              maximumScreenSpaceError: 8,
              enableShowOutline: true,
              showOutline: true,
            });
  const current = activeViewer();
  if (!current) {
    if (!tileset.isDestroyed()) tileset.destroy();
    return;
  }
  current.scene.primitives.add(tileset);
}
"""
    patched, changed = patch_source(fixture)
    assert changed
    assert "maximumScreenSpaceError: 8," not in patched
    assert "tileset.maximumScreenSpaceError = 8;" in patched
    assert "enableShowOutline: true," in patched
    assert "showOutline: true," in patched
    patched_twice, changed_twice = patch_source(patched)
    assert patched_twice == patched and not changed_twice
    print(
        "Self-test passed: factory options are correctly typed, LOD is applied "
        "to the returned Cesium3DTileset, lifecycle code is preserved, and idempotency."
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fix the OSM Buildings Cesium maximumScreenSpaceError TypeScript error."
    )
    parser.add_argument("--self-test", action="store_true", help="Run the installer self-test and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Validate without modifying files.")
    parser.add_argument(
        "--frontend",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Frontend directory (defaults to the directory containing this script).",
    )
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    frontend = args.frontend.expanduser().resolve()
    app_path = frontend / "src" / "App.tsx"
    if not app_path.is_file():
        print(f"ERROR: Could not find {app_path}. Put this script in frontend or pass --frontend.", file=sys.stderr)
        return 2

    original = app_path.read_text(encoding="utf-8")
    try:
        patched, changed = patch_source(original)
    except Exception as exc:
        print(f"ERROR: Preflight failed; no files were changed: {exc}", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend}")
    print(f"Target: {app_path}")
    if not changed:
        print("V14 is already installed; no changes needed.")
        return 0

    print("- Removed maximumScreenSpaceError from createOsmBuildingsAsync factory options.")
    print("- Set tileset.maximumScreenSpaceError = 8 after the tileset has been created.")
    print("- Preserved the 300 km/h flight tuning, Ion loading, stale-session guard and cleanup.")

    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-osm-buildings-lod-v14-{stamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(patched, encoding="utf-8")
    print(f"Updated: {app_path}")
    print(f"Backup: {backup}")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
