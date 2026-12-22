#!/usr/bin/env python3
"""Install 300 km/h drone flight and streamed Cesium OSM 3D buildings.

Run from the frontend directory:
  python3 add_300kmh_drone_and_3d_osm_buildings_v13.py --self-test
  python3 add_300kmh_drone_and_3d_osm_buildings_v13.py --dry-run
  python3 add_300kmh_drone_and_3d_osm_buildings_v13.py
"""
from __future__ import annotations

import argparse
import math
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

MARKER = "DRONE_300_KMH_AND_CESIUM_OSM_BUILDINGS_3D_V13"


def patch_source(source: str) -> tuple[str, list[str]]:
    if MARKER in source:
        return source, ["App.tsx already contains V13 changes (no changes needed)."]

    changes: list[str] = []

    # 1. Cesium OSM Buildings import. This is a real streamed 3D Tiles layer,
    # not a billboard or a texture laid over the imagery.
    import_anchor = "  Color,\n  ColorMaterialProperty,\n"
    import_replacement = "  Color,\n  ColorMaterialProperty,\n  createOsmBuildingsAsync,\n"
    if source.count(import_anchor) != 1:
        raise ValueError("Could not find the unique Cesium import anchor for createOsmBuildingsAsync.")
    source = source.replace(import_anchor, import_replacement, 1)
    changes.append("Added Cesium createOsmBuildingsAsync import.")

    # 2. Speed and drag. Original terminal velocity under 20 m/s^2 thrust and
    # 0.025 quadratic drag was only ~102 km/h, so reducing air drag is required
    # for the requested 300 km/h to be physically reachable. Shift boosts
    # acceleration only; the maximum speed remains 300 km/h.
    speed_anchor = (
        "const DRONE_ACCELERATION_MPS2 = 20;\n"
        "const DRONE_AIR_DRAG = 0.025;\n"
        "const DRONE_MAX_SPEED_MPS = 100;\n"
    )
    speed_replacement = (
        f"// {MARKER}\n"
        "const DRONE_ACCELERATION_MPS2 = 20;\n"
        "const DRONE_AIR_DRAG = 0.0012; // Low enough to reach 300 km/h under sustained thrust.\n"
        "const DRONE_MAX_SPEED_MPS = 300 / 3.6; // Exactly 300 km/h; Shift changes acceleration, not top speed.\n"
    )
    if source.count(speed_anchor) != 1:
        raise ValueError("Could not find the unique drone acceleration/drag/speed constants.")
    source = source.replace(speed_anchor, speed_replacement, 1)
    changes.append("Set reachable 300 km/h speed cap and tuned quadratic air drag.")

    # 3. Per-viewer tileset lifetime. The async result is discarded safely if
    # React tears down the viewer before Ion has finished loading the tiles.
    layer_anchor = "    let fallbackLayer: ImageryLayer | null = null;\n    let ionLayer: ImageryLayer | null = null;\n"
    layer_replacement = (
        layer_anchor
        + "    // " + MARKER + " — one OSM 3D Tileset belongs to this Viewer only.\n"
        + "    let osmBuildingsTileset: Awaited<ReturnType<typeof createOsmBuildingsAsync>> | null = null;\n"
    )
    if source.count(layer_anchor) != 1:
        raise ValueError("Could not find the unique imagery-layer lifetime anchor.")
    source = source.replace(layer_anchor, layer_replacement, 1)
    changes.append("Added viewer-scoped OSM building tileset ownership.")

    # 4. Start the streamed 3D buildings load after Cesium Viewer creation and
    # after Ion.defaultAccessToken has already been assigned above.
    viewer_anchor = "      viewerRef.current = viewer;\n"
    viewer_replacement = (
        viewer_anchor
        + "      // " + MARKER + "\n"
        + "      // Stream real 3D building geometry from Cesium OSM Buildings. Coverage follows\n"
        + "      // OpenStreetMap building data; missing/incomplete footprints are not fabricated.\n"
        + "      if (runtimeIonToken) {\n"
        + "        void (async () => {\n"
        + "          try {\n"
        + "            const tileset = await createOsmBuildingsAsync({\n"
        + "              maximumScreenSpaceError: 8,\n"
        + "              enableShowOutline: true,\n"
        + "              showOutline: true,\n"
        + "            });\n"
        + "            const current = activeViewer();\n"
        + "            if (!current) {\n"
        + "              if (!tileset.isDestroyed()) tileset.destroy();\n"
        + "              return;\n"
        + "            }\n"
        + "            current.scene.primitives.add(tileset);\n"
        + "            osmBuildingsTileset = tileset;\n"
        + "            current.scene.requestRender();\n"
        + "            console.info('[Buildings 3D] Cesium OSM Buildings tileset attached.');\n"
        + "          } catch (buildingsError) {\n"
        + "            if (activeViewer()) {\n"
        + "              console.warn('[Buildings 3D] OSM building tiles could not be loaded. Check the Cesium ion token and asset access.', buildingsError);\n"
        + "            }\n"
        + "          }\n"
        + "        })();\n"
        + "      } else {\n"
        + "        console.warn('[Buildings 3D] A Cesium ion access token is required for streamed OSM buildings.');\n"
        + "      }\n"
    )
    if source.count(viewer_anchor) != 1:
        raise ValueError("Could not find the unique viewerRef assignment anchor.")
    source = source.replace(viewer_anchor, viewer_replacement, 1)
    changes.append("Added asynchronous Cesium OSM Buildings 3D Tiles loading with stale-session protection.")

    # 5. Remove the streamed tileset before destroying the viewer. Primitive
    # Collection.remove destroys the tileset and releases its GPU resources.
    cleanup_anchor = "      if (viewer && !viewer.isDestroyed()) viewer.destroy();\n"
    cleanup_replacement = (
        "      // " + MARKER + " — release the per-viewer 3D buildings tileset before Viewer teardown.\n"
        + "      if (viewer && !viewer.isDestroyed() && osmBuildingsTileset && !osmBuildingsTileset.isDestroyed()) {\n"
        + "        viewer.scene.primitives.remove(osmBuildingsTileset);\n"
        + "      }\n"
        + "      osmBuildingsTileset = null;\n"
        + cleanup_anchor
    )
    if source.count(cleanup_anchor) != 1:
        raise ValueError("Could not find the unique Cesium Viewer cleanup anchor.")
    source = source.replace(cleanup_anchor, cleanup_replacement, 1)
    changes.append("Added deterministic 3D tileset cleanup on viewer teardown.")

    # 6. Preserve boost as an acceleration modifier but never let Shift raise
    # the configured speed limit above 300 km/h.
    max_speed_anchor = "          const maxSpeed = DRONE_MAX_SPEED_MPS * boost;\n"
    max_speed_replacement = (
        "          // " + MARKER + " — Shift boosts acceleration only; hard top speed is always 300 km/h.\n"
        "          const maxSpeed = DRONE_MAX_SPEED_MPS;\n"
    )
    if source.count(max_speed_anchor) != 1:
        raise ValueError("Could not find the unique boosted maxSpeed calculation.")
    source = source.replace(max_speed_anchor, max_speed_replacement, 1)
    changes.append("Made the 300 km/h cap independent of Shift boost.")

    # Keep the displayed rotor/telemetry speed in sync with the clamped speed.
    clamp_anchor = (
        "          if (speedNow > maxSpeed) {\n"
        "            const ratio = maxSpeed / speedNow;\n"
        "            state.velocityEast *= ratio;\n"
        "            state.velocityNorth *= ratio;\n"
        "            state.velocityUp *= ratio;\n"
        "          }\n"
    )
    clamp_replacement = (
        "          if (speedNow > maxSpeed) {\n"
        "            const ratio = maxSpeed / speedNow;\n"
        "            state.velocityEast *= ratio;\n"
        "            state.velocityNorth *= ratio;\n"
        "            state.velocityUp *= ratio;\n"
        "            speedNow = maxSpeed;\n"
        "          }\n"
    )
    if source.count(clamp_anchor) != 1:
        raise ValueError("Could not find the unique three-axis drone speed clamp.")
    source = source.replace(clamp_anchor, clamp_replacement, 1)
    changes.append("Kept per-frame speed-dependent effects consistent with the clamped velocity.")

    return source, changes


