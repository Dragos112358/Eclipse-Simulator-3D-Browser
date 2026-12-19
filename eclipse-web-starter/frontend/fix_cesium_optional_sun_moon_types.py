#!/usr/bin/env python3
"""Fix strict TypeScript nullability for Cesium's optional built-in Sun/Moon.

Run from eclipse-web-starter/frontend:
    python3 fix_cesium_optional_sun_moon_types.py

This only changes the built-in Sun/Moon suppression block added by the solar
optics installer. It does not alter textures, DE440 positions, or optics.
"""
from __future__ import annotations

import datetime as _dt
import shutil
import sys
from pathlib import Path

MARKER = "CESIUM_OPTIONAL_SUN_MOON_GUARD_V1"
OLD = """      // Cesium's own Sun billboard has a large default lens flare and uses its
      // internal clock; the default Moon also uses a separate analytic ephemeris.
      viewer.scene.sun.show = false;
      viewer.scene.sun.glowFactor = 0.0;
      viewer.scene.moon.show = false;
"""
NEW = """      // CESIUM_OPTIONAL_SUN_MOON_GUARD_V1
      // These built-in renderers are optional in Cesium's Scene type.
      // Guard them explicitly so strict TypeScript builds remain valid.
      const cesiumBuiltinSun = viewer.scene.sun;
      if (cesiumBuiltinSun) {
        cesiumBuiltinSun.show = false;
        cesiumBuiltinSun.glowFactor = 0.0;
      }
      const cesiumBuiltinMoon = viewer.scene.moon;
      if (cesiumBuiltinMoon) {
        cesiumBuiltinMoon.show = false;
      }
"""


def main() -> int:
    root = Path(__file__).resolve().parent
    app_path = root / "src" / "App.tsx"
    if not app_path.is_file():
        print("PATCH FAILED: src/App.tsx was not found. Run this script from frontend/.", file=sys.stderr)
        return 2

    try:
        source = app_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"PATCH FAILED: Could not read {app_path}: {exc}", file=sys.stderr)
        return 2

    if MARKER in source:
        # Verify the actual guarded implementation is still present.
        required = (
            "const cesiumBuiltinSun = viewer.scene.sun;",
            "if (cesiumBuiltinSun) {",
            "const cesiumBuiltinMoon = viewer.scene.moon;",
            "if (cesiumBuiltinMoon) {",
        )
        missing = [item for item in required if item not in source]
        if missing:
            print("PATCH FAILED: marker exists but guarded block is incomplete; no changes made.", file=sys.stderr)
            return 2
        print("Cesium optional Sun/Moon TypeScript guard is already installed. No changes needed.")
        return 0

    count = source.count(OLD)
    if count != 1:
        print(
            f"PATCH FAILED: expected exactly one original Cesium Sun/Moon suppression block, found {count}.\n"
            "No files were changed. Check whether the solar-optics installer has already been modified.",
            file=sys.stderr,
        )
        return 2

    updated = source.replace(OLD, NEW, 1)
    # Validate that the non-null assertions that caused TS18048 are gone from
    # the suppression block, while the actual behavior remains unchanged.
    if "viewer.scene.sun.show = false;" in updated or "viewer.scene.moon.show = false;" in updated:
        print("PATCH FAILED: old unsafe property accesses remain; no changes made.", file=sys.stderr)
        return 2
    for snippet in (
        "cesiumBuiltinSun.show = false;",
        "cesiumBuiltinSun.glowFactor = 0.0;",
        "cesiumBuiltinMoon.show = false;",
    ):
        if updated.count(snippet) != 1:
            print(f"PATCH FAILED: validation failed for {snippet!r}; no changes made.", file=sys.stderr)
            return 2

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.backup-optional-sun-moon-{stamp}")
    try:
        shutil.copy2(app_path, backup)
        app_path.write_text(updated, encoding="utf-8", newline="\n")
    except OSError as exc:
        # Restore from backup if the write failed after backup creation.
        try:
            if backup.exists():
                shutil.copy2(backup, app_path)
        except OSError:
            pass
        print(f"PATCH FAILED: Could not write App.tsx: {exc}", file=sys.stderr)
        return 2

    print("Cesium optional Sun/Moon TypeScript guard installed successfully.")
    print("Changes:")
    print("  - Guards scene.sun before hiding its built-in renderer and glow.")
    print("  - Guards scene.moon before hiding its built-in renderer.")
    print("  - Keeps the DE440 Sun/Moon proxies and optical effects unchanged.")
    print(f"Backup: {backup.name}")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
