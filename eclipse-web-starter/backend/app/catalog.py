from __future__ import annotations

import csv
import math
import os
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Iterable


MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
SOLAR_TYPES = {"total", "partial", "annular", "hybrid"}
LUNAR_TYPES = {"penumbral_partial", "penumbral_total", "umbral_partial", "umbral_total", "umbral_central"}


def _float_at(parts: list[str], index: int, default: float = 0.0) -> float:
    try:
        value = float(parts[index].replace("D", "E").replace("d", "e"))
        return value if math.isfinite(value) else default
    except (IndexError, ValueError):
        return default


def _int_at(parts: list[str], index: int, default: int = 0) -> int:
    try:
        return int(float(parts[index]))
    except (IndexError, ValueError):
        return default


def parse_catalog_date(value: str) -> tuple[int, int, int] | None:
    """Parse the upstream `YYYY-Mon-DD` date token, including negative years."""
    token = value.strip()
    negative = token.startswith("-")
    if negative:
        token = token[1:]
    fields = token.split("-")
    if len(fields) != 3:
        return None
    try:
        year = int(fields[0]) * (-1 if negative else 1)
        month_token = fields[1].lower()[:3]
        month = int(fields[1]) if fields[1].isdigit() else MONTHS.get(month_token, 0)
        day = int(fields[2])
    except ValueError:
        return None
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return year, month, day


def delta_t_solar_seconds(year: int, month: int) -> float:
    """The solar catalogue's Delta-T conversion used by OrbitalManager.cpp."""
    if year < 1:
        t = (year - 1820.0) / 100.0
        return -20.0 + 32.0 * t * t
    if year < 2150:
        y = float(year) + (float(month) - 0.5) / 12.0
        t = (y - 2000.0) / 100.0
        return 69.0 + 3.0 * t * t
    t = (year - 1820.0) / 100.0
    return -20.0 + 32.0 * t * t


def delta_t_lunar_seconds(year_fraction: float) -> float:
    """The lunar catalogue's Espenak-Meeus branches from OrbitalManager.cpp."""
    if year_fraction < -500.0:
        u = (year_fraction - 1820.0) / 100.0
        return -20.0 + 32.0 * u * u
    if year_fraction < 500.0:
        u = year_fraction / 100.0
        return (
            10583.6 - 1014.41 * u + 33.78311 * u**2 - 5.952053 * u**3
            - 0.1798452 * u**4 + 0.022174192 * u**5 + 0.0090316521 * u**6
        )
    if year_fraction < 1600.0:
        u = (year_fraction - 1000.0) / 100.0
        return (
            1574.2 - 556.01 * u + 71.23472 * u**2 + 0.319781 * u**3
            - 0.8503463 * u**4 - 0.005050998 * u**5 + 0.0083572073 * u**6
        )
    u = (year_fraction - 1820.0) / 100.0
    return -20.0 + 32.0 * u * u




def delta_t_details_seconds(year: int, month: int) -> float:
    """The Delta-T fallback curve used by EclipseBrowserWidget details screens."""
    y = float(year) + (float(month) - 0.5) / 12.0
    if y < -500.0:
        u = (y - 1820.0) / 100.0
        return -20.0 + 32.0 * u * u
    if y < 500.0:
        u = y / 100.0
        return (
            10583.6 - 1014.41 * u + 33.78311 * u**2 - 5.952053 * u**3
            - 0.1798452 * u**4 + 0.022174192 * u**5 + 0.0090316521 * u**6
        )
    if y < 1600.0:
        u = (y - 1000.0) / 100.0
        return (
            1574.2 - 556.01 * u + 71.23472 * u**2 + 0.319781 * u**3
            - 0.8503463 * u**4 - 0.005050998 * u**5 + 0.0083572073 * u**6
        )
    if y < 2050.0:
        t = y - 2000.0
        return 62.92 + 0.32217 * t + 0.005589 * t * t
    u = (y - 1820.0) / 100.0
    return -20.0 + 32.0 * u * u


