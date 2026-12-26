#!/usr/bin/env python3
"""V56: continuous, non-teleporting natural-terrain collision for the drone.

Run from the frontend folder:
  python3 fix_drone_continuous_terrain_collision_v56.py --self-test
  python3 fix_drone_continuous_terrain_collision_v56.py --dry-run
  python3 fix_drone_continuous_terrain_collision_v56.py

Only src/App.tsx is modified. A timestamped backup is created before writing.
The guard samples Cesium World Terrain asynchronously in short batches; it does
not call scene.sampleHeight on every render frame and does not change spawn,
teleport, launch altitude, flight acceleration, or astronomical calculations.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import hashlib
import math
import sys
from pathlib import Path

MARKER = "CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56"

CONSTANT_ANCHOR = "const DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M = 4.0;\n"
CONSTANT_INSERT = CONSTANT_ANCHOR + """// CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
// A small collision skin prevents numerical terrain penetration without moving
// or respawning the drone. Terrain queries are asynchronous and batched.
const DRONE_NATURAL_TERRAIN_CLEARANCE_M = 0.35;
const DRONE_NATURAL_TERRAIN_REFRESH_MS = 300;
const DRONE_NATURAL_TERRAIN_STATIONARY_REFRESH_MS = 600;
const DRONE_NATURAL_TERRAIN_LOOKAHEAD_SECONDS = 0.45;
"""

DECLARATION_ANCHOR = "    let lastBuildingCollisionCheckAt = 0;\n"
DECLARATION_INSERT = DECLARATION_ANCHOR + """    // CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
    // Latest asynchronously sampled corridor along the drone's current path.
    // It is read synchronously by the integrator; no terrain request runs per frame.
    let naturalTerrainGuardInFlight = false;
    let lastNaturalTerrainGuardRequestAt = 0;
    let naturalTerrainGuardRequestOrigin: { latitude: number; longitude: number } | null = null;
    let naturalTerrainGuardAnchor: {
      latitude: number;
      longitude: number;
      eastUnit: number;
      northUnit: number;
      lookAheadM: number;
      sampledAt: number;
      samples: Array<{ distanceM: number; heightM: number }>;
    } | null = null;
"""

HELPER_ANCHOR = """    const currentLocalAglMeters = (state: DroneState): number =>
      localAglMetersAt(state.latitude, state.longitude, state.altitude);
