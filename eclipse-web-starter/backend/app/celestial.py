from __future__ import annotations

import math
from typing import Any

from skyfield.api import Star, wgs84

AU_KM = 149_597_870.7
EARTH_EQUATORIAL_RADIUS_KM = 6_378.137
SATURN_RING_OUTER_RADIUS_KM = 136_780.0
RATE_INTERVAL_SECONDS = 60.0

# Physical mean radii in km. DE440 supplies the barycentres for the giant planets;
# their offsets from the planet centres are negligible at observer-to-planet range.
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
    """Return topocentric apparent positions, physical angular sizes and rates.

    Skyfield's apparent() accounts for light-time, aberration and gravitational
    deflection. altaz(pressure_mbar=0) deliberately omits atmospheric refraction.
    Rates are one-second finite differences in simulation time so the browser can
    smoothly interpolate between DE440 samples even when the clock is accelerated.
    """
    t = module.build_tt_time(year, month, day, hour, minute, second)
    t_next = module.ts.tt_jd(float(t.tt) + RATE_INTERVAL_SECONDS / 86400.0)
    t_next2 = module.ts.tt_jd(float(t.tt) - RATE_INTERVAL_SECONDS / 86400.0)
    observer = module.earth + wgs84.latlon(
        float(latitude),
        float(longitude),
        elevation_m=float(elevation_m),
    )
    observer_at_t = observer.at(t)
    observer_at_next = observer.at(t_next)
    observer_at_next2 = observer.at(t_next2)
    observer_height_km = max(0.0, float(elevation_m)) / 1000.0
    horizon_dip_deg = math.degrees(
        math.acos(EARTH_EQUATORIAL_RADIUS_KM / (EARTH_EQUATORIAL_RADIUS_KM + observer_height_km))
    )

    bodies: dict[str, dict[str, Any]] = {}
    for name, ephemeris_key, radius_km in BODIES:
        body = module.planets[ephemeris_key]
        apparent = observer_at_t.observe(body).apparent()
        altitude, azimuth, distance = apparent.altaz(pressure_mbar=0.0)
        distance_km = float(distance.km)
        angular_diameter_deg = math.degrees(
            2.0 * math.asin(min(1.0, radius_km / distance_km))
        )
        right_ascension, declination, _ = apparent.radec(epoch="date")

        # Local apparent rates per simulation second. Azimuth is unwrapped at 0/360.
        future_apparent = observer_at_next.observe(body).apparent()
        # The legacy future2 variable now carries the symmetric t-h sample.\n        future2_apparent = observer_at_next2.observe(body).apparent()
        future_altitude, future_azimuth, future_distance = future_apparent.altaz(pressure_mbar=0.0)
        future_distance_km = float(future_distance.km)
        future2_altitude, future2_azimuth, future2_distance = future2_apparent.altaz(pressure_mbar=0.0)
        future2_distance_km = float(future2_distance.km)
        previous_angular_diameter_deg = math.degrees(
            2.0 * math.asin(min(1.0, radius_km / future2_distance_km))
        )
        future_angular_diameter_deg = math.degrees(
            2.0 * math.asin(min(1.0, radius_km / future_distance_km))
        )
        altitude_deg = float(altitude.degrees)
        azimuth_deg = float(azimuth.degrees)
        # Interpolate the unit sight-line in ENU vector space rather than
        # scalar azimuth: this stays continuous while a body crosses zenith.
        direction_enu = _enu_direction(altitude_deg, azimuth_deg)
        future_direction_enu = _enu_direction(
            float(future_altitude.degrees),
            float(future_azimuth.degrees),
        )
        future2_direction_enu = _enu_direction(
            float(future2_altitude.degrees),
            float(future2_azimuth.degrees),
        )
        bodies[name] = {
            "name": name,
            "position_reference": "planetary_system_barycenter" if "barycenter" in ephemeris_key else "body_center",
            "altitude_deg": altitude_deg,
            "azimuth_deg": azimuth_deg,
            "distance_km": distance_km,
            "distance_au": distance_km / AU_KM,
            "physical_radius_km": radius_km,
            "angular_diameter_deg": angular_diameter_deg,
            "angular_diameter_arcsec": angular_diameter_deg * 3600.0,
            "right_ascension_deg": float(right_ascension.degrees),
            "declination_deg": float(declination.degrees),
            "direction_enu": list(direction_enu),
            "direction_rate_enu_per_s": [
                (future_direction_enu[index] - future2_direction_enu[index]) / (2.0 * RATE_INTERVAL_SECONDS)
                for index in range(3)
            ],
            "direction_acceleration_enu_per_s2": [
                (future_direction_enu[index] - 2.0 * direction_enu[index] + future2_direction_enu[index]) / (RATE_INTERVAL_SECONDS ** 2)
                for index in range(3)
            ],
            "altitude_rate_deg_per_s": (float(future_altitude.degrees) - float(future2_altitude.degrees)) / (2.0 * RATE_INTERVAL_SECONDS),
            "altitude_acceleration_deg_per_s2": (float(future_altitude.degrees) - 2.0 * altitude_deg + float(future2_altitude.degrees)) / (RATE_INTERVAL_SECONDS ** 2),
            "azimuth_rate_deg_per_s": _wrap_degrees_delta(float(future_azimuth.degrees) - float(future2_azimuth.degrees)) / (2.0 * RATE_INTERVAL_SECONDS),
            "distance_rate_km_per_s": (future_distance_km - future2_distance_km) / (2.0 * RATE_INTERVAL_SECONDS),
            "distance_acceleration_km_per_s2": (future_distance_km - 2.0 * distance_km + future2_distance_km) / (RATE_INTERVAL_SECONDS ** 2),
            "angular_diameter_rate_arcsec_per_s": (future_angular_diameter_deg - previous_angular_diameter_deg) * 3600.0 / (2.0 * RATE_INTERVAL_SECONDS),
            # Include the partial disc if any part is above the geometric horizon.
            "above_horizon": bool(altitude_deg + angular_diameter_deg / 2.0 >= -horizon_dip_deg),
        }

    # IAU/NASA J2000 Saturn pole model with small secular corrections.
    # Position angle is derived in the observer's local ENU sky plane.
    centuries = (float(t.tt) - 2_451_545.0) / 36_525.0
    centuries_next = (float(t_next.tt) - 2_451_545.0) / 36_525.0
    centuries_next2 = (float(t_next2.tt) - 2_451_545.0) / 36_525.0

    def observe_saturn_pole(century: float, observer_at: Any) -> tuple[float, float]:
        pole_ra_deg = 40.589 - 0.036 * century
        pole_dec_deg = 83.537 - 0.004 * century
        pole_star = Star(ra_hours=pole_ra_deg / 15.0, dec_degrees=pole_dec_deg)
        apparent_pole = observer_at.observe(pole_star).apparent()
        pole_altitude, pole_azimuth, _ = apparent_pole.altaz(pressure_mbar=0.0)
        return float(pole_altitude.degrees), float(pole_azimuth.degrees)

    pole_altitude_deg, pole_azimuth_deg = observe_saturn_pole(centuries, observer_at_t)
    pole_altitude_next_deg, pole_azimuth_next_deg = observe_saturn_pole(centuries_next, observer_at_next)
    pole_altitude_next2_deg, pole_azimuth_next2_deg = observe_saturn_pole(centuries_next2, observer_at_next2)

    saturn = bodies["Saturn"]
    line_of_sight = _enu_direction(saturn["altitude_deg"], saturn["azimuth_deg"])
    pole_direction = _enu_direction(pole_altitude_deg, pole_azimuth_deg)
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
        "saturn_pole_altitude_deg": pole_altitude_deg,
        "saturn_pole_azimuth_deg": pole_azimuth_deg,
        "saturn_pole_altitude_rate_deg_per_s": (pole_altitude_next_deg - pole_altitude_next2_deg) / (2.0 * RATE_INTERVAL_SECONDS),
        "saturn_pole_azimuth_rate_deg_per_s": _wrap_degrees_delta(pole_azimuth_next_deg - pole_azimuth_next2_deg) / (2.0 * RATE_INTERVAL_SECONDS),
    })

    return {
        "ephemeris": ephemeris_name,
        "rate_interval_seconds": RATE_INTERVAL_SECONDS,
        "simulation_time": {
            "year": year,
            "month": month,
            "day": day,
            "hour": hour,
            "minute": minute,
            "second": second,
        },
        "observer": {
            "latitude": float(latitude),
            "longitude": float(longitude),
            "elevation_m": float(elevation_m),
            "horizon_dip_deg": horizon_dip_deg,
        },
        "bodies": bodies,
    }
