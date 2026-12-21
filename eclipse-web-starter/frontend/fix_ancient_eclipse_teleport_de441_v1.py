
#!/usr/bin/env python3
# DE441 ancient-eclipse teleport correction.
# Run from eclipse-web-starter, repository root, or frontend/.
# Backups are created before writing. The patch is preflighted and idempotent.

from __future__ import annotations

import argparse
import datetime as _dt
import math
import shutil
import sys
from pathlib import Path


def find_project_root(explicit: str | None = None) -> Path:
    required = (
        Path("backend/app/engine.py"),
        Path("backend/app/main.py"),
        Path("frontend/src/App.tsx"),
        Path("frontend/src/api.ts"),
        Path("frontend/src/components/eclipse-catalog/types.ts"),
    )
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if all((root / p).is_file() for p in required):
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter root: {root}")

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen = set()
    for root in candidates:
        root = root.resolve()
        if root in seen:
            continue
        seen.add(root)
        if all((root / p).is_file() for p in required):
            return root
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run this installer from the "
        "project root, repository root, or frontend/ folder."
    )


def replace_once(source: str, old: str, new: str, label: str, marker: str | None = None) -> str:
    if marker and marker in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching section, found {count}. "
            "No files have been written."
        )
    return source.replace(old, new, 1)


def apply_engine(source: str) -> str:
    old_sig = '''    def calculate_path(self, *, year: int, month: int, day: int,
                       hour: int = 12, minute: int = 0, second: float = 0.0) -> dict[str, Any]:
        # Return the original Skyfield centreline plus a WGS84 ground corridor.
        import math
        m = self._get_module()
        with self._lock:
            t = m.build_tt_time(year, month, day, hour, minute, second)
            m.global_best_jd = None
'''
    new_sig = '''    def calculate_path(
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
'''
    source = replace_once(source, old_sig, new_sig, "engine.calculate_path signature", "CATALOG_DE441_MAXIMUM_POINT_V1")

    old_min_check = '''            if min_sep >= 1.5:
                return {
'''
    new_min_check = '''            # CATALOG_DE441_MAXIMUM_REFINEMENT_V1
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
'''
    source = replace_once(source, old_min_check, new_min_check, "engine path maximum refinement", "CATALOG_DE441_MAXIMUM_REFINEMENT_V1")

    old_classification = '''            moon_radius_km = float(getattr(m, "RADIUS_MOON_XAVIER", 1736.65))
            sun_radius_km = float(getattr(m, "RADIUS_SUN_KM", 696000.0))
            moon_to_surface_km = float(np.linalg.norm(surface_hit - moon_pos))
'''
    new_classification = '''            # CATALOG_DE441_MAXIMUM_POINT_METADATA_V1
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
'''
    source = replace_once(source, old_classification, new_classification, "engine greatest-eclipse surface point", "CATALOG_DE441_MAXIMUM_POINT_METADATA_V1")

    old_return = '''                "properties": {"eclipse_type": eclipse_type, "maximum_tt_jd": float(best_jd),
                               "points": len(points), "source_function": "calculate_path_for_udp",
                               "band_width_km_min": min(widths_km), "band_width_km_max": max(widths_km)},
'''
    new_return = '''                "properties": {
                    # CATALOG_DE441_MAXIMUM_POINT_RESULT_V1
                    "eclipse_type": eclipse_type,
                    "maximum_tt_jd": float(best_jd),
                    "maximum_ut_jd": maximum_ut_jd,
                    "maximum_utc": maximum_utc,
                    "greatest_eclipse_latitude": greatest_eclipse_latitude,
                    "greatest_eclipse_longitude": greatest_eclipse_longitude,
                    "points": len(points),
                    "source_function": "calculate_path_for_udp",
                    "band_width_km_min": min(widths_km),
                    "band_width_km_max": max(widths_km),
                },
'''
    source = replace_once(source, old_return, new_return, "engine path result metadata", "CATALOG_DE441_MAXIMUM_POINT_RESULT_V1")
    return source


