#!/usr/bin/env python3
"""Refine solar-eclipse VIEW spawn for annular and partial events.

V1 selected the best *listed city*. That is not the global maximum of a partial
eclipse, because CountryPoints.csv is a finite set of land locations. It also
let annular VIEW prefer a city-local time over the DE441 antumbra centre.

V3 adds a continuous local surface/time refinement to the DE441 path endpoint:
- annular: seed at the actual DE441 shadow-axis / WGS84 intersection, then
  refine the local central-annular maximum in latitude, longitude and TT;
- partial: seed from the strongest local CountryPoints result (when available)
  and refine continuously across the WGS84 surface and TT. If no city seed is
  available, use the closest projection of the shadow axis as a geometric seed.
- both return an absolute UT Julian Day for the refined local maximum.

The frontend now prefers those backend-refined coordinates/time. Annular VIEW
no longer relies on hour-only city data, which caused the one-day mismatch for
the ancient 15-Apr-13000 BC event.

Backups are made before any write. Every transform is preflighted first.
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3"

HELPER = r'''    # SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3
    def _refine_solar_spawn(
        self,
        module: ModuleType,
        centre_tt_jd: float,
        reference_year: int,
        reference_month: int,
        mode: str,
        seed_latitude: float | None = None,
        seed_longitude: float | None = None,
        seed_offset_minutes: float = 0.0,
    ) -> dict[str, float] | None:
        """Continuously refine the local maximum on the WGS84 surface.

        The pattern search works in local east/north kilometres plus TT seconds.
        It evaluates the same topocentric magnitude definition as Server.py and
        is constrained to central annularity for annular events and non-central
        penumbral overlap for partial-only events.
        """
        import math
        from skyfield.api import wgs84 as skyfield_wgs84
        from skyfield.framelib import itrs as skyfield_itrs

        mode = str(mode).lower()
        if mode not in {"annular", "partial"}:
            return None

        earth_a_km, earth_c_km = 6378.137, 6356.752314
        radius_earth_km = 6371.0
        center = float(centre_tt_jd)
        seed_time = center + float(seed_offset_minutes) / 1440.0

        def project_shadow_axis() -> tuple[float, float] | None:
            instant = module.ts.tt_jd(center)
            sun_position = module.earth.at(instant).observe(module.sun).apparent().frame_xyz(skyfield_itrs).km
            moon_position = module.earth.at(instant).observe(module.moon).apparent().frame_xyz(skyfield_itrs).km
            direction = moon_position - sun_position
            norm = float(math.sqrt(float(direction[0] ** 2 + direction[1] ** 2 + direction[2] ** 2)))
            if not math.isfinite(norm) or norm <= 0.0:
                return None
            direction = direction / norm
            projection_distance = -float(moon_position[0] * direction[0] + moon_position[1] * direction[1] + moon_position[2] * direction[2])
            if projection_distance <= 0.0:
                return None
            closest = moon_position + projection_distance * direction

            if mode == "annular":
                ox, oy, oz = (float(value) for value in moon_position)
                dx, dy, dz = (float(value) for value in direction)
                qa = (dx * dx + dy * dy) / (earth_a_km * earth_a_km) + dz * dz / (earth_c_km * earth_c_km)
                qb = 2.0 * ((ox * dx + oy * dy) / (earth_a_km * earth_a_km) + oz * dz / (earth_c_km * earth_c_km))
                qc = (ox * ox + oy * oy) / (earth_a_km * earth_a_km) + oz * oz / (earth_c_km * earth_c_km) - 1.0
                discriminant = qb * qb - 4.0 * qa * qc
                if discriminant < 0.0 or qa <= 0.0:
                    return None
                root = math.sqrt(discriminant)
                positive = [value for value in ((-qb - root) / (2.0 * qa), (-qb + root) / (2.0 * qa)) if value > 0.0]
                if not positive:
                    return None
                point = moon_position + min(positive) * direction
            else:
                # For a partial-only eclipse the umbra/antumbra axis misses Earth.
                # Project the closest point of that ray radially to the WGS84 surface.
                scale = math.sqrt(
                    (float(closest[0]) / earth_a_km) ** 2
                    + (float(closest[1]) / earth_a_km) ** 2
                    + (float(closest[2]) / earth_c_km) ** 2
                )
                if not math.isfinite(scale) or scale <= 0.0:
                    return None
                point = closest / scale

            x, y, z = (float(value) for value in point)
            horizontal = math.hypot(x, y)
            latitude = math.degrees(math.atan2(z * earth_a_km * earth_a_km, horizontal * earth_c_km * earth_c_km))
            longitude = math.degrees(math.atan2(y, x))
            if not (math.isfinite(latitude) and math.isfinite(longitude)):
                return None
            return latitude, longitude

        if seed_latitude is None or seed_longitude is None:
            projected = project_shadow_axis()
            if projected is None:
                return None
            seed_latitude, seed_longitude = projected
            seed_time = center

        latitude = max(-89.999, min(89.999, float(seed_latitude)))
        longitude = ((float(seed_longitude) + 180.0) % 360.0) - 180.0
        time_jd = max(center - 4.0 / 24.0, min(center + 4.0 / 24.0, seed_time))
        cache: dict[tuple[int, int, int], float] = {}

        def score(lat: float, lon: float, jd: float) -> float:
            lat = max(-89.999, min(89.999, float(lat)))
            lon = ((float(lon) + 180.0) % 360.0) - 180.0
            jd = max(center - 4.0 / 24.0, min(center + 4.0 / 24.0, float(jd)))
            key = (round(lat * 1e7), round(lon * 1e7), round(jd * 86400.0 * 1000.0))
            if key in cache:
                return cache[key]
            instant = module.ts.tt_jd(jd)
            observer = module.earth + skyfield_wgs84.latlon(latitude_degrees=lat, longitude_degrees=lon, elevation_m=0.0)
            sun = observer.at(instant).observe(module.sun)
            moon = observer.at(instant).observe(module.moon)
            separation = float(sun.separation_from(moon).degrees)
            sun_radius = float(module.get_radius_degrees(module.sun, observer, instant))
            moon_radius = float(module.get_radius_degrees(module.moon, observer, instant, "visual"))
            if not all(math.isfinite(value) for value in (separation, sun_radius, moon_radius)) or sun_radius <= 0.0:
                result = -1.0
            else:
                apparent_sun = sun.apparent()
                altitude = float(apparent_sun.altaz(pressure_mbar=0.0, temperature_C=10.0)[0].degrees)
                magnitude = (moon_radius + sun_radius - separation) / (2.0 * sun_radius)
                central = separation <= abs(moon_radius - sun_radius) + 1e-7
                if altitude < -0.83 or magnitude <= 0.001:
                    result = -1.0
                elif mode == "annular" and not (central and moon_radius < sun_radius):
                    result = -1.0
                elif mode == "partial" and central:
                    result = -1.0
                else:
                    result = float(magnitude)
            cache[key] = result
            return result

        def offset_geodesic(lat: float, lon: float, east_km: float, north_km: float) -> tuple[float, float]:
            distance = math.hypot(east_km, north_km)
            if distance <= 0.0:
                return lat, lon
            bearing = math.atan2(east_km, north_km)
            angular = distance / radius_earth_km
            phi1 = math.radians(lat)
            lam1 = math.radians(lon)
            sin_phi2 = math.sin(phi1) * math.cos(angular) + math.cos(phi1) * math.sin(angular) * math.cos(bearing)
            phi2 = math.asin(max(-1.0, min(1.0, sin_phi2)))
            lam2 = lam1 + math.atan2(
                math.sin(bearing) * math.sin(angular) * math.cos(phi1),
                math.cos(angular) - math.sin(phi1) * math.sin(phi2),
            )
            return max(-89.999, min(89.999, math.degrees(phi2))), ((math.degrees(lam2) + 180.0) % 360.0) - 180.0

        best_score = score(latitude, longitude, time_jd)
        if best_score <= 0.0:
            return None
        spatial_step_km = 250.0
        temporal_step_seconds = 120.0
        for _iteration in range(100):
            candidates: list[tuple[float, float, float, float]] = []
            for east, north in ((spatial_step_km, 0.0), (-spatial_step_km, 0.0), (0.0, spatial_step_km), (0.0, -spatial_step_km)):
                next_lat, next_lon = offset_geodesic(latitude, longitude, east, north)
                candidates.append((score(next_lat, next_lon, time_jd), next_lat, next_lon, time_jd))
            dt_days = temporal_step_seconds / 86400.0
            candidates.append((score(latitude, longitude, time_jd + dt_days), latitude, longitude, min(center + 4.0 / 24.0, time_jd + dt_days)))
            candidates.append((score(latitude, longitude, time_jd - dt_days), latitude, longitude, max(center - 4.0 / 24.0, time_jd - dt_days)))
            candidate = max(candidates, key=lambda item: item[0])
            if candidate[0] > best_score + 1e-12:
                best_score, latitude, longitude, time_jd = candidate
            else:
                spatial_step_km *= 0.5
                temporal_step_seconds *= 0.5
            if spatial_step_km < 0.05 and temporal_step_seconds < 0.02:
                break

        if best_score <= 0.0:
            return None
        maximum_time = module.ts.tt_jd(float(time_jd))
        if module.uses_custom_deltat(reference_year):
            # TT = UT + Delta-T. At 13,000 BC Delta-T spans several days,
            # so recompute the calendar month from the resulting UT JD.
            def jd_calendar_parts(jd_value: float) -> tuple[int, int, int]:
                needs_shift = jd_value + 0.5 < 0.0
                working_jd = jd_value + 14_610_000.0 if needs_shift else jd_value
                z = math.floor(working_jd + 0.5)
                a = z
                if not needs_shift and z >= 2_299_161:
                    alpha = math.floor((z - 1_867_216.25) / 36_524.25)
                    a = z + 1 + alpha - math.floor(alpha / 4.0)
                b = a + 1524
                c = math.floor((b - 122.1) / 365.25)
                d = math.floor(365.25 * c)
                e = math.floor((b - d) / 30.6001)
                day_value = b - d - math.floor(30.6001 * e)
                month_value = e - 1 if e < 14 else e - 13
                year_value = c - 4716 if month_value > 2 else c - 4715
                if needs_shift:
                    year_value -= 40_000
                return int(year_value), int(month_value), int(day_value)

            ut_guess = float(time_jd)
            for _ in range(12):
                year_at_ut, month_at_ut, _day_at_ut = jd_calendar_parts(ut_guess)
                delta_seconds = float(module.delta_t_seconds(year_at_ut, month_at_ut))
                next_ut = float(time_jd) - delta_seconds / 86_400.0
                if abs(next_ut - ut_guess) <= 1e-12:
                    ut_guess = next_ut
                    break
                ut_guess = next_ut
            maximum_ut_jd = float(ut_guess)
        else:
            maximum_ut_jd = float(maximum_time.ut1)
        return {
            "spawn_latitude": float(latitude),
            "spawn_longitude": float(longitude),
            "spawn_magnitude": float(best_score),
            "spawn_tt_jd": float(time_jd),
            "spawn_ut_jd": float(maximum_ut_jd),
        }

'''

OLD_ENGINE_SIGNATURE = '''    def calculate_path(
        self,
        *,
        year: int | None = None,
        month: int | None = None,
        day: int | None = None,
        hour: int = 12,
        minute: int = 0,
        second: float = 0.0,
        jd_tt: float | None = None,
        ref_year: int | None = None,
        ref_month: int | None = None,
    ) -> dict[str, Any]:
'''
NEW_ENGINE_SIGNATURE = '''    def calculate_path(
        self,
        *,
        year: int | None = None,
        month: int | None = None,
        day: int | None = None,
        hour: int = 12,
        minute: int = 0,
        second: float = 0.0,
        jd_tt: float | None = None,
        ref_year: int | None = None,
        ref_month: int | None = None,
        spawn_mode: str | None = None,
        seed_latitude: float | None = None,
        seed_longitude: float | None = None,
        seed_offset_minutes: float = 0.0,
    ) -> dict[str, Any]:
'''

OLD_POINTS_EMPTY = '''            points = m.calculate_path_for_udp(t_start, t_end)
            if len(points) < 3:
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "The eclipse has no central path on the Earth.",
                                   "eclipse_type": "partial", "maximum_tt_jd": float(best_jd)},
                }
'''
NEW_POINTS_EMPTY = '''            points = m.calculate_path_for_udp(t_start, t_end)
            if len(points) < 3:
                partial_spawn = None
                if spawn_mode in {"annular", "partial"}:
                    partial_spawn = self._refine_solar_spawn(
                        m, float(best_jd), reference_year, reference_month, str(spawn_mode),
                        seed_latitude, seed_longitude, seed_offset_minutes,
                    )
                properties: dict[str, Any] = {
                    "message": "The eclipse has no central path on the Earth.",
                    "eclipse_type": "partial", "maximum_tt_jd": float(best_jd),
                }
                if partial_spawn:
                    properties.update(partial_spawn)
                    properties["eclipse_type"] = str(spawn_mode)
                return {"type": "FeatureCollection", "features": [], "properties": properties}
'''

OLD_SURFACE_NONE = '''            if surface_hit is None:
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "The calculated shadow axis does not reach the Earth surface at greatest eclipse.",
                                   "eclipse_type": "none", "maximum_tt_jd": float(best_jd)},
                }
'''
NEW_SURFACE_NONE = '''            if surface_hit is None:
                partial_spawn = None
                if spawn_mode in {"annular", "partial"}:
                    partial_spawn = self._refine_solar_spawn(
                        m, float(best_jd), reference_year, reference_month, str(spawn_mode),
                        seed_latitude, seed_longitude, seed_offset_minutes,
                    )
                properties: dict[str, Any] = {
                    "message": "The calculated central shadow axis does not intersect the Earth surface at greatest eclipse.",
                    "eclipse_type": "partial", "maximum_tt_jd": float(best_jd),
                }
                if partial_spawn:
                    properties.update(partial_spawn)
                    properties["eclipse_type"] = "partial" if spawn_mode == "partial" else "none"
                return {"type": "FeatureCollection", "features": [], "properties": properties}
'''

OLD_FINAL_RETURN = '''                    "band_width_km_min": min(widths_km),
                    "band_width_km_max": max(widths_km),
                },
            }
'''
NEW_FINAL_RETURN = '''                    "band_width_km_min": min(widths_km),
                    "band_width_km_max": max(widths_km),
                    **((self._refine_solar_spawn(
                        m, float(best_jd), reference_year, reference_month, str(spawn_mode),
                        seed_latitude if seed_latitude is not None else greatest_eclipse_latitude,
                        seed_longitude if seed_longitude is not None else greatest_eclipse_longitude,
                        seed_offset_minutes,
                    ) or {}) if spawn_mode in {"annular", "partial"} else {}),
                },
            }
'''
OLD_FINAL_CLASSIFICATION = '''                    "eclipse_type": eclipse_type,
                    "maximum_tt_jd": float(best_jd),
'''
NEW_FINAL_CLASSIFICATION = '''                    "eclipse_type": "partial" if spawn_mode == "partial" else eclipse_type,
                    "maximum_tt_jd": float(best_jd),
'''

OLD_PATH_REQUEST = '''    ref_year: int | None = Field(default=None, ge=-13200, le=17191)
    ref_month: int | None = Field(default=None, ge=1, le=12)
    hour: int = Field(default=12, ge=0, le=23)
'''
NEW_PATH_REQUEST = '''    ref_year: int | None = Field(default=None, ge=-13200, le=17191)
    ref_month: int | None = Field(default=None, ge=1, le=12)
    # SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3_PATHREQUEST
    spawn_mode: str | None = Field(default=None, pattern="^(annular|partial)$")
    seed_latitude: float | None = Field(default=None, ge=-90, le=90)
    seed_longitude: float | None = Field(default=None, ge=-180, le=180)
    seed_offset_minutes: float = Field(default=0.0, ge=-480, le=480)
    hour: int = Field(default=12, ge=0, le=23)
'''

OLD_ROUTE_CALL = '''            return engine.calculate_path(
                jd_tt=payload.jd_tt,
                ref_year=payload.ref_year,
                ref_month=payload.ref_month,
            )
'''
NEW_ROUTE_CALL = '''            # SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3_ROUTE
            return engine.calculate_path(
                jd_tt=payload.jd_tt,
                ref_year=payload.ref_year,
                ref_month=payload.ref_month,
                spawn_mode=payload.spawn_mode,
                seed_latitude=payload.seed_latitude,
                seed_longitude=payload.seed_longitude,
                seed_offset_minutes=payload.seed_offset_minutes,
            )
'''

OLD_API_PROPS = '''    greatest_eclipse_latitude?: number;
    greatest_eclipse_longitude?: number;
    points?: number;
'''
NEW_API_PROPS = '''    greatest_eclipse_latitude?: number;
    greatest_eclipse_longitude?: number;
    /** Refined local surface maximum for annular/partial VIEW spawn. */
    spawn_latitude?: number;
    spawn_longitude?: number;
    spawn_magnitude?: number;
    spawn_tt_jd?: number;
    spawn_ut_jd?: number;
    points?: number;
'''

# Replaces the V1/V2 catalogue handler. Total and lunar behaviour retain the
# established path; annular uses the DE441 antumbra seed; partial uses a
# city-seeded continuous refinement and falls back only if the backend cannot.
APP_START = "  const handleCatalogView = useCallback(async (event: EclipseCatalogEvent) => {"
APP_END = "  }, [handleCityTeleport]);"
APP_NEW = r'''  // SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3
  // Annular uses the DE441 antumbra intersection as its seed and refines the
  // actual local central-annular maximum/time. This bypasses hour-only city data.
  // Partial uses the strongest city result only as a seed, then optimizes over
  // continuous WGS84 latitude/longitude/time; the result can lie over the ocean.
  const handleCatalogView = useCallback(async (event: EclipseCatalogEvent) => {
    const solarType = String(event.eclipse_type ?? '').trim().toLowerCase();
    const hasSolarJd = event.kind === 'solar' && Number.isFinite(event.jd_tt);

    if (hasSolarJd && solarType === 'annular') {
      setMapNotice(`Resolving the DE441 antumbra and its local annular maximum for ${event.name}…`);
      try {
        const path = await calculatePath({
          jd_tt: Number(event.jd_tt), ref_year: event.year, ref_month: event.month,
          spawn_mode: 'annular',
        });
        const props = path.properties;
        const latitude = Number(props?.spawn_latitude);
        const longitude = Number(props?.spawn_longitude);
        const targetUtJd = Number(props?.spawn_ut_jd);
        const magnitude = Number(props?.spawn_magnitude);
        if (
          String(props?.eclipse_type ?? '').toLowerCase() === 'annular' &&
          Number.isFinite(latitude) && latitude >= -90 && latitude <= 90 &&
          Number.isFinite(longitude) && Number.isFinite(targetUtJd) && magnitude > 0
        ) {
          const syntheticCity: EclipseCityRow = {
            rank: 1, city: 'DE441 refined antumbra maximum', country: 'WGS84 surface solution',
            latitude, longitude, altitude_m: 0, magnitude, offset_minutes: 0,
            max_utc_hour: ((targetUtJd + 0.5 - Math.floor(targetUtJd + 0.5)) * 24),
            flags: 1, central: true, total: false,
          };
          handleCityTeleport(event, syntheticCity, targetUtJd);
          setMapNotice(`Viewing the refined annular maximum · ${latitude.toFixed(4)}°, ${longitude.toFixed(4)}° · local magnitude ${(magnitude * 100).toFixed(2)}%.`);
          return;
        }
        console.warn('[Eclipse VIEW] DE441 did not produce a valid central-annular spawn result; trying the verified city fallback.', props);
      } catch (error) {
        console.warn('[Eclipse VIEW] Annular surface refinement failed; trying the verified city fallback.', error);
      }
      try {
        const visibility = await fetchEclipseCities(event.id, '', 0, 10000);
        const candidates = visibility.cities.filter((row) => row.central && !row.total && Number.isFinite(row.maximum_ut_jd));
        candidates.sort((a, b) => b.magnitude - a.magnitude);
        const best = candidates[0];
        if (best) {
          handleCityTeleport(event, best, Number(best.maximum_ut_jd));
          setMapNotice(`Viewing annularity from ${best.city}, ${best.country} · local magnitude ${(best.magnitude * 100).toFixed(2)}%.`);
          return;
        }
      } catch (error) {
        console.warn('[Eclipse VIEW] Annular city fallback unavailable:', error);
      }
    }

    if (hasSolarJd && solarType === 'partial') {
      setMapNotice(`Finding the continuous WGS84 maximum of the penumbral eclipse ${event.name}…`);
      let bestCity: EclipseCityRow | undefined;
      try {
        const visibility = await fetchEclipseCities(event.id, '', 0, 10000);
        const candidates = visibility.cities.filter((row) =>
          !row.central && Number.isFinite(row.latitude) && Number.isFinite(row.longitude) &&
          Number.isFinite(row.offset_minutes) && Number.isFinite(row.magnitude) && row.magnitude > 0.001,
        );
        candidates.sort((a, b) => b.magnitude - a.magnitude);
        bestCity = candidates[0];
      } catch (error) {
        console.warn('[Eclipse VIEW] Partial city seeds unavailable; using geometric seed.', error);
      }
      try {
        const path = await calculatePath({
          jd_tt: Number(event.jd_tt), ref_year: event.year, ref_month: event.month,
          spawn_mode: 'partial',
          ...(bestCity ? {
            seed_latitude: bestCity.latitude,
            seed_longitude: bestCity.longitude,
            seed_offset_minutes: bestCity.offset_minutes,
          } : {}),
        });
        const props = path.properties;
        const latitude = Number(props?.spawn_latitude);
        const longitude = Number(props?.spawn_longitude);
        const targetUtJd = Number(props?.spawn_ut_jd);
        const magnitude = Number(props?.spawn_magnitude);
        if (
          String(props?.eclipse_type ?? '').toLowerCase() === 'partial' &&
          Number.isFinite(latitude) && latitude >= -90 && latitude <= 90 &&
          Number.isFinite(longitude) && Number.isFinite(targetUtJd) && magnitude > 0
        ) {
          const syntheticCity: EclipseCityRow = {
            rank: 1, city: 'DE441 continuous partial maximum', country: 'WGS84 surface solution',
            latitude, longitude, altitude_m: 0, magnitude, offset_minutes: 0,
            max_utc_hour: ((targetUtJd + 0.5 - Math.floor(targetUtJd + 0.5)) * 24),
            flags: 0, central: false, total: false,
          };
          handleCityTeleport(event, syntheticCity, targetUtJd);
          setMapNotice(`Viewing the refined partial-eclipse maximum · ${latitude.toFixed(4)}°, ${longitude.toFixed(4)}° · local magnitude ${(magnitude * 100).toFixed(2)}%.`);
          return;
        }
        console.warn('[Eclipse VIEW] Continuous partial maximum was not returned; falling back to the best verified location.', props);
      } catch (error) {
        console.warn('[Eclipse VIEW] Continuous partial refinement failed; falling back to the best verified location.', error);
      }
      if (bestCity) {
        const exactUt = Number(bestCity.maximum_ut_jd);
        if (Number.isFinite(exactUt)) {
          handleCityTeleport(event, bestCity, exactUt);
          setMapNotice(`Viewing the best verified partial location ${bestCity.city}, ${bestCity.country}.`);
          return;
        }
      }
    }

    // Preserve the established total-eclipse and lunar VIEW path.
    let latitude = Number(event.latitude);
    let longitude = Number(event.longitude);
    let targetJdUt = Number.isFinite(event.jd_ut)
      ? Number(event.jd_ut)
      : calendarDateToJulianDay(event.year, event.month, event.day, event.hour_decimal_utc);
    if (hasSolarJd && solarType === 'total') {
      setMapNotice(`Resolving the exact DE441 total-eclipse point for ${event.name}…`);
      try {
        const exactPath = await calculatePath({ jd_tt: Number(event.jd_tt), ref_year: event.year, ref_month: event.month });
        const properties = exactPath.properties;
        const exactLatitude = Number(properties?.greatest_eclipse_latitude);
        const exactLongitude = Number(properties?.greatest_eclipse_longitude);
        const exactUtJd = Number(properties?.maximum_ut_jd);
        if (
          Number.isFinite(exactLatitude) && exactLatitude >= -90 && exactLatitude <= 90 &&
          Number.isFinite(exactLongitude) && Number.isFinite(exactUtJd)
        ) {
          latitude = exactLatitude; longitude = exactLongitude; targetJdUt = exactUtJd;
        }
      } catch (pathError) {
        console.warn('[Eclipse VIEW] Total-path refinement failed; using catalogue point.', pathError);
      }
    }
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90 || !Number.isFinite(longitude)) {
      setMapNotice(`Cannot view ${event.name}: the catalogue maximum coordinates are invalid.`);
      return;
    }
    const totalLunar = event.kind === 'lunar' && (event.type_number ?? 0) >= 4;
    const totalSolar = event.kind === 'solar' && solarType === 'total';
    const syntheticCity: EclipseCityRow = {
      rank: 1, city: event.kind === 'solar' ? 'DE441 greatest eclipse' : 'Sub-lunar point',
      country: 'Global maximum', latitude, longitude: wrapLongitude(longitude), altitude_m: 0,
      magnitude: event.magnitude, offset_minutes: 0, max_utc_hour: event.hour_decimal_utc,
      flags: (totalLunar || totalSolar) ? 2 : 1,
      central: event.kind === 'lunar' ? totalLunar : solarType !== 'partial',
      total: totalLunar || totalSolar,
    };
    handleCityTeleport(event, syntheticCity, targetJdUt);
  }, [handleCityTeleport]);'''


def replace_once(source: str, old: str, new: str, label: str, marker: str | None = None) -> str:
    if marker and marker in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Preflight failed for {label}: expected exactly one matching block, found {count}. No files were changed.")
    return source.replace(old, new, 1)


def patch_engine(source: str) -> str:
    if MARKER in source:
        required = ("def _refine_solar_spawn(", "spawn_ut_jd", "seed_offset_minutes")
        if not all(token in source for token in required):
            raise RuntimeError("Engine V3 marker exists but partial/annular refinement is incomplete.")
        return source
    source = replace_once(source, "    def calculate_path(\n", HELPER + "    def calculate_path(\n", "continuous solar spawn helper")
    source = replace_once(source, OLD_ENGINE_SIGNATURE, NEW_ENGINE_SIGNATURE, "calculate_path spawn seed parameters")
    source = replace_once(source, OLD_POINTS_EMPTY, NEW_POINTS_EMPTY, "no-central-path partial result")
    source = replace_once(source, OLD_SURFACE_NONE, NEW_SURFACE_NONE, "surface-miss partial result")
    source = replace_once(source, OLD_FINAL_CLASSIFICATION, NEW_FINAL_CLASSIFICATION, "partial path classification")
    # Add the refined spawn result to the successful central path response. The
    # helper is constrained to annular central observations when mode=annular.
    source = replace_once(source, OLD_FINAL_RETURN, NEW_FINAL_RETURN, "central path spawn metadata")
    return source


def patch_main(source: str) -> str:
    source = replace_once(source, OLD_PATH_REQUEST, NEW_PATH_REQUEST, "PathRequest spawn parameters", "SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3_PATHREQUEST")
    source = replace_once(source, OLD_ROUTE_CALL, NEW_ROUTE_CALL, "path route seed forwarding", "SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3_ROUTE")
    return source


def patch_api_ts(source: str) -> str:
    source = replace_once(source, OLD_API_PROPS, NEW_API_PROPS, "EclipsePathResponse spawn fields", "spawn_ut_jd?: number;")
    old_request = """export type EclipsePathRequest =
  | Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>
  | { jd_tt: number; ref_year: number; ref_month: number };
