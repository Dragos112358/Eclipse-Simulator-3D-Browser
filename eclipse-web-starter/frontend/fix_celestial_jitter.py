#!/usr/bin/env python3
"""Stabilize DE440 sky rendering by interpolating global ECEF samples.

Run from the web frontend directory or the project root:
    python3 fix_celestial_jitter.py

The installer backs up all changed files and refuses to write if source anchors
are not recognized. It updates backend/app/celestial.py, frontend/src/api.ts,
and frontend/src/App.tsx.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

BACKEND_CELESTIAL = r'''from __future__ import annotations

import math
from typing import Any

from skyfield.api import Star, wgs84
from skyfield.framelib import itrs

AU_KM = 149_597_870.7
EARTH_EQUATORIAL_RADIUS_KM = 6_378.137
SATURN_RING_OUTER_RADIUS_KM = 136_780.0
# Five equally spaced samples cover +/- one hour around the requested instant.
# At 3,000x playback and a 0.5 s request cadence this leaves ample room for
# local request latency while keeping the interpolation local and well behaved.
POSITION_SAMPLE_STEP_SECONDS = 1_800.0
POSITION_SAMPLE_OFFSETS_SECONDS = (-3_600.0, -1_800.0, 0.0, 1_800.0, 3_600.0)

BODIES: tuple[tuple[str, str, float], ...] = (
    ("Sun", "sun", 695_700.0),
    ("Moon", "moon", 1_737.4),
    ("Mercury", "mercury", 2_439.7),
    ("Venus", "venus", 6_051.8),
    ("Mars", "mars barycenter", 3_389.5),
    ("Jupiter", "jupiter barycenter", 69_911.0),
    ("Saturn", "saturn barycenter", 58_232.0),
    ("Uranus", "uranus barycenter", 25_362.0),
    ("Neptune", "neptune barycenter", 24_622.0),
)


def _wrap_degrees_delta(value: float) -> float:
    return (value + 180.0) % 360.0 - 180.0


def _enu_direction(altitude_deg: float, azimuth_deg: float) -> tuple[float, float, float]:
    """Unit line-of-sight vector in east/north/up coordinates."""
    altitude = math.radians(altitude_deg)
    azimuth = math.radians(azimuth_deg)
    horizontal = math.cos(altitude)
    return (
        math.sin(azimuth) * horizontal,
        math.cos(azimuth) * horizontal,
        math.sin(altitude),
    )


def _apparent_ecef_km(apparent: Any, observer_ecef_km: Any) -> list[float]:
    """Convert an apparent topocentric ray into an Earth-fixed target point.

    ``frame_xyz(itrs)`` is the apparent observer-to-body vector in ITRS. Adding
    the observer's fixed ITRS location yields a global ECEF point. This lets the
    browser move the observer/camera without mixing an old ENU frame with a new
    drone position.
    """
    relative_ecef = apparent.frame_xyz(itrs).km
    return [float(observer_ecef_km[i] + relative_ecef[i]) for i in range(3)]


def calculate_celestial_positions(
    module: Any,
    *,
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    second: float,
    latitude: float,
    longitude: float,
    elevation_m: float = 0.0,
    ephemeris_name: str = "de440.bsp",
) -> dict[str, Any]:
    """Return apparent celestial data and five global ECEF interpolation points.

    Topocentric apparent alt/az, distances and angular sizes remain available for
    telescope information. For scene placement, each body additionally carries
    five apparent ECEF positions at -3600, -1800, 0, +1800 and +3600 seconds.
    The frontend evaluates a bounded 4th-degree Lagrange interpolant every frame;
    it does not extrapolate stale ENU directions or astronomical distances.
    """
    t = module.build_tt_time(year, month, day, hour, minute, second)
    sample_times = [
        module.ts.tt_jd(float(t.tt) + offset / 86400.0)
        for offset in POSITION_SAMPLE_OFFSETS_SECONDS
    ]

    observer_location = wgs84.latlon(
        float(latitude),
        float(longitude),
        elevation_m=float(elevation_m),
    )
    observer = module.earth + observer_location
    observer_samples = [observer.at(sample_time) for sample_time in sample_times]
    observer_ecef_km = observer_location.itrs_xyz.km

    observer_height_km = max(0.0, float(elevation_m)) / 1000.0
    horizon_dip_deg = math.degrees(
        math.acos(EARTH_EQUATORIAL_RADIUS_KM / (EARTH_EQUATORIAL_RADIUS_KM + observer_height_km))
    )

    bodies: dict[str, dict[str, Any]] = {}
    sample_step = POSITION_SAMPLE_STEP_SECONDS
    for name, ephemeris_key, radius_km in BODIES:
        body = module.planets[ephemeris_key]
        apparent_samples = [
            observer_at.observe(body).apparent()
            for observer_at in observer_samples
        ]
        ecef_samples = [
            _apparent_ecef_km(apparent, observer_ecef_km)
            for apparent in apparent_samples
        ]

        apparent = apparent_samples[2]
        altitude, azimuth, distance = apparent.altaz(pressure_mbar=0.0)
        distance_km = float(distance.km)
        angular_diameter_deg = math.degrees(
            2.0 * math.asin(min(1.0, radius_km / distance_km))
        )
        right_ascension, declination, _ = apparent.radec(epoch="date")

        # Adjacent +/- 30 minute samples supply backwards-compatible telemetry.
        previous_apparent = apparent_samples[1]
        next_apparent = apparent_samples[3]
        previous_altitude, previous_azimuth, previous_distance = previous_apparent.altaz(pressure_mbar=0.0)
        next_altitude, next_azimuth, next_distance = next_apparent.altaz(pressure_mbar=0.0)
        previous_distance_km = float(previous_distance.km)
        next_distance_km = float(next_distance.km)
        previous_altitude_deg = float(previous_altitude.degrees)
        next_altitude_deg = float(next_altitude.degrees)
        previous_azimuth_deg = float(previous_azimuth.degrees)
        next_azimuth_deg = float(next_azimuth.degrees)
        previous_direction = _enu_direction(previous_altitude_deg, previous_azimuth_deg)
        current_direction = _enu_direction(float(altitude.degrees), float(azimuth.degrees))
        next_direction = _enu_direction(next_altitude_deg, next_azimuth_deg)

        previous_angular_diameter_deg = math.degrees(
            2.0 * math.asin(min(1.0, radius_km / previous_distance_km))
        )
        next_angular_diameter_deg = math.degrees(
            2.0 * math.asin(min(1.0, radius_km / next_distance_km))
        )

        bodies[name] = {
            "name": name,
            "position_reference": "planetary_system_barycenter" if "barycenter" in ephemeris_key else "body_center",
            "altitude_deg": float(altitude.degrees),
            "azimuth_deg": float(azimuth.degrees),
            "distance_km": distance_km,
            "distance_au": distance_km / AU_KM,
            "physical_radius_km": radius_km,
            "angular_diameter_deg": angular_diameter_deg,
            "angular_diameter_arcsec": angular_diameter_deg * 3600.0,
            "right_ascension_deg": float(right_ascension.degrees),
            "declination_deg": float(declination.degrees),
            "direction_enu": list(current_direction),
            "direction_rate_enu_per_s": [
                (next_direction[i] - previous_direction[i]) / (2.0 * sample_step)
                for i in range(3)
            ],
            "direction_acceleration_enu_per_s2": [
                (next_direction[i] - 2.0 * current_direction[i] + previous_direction[i]) / (sample_step ** 2)
                for i in range(3)
            ],
            "altitude_rate_deg_per_s": (next_altitude_deg - previous_altitude_deg) / (2.0 * sample_step),
            "altitude_acceleration_deg_per_s2": (
                next_altitude_deg - 2.0 * float(altitude.degrees) + previous_altitude_deg
            ) / (sample_step ** 2),
            "azimuth_rate_deg_per_s": _wrap_degrees_delta(next_azimuth_deg - previous_azimuth_deg) / (2.0 * sample_step),
            "distance_rate_km_per_s": (next_distance_km - previous_distance_km) / (2.0 * sample_step),
            "distance_acceleration_km_per_s2": (
                next_distance_km - 2.0 * distance_km + previous_distance_km
            ) / (sample_step ** 2),
            "angular_diameter_rate_arcsec_per_s": (
                next_angular_diameter_deg - previous_angular_diameter_deg
            ) * 3600.0 / (2.0 * sample_step),
            "position_ecef_samples_km": ecef_samples,
            "above_horizon": bool(
                float(altitude.degrees) + angular_diameter_deg / 2.0 >= -horizon_dip_deg
            ),
        }

    # IAU/NASA Saturn pole model. The same centred samples keep ring orientation
    # telemetry consistent with the body interpolation window.
    def observe_saturn_pole(sample_time: Any, observer_at: Any) -> tuple[float, float]:
        century = (float(sample_time.tt) - 2_451_545.0) / 36_525.0
        pole_ra_deg = 40.589 - 0.036 * century
        pole_dec_deg = 83.537 - 0.004 * century
        pole_star = Star(ra_hours=pole_ra_deg / 15.0, dec_degrees=pole_dec_deg)
        apparent_pole = observer_at.observe(pole_star).apparent()
        pole_altitude, pole_azimuth, _ = apparent_pole.altaz(pressure_mbar=0.0)
        return float(pole_altitude.degrees), float(pole_azimuth.degrees)

    pole_previous = observe_saturn_pole(sample_times[1], observer_samples[1])
    pole_current = observe_saturn_pole(sample_times[2], observer_samples[2])
    pole_next = observe_saturn_pole(sample_times[3], observer_samples[3])
    saturn = bodies["Saturn"]
    line_of_sight = _enu_direction(saturn["altitude_deg"], saturn["azimuth_deg"])
    pole_direction = _enu_direction(pole_current[0], pole_current[1])
    pole_dot = sum(a * b for a, b in zip(line_of_sight, pole_direction))
    pole_projected = tuple(
        pole_direction[i] - pole_dot * line_of_sight[i] for i in range(3)
    )
    projected_norm = math.sqrt(sum(component * component for component in pole_projected))
    if projected_norm > 1e-12:
        pole_projected = tuple(component / projected_norm for component in pole_projected)
        major_axis = (
            line_of_sight[1] * pole_projected[2] - line_of_sight[2] * pole_projected[1],
            line_of_sight[2] * pole_projected[0] - line_of_sight[0] * pole_projected[2],
            line_of_sight[0] * pole_projected[1] - line_of_sight[1] * pole_projected[0],
        )
        position_angle = math.degrees(math.atan2(major_axis[0], major_axis[1])) % 180.0
    else:
        position_angle = 0.0

    saturn.update({
        "ring_outer_radius_km": SATURN_RING_OUTER_RADIUS_KM,
        "ring_projected_ratio": abs(pole_dot),
        "ring_position_angle_deg": position_angle,
        "saturn_pole_altitude_deg": pole_current[0],
        "saturn_pole_azimuth_deg": pole_current[1],
        "saturn_pole_altitude_rate_deg_per_s": (pole_next[0] - pole_previous[0]) / (2.0 * sample_step),
        "saturn_pole_azimuth_rate_deg_per_s": _wrap_degrees_delta(pole_next[1] - pole_previous[1]) / (2.0 * sample_step),
    })

    return {
        "ephemeris": ephemeris_name,
        "rate_interval_seconds": sample_step,
        "position_sample_offsets_seconds": list(POSITION_SAMPLE_OFFSETS_SECONDS),
        "observer": {
            "latitude": float(latitude),
            "longitude": float(longitude),
            "elevation_m": float(elevation_m),
            "horizon_dip_deg": horizon_dip_deg,
            "position_ecef_km": [float(value) for value in observer_ecef_km],
        },
        "simulation_time": {
            "year": year,
            "month": month,
            "day": day,
            "hour": hour,
            "minute": minute,
            "second": second,
        },
        "bodies": bodies,
    }
'''


def find_project_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / "frontend" / "src" / "App.tsx").is_file() and (candidate / "backend" / "app" / "celestial.py").is_file():
            return candidate
        nested = candidate / "eclipse-web-starter"
        if (nested / "frontend" / "src" / "App.tsx").is_file() and (nested / "backend" / "app" / "celestial.py").is_file():
            return nested
    raise FileNotFoundError("Nu gasesc eclipse-web-starter cu frontend/src/App.tsx si backend/app/celestial.py.")


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"Anchor invalid pentru {label}: asteptam o aparitie, am gasit {count}.")
    return text.replace(old, new, 1)


def patch_api(api_text: str) -> str:
    if "position_ecef_samples_km:" in api_text:
        return api_text
    marker = "  direction_enu: [number, number, number];\n"
    addition = marker + "  /** Five global ECEF points at -3600, -1800, 0, +1800 and +3600 simulated seconds. */\n  position_ecef_samples_km: [number, number, number][];\n"
    return replace_once(api_text, marker, addition, "CelestialBodyPosition ECEF samples")


def patch_app(app_text: str) -> str:
    # The current source already imports LabelGraphics/ConstantProperty from the
    # previous label restoration fix. Refuse rather than silently produce TS errors.
    if "LabelGraphics," not in app_text or "ConstantProperty," not in app_text:
        raise RuntimeError("App.tsx nu contine importurile LabelGraphics si ConstantProperty; verifica versiunea proiectului.")

    marker = "const wrapLongitude = (value: number) => ((value + 180) % 360 + 360) % 360 - 180;\n"
    helper = marker + r'''

// Unreal-style celestial rendering: keep sky objects close to the camera,
// while their directions come from global ECEF coordinates and physical sizes.
const CELESTIAL_VISUAL_DISTANCE_M = 50_000_000; // 50,000 km, same as OrbitalManager.
const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS = 1_800;
const CELESTIAL_ECEF_MAX_OFFSET_SECONDS = 3_600;

type CelestialEcefSamples = [number, number, number][];

function interpolateCelestialEcefKm(
  samples: CelestialEcefSamples | undefined,
  deltaSeconds: number,
): Cartesian3 | null {
  if (!samples || samples.length !== 5) return null;
  const x = clamp(
    deltaSeconds / CELESTIAL_ECEF_SAMPLE_STEP_SECONDS,
    -2,
    2,
  );
  const nodes = [-2, -1, 0, 1, 2];
  let px = 0;
  let py = 0;
  let pz = 0;
  for (let i = 0; i < nodes.length; i += 1) {
    let weight = 1;
    for (let j = 0; j < nodes.length; j += 1) {
      if (i !== j) weight *= (x - nodes[j]) / (nodes[i] - nodes[j]);
    }
    px += samples[i][0] * weight;
    py += samples[i][1] * weight;
    pz += samples[i][2] * weight;
  }
  return new Cartesian3(px, py, pz);
}
'''
    app_text = replace_once(app_text, marker, helper, "ECEF interpolation helper")

    # Replace the old per-frame local-ENU quadratic extrapolation with bounded
    # interpolation of global ECEF positions and a camera-relative 50,000 km proxy.
    start_marker = "          const celestialDeltaSeconds = celestialSampleTimeRef.current"
    end_marker = "          if (!cameraAnchorTransformRef.current || !cameraAnchorInverseRef.current) {"
    if app_text.count(start_marker) != 1 or app_text.count(end_marker) != 1:
        raise RuntimeError("Nu gasesc blocul de actualizare per-frame al corpurilor ceresti.")
    start = app_text.index(start_marker)
    end = app_text.index(end_marker, start)
    replacement = r'''          const celestialDeltaSeconds = celestialSampleTimeRef.current
            ? clamp(
                JulianDate.secondsDifference(current.clock.currentTime, celestialSampleTimeRef.current),
                -CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
                CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
              )
            : 0;
          const celestialDirectionsEnu: Record<string, Cartesian3> = {};
          if (celestialSampleTimeRef.current) {
            const fixedToEnu = Matrix4.inverseTransformation(droneEnuFrame, new Matrix4());
            const cameraPosition = Cartesian3.clone(current.camera.positionWC, new Cartesian3());
            for (const [bodyName, body] of Object.entries(celestialPositionsRef.current)) {
              const ecefKm = interpolateCelestialEcefKm(body.position_ecef_samples_km, celestialDeltaSeconds);
              if (!ecefKm) continue;
              const targetEcef = Cartesian3.multiplyByScalar(ecefKm, 1000, new Cartesian3());
              const observerToBody = Cartesian3.subtract(targetEcef, dronePosition, new Cartesian3());
              const distanceM = Cartesian3.magnitude(observerToBody);
              if (!Number.isFinite(distanceM) || distanceM <= 1) continue;
              const distanceKm = distanceM / 1000;
              const directionFixed = Cartesian3.divideByScalar(observerToBody, distanceM, new Cartesian3());
              const directionEnu = Matrix4.multiplyByPointAsVector(fixedToEnu, directionFixed, new Cartesian3());
              Cartesian3.normalize(directionEnu, directionEnu);
              celestialDirectionsEnu[bodyName] = directionEnu;

              const altitudeDegrees = CesiumMath.toDegrees(
                Math.atan2(directionEnu.z, Math.hypot(directionEnu.x, directionEnu.y)),
              );
              const angularRadiusDegrees = CesiumMath.toDegrees(
                Math.asin(clamp(body.physical_radius_km / distanceKm, 0, 1)),
              );

              // Visual proxy at fixed camera range, matching the original Unreal
              // OrbitalManager's PlanetVisualDistanceKm. The angular size remains
              // physical, but Cesium no longer renders objects billions of km away.
              const cameraToBody = Cartesian3.subtract(targetEcef, cameraPosition, new Cartesian3());
              const cameraDistance = Cartesian3.magnitude(cameraToBody);
              if (cameraDistance <= 1) continue;
              Cartesian3.divideByScalar(cameraToBody, cameraDistance, cameraToBody);
              const bodyPosition = Cartesian3.add(
                cameraPosition,
                Cartesian3.multiplyByScalar(cameraToBody, CELESTIAL_VISUAL_DISTANCE_M, new Cartesian3()),
                new Cartesian3(),
              );

              const bodyEntity = current.entities.getById(`celestial-${bodyName.toLowerCase()}`);
              if (bodyEntity) {
                if (bodyEntity.position instanceof ConstantPositionProperty) {
                  bodyEntity.position.setValue(bodyPosition);
                } else {
                  bodyEntity.position = new ConstantPositionProperty(bodyPosition);
                }
                bodyEntity.show = altitudeDegrees + angularRadiusDegrees >= -celestialHorizonDipRef.current;
              }
              if (bodyName === 'Saturn') {
                const rings = current.entities.getById('celestial-saturn-rings');
                if (rings) {
                  if (rings.position instanceof ConstantPositionProperty) rings.position.setValue(bodyPosition);
                  else rings.position = new ConstantPositionProperty(bodyPosition);
                  rings.show = bodyEntity?.show ?? false;
                }
              }
            }
          }
'''
    app_text = app_text[:start] + replacement + app_text[end:]

    # Replace the first-sample placement loop. It now creates the proxies close to
    # the camera and uses the physical angular diameter to set their visual radius.
    start_marker = "        const observerPosition = Cartesian3.fromDegrees(\n"
    end_marker = "        // Saturn's ring billboard has real metre dimensions and the projected\n"
    if app_text.count(start_marker) != 1 or app_text.count(end_marker) != 1:
        raise RuntimeError("Nu gasesc blocul de creare/update al entitatilor DE440.")
    start = app_text.index(start_marker)
    end = app_text.index(end_marker, start)
    replacement = r'''        const observerPosition = Cartesian3.fromDegrees(
          observer.longitude,
          observer.latitude,
          observer.altitude,
        );
        const enuToFixed = Transforms.eastNorthUpToFixedFrame(
          observerPosition,
          Ellipsoid.WGS84,
          new Matrix4(),
        );
        const cameraPosition = Cartesian3.clone(currentViewer.camera.positionWC, new Cartesian3());
        const worldPositions: Record<string, Cartesian3> = {};
        let maximumDistanceM = CELESTIAL_VISUAL_DISTANCE_M * 1.15;
        const sampleDeltaSeconds = clamp(
          JulianDate.secondsDifference(currentViewer.clock.currentTime, ephemerisSampleTime),
          -CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
          CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
        );

        for (const [name, body] of Object.entries(sample.bodies)) {
          const ecefKm = interpolateCelestialEcefKm(body.position_ecef_samples_km, sampleDeltaSeconds);
          if (!ecefKm) throw new Error(`DE440 ${name}: missing five-point ECEF interpolation data.`);
          const targetEcef = Cartesian3.multiplyByScalar(ecefKm, 1000, new Cartesian3());
          const cameraToBody = Cartesian3.subtract(targetEcef, cameraPosition, new Cartesian3());
          const cameraDistance = Cartesian3.magnitude(cameraToBody);
          if (!Number.isFinite(cameraDistance) || cameraDistance <= 1) {
            throw new Error(`DE440 ${name}: invalid ECEF distance.`);
          }
          Cartesian3.divideByScalar(cameraToBody, cameraDistance, cameraToBody);
          const position = Cartesian3.add(
            cameraPosition,
            Cartesian3.multiplyByScalar(cameraToBody, CELESTIAL_VISUAL_DISTANCE_M, new Cartesian3()),
            new Cartesian3(),
          );
          worldPositions[name] = position;

          const textureUrl = PLANET_TEXTURES[name];
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          const material = textureUrl
            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
          const visualRadiusM = Math.max(
            0.01,
            Math.tan(CesiumMath.toRadians(body.angular_diameter_deg / 2)) * CELESTIAL_VISUAL_DISTANCE_M,
          );
          const radii = new Cartesian3(visualRadiusM, visualRadiusM, visualRadiusM);
          const entityId = `celestial-${name.toLowerCase()}`;
          let entity = currentViewer.entities.getById(entityId);
          if (!entity) {
            entity = currentViewer.entities.add({
              id: entityId,
              name: `DE440 ${name}`,
              position,
              show: body.above_horizon,
              ellipsoid: {
                radii,
                material,
                fill: true,
                outline: false,
              },
              label: {
                text: name,
                font: 'bold 14px sans-serif',
                fillColor: Color.WHITE,
                outlineColor: Color.BLACK,
                outlineWidth: 4,
                style: LabelStyle.FILL_AND_OUTLINE,
                pixelOffset: new Cartesian2(0, -24),
                disableDepthTestDistance: Number.POSITIVE_INFINITY,
                showBackground: true,
                backgroundColor: new Color(0.02, 0.04, 0.08, 0.82),
                backgroundPadding: new Cartesian2(5, 3),
              },
            });
          } else {
            if (entity.position instanceof ConstantPositionProperty) entity.position.setValue(position);
            else entity.position = new ConstantPositionProperty(position);
            entity.show = body.above_horizon;
            if (entity.ellipsoid) entity.ellipsoid.radii = new ConstantProperty(radii);
          }

          // Keep the planet labels visible even when an older entity is reused.
          const restoredLabel = entity.label ?? new LabelGraphics();
          restoredLabel.text = new ConstantProperty(name);
          restoredLabel.show = new ConstantProperty(true);
          restoredLabel.font = new ConstantProperty('bold 14px sans-serif');
          restoredLabel.fillColor = new ConstantProperty(Color.WHITE);
          restoredLabel.outlineColor = new ConstantProperty(Color.BLACK);
          restoredLabel.outlineWidth = new ConstantProperty(4);
          restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
          restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -24));
          restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
          restoredLabel.showBackground = new ConstantProperty(true);
          restoredLabel.backgroundColor = new ConstantProperty(new Color(0.02, 0.04, 0.08, 0.82));
          restoredLabel.backgroundPadding = new ConstantProperty(new Cartesian2(5, 3));
          entity.label = restoredLabel;
        }

'''
    app_text = app_text[:start] + replacement + app_text[end:]

    app_text = replace_once(
        app_text,
        "          const ringWidthM = saturn.ring_outer_radius_km * 2000;\n",
        "          const ringWidthM = (saturn.ring_outer_radius_km * 2 / saturn.distance_km) * CELESTIAL_VISUAL_DISTANCE_M;\n",
        "Saturn visual ring scaling",
    )
    app_text = replace_once(
        app_text,
        "        if ('far' in frustum && typeof frustum.far === 'number') {\n          frustum.far = Math.max(frustum.far, maximumDistanceM * 1.08);\n        }\n",
        "        if ('far' in frustum && typeof frustum.far === 'number') {\n          // Keep the depth range finite; the sky bodies are visual proxies near the camera.\n          frustum.far = Math.max(75_000_000, maximumDistanceM * 1.08);\n        }\n",
        "Cesium far plane",
    )
    # Normalize either the original 4/s schedule or the earlier 2/s hotfix.
    schedule_pattern = re.compile(
        r"scheduleNext\(clockRate > 0 \? clamp\((?:250_000|500_000) / clockRate, (?:250|500), (?:1500|2000)\) : (?:1500|2000)\);"
    )
    schedule_match = schedule_pattern.search(app_text)
    if not schedule_match:
        raise RuntimeError("Nu gasesc formula cunoscuta de programare a requesturilor DE440.")
    app_text = (
        app_text[:schedule_match.start()]
        + "scheduleNext(clockRate > 0 ? clamp(500_000 / clockRate, 500, 2000) : 2000);"
        + app_text[schedule_match.end():]
    )
    old_poll_comment = "        // Target roughly 250 simulated seconds between DE440 samples.\n        // This caps the API load at 4 requests/s while the animation loop\n        // continuously evaluates the local quadratic ephemeris between samples.\n"
    app_text = app_text.replace(
        old_poll_comment,
        "        // Maximum two DE440 requests per second; the frame loop interpolates local ECEF samples.\n",
        1,
    )

    # Keep the last valid sky sample on transient API errors; hiding all entities
    # on one failed HTTP request created visible pop-out/pop-in flicker.
    old_error = r'''          // Never leave stale bodies at a previous date or observer position.
          celestialPositionsRef.current = {};
          celestialSampleTimeRef.current = null;
          const failedViewer = viewerRef.current;
          if (failedViewer && !failedViewer.isDestroyed()) {
            for (const bodyName of ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune']) {
              const staleEntity = failedViewer.entities.getById(`celestial-${bodyName.toLowerCase()}`);
              if (staleEntity) staleEntity.show = false;
            }
            const staleRings = failedViewer.entities.getById('celestial-saturn-rings');
            if (staleRings) staleRings.show = false;
          }
'''
    old_previous_hotfix = r'''          // Keep the last valid DE440 sample visible during a transient failure.
          // The animation loop continues to extrapolate it between successful samples.
'''
    new_error = r'''          // Keep the last valid ECEF sample visible during a transient request
          // failure. It is bounded to the interpolation window and replaced as
          // soon as the next successful DE440 sample arrives.
'''
    if old_error in app_text:
        app_text = app_text.replace(old_error, new_error, 1)
    elif old_previous_hotfix in app_text:
        app_text = app_text.replace(old_previous_hotfix, new_error, 1)
    elif "Keep the last valid ECEF sample visible during a transient request" not in app_text:
        raise RuntimeError("Nu gasesc blocul de tratare a erorilor DE440.")

    # Clear a transient optics error after the next successful ephemeris response.
    success_anchor = "        celestialSampleTimeRef.current = ephemerisSampleTime;"
    success_replacement = success_anchor + "\n        if (opticsTargetRef.current !== 'Free (None)') setOpticsError('');"
    if success_anchor in app_text and success_replacement not in app_text:
        app_text = app_text.replace(success_anchor, success_replacement, 1)

    # The tracked-camera direction must use the same live ECEF-derived ENU ray as
    # the body proxies, rather than a stale topocentric direction from request time.
    old_tracking = r'''            directionEnu = new Cartesian3(
              trackedBody.direction_enu[0] + trackedBody.direction_rate_enu_per_s[0] * celestialDeltaSeconds + 0.5 * trackedBody.direction_acceleration_enu_per_s2[0] * celestialDeltaSeconds * celestialDeltaSeconds,
              trackedBody.direction_enu[1] + trackedBody.direction_rate_enu_per_s[1] * celestialDeltaSeconds + 0.5 * trackedBody.direction_acceleration_enu_per_s2[1] * celestialDeltaSeconds * celestialDeltaSeconds,
              trackedBody.direction_enu[2] + trackedBody.direction_rate_enu_per_s[2] * celestialDeltaSeconds + 0.5 * trackedBody.direction_acceleration_enu_per_s2[2] * celestialDeltaSeconds * celestialDeltaSeconds,
            );
            Cartesian3.normalize(directionEnu, directionEnu);
'''
    new_tracking = r'''            directionEnu = celestialDirectionsEnu[opticsTargetRef.current]
              ? Cartesian3.clone(celestialDirectionsEnu[opticsTargetRef.current], new Cartesian3())
              : new Cartesian3(...trackedBody.direction_enu);
            Cartesian3.normalize(directionEnu, directionEnu);
'''
    app_text = replace_once(app_text, old_tracking, new_tracking, "live ECEF direction for telescope tracking")
    return app_text


def main() -> int:
    try:
        root = find_project_root(Path.cwd().resolve())
        backend_path = root / "backend" / "app" / "celestial.py"
        api_path = root / "frontend" / "src" / "api.ts"
        app_path = root / "frontend" / "src" / "App.tsx"
        current = {
            backend_path: backend_path.read_text(encoding="utf-8"),
            api_path: api_path.read_text(encoding="utf-8"),
            app_path: app_path.read_text(encoding="utf-8"),
        }
        updated = {
            backend_path: BACKEND_CELESTIAL,
            api_path: patch_api(current[api_path]),
            app_path: patch_app(current[app_path]),
        }

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_root = Path.home() / ".eclipse-simulator-backups" / f"celestial-jitter-{stamp}"
        backup_root.mkdir(parents=True, exist_ok=False)
        for path, content in current.items():
            relative = path.relative_to(root)
            backup = backup_root / relative
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_text(content, encoding="utf-8")

        # Stage all new files before replacing any original file.
        staged: dict[Path, Path] = {}
        try:
            for path, content in updated.items():
                fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
                with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                    handle.write(content)
                staged[path] = Path(temp_name)
            for path, temp_path in staged.items():
                os.replace(temp_path, path)
        finally:
            for temp_path in staged.values():
                if temp_path.exists():
                    temp_path.unlink()

        print("[OK] Backend-ul returneaza cinci pozitii ECEF globale per corp (-3600..+3600 s).")
        print("[OK] Cesium interpoleaza ECEF cu Lagrange de ordinul 4, limitat la fereastra calculata.")
        print("[OK] Corpurile sunt randate la distanta vizuala fixa de 50.000 km, ca in Unreal.")
        print("[OK] Dimensiunile aparente raman calculate din raza si distanta fizica DE440.")
        print("[OK] Polling-ul DE440 este limitat la maximum 2 cereri/secunda.")
        print("[OK] Erorile HTTP tranzitorii nu mai ascund instantaneu planetele.")
        print(f"[OK] Backup: {backup_root}")
        print("Urmatorul pas: npm run build in frontend; apoi reporneste backend-ul.")
        return 0
    except Exception as exc:
        print(f"[EROARE] {exc}", file=sys.stderr)
        print("Nu s-a modificat niciun fisier.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