def apply_main(source: str) -> str:
    old_model = '''class PathRequest(BaseModel):
    date: str = Field(min_length=10, max_length=13)
    hour: int = Field(default=12, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    second: float = Field(default=0.0, ge=0, lt=60)
'''
    new_model = '''class PathRequest(BaseModel):
    # CATALOG_DE441_MAXIMUM_PATHREQUEST_V1
    # Existing date/hour requests remain supported; catalogue VIEW can send JD(TT) directly.
    date: str | None = Field(default=None, min_length=10, max_length=13)
    jd_tt: float | None = None
    ref_year: int | None = Field(default=None, ge=-13200, le=17191)
    ref_month: int | None = Field(default=None, ge=1, le=12)
    hour: int = Field(default=12, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    second: float = Field(default=0.0, ge=0, lt=60)
'''
    source = replace_once(source, old_model, new_model, "main.PathRequest", "CATALOG_DE441_MAXIMUM_PATHREQUEST_V1")

    old_route = '''    try:
        year, month, day = parse_astronomical_date(payload.date)
        return engine.calculate_path(
            year=year, month=month, day=day,
            hour=payload.hour, minute=payload.minute, second=payload.second,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Path calculation failed: {exc}") from exc
'''
    new_route = '''    try:
        # CATALOG_DE441_MAXIMUM_API_ROUTE_V1
        if payload.jd_tt is not None:
            if payload.ref_year is None or payload.ref_month is None:
                raise ValueError("ref_year and ref_month are required with jd_tt.")
            return engine.calculate_path(
                jd_tt=payload.jd_tt,
                ref_year=payload.ref_year,
                ref_month=payload.ref_month,
            )
        if payload.date is None:
            raise ValueError("Supply date or jd_tt.")
        year, month, day = parse_astronomical_date(payload.date)
        return engine.calculate_path(
            year=year, month=month, day=day,
            hour=payload.hour, minute=payload.minute, second=payload.second,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Path calculation failed: {exc}") from exc
'''
    source = replace_once(source, old_route, new_route, "main path API route", "CATALOG_DE441_MAXIMUM_API_ROUTE_V1")
    return source


def apply_types(source: str) -> str:
    old = '''  /** Absolute Universal Time Julian Date; preserves ancient Julian-calendar events. */
  jd_ut?: number;
  local_type?: string;
'''
    new = '''  /** Absolute Terrestrial Time Julian Date from the source eclipse catalogue. */
  jd_tt?: number;
  /** Absolute Universal Time Julian Date; preserves ancient Julian-calendar events. */
  jd_ut?: number;
  local_type?: string;
'''
    return replace_once(source, old, new, "EclipseCatalogEvent JD fields", "jd_tt?: number;")


def apply_api_ts(source: str) -> str:
    old = '''export const calculateLocal = (payload: EclipsePayload) => postJson<EclipseResult>('/api/v1/eclipse/local', payload);
// ECLIPSE_PATH_MAP_V1
export const calculatePath = (payload: Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>) =>
  postJson<EclipsePathResponse>('/api/v1/eclipse/path', payload);
'''
    new = '''export const calculateLocal = (payload: EclipsePayload) => postJson<EclipseResult>('/api/v1/eclipse/local', payload);
// ECLIPSE_PATH_MAP_V1
export type EclipsePathRequest =
  | Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>
  | { jd_tt: number; ref_year: number; ref_month: number };

export const calculatePath = (payload: EclipsePathRequest) =>
  postJson<EclipsePathResponse>('/api/v1/eclipse/path', payload);
'''
    source = replace_once(source, old, new, "frontend path request type", "export type EclipsePathRequest =")
    old_props = '''    maximum_tt_jd?: number;
    points?: number;
'''
    new_props = '''    maximum_tt_jd?: number;
    maximum_ut_jd?: number;
    maximum_utc?: string;
    greatest_eclipse_latitude?: number;
    greatest_eclipse_longitude?: number;
    points?: number;
'''
    source = replace_once(source, old_props, new_props, "EclipsePathResponse maximum metadata", "greatest_eclipse_latitude?: number;")
    return source


