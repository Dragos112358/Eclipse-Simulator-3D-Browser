#!/usr/bin/env python3
"""Upgrade the existing six-camera patch with real LEO/GEO orbital motion.

Run from the WSL frontend directory:
    python3 Upgrade-CameraOrbitalDynamics.py

Restore the files backed up by this upgrade:
    python3 Upgrade-CameraOrbitalDynamics.py --restore
"""
from __future__ import annotations

import argparse
import codecs
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

MARKER = "CAMERA_ORBIT_DYNAMICS_V2"
OLD_MARKER = "CAMERA_PERSPECTIVES_WSL_PATCH_V1"
BACKUP_DIR = ".camera-orbit-upgrade-backups"


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def locate_frontend(requested: str | None) -> Path:
    candidates: list[Path] = []
    if requested:
        candidates.append(Path(requested).expanduser())
    here = Path(__file__).resolve().parent
    cwd = Path.cwd()
    candidates.extend((here, cwd, cwd / "frontend", here / "frontend"))
    for item in candidates:
        item = item.resolve()
        if (item / "src" / "App.tsx").is_file():
            return item
    fail(
        "Nu gasesc src/App.tsx. Ruleaza scriptul din frontend sau foloseste "
        "--frontend /cale/catre/frontend. Cautat in:\n  - "
        + "\n  - ".join(str(p.resolve()) for p in candidates)
    )


def replace_once(source: str, pattern: str, replacement: str, label: str, flags: int = 0) -> str:
    updated, count = re.subn(pattern, replacement, source, count=1, flags=flags)
    if count != 1:
        fail(f"Nu am putut identifica exact '{label}' (potriviri: {count}). Niciun fisier nu a fost modificat.")
    return updated


def replace_literal_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(f"Nu am gasit exact o singura aparitie pentru '{label}' (gasite: {count}). Niciun fisier nu a fost modificat.")
    return source.replace(old, new, 1)


ORBIT_TYPES = '''

type OrbitalMode = 'leo' | 'geo';
type OrbitalReturnPose = {
  latitude: number;
  longitude: number;
  altitude: number;
  referenceElevation: number;
  altitudeOffset: number;
};
type OrbitalMotion = {
  mode: OrbitalMode;
  radialUnitEci: Cartesian3;
  tangentUnitEci: Cartesian3;
  radiusM: number;
  angularRateRadS: number;
  orbitalSpeedMps: number;
  elapsedSeconds: number;
  returnPose: OrbitalReturnPose;
};

// Two-body circular-orbit values. GEO radius is derived from Earth's rotation,
// so the satellite remains above one longitude in the Earth-fixed Cesium scene.
const EARTH_GRAVITATIONAL_PARAMETER_M3_S2 = 3.986004418e14;
const EARTH_ROTATION_RATE_RAD_S = 7.2921150e-5;
const GEO_ORBIT_RADIUS_M = Math.cbrt(
  EARTH_GRAVITATIONAL_PARAMETER_M3_S2 / (EARTH_ROTATION_RATE_RAD_S ** 2),
);
const GEO_ORBIT_ALTITUDE_M = GEO_ORBIT_RADIUS_M - Ellipsoid.WGS84.maximumRadius;
const LEO_ORBIT_ALTITUDE_M = 550_000;
'''