def _catalog_delta_t_seconds(
    *,
    timescale: Any | None,
    jd_tt: float,
    year: int,
    fallback_seconds: float,
) -> tuple[float, str]:
    """Return IERS TT-UT1 for modern dates, otherwise the historical fallback.

    The rest of the backend uses Skyfield/IERS for 1900-2100. The catalogue
    must use the same time scale so that its TT-to-UT conversion and displayed
    Delta-T agree with local calculations and live telemetry.
    """
    if timescale is not None and 1900 <= int(year) <= 2100:
        skyfield_time = timescale.tt_jd(float(jd_tt))
        value = float(skyfield_time.delta_t)
        if not math.isfinite(value):
            raise ValueError(
                f"Skyfield returned a non-finite IERS Delta-T for year {year}: {value!r}"
            )
        return value, "IERS finals2000A.all (TT-UT1)"

    return float(fallback_seconds), "Espenak-Meeus fallback"


def calendar_to_jd(year: int, month: int, day: int, hour: float) -> float:
    y, m = year, month
    if m <= 2:
        y -= 1
        m += 12
    # Match the legacy Server.py split: Julian through 1582, Gregorian from 1583.
    gregorian = year > 1582
    correction = 0
    if gregorian:
        a = math.floor(y / 100.0)
        correction = 2 - a + math.floor(a / 4.0)
    return math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + day + correction - 1524.5 + hour / 24.0


def julian_to_calendar(jd: float, reference_year: int | None = None) -> tuple[int, int, int, float]:  # JULIAN_TO_CALENDAR_OPTIONAL_REFERENCE_YEAR_V1
    """Meeus JD conversion with the 40,000-year negative-JD shift in the source."""
    needs_shift = (jd + 0.5) < 0.0
    working_jd = jd + 14610000.0 if needs_shift else jd
    zf = math.floor(working_jd + 0.5)
    fraction = (working_jd + 0.5) - zf
    z = int(zf)
    a = z
    # Use the same year-based calendar split as Server.py / engine.py.
    # If omitted, infer the calendar from the JD cutover; explicit callers retain their reference-year rule.
    if not needs_shift and (reference_year > 1582 if reference_year is not None else z >= 2_299_161):
        alpha = math.floor((z - 1867216.25) / 36524.25)
        a = z + 1 + alpha - math.floor(alpha / 4.0)
    b = a + 1524
    c = math.floor((b - 122.1) / 365.25)
    d = math.floor(365.25 * c)
    e = math.floor((b - d) / 30.6001)
    day = b - d - math.floor(30.6001 * e)
    month = e - 1 if e < 14 else e - 13
    year = c - 4716 if month > 2 else c - 4715
    if needs_shift:
        year -= 40000
    return int(year), int(month), int(day), fraction * 24.0


def _time_parts(hour: float) -> tuple[int, int, int]:
    wrapped = hour % 24.0
    h = int(math.floor(wrapped))
    minute_float = (wrapped - h) * 60.0
    minute = int(math.floor(minute_float))
    second = int(math.floor((minute_float - minute) * 60.0))
    return h, minute, second


def _time_iso(year: int, month: int, day: int, hour: float) -> str:
    h, minute, second = _time_parts(hour)
    return f"{year:+06d}-{month:02d}-{day:02d}T{h:02d}:{minute:02d}:{second:02d}Z" if year <= 0 else f"{year:04d}-{month:02d}-{day:02d}T{h:02d}:{minute:02d}:{second:02d}Z"


def _date_label(year: int, month: int, day: int) -> str:
    prefix = f"{day:02d}.{month:02d}."
    return f"{prefix}{abs(year)} BC" if year < 0 else f"{prefix}{year:04d}"


def _year_name(year: int) -> str:
    return f"{abs(year)} BC" if year < 0 else str(year)


def _poly(coefficients: list[float], t: float) -> float:
    return coefficients[0] + t * (coefficients[1] + t * (coefficients[2] + t * coefficients[3]))


def _compute_gamma_factor(x: list[float], y: list[float]) -> float:
    n2 = x[1] * x[1] + y[1] * y[1]
    if n2 <= 0.0:
        return y[0]
    tm = -(x[0] * x[1] + y[0] * y[1]) / n2
    xm = _poly(x, tm)
    ym = _poly(y, tm)
    distance = math.hypot(xm, ym)
    return distance if ym >= 0.0 else -distance