def apply_app(source: str) -> str:
    old_sig = "  const handleCityTeleport = useCallback((event: EclipseCatalogEvent, city: EclipseCityRow) => {"
    new_sig = "  const handleCityTeleport = useCallback((event: EclipseCatalogEvent, city: EclipseCityRow, exactJdUtOverride?: number) => {"
    source = replace_once(source, old_sig, new_sig, "handleCityTeleport signature", "exactJdUtOverride?: number")

    old_time = '''    const targetJdUt = eventJdUt + deltaHours / 24;
'''
    new_time = '''    // CATALOG_CITY_OFFSET_MINUTES_V1
    // offset_minutes is the solver's signed local-maximum offset from the
    // event centre in TT. Adding it to absolute JD_UT preserves day rollover;
    // unlike max_utc_hour subtraction, it never wraps away the date.
    const localOffsetMinutes = Number(city.offset_minutes);
    const targetJdUt = Number.isFinite(exactJdUtOverride)
      ? Number(exactJdUtOverride)
      : Number.isFinite(localOffsetMinutes)
        ? eventJdUt + localOffsetMinutes / 1440
        : eventJdUt + deltaHours / 24;
'''
    source = replace_once(source, old_time, new_time, "city teleport local-max time", "CATALOG_CITY_OFFSET_MINUTES_V1")

    old_view = '''  // ECLIPSE_CATALOG_VIEW_MAXIMUM_V2
  // VIEW moves to the catalogue's global eclipse maximum: the central solar
  // maximum point or the sub-lunar point for a lunar eclipse.
  const handleCatalogView = useCallback((event: EclipseCatalogEvent) => {
    const latitude = Number(event.latitude);
    const longitude = Number(event.longitude);
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90 || !Number.isFinite(longitude)) {
      setMapNotice(`Cannot view ${event.name}: the catalogue's global maximum coordinates are invalid.`);
      return;
    }

    const isTotalLunar = event.kind === 'lunar' && (event.type_number ?? 0) >= 4;
    const isTotalSolar = event.kind === 'solar' && event.eclipse_type === 'total';
    const syntheticCity: EclipseCityRow = {
      rank: 1,
      city: event.kind === 'solar' ? 'Greatest eclipse' : 'Sub-lunar point',
      country: 'Global maximum',
      latitude,
      longitude: wrapLongitude(longitude),
      altitude_m: 0,
      magnitude: event.magnitude,
      offset_minutes: 0,
      max_utc_hour: event.hour_decimal_utc,
      flags: (isTotalLunar || isTotalSolar) ? 2 : 1,
      central: true,
      total: isTotalLunar || isTotalSolar,
    };
    handleCityTeleport(event, syntheticCity);
  }, [handleCityTeleport]);
'''
    new_view = '''  // CATALOG_VIEW_USE_DE441_MAXIMUM_V1
  // Solar VIEW resolves the ground point and instant from the same DE441
  // shadow-axis calculation that produces the displayed central band.
  // Lunar VIEW retains the catalogue sub-lunar point.
  const handleCatalogView = useCallback(async (event: EclipseCatalogEvent) => {
    let latitude = Number(event.latitude);
    let longitude = Number(event.longitude);
    let targetJdUt = Number.isFinite(event.jd_ut)
      ? Number(event.jd_ut)
      : calendarDateToJulianDay(event.year, event.month, event.day, event.hour_decimal_utc);

    if (event.kind === 'solar' && Number.isFinite(event.jd_tt)) {
      setMapNotice(`Resolving the exact DE441 greatest-eclipse point for ${event.name}…`);
      try {
        const exactPath = await calculatePath({
          jd_tt: Number(event.jd_tt),
          ref_year: event.year,
          ref_month: event.month,
        });
        const properties = exactPath.properties;
        const exactLatitude = Number(properties?.greatest_eclipse_latitude);
        const exactLongitude = Number(properties?.greatest_eclipse_longitude);
        const exactUtJd = Number(properties?.maximum_ut_jd);
        if (
          Number.isFinite(exactLatitude) && exactLatitude >= -90 && exactLatitude <= 90 &&
          Number.isFinite(exactLongitude) && Number.isFinite(exactUtJd)
        ) {
          latitude = exactLatitude;
          longitude = exactLongitude;
          targetJdUt = exactUtJd;
        } else {
          setMapNotice(
            `DE441 did not return an Earth-intersecting central shadow axis for ${event.name}; using the catalogue reference point.`,
          );
        }
      } catch (pathError) {
        setMapNotice(
          `Could not refine ${event.name} against the DE441 ground path: ${errorMessage(pathError)}. Using the catalogue reference point.`,
        );
      }
    }

    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90 || !Number.isFinite(longitude)) {
      setMapNotice(`Cannot view ${event.name}: the global maximum coordinates are invalid.`);
      return;
    }

    const isTotalLunar = event.kind === 'lunar' && (event.type_number ?? 0) >= 4;
    const isTotalSolar = event.kind === 'solar' && event.eclipse_type === 'total';
    const syntheticCity: EclipseCityRow = {
      rank: 1,
      city: event.kind === 'solar' ? 'DE441 greatest eclipse' : 'Sub-lunar point',
      country: 'Global maximum',
      latitude,
      longitude: wrapLongitude(longitude),
      altitude_m: 0,
      magnitude: event.magnitude,
      offset_minutes: 0,
      max_utc_hour: event.hour_decimal_utc,
      flags: (isTotalLunar || isTotalSolar) ? 2 : 1,
      central: true,
      total: isTotalLunar || isTotalSolar,
    };
    handleCityTeleport(event, syntheticCity, targetJdUt);
  }, [handleCityTeleport]);
'''
    source = replace_once(source, old_view, new_view, "catalogue VIEW handler", "CATALOG_VIEW_USE_DE441_MAXIMUM_V1")
    return source