SELECT_CAMERA_CALLBACK = '''  const selectCameraPerspective = useCallback((nextMode: CameraMode) => {
    const state = droneStateRef.current;
    if (!state) return;

    const previousOrbit = orbitalMotionRef.current;
    if (nextMode === 'leo' || nextMode === 'geo') {
      const returnPose: OrbitalReturnPose = previousOrbit?.returnPose ?? {
        latitude: state.latitude,
        longitude: state.longitude,
        altitude: state.altitude,
        referenceElevation: droneReferenceElevationRef.current,
        altitudeOffset: droneAltitudeOffsetRef.current,
      };
      const altitudeM = nextMode === 'leo' ? LEO_ORBIT_ALTITUDE_M : GEO_ORBIT_ALTITUDE_M;
      const latitude = nextMode === 'geo' ? 0 : state.latitude;
      const longitude = state.longitude;
      const startPosition = Cartesian3.fromDegrees(longitude, latitude, altitudeM, Ellipsoid.WGS84);
      const radiusM = nextMode === 'geo' ? GEO_ORBIT_RADIUS_M : Cartesian3.magnitude(startPosition);
      const radialUnitEci = Cartesian3.normalize(startPosition, new Cartesian3());
      const longitudeRad = CesiumMath.toRadians(longitude);
      const east = new Cartesian3(-Math.sin(longitudeRad), Math.cos(longitudeRad), 0);
      const north = Cartesian3.cross(radialUnitEci, east, new Cartesian3());
      Cartesian3.normalize(north, north);
      const heading = nextMode === 'geo' ? Math.PI / 2 : state.heading;
      const tangentUnitEci = Cartesian3.add(
        Cartesian3.multiplyByScalar(east, Math.sin(heading), new Cartesian3()),
        Cartesian3.multiplyByScalar(north, Math.cos(heading), new Cartesian3()),
        new Cartesian3(),
      );
      Cartesian3.normalize(tangentUnitEci, tangentUnitEci);
      const speedMps = Math.sqrt(EARTH_GRAVITATIONAL_PARAMETER_M3_S2 / radiusM);

      orbitalMotionRef.current = {
        mode: nextMode,
        radialUnitEci,
        tangentUnitEci,
        radiusM,
        angularRateRadS: speedMps / radiusM,
        orbitalSpeedMps: speedMps,
        elapsedSeconds: 0,
        returnPose,
      };
      state.latitude = latitude;
      state.longitude = longitude;
      state.altitude = altitudeM;
      state.heading = heading;
      state.pitch = 0;
      state.velocityEast = speedMps * Math.sin(heading);
      state.velocityNorth = speedMps * Math.cos(heading);
      state.velocityUp = 0;
      droneReferenceElevationRef.current = 0;
      droneAltitudeOffsetRef.current = altitudeM;
      setLatitude(latitude.toFixed(5));
      setLongitude(longitude.toFixed(5));
      setElevation(altitudeM.toFixed(1));
      setMapNotice(nextMode === 'leo'
        ? `LEO circular orbit activated · 550 km altitude · ${(speedMps / 1000).toFixed(2)} km/s · ${(2 * Math.PI / (speedMps / radiusM) / 60).toFixed(1)} min period.`
        : `GEO activated · 35,786 km altitude · ${(speedMps / 1000).toFixed(2)} km/s · 23 h 56 min period. It remains above the same longitude as Earth rotates.`);
    } else {
      if (previousOrbit) {
        const home = previousOrbit.returnPose;
        state.latitude = home.latitude;
        state.longitude = home.longitude;
        state.altitude = home.altitude;
        state.velocityEast = 0;
        state.velocityNorth = 0;
        state.velocityUp = 0;
        droneReferenceElevationRef.current = home.referenceElevation;
        droneAltitudeOffsetRef.current = home.altitudeOffset;
        state.pitch = 0;
        setLatitude(home.latitude.toFixed(5));
        setLongitude(home.longitude.toFixed(5));
        setElevation(home.referenceElevation.toFixed(1));
        setMapNotice('Orbital mode ended · drone returned to its saved surface position.');
      }
      orbitalMotionRef.current = null;
    }

    // Re-anchor Cesium's stable camera frame at the drone's new position.
    cameraAnchorTransformRef.current = null;
    cameraAnchorInverseRef.current = null;
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;
    cameraModeRef.current = nextMode;
    setCameraMode(nextMode);
    setCameraPerspectivesOpen(false);
    const activeViewer = viewerRef.current;
    if (activeViewer && !activeViewer.isDestroyed()) activeViewer.scene.requestRender();
  }, []);

'''