def _solar_geometry(parts: list[str]) -> dict[str, Any]:
    x = [_float_at(parts, 11 + i) for i in range(4)]
    y = [_float_at(parts, 15 + i) for i in range(4)]
    d = [_float_at(parts, 23 + i) for i in range(4)]
    mu = [_float_at(parts, 27 + i) for i in range(4)]
    l1 = [_float_at(parts, 31 + i) for i in range(4)]
    l2 = [_float_at(parts, 35 + i) for i in range(4)]
    tanf1 = [_float_at(parts, 39 + i) for i in range(4)]
    tanf2 = [_float_at(parts, 43 + i) for i in range(4)]

    gamma = math.hypot(x[0], y[0])
    surface_l1 = l1[0]
    surface_l2 = l2[0]
    if gamma > (0.9972 + abs(surface_l2)):
        eclipse_type = "partial"
        obscuration = max(0.0, (surface_l1 - (gamma - 0.9972)) / (surface_l1 + surface_l2)) if surface_l1 + surface_l2 else 0.0
    elif surface_l2 < 0.0:
        eclipse_type = "total"
        obscuration = 1.0
    else:
        radius_at_surface = surface_l2 - math.sqrt(max(0.0, 1.0 - gamma * gamma)) * tanf2[0]
        if radius_at_surface < 0.0:
            eclipse_type = "hybrid"
            obscuration = 1.0
        else:
            eclipse_type = "annular"
            obscuration = (surface_l1 - surface_l2) / (surface_l1 + surface_l2) if surface_l1 + surface_l2 else 0.0

    xx, yy, dd, mm = x[0], y[0], d[0], mu[0]
    rho2 = xx * xx + yy * yy
    z1 = math.sqrt(1.0 - rho2) if rho2 <= 1.0 else 0.0
    if rho2 > 1.0:
        norm = math.sqrt(rho2)
        xx /= norm
        yy /= norm
    latitude_rad = math.asin(max(-1.0, min(1.0, yy * math.cos(dd) + z1 * math.sin(dd))))
    hour_angle = math.atan2(xx, z1 * math.cos(dd) - yy * math.sin(dd))
    longitude_rad = hour_angle - mm
    while longitude_rad > math.pi:
        longitude_rad -= 2.0 * math.pi
    while longitude_rad < -math.pi:
        longitude_rad += 2.0 * math.pi

    return {
        "x": x, "y": y, "d": d, "mu": mu, "l1": l1, "l2": l2,
        "tanf1": tanf1, "tanf2": tanf2,
        "gamma": gamma,
        "gamma_factor": _compute_gamma_factor(x, y),
        "eclipse_type": eclipse_type,
        "obscuration": max(0.0, min(1.0, obscuration)),
        "latitude": math.degrees(latitude_rad),
        "longitude": math.degrees(longitude_rad),
    }


def parse_solar_line(
    line: str, line_number: int, timescale: Any | None = None
) -> dict[str, Any] | None:
    if len(line) < 100:
        return None
    parts = line.split()
    # OrbitalManager.cpp accesses Besselian coefficients through Parts[46].
    if len(parts) < 47:
        return None
    parsed_date = parse_catalog_date(parts[0])
    if parsed_date is None:
        return None
    source_year, source_month, _source_day = parsed_date
    raw_jd_tt = _float_at(parts, 10, float("nan"))
    if not math.isfinite(raw_jd_tt):
        return None

    fallback_delta_t = delta_t_solar_seconds(source_year, source_month)
    delta_t, delta_t_source = _catalog_delta_t_seconds(
        timescale=timescale,
        jd_tt=raw_jd_tt,
        year=source_year,
        fallback_seconds=fallback_delta_t,
    )
    jd_ut = raw_jd_tt - delta_t / 86400.0
    year, month, day, hour_utc = julian_to_calendar(jd_ut, source_year)
    if not (-13000 <= year <= 17000):
        return None

    geometry = _solar_geometry(parts)
    saros = _int_at(parts, 6)
    hh, mm, ss = _time_parts(hour_utc)
    eclipse_type = geometry["eclipse_type"]
    type_labels = {"total": "Total", "partial": "Partial", "annular": "Annular", "hybrid": "Hybrid"}
    year_name = _year_name(year)
    name = f"{type_labels[eclipse_type]} Solar Eclipse {year_name}"

    return {
        "id": f"solar-{line_number}",
        "kind": "solar",
        "source_line": line_number,
        "year": year,
        "month": month,
        "day": day,
        "hour_utc": hh,
        "minute_utc": mm,
        "second_utc": ss,
        "hour_decimal_utc": hour_utc,
        "date_label": _date_label(year, month, day),
        "utc_label": f"{hh:02d}:{mm:02d}:{ss:02d} UTC",
        "time_utc": _time_iso(year, month, day, hour_utc),
        "name": name,
        "eclipse_type": eclipse_type,
        "type_label": type_labels[eclipse_type],
        "coverage": geometry["obscuration"],
        "magnitude": geometry["obscuration"],
        "saros": saros,
        "gamma": geometry["gamma"],
        "latitude": geometry["latitude"],
        "longitude": geometry["longitude"],
        "delta_t_seconds": delta_t,
        "delta_t_details_seconds": delta_t,
        "delta_t_source": delta_t_source,
        "gamma_factor": geometry["gamma_factor"],
        "jd_tt": raw_jd_tt,
        # Exact Universal Time Julian Date; the frontend must use this
        # instead of rebuilding an ancient Julian-calendar date with JS Date.
        "jd_ut": jd_ut,
        "_besselian": {
            key: geometry[key]
            for key in ("x", "y", "d", "mu", "l1", "l2", "tanf1", "tanf2")
        },
    }


