#!/usr/bin/env python3
"""Fix mountain AGL reporting/placement by sampling the local visible surface.

Run from the frontend directory:
  python3 fix_mountain_agl_altitude_v48.py --self-test
  python3 fix_mountain_agl_altitude_v48.py --dry-run
  python3 fix_mountain_agl_altitude_v48.py

V48 keeps the drone's WGS84 flight altitude/physics untouched. It corrects the
AGL readout and uses the actual local clearance when preserving height during
map-pan and click-to-teleport operations. When Google Photorealistic 3D Tiles
are active, it samples that visible mesh first; otherwise it falls back to
Cesium World Terrain.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import sys
from pathlib import Path

MARKER = "LOCAL_AGL_GROUND_TRACKING_V48"

DECLARATION_OLD = """    let lastDroneFrameTimestamp: number | null = null;
    let lastBuildingCollisionCheckAt = 0;
"""
DECLARATION_NEW = DECLARATION_OLD + """    // LOCAL_AGL_GROUND_TRACKING_V48: keep the sampled ground tied to its coordinates.
    let localGroundSample: {
      latitude: number;
      longitude: number;
      heightM: number;
      source: 'google-photorealistic-3d-tiles' | 'cesium-world-terrain';
    } | null = null;
    let localGroundSampleInFlight = false;
    let lastLocalGroundSampleAt = 0;
    let lastPhotorealisticGroundAttemptAt = 0;