ORBIT_UPDATE = '''          let forward = 0;
          let right = 0;
          let accelerationEast = 0;
          let accelerationNorth = 0;
          let accelerationUp = 0;
          let speedNow = 0;
          const orbitalMotion = orbitalMotionRef.current;
          if (orbitalMotion) {
            // Exact circular two-body propagation in an inertial frame. The
            // ECEF conversion below lets Cesium render Earth rotating beneath LEO;
            // the GEO angular rate matches Earth rotation by construction.
            orbitalMotion.elapsedSeconds += elapsedSeconds;
            const phase = orbitalMotion.angularRateRadS * orbitalMotion.elapsedSeconds;
            const cosPhase = Math.cos(phase);
            const sinPhase = Math.sin(phase);
            const radius = orbitalMotion.radiusM;
            const inertialPosition = new Cartesian3(
              radius * (orbitalMotion.radialUnitEci.x * cosPhase + orbitalMotion.tangentUnitEci.x * sinPhase),
              radius * (orbitalMotion.radialUnitEci.y * cosPhase + orbitalMotion.tangentUnitEci.y * sinPhase),
              radius * (orbitalMotion.radialUnitEci.z * cosPhase + orbitalMotion.tangentUnitEci.z * sinPhase),
            );
            const orbitalSpeed = orbitalMotion.angularRateRadS * radius;
            const inertialVelocity = new Cartesian3(
              orbitalSpeed * (-orbitalMotion.radialUnitEci.x * sinPhase + orbitalMotion.tangentUnitEci.x * cosPhase),
              orbitalSpeed * (-orbitalMotion.radialUnitEci.y * sinPhase + orbitalMotion.tangentUnitEci.y * cosPhase),
              orbitalSpeed * (-orbitalMotion.radialUnitEci.z * sinPhase + orbitalMotion.tangentUnitEci.z * cosPhase),
            );

            const earthAngle = EARTH_ROTATION_RATE_RAD_S * orbitalMotion.elapsedSeconds;
            const cosEarth = Math.cos(earthAngle);
            const sinEarth = Math.sin(earthAngle);
            const earthFixedPosition = new Cartesian3(
              cosEarth * inertialPosition.x + sinEarth * inertialPosition.y,
              -sinEarth * inertialPosition.x + cosEarth * inertialPosition.y,
              inertialPosition.z,
            );
            // Keep the inertial orbital velocity for speed/heading telemetry;
            // GEO has zero ground-relative speed but still travels at ~3.07 km/s.
            const earthFixedInertialVelocity = new Cartesian3(
              cosEarth * inertialVelocity.x + sinEarth * inertialVelocity.y,
              -sinEarth * inertialVelocity.x + cosEarth * inertialVelocity.y,
              inertialVelocity.z,
            );
            const cartographic = Cartographic.fromCartesian(earthFixedPosition, Ellipsoid.WGS84);
            if (cartographic) {
              state.latitude = CesiumMath.toDegrees(cartographic.latitude);
              state.longitude = wrapLongitude(CesiumMath.toDegrees(cartographic.longitude));
              state.altitude = cartographic.height;
            }
            const latRad = CesiumMath.toRadians(state.latitude);
            const lonRad = CesiumMath.toRadians(state.longitude);
            const sinLat = Math.sin(latRad);
            const cosLat = Math.cos(latRad);
            const sinLon = Math.sin(lonRad);
            const cosLon = Math.cos(lonRad);
            const east = new Cartesian3(-sinLon, cosLon, 0);
            const north = new Cartesian3(-sinLat * cosLon, -sinLat * sinLon, cosLat);
            const up = new Cartesian3(cosLat * cosLon, cosLat * sinLon, sinLat);
            state.velocityEast = Cartesian3.dot(earthFixedInertialVelocity, east);
            state.velocityNorth = Cartesian3.dot(earthFixedInertialVelocity, north);
            state.velocityUp = Cartesian3.dot(earthFixedInertialVelocity, up);
            state.heading = (Math.atan2(state.velocityEast, state.velocityNorth) + Math.PI * 2) % (Math.PI * 2);
            state.pitch = Math.atan2(state.velocityUp, Math.hypot(state.velocityEast, state.velocityNorth));
            droneAltitudeOffsetRef.current = state.altitude - droneReferenceElevationRef.current;
            speedNow = orbitalMotion.orbitalSpeedMps;
          } else {
'''