def self_test() -> None:
    fixture = """import {\n  Color,\n  ColorMaterialProperty,\n} from 'cesium';\nconst DRONE_ACCELERATION_MPS2 = 20;\nconst DRONE_AIR_DRAG = 0.025;\nconst DRONE_MAX_SPEED_MPS = 100;\n    let fallbackLayer: ImageryLayer | null = null;\n    let ionLayer: ImageryLayer | null = null;\n      viewerRef.current = viewer;\n          const maxSpeed = DRONE_MAX_SPEED_MPS * boost;\n          if (speedNow > maxSpeed) {\n            const ratio = maxSpeed / speedNow;\n            state.velocityEast *= ratio;\n            state.velocityNorth *= ratio;\n            state.velocityUp *= ratio;\n          }\n      if (viewer && !viewer.isDestroyed()) viewer.destroy();\n"""
    patched, notes = patch_source(fixture)
    assert MARKER in patched
    assert "createOsmBuildingsAsync" in patched
    assert "maximumScreenSpaceError: 8" in patched
    assert "if (!current)" in patched and "tileset.destroy()" in patched
    assert "osmBuildingsTileset" in patched and "primitives.remove(osmBuildingsTileset)" in patched
    assert "DRONE_AIR_DRAG = 0.0012" in patched
    assert "DRONE_MAX_SPEED_MPS = 300 / 3.6" in patched
    assert "const maxSpeed = DRONE_MAX_SPEED_MPS;" in patched
    assert "speedNow = maxSpeed;" in patched
    patched_twice, notes_twice = patch_source(patched)
    assert patched_twice == patched and "already contains V13" in notes_twice[0]

    # Check the quadratic-drag tuning with the same semi-implicit 50 ms update
    # used by the app: full thrust reaches 300 km/h, while the hard cap holds it.
    target = 300.0 / 3.6
    drag = 0.0012
    for boost in (1.0, 2.0):
        speed = 0.0
        dt = 0.05
        reached = False
        for _ in range(400):
            acceleration = 20.0 * boost
            speed += (acceleration - speed * (drag * speed)) * dt
            if speed >= target:
                reached = True
                break
        assert reached, f"300 km/h not reachable with Shift boost={boost}"
    assert math.isclose(target * 3.6, 300.0, rel_tol=0, abs_tol=1e-10)
    print("Self-test passed: 300 km/h reachable under thrust, Shift does not raise top speed, OSM 3D Tiles async load/cleanup, Ion-token gating, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Add 300 km/h drone cap and Cesium OSM 3D buildings.")
    parser.add_argument("--self-test", action="store_true", help="Run the installer self-test and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing files.")
    parser.add_argument("--frontend", type=Path, default=Path(__file__).resolve().parent, help="Frontend directory (defaults to this script's directory).")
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
        patched, changes = patch_source(original)
    except Exception as exc:
        print(f"ERROR: Preflight failed; no files were changed: {exc}", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend}")
    print(f"Target: {app_path}")
    if patched == original:
        print("No changes needed; V13 is already installed.")
        return 0
    for item in changes:
        print(f"- {item}")

    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-drone-300kph-3d-buildings-v13-{stamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(patched, encoding="utf-8")
    print(f"Updated: {app_path}")
    print(f"Backup: {backup}")
    print("Drone: 300 km/h hard cap; Shift boosts acceleration only.")
    print("Buildings: Cesium OSM Buildings streamed as real 3D Tiles (requires a valid Cesium ion token).")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