def parse_lunar_line(
    line: str, line_number: int, timescale: Any | None = None
) -> dict[str, Any] | None:
    if len(line) < 80:
        return None
    parts = line.split()
    if len(parts) < 22:
        return None
    parsed_date = parse_catalog_date(parts[0])
    if parsed_date is None:
        return None
    raw_year, raw_month, raw_day = parsed_date
    tt_hours = _parse_hms(parts[1])
    jd_tt = calendar_to_jd(raw_year, raw_month, raw_day, tt_hours)
    year_fraction = float(raw_year) + (float(raw_month) - 0.5) / 12.0
    fallback_delta_t = delta_t_lunar_seconds(year_fraction)
    delta_t, delta_t_source = _catalog_delta_t_seconds(
        timescale=timescale,
        jd_tt=jd_tt,
        year=raw_year,
        fallback_seconds=fallback_delta_t,
    )
    delta_t_hours = delta_t / 3600.0
    jd_ut = jd_tt - delta_t / 86400.0
    year, month, day, hour_utc = julian_to_calendar(jd_ut, raw_year)
    if not (-13000 <= year <= 17000):
        return None

    type_number = _int_at(parts, 3)
    type_labels = {
        1: "Penumbral Partial", 2: "Penumbral Total", 3: "Umbral Partial",
        4: "Umbral Total", 5: "Umbral Central",
    }
    if type_number not in type_labels:
        return None
    pmag = _float_at(parts, 5)
    umag = _float_at(parts, 6)
    magnitude = pmag if type_number <= 2 else umag
    raw_longitude_west = _float_at(parts, 19)
    earth_rotation_speed = 360.985647 / 24.0
    adjusted_longitude_west = (raw_longitude_west - delta_t_hours * earth_rotation_speed) % 360.0
    longitude_east = -adjusted_longitude_west
    while longitude_east > 180.0:
        longitude_east -= 360.0
    while longitude_east < -180.0:
        longitude_east += 360.0
    latitude = _float_at(parts, 20)
    hh, mm, ss = _time_parts(hour_utc)

    return {
        "id": f"lunar-{line_number}",
        "kind": "lunar",
        "source_line": line_number,
        "year": year,
        "month": month,
        "day": day,
        "hour_utc": hh,
        "minute_utc": mm,
        "second_utc": ss,
        "hour_decimal_utc": hour_utc,
        "date_label": _date_label(year, month, day),
        "utc_label": f"{hh:02d}:{mm:02d}:{ss:02d} UTC",
        "time_utc": _time_iso(year, month, day, hour_utc),
        "name": f"Lunar Eclipse { _year_name(year) }",
        "eclipse_type": type_labels[type_number],
        "type_label": type_labels[type_number],
        "type_number": type_number,
        "magnitude": magnitude,
        "magnitude_label": "Pmag" if type_number <= 2 else "Umag",
        "pmag": pmag,
        "umag": umag,
        "saros": _int_at(parts, 8),
        "gamma": _float_at(parts, 4),
        "latitude": latitude,
        "longitude": longitude_east,
        "delta_t_seconds": delta_t,
        "delta_t_details_seconds": delta_t,
        "delta_t_source": delta_t_source,
        "jd_tt": jd_tt,
        "jd_ut": jd_ut,
        "raw_longitude_west": raw_longitude_west,
        "adjusted_longitude_west": adjusted_longitude_west,
        "dur_p4p1": _placeholder_float(parts[10]),
        "dur_u4u1": _placeholder_float(parts[11]),
        "dur_u3u2": _placeholder_float(parts[12]),
        # U3-U2 is the total lunar phase duration, in minutes, in the source catalogue.
        "totality_duration_minutes": _placeholder_float(parts[12]),
        "p1": _placeholder_float(parts[13]),
        "u1": _placeholder_float(parts[14]),
        "u2": _placeholder_float(parts[15]),
        "u3": _placeholder_float(parts[16]),
        "u4": _placeholder_float(parts[17]),
        "p4": _placeholder_float(parts[18]),
        "lunation": _int_at(parts, 7),
        "inex": _int_at(parts, 9),
        "elt": _float_at(parts, 21),
    }