def self_test() -> None:
    # A local maximum 35 minutes after an event near midnight must advance its JD.
    event_jd_ut = 1_234_567.99
    offset_minutes = 35.0
    local_jd_ut = event_jd_ut + offset_minutes / 1440.0
    if local_jd_ut <= event_jd_ut:
        raise AssertionError("City maximum offset failed to advance absolute JD.")

    # Verify the ellipsoid-normal conversion at equator / Greenwich.
    a, c = 6378.137, 6356.752314
    x, y, z = a, 0.0, 0.0
    p = math.hypot(x, y)
    lat = math.degrees(math.atan2(z * a * a, p * c * c))
    lon = math.degrees(math.atan2(y, x))
    if abs(lat) > 1e-12 or abs(lon) > 1e-12:
        raise AssertionError("WGS84 axis-intersection coordinate conversion failed.")

    # Golden-section search must recover a continuous minimum between coarse bins.
    left, right = -2.0, 2.0
    golden = (math.sqrt(5.0) - 1.0) / 2.0
    f = lambda value: (value - 0.371234) ** 2 + 0.25
    x1, x2 = right - golden * (right-left), left + golden * (right-left)
    f1, f2 = f(x1), f(x2)
    for _ in range(40):
        if f1 <= f2:
            right, x2, f2 = x2, x1, f1
            x1 = right - golden * (right-left)
            f1 = f(x1)
        else:
            left, x1, f1 = x1, x2, f2
            x2 = left + golden * (right-left)
            f2 = f(x2)
    optimum = (left + right) * 0.5
    if abs(optimum - 0.371234) > 1e-7:
        raise AssertionError(f"Golden-section refinement failed: {optimum}")
    print("Self-test passed: absolute-JD offsets, WGS84 coordinates, sub-second refinement.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Correct ancient eclipse teleportation using the DE441 ground path.")
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Run mathematical self-tests without editing files")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_project_root(args.root)
    relative_files = {
        "backend/app/engine.py": apply_engine,
        "backend/app/main.py": apply_main,
        "frontend/src/components/eclipse-catalog/types.ts": apply_types,
        "frontend/src/api.ts": apply_api_ts,
        "frontend/src/App.tsx": apply_app,
    }

    originals: dict[Path, str] = {}
    updated: dict[Path, str] = {}
    for relative, transform in relative_files.items():
        path = root / relative
        original = path.read_text(encoding="utf-8")
        originals[path] = original
        updated[path] = transform(original)

    # Validate both Python files before any write.
    for path in (root / "backend/app/engine.py", root / "backend/app/main.py"):
        compile(updated[path], str(path), "exec")

    # Verify all expected changes before creating backups or writing files.
    required_markers = {
        root / "backend/app/engine.py": (
            "CATALOG_DE441_MAXIMUM_POINT_V1",
            "CATALOG_DE441_MAXIMUM_REFINEMENT_V1",
            "CATALOG_DE441_MAXIMUM_POINT_METADATA_V1",
            "CATALOG_DE441_MAXIMUM_POINT_RESULT_V1",
        ),
        root / "backend/app/main.py": (
            "CATALOG_DE441_MAXIMUM_PATHREQUEST_V1",
            "CATALOG_DE441_MAXIMUM_API_ROUTE_V1",
        ),
        root / "frontend/src/components/eclipse-catalog/types.ts": ("jd_tt?: number;",),
        root / "frontend/src/api.ts": (
            "export type EclipsePathRequest =",
            "greatest_eclipse_longitude?: number;",
        ),
        root / "frontend/src/App.tsx": (
            "CATALOG_CITY_OFFSET_MINUTES_V1",
            "CATALOG_VIEW_USE_DE441_MAXIMUM_V1",
        ),
    }
    for path, markers in required_markers.items():
        for marker in markers:
            if marker not in updated[path]:
                raise RuntimeError(f"Post-patch validation failed: {marker!r} missing in {path}. No files written.")

    changed = [path for path in originals if updated[path] != originals[path]]
    if not changed:
        print("Already applied: no files changed.")
        self_test()
        return 0

    timestamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups = []
    for path in changed:
        backup = path.with_name(f"{path.name}.bak-de441-teleport-{timestamp}")
        shutil.copy2(path, backup)
        backups.append(backup)
    for path in changed:
        path.write_text(updated[path], encoding="utf-8")

    print(f"Project: {root}")
    print("Updated files:")
    for path in changed:
        print(f"  - {path.relative_to(root)}")
    print("Backups:")
    for backup in backups:
        print(f"  - {backup.name}")
    print("Python syntax checks: passed.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
