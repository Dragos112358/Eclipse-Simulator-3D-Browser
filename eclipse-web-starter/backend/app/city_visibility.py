from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from threading import RLock
from typing import Any
import math


class CityVisibilityUnavailable(RuntimeError):
    """Raised when the original city-visibility dataset or solver is unavailable."""


# ANCIENT_LOCAL_MAXIMUM_ABSOLUTE_UT_JD_V2
# Convert absolute Julian Days using the catalogue's proleptic Julian calendar
# before 1582-10-15 and Gregorian calendar afterwards. Negative JDs use the
# same exact +14,610,000-day / -40,000-year normalization as catalog.py.
def _jd_calendar_parts(jd: float) -> tuple[int, int, int, float]:
    needs_shift = jd + 0.5 < 0.0
    working_jd = jd + 14_610_000.0 if needs_shift else jd
    z = math.floor(working_jd + 0.5)
    fraction = (working_jd + 0.5) - z
    a = z
    if not needs_shift and z >= 2_299_161:
        alpha = math.floor((z - 1_867_216.25) / 36_524.25)
        a = z + 1 + alpha - math.floor(alpha / 4.0)
    b = a + 1524
    c = math.floor((b - 122.1) / 365.25)
    d = math.floor(365.25 * c)
    e = math.floor((b - d) / 30.6001)
    day = b - d - math.floor(30.6001 * e)
    month = e - 1 if e < 14 else e - 13
    year = c - 4716 if month > 2 else c - 4715
    if needs_shift:
        year -= 40_000
    return int(year), int(month), int(day), float(fraction)


def _tt_jd_to_ut_jd(module: Any, tt_jd: float) -> float:
    """Convert a precise local maximum from TT to absolute UT JD.

    Delta-T is evaluated against the actual epoch being converted, not the
    catalogue event's possibly different calendar month/day. Iterate because
    Delta-T's input calendar date is the resulting UT date. This is especially
    important for very ancient dates where Delta-T spans multiple civil days.
    """
    value = float(tt_jd)
    if not math.isfinite(value):
        raise ValueError("Local maximum TT Julian Day must be finite.")
    uses_custom = getattr(module, "uses_custom_deltat", None)
    delta_t = getattr(module, "delta_t_seconds", None)
    if not callable(uses_custom) or not callable(delta_t):
        raise RuntimeError("The original Server.py Delta-T functions are unavailable.")

    year, _month, _day, _fraction = _jd_calendar_parts(value)
    if not uses_custom(year):
        timescale = getattr(module, "ts", None)
        if timescale is None:
            raise RuntimeError("Skyfield timescale is unavailable for modern UT conversion.")
        instant = timescale.tt_jd(value)
        return float(instant.ut1)

    # Fixed-point iteration: TT = UT + Delta-T(UT). The model is smooth, so
    # convergence is rapid even when Delta-T is several days at ancient epochs.
    ut_guess = value
    for _ in range(12):
        year, month, _day, _fraction = _jd_calendar_parts(ut_guess)
        delta_seconds = float(delta_t(year, month))
        if not math.isfinite(delta_seconds):
            raise ValueError("Delta-T returned a non-finite value.")
        next_ut = value - delta_seconds / 86_400.0
        if abs(next_ut - ut_guess) <= 1e-12:
            return next_ut
        ut_guess = next_ut
    # 12 iterations is substantially more than needed for the smooth Delta-T
    # polynomials; fail loudly rather than silently selecting the wrong UTC day.
    year_a, month_a, _day_a, _frac_a = _jd_calendar_parts(ut_guess)
    year_b, month_b, _day_b, _frac_b = _jd_calendar_parts(
        value - float(delta_t(year_a, month_a)) / 86_400.0
    )
    if (year_a, month_a) != (year_b, month_b):
        raise RuntimeError("TT-to-UT Delta-T conversion did not converge across a calendar boundary.")
    return value - float(delta_t(year_a, month_a)) / 86_400.0


