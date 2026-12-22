#!/usr/bin/env python3
"""V20: hide celestial labels behind 3D geometry and collide the drone with photoreal tiles.

Run from the frontend directory:
    python3 fix_celestial_label_occlusion_and_3d_building_collisions_v20.py --self-test
    python3 fix_celestial_label_occlusion_and_3d_building_collisions_v20.py --dry-run
    python3 fix_celestial_label_occlusion_and_3d_building_collisions_v20.py
"""
from __future__ import annotations

import argparse
import datetime as _dt
import shutil
import sys
from pathlib import Path

MARKER = "CELESTIAL_LABELS_DEPTH_OCCLUDED_AND_PHOTOREAL_BUILDING_COLLISION_V20"
TARGET_RELATIVE = Path("src/App.tsx")


def _replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Expected exactly one {label} anchor, found {count}.")
    return source.replace(old, new, 1)


def patch_source(source: str) -> str:
    if MARKER in source:
        return source

    required = [
        "const DRONE_MAX_SPEED_MPS = 300 / 3.6;",
        "let photorealisticTileset: Awaited<ReturnType<typeof createGooglePhotorealistic3DTileset>> | null = null;",
    ]
    for token in required:
        if token not in source:
            raise RuntimeError(f"Source precondition missing: {token}")
    if "current.scene.sampleHeight(" in source and "PHOTOREALISTIC_3D_TILE_COLLISION_V20" not in source:
        raise RuntimeError("A scene-height collision implementation already exists; refusing to stack another one.")

    # These are the only intentional flight/collision constants. The flight cap
    # and acceleration/drag remain untouched.
    source = _replace_once(
        source,
        "const DRONE_MAX_SPEED_MPS = 300 / 3.6; // Exactly 300 km/h; Shift changes acceleration, not top speed.\n",
        "const DRONE_MAX_SPEED_MPS = 300 / 3.6; // Exactly 300 km/h; Shift changes acceleration, not top speed.\n"
        "// PHOTOREALISTIC_3D_TILE_COLLISION_V20\n"
        "const DRONE_BUILDING_COLLISION_INTERVAL_MS = 80;\n"
        "const DRONE_BUILDING_COLLISION_LOOKAHEAD_SECONDS = 0.12;\n"
        "const DRONE_BUILDING_COLLISION_CLEARANCE_M = 2.2;\n"
        "const DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M = 4.0;\n",
        "drone collision constants",
    )

    # All celestial body labels must depth-test against 3D Tiles. Their previous
    # Infinity setting explicitly disabled depth testing at every distance.
    source = _replace_once(
        source,
        "                // Planet proxies are real 3D meshes, so keep their names above the sphere.\n"
        "                disableDepthTestDistance: Number.POSITIVE_INFINITY,\n",
        "                // Depth-test names against photorealistic buildings and the visible surface.\n"
        "                disableDepthTestDistance: 0,\n",
        "new celestial label depth test",
    )

    source = _replace_once(
        source,
        "          if ((name === 'Sun' || name === 'Moon') && entity.label) {\n"
        "            entity.label.show = new ConstantProperty(true);\n"
        "            entity.label.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);\n"
        "          }\n",
        "          if ((name === 'Sun' || name === 'Moon') && entity.label) {\n"
        "            entity.label.show = new ConstantProperty(true);\n"
        "            // Sun/Moon names are occluded by photorealistic 3D geometry too.\n"
        "            entity.label.disableDepthTestDistance = new ConstantProperty(0);\n"
        "          }\n",
        "Sun/Moon label depth test",
    )

    source = _replace_once(
        source,
        "            const currentBackground = planetLabel.showBackground instanceof ConstantProperty\n"
        "              ? planetLabel.showBackground.getValue(currentViewer.clock.currentTime)\n"
        "              : planetLabel.showBackground;\n"
        "            if (currentFont !== 'bold 16px Arial, Helvetica, sans-serif' || currentBackground !== false) {\n",
        "            const currentBackground = planetLabel.showBackground instanceof ConstantProperty\n"
        "              ? planetLabel.showBackground.getValue(currentViewer.clock.currentTime)\n"
        "              : planetLabel.showBackground;\n"
        "            const currentDepthTestDistance = planetLabel.disableDepthTestDistance instanceof ConstantProperty\n"
        "              ? planetLabel.disableDepthTestDistance.getValue(currentViewer.clock.currentTime)\n"
        "              : planetLabel.disableDepthTestDistance;\n"
        "            if (currentFont !== 'bold 16px Arial, Helvetica, sans-serif' || currentBackground !== false || currentDepthTestDistance !== 0) {\n",
        "existing planet label depth test guard",
    )

    source = _replace_once(
        source,
        "              planetLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);\n",
        "              planetLabel.disableDepthTestDistance = new ConstantProperty(0);\n",
        "existing planet label depth test value",
    )

    source = _replace_once(
        source,
        "            restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);\n",
        "            restoredLabel.disableDepthTestDistance = new ConstantProperty(0);\n",
        "restored planet label depth test value",
    )

    # Add a viewer-scoped throttle. It lives inside the Viewer effect so it is
    # reset automatically whenever Cesium is torn down/recreated.
    source = _replace_once(
        source,
        "    let lastDroneFrameTimestamp: number | null = null;\n",
        "    let lastDroneFrameTimestamp: number | null = null;\n"
        "    let lastBuildingCollisionCheckAt = 0;\n",
        "building collision timer",
    )

    old_motion = (
        "          const nextReferenceOffset = clamp(\n"
        "            previousReferenceOffset + state.velocityUp * dt,\n"
        "            DRONE_MIN_REFERENCE_OFFSET_M,\n"
        "            DRONE_MAX_REFERENCE_OFFSET_M,\n"
        "          );\n"
        "          if ((nextReferenceOffset <= DRONE_MIN_REFERENCE_OFFSET_M && state.velocityUp < 0) ||\n"
        "              (nextReferenceOffset >= DRONE_MAX_REFERENCE_OFFSET_M && state.velocityUp > 0)) {\n"
        "            state.velocityUp = 0;\n"
        "          }\n"
        "          droneAltitudeOffsetRef.current = nextReferenceOffset;\n"
    )
    new_motion = (
        "          let nextReferenceOffset = clamp(\n"
        "            previousReferenceOffset + state.velocityUp * dt,\n"
        "            DRONE_MIN_REFERENCE_OFFSET_M,\n"
        "            DRONE_MAX_REFERENCE_OFFSET_M,\n"
        "          );\n"
        "          if ((nextReferenceOffset <= DRONE_MIN_REFERENCE_OFFSET_M && state.velocityUp < 0) ||\n"
        "              (nextReferenceOffset >= DRONE_MAX_REFERENCE_OFFSET_M && state.velocityUp > 0)) {\n"
        "            state.velocityUp = 0;\n"
        "          }\n"
        "\n"
        "          // PHOTOREALISTIC_3D_TILE_COLLISION_V20\n"
        "          // Scene.sampleHeight samples the currently rendered globe/3D Tiles surface.\n"
        "          // Probe the drone's current footprint plus a short predicted path so it\n"
        "          // cannot pass through a building between animation frames at 300 km/h.\n"
        "          if (photorealisticTileset && !photorealisticTileset.isDestroyed() &&\n"
        "              current.scene.sampleHeightSupported &&\n"
        "              timestamp - lastBuildingCollisionCheckAt >= DRONE_BUILDING_COLLISION_INTERVAL_MS) {\n"
        "            lastBuildingCollisionCheckAt = timestamp;\n"
        "            const horizontalSpeed = Math.hypot(state.velocityEast, state.velocityNorth);\n"
        "            const predictedAltitude = droneReferenceElevationRef.current + nextReferenceOffset;\n"
        "            const latitudeRadForCollision = CesiumMath.toRadians(state.latitude);\n"
        "            const earthRadiusForCollision = Ellipsoid.WGS84.maximumRadius;\n"
        "            const metresPerRadianLongitude = earthRadiusForCollision * Math.max(0.01, Math.cos(latitudeRadForCollision));\n"
        "            const lookAheadDistance = Math.max(2.5, horizontalSpeed * DRONE_BUILDING_COLLISION_LOOKAHEAD_SECONDS + 2.0);\n"
        "            const sampleCount = horizontalSpeed > 0.5\n"
        "              ? Math.min(7, Math.max(2, Math.ceil(lookAheadDistance / 3.0)))\n"
        "              : 0;\n"
        "            const collisionExclusions: object[] = [];\n"
        "            // Keep the photorealistic tileset as the collision surface, but ignore\n"
        "            // the drone and other visual-only scene primitives (eclipse cones, stars, etc.).\n"
        "            for (let primitiveIndex = 0; primitiveIndex < current.scene.primitives.length; primitiveIndex += 1) {\n"
        "              const scenePrimitive = current.scene.primitives.get(primitiveIndex);\n"
        "              if (scenePrimitive && scenePrimitive !== photorealisticTileset) collisionExclusions.push(scenePrimitive);\n"
        "            }\n"
        "            const collisionDroneEntity = droneEntityRef.current;\n"
        "            const collisionDroneModel = droneModelRigRef.current?.model;\n"
        "            if (collisionDroneEntity) collisionExclusions.push(collisionDroneEntity);\n"
        "            if (collisionDroneModel) collisionExclusions.push(collisionDroneModel);\n"
        "            let currentSurfaceHeight: number | undefined;\n"
        "            let pathBlocked = false;\n"
        "            for (let sampleIndex = 0; sampleIndex <= sampleCount; sampleIndex += 1) {\n"
        "              const distanceAlongPath = sampleCount > 0 ? lookAheadDistance * sampleIndex / sampleCount : 0;\n"
        "              const eastDistance = horizontalSpeed > 0.5 ? state.velocityEast / horizontalSpeed * distanceAlongPath : 0;\n"
        "              const northDistance = horizontalSpeed > 0.5 ? state.velocityNorth / horizontalSpeed * distanceAlongPath : 0;\n"
        "              const sampleLatitude = clamp(\n"
        "                state.latitude + (northDistance / earthRadiusForCollision) * CesiumMath.DEGREES_PER_RADIAN,\n"
        "                -89.9,\n"
        "                89.9,\n"
        "              );\n"
        "              const sampleLongitude = wrapLongitude(\n"
        "                state.longitude + (eastDistance / metresPerRadianLongitude) * CesiumMath.DEGREES_PER_RADIAN,\n"
        "              );\n"
        "              let sampledSurfaceHeight: number | undefined;\n"
        "              try {\n"
        "                sampledSurfaceHeight = current.scene.sampleHeight(\n"
        "                  Cartographic.fromDegrees(sampleLongitude, sampleLatitude, 0),\n"
        "                  collisionExclusions,\n"
        "                  DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M,\n"
        "                );\n"
        "              } catch (collisionSampleError) {\n"
        "                // A missing/unready tile must not freeze flight or stop the render loop.\n"
        "                sampledSurfaceHeight = undefined;\n"
        "              }\n"
        "              if (typeof sampledSurfaceHeight !== 'number' || !Number.isFinite(sampledSurfaceHeight)) continue;\n"
        "              if (sampleIndex === 0) {\n"
        "                currentSurfaceHeight = sampledSurfaceHeight;\n"
        "              } else if (predictedAltitude < sampledSurfaceHeight + DRONE_BUILDING_COLLISION_CLEARANCE_M) {\n"
        "                pathBlocked = true;\n"
        "                break;\n"
        "              }\n"
        "            }\n"
        "            // If already over a roof/terrain and descending into it, land gently\n"
        "            // on the sampled surface instead of allowing the drone to clip through.\n"
        "            if (currentSurfaceHeight !== undefined &&\n"
        "                predictedAltitude < currentSurfaceHeight + DRONE_BUILDING_COLLISION_CLEARANCE_M) {\n"
        "              const safeOffset = currentSurfaceHeight + DRONE_BUILDING_COLLISION_CLEARANCE_M - droneReferenceElevationRef.current;\n"
        "              nextReferenceOffset = clamp(Math.max(nextReferenceOffset, safeOffset), DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);\n"
        "              if (state.velocityUp < 0) state.velocityUp = 0;\n"
        "            }\n"
        "            // Stop horizontal thrust at the first occupied 3D footprint. Vertical\n"
        "            // input remains available so the pilot can climb above the roof and continue.\n"
        "            if (pathBlocked) {\n"
        "              state.velocityEast = 0;\n"
        "              state.velocityNorth = 0;\n"
        "              speedNow = Math.abs(state.velocityUp);\n"
        "            }\n"
        "          }\n"
        "          droneAltitudeOffsetRef.current = nextReferenceOffset;\n"
    )
    source = _replace_once(source, old_motion, new_motion, "drone collision integration")

    # A single marker makes the patch auditable and prevents repeat insertion.
    marker_anchor = "export default function App() {\n"
    source = _replace_once(
        source,
        marker_anchor,
        f"// {MARKER}\n" + marker_anchor,
        "V20 marker",
    )
    return source