def apply_patch(source: str) -> str:
    if MARKER in source:
        fail("Acest upgrade orbital V2 este deja instalat. Nu am modificat nimic.")
    if OLD_MARKER not in source:
        fail("Nu gasesc patchul anterior CAMERA_PERSPECTIVES_WSL_PATCH_V1. Acest upgrade trebuie rulat peste versiunea cu meniul celor 6 camere.")

    # 1. Add orbital-motion data structures and physical constants.
    source = replace_once(
        source,
        r"(type\s+DroneState\s*=\s*\{.*?\n\};)",
        lambda m: m.group(1) + ORBIT_TYPES,
        "DroneState definition",
        flags=re.DOTALL,
    )

    # 2. Add a ref that is read by the Cesium preUpdate loop.
    source = replace_once(
        source,
        r"(const\s+cameraModeRef\s*=\s*useRef<CameraMode>\('ground'\);)",
        r"\1\n  const orbitalMotionRef = useRef<OrbitalMotion | null>(null);",
        "cameraModeRef declaration",
    )

    # 3. Install one shared camera selection handler. Leaving an orbit restores
    #    the drone to its saved pre-orbit position; switching LEO <-> GEO keeps it.
    source = replace_once(
        source,
        r"(?=  const toggleCameraMode\s*=\s*useCallback\()",
        SELECT_CAMERA_CALLBACK,
        "toggleCameraMode insertion point",
    )
    source = replace_once(
        source,
        r"const\s+toggleCameraMode\s*=\s*useCallback\(\(\)\s*=>\s*\{\s*const next:\s*CameraMode\s*=\s*cameraModeRef\.current\s*===\s*'ground'\s*\?\s*'overhead'\s*:\s*'ground';\s*cameraModeRef\.current\s*=\s*next;\s*setCameraMode\(next\);\s*\},\s*\[\]\);",
        "const toggleCameraMode = useCallback(() => {\n    const next: CameraMode = cameraModeRef.current === 'ground' ? 'overhead' : 'ground';\n    selectCameraPerspective(next);\n  }, [selectCameraPerspective]);",
        "toolbar camera toggle handler",
    )

    # 4. Route the six-card chooser through the new orbit setup/restore logic.
    source = replace_once(
        source,
        r"onClick=\{\(\)\s*=>\s*\{\s*const nextMode = perspective\.id as CameraMode;\s*cameraModeRef\.current = nextMode;\s*setCameraMode\(nextMode\);\s*setCameraPerspectivesOpen\(false\);\s*\}\}",
        "onClick={() => selectCameraPerspective(perspective.id as CameraMode)}",
        "camera perspective option click handler",
    )

    source = replace_literal_once(
        source,
        "{ id: 'orbit', title: 'CINEMATIC ORBIT', subtitle: 'Automatic orbit around the drone', symbol: '⟳' },",
        "{ id: 'orbit', title: 'CINEMATIC', subtitle: 'Extended 22 m chase camera · no camera orbit', symbol: '◉' },",
        "cinematic menu description",
    )
    source = replace_literal_once(
        source,
        "{ id: 'leo', title: 'LEO · 550 KM', subtitle: 'Low Earth orbit overview', symbol: '◉' },",
        "{ id: 'leo', title: 'LEO · 550 KM', subtitle: 'Circular orbit · 7.59 km/s · 95.6 min', symbol: '◉' },",
        "LEO menu description",
    )
    source = replace_literal_once(
        source,
        "{ id: 'geo', title: 'GEO · 35,786 KM', subtitle: 'Geostationary-distance overview', symbol: '◎' },",
        "{ id: 'geo', title: 'GEO · 35,786 KM', subtitle: 'Geostationary · 3.07 km/s · 23 h 56 min', symbol: '◎' },",
        "GEO menu description",
    )

    # 5. Replace the old fake zoom-out/orbit camera poses. Cinematic is now a
    #    fixed 22 m follow camera; LEO/GEO look from the actual orbital drone.
    start = source.find("          } else if (cameraModeRef.current === 'orbit') {")
    end_marker = "          } else {\n            // Satellite / nadir view (the original overhead camera)."
    end = source.find(end_marker, start + 1) if start >= 0 else -1
    if start < 0 or end < 0:
        fail("Nu gasesc blocurile vechi CINEMATIC/LEO/GEO din camera. Niciun fisier nu a fost modificat.")
    new_camera_branches = '''          } else if (cameraModeRef.current === 'orbit') {
            // CINEMATIC: a stable, extended chase camera. It does not orbit the drone.
            const cinematicDistance = 22;
            cameraOffsetEnu = new Cartesian3(
              -Math.sin(state.heading) * cinematicDistance,
              -Math.cos(state.heading) * cinematicDistance,
              8,
            );
            const cinematicPitch = clamp(
              -Math.atan2(8, 22) + state.pitch,
              CesiumMath.toRadians(GROUND_CAMERA_MIN_PITCH_DEG),
              CesiumMath.toRadians(GROUND_CAMERA_MAX_PITCH_DEG),
            );
            const cinematicCosPitch = Math.cos(cinematicPitch);
            const cinematicSinPitch = Math.sin(cinematicPitch);
            directionEnu = new Cartesian3(
              Math.sin(state.heading) * cinematicCosPitch,
              Math.cos(state.heading) * cinematicCosPitch,
              cinematicSinPitch,
            );
            upEnu = new Cartesian3(
              -Math.sin(state.heading) * cinematicSinPitch,
              -Math.cos(state.heading) * cinematicSinPitch,
              cinematicCosPitch,
            );
          } else if (cameraModeRef.current === 'leo' || cameraModeRef.current === 'geo') {
            // The drone itself is physically on orbit. Follow it from behind so
            // the vehicle remains visible with Earth in the background.
            const orbitalTrailDistance = cameraModeRef.current === 'leo' ? 42 : 58;
            const orbitalCameraHeight = cameraModeRef.current === 'leo' ? 15 : 18;
            const orbitalForwardEast = Math.sin(state.heading);
            const orbitalForwardNorth = Math.cos(state.heading);
            cameraOffsetEnu = new Cartesian3(
              -orbitalForwardEast * orbitalTrailDistance,
              -orbitalForwardNorth * orbitalTrailDistance,
              orbitalCameraHeight,
            );
            directionEnu = new Cartesian3(
              orbitalForwardEast * orbitalTrailDistance,
              orbitalForwardNorth * orbitalTrailDistance,
              -orbitalCameraHeight,
            );
            Cartesian3.normalize(directionEnu, directionEnu);
            const radialUp = new Cartesian3(0, 0, 1);
            upEnu = Cartesian3.subtract(
              radialUp,
              Cartesian3.multiplyByScalar(
                directionEnu,
                Cartesian3.dot(radialUp, directionEnu),
                new Cartesian3(),
              ),
              new Cartesian3(),
            );
            if (Cartesian3.magnitudeSquared(upEnu) < 1e-10) {
              upEnu = new Cartesian3(0, 1, 0);
            } else {
              Cartesian3.normalize(upEnu, upEnu);
            }
'''
    source = source[:start] + new_camera_branches + source[end:]

    # 6. Keep capped dt for surface flight, but retain real elapsed time for orbital speed.
    source = replace_literal_once(
        source,
        "        const previous = lastDroneFrameTimestamp ?? timestamp;\n        const dt = clamp((timestamp - previous) / 1000, 0, 0.05);",
        "        const previous = lastDroneFrameTimestamp ?? timestamp;\n        const elapsedSeconds = Math.max(0, (timestamp - previous) / 1000);\n        const dt = clamp(elapsedSeconds, 0, 0.05);",
        "stepDrone wall-clock delta",
    )

    # 7. Put exact circular-orbit propagation into the existing frame loop.
    source = replace_literal_once(
        source,
        "        if (dt > 0) {\n          // Read each physical key independently. No watchdog timeout is used:",
        "        if (dt > 0) {\n" + ORBIT_UPDATE + "          // Read each physical key independently. No watchdog timeout is used:",
        "stepDrone physics entry",
    )
    # Variables that the shared model/rotor update below the branch reads must
    # be initialized outside the surface-flight branch.
    source = replace_literal_once(source, "          let forward = Number(isDown('KeyW', 'w')) - Number(isDown('KeyS', 's'));", "          forward = Number(isDown('KeyW', 'w')) - Number(isDown('KeyS', 's'));", "forward declaration")
    source = replace_literal_once(source, "          let right = Number(isDown('KeyD', 'd')) - Number(isDown('KeyA', 'a'));", "          right = Number(isDown('KeyD', 'd')) - Number(isDown('KeyA', 'a'));", "right declaration")
    for name in ("accelerationEast", "accelerationNorth", "accelerationUp"):
        source = replace_literal_once(source, f"          const {name} =", f"          {name} =", f"{name} declaration")
    source = replace_literal_once(
        source,
        "          const speedNow = Math.hypot(\n            state.velocityEast,\n            state.velocityNorth,\n            state.velocityUp,\n          );",
        "          speedNow = Math.hypot(\n            state.velocityEast,\n            state.velocityNorth,\n            state.velocityUp,\n          );",
        "surface flight speed declaration",
    )
    source = replace_literal_once(
        source,
        "          const dronePosition = Cartesian3.fromDegrees(state.longitude, state.latitude, state.altitude);",
        "          }\n\n          const dronePosition = Cartesian3.fromDegrees(state.longitude, state.latitude, state.altitude);",
        "end of surface-flight branch",
    )

    # 8. Any existing teleport/location operation that deliberately switches to
    #    ground mode cancels an active orbit before writing the new position.
    source, reset_count = re.subn(
        r"(?m)^(\s*)cameraModeRef\.current = 'ground';",
        r"\1orbitalMotionRef.current = null;\n\1cameraModeRef.current = 'ground';",
        source,
    )
    if reset_count < 1:
        fail("Nu am gasit resetarile de camera ground pentru teleport. Niciun fisier nu a fost modificat.")

    # 9. Show the real inertial orbital speed in km/s; use km/h for normal flight.
    source = replace_literal_once(
        source,
        '<div className="hud-speed"><strong>{droneTelemetry.speed}</strong><span>KM/H</span></div>',
        "<div className=\"hud-speed\"><strong>{orbitalMotionRef.current ? (orbitalMotionRef.current.orbitalSpeedMps / 1000).toFixed(2) : droneTelemetry.speed}</strong><span>{orbitalMotionRef.current ? 'KM/S' : 'KM/H'}</span></div>",
        "HUD speed readout",
    )

    # 10. Display a meaningful name for the cinematic mode in the HUD/toolbar.
    source = source.replace(
        "cameraMode === 'overhead' ? 'SATELLITE' : cameraMode.toUpperCase()",
        "cameraMode === 'overhead' ? 'SATELLITE' : cameraMode === 'orbit' ? 'CINEMATIC' : cameraMode.toUpperCase()",
    )

    source = source.replace("type CameraMode =", f"// {MARKER}\ntype CameraMode =", 1)
    return source