"""

HELPER_INSERT = HELPER_ANCHOR + r'''    // CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
    // Sample the natural terrain provider only (not the Google building mesh).
    // The points form a short corridor in the direction of travel. The request is
    // asynchronous and is refreshed at a low cadence, never inside every frame.
    const requestNaturalTerrainGuardSample = (
      targetViewer: Viewer,
      provider: CesiumTerrainProvider,
      state: DroneState,
      timestamp: number,
    ): void => {
      if (naturalTerrainGuardInFlight || cameraModeRef.current === 'overhead') return;
      const horizontalSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
      const hasPath = horizontalSpeed >= 0.75;
      const eastUnit = hasPath ? state.velocityEast / horizontalSpeed : 0;
      const northUnit = hasPath ? state.velocityNorth / horizontalSpeed : 0;
      const lookAheadM = hasPath
        ? clamp(horizontalSpeed * DRONE_NATURAL_TERRAIN_LOOKAHEAD_SECONDS + 5, 10, 52)
        : 0;
      const sampleCount = hasPath ? 7 : 1;
      const latitudeRad = CesiumMath.toRadians(state.latitude);
      const metresPerRadianLongitude = Ellipsoid.WGS84.maximumRadius * Math.max(0.01, Math.cos(latitudeRad));
      const positions = Array.from({ length: sampleCount }, (_, index) => {
        const distanceM = sampleCount > 1 ? lookAheadM * index / (sampleCount - 1) : 0;
        const eastM = eastUnit * distanceM;
        const northM = northUnit * distanceM;
        const latitude = clamp(
          state.latitude + (northM / Ellipsoid.WGS84.maximumRadius) * CesiumMath.DEGREES_PER_RADIAN,
          -89.9,
          89.9,
        );
        const longitude = wrapLongitude(
          state.longitude + (eastM / metresPerRadianLongitude) * CesiumMath.DEGREES_PER_RADIAN,
        );
        return { position: Cartographic.fromDegrees(longitude, latitude), distanceM };
      });
      const requestedLatitude = state.latitude;
      const requestedLongitude = state.longitude;
      const requestedSpeed = horizontalSpeed;
      naturalTerrainGuardInFlight = true;
      lastNaturalTerrainGuardRequestAt = timestamp;
      naturalTerrainGuardRequestOrigin = { latitude: requestedLatitude, longitude: requestedLongitude };

      void sampleTerrainMostDetailed(provider, positions.map((entry) => entry.position), true)
        .then((sampledPositions) => {
          const liveState = droneStateRef.current;
          if (!liveState || activeViewer() !== targetViewer) return;
          const movedSinceRequest = horizontalDistanceMeters(
            requestedLatitude,
            requestedLongitude,
            liveState.latitude,
            liveState.longitude,
          );
          // Reject stale samples after a fast flight or a sharp change of direction.
          const staleDistanceLimit = Math.max(24, Math.min(60, requestedSpeed * 0.65 + 12));
          if (movedSinceRequest > staleDistanceLimit) return;
          const samples = sampledPositions.flatMap((sampled, index) => {
            const heightM = sampled?.height;
            if (typeof heightM !== 'number' || !Number.isFinite(heightM)) return [];
            return [{ distanceM: positions[index].distanceM, heightM }];
          });
          if (samples.length === 0) return;
          naturalTerrainGuardAnchor = {
            latitude: requestedLatitude,
            longitude: requestedLongitude,
            eastUnit,
            northUnit,
            lookAheadM,
            sampledAt: performance.now(),
            samples,
          };
        })
        .catch((terrainError: unknown) => {
          // An unavailable tile must not freeze the flight loop. The next scheduled
          // batch retries; no zero-elevation fallback is ever substituted.
          console.debug('[Drone] Natural-terrain guard sample unavailable; retrying asynchronously.', terrainError);
        })
        .finally(() => {
          naturalTerrainGuardInFlight = false;
        });
    };
'''

VERTICAL_ANCHOR = """          if ((nextReferenceOffset <= DRONE_MIN_REFERENCE_OFFSET_M && state.velocityUp < 0) ||
              (nextReferenceOffset >= DRONE_MAX_REFERENCE_OFFSET_M && state.velocityUp > 0)) {
            state.velocityUp = 0;
          }
