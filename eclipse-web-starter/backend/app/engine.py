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
        self.ephemeris_name = "de440.bsp"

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

    def calculate_path(self, *, year: int, month: int, day: int,
                       hour: int = 12, minute: int = 0, second: float = 0.0) -> dict[str, Any]:
        m = self._get_module()
        with self._lock:
            t = m.build_tt_time(year, month, day, hour, minute, second)
            m.global_best_jd = None
            # Use the exact same daily maximum search as update_global_eclipse_path,
            # but keep it request-local (avoid the old server's day cache globals).
            margin_days = 0.5
            curr, end = t.tt - margin_days, t.tt + margin_days
            best_jd, min_sep = curr, float("inf")
            while curr <= end:
                trial = m.ts.tt_jd(curr)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()
                ).degrees
                if sep < min_sep:
                    min_sep, best_jd = sep, curr
                curr += 5.0 / 1440.0
            if min_sep >= 1.5:
                return {"type": "FeatureCollection", "features": [], "properties": {"message": "No central shadow path found for this date."}}
            m.global_best_jd = best_jd
            limit_deg = 1.5
            t_s, t_e = best_jd, best_jd
            while t_s > best_jd - 0.25:
                trial = m.ts.tt_jd(t_s)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()
                ).degrees
                if sep > limit_deg:
                    break
                t_s -= 0.1 / 1440.0
            while t_e < best_jd + 0.25:
                trial = m.ts.tt_jd(t_e)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()
                ).degrees
                if sep > limit_deg:
                    break
                t_e += 1.0 / 1440.0
            points = m.calculate_path_for_udp(t_s, t_e)
            if not points:
                return {"type": "FeatureCollection", "features": [], "properties": {"message": "No central path intersects the Earth."}}
            coordinates = [[float(p[0]), float(p[1])] for p in points]
            # Close a path strip using local geodesic offsets from the centreline.
            # This is only a display corridor; the centreline and widths come from
            # calculate_path_for_udp in the original repository.
            return {
                "type": "FeatureCollection",
                "features": [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": coordinates},
                               "properties": {"width_km": [float(p[2]) for p in points], "kind": "central_shadow_axis"}}],
                "properties": {"maximum_tt_jd": float(best_jd), "points": len(points),
                               "source_function": "calculate_path_for_udp"},
            }


engine = EclipseEngine()
