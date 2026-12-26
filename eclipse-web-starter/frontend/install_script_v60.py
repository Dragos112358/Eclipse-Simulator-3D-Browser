#!/usr/bin/env python3
"""Eclipse Simulator V60 installer: smoother Unreal-like drone collision response.

Run from eclipse-web-starter/frontend:
  python3 install_script_v60.py --self-test
  python3 install_script_v60.py --dry-run
  python3 install_script_v60.py  # apply after --self-test and --dry-run

The installer only patches src/App.tsx. It creates a timestamped backup before
writing and refuses to proceed if the expected V56/V22 source anchors differ.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile

VERSION = "V60"

OLD_COLLISION_CONSTANTS = (
    "const DRONE_BUILDING_COLLISION_CLEARANCE_M = 2.2;\n"
    "const DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M = 4.0;"
)
NEW_COLLISION_CONSTANTS = (
    "const DRONE_BUILDING_COLLISION_CLEARANCE_M = 0.25;\n"
    "const DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M = 1.0;\n"
    "const DRONE_VISIBLE_GROUND_SAMPLE_WIDTH_M = 4.0;"
)
OLD_VISIBLE_GROUND_WIDTH_USE = "            DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M,\n          );"
NEW_VISIBLE_GROUND_WIDTH_USE = "            DRONE_VISIBLE_GROUND_SAMPLE_WIDTH_M,\n          );"

OLD_BUILDING_LATCH_DECLARATION = "    let lastBuildingCollisionCheckAt = 0;\n"
NEW_BUILDING_LATCH_DECLARATION = (
    "    let lastBuildingCollisionCheckAt = 0;\n"
    "    // Keep inertia at a 3D blocker; clamp displacement between scene sweeps.\n"
    "    let buildingCollisionBlockDirection: { east: number; north: number } | null = null;\n"
    "    let buildingCollisionBlockAt = 0;\n"
)
OLD_PATH_BLOCK_DECL = "            let pathBlocked = false;\n"
NEW_PATH_BLOCK_DECL = "            let pathBlocked = false;\n            let blockedDistanceM: number | null = null;\n"
OLD_PATH_BLOCK_HIT = "                pathBlocked = true;\n                break;"
NEW_PATH_BLOCK_HIT = "                pathBlocked = true;\n                blockedDistanceM = distanceAlongPath;\n                break;"
OLD_PATH_BLOCK_RESPONSE = '''            // Stop horizontal thrust at the first occupied 3D footprint. Vertical
            // input remains available so the pilot can climb above the roof and continue.
            if (pathBlocked) {
              state.velocityEast = 0;
              state.velocityNorth = 0;
              speedNow = Math.abs(state.velocityUp);
            }'''
NEW_PATH_BLOCK_RESPONSE = '''            // Preserve velocity at contact. Clamp only the current frame's swept
            // displacement and keep a short latch until the pilot turns along the face.
            if (pathBlocked) {
              const blockSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
              if (blockSpeed > 1e-6) {
                if (maxHorizontalCollisionStepM === null) {
                  maxHorizontalCollisionStepM = Math.max(0, (blockedDistanceM ?? 0) - 0.55);
                }
                buildingCollisionBlockDirection = {
                  east: state.velocityEast / blockSpeed,
                  north: state.velocityNorth / blockSpeed,
                };
                buildingCollisionBlockAt = timestamp;
              }
            } else {
              buildingCollisionBlockDirection = null;
            }'''
OLD_LONGITUDE_INTEGRATION = '''          state.longitude = wrapLongitude(
            state.longitude + (state.velocityEast * dt / metersPerRadianLon) * CesiumMath.DEGREES_PER_RADIAN,
          );'''
NEW_LONGITUDE_INTEGRATION = '''          const intendedHorizontalStepM = Math.hypot(state.velocityEast, state.velocityNorth) * dt;
          const horizontalStepScale = maxHorizontalCollisionStepM !== null && intendedHorizontalStepM > 1e-6
            ? Math.min(1, maxHorizontalCollisionStepM / intendedHorizontalStepM)
            : 1;
          state.longitude = wrapLongitude(
            state.longitude + (state.velocityEast * dt * horizontalStepScale / metersPerRadianLon) * CesiumMath.DEGREES_PER_RADIAN,
          );'''
OLD_LATITUDE_INTEGRATION = '''          state.latitude = clamp(
            state.latitude + (state.velocityNorth * dt / metersPerRadianLat) * CesiumMath.DEGREES_PER_RADIAN,
            -89.9,
            89.9,
          );'''
NEW_LATITUDE_INTEGRATION = '''          state.latitude = clamp(
            state.latitude + (state.velocityNorth * dt * horizontalStepScale / metersPerRadianLat) * CesiumMath.DEGREES_PER_RADIAN,
            -89.9,
            89.9,
          );'''
OLD_SPEED_RECALC_ANCHOR = "          }\n          droneAltitudeOffsetRef.current = nextReferenceOffset;"
NEW_SPEED_RECALC_ANCHOR = "          }\n          speedNow = Math.hypot(state.velocityEast, state.velocityNorth, state.velocityUp);\n          droneAltitudeOffsetRef.current = nextReferenceOffset;"


LATCH_FRAME_BLOCK = '''
          // Reuse the last 3D hit between the existing 80 ms scene queries.
          // A near-tangential turn releases the latch so the drone can slide along a wall.
          let maxHorizontalCollisionStepM: number | null = null;
          if (buildingCollisionBlockDirection) {
            const latchSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
            const latchAlignment = latchSpeed > 0.75
              ? (state.velocityEast * buildingCollisionBlockDirection.east +
                 state.velocityNorth * buildingCollisionBlockDirection.north) / latchSpeed
              : -1;
            if (timestamp - buildingCollisionBlockAt <= 250 &&
                simulatorSettingsRef.current.buildingCollisionsEnabled &&
                cameraModeRef.current !== 'overhead' && latchAlignment >= 0.20) {
              maxHorizontalCollisionStepM = 0;
            } else {
              buildingCollisionBlockDirection = null;
            }
          }
'''

TERRAIN_START = (
    "// CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56\n"
    "          // Resolve contact against Cesium World Terrain, independently of the\n"
)
TERRAIN_END = "          // PHOTOREALISTIC_3D_TILE_COLLISION_V20\n"

NEW_TERRAIN_BLOCK = r'''// CONTINUOUS_NATURAL_TERRAIN_COLLISION_V60
          // Resolve contact from the cached terrain corridor only. Moving samples
          // keep the existing 7-point / 300 ms budget; hovering remains 1 point / 600 ms.
          const terrainGuard = naturalTerrainGuardAnchor;
          if (terrainGuard && timestamp - terrainGuard.sampledAt <= 1500 && terrainGuard.samples.length > 0) {
            const guardLatitudeRad = CesiumMath.toRadians(terrainGuard.latitude);
            const northFromAnchorM = CesiumMath.toRadians(state.latitude - terrainGuard.latitude) * Ellipsoid.WGS84.maximumRadius;
            const eastFromAnchorM = CesiumMath.toRadians(wrapLongitude(state.longitude - terrainGuard.longitude)) *
              Ellipsoid.WGS84.maximumRadius * Math.max(0.01, Math.cos(guardLatitudeRad));
            const alongTrackM = eastFromAnchorM * terrainGuard.eastUnit + northFromAnchorM * terrainGuard.northUnit;
            const crossTrackM = -eastFromAnchorM * terrainGuard.northUnit + northFromAnchorM * terrainGuard.eastUnit;
            const currentHorizontalSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
            const guardForwardSpeed = state.velocityEast * terrainGuard.eastUnit + state.velocityNorth * terrainGuard.northUnit;
            const guardHeadingAligned = currentHorizontalSpeed < 0.75 ||
              guardForwardSpeed / Math.max(0.001, currentHorizontalSpeed) >= 0.35;
            const skinM = DRONE_NATURAL_TERRAIN_CLEARANCE_M;

            // Use the nearest bracketing profile samples to estimate both height
            // and the slope along the actual direction of travel.
            let terrainAtCurrentM: number | undefined;
            let terrainSlope = 0;
            let before: { distanceM: number; heightM: number } | undefined;
            let after: { distanceM: number; heightM: number } | undefined;
            if (Math.abs(crossTrackM) <= 8 && guardHeadingAligned &&
                alongTrackM >= -8 && alongTrackM <= terrainGuard.lookAheadM + 8) {
              for (const point of terrainGuard.samples) {
                if (point.distanceM <= alongTrackM && (!before || point.distanceM > before.distanceM)) before = point;
                if (point.distanceM >= alongTrackM && (!after || point.distanceM < after.distanceM)) after = point;
              }
              if (terrainGuard.samples.length === 1) {
                const distanceFromSample = horizontalDistanceMeters(
                  state.latitude, state.longitude,
                  terrainGuard.latitude, terrainGuard.longitude,
                );
                if (distanceFromSample <= 8) terrainAtCurrentM = terrainGuard.samples[0].heightM;
              } else {
                // At the ends of the corridor, use the closest segment rather than
                // dropping the collision profile at the first/last sample.
                if (!before) {
                  before = terrainGuard.samples[0];
                  after = terrainGuard.samples[1];
                } else if (!after) {
                  before = terrainGuard.samples[terrainGuard.samples.length - 2];
                  after = terrainGuard.samples[terrainGuard.samples.length - 1];
                }
                if (before && after) {
                  const span = after.distanceM - before.distanceM;
                  const t = span > 1e-6 ? clamp((alongTrackM - before.distanceM) / span, 0, 1) : 0;
                  terrainAtCurrentM = before.heightM + (after.heightM - before.heightM) * t;
                  if (span > 1e-4) terrainSlope = clamp((after.heightM - before.heightM) / span, -2.0, 2.0);
                }
              }
            }

            // Project velocity onto the local terrain tangent plane. Unlike the old
            // full horizontal stop, this removes only motion directed into the slope,
            // preserving the component that carries the aircraft along the surface.
            const projectVelocityOutOfTerrain = (slopeAlongTrack: number): boolean => {
              const normalLength = Math.sqrt(1 + slopeAlongTrack * slopeAlongTrack);
              const normalEast = -slopeAlongTrack * terrainGuard.eastUnit / normalLength;
              const normalNorth = -slopeAlongTrack * terrainGuard.northUnit / normalLength;
              const normalUp = 1 / normalLength;
              const inwardNormalSpeed = state.velocityEast * normalEast +
                state.velocityNorth * normalNorth + state.velocityUp * normalUp;
              if (inwardNormalSpeed >= -0.0001) return false;
              state.velocityEast -= inwardNormalSpeed * normalEast;
              state.velocityNorth -= inwardNormalSpeed * normalNorth;
              state.velocityUp -= inwardNormalSpeed * normalUp;
              return true;
            };

            const absoluteAltitudeBeforeStep = state.altitude;
            const previousOffsetForCollision = droneAltitudeOffsetRef.current;
            const proposedAbsoluteAltitude = droneReferenceElevationRef.current + nextReferenceOffset;
            if (terrainAtCurrentM !== undefined) {
              const contactAltitude = terrainAtCurrentM + skinM;
              const penetratedM = contactAltitude - absoluteAltitudeBeforeStep;
              const crossedSurfaceThisFrame = absoluteAltitudeBeforeStep >= contactAltitude &&
                proposedAbsoluteAltitude <= contactAltitude;
              const alreadyPenetrating = penetratedM > 0.01;
              if (crossedSurfaceThisFrame || alreadyPenetrating) {
                projectVelocityOutOfTerrain(terrainSlope);
                // Re-integrate the corrected vertical component. For an aircraft
                // already below the cached surface, recover at a bounded rate so a
                // refreshed/LOD-refined sample can never teleport it vertically.
                const projectedOffset = previousOffsetForCollision + state.velocityUp * dt;
                nextReferenceOffset = clamp(Math.max(nextReferenceOffset, projectedOffset),
                  DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
                if (alreadyPenetrating) {
                  const recoveryStepM = Math.min(
                    penetratedM,
                    Math.min(0.06, Math.max(0.004, dt * 1.2)),
                  );
                  nextReferenceOffset = clamp(Math.max(nextReferenceOffset,
                    previousOffsetForCollision + recoveryStepM),
                    DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
                }
              }
            }

            // Predict only over a short sweep-like horizon. The old 0.45 s test
            // reacted too early and stopped flight well before contact. The cached
            // profile still extends farther ahead to cover asynchronous tile latency.
            const stillAlignedWithSampledPath = currentHorizontalSpeed >= 0.75 &&
              guardForwardSpeed / Math.max(0.001, currentHorizontalSpeed) >= 0.55 &&
              Math.abs(crossTrackM) <= 8;
            if (stillAlignedWithSampledPath && terrainGuard.samples.length >= 2) {
              const predictionHorizonM = Math.min(
                terrainGuard.lookAheadM,
                Math.max(3, currentHorizontalSpeed * 0.22 + 1.5),
              );
              for (let sampleIndex = 0; sampleIndex < terrainGuard.samples.length; sampleIndex += 1) {
                const point = terrainGuard.samples[sampleIndex];
                const aheadM = point.distanceM - alongTrackM;
                if (aheadM < 0.5 || aheadM > predictionHorizonM) continue;
                const secondsToPoint = aheadM / Math.max(0.75, currentHorizontalSpeed);
                const predictedAltitude = absoluteAltitudeBeforeStep + state.velocityUp * secondsToPoint;
                if (predictedAltitude <= point.heightM + skinM) {
                  const left = terrainGuard.samples[Math.max(0, sampleIndex - 1)];
                  const right = terrainGuard.samples[Math.min(terrainGuard.samples.length - 1, sampleIndex + 1)];
                  const slopeSpan = right.distanceM - left.distanceM;
                  const impactSlope = slopeSpan > 1e-4
                    ? clamp((right.heightM - left.heightM) / slopeSpan, -2.0, 2.0)
                    : terrainSlope;
                  if (projectVelocityOutOfTerrain(impactSlope)) {
                    const projectedOffset = previousOffsetForCollision + state.velocityUp * dt;
                    nextReferenceOffset = clamp(Math.max(nextReferenceOffset, projectedOffset),
                      DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
                  }
                  break;
                }
              }
            }
          }

          // Reuse the last 3D hit between the existing 80 ms scene queries.
          // A near-tangential turn releases the latch so the drone can slide along a wall.
          let maxHorizontalCollisionStepM: number | null = null;
          if (buildingCollisionBlockDirection) {
            const latchSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
            const latchAlignment = latchSpeed > 0.75
              ? (state.velocityEast * buildingCollisionBlockDirection.east +
                 state.velocityNorth * buildingCollisionBlockDirection.north) / latchSpeed
              : -1;
            if (timestamp - buildingCollisionBlockAt <= 250 &&
                simulatorSettingsRef.current.buildingCollisionsEnabled &&
                cameraModeRef.current !== 'overhead' && latchAlignment >= 0.20) {
              maxHorizontalCollisionStepM = 0;
            } else {
              buildingCollisionBlockDirection = null;
            }
          }

'''

OLD_BUILDING_HEIGHT = '''              const safeOffset = currentSurfaceHeight + DRONE_BUILDING_COLLISION_CLEARANCE_M - droneReferenceElevationRef.current;
              nextReferenceOffset = clamp(Math.max(nextReferenceOffset, safeOffset), DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
              if (state.velocityUp < 0) state.velocityUp = 0;'''
NEW_BUILDING_HEIGHT = '''              const safeOffset = currentSurfaceHeight + DRONE_BUILDING_COLLISION_CLEARANCE_M - droneReferenceElevationRef.current;
              // Recover from a late 3D Tiles hit gradually. A newly refined roof
              // sample must not snap the aircraft several metres in one frame.
              const maxSurfaceRecoveryM = Math.min(0.06, Math.max(0.004, dt * 1.2));
              const boundedSafeOffset = Math.min(safeOffset, nextReferenceOffset + maxSurfaceRecoveryM);
              nextReferenceOffset = clamp(Math.max(nextReferenceOffset, boundedSafeOffset),
                DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
              if (state.velocityUp < 0) state.velocityUp = 0;'''




def _project(v: tuple[float, float, float], slope: float) -> tuple[float, float, float]:
    """Test helper mirroring the ENU projection used in App.tsx (eastward slope)."""
    import math
    length = math.sqrt(1.0 + slope * slope)
    normal = (-slope / length, 0.0, 1.0 / length)
    inward = sum(v[i] * normal[i] for i in range(3))
    if inward < -0.0001:
        return tuple(v[i] - inward * normal[i] for i in range(3))  # type: ignore[return-value]
    return v


def self_test() -> None:
    # Flat ground: downward velocity is removed, horizontal movement is unchanged.
    flat = _project((8.0, 2.0, -3.0), 0.0)
    assert abs(flat[0] - 8.0) < 1e-9 and abs(flat[1] - 2.0) < 1e-9 and abs(flat[2]) < 1e-9
    # Uphill travel: inward normal speed is removed, tangential travel remains.
    uphill = _project((10.0, 0.0, 0.0), 0.5)
    assert uphill[0] > 0 and uphill[2] > 0
    n = (-0.5 / (1.25 ** 0.5), 0.0, 1 / (1.25 ** 0.5))
    assert abs(sum(uphill[i] * n[i] for i in range(3))) < 1e-9
    # Motion away from the surface is unchanged.
    departing = _project((5.0, 0.0, 4.0), 0.5)
    assert departing == (5.0, 0.0, 4.0)
    # Downhill travel, already tangent to the terrain, must also be preserved.
    downhill = _project((10.0, 0.0, -5.0), -0.5)
    assert downhill == (10.0, 0.0, -5.0)
    # Verify that patch anchors and all three targeted substitutions work together.
    fixture = (
        "const DRONE_BUILDING_COLLISION_CLEARANCE_M = 2.2;\n"
        "const DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M = 4.0;\n"
        + OLD_VISIBLE_GROUND_WIDTH_USE + "\n" + OLD_BUILDING_LATCH_DECLARATION
        + TERRAIN_START + "            const predictionHorizonM = Math.min(\n"
        "              state.velocityEast = 0;\n"
        "              state.velocityNorth = 0;\n"
        "              terrainGuard.samples;\n" + TERRAIN_END + OLD_BUILDING_HEIGHT + "\n"
        + OLD_PATH_BLOCK_DECL + OLD_PATH_BLOCK_HIT + "\n" + OLD_PATH_BLOCK_RESPONSE + "\n"
        + OLD_LONGITUDE_INTEGRATION + "\n" + OLD_LATITUDE_INTEGRATION + "\n" + OLD_SPEED_RECALC_ANCHOR
    )
    patched_fixture = patch_source(fixture)
    assert "CONTINUOUS_NATURAL_TERRAIN_COLLISION_V60" in patched_fixture
    assert OLD_BUILDING_HEIGHT not in patched_fixture and OLD_PATH_BLOCK_RESPONSE not in patched_fixture
    assert patched_fixture.count(NEW_BUILDING_HEIGHT) == 1
    assert NEW_COLLISION_CONSTANTS in patched_fixture
    assert NEW_PATH_BLOCK_RESPONSE in patched_fixture
    assert NEW_LONGITUDE_INTEGRATION in patched_fixture and NEW_LATITUDE_INTEGRATION in patched_fixture
    assert NEW_SPEED_RECALC_ANCHOR in patched_fixture
    print("V60 self-test: OK (physics projection + patch anchors/substitutions).")


def find_target() -> Path:
    candidates = [
        Path("src/App.tsx"),
        Path("frontend/src/App.tsx"),
        Path("eclipse-web-starter/frontend/src/App.tsx"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "Nu găsesc src/App.tsx. Rulează installerul din eclipse-web-starter/frontend."
    )


def patch_source(source: str) -> str:
    if source.count(TERRAIN_START) != 1:
        raise ValueError("Ancoră V56 pentru coliziunea de teren absentă sau duplicată; fișierul nu a fost modificat.")
    if source.count(TERRAIN_END) != 1:
        raise ValueError("Ancoră de sfârșit pentru coliziune absentă sau duplicată; fișierul nu a fost modificat.")
    start = source.index(TERRAIN_START)
    end = source.index(TERRAIN_END, start)
    old_terrain = source[start:end]
    required_fragments = (
        "const predictionHorizonM = Math.min(",
        "state.velocityEast = 0;",
        "state.velocityNorth = 0;",
        "terrainGuard.samples",
    )
    if not all(fragment in old_terrain for fragment in required_fragments):
        raise ValueError("Blocul de teren nu corespunde structurii V56 așteptate; fișierul nu a fost modificat.")

    patched = source[:start] + NEW_TERRAIN_BLOCK + source[end:]

    def replace_one(old: str, new: str, description: str) -> None:
        nonlocal patched
        count = patched.count(old)
        if count != 1:
            raise ValueError(f"Ancoră {description} absentă sau duplicată ({count}); fișierul nu a fost modificat.")
        patched = patched.replace(old, new, 1)

    replace_one(OLD_COLLISION_CONSTANTS, NEW_COLLISION_CONSTANTS, "dimensiunile box-ului Unreal")
    replace_one(OLD_VISIBLE_GROUND_WIDTH_USE, NEW_VISIBLE_GROUND_WIDTH_USE, "lățimea eșantionului AGL")
    replace_one(OLD_BUILDING_LATCH_DECLARATION, NEW_BUILDING_LATCH_DECLARATION, "starea sweep 3D Tiles")
    replace_one(OLD_BUILDING_HEIGHT, NEW_BUILDING_HEIGHT, "corecția verticală 3D Tiles")
    replace_one(OLD_PATH_BLOCK_DECL, NEW_PATH_BLOCK_DECL, "distanța până la obstacol")
    replace_one(OLD_PATH_BLOCK_HIT, NEW_PATH_BLOCK_HIT, "punctul de impact 3D Tiles")
    replace_one(OLD_PATH_BLOCK_RESPONSE, NEW_PATH_BLOCK_RESPONSE, "răspunsul sweep 3D Tiles")
    replace_one(OLD_LONGITUDE_INTEGRATION, NEW_LONGITUDE_INTEGRATION, "integrarea sweep longitudine")
    replace_one(OLD_LATITUDE_INTEGRATION, NEW_LATITUDE_INTEGRATION, "integrarea sweep latitudine")
    replace_one(OLD_SPEED_RECALC_ANCHOR, NEW_SPEED_RECALC_ANCHOR, "actualizarea vitezei după coliziune")
    if patched.count("CONTINUOUS_NATURAL_TERRAIN_COLLISION_V60") != 1:
        raise ValueError("Verificarea finală V60 a eșuat; fișierul nu a fost modificat.")
    return patched


def main() -> int:
    parser = argparse.ArgumentParser(description="Installer Eclipse Simulator V60")
    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument("--self-test", action="store_true", help="Rulează testele matematice fără să atingă fișierele")
    group.add_argument("--dry-run", action="store_true", help="Verifică ancorele și afișează diff-ul fără scriere")
    group.add_argument("--apply", action="store_true", help="Aplică patch-ul; acesta este și comportamentul explicit de instalare")
    args = parser.parse_args()
    # Match the project's established workflow: no flag means install/apply.
    if not (args.self_test or args.dry_run or args.apply):
        args.apply = True

    if args.self_test:
        self_test()
        return 0

    target = find_target()
    original_bytes = target.read_bytes()
    decoded_source = original_bytes.decode("utf-8")
    newline_style = "\r\n" if b"\r\n" in original_bytes else "\n"
    original = decoded_source.replace("\r\n", "\n")
    patched = patch_source(original)
    patched_bytes = patched.replace("\n", newline_style).encode("utf-8")
    old_hash = hashlib.sha256(original_bytes).hexdigest()
    new_hash = hashlib.sha256(patched_bytes).hexdigest()
    diff = list(difflib.unified_diff(
        original.splitlines(), patched.splitlines(),
        fromfile=str(target), tofile=f"{target} (V60)", lineterm="",
    ))
    print(f"Țintă: {target}")
    print(f"SHA256 înainte: {old_hash}")
    print(f"SHA256 după:    {new_hash}")
    print("Modificări: glisare pe pante, sweep 3D Tiles cu inerție păstrată, footprint apropiat de box-ul Unreal, corecții verticale limitate.")
    print("Interogări terrain: neschimbate (7 puncte, refresh 300/600 ms); fără query-uri noi per frame.")
    print("\n".join(diff[:220]))
    if len(diff) > 220:
        print(f"... diff trunchiat ({len(diff)} linii totale)")
    if args.dry_run:
        print("\nDRY-RUN OK: nu s-a scris niciun fișier.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = Path.home() / "EclipseSimulatorBackups" / f"V60_{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=False)
    backup_path = backup_dir / target.name
    shutil.copy2(target, backup_path)
    fd, temp_name = tempfile.mkstemp(prefix="App_V60_", suffix=".tsx", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(patched_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    print(f"\nV60 INSTALAT: {target}")
    print(f"Backup: {backup_path}")
    print("Următorul pas: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        raise SystemExit(1)
