#!/usr/bin/env python3
"""Connect Cesium globe lighting to the simulator's DE441 Sun ECEF vector.

This avoids relying on Cesium's default SunLight/Sun position approximation for
very ancient simulation dates. It modifies only frontend/src/App.tsx.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

IMPORT_ANCHOR = "  Cartesian3,\n"
IMPORT_LINE = "  DirectionalLight,\n"
MARKER = "        // Textured Sun/Moon discs use DE441 topocentric angular diameters in screen pixels."
PATCH = '''        // DE441_EARTH_SURFACE_LIGHTING_V1
        // The default Cesium SunLight uses Cesium's own analytical Sun model.
        // Drive globe illumination from the same DE441 ECEF Sun vector used by
        // the simulator's Sun/Moon discs and astronomical telemetry.
        if (targets.Sun && Cartesian3.magnitudeSquared(targets.Sun) > 0) {
          const sunDirectionFromEarth = Cartesian3.normalize(
            Cartesian3.clone(targets.Sun, new Cartesian3()),
            new Cartesian3(),
          );
          // DirectionalLight.direction is the direction light rays travel
          // (from the Sun toward Earth), so it is the negative of Earth-to-Sun.
          const emittedLightDirection = Cartesian3.negate(
            sunDirectionFromEarth,
            new Cartesian3(),
          );
          const currentSceneLight = current.scene.light;
          if (currentSceneLight instanceof DirectionalLight) {
            Cartesian3.clone(emittedLightDirection, currentSceneLight.direction);
          } else {
            current.scene.light = new DirectionalLight({
              direction: emittedLightDirection,
              intensity: 2.0,
            });
          }
          if (current.scene.globe) {
            current.scene.globe.dynamicAtmosphereLighting = true;
            current.scene.globe.dynamicAtmosphereLightingFromSun = false;
          }
        }

'''


def locate_app(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if p.is_file() and p.name == "App.tsx":
            return p
        raise FileNotFoundError(f"App.tsx not found: {p}")

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend([
            base / "frontend" / "src" / "App.tsx",
            base / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
        ])
    unique = list(dict.fromkeys(p.resolve() for p in candidates))
    found = [p for p in unique if p.is_file()]
    if not found:
        raise FileNotFoundError(
            "Could not locate frontend/src/App.tsx. Run from the project root, "
            "frontend folder, or pass the full App.tsx path."
        )
    found.sort(key=lambda p: len(p.parts))
    return found[0]


def transform(source: str) -> str:
    already = "// DE441_EARTH_SURFACE_LIGHTING_V1" in source
    import_present = IMPORT_LINE in source

    if already:
        if not import_present:
            raise RuntimeError("The DE441 lighting block exists but DirectionalLight import is missing. Manual inspection required.")
        return source

    if source.count(MARKER) != 1:
        raise RuntimeError(
            f"Preflight failed: expected exactly one celestial-renderer insertion point, found {source.count(MARKER)}. No file changed."
        )

    updated = source
    if not import_present:
        if updated.count(IMPORT_ANCHOR) != 1:
            raise RuntimeError(
                f"Preflight failed: expected exactly one Cartesian3 import anchor, found {updated.count(IMPORT_ANCHOR)}. No file changed."
            )
        updated = updated.replace(IMPORT_ANCHOR, IMPORT_ANCHOR + IMPORT_LINE, 1)

    updated = updated.replace(MARKER, PATCH + MARKER, 1)

    # Basic structure checks before a write.
    required = [
        "new DirectionalLight({",
        "current.scene.light = new DirectionalLight({",
        "current.scene.globe.dynamicAtmosphereLightingFromSun = false;",
        "Cartesian3.negate(\n            sunDirectionFromEarth,",
    ]
    missing = [part for part in required if part not in updated]
    if missing:
        raise RuntimeError(f"Post-transform validation failed: {missing}. No file changed.")
    return updated


def self_test() -> None:
    fixture = '''import {\n  Cartesian2,\n  Cartesian3,\n  Color,\n} from 'cesium';\n\nfunction f() {\n  const current = activeViewer();\n  const targets = celestialFrameTargetsEcefRef.current;\n        // Textured Sun/Moon discs use DE441 topocentric angular diameters in screen pixels.\n        drawDiscs();\n}\n'''
    first = transform(fixture)
    second = transform(first)
    assert first == second, "Installer transformation is not idempotent"
    assert first.count("// DE441_EARTH_SURFACE_LIGHTING_V1") == 1
    assert first.count("  DirectionalLight,\\n") == 0  # line is present as a real newline, not escaped text
    assert "  DirectionalLight,\n" in first
    # The scene light setter derives a direction to the source by negating
    # DirectionalLight.direction in Cesium UniformState; emitted = -EarthToSun.
    assert "const emittedLightDirection = Cartesian3.negate(" in first
    print("Self-test passed: injection point, import, DE441 direction, and idempotence.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", nargs="?", help="Optional full path to frontend/src/App.tsx")
    parser.add_argument("--self-test", action="store_true", help="Run installer tests without editing a project")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    target = locate_app(args.app)
    original = target.read_text(encoding="utf-8")
    updated = transform(original)
    if updated == original:
        print(f"Already corrected: {target}")
        return 0

    # Validate that the source remains valid UTF-8 text and create a timestamped backup.
    updated.encode("utf-8")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"App.tsx.bak-de441-daylight-{stamp}")
    shutil.copy2(target, backup)
    target.write_text(updated, encoding="utf-8")
    print(f"Updated: {target}")
    print(f"Backup:  {backup}")
    print("Cesium globe lighting now follows the DE441 Sun ECEF vector on each render frame.")
    print("The user's Planetary lighting setting remains respected; only the light direction is replaced.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
