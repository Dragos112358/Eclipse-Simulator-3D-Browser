from __future__ import annotations

import math
from typing import Any

from skyfield.api import Star, wgs84
from skyfield.framelib import itrs

AU_KM = 149_597_870.7
EARTH_EQUATORIAL_RADIUS_KM = 6_378.137
SATURN_RING_OUTER_RADIUS_KM = 136_780.0
# CELESTIAL_SMOOTH_INTERPOLATION_V4
# Seven equally spaced ECEF samples cover +/- 3 hours around the requested instant.
# A 1-hour grid widens the usable prediction window for high simulation rates.
# Piecewise quintic Hermite interpolation gives continuous position, velocity and acceleration.
# DYNAMIC_CELESTIAL_INTERPOLATION_WINDOW_V12
# The seven-point quintic Hermite window expands with simulation speed.
POSITION_SAMPLE_STEP_SECONDS = 3_600.0
MAX_POSITION_SAMPLE_STEP_SECONDS = 360_000.0
POSITION_SAMPLE_OFFSETS_MULTIPLIERS = (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0)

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
    sample_step_seconds: float = POSITION_SAMPLE_STEP_SECONDS,
    ephemeris_name: str = "de441.bsp",
) -> dict[str, Any]:
    """Return apparent celestial data and seven global ECEF interpolation points.

    The sample cadence is selected by the frontend clock rate. Normal playback
    retains the original one-hour spacing; accelerated playback expands the
    seven-point window to keep the current JulianDate inside the interpolator.
    """
    sample_step = min(
        MAX_POSITION_SAMPLE_STEP_SECONDS,
        max(POSITION_SAMPLE_STEP_SECONDS, float(sample_step_seconds)),
    )
    sample_offsets_seconds = tuple(multiplier * sample_step for multiplier in POSITION_SAMPLE_OFFSETS_MULTIPLIERS)
    t = module.build_tt_time(year, month, day, hour, minute, second)
    sample_times = [
        module.ts.tt_jd(float(t.tt) + offset / 86400.0)
        for offset in sample_offsets_seconds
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

        apparent = apparent_samples[3]
        altitude, azimuth, distance = apparent.altaz(pressure_mbar=0.0)
        distance_km = float(distance.km)
        angular_diameter_deg = math.degrees(
            2.0 * math.asin(min(1.0, radius_km / distance_km))
        )
        right_ascension, declination, _ = apparent.radec(epoch="date")

        # Adjacent +/- 1 hour samples supply centred telemetry derivatives.
        previous_apparent = apparent_samples[2]
        next_apparent = apparent_samples[4]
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

    pole_previous = observe_saturn_pole(sample_times[2], observer_samples[2])
    pole_current = observe_saturn_pole(sample_times[3], observer_samples[3])
    pole_next = observe_saturn_pole(sample_times[4], observer_samples[4])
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
        "position_sample_offsets_seconds": list(sample_offsets_seconds),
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