def _parse_hms(value: str) -> float:
    fields = value.split(":")
    if len(fields) != 3:
        return 0.0
    try:
        h, m, s = (float(part) for part in fields)
    except ValueError:
        return 0.0
    return h + m / 60.0 + s / 3600.0


def _placeholder_float(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def _format_solar_details(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": event["name"],
        "kind": "solar",
        "eclipse_type": event["type_label"],
        "date": event["date_label"],
        "time_utc": event["utc_label"],
        "delta_t_source": event["delta_t_source"],
        "stats": [
            {"label": "DATE", "value": event["date_label"], "accent": "blue"},
            {"label": "MAX COVERAGE", "value": f"{event['coverage'] * 100.0:.1f}%", "accent": event["eclipse_type"]},
            {"label": "SAROS CYCLE", "value": str(event["saros"]), "accent": "purple"},
            {"label": "GAMMA FACTOR", "value": f"{event['gamma_factor']:+.4f}", "accent": "gold"},
            {"label": "MAX LATITUDE", "value": f"{event['latitude']:.3f}°", "accent": "green"},
            {"label": "MAX LONGITUDE", "value": f"{event['longitude']:.3f}°", "accent": "green"},
            {"label": "DELTA T", "value": f"{event['delta_t_seconds']:.2f} s", "accent": "cyan"},
        ],
        "cities_available": False,
        "cities_note": "The original desktop widget obtains the city visibility table through its legacy UDP city service. The current FastAPI adapter does not expose that service yet, so no city rows are fabricated.",
    }


# LUNAR_TOTALITY_DURATION_V1
def _format_lunar_details(event: dict[str, Any]) -> dict[str, Any]:
    # LUNAR_TOTALITY_DURATION_V1: the source catalogue defines U3-U2 in minutes.
    mag = event["pmag"] if event["type_number"] <= 2 else event["umag"]
    mag_label = "Pmag" if event["type_number"] <= 2 else "Umag"
    stats = [
        {"label": "DATE", "value": event["date_label"], "accent": "blue"},
        {"label": "ECLIPSE TYPE", "value": event["type_label"], "accent": "red"},
        {"label": "MAGNITUDE", "value": f"{mag_label} {mag:.4f}", "accent": "cyan"},
        {"label": "SAROS CYCLE", "value": str(event["saros"]), "accent": "purple"},
        {"label": "MAX LATITUDE (GE)", "value": f"{event['latitude']:.3f}°", "accent": "green"},
        {"label": "MAX LONGITUDE (GE)", "value": f"{event['longitude']:.3f}°", "accent": "green"},
        {"label": "DELTA T", "value": f"{event['delta_t_seconds']:.2f} s", "accent": "cyan"},
    ]
    totality_minutes = event.get("totality_duration_minutes", event.get("dur_u3u2"))
    if event["type_number"] in (4, 5) and totality_minutes is not None:
        stats.insert(3, {
            "label": "TOTALITY DURATION (U2-U3)",
            "value": f"{float(totality_minutes):.1f} min",
            "accent": "red",
        })
    return {
        "title": event["name"],
        "kind": "lunar",
        "eclipse_type": event["type_label"],
        "date": event["date_label"],
        "time_utc": event["utc_label"],
        "delta_t_source": event["delta_t_source"],
        "stats": stats,
        "visibility_note": "A lunar eclipse is visible from the night hemisphere of Earth, wherever the Moon is above the horizon.",
        "cities_available": False,
        "cities_note": "The original desktop widget obtains the city visibility table through its legacy UDP city service. The current FastAPI adapter does not expose that service yet, so no city rows are fabricated.",
    }


@dataclass(frozen=True)
class CatalogPaths:
    solar: Path
    lunar: Path
    countries: Path


class EclipseCatalog:
    """Lazy reader for the original pinned Unreal catalogue text files."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.timescale: Any | None = None
        self.paths = CatalogPaths(
            solar=directory / "Eclipse_de_soare.txt",
            lunar=directory / "Eclipse_de_luna.txt",
            countries=directory / "CountryPoints.csv",
        )

    def set_timescale(self, timescale: Any) -> None:
        "Attach the engine IERS-backed timescale and invalidate parsed rows."
        if not callable(getattr(timescale, "tt_jd", None)):
            raise TypeError("The catalogue requires a Skyfield Timescale with tt_jd().")
        self.timescale = timescale
        self.__dict__.pop("solar_events", None)
        self.__dict__.pop("lunar_events", None)

    @cached_property
    def solar_events(self) -> list[dict[str, Any]]:
        return self._load_file(self.paths.solar, parse_solar_line, self.timescale)

    @cached_property
    def lunar_events(self) -> list[dict[str, Any]]:
        return self._load_file(self.paths.lunar, parse_lunar_line, self.timescale)

    @staticmethod
    def _load_file(path: Path, parser, timescale: Any | None = None) -> list[dict[str, Any]]:
        if not path.is_file():
            return []
        events: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            for line_number, line in enumerate(stream, start=1):
                event = parser(line, line_number, timescale=timescale)
                if event is not None:
                    events.append(event)
        return events

    @cached_property
    def country_points(self) -> dict[str, list[dict[str, Any]]]:
        points: dict[str, list[dict[str, Any]]] = {}
        if not self.paths.countries.is_file():
            return points
        with self.paths.countries.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            for row in reader:
                try:
                    latitude = float(row.get("Latitude", ""))
                    longitude = float(row.get("Longitude", ""))
                    elevation = float(row.get("Elevation_m") or 0.0)
                except (TypeError, ValueError):
                    continue
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    continue
                country = (row.get("Country") or "").strip()
                if not country:
                    continue
                points.setdefault(country, []).append({
                    "city": (row.get("City") or "").strip(),
                    "latitude": latitude,
                    "longitude": longitude,
                    "elevation_m": elevation,
                })
        return points

    def status(self, kind: str) -> tuple[bool, str | None]:
        path = self.paths.solar if kind == "solar" else self.paths.lunar
        if path.is_file():
            return True, None
        return False, (
            f"Original {kind} eclipse catalogue not found: {path}. "
            "From the project root, run: bash scripts/fetch-upstream-catalogs.sh"
        )

    def list_events(
        self,
        *,
        kind: str,
        min_year: int,
        max_year: int,
        sort: str,
        types: set[str],
        saros: int | None,
        offset: int,
        limit: int,
        location: str,
        latitude: float | None,
        longitude: float | None,
        elevation_m: float,
        country: str | None,
    ) -> dict[str, Any]:
        available, message = self.status(kind)
        if not available:
            return {
                "kind": kind, "catalog_available": False, "message": message,
                "total": 0, "offset": offset, "limit": limit, "has_more": False, "events": [],
            }

        all_events = self.solar_events if kind == "solar" else self.lunar_events
        filtered: list[dict[str, Any]] = []
        for event in all_events:
            if event["year"] < min_year or event["year"] > max_year:
                continue
            if saros is not None and event["saros"] != saros:
                continue
            type_key = event["eclipse_type"] if kind == "solar" else _lunar_filter_key(event["type_number"])
            # In the original widget, local visibility filters are applied to the
            # eclipse as seen from the observer, not to its global catalogue type.
            # Lunar and all-location solar lists use the source type directly.
            if not (kind == "solar" and location != "all") and type_key not in types:
                continue

            display_event = event
            if kind == "solar" and location != "all":
                if location == "drone":
                    if latitude is None or longitude is None:
                        continue
                    visibility = compute_local_solar_visibility(
                        event["_besselian"], latitude, longitude, elevation_m, event["delta_t_seconds"]
                    )
                elif location == "country":
                    country_values = self.country_points.get(country or "", [])
                    if not country_values:
                        continue
                    visibility = compute_country_solar_visibility(
                        event["_besselian"], country_values, event["delta_t_seconds"]
                    )
                else:
                    visibility = None
                if visibility is None or not visibility["visible"]:
                    continue
                original_type = event["eclipse_type"]
                central = visibility["central"]
                annular_local = visibility["annular"]
                keep = False
                if original_type == "total" and central and not annular_local and "total" in types:
                    keep = True
                if not keep and not central and "partial" in types:
                    keep = True
                if original_type == "annular" and central and annular_local and "annular" in types:
                    keep = True
                if original_type == "hybrid" and central and "hybrid" in types:
                    keep = True
                if not keep:
                    continue
                display_event = dict(event)
                display_event["coverage"] = visibility["magnitude"]
                display_event["magnitude"] = visibility["magnitude"]
                if original_type == "hybrid" and central:
                    local_type = "hybrid"
                elif central:
                    local_type = "annular" if annular_local else "total"
                else:
                    local_type = "partial"
                display_event["local_type"] = local_type
                display_event["eclipse_type"] = local_type
                display_event["type_label"] = local_type.title()
                display_event.pop("_besselian", None)
            else:
                display_event = dict(event)
                display_event.pop("_besselian", None)
            filtered.append(display_event)

        reverse = sort == "date_desc"
        if kind == "lunar" and sort == "magnitude_desc":
            # RefreshLunarList in the source sorts by Umag for all five lunar classes,
            # even though the row itself displays Pmag for penumbral eclipses.
            filtered.sort(key=lambda item: (item.get("umag", item["magnitude"]), item["year"], item["month"], item["day"]), reverse=True)
        elif kind == "solar" and sort == "coverage_desc":
            filtered.sort(key=lambda item: (item["coverage"], item["year"], item["month"], item["day"]), reverse=True)
        else:
            filtered.sort(key=lambda item: (item["year"], item["month"], item["day"], item["hour_decimal_utc"]), reverse=reverse)

        total = len(filtered)
        page = filtered[offset:offset + limit]
        return {
            "kind": kind,
            "catalog_available": True,
            "message": None,
            "total": total,
            "offset": offset,
            "limit": limit,
            "has_more": offset + len(page) < total,
            "events": page,
            "year_bounds": {"min": -13000, "max": 17000},
        }

    def get_event_source(self, event_id: str) -> dict[str, Any] | None:
        """Return the unformatted source event, including its original JD(TT)."""
        if event_id.startswith("solar-"):
            available, _ = self.status("solar")
            if not available:
                return None
            events = self.solar_events
        elif event_id.startswith("lunar-"):
            available, _ = self.status("lunar")
            if not available:
                return None
            events = self.lunar_events
        else:
            return None
        try:
            line_number = int(event_id.rsplit("-", 1)[1])
        except ValueError:
            return None
        return next((event for event in events if event["source_line"] == line_number), None)

    def get_event(self, event_id: str) -> dict[str, Any] | None:
        if event_id.startswith("solar-"):
            available, _ = self.status("solar")
            if not available:
                return None
            kind, events = "solar", self.solar_events
        elif event_id.startswith("lunar-"):
            available, _ = self.status("lunar")
            if not available:
                return None
            kind, events = "lunar", self.lunar_events
        else:
            return None
        try:
            line_number = int(event_id.rsplit("-", 1)[1])
        except ValueError:
            return None
        for event in events:
            if event["source_line"] == line_number:
                if kind == "solar":
                    return _format_solar_details(event)
                return _format_lunar_details(event)
        return None

    def get_countries(self) -> list[str]:
        return sorted(self.country_points.keys())


def _lunar_filter_key(type_number: int) -> str:
    return {
        1: "penumbral_partial", 2: "penumbral_total", 3: "umbral_partial",
        4: "umbral_total", 5: "umbral_central",
    }.get(type_number, "unknown")


def compute_local_solar_visibility(
    elements: dict[str, list[float]],
    latitude_deg: float,
    longitude_east_deg: float,
    height_m: float,
    delta_t_seconds: float,
) -> dict[str, Any]:
    """Port of EclipseBrowserWidget.cpp's Besselian local-visibility routine."""
    a_earth_km = 6378.137
    b_earth_km = 6356.7523142
    e2 = 1.0 - (b_earth_km * b_earth_km) / (a_earth_km * a_earth_km)
    omega = 7.292115146706979e-5
    delta_t_rad = delta_t_seconds * omega
    delta_k_moon = (1737.93 - 1737.4) / a_earth_km
    lat_rad = math.radians(latitude_deg)
    lon_rad = math.radians(longitude_east_deg)
    sin_lat, cos_lat = math.sin(lat_rad), math.cos(lat_rad)
    c_geo = 1.0 / math.sqrt(1.0 - e2 * sin_lat * sin_lat)
    s_geo = c_geo * (1.0 - e2)
    height_units = height_m / (1000.0 * a_earth_km)
    rho_cos_phi = (c_geo + height_units) * cos_lat
    rho_sin_phi = (s_geo + height_units) * sin_lat

    def evaluate(t: float) -> tuple[float, float, float, bool]:
        x = _poly(elements["x"], t)
        y = _poly(elements["y"], t)
        d = _poly(elements["d"], t)
        mu = _poly(elements["mu"], t)
        l1 = _poly(elements["l1"], t)
        l2 = _poly(elements["l2"], t)
        tf1 = _poly(elements["tanf1"], t)
        tf2 = _poly(elements["tanf2"], t)
        h = (mu - delta_t_rad) + lon_rad
        h = (h + math.pi) % (2.0 * math.pi) - math.pi
        sin_h, cos_h = math.sin(h), math.cos(h)
        sin_d, cos_d = math.sin(d), math.cos(d)
        xi = rho_cos_phi * sin_h
        eta = rho_sin_phi * cos_d - rho_cos_phi * cos_h * sin_d
        zeta = rho_sin_phi * sin_d + rho_cos_phi * cos_h * cos_d
        sun_up = zeta > -0.015
        u_value = x - xi
        v_value = y - eta
        m_value = math.sqrt(u_value * u_value + v_value * v_value)
        l1_value = (l1 - zeta * tf1) + delta_k_moon
        l2_value = (l2 - zeta * tf2) - delta_k_moon
        return m_value, l1_value, l2_value, sun_up

    coarse_steps = 61
    half_range_hours = 5.0
    best_t = 0.0
    coarse_min_m = float("inf")
    any_eclipse = False
    for i in range(coarse_steps):
        t = -half_range_hours + (2.0 * half_range_hours) * i / (coarse_steps - 1)
        m_value, l1_value, _l2_value, sun_up = evaluate(t)
        if not sun_up or m_value >= l1_value:
            continue
        any_eclipse = True
        if m_value < coarse_min_m:
            coarse_min_m = m_value
            best_t = t
    if not any_eclipse:
        return {"visible": False, "magnitude": 0.0, "central": False, "annular": False, "best_t_hours": 0.0}

    coarse_step_hours = (2.0 * half_range_hours) / (coarse_steps - 1)
    fine_steps = 241
    final_m = final_l1 = final_l2 = 0.0
    final_t = best_t
    fine_min_m = float("inf")
    for i in range(fine_steps):
        t = best_t - coarse_step_hours + (2.0 * coarse_step_hours) * i / (fine_steps - 1)
        m_value, l1_value, l2_value, sun_up = evaluate(t)
        if not sun_up:
            continue
        if m_value < fine_min_m:
            fine_min_m = m_value
            final_m, final_l1, final_l2, final_t = m_value, l1_value, l2_value, t

    denominator = final_l1 + final_l2
    magnitude = (final_l1 - final_m) / denominator if denominator > 0.0 and final_m < final_l1 else 0.0
    central = final_m < abs(final_l2)
    annular = central and final_l2 >= 0.0
    return {
        "visible": magnitude > 0.0,
        "magnitude": max(0.0, magnitude),
        "central": central,
        "annular": annular,
        "best_t_hours": final_t,
    }


def compute_country_solar_visibility(
    elements: dict[str, list[float]],
    points: list[dict[str, Any]],
    delta_t_seconds: float,
) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    for point in points:
        visibility = compute_local_solar_visibility(
            elements,
            point["latitude"],
            point["longitude"],
            point["elevation_m"],
            delta_t_seconds,
        )
        if visibility["visible"] and (best is None or visibility["magnitude"] > best["magnitude"]):
            best = visibility
    return best


def get_catalog_directory() -> Path:
    configured = os.getenv("ECLIPSE_CATALOG_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    return (Path(__file__).resolve().parents[1] / "original" / "Content" / "Encoder").resolve()