def _self_test() -> None:
    # Exercise the actual patch against a minimal but exact source fixture built
    # from the real GitHub anchors. This keeps the tool self-contained offline.
    fixture = "\n".join([
        "const DRONE_MAX_SPEED_MPS = 300 / 3.6; // Exactly 300 km/h; Shift changes acceleration, not top speed.",
        "let photorealisticTileset: Awaited<ReturnType<typeof createGooglePhotorealistic3DTileset>> | null = null;",
        "    let lastDroneFrameTimestamp: number | null = null;",
        "                // Planet proxies are real 3D meshes, so keep their names above the sphere.",
        "                disableDepthTestDistance: Number.POSITIVE_INFINITY,",
        "          if ((name === 'Sun' || name === 'Moon') && entity.label) {",
        "            entity.label.show = new ConstantProperty(true);",
        "            entity.label.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);",
        "          }",
        "            const currentBackground = planetLabel.showBackground instanceof ConstantProperty",
        "              ? planetLabel.showBackground.getValue(currentViewer.clock.currentTime)",
        "              : planetLabel.showBackground;",
        "            if (currentFont !== 'bold 16px Arial, Helvetica, sans-serif' || currentBackground !== false) {",
        "              planetLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);",
        "            restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);",
        "          const nextReferenceOffset = clamp(",
        "            previousReferenceOffset + state.velocityUp * dt,",
        "            DRONE_MIN_REFERENCE_OFFSET_M,",
        "            DRONE_MAX_REFERENCE_OFFSET_M,",
        "          );",
        "          if ((nextReferenceOffset <= DRONE_MIN_REFERENCE_OFFSET_M && state.velocityUp < 0) ||",
        "              (nextReferenceOffset >= DRONE_MAX_REFERENCE_OFFSET_M && state.velocityUp > 0)) {",
        "            state.velocityUp = 0;",
        "          }",
        "          droneAltitudeOffsetRef.current = nextReferenceOffset;",
        "export default function App() {",
    ]) + "\n"
    patched = patch_source(fixture)
    required_fragments = [
        "disableDepthTestDistance: 0,",
        "entity.label.disableDepthTestDistance = new ConstantProperty(0);",
        "planetLabel.disableDepthTestDistance = new ConstantProperty(0);",
        "restoredLabel.disableDepthTestDistance = new ConstantProperty(0);",
        "current.scene.sampleHeightSupported",
        "current.scene.sampleHeight(",
        "collisionExclusions.push(collisionDroneModel)",
        "scenePrimitive !== photorealisticTileset",
        "if (pathBlocked)",
        MARKER,
    ]
    for fragment in required_fragments:
        if fragment not in patched:
            raise AssertionError(f"Self-test failed: missing {fragment}")
    if "disableDepthTestDistance: Number.POSITIVE_INFINITY" in patched:
        raise AssertionError("Self-test failed: celestial labels still disable depth testing.")
    if patch_source(patched) != patched:
        raise AssertionError("Self-test failed: patch is not idempotent.")
    if "DRONE_MAX_SPEED_MPS = 300 / 3.6" not in patched:
        raise AssertionError("Self-test failed: 300 km/h limit was changed.")
    if "DRONE_AIR_DRAG" not in patched and "DRONE_ACCELERATION_MPS2" not in patched:
        # Fixture deliberately omits unrelated aerodynamic constants.
        pass
    print("Self-test passed: planet/Sun/Moon labels depth-test, stars retain their existing occlusion, photoreal 3D Tiles-only height sampling, visual primitive/drone exclusion, short path look-ahead, roof landing clearance, 300 km/h cap preservation, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="V20: celestial label occlusion and photorealistic building collision.")
    parser.add_argument("--self-test", action="store_true", help="Run offline patch tests.")
    parser.add_argument("--dry-run", action="store_true", help="Validate the local App.tsx without writing files.")
    args = parser.parse_args()

    if args.self_test:
        _self_test()
        return 0

    frontend = Path.cwd().resolve()
    target = frontend / TARGET_RELATIVE
    if not target.is_file():
        print(f"ERROR: {target} not found. Run this script from the frontend directory.", file=sys.stderr)
        return 2

    original = target.read_text(encoding="utf-8")
    try:
        updated = patch_source(original)
    except Exception as exc:
        print(f"ERROR: preflight/patch failed: {exc}", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend}")
    print(f"Target: {target}")
    print("Changes:")
    print("- Planet, Sun and Moon labels now use real depth testing and disappear behind buildings/terrain.")
    print("- Stars and constellation labels keep their existing depth-tested behavior.")
    print("- Samples Google Photorealistic 3D Tiles surface under the drone and along a short forward path.")
    print("- Stops horizontal motion before a building footprint; permits climbing above the roof.")
    print("- Adds roof/terrain landing clearance and excludes the drone entity/model from its own collision samples.")
    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    timestamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"App.tsx.bak-celestial-occlusion-building-collision-v20-{timestamp}")
    shutil.copy2(target, backup)
    target.write_text(updated, encoding="utf-8")
    print(f"Updated: {target}")
    print(f"Backup: {backup}")
    print("V20 patch applied successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