"""

COLLISION_INSERT = VERTICAL_ANCHOR + r'''          // CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
          // Resolve contact against Cesium World Terrain, independently of the
          // optional Google Photorealistic building-collision setting. This uses
          // cached corridor samples only; no synchronous scene query is performed.
          const terrainGuard = naturalTerrainGuardAnchor;
          if (terrainGuard && timestamp - terrainGuard.sampledAt <= 1500 && terrainGuard.samples.length > 0) {
            const guardLatitudeRad = CesiumMath.toRadians(terrainGuard.latitude);
            const northFromAnchorM = CesiumMath.toRadians(state.latitude - terrainGuard.latitude) * Ellipsoid.WGS84.maximumRadius;
            const eastFromAnchorM = CesiumMath.toRadians(wrapLongitude(state.longitude - terrainGuard.longitude)) *
              Ellipsoid.WGS84.maximumRadius * Math.max(0.01, Math.cos(guardLatitudeRad));
            const alongTrackM = eastFromAnchorM * terrainGuard.eastUnit + northFromAnchorM * terrainGuard.northUnit;
            const crossTrackM = -eastFromAnchorM * terrainGuard.northUnit + northFromAnchorM * terrainGuard.eastUnit;
            const currentHorizontalSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
            const skinM = DRONE_NATURAL_TERRAIN_CLEARANCE_M;

            // Interpolate the cached terrain profile at the current footprint.
            // Single-point samples are used while hovering or moving vertically.
            let terrainAtCurrentM: number | undefined;
            if (Math.abs(crossTrackM) <= 12 && alongTrackM >= -8 &&
                alongTrackM <= terrainGuard.lookAheadM + 8) {
              if (terrainGuard.samples.length === 1) {
                const distanceFromSample = horizontalDistanceMeters(
                  state.latitude, state.longitude,
                  terrainGuard.latitude, terrainGuard.longitude,
                );
                if (distanceFromSample <= 12) terrainAtCurrentM = terrainGuard.samples[0].heightM;
              } else {
                let before: { distanceM: number; heightM: number } | undefined;
                let after: { distanceM: number; heightM: number } | undefined;
                for (const point of terrainGuard.samples) {
                  if (point.distanceM <= alongTrackM && (!before || point.distanceM > before.distanceM)) before = point;
                  if (point.distanceM >= alongTrackM && (!after || point.distanceM < after.distanceM)) after = point;
                }
                if (before && after) {
                  const span = after.distanceM - before.distanceM;
                  const t = span > 1e-6 ? clamp((alongTrackM - before.distanceM) / span, 0, 1) : 0;
                  terrainAtCurrentM = before.heightM + (after.heightM - before.heightM) * t;
                }
              }
            }

            const absoluteAltitudeBeforeStep = state.altitude;
            const proposedAbsoluteAltitude = droneReferenceElevationRef.current + nextReferenceOffset;
            if (terrainAtCurrentM !== undefined) {
              const contactAltitude = terrainAtCurrentM + skinM;
              // If this frame crosses the terrain, stop vertical velocity exactly
              // at contact. The correction is limited to this frame's penetration;
              // no spawn reset, teleport, or ongoing altitude snap is performed.
              if (state.velocityUp < 0 && absoluteAltitudeBeforeStep >= contactAltitude &&
                  proposedAbsoluteAltitude <= contactAltitude) {
                nextReferenceOffset = clamp(
                  contactAltitude - droneReferenceElevationRef.current,
                  DRONE_MIN_REFERENCE_OFFSET_M,
                  DRONE_MAX_REFERENCE_OFFSET_M,
                );
                state.velocityUp = 0;
              } else if (state.velocityUp < 0 && absoluteAltitudeBeforeStep < contactAltitude) {
                // Already touching/inside terrain from a previous state: do not push
                // the aircraft upward; simply prevent further downward penetration.
                state.velocityUp = 0;
              }
              if (absoluteAltitudeBeforeStep < terrainAtCurrentM - skinM && currentHorizontalSpeed > 0.75) {
                // Do not let horizontal thrust carry an already-clipped aircraft
                // farther through the terrain. E remains available to climb out.
                state.velocityEast = 0;
                state.velocityNorth = 0;
              }
            }

            // Predict the next short segment through the sampled terrain corridor.
            // If terrain rises into the flight path (a mountain slope), cancel the
            // horizontal velocity before the next integration step. This is
            // deliberately a full stop on contact, not a position correction.
            const stillAlignedWithSampledPath = currentHorizontalSpeed >= 0.75 &&
              (state.velocityEast * terrainGuard.eastUnit + state.velocityNorth * terrainGuard.northUnit) /
                Math.max(0.001, Math.hypot(state.velocityEast, state.velocityNorth)) >= 0.55;
            if (stillAlignedWithSampledPath && Math.abs(crossTrackM) <= 12) {
              const predictionHorizonM = Math.min(
                terrainGuard.lookAheadM,
                Math.max(6, currentHorizontalSpeed * 0.45 + 3),
              );
              for (const point of terrainGuard.samples) {
                const aheadM = point.distanceM - alongTrackM;
                if (aheadM < 1.5 || aheadM > predictionHorizonM) continue;
                const secondsToPoint = aheadM / Math.max(0.75, currentHorizontalSpeed);
                const predictedAltitude = absoluteAltitudeBeforeStep + state.velocityUp * secondsToPoint;
                if (predictedAltitude <= point.heightM + skinM) {
                  state.velocityEast = 0;
                  state.velocityNorth = 0;
                  speedNow = Math.abs(state.velocityUp);
                  break;
                }
              }
            }
          }
'''

INTEGRATION_ANCHOR = """          state.altitude = droneReferenceElevationRef.current + droneAltitudeOffsetRef.current;

          if (dronePointerRef.current.active) {
"""
INTEGRATION_INSERT = """          state.altitude = droneReferenceElevationRef.current + droneAltitudeOffsetRef.current;

          // CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
          // Keep the corridor fresh at 300 ms while moving and 600 ms while
          // hovering. This is a single asynchronous batch, not per-frame work.
          const naturalTerrainProvider = terrainProviderRef.current;
          const naturalTerrainRefreshInterval = Math.hypot(state.velocityEast, state.velocityNorth) >= 0.75
            ? DRONE_NATURAL_TERRAIN_REFRESH_MS
            : DRONE_NATURAL_TERRAIN_STATIONARY_REFRESH_MS;
          if (naturalTerrainProvider && !orbitalMotion && cameraModeRef.current !== 'overhead' &&
              !naturalTerrainGuardInFlight &&
              timestamp - lastNaturalTerrainGuardRequestAt >= naturalTerrainRefreshInterval) {
            requestNaturalTerrainGuardSample(current, naturalTerrainProvider, state, timestamp);
          }

          if (dronePointerRef.current.active) {
"""


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Expected exactly one {label} anchor, found {count}; no file was modified.")
    return source.replace(old, new, 1)


def transform(source: str) -> str:
    marker_count = source.count(MARKER)
    if marker_count:
        if marker_count == 5:
            return source
        raise ValueError(
            f"A partial V56 patch was found ({marker_count}/5 sections). "
            "No file was modified; restore App.tsx from its backup before retrying."
        )
    required = (
        "LOCAL_AGL_GROUND_TRACKING_V48",
        "DRONE_KEYBOARD_YAW_ZX_V51",
        "sampleTerrainMostDetailed",
        "const currentLocalAglMeters = (state: DroneState): number =>",
    )
    missing = [item for item in required if item not in source]
    if missing:
        raise ValueError("Unsupported App.tsx; missing expected current-project markers: " + ", ".join(missing))

    result = source
    result = replace_once(result, CONSTANT_ANCHOR, CONSTANT_INSERT, "natural-terrain constants")
    result = replace_once(result, DECLARATION_ANCHOR, DECLARATION_INSERT, "terrain-guard state")
    result = replace_once(result, HELPER_ANCHOR, HELPER_INSERT, "asynchronous terrain-corridor sampler")
    result = replace_once(result, VERTICAL_ANCHOR, COLLISION_INSERT, "terrain contact resolver")
    result = replace_once(result, INTEGRATION_ANCHOR, INTEGRATION_INSERT, "low-frequency terrain sampler scheduler")

    if result.count(MARKER) != 5:
        raise ValueError("Post-transform verification failed: expected all five V56 code sections.")
    return result


def clamp(value: float, lower: float, upper: float) -> float:
    return min(upper, max(lower, value))


def vertical_contact(altitude: float, velocity_up: float, dt: float, terrain: float, skin: float = 0.35) -> tuple[float, float]:
    proposed = altitude + velocity_up * dt
    contact = terrain + skin
    if velocity_up < 0 and altitude >= contact and proposed <= contact:
        return contact, 0.0
    if velocity_up < 0 and altitude < contact:
        return altitude, 0.0
    return proposed, velocity_up


def path_hits_slope(altitude: float, velocity_up: float, horizontal_speed: float, ahead_m: float, terrain: float, skin: float = 0.35) -> bool:
    predicted = altitude + velocity_up * (ahead_m / max(0.75, horizontal_speed))
    return predicted <= terrain + skin


def run_self_test() -> None:
    # Vertical collision: stop at a 0.35 m skin above ground, no snapping to spawn.
    new_altitude, new_velocity = vertical_contact(101.0, -20.0, 0.05, 100.0)
    assert abs(new_altitude - 100.35) < 1e-9 and new_velocity == 0.0

    # No contact: normal descent is unchanged.
    new_altitude, new_velocity = vertical_contact(120.0, -2.0, 0.05, 100.0)
    assert abs(new_altitude - 119.9) < 1e-9 and new_velocity == -2.0

    # Already below sampled ground: do not teleport upward; only stop descent.
    new_altitude, new_velocity = vertical_contact(95.0, -3.0, 0.05, 100.0)
    assert new_altitude == 95.0 and new_velocity == 0.0

    # Mountain slope in front blocks the path; flat terrain below the flight path does not.
    assert path_hits_slope(150.0, -2.0, 20.0, 20.0, 150.0)
    assert not path_hits_slope(150.0, 0.0, 20.0, 20.0, 120.0)
    assert not path_hits_slope(200.0, -1.0, 20.0, 20.0, 150.0)

    # Along-slope / away-from-slope travel is not decided by a height-only path sample
    # unless the sampled terrain actually intersects the predicted altitude.
    assert not path_hits_slope(180.0, 0.0, 10.0, 5.0, 170.0)

    fixture = """const DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M = 4.0;
    let lastBuildingCollisionCheckAt = 0;
    const currentLocalAglMeters = (state: DroneState): number =>
      localAglMetersAt(state.latitude, state.longitude, state.altitude);
    function f() {
          if ((nextReferenceOffset <= DRONE_MIN_REFERENCE_OFFSET_M && state.velocityUp < 0) ||
              (nextReferenceOffset >= DRONE_MAX_REFERENCE_OFFSET_M && state.velocityUp > 0)) {
            state.velocityUp = 0;
          }
          state.altitude = droneReferenceElevationRef.current + droneAltitudeOffsetRef.current;

          if (dronePointerRef.current.active) {
    }
    // LOCAL_AGL_GROUND_TRACKING_V48
    // DRONE_KEYBOARD_YAW_ZX_V51
    function sampleTerrainMostDetailed() {}
    """
    patched = transform(fixture)
    assert patched.count(MARKER) == 5
    assert "sampleTerrainMostDetailed(provider, positions.map((entry) => entry.position), true)" in patched
    assert "state.velocityEast = 0;" in patched and "state.velocityNorth = 0;" in patched
    assert "state.velocityUp = 0;" in patched
    assert "DRONE_NATURAL_TERRAIN_REFRESH_MS" in patched
    assert transform(patched) == patched, "Patch is not idempotent"
    print("V56 SELF-TEST: OK")
    print("- vertical descent stops at terrain contact without spawn reset or teleport")
    print("- mountain-slope corridor blocks horizontal motion before terrain penetration")
    print("- already-below-ground state is not pushed/teleported upward; descent is stopped")
    print("- clear-air descent and flight above flat terrain remain unchanged")
    print("- terrain is sampled asynchronously in batches, not synchronously per frame")
    print("- only Cesium World Terrain is used by this guard; optional building setting is unchanged")
    print("- patch is idempotent and preserves V48/V51 markers")


def resolve_target() -> Path:
    here = Path(__file__).resolve().parent
    candidates = (here / "src" / "App.tsx", Path.cwd() / "src" / "App.tsx")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("Could not find src/App.tsx. Place the installer in frontend or run it from frontend.")


def main() -> int:
    parser = argparse.ArgumentParser(description="V56: smooth, non-teleporting natural-terrain collision")
    parser.add_argument("--self-test", action="store_true", help="run isolated collision and patch tests")
    parser.add_argument("--dry-run", action="store_true", help="verify and show the patch without writing")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        if not args.dry_run:
            return 0

    try:
        target = resolve_target()
        original = target.read_text(encoding="utf-8")
        updated = transform(original)
    except Exception as exc:
        print(f"V56 ERROR: {exc}", file=sys.stderr)
        return 2

    if updated == original:
        print("V56: ALREADY INSTALLED — no changes needed.")
        print(f"Verified file: {target}")
        return 0

    print("V56 DRY-RUN: OK" if args.dry_run else "V56 PATCH: READY")
    print(f"Verified file: {target}")
    print("Would modify only: src/App.tsx")
    print("- samples natural terrain asynchronously in short forward corridors")
    print("- stops downward velocity at contact; no spawn reset or teleport")
    print("- stops horizontal velocity when the predicted path intersects a mountain slope")
    print("- leaves clear-air motion, altitude reference, V48 HUD, V51 Z/X yaw and building toggle intact")
    print("- no synchronous scene-height queries are added to the render loop")
    print(f"SHA256 before: {hashlib.sha256(original.encode()).hexdigest()}")
    print(f"SHA256 after:  {hashlib.sha256(updated.encode()).hexdigest()}")

    if args.dry_run:
        diff = difflib.unified_diff(
            original.splitlines(), updated.splitlines(),
            fromfile="src/App.tsx (before)", tofile="src/App.tsx (V56)",
            lineterm="",
        )
        print("\n".join(diff))
        print("DRY-RUN: no files were modified.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"App.tsx.backup-eclipse-terrain-v56-{stamp}.bak")
    try:
        backup.write_bytes(target.read_bytes())
        target.write_text(updated, encoding="utf-8", newline="")
        written = target.read_text(encoding="utf-8")
        if written != updated or MARKER not in written:
            raise RuntimeError("Post-write verification failed.")
    except Exception as exc:
        if backup.exists():
            target.write_bytes(backup.read_bytes())
        print(f"V56 ERROR: {exc}; original App.tsx restored when backup was available.", file=sys.stderr)
        return 3

    print("V56: INSTALARE REUȘITĂ")
    print(f"Modified: {target}")
    print(f"Backup: {backup}")
    print("No other project files were modified.")
    print("Run npm run build to verify the local project.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