class CityVisibilityService:
    """HTTP adapter around the original Server.py city solvers.

    The original desktop application sends a Julian TT value to Server.py over
    UDP port 5002.  The web edition calls the exact same ``solve_cities_*``
    functions from the safely loaded Server.py namespace and returns the
    corresponding CountryPoints.csv row for each returned city index.
    """

    def __init__(self, calculation_lock: RLock | None = None, cache_size: int = 24) -> None:
        self._lock = calculation_lock or RLock()
        self._cache_size = max(1, cache_size)
        self._module: Any | None = None
        self._available = False
        self._message = "CountryPoints.csv has not been loaded."
        self._points_path: Path | None = None
        self._point_count = 0
        self._country_count = 0
        self._cache: OrderedDict[tuple[str, float], list[dict[str, Any]]] = OrderedDict()

    def initialize(self, module: Any | None, csv_path: Path) -> None:
        """Load CountryPoints.csv through the original Server.py parser."""
        with self._lock:
            self._module = module
            self._points_path = csv_path.resolve()
            self._cache.clear()
            self._available = False
            self._point_count = 0
            self._country_count = 0

            if module is None:
                self._message = "The original astronomy engine is not initialized."
                return
            if not self._points_path.is_file():
                self._message = f"CountryPoints.csv was not found: {self._points_path}"
                return

            loader = getattr(module, "init_cities_cache", None)
            if not callable(loader):
                self._message = "The loaded Server.py does not expose init_cities_cache()."
                return

            try:
                # Passing an absolute file path makes the original loader resolve
                # the same CSV regardless of the current working directory.
                loader(str(self._points_path))
                database = getattr(module, "cities_db", None) or []
                ecef = getattr(module, "cities_ecef", None)
                up = getattr(module, "cities_up", None)
                if not database or ecef is None or up is None or len(database) != len(ecef) or len(database) != len(up):
                    self._message = "CountryPoints.csv was read, but the original Server.py cache is empty or incomplete."
                    return
                self._point_count = len(database)
                self._country_count = len({str(row.get("country", "")) for row in database if row.get("country")})
                self._available = True
                self._message = ""
            except Exception as exc:  # Keep the rest of the astronomy API usable.
                self._message = f"Could not initialize the original city cache: {exc}"

    @property
    def available(self) -> bool:
        return self._available

    @property
    def message(self) -> str:
        return self._message

    @property
    def point_count(self) -> int:
        return self._point_count

    @property
    def country_count(self) -> int:
        return self._country_count

    @property
    def source_path(self) -> str | None:
        return str(self._points_path) if self._points_path else None

    def _compute(self, kind: str, jd_tt: float) -> list[dict[str, Any]]:
        # The original Server.py namespace shares Skyfield objects and NumPy
        # caches with the main calculation engine. Serialize solver access and
        # cache mutations with the engine's existing re-entrant lock.
        with self._lock:
            if not self._available or self._module is None:
                raise CityVisibilityUnavailable(self._message or "City visibility is not available.")

            cache_key = (kind, round(float(jd_tt), 9))
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._cache.move_to_end(cache_key)
                return cached

            solver_name = "solve_cities_for_eclipse" if kind == "solar" else "solve_cities_for_lunar_eclipse"
            solver = getattr(self._module, solver_name, None)
            if not callable(solver):
                raise CityVisibilityUnavailable(f"The original Server.py function {solver_name}() is unavailable.")

            raw_hits = solver(float(jd_tt)) or []
            database = self._module.cities_db
            rows: list[dict[str, Any]] = []
            for hit in raw_hits:
                try:
                    city_index = int(hit["city_idx"])
                    if city_index < 0 or city_index >= len(database):
                        continue
                    source = database[city_index]
                    magnitude = float(hit.get("mag", 0.0))
                    solver_utc_hour = float(hit.get("utc_hour", 0.0)) % 24.0
                    offset_minutes = float(hit.get("offset_min", 0.0))
                    flags = int(hit.get("flags", 0))
                    if not all(math.isfinite(value) for value in (magnitude, solver_utc_hour, offset_minutes)):
                        continue

                    # The city solver's offset is measured from the event centre
                    # on the TT axis. Preserve that as an absolute local maximum
                    # TT JD, then convert it to a full UT JD here. Do not combine
                    # an hour-only UTC value with the event's independently
                    # converted date in the browser: at ancient epochs that can
                    # select the neighbouring day.
                    local_maximum_tt_jd = float(jd_tt) + offset_minutes / 1440.0
                    if (
                        callable(getattr(self._module, "uses_custom_deltat", None)) and
                        callable(getattr(self._module, "delta_t_seconds", None))
                    ):
                        local_maximum_ut_jd = _tt_jd_to_ut_jd(self._module, local_maximum_tt_jd)
                        shifted_ut = local_maximum_ut_jd + 0.5
                        local_utc_hour = (shifted_ut - math.floor(shifted_ut)) * 24.0
                    else:
                        # Minimal test doubles may only expose the city solver.
                        # The pinned production Server.py always exposes Delta-T.
                        local_maximum_ut_jd = None
                        local_utc_hour = solver_utc_hour
                    rows.append({
                        "rank": len(rows) + 1,
                        "city": str(source.get("name", "")),
                        "country": str(source.get("country", "")),
                        "latitude": float(source["lat"]),
                        "longitude": float(source["lon"]),
                        "altitude_m": float(source.get("alt", 0.0)),
                        "magnitude": magnitude,
                        "offset_minutes": offset_minutes,
                        "maximum_tt_jd": local_maximum_tt_jd,
                        "maximum_ut_jd": local_maximum_ut_jd,
                        "max_utc_hour": local_utc_hour,
                        "flags": flags,
                        "central": flags >= 1,
                        "total": flags == 2,
                    })
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue

            self._cache[cache_key] = rows
            self._cache.move_to_end(cache_key)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
            return rows

    def summary(self, *, kind: str, jd_tt: float) -> dict[str, Any]:
        rows = self._compute(kind, jd_tt)
        return {
            "available": True,
            "total": len(rows),
            "countries_count": len({row["country"] for row in rows if row["country"]}),
            "dataset_points": self._point_count,
            "dataset_countries": self._country_count,
            "source": "CountryPoints.csv + original Server.py solve_cities_for_eclipse/solve_cities_for_lunar_eclipse",
        }

    def list_cities(
        self,
        *,
        event_id: str,
        kind: str,
        jd_tt: float,
        search: str = "",
        offset: int = 0,
        limit: int = 250,
    ) -> dict[str, Any]:
        rows = self._compute(kind, jd_tt)
        needle = search.strip().casefold()
        if needle:
            filtered = [row for row in rows if needle in row["city"].casefold() or needle in row["country"].casefold()]
        else:
            filtered = rows
        page = filtered[offset:offset + limit]
        return {
            "event_id": event_id,
            "kind": kind,
            "available": True,
            "total": len(rows),
            "filtered_total": len(filtered),
            "countries_count": len({row["country"] for row in rows if row["country"]}),
            "offset": offset,
            "limit": limit,
            "has_more": offset + len(page) < len(filtered),
            "search": search,
            "cities": [dict(row, rank=offset + index + 1) for index, row in enumerate(page)],
            "dataset_points": self._point_count,
            "dataset_countries": self._country_count,
            "source": "CountryPoints.csv + original Server.py city-visibility solver",
        }


city_visibility = CityVisibilityService()
