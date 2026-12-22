#!/usr/bin/env python3
"""Replace boxy OSM extrusions with Google Photorealistic 3D Tiles via Cesium ion.

Requires the local V13 + V14 drone/buildings changes to already be installed.
Run from frontend:
  python3 switch_osm_to_google_photorealistic_3d_tiles_v15.py --self-test
  python3 switch_osm_to_google_photorealistic_3d_tiles_v15.py --dry-run
  python3 switch_osm_to_google_photorealistic_3d_tiles_v15.py
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

MARKER = "GOOGLE_PHOTOREALISTIC_3D_TILES_V15"
IMPORT_OLD = "  createOsmBuildingsAsync,\n"
IMPORT_NEW = "  IonGeocodeProviderType,\n  createGooglePhotorealistic3DTileset,\n"
VAR_OLD = "    let osmBuildingsTileset: Awaited<ReturnType<typeof createOsmBuildingsAsync>> | null = null;\n"
VAR_NEW = "    // " + MARKER + " — one photorealistic mesh tileset belongs to this Viewer only.\n    let photorealisticTileset: Awaited<ReturnType<typeof createGooglePhotorealistic3DTileset>> | null = null;\n"

START_ANCHOR = (
    "      // DRONE_300_KMH_AND_CESIUM_OSM_BUILDINGS_3D_V13\n"
    "      // Stream real 3D building geometry from Cesium OSM Buildings. Coverage follows\n"
)
END_ANCHOR = "      // CESIUM_OPTIONAL_SUN_MOON_GUARD_V1\n"

NEW_LAYER_BLOCK = '''      // GOOGLE_PHOTOREALISTIC_3D_TILES_V15
      // Google Photorealistic 3D Tiles are textured reality meshes (buildings, roofs,
      // trees and terrain), not OSM footprint extrusions. The official Cesium helper
      // streams the partner asset through the already-configured Cesium ion token.
      if (runtimeIonToken) {
        void (async () => {
          let loadedTileset: Awaited<ReturnType<typeof createGooglePhotorealistic3DTileset>> | null = null;
          try {
            loadedTileset = await createGooglePhotorealistic3DTileset(
              { onlyUsingWithGoogleGeocoder: true },
              {
                maximumScreenSpaceError: 12,
                cacheBytes: 768 * 1024 * 1024,
                maximumCacheOverflowBytes: 256 * 1024 * 1024,
              },
            );
            const current = activeViewer();
            if (!current) {
              if (!loadedTileset.isDestroyed()) loadedTileset.destroy();
              return;
            }
            current.scene.primitives.add(loadedTileset);
            photorealisticTileset = loadedTileset;
            // Google Photorealistic 3D Tiles include their own terrain and surface
            // imagery. Keep Cesium's terrain provider alive for sampleTerrainMostDetailed
            // (drone AGL), but hide the duplicate globe/imagery renderer.
            if (current.scene.globe) current.scene.globe.show = false;
            if (ionLayer) ionLayer.show = false;
            if (fallbackLayer) fallbackLayer.show = false;
            current.scene.requestRender();
            console.info('[Buildings 3D] Google Photorealistic 3D Tiles attached via Cesium ion.');
          } catch (photorealisticError) {
            if (loadedTileset && !loadedTileset.isDestroyed()) loadedTileset.destroy();
            const current = activeViewer();
            if (current) {
              if (current.scene.globe) current.scene.globe.show = true;
              if (ionLayer) ionLayer.show = true;
              if (fallbackLayer) fallbackLayer.show = true;
              current.scene.requestRender();
              console.error(
                '[Buildings 3D] Google Photorealistic 3D Tiles could not be loaded. Check Cesium ion token permissions and that Google Photorealistic 3D Tiles are enabled for the account.',
                photorealisticError,
              );
            }
          }
        })();
      } else {
        console.warn('[Buildings 3D] A Cesium ion token is required for Google Photorealistic 3D Tiles.');
      }
'''

CLEANUP_OLD = '''      // DRONE_300_KMH_AND_CESIUM_OSM_BUILDINGS_3D_V13 — release the per-viewer 3D buildings tileset before Viewer teardown.
      if (viewer && !viewer.isDestroyed() && osmBuildingsTileset && !osmBuildingsTileset.isDestroyed()) {
        viewer.scene.primitives.remove(osmBuildingsTileset);
      }
      osmBuildingsTileset = null;
'''
CLEANUP_NEW = '''      // GOOGLE_PHOTOREALISTIC_3D_TILES_V15 — release the per-viewer reality mesh before Viewer teardown.
      if (viewer && !viewer.isDestroyed() && photorealisticTileset && !photorealisticTileset.isDestroyed()) {
        viewer.scene.primitives.remove(photorealisticTileset);
      }
      photorealisticTileset = null;
'''


def patch_source(source: str) -> tuple[str, list[str]]:
    if MARKER in source:
        return source, ["App.tsx already contains V15 Google Photorealistic 3D Tiles changes."]

    required = [
        "DRONE_MAX_SPEED_MPS = 300 / 3.6",
        "OSM_BUILDINGS_MAX_SCREEN_SPACE_ERROR_RUNTIME_PROPERTY_V14",
        "createOsmBuildingsAsync",
        "let osmBuildingsTileset:",
        "geocoder: false,",
        "if (viewer && !viewer.isDestroyed()) viewer.destroy();",
    ]
    missing = [needle for needle in required if needle not in source]
    if missing:
        raise ValueError(
            "This patch expects V13 + V14 to be installed in frontend/src/App.tsx. "
            "Missing markers: " + ", ".join(missing)
        )

    changes: list[str] = []

    if source.count(IMPORT_OLD) != 1:
        raise ValueError("Could not find the unique createOsmBuildingsAsync import.")
    source = source.replace(IMPORT_OLD, IMPORT_NEW, 1)
    changes.append("Replaced OSM Buildings factory with Cesium's Google Photorealistic 3D Tiles helper.")

    if source.count(VAR_OLD) != 1:
        raise ValueError("Could not find the unique viewer-scoped OSM tileset reference.")
    source = source.replace(VAR_OLD, VAR_NEW, 1)
    changes.append("Changed tileset ownership to a viewer-scoped photorealistic mesh.")

    # Google Photorealistic 3D Tiles must be paired with the Google geocoder.
    if source.count("        geocoder: false,\n") != 1:
        raise ValueError("Could not find the unique Viewer geocoder option.")
    source = source.replace(
        "        geocoder: false,\n",
        "        geocoder: IonGeocodeProviderType.GOOGLE,\n",
        1,
    )
    changes.append("Configured the Cesium Viewer to use the required Google geocoder.")

    if source.count(START_ANCHOR) != 1:
        raise ValueError("Could not find the unique V13 OSM Buildings loading block.")
    start = source.index(START_ANCHOR)
    end = source.find(END_ANCHOR, start)
    if end < 0:
        raise ValueError("Could not find the end of the V13 building loader before Cesium scene setup.")
    source = source[:start] + NEW_LAYER_BLOCK + source[end:]
    changes.append("Replaced boxy OSM building extrusions with Google Photorealistic 3D Tiles.")

    if source.count(CLEANUP_OLD) != 1:
        raise ValueError("Could not find the unique V13 OSM tileset cleanup block.")
    source = source.replace(CLEANUP_OLD, CLEANUP_NEW, 1)
    changes.append("Added deterministic cleanup for the photorealistic tileset on Viewer teardown.")

    if "createOsmBuildingsAsync" in source or "osmBuildingsTileset" in source:
        raise ValueError("An OSM Buildings loader/reference remains after replacement; refusing partial installation.")

    return source, changes


def self_test() -> None:
    # A compact but representative source fixture after the V13/V14 installers.
    fixture = '''import {
  Color,
  ColorMaterialProperty,
  createOsmBuildingsAsync,
} from 'cesium';
const DRONE_MAX_SPEED_MPS = 300 / 3.6;
// OSM_BUILDINGS_MAX_SCREEN_SPACE_ERROR_RUNTIME_PROPERTY_V14
function viewerSetup() {
        geocoder: false,
    let fallbackLayer: ImageryLayer | null = null;
    let ionLayer: ImageryLayer | null = null;
    let osmBuildingsTileset: Awaited<ReturnType<typeof createOsmBuildingsAsync>> | null = null;
    // Existing terrain sampler uses sampleTerrainMostDetailed and remains unchanged.
      viewerRef.current = viewer;
      // DRONE_300_KMH_AND_CESIUM_OSM_BUILDINGS_3D_V13
      // Stream real 3D building geometry from Cesium OSM Buildings. Coverage follows
      // OpenStreetMap building data; missing/incomplete footprints are not fabricated.
      if (runtimeIonToken) {
        void (async () => {
          try {
            const tileset = await createOsmBuildingsAsync({
              enableShowOutline: true,
              showOutline: true,
            });
            // OSM_BUILDINGS_MAX_SCREEN_SPACE_ERROR_RUNTIME_PROPERTY_V14
            tileset.maximumScreenSpaceError = 8;
            const current = activeViewer();
            if (!current) {
              if (!tileset.isDestroyed()) tileset.destroy();
              return;
            }
            current.scene.primitives.add(tileset);
            osmBuildingsTileset = tileset;
            current.scene.requestRender();
            console.info('[Buildings 3D] Cesium OSM Buildings tileset attached.');
          } catch (buildingsError) {
            if (activeViewer()) {
              console.warn('[Buildings 3D] OSM building tiles could not be loaded.', buildingsError);
            }
          }
        })();
      } else {
        console.warn('[Buildings 3D] A Cesium ion access token is required.');
      }
      // CESIUM_OPTIONAL_SUN_MOON_GUARD_V1
      // DRONE_300_KMH_AND_CESIUM_OSM_BUILDINGS_3D_V13 — release the per-viewer 3D buildings tileset before Viewer teardown.
      if (viewer && !viewer.isDestroyed() && osmBuildingsTileset && !osmBuildingsTileset.isDestroyed()) {
        viewer.scene.primitives.remove(osmBuildingsTileset);
      }
      osmBuildingsTileset = null;
      if (viewer && !viewer.isDestroyed()) viewer.destroy();
}
'''
    patched, notes = patch_source(fixture)
    assert MARKER in patched
    assert "createGooglePhotorealistic3DTileset" in patched
    assert "IonGeocodeProviderType.GOOGLE" in patched
    assert "onlyUsingWithGoogleGeocoder: true" in patched
    assert "maximumScreenSpaceError: 12" in patched
    assert "cacheBytes: 768 * 1024 * 1024" in patched
    assert "current.scene.globe.show = false" in patched
    assert "sampleTerrainMostDetailed" in patched  # preserved in surrounding App source contract
    assert "createOsmBuildingsAsync" not in patched
    assert "osmBuildingsTileset" not in patched
    assert "photorealisticTileset" in patched
    assert "primitives.remove(photorealisticTileset)" in patched
    patched_twice, notes_twice = patch_source(patched)
    assert patched_twice == patched and "already contains V15" in notes_twice[0]
    print("Self-test passed: Google Photorealistic 3D Tiles loader, Google geocoder pairing, OSM removal, globe/imagery handoff, Ion-token path, viewer cleanup, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Replace Cesium OSM extrusions with Google Photorealistic 3D Tiles.")
    parser.add_argument("--self-test", action="store_true", help="Run installer self-test and exit.")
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
        print("V15 is already installed; no changes needed.")
        return 0
    for item in changes:
        print(f"- {item}")

    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-google-photorealistic-3d-tiles-v15-{stamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(patched, encoding="utf-8")
    print(f"Updated: {app_path}")
    print(f"Backup: {backup}")
    print("Buildings: Google Photorealistic 3D Tiles via Cesium ion; OSM box extrusions removed.")
    print("Google geocoder enabled as required by the Photorealistic 3D Tiles integration.")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