def restore(frontend: Path) -> None:
    root = frontend / BACKUP_DIR
    if not root.is_dir():
        fail(f"Nu exista backup pentru upgrade in {root}.")
    backups = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name)
    if not backups:
        fail("Nu exista backupuri pentru upgrade.")
    backup = backups[-1]
    app_backup = backup / "App.tsx"
    if not app_backup.is_file():
        fail(f"Backup incomplet: {backup}")
    shutil.copy2(app_backup, frontend / "src" / "App.tsx")
    print(f"RESTORED: {app_backup}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Upgrade LEO/GEO to real circular orbits and fix cinematic follow distance.")
    parser.add_argument("--frontend", help="Frontend folder; defaults to this script's folder or current directory.")
    parser.add_argument("--restore", action="store_true", help="Restore App.tsx from this upgrade's latest backup.")
    args = parser.parse_args()

    frontend = locate_frontend(args.frontend)
    app_path = frontend / "src" / "App.tsx"
    raw = app_path.read_bytes()
    had_bom = raw.startswith(codecs.BOM_UTF8)
    try:
        source = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        fail(f"App.tsx nu este UTF-8: {exc}")

    if args.restore:
        restore(frontend)
        return

    patched = apply_patch(source)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = frontend / BACKUP_DIR / stamp
    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(app_path, backup / "App.tsx")
    try:
        data = patched.encode("utf-8")
        if had_bom:
            data = codecs.BOM_UTF8 + data
        app_path.write_bytes(data)
    except Exception:
        shutil.copy2(backup / "App.tsx", app_path)
        raise

    print("SUCCESS: camera/orbit upgrade installed.")
    print(f"Frontend: {frontend}")
    print(f"Backup:   {backup}")
    print("LEO: the drone moves on a 550 km circular orbit · about 7.59 km/s · about 95.6 min per revolution.")
    print("GEO: the drone moves on a geostationary circular orbit · about 3.07 km/s · 23 h 56 min.")
    print("CINEMATIC: fixed 22 m trailing camera, no camera orbit.")
    print("Run: npm run build  (then npm run dev)")
    print("Undo: python3 Upgrade-CameraOrbitalDynamics.py --restore")


if __name__ == "__main__":
    main()