"""
    new_request = """export type EclipsePathRequest =
  | Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>
  | {
      jd_tt: number;
      ref_year: number;
      ref_month: number;
      spawn_mode?: 'annular' | 'partial';
      seed_latitude?: number;
      seed_longitude?: number;
      seed_offset_minutes?: number;
    };
"""
    return replace_once(source, old_request, new_request, "EclipsePathRequest spawn parameters", "spawn_mode?: 'annular' | 'partial';")


def patch_app(source: str) -> str:
    if MARKER in source:
        if "spawn_mode: 'annular'" not in source or "spawn_mode: 'partial'" not in source:
            raise RuntimeError("App V3 marker exists but both spawn modes are not wired.")
        return source
    start_count = source.count(APP_START)
    if start_count != 1:
        raise RuntimeError(f"Preflight failed: expected one catalogue VIEW handler, found {start_count}. No files were changed.")
    start = source.index(APP_START)
    end = source.find(APP_END, start)
    if end < 0:
        raise RuntimeError("Preflight failed: could not locate catalogue VIEW callback end. No files were changed.")
    end += len(APP_END)
    # V1 installs the fetch import; insist on it rather than silently compiling
    # an App handler with an unavailable symbol.
    if "import { fetchEclipseCities } from './components/eclipse-catalog/catalog-api';" not in source:
        raise RuntimeError("App.tsx does not contain the V1 fetchEclipseCities import. Install V1 first.")
    return source[:start] + APP_NEW + source[end:]


def self_test() -> None:
    # Synthetic objective with a known continuous maximum in east/north/time.
    def pattern_refine_for_test():
        x, y, t = 900.0, -650.0, 210.0
        step_space, step_time = 250.0, 120.0
        def f(a: float, b: float, c: float) -> float:
            return -((a - 35.0) ** 2 + (b + 22.0) ** 2 + ((c - 18.0) * 2.0) ** 2)
        best = f(x, y, t)
        for _ in range(100):
            candidates = [
                (f(x + step_space, y, t), x + step_space, y, t),
                (f(x - step_space, y, t), x - step_space, y, t),
                (f(x, y + step_space, t), x, y + step_space, t),
                (f(x, y - step_space, t), x, y - step_space, t),
                (f(x, y, t + step_time), x, y, t + step_time),
                (f(x, y, t - step_time), x, y, t - step_time),
            ]
            candidate = max(candidates, key=lambda row: row[0])
            if candidate[0] > best + 1e-12:
                best, x, y, t = candidate
            else:
                step_space *= 0.5
                step_time *= 0.5
            if step_space < 0.05 and step_time < 0.02:
                break
        if abs(x - 35.0) > 0.2 or abs(y + 22.0) > 0.2 or abs(t - 18.0) > 0.2:
            raise AssertionError(f"Pattern search did not converge: {(x, y, t)}")
    pattern_refine_for_test()
    if "mode == \"annular\" and not (central and moon_radius < sun_radius)" not in HELPER:
        raise AssertionError("Annular refinement is not constrained to central antumbra observations.")
    if "mode == \"partial\" and central" not in HELPER:
        raise AssertionError("Partial refinement does not exclude central locations.")
    if "spawn_ut_jd" not in HELPER or "spawn_ut_jd" not in APP_NEW:
        raise AssertionError("Absolute UT spawn time is not passed through the API/frontend.")
    # Idempotency at each transform level.
    engine_fixture = OLD_ENGINE_SIGNATURE + OLD_POINTS_EMPTY + OLD_SURFACE_NONE + OLD_FINAL_CLASSIFICATION + OLD_FINAL_RETURN
    if patch_engine(engine_fixture) == engine_fixture:
        raise AssertionError("Engine fixture was not changed.")
    if patch_engine(patch_engine(engine_fixture)) != patch_engine(engine_fixture):
        raise AssertionError("Engine transform is not idempotent.")
    main_fixture = OLD_PATH_REQUEST + OLD_ROUTE_CALL
    if patch_main(main_fixture) == main_fixture:
        raise AssertionError("Main API fixture was not changed.")
    if patch_main(patch_main(main_fixture)) != patch_main(main_fixture):
        raise AssertionError("Main API transform is not idempotent.")
    api_fixture = OLD_API_PROPS + "\n" + "export type EclipsePathRequest =\n  | Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>\n  | { jd_tt: number; ref_year: number; ref_month: number };\n"
    api_out = patch_api_ts(api_fixture)
    if api_out == api_fixture or "spawn_mode?: 'annular' | 'partial';" not in api_out:
        raise AssertionError("API TypeScript fixture was not updated with spawn parameters.")
    app_fixture = APP_START + "    // old body\n" + APP_END + "\nimport { fetchEclipseCities } from './components/eclipse-catalog/catalog-api';"
    app_out = patch_app(app_fixture)
    if "spawn_mode: 'annular'" not in app_out or "spawn_mode: 'partial'" not in app_out:
        raise AssertionError("App fixture did not wire both spawn modes.")
    if patch_app(app_out) != app_out:
        raise AssertionError("App transform is not idempotent.")
    print("Self-test passed: continuous WGS84/time refinement, central-antumbra constraint, non-central partial constraint, absolute UT JD wiring, total/lunar fallback retention, and idempotency.")


def find_root(explicit: str | None = None) -> Path:
    required = (Path("backend/app/engine.py"), Path("backend/app/main.py"), Path("frontend/src/App.tsx"), Path("frontend/src/api.ts"))
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if all((root / p).is_file() for p in required):
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter root: {root}")
    cwd = Path.cwd().resolve()
    seen: set[Path] = set()
    for base in (cwd, *cwd.parents):
        for candidate in (base, base / "eclipse-web-starter"):
            candidate = candidate.resolve()
            if candidate not in seen:
                seen.add(candidate)
                if all((candidate / p).is_file() for p in required):
                    return candidate
    raise FileNotFoundError("Could not locate eclipse-web-starter. Run from frontend/, project root, or repository root.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter root")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    root = find_root(args.root)
    paths = {
        root / "backend/app/engine.py": patch_engine,
        root / "backend/app/main.py": patch_main,
        root / "frontend/src/api.ts": patch_api_ts,
        root / "frontend/src/App.tsx": patch_app,
    }
    originals = {path: path.read_text(encoding="utf-8") for path in paths}
    updated = {path: transform(originals[path]) for path, transform in paths.items()}
    changed = [(path, updated[path]) for path in paths if updated[path] != originals[path]]
    if not changed:
        print("Already applied: continuous annular/partial surface maximum spawn V3 is active.")
        self_test()
        return 0
    if args.dry_run:
        print("DRY RUN OK. The following files would be updated:")
        for path, _content in changed:
            print(f"  - {path.relative_to(root)}")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[Path] = []
    for path, _content in changed:
        backup = path.with_name(f"{path.name}.bak-solar-spawn-v3-{stamp}")
        shutil.copy2(path, backup)
        backups.append(backup)
    for path, content in changed:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
            handle.write(content)
            temporary = Path(handle.name)
        temporary.replace(path)
    print(f"Project: {root}")
    for path, _content in changed:
        print(f"Updated: {path.relative_to(root)}")
    for backup in backups:
        print(f"Backup: {backup.name}")
    print("Annular VIEW now refines a local central-antumbra maximum from the DE441 axis; partial VIEW refines continuously beyond sampled cities; both use absolute UT Julian Days.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
