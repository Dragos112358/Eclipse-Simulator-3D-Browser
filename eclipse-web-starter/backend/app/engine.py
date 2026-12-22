from __future__ import annotations

import ast
import hashlib
import threading
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
from skyfield.api import Loader, wgs84


EXPECTED_SERVER_BLOB_SHA = "e8f7cbfc3af7f10dfc4f57bba3780ea606ffc4d4"


class EngineNotReady(RuntimeError):
    pass


class EclipseEngine:
    """Loads the mathematical definitions from the repository's Server.py.

    Server.py has executable top-level code (ephemeris download, UDP bind,
    city-listener thread and an infinite UDP loop). We therefore parse it and
    execute only imports, assignments that define constants, function/class
    definitions, and harmless docstrings. No top-level network or socket code
    is run. This keeps the numerical implementation sourced from the original
    repository while avoiding importing its old UDP service.
    """

    def __init__(self) -> None:
        self.module: ModuleType | None = None
        self._lock = threading.RLock()
        self.ready = False
        self.data_dir: Path | None = None
        self.ephemeris_name = "de441.bsp"

    @staticmethod
    def _safe_original_module(source: str, filename: str) -> ModuleType:
        tree = ast.parse(source, filename=filename)
        safe_nodes: list[ast.stmt] = []
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                safe_nodes.append(node)
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                safe_nodes.append(node)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                # Constants only. Exclude assignments that depend on runtime state,
                # imports with side effects, and the original's feature toggles.
                value = node.value
                try:
                    ast.literal_eval(value)
                except Exception:
                    continue
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]

                def is_safe_target(target: ast.expr) -> bool:
                    if isinstance(target, ast.Name):
                        return True
                    if isinstance(target, (ast.Tuple, ast.List)):
                        return all(is_safe_target(element) for element in target.elts)
                    return False

                if all(is_safe_target(target) for target in targets):
                    safe_nodes.append(node)
        filtered = ast.Module(body=safe_nodes, type_ignores=[])
        ast.fix_missing_locations(filtered)
        module = ModuleType("eclipse_original_math")
        # The original file defines optional lunar-limb functions with these
        # names as default arguments. Their model-loading block is conditional
        # and intentionally omitted, so provide the upstream disabled defaults.
        module.__dict__["_altitude_model"] = None
        module.__dict__["_altitude_meta"] = None
        code = compile(filtered, filename, "exec")
        exec(code, module.__dict__)
        return module

    def initialize(
        self,
        *,
        original_server_py: Path,
        data_dir: Path,
        ephemeris_name: str,
        finals_file: str,
        allow_download: bool = False,
    ) -> None:
        with self._lock:
            if self.ready:
                return
            if not original_server_py.is_file():
                raise FileNotFoundError(
                    f"Original Server.py not found: {original_server_py}. "
                    "Set ECLIPSE_ORIGINAL_SERVER to the repository file."
                )
            data_dir.mkdir(parents=True, exist_ok=True)
            eph_path = data_dir / ephemeris_name
            finals_path = data_dir / finals_file
            missing = [str(p) for p in (eph_path, finals_path) if not p.is_file()]
            if missing and not allow_download:
                raise FileNotFoundError(
                    "Required Skyfield data is missing: " + ", ".join(missing) +
                    ". Stage these files in ECLIPSE_DATA_DIR or set ECLIPSE_ALLOW_DOWNLOAD=1 "
                    "for a one-time download."
                )

            source_bytes = original_server_py.read_bytes()
            git_blob_header = b"blob " + str(len(source_bytes)).encode("ascii") + b"\0"
            source_sha = hashlib.sha1(git_blob_header + source_bytes).hexdigest()
            if source_sha != EXPECTED_SERVER_BLOB_SHA:
                raise ValueError(
                    "Server.py is not the pinned upstream source. "
                    f"Expected Git blob {EXPECTED_SERVER_BLOB_SHA}, got {source_sha}. "
                    "Run scripts/fetch-upstream-server.sh or the PowerShell equivalent."
                )
            source = source_bytes.decode("utf-8")
            module = self._safe_original_module(source, str(original_server_py))

            # Explicit, controlled Skyfield initialization. No implicit download
            # unless the operator opted in through ECLIPSE_ALLOW_DOWNLOAD.
            loader = Loader(str(data_dir), verbose=False)
            if not eph_path.exists() and allow_download:
                loader.download(ephemeris_name)
            if not finals_path.exists() and allow_download:
                loader.download(finals_file)
            ts = loader.timescale(builtin=False)
            planets = loader(ephemeris_name)

            module.ts = ts
            module.planets = planets
            module.earth = planets["earth"]
            module.sun = planets["sun"]
            module.moon = planets["moon"]
            module.geolocator = None  # reverse geocoding is deliberately not automatic
            module.application_path = str(data_dir)
            module.bUseModel = False
            module.bUseSatelites = False

            self.module = module
            self.data_dir = data_dir
            self.ephemeris_name = ephemeris_name
            self.ready = True

    def _get_module(self) -> ModuleType:
        if not self.ready or self.module is None:
            raise EngineNotReady("Astronomy engine is not initialized. Check /health/ready and ephemeris files.")
        return self.module

    @staticmethod
    def _time_iso(module: ModuleType, t: Any, ref_year: int, ref_month: int) -> str:
        # Match Server.py's UTC conversion: use the IERS timescale for 1900-2100
        # and its own Espenak-Meeus Delta-T model outside that interval.
        if module.uses_custom_deltat(ref_year):
            jd_ut = t.tt - module.delta_t_seconds(ref_year, ref_month) / 86400.0
            shifted = jd_ut + 0.5
            z = int(np.floor(shifted))
            # Server.py applies a proleptic Julian calendar through year 1582,
            # then Gregorian from 1583 onward. Keep that same convention here.
            if ref_year <= 1582:
                a = z
            else:
                alpha = int(np.floor((z - 1867216.25) / 36524.25))
                a = z + 1 + alpha - int(np.floor(alpha / 4.0))
            b = a + 1524
            c = int(np.floor((b - 122.1) / 365.25))
            d = int(np.floor(365.25 * c))
            e = int(np.floor((b - d) / 30.6001))
            day = b - d - int(np.floor(30.6001 * e))
            month = e - 1 if e < 14 else e - 13
            year = c - 4716 if month > 2 else c - 4715
            hour, minute, seconds = module.jd_ut_to_hms(jd_ut)
        else:
            u = t.utc
            year, month, day = int(u[0]), int(u[1]), int(u[2])
            hour, minute, seconds = int(u[3]), int(u[4]), float(u[5])

        whole = int(seconds)
        micros = int((seconds - whole) * 1_000_000)
        if micros >= 1_000_000:
            whole += 1
            micros = 0
        sign_year = f"{year:04d}" if year >= 0 else f"-{abs(year):04d}"
        return f"{sign_year}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{whole:02d}.{micros:06d}Z"

    def calculate_local(self, *, year: int, month: int, day: int, hour: int,
                        minute: int, second: float, lat: float, lon: float,
                        elevation_m: float = 0.0, language: str = "English") -> dict[str, Any]:
        m = self._get_module()
        with self._lock:
            t_current = m.build_tt_time(year, month, day, hour, minute, second)
            observer = m.earth + wgs84.latlon(float(lat), float(lon), elevation_m=float(elevation_m))
            # Use the original solver helpers directly so the response is machine-readable.
            # fields alongside the verbatim report generated by Server.py.
            start_jd, end_jd = t_current.tt - 0.5, t_current.tt + 0.5
            best_jd, min_sep = start_jd, float("inf")
            step = 1.0 / 1440.0
            curr = start_jd
            while curr < end_jd:
                sep = m.get_separation_geometric(observer, m.ts.tt_jd(curr))
                if sep < min_sep:
                    min_sep, best_jd = sep, curr
                curr += step
            fine_start, fine_end = best_jd - 2.0 / 1440.0, best_jd + 2.0 / 1440.0
            curr, min_fine = fine_start, float("inf")
            while curr < fine_end:
                sep = m.get_separation_geometric(observer, m.ts.tt_jd(curr))
                if sep < min_fine:
                    min_fine, best_jd = sep, curr
                curr += 1.0 / 86400.0
            t_max = m.ts.tt_jd(best_jd)
            r_s = m.get_radius_degrees(m.sun, observer, t_max)
            r_m = m.get_radius_degrees(m.moon, observer, t_max, "visual")
            magnitude = (r_m + r_s - min_fine) / (2 * r_s)
            ratio = r_m / r_s
            central = min_fine <= abs(r_m - r_s) + 1e-6
            eclipse_visible = min_fine <= r_m + r_s
            eclipse_type = "none"
            if eclipse_visible:
                eclipse_type = "total" if central and ratio >= 1 else "annular" if central else "partial"
            contacts: dict[str, str] = {}
            if eclipse_visible:
                c1 = m.solve_bisection_custom(observer, "external", start_jd, best_jd)
                c4 = m.solve_bisection_custom(observer, "external", best_jd, end_jd)
                if c1 is not None:
                    contacts["C1"] = self._time_iso(m, m.ts.tt_jd(c1), year, month)
                if c4 is not None:
                    contacts["C4"] = self._time_iso(m, m.ts.tt_jd(c4), year, month)
                if central:
                    c2 = m.solve_bisection_custom(observer, "internal", c1 or start_jd, best_jd)
                    c3 = m.solve_bisection_custom(observer, "internal", best_jd, c4 or end_jd)
                    if c2 is not None:
                        contacts["C2"] = self._time_iso(m, m.ts.tt_jd(c2), year, month)
                    if c3 is not None:
                        contacts["C3"] = self._time_iso(m, m.ts.tt_jd(c3), year, month)
            alt, az, _ = observer.at(t_max).observe(m.sun).apparent().altaz(
                pressure_mbar=m.STD_PRESSURE, temperature_C=m.STD_TEMP_C
            )
            position_angle = float(m.calculate_p_angle(observer, t_max)) if eclipse_visible else 0.0
            if eclipse_visible:
                # The original report function is retained for its detailed report
                # formatting and additional local-circumstance calculations.
                report = m.generate_report_table(lat, lon, elevation_m, t_current, language, year, month)
                if central and ratio < 1.0:
                    obscuration = ratio ** 2 * 100.0
                elif central:
                    obscuration = 100.0
                else:
                    obscuration = min(100.0, max(0.0, magnitude * 100.0))
            else:
                report = (
                    "No local solar eclipse is visible at this location on the selected date."
                    if language == "English"
                    else "Nu este vizibilă nicio eclipsă solară locală în această locație la data selectată."
                )
                obscuration = 0.0

            return {
                "input": {"year": year, "month": month, "day": day, "hour": hour,
                          "minute": minute, "second": second, "latitude": lat,
                          "longitude": lon, "elevation_m": elevation_m},
                "eclipse_visible": bool(eclipse_visible),
                "eclipse_type": eclipse_type,
                "maximum_utc": self._time_iso(m, t_max, year, month) if eclipse_visible else None,
                "magnitude": float(magnitude) if eclipse_visible else 0.0,
                "obscuration_percent": float(min(100.0, max(0.0, obscuration))),
                "sun_altitude_deg": float(alt.degrees),
                "sun_azimuth_deg": float(az.degrees),
                "solar_radius_deg": float(r_s) if eclipse_visible else 0.0,
                "lunar_radius_deg": float(r_m) if eclipse_visible else 0.0,
                "separation_deg": float(min_fine) if eclipse_visible else None,
                "position_angle_deg": position_angle,
                "contacts_utc": contacts,
                "report": report,
                "source": "Server/Server.py (original function definitions, isolated from UDP bootstrap)",
            }

    # SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3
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

    def calculate_path(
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
        # CATALOG_DE441_MAXIMUM_POINT_V1
        # The catalogue JD(TT) is the authoritative seed for ancient eclipses.
        # Avoid converting TT -> calendar date -> UT -> TT before finding the path.
        import math
        m = self._get_module()
        with self._lock:
            if jd_tt is not None:
                jd_tt = float(jd_tt)
                if not math.isfinite(jd_tt):
                    raise ValueError("jd_tt must be a finite Julian Date.")
                if ref_year is None or ref_month is None:
                    raise ValueError("ref_year and ref_month are required with jd_tt.")
                reference_year = int(ref_year)
                reference_month = int(ref_month)
                if not (-13200 <= reference_year <= 17191 and 1 <= reference_month <= 12):
                    raise ValueError("Invalid reference year/month for Delta-T conversion.")
                t = m.ts.tt_jd(jd_tt)
            else:
                if year is None or month is None or day is None:
                    raise ValueError("Supply either jd_tt or year/month/day.")
                reference_year = int(year)
                reference_month = int(month)
                t = m.build_tt_time(year, month, day, hour, minute, second)
            m.global_best_jd = None

            # SOLAR_ECLIPSE_13000BC_ANNULAR_WIDE_DE441_SEARCH_V4
            # The -13000 April catalogue seed can differ from the DE441
            # conjunction by more than 12 hours. Widen only this event's search;
            # every other eclipse keeps the original +/- 12-hour window.
            catalogue_seed_jd = float(t.tt)
            search_half_window_days = 0.5
            if (
                spawn_mode == "annular"
                and reference_year == -13000
                and reference_month == 4
            ):
                search_half_window_days = 2.0
            curr = catalogue_seed_jd - search_half_window_days
            end = catalogue_seed_jd + search_half_window_days
            best_jd, min_sep = curr, float("inf")
            while curr <= end:
                trial = m.ts.tt_jd(curr)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()
                ).degrees
                if sep < min_sep:
                    min_sep, best_jd = sep, curr
                curr += 2.0 / 1440.0

            # CATALOG_DE441_MAXIMUM_REFINEMENT_V1
            # Refine the coarse 2-minute minimum so the returned position/time
            # is not quantised to the catalogue/path scan interval.
            def _separation_at(jd_value: float) -> float:
                trial = m.ts.tt_jd(float(jd_value))
                sun_apparent = m.earth.at(trial).observe(m.sun).apparent()
                moon_apparent = m.earth.at(trial).observe(m.moon).apparent()
                return float(sun_apparent.separation_from(moon_apparent).degrees)

            left = max(float(t.tt) - 0.5, float(best_jd) - 2.0 / 1440.0)
            right = min(float(t.tt) + 0.5, float(best_jd) + 2.0 / 1440.0)
            if right > left:
                golden = (math.sqrt(5.0) - 1.0) / 2.0
                x1 = right - golden * (right - left)
                x2 = left + golden * (right - left)
                f1 = _separation_at(x1)
                f2 = _separation_at(x2)
                for _ in range(40):
                    if f1 <= f2:
                        right, x2, f2 = x2, x1, f1
                        x1 = right - golden * (right - left)
                        f1 = _separation_at(x1)
                    else:
                        left, x1, f1 = x1, x2, f2
                        x2 = left + golden * (right - left)
                        f2 = _separation_at(x2)
                best_jd = (left + right) * 0.5
                min_sep = _separation_at(best_jd)

            if min_sep >= 1.5:
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "No central solar eclipse path intersects Earth on this date.",
                                   "eclipse_type": "none", "maximum_tt_jd": float(best_jd)},
                }

            # Find the interval used by the original path solver.
            m.global_best_jd = best_jd
            limit_deg = 1.5
            t_start = t_end = best_jd
            while t_start > best_jd - 0.25:
                trial = m.ts.tt_jd(t_start)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()).degrees
                if sep > limit_deg:
                    break
                t_start -= 0.1 / 1440.0
            while t_end < best_jd + 0.25:
                trial = m.ts.tt_jd(t_end)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()).degrees
                if sep > limit_deg:
                    break
                t_end += 1.0 / 1440.0

            points = m.calculate_path_for_udp(t_start, t_end)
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

            # ECLIPSE_PATH_CLASSIFICATION_SURFACE_GEOMETRY_V2
            # Classify the eclipse from the signed umbra/antumbra cone radius
            # where the shadow axis reaches the WGS84 Earth surface. Do NOT
            # compare geocentric angular radii here: lunar parallax means that
            # a total eclipse at the surface can look only partial from Earth's
            # centre (notably the 2026-08-12 eclipse).
            maximum_time = m.ts.tt_jd(best_jd)
            sun_pos = np.asarray(
                m.earth.at(maximum_time).observe(m.sun).apparent().frame_xyz(m.itrs).km,
                dtype=float,
            )
            moon_pos = np.asarray(
                m.earth.at(maximum_time).observe(m.moon).apparent().frame_xyz(m.itrs).km,
                dtype=float,
            )
            shadow_direction = moon_pos - sun_pos
            sun_moon_distance_km = float(np.linalg.norm(shadow_direction))
            if not math.isfinite(sun_moon_distance_km) or sun_moon_distance_km <= 0.0:
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "Could not determine the Sun–Moon shadow axis.",
                                   "eclipse_type": "unknown", "maximum_tt_jd": float(best_jd)},
                }
            shadow_direction /= sun_moon_distance_km

            # Intersect the ray from the Moon, away from the Sun, with the
            # oblate WGS84 reference ellipsoid (same axes as the upstream path solver).
            earth_a_km, earth_c_km = 6378.137, 6356.752314
            ox, oy, oz = moon_pos
            dx, dy, dz = shadow_direction
            qa = (dx * dx + dy * dy) / (earth_a_km * earth_a_km) + (dz * dz) / (earth_c_km * earth_c_km)
            qb = 2.0 * (
                (ox * dx + oy * dy) / (earth_a_km * earth_a_km)
                + (oz * dz) / (earth_c_km * earth_c_km)
            )
            qc = (ox * ox + oy * oy) / (earth_a_km * earth_a_km) + (oz * oz) / (earth_c_km * earth_c_km) - 1.0
            discriminant = qb * qb - 4.0 * qa * qc
            surface_hit = None
            direct_axis_hit = False
            if discriminant >= 0.0 and qa > 0.0:
                root = math.sqrt(discriminant)
                positive_roots = [value for value in ((-qb - root) / (2.0 * qa), (-qb + root) / (2.0 * qa)) if value > 0.0]
                if positive_roots:
                    surface_hit = moon_pos + min(positive_roots) * shadow_direction
                    direct_axis_hit = True

            # Match the original solver's tiny near-miss projection fallback.
            # This also handles a numerically marginal tangent contact.
            if surface_hit is None and qa > 0.0:
                closest_k = -qb / (2.0 * qa)
                if closest_k > 0.0:
                    closest_point = moon_pos + closest_k * shadow_direction
                    ellipsoid_scale = math.sqrt(
                        (closest_point[0] / earth_a_km) ** 2
                        + (closest_point[1] / earth_a_km) ** 2
                        + (closest_point[2] / earth_c_km) ** 2
                    )
                    if 0.0 < ellipsoid_scale < 1.002:
                        surface_hit = closest_point / ellipsoid_scale

            if surface_hit is None:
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

            # CATALOG_DE441_MAXIMUM_POINT_METADATA_V1
            # Convert the exact DE441 shadow-axis intersection from ITRS/ECEF
            # to geodetic WGS84 coordinates.
            surface_x, surface_y, surface_z = (float(surface_hit[0]), float(surface_hit[1]), float(surface_hit[2]))
            surface_p = math.hypot(surface_x, surface_y)
            greatest_eclipse_longitude = math.degrees(math.atan2(surface_y, surface_x))
            greatest_eclipse_latitude = math.degrees(math.atan2(
                surface_z * earth_a_km * earth_a_km,
                surface_p * earth_c_km * earth_c_km,
            ))

            maximum_time = m.ts.tt_jd(float(best_jd))
            if m.uses_custom_deltat(reference_year):
                maximum_delta_t = float(m.delta_t_seconds(reference_year, reference_month))
                maximum_ut_jd = float(best_jd) - maximum_delta_t / 86400.0
            else:
                maximum_ut_jd = float(maximum_time.ut1)
            maximum_utc = self._time_iso(m, maximum_time, reference_year, reference_month)

            moon_radius_km = float(getattr(m, "RADIUS_MOON_XAVIER", 1736.65))
            sun_radius_km = float(getattr(m, "RADIUS_SUN_KM", 696000.0))
            moon_to_surface_km = float(np.linalg.norm(surface_hit - moon_pos))
            cone_taper = (sun_radius_km - moon_radius_km) / sun_moon_distance_km
            signed_shadow_radius_km = moon_radius_km - moon_to_surface_km * cone_taper

            # Positive cone radius is umbra (totality); negative is antumbra
            # (annularity). The path solver reports absolute widths for drawing.
            eclipse_type = "total" if signed_shadow_radius_km >= 0.0 else "annular"
            # Vincenty direct: offset the central axis by half the local path width.
            # This creates an actual geodetic polygon suitable for Cesium terrain clamping.
            a = 6378137.0
            flattening = 1.0 / 298.257223563
            b = (1.0 - flattening) * a

            def direct(lat_deg: float, lon_deg: float, bearing_deg: float, distance_m: float) -> list[float]:
                alpha1 = math.radians(bearing_deg)
                phi1 = math.radians(lat_deg)
                tan_u1 = (1.0 - flattening) * math.tan(phi1)
                cos_u1 = 1.0 / math.sqrt(1.0 + tan_u1 * tan_u1)
                sin_u1 = tan_u1 * cos_u1
                sigma1 = math.atan2(tan_u1, math.cos(alpha1))
                sin_alpha = cos_u1 * math.sin(alpha1)
                cos_sq_alpha = 1.0 - sin_alpha * sin_alpha
                u_sq = cos_sq_alpha * (a*a - b*b) / (b*b)
                coeff_a = 1.0 + u_sq/16384.0*(4096.0 + u_sq*(-768.0 + u_sq*(320.0 - 175.0*u_sq)))
                coeff_b = u_sq/1024.0*(256.0 + u_sq*(-128.0 + u_sq*(74.0 - 47.0*u_sq)))
                sigma = distance_m / (b * coeff_a)
                for _ in range(100):
                    two_sigma_m = 2.0*sigma1 + sigma
                    sin_sigma, cos_sigma = math.sin(sigma), math.cos(sigma)
                    cos_two_sigma_m = math.cos(two_sigma_m)
                    delta_sigma = coeff_b*sin_sigma*(cos_two_sigma_m + coeff_b/4.0*(
                        cos_sigma*(-1.0 + 2.0*cos_two_sigma_m*cos_two_sigma_m) -
                        coeff_b/6.0*cos_two_sigma_m*(-3.0 + 4.0*sin_sigma*sin_sigma)*(-3.0 + 4.0*cos_two_sigma_m*cos_two_sigma_m)))
                    next_sigma = distance_m/(b*coeff_a) + delta_sigma
                    if abs(next_sigma - sigma) < 1e-12:
                        sigma = next_sigma
                        break
                    sigma = next_sigma
                sin_sigma, cos_sigma = math.sin(sigma), math.cos(sigma)
                two_sigma_m = 2.0*sigma1 + sigma
                tmp = sin_u1*sin_sigma - cos_u1*cos_sigma*math.cos(alpha1)
                phi2 = math.atan2(
                    sin_u1*cos_sigma + cos_u1*sin_sigma*math.cos(alpha1),
                    (1.0-flattening)*math.sqrt(sin_alpha*sin_alpha + tmp*tmp),
                )
                lam = math.atan2(
                    sin_sigma*math.sin(alpha1),
                    cos_u1*cos_sigma - sin_u1*sin_sigma*math.cos(alpha1),
                )
                coeff_c = flattening/16.0*cos_sq_alpha*(4.0 + flattening*(4.0 - 3.0*cos_sq_alpha))
                longitude_delta = lam - (1.0-coeff_c)*flattening*sin_alpha*(
                    sigma + coeff_c*sin_sigma*(math.cos(two_sigma_m) + coeff_c*cos_sigma*(-1.0 + 2.0*math.cos(two_sigma_m)**2)))
                lon2 = (math.degrees(math.radians(lon_deg) + longitude_delta) + 180.0) % 360.0 - 180.0
                return [lon2, math.degrees(phi2)]

            centreline = [[float(point[0]), float(point[1])] for point in points]
            widths_km = [max(0.0, float(point[2])) for point in points]
            left_edge: list[list[float]] = []
            right_edge: list[list[float]] = []
            for index, (longitude, latitude) in enumerate(centreline):
                previous = centreline[max(0, index - 1)]
                following = centreline[min(len(centreline) - 1, index + 1)]
                lat0, lat1 = math.radians(previous[1]), math.radians(following[1])
                delta_lon = math.radians((following[0] - previous[0] + 180.0) % 360.0 - 180.0)
                east = math.cos((lat0 + lat1) / 2.0) * delta_lon
                north = lat1 - lat0
                bearing = math.degrees(math.atan2(east, north))
                half_width_m = min(widths_km[index] * 500.0, 500000.0)
                left_edge.append(direct(latitude, longitude, bearing - 90.0, half_width_m))
                right_edge.append(direct(latitude, longitude, bearing + 90.0, half_width_m))

            ring = left_edge + list(reversed(right_edge))
            ring.append(ring[0])
            features = [
                {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
                 "properties": {"kind": "central_shadow_band", "eclipse_type": eclipse_type,
                                "width_km": widths_km}},
                {"type": "Feature", "geometry": {"type": "LineString", "coordinates": centreline},
                 "properties": {"kind": "central_shadow_axis", "eclipse_type": eclipse_type,
                                "width_km": widths_km}},
            ]
            return {
                "type": "FeatureCollection", "features": features,
                "properties": {
                    # CATALOG_DE441_MAXIMUM_POINT_RESULT_V1
                    "eclipse_type": "partial" if spawn_mode == "partial" else eclipse_type,
                    "maximum_tt_jd": float(best_jd),
                    "maximum_ut_jd": maximum_ut_jd,
                    "maximum_utc": maximum_utc,
                    "greatest_eclipse_latitude": greatest_eclipse_latitude,
                    "greatest_eclipse_longitude": greatest_eclipse_longitude,
                    "points": len(points),
                    "source_function": "calculate_path_for_udp",
                    "band_width_km_min": min(widths_km),
                    "band_width_km_max": max(widths_km),
                    **((self._refine_solar_spawn(
                        m, float(best_jd), reference_year, reference_month, str(spawn_mode),
                        seed_latitude if seed_latitude is not None else greatest_eclipse_latitude,
                        seed_longitude if seed_longitude is not None else greatest_eclipse_longitude,
                        seed_offset_minutes,
                    ) or {}) if spawn_mode in {"annular", "partial"} else {}),
                },
            }


engine = EclipseEngine()