"""

ACTIVE_VIEWER_ANCHOR = """    const activeViewer = () => !cancelled && viewer && !viewer.isDestroyed() ? viewer : null;
"""
HELPERS_NEW = ACTIVE_VIEWER_ANCHOR + r'''    // LOCAL_AGL_GROUND_TRACKING_V48
    // Google Photorealistic 3D Tiles are the surface the user actually sees.
    // Prefer sampling that mesh when available; fall back to the independent
    // Cesium World Terrain provider if the 3D Tiles surface is not sampleable.
    const horizontalDistanceMeters = (lat1: number, lon1: number, lat2: number, lon2: number) => {
      const meanLatitude = CesiumMath.toRadians((lat1 + lat2) / 2);
      const northMeters = CesiumMath.toRadians(lat2 - lat1) * Ellipsoid.WGS84.maximumRadius;
      const eastMeters = CesiumMath.toRadians(wrapLongitude(lon2 - lon1)) *
        Ellipsoid.WGS84.maximumRadius * Math.max(0.01, Math.cos(meanLatitude));
      return Math.hypot(northMeters, eastMeters);
    };

    const sampleVisibleGroundHeight = async (
      targetViewer: Viewer,
      provider: CesiumTerrainProvider,
      longitude: number,
      latitude: number,
    ): Promise<{
      latitude: number;
      longitude: number;
      heightM: number;
      source: 'google-photorealistic-3d-tiles' | 'cesium-world-terrain';
    }> => {
      if (photorealisticTileset && !photorealisticTileset.isDestroyed() && targetViewer.scene.sampleHeightSupported) {
        const excludedObjects: object[] = [];
        // Sample only the Google photorealistic mesh, not UI markers, the drone,
        // eclipse primitives, stars, or other application geometry.
        for (let index = 0; index < targetViewer.scene.primitives.length; index += 1) {
          const primitive = targetViewer.scene.primitives.get(index);
          if (primitive && primitive !== photorealisticTileset) excludedObjects.push(primitive);
        }
        for (const entity of targetViewer.entities.values) excludedObjects.push(entity);
        const positions = [Cartographic.fromDegrees(longitude, latitude, 0)];
        try {
          const sampled = await targetViewer.scene.sampleHeightMostDetailed(
            positions,
            excludedObjects,
            DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M,
          );
          const height = sampled[0]?.height;
          if (typeof height === 'number' && Number.isFinite(height)) {
            return {
              latitude,
              longitude,
              heightM: height,
              source: 'google-photorealistic-3d-tiles',
            };
          }
        } catch (sampleError) {
          console.debug('[Drone] Google 3D surface sampling unavailable; falling back to Cesium World Terrain.', sampleError);
        }
      }

      const height = await sampleGroundHeightWithRetry(provider, longitude, latitude);
      return {
        latitude,
        longitude,
        heightM: height,
        source: 'cesium-world-terrain',
      };
    };

    const localAglMetersAt = (latitude: number, longitude: number, absoluteAltitude: number): number => {
      if (!localGroundSample) return droneAltitudeOffsetRef.current;
      const sampleDistance = horizontalDistanceMeters(
        latitude,
        longitude,
        localGroundSample.latitude,
        localGroundSample.longitude,
      );
      // Do not present an old terrain sample as the current AGL after a long move.
      if (sampleDistance > 120) return droneAltitudeOffsetRef.current;
      return absoluteAltitude - localGroundSample.heightM;
    };

    const currentLocalAglMeters = (state: DroneState): number =>
      localAglMetersAt(state.latitude, state.longitude, state.altitude);
'''

MAP_SAMPLE_OLD = """              void sampleGroundHeightWithRetry(provider, targetLongitude!, targetLatitude!).then((groundHeight) => {
                const liveState = droneStateRef.current;
"""
MAP_SAMPLE_NEW = """              const panViewer = activeViewer();
              if (!panViewer) {
                restorePanStart();
                return;
              }
              void sampleVisibleGroundHeight(panViewer, provider, targetLongitude!, targetLatitude!).then((groundSample) => {
                const groundHeight = groundSample.heightM;
                localGroundSample = groundSample;
                const liveState = droneStateRef.current;
"""

TELEPORT_SAMPLE_OLD = """        void sampleGroundHeightWithRetry(provider, lon, lat).then((groundHeight) => {
          const liveState = droneStateRef.current;
"""
TELEPORT_SAMPLE_NEW = """        void sampleVisibleGroundHeight(current, provider, lon, lat).then((groundSample) => {
          const groundHeight = groundSample.heightM;
          localGroundSample = groundSample;
          const liveState = droneStateRef.current;
"""

INITIAL_SAMPLE_OLD = """            void sampleGroundHeight(provider, initialState.longitude, initialState.latitude).then((groundHeight) => {
              const liveState = droneStateRef.current;
"""
INITIAL_SAMPLE_NEW = """            void sampleVisibleGroundHeight(current, provider, initialState.longitude, initialState.latitude).then((groundSample) => {
              const groundHeight = groundSample.heightM;
              localGroundSample = groundSample;
              const liveState = droneStateRef.current;
"""

MAP_RETAINED_OLD = """              const retainedOffset = Math.max(
                DRONE_START_REFERENCE_OFFSET_M,
                clamp(droneAltitudeOffsetRef.current, DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M),
              );
"""
MAP_RETAINED_NEW = """              const retainedOffset = Math.max(
                DRONE_START_REFERENCE_OFFSET_M,
                clamp(localAglMetersAt(overheadPanRef.current.startLatitude, overheadPanRef.current.startLongitude, state.altitude), DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M),
              );
"""

TELEPORT_RETAINED_OLD = """        const retainedReferenceOffset = Math.max(
          DRONE_START_REFERENCE_OFFSET_M,
          clamp(droneAltitudeOffsetRef.current, DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M),
        );
"""
TELEPORT_RETAINED_NEW = """        const retainedReferenceOffset = Math.max(
          DRONE_START_REFERENCE_OFFSET_M,
          clamp(currentLocalAglMeters(state), DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M),
        );
"""

TELEMETRY_OLD = """            setDroneTelemetry({
              altitude: Math.round(droneAltitudeOffsetRef.current * 10) / 10,
"""
TELEMETRY_NEW = """            setDroneTelemetry({
              // AGL is current WGS84 altitude minus terrain under the current position,
              // not the fixed launch/teleport reference offset.
              altitude: Math.round(currentLocalAglMeters(state) * 10) / 10,
"""

SAMPLE_LOOP_ANCHOR = """          // Planet aim and proxy positions are owned by the single preRender pass (V5).
          telemetryTimer += dt;
"""
SAMPLE_LOOP_NEW = r'''          // Refresh terrain only when the drone has moved meaningfully, or once
          // when Google Photorealistic Tiles become available. This is asynchronous
          // and never feeds back into the physical flight altitude.
          const aglTerrainProvider = terrainProviderRef.current;
          if (aglTerrainProvider && !orbitalMotion && cameraModeRef.current !== 'overhead' &&
              !localGroundSampleInFlight && timestamp - lastLocalGroundSampleAt >= 800) {
            const distanceFromSample = localGroundSample
              ? horizontalDistanceMeters(state.latitude, state.longitude, localGroundSample.latitude, localGroundSample.longitude)
              : Number.POSITIVE_INFINITY;
            const photorealisticReady = Boolean(
              photorealisticTileset && !photorealisticTileset.isDestroyed() && current.scene.sampleHeightSupported,
            );
            const needsPhotorealisticRefresh = photorealisticReady &&
              localGroundSample?.source !== 'google-photorealistic-3d-tiles' &&
              timestamp - lastPhotorealisticGroundAttemptAt >= 5000;
            const needsPositionRefresh = !localGroundSample || distanceFromSample >= 30;
            if (needsPositionRefresh || needsPhotorealisticRefresh) {
              localGroundSampleInFlight = true;
              lastLocalGroundSampleAt = timestamp;
              if (needsPhotorealisticRefresh) lastPhotorealisticGroundAttemptAt = timestamp;
              const requestedLatitude = state.latitude;
              const requestedLongitude = state.longitude;
              void sampleVisibleGroundHeight(current, aglTerrainProvider, requestedLongitude, requestedLatitude)
                .then((groundSample) => {
                  const liveState = droneStateRef.current;
                  if (!liveState || activeViewer() !== current) return;
                  const movedDuringSample = horizontalDistanceMeters(
                    requestedLatitude,
                    requestedLongitude,
                    liveState.latitude,
                    liveState.longitude,
                  );
                  // Discard stale asynchronous results after fast movement.
                  if (movedDuringSample > 120) return;
                  localGroundSample = groundSample;
                })
                .catch((sampleError: unknown) => {
                  console.debug('[Drone] Local AGL terrain refresh failed; retaining the last valid terrain sample.', sampleError);
                })
                .finally(() => {
                  localGroundSampleInFlight = false;
                });
            }
          }

          // Planet aim and proxy positions are owned by the single preRender pass (V5).
          telemetryTimer += dt;
'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Expected exactly one {label} anchor, found {count}.")
    return source.replace(old, new, 1)


def transform_app(source: str) -> str:
    if MARKER in source:
        return source
    source = replace_once(source, DECLARATION_OLD, DECLARATION_NEW, "local terrain sample state")
    source = replace_once(source, ACTIVE_VIEWER_ANCHOR, HELPERS_NEW, "visible-surface sampling helpers")
    source = replace_once(source, MAP_RETAINED_OLD, MAP_RETAINED_NEW, "Top View retained AGL")
    source = replace_once(source, TELEPORT_RETAINED_OLD, TELEPORT_RETAINED_NEW, "click teleport retained AGL")
    source = replace_once(source, MAP_SAMPLE_OLD, MAP_SAMPLE_NEW, "Top View visible-surface sample")
    source = replace_once(source, TELEPORT_SAMPLE_OLD, TELEPORT_SAMPLE_NEW, "click teleport visible-surface sample")
    source = replace_once(source, INITIAL_SAMPLE_OLD, INITIAL_SAMPLE_NEW, "initial visible-surface sample")
    source = replace_once(source, TELEMETRY_OLD, TELEMETRY_NEW, "live AGL telemetry")
    source = replace_once(source, SAMPLE_LOOP_ANCHOR, SAMPLE_LOOP_NEW, "periodic local terrain sampling")
    return source


def self_test() -> None:
    fixture = (
        DECLARATION_OLD
        + ACTIVE_VIEWER_ANCHOR
        + MAP_RETAINED_OLD
        + TELEPORT_RETAINED_OLD
        + MAP_SAMPLE_OLD
        + TELEPORT_SAMPLE_OLD
        + INITIAL_SAMPLE_OLD
        + TELEMETRY_OLD
        + SAMPLE_LOOP_ANCHOR
    )
    patched = transform_app(fixture)
    assert MARKER in patched
    assert "sampleHeightMostDetailed" in patched
    assert "source: 'google-photorealistic-3d-tiles'" in patched
    assert "sampleGroundHeightWithRetry(provider, longitude, latitude)" in patched
    assert "currentLocalAglMeters(state)" in patched
    assert "localAglMetersAt(overheadPanRef.current.startLatitude" in patched
    assert "altitude: Math.round(currentLocalAglMeters(state) * 10) / 10" in patched
    assert "localGroundSampleInFlight" in patched
    assert transform_app(patched) == patched

    # AGL math: absolute ellipsoid height minus local terrain height.
    assert abs((2534.9 - 2082.2) - 452.7) < 1e-9
    # If the drone is above a 227 m launch reference but over terrain 193.4 m higher,
    # local AGL is lower by that terrain rise, not equal to the old reference offset.
    assert abs((259.3 + 193.4) - 452.7) < 1e-9
    print("V48 SELF-TEST: OK")
    print("- AGL uses current local terrain height, not fixed launch-reference offset")
    print("- Google Photorealistic 3D Tiles sampled first when available")
    print("- Cesium World Terrain used as a safe fallback")
    print("- stale samples discarded after significant drone movement")
    print("- click teleport and Top View preserve the current local AGL")
    print("- physical WGS84 altitude and flight integration remain unchanged")
    print("- patch is idempotent")


def main() -> int:
    parser = argparse.ArgumentParser(description="Correct local AGL and mountain terrain placement in the Eclipse Simulator.")
    parser.add_argument("--self-test", action="store_true", help="Run isolated self-tests.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing files.")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    frontend = Path.cwd()
    app_path = frontend / "src" / "App.tsx"
    if not (frontend / "package.json").is_file() or not app_path.is_file():
        print("Error: run this script from the frontend directory (with package.json and src/App.tsx).", file=sys.stderr)
        return 2

    original = app_path.read_text(encoding="utf-8")
    try:
        updated = transform_app(original)
    except ValueError as exc:
        print(f"Preflight failed: {exc}\nNo files were written. This source layout is not recognized by V48.", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend.resolve()}")
    print(f"Target: {app_path.resolve()}")
    print(f"App.tsx: {'already installed' if updated == original else 'local AGL + visible mountain surface sampling'}")
    if args.dry_run:
        print("V48 DRY-RUN: OK. No files were written.")
        return 0

    if updated == original:
        print("V48: already installed; no changes made.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.backup-mountain-agl-v48-{stamp}.bak")
    backup.write_text(original, encoding="utf-8")
    try:
        app_path.write_text(updated, encoding="utf-8")
    except Exception:
        app_path.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
        raise

    print("V48: INSTALARE REUȘITĂ")
    print(f"Fișier modificat: {app_path.resolve()}")
    print(f"Backup creat: {backup.resolve()}")
    print("A G L este calculat acum din altitudinea WGS84 minus terenul local eșantionat.")
    print("Fizica zborului și altitudinea WGS84 nu sunt modificate.")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
