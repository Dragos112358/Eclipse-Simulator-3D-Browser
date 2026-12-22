#!/usr/bin/env python3
"""Fix one-day ancient annular/partial spawn drift using absolute local UT Julian Days.

V1 reconstructed a date from event.jd_ut + TT offset_minutes and a time-of-day
(max_utc_hour). That leaves the day anchored to a separately converted catalogue
instant. For remote epochs, return the absolute local maximum as both TT and UT
JD from the backend, and teleport using that exact UT JD without rebuilding a
calendar date from hour-only fields.

Files changed:
  backend/app/city_visibility.py
  frontend/src/components/eclipse-catalog/types.ts
  frontend/src/App.tsx

Backups are made before writing. All source preflights run before any file is
modified. Requires the V1 annular/partial VIEW patch in App.tsx.
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

PATCH_MARKER = "ANCIENT_LOCAL_MAXIMUM_ABSOLUTE_UT_JD_V2"

HELPERS = r'''# ANCIENT_LOCAL_MAXIMUM_ABSOLUTE_UT_JD_V2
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


'''

# Make the exact same conversion helper available to the script's independent self-test.
exec(HELPERS, globals())

CITY_HELPER_ANCHOR = "class CityVisibilityService:\n"
CITY_ROW_OLD = '''                    magnitude = float(hit.get("mag", 0.0))
                    utc_hour = float(hit.get("utc_hour", 0.0)) % 24.0
                    offset_minutes = float(hit.get("offset_min", 0.0))
                    flags = int(hit.get("flags", 0))
                    if not all(math.isfinite(value) for value in (magnitude, utc_hour, offset_minutes)):
                        continue
                    rows.append({
                        "rank": len(rows) + 1,
                        "city": str(source.get("name", "")),
                        "country": str(source.get("country", "")),
                        "latitude": float(source["lat"]),
                        "longitude": float(source["lon"]),
                        "altitude_m": float(source.get("alt", 0.0)),
                        "magnitude": magnitude,
                        "offset_minutes": offset_minutes,
                        "max_utc_hour": utc_hour,
                        "flags": flags,
                        "central": flags >= 1,
                        "total": flags == 2,
                    })
'''
CITY_ROW_NEW = '''                    magnitude = float(hit.get("mag", 0.0))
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
'''

TYPES_OLD = '''  magnitude: number;
  offset_minutes: number;
  max_utc_hour: number;
'''
TYPES_NEW = '''  magnitude: number;
  offset_minutes: number;
  /** Absolute TT Julian Day of this location's refined local eclipse maximum. */
  maximum_tt_jd?: number | null;
  /** Absolute UT Julian Day of this location's refined local eclipse maximum. */
  maximum_ut_jd?: number | null;
  max_utc_hour: number;
'''

APP_CITY_TIME_OLD = '''    const localOffsetMinutes = Number(city.offset_minutes);
    const targetJdUt = Number.isFinite(exactJdUtOverride)
      ? Number(exactJdUtOverride)
      : Number.isFinite(localOffsetMinutes)
        ? eventJdUt + localOffsetMinutes / 1440
        : eventJdUt + deltaHours / 24;
'''
APP_CITY_TIME_NEW = '''    const absoluteCityMaximumJdUt = city.maximum_ut_jd != null && Number.isFinite(city.maximum_ut_jd)
      ? city.maximum_ut_jd
      : Number.NaN;
    const localOffsetMinutes = Number(city.offset_minutes);
    const targetJdUt = Number.isFinite(exactJdUtOverride)
      ? Number(exactJdUtOverride)
      : Number.isFinite(absoluteCityMaximumJdUt)
        ? absoluteCityMaximumJdUt
        : Number.isFinite(localOffsetMinutes)
          ? eventJdUt + localOffsetMinutes / 1440
          : eventJdUt + deltaHours / 24;
'''

APP_V1_TIME_START = '''          // offset_minutes is measured on the solver's TT axis; max_utc_hour
'''
APP_V1_TIME_END = '''          const exactLocalJdUt = utcDayCandidates.reduce((best, candidate) =>
            Math.abs(candidate - estimatedLocalJdUt) < Math.abs(best - estimatedLocalJdUt)
              ? candidate
              : best,
          );
'''
APP_V1_TIME_NEW = '''          // ANCIENT_LOCAL_MAXIMUM_ABSOLUTE_UT_JD_V2
          // The backend now returns the full local maximum as an absolute UT JD.
          // This preserves the correct day across midnight and large ancient Delta-T.
          const exactLocalJdUt = bestLocalObservation.maximum_ut_jd;
          if (typeof exactLocalJdUt !== 'number' || !Number.isFinite(exactLocalJdUt)) {
            throw new Error(
              'The eclipse API did not return an absolute UT Julian Day for the local maximum. ' +
              'Restart the backend after installing the V2 backend patch.',
            );
          }
'''


def replace_once(source: str, old: str, new: str, label: str, marker: str | None = None) -> str:
    if marker and marker in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Preflight failed for {label}: expected exactly one matching block, found {count}. No files were changed.")
    return source.replace(old, new, 1)


def patch_city_visibility(source: str) -> str:
    if PATCH_MARKER in source:
        if '"maximum_ut_jd": local_maximum_ut_jd' not in source:
            raise RuntimeError("Backend marker exists but absolute maximum_ut_jd row field is missing.")
        return source
    source = replace_once(source, CITY_HELPER_ANCHOR, HELPERS + CITY_HELPER_ANCHOR, "absolute Julian-Day conversion helper", PATCH_MARKER)
    source = replace_once(source, CITY_ROW_OLD, CITY_ROW_NEW, "city local-maximum row serialization", '"maximum_ut_jd": local_maximum_ut_jd')
    return source


def patch_types(source: str) -> str:
    return replace_once(source, TYPES_OLD, TYPES_NEW, "EclipseCityRow absolute JD fields", "maximum_ut_jd?: number | null;")


def patch_app(source: str) -> str:
    if PATCH_MARKER in source:
        if "city.maximum_ut_jd" not in source or "bestLocalObservation.maximum_ut_jd" not in source:
            raise RuntimeError("App V2 marker exists but absolute local-maximum JD wiring is incomplete.")
        return source
    if "CATALOG_SOLAR_ANNULAR_PARTIAL_LOCAL_MAXIMUM_SPAWN_V1" not in source:
        raise RuntimeError("App.tsx does not contain the V1 annular/partial VIEW handler. Install V1 first or use the matching App.tsx.")
    source = replace_once(source, APP_CITY_TIME_OLD, APP_CITY_TIME_NEW, "city GO TO absolute UT priority", "city.maximum_ut_jd")
    if source.count(APP_V1_TIME_START) != 1 or source.count(APP_V1_TIME_END) != 1:
        raise RuntimeError("Preflight failed: could not identify V1's hour-only day-reconstruction block exactly once. No files were changed.")
    start = source.index(APP_V1_TIME_START)
    end = source.index(APP_V1_TIME_END, start) + len(APP_V1_TIME_END)
    source = source[:start] + APP_V1_TIME_NEW + source[end:]
    return source


def _jd_to_parts_for_test(jd: float) -> tuple[int, int, int, float]:
    return _jd_calendar_parts(jd)


def self_test() -> None:
    # A fake ancient Delta-T model makes the expected one-day boundary explicit.
    class FakeAncientModule:
        @staticmethod
        def uses_custom_deltat(_year: int) -> bool:
            return True

        @staticmethod
        def delta_t_seconds(year: int, month: int) -> float:
            decimal_year = year + (month - 0.5) / 12.0
            u = (decimal_year - 1820.0) / 100.0
            return -20.0 + 32.0 * u * u

    # Construct a Julian-calendar TT instant at the start of an ancient year.
    # A Delta-T greater than eight days must move the UT civil date backwards;
    # the absolute JD conversion must preserve that day, not only the UTC hour.
    year, month, day = -13_000, 1, 5
    y, m = year, month
    if m <= 2:
        y -= 1
        m += 12
    tt_jd = math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + day - 1524.5 + 0.75
    ut_jd = _tt_jd_to_ut_jd(FakeAncientModule, tt_jd)
    ut_parts = _jd_to_parts_for_test(ut_jd)
    applied_delta = FakeAncientModule.delta_t_seconds(ut_parts[0], ut_parts[1])
    if abs((tt_jd - ut_jd) * 86_400.0 - applied_delta) > 1e-3:
        raise AssertionError("Absolute TT-to-UT JD conversion did not converge to the epoch-specific Delta-T.")
    tt_parts = _jd_to_parts_for_test(tt_jd)
    if ut_parts[:3] == tt_parts[:3]:
        raise AssertionError("Ancient Delta-T test did not cross a civil-day boundary as expected.")

    # Test the backend response wiring and the frontend's direct absolute-JD use.
    city_out = patch_city_visibility(CITY_HELPER_ANCHOR + CITY_ROW_OLD)
    if '"maximum_tt_jd": local_maximum_tt_jd' not in city_out or '"maximum_ut_jd": local_maximum_ut_jd' not in city_out:
        raise AssertionError("City visibility response does not expose both absolute maximum JDs.")
    type_out = patch_types(TYPES_OLD)
    if "maximum_ut_jd?: number | null;" not in type_out:
        raise AssertionError("Frontend type does not expose the absolute UT JD.")

    app_fixture = "\n".join([
        "CATALOG_SOLAR_ANNULAR_PARTIAL_LOCAL_MAXIMUM_SPAWN_V1",
        "    const localOffsetMinutes = Number(city.offset_minutes);",
        "    const targetJdUt = Number.isFinite(exactJdUtOverride)",
        "      ? Number(exactJdUtOverride)",
        "      : Number.isFinite(localOffsetMinutes)",
        "        ? eventJdUt + localOffsetMinutes / 1440",
        "        : eventJdUt + deltaHours / 24;",
        APP_V1_TIME_START.rstrip("\n"),
        "          // max_utc_hour is the solver's correctly Delta-T-adjusted UTC hour.",
        "          const eventJdUt = Number(event.jd_ut);",
        "          const estimatedLocalJdUt = eventJdUt + bestLocalObservation.offset_minutes / 1440;",
        "          const localUtcHour = bestLocalObservation.max_utc_hour;",
        "          const estimatedDayStart = Math.floor(estimatedLocalJdUt + 0.5) - 0.5;",
        "          const utcDayCandidates = [-1, 0, 1].map((dayOffset) => estimatedDayStart + dayOffset + localUtcHour / 24);",
        "          const exactLocalJdUt = utcDayCandidates.reduce((best, candidate) =>",
        "            Math.abs(candidate - estimatedLocalJdUt) < Math.abs(best - estimatedLocalJdUt) ? candidate : best,",
        "          );",
        APP_V1_TIME_END.rstrip("\n"),
        "          handleCityTeleport(event, bestLocalObservation, exactLocalJdUt);",
    ])
    app_out = patch_app(app_fixture)
    if "bestLocalObservation.maximum_ut_jd" not in app_out or "city.maximum_ut_jd" not in app_out:
        raise AssertionError("App does not consume the backend absolute UT JD.")
    if "utcDayCandidates" in app_out:
        raise AssertionError("The fragile hour-only day reconstruction remains in App.tsx.")
    if patch_app(app_out) != app_out or patch_city_visibility(city_out) != city_out or patch_types(type_out) != type_out:
        raise AssertionError("Patch is not idempotent.")
    print("Self-test passed: ancient TT-to-UT fixed-point conversion, absolute JD day rollover, backend local-max metadata, frontend direct-JD teleport, and idempotency.")


def find_root(explicit: str | None = None) -> Path:
    required = (
        Path("backend/app/city_visibility.py"),
        Path("frontend/src/components/eclipse-catalog/types.ts"),
        Path("frontend/src/App.tsx"),
    )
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
            if candidate in seen:
                continue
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
        root / "backend/app/city_visibility.py": patch_city_visibility,
        root / "frontend/src/components/eclipse-catalog/types.ts": patch_types,
        root / "frontend/src/App.tsx": patch_app,
    }
    originals = {path: path.read_text(encoding="utf-8") for path in paths}
    updated = {path: transform(originals[path]) for path, transform in paths.items()}
    changed = [(path, updated[path]) for path in paths if updated[path] != originals[path]]
    if not changed:
        print("Already applied: absolute local maximum UT Julian Day is active.")
        self_test()
        return 0
    if args.dry_run:
        print("DRY RUN OK. The following files would be updated:")
        for path, _ in changed:
            print(f"  - {path.relative_to(root)}")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[Path] = []
    for path, _ in changed:
        backup = path.with_name(f"{path.name}.bak-absolute-ut-v2-{stamp}")
        shutil.copy2(path, backup)
        backups.append(backup)
    # Precompute all transforms and backups before the first write.
    for path, content in changed:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
            handle.write(content)
            temporary = Path(handle.name)
        temporary.replace(path)

    print(f"Project: {root}")
    for path, _ in changed:
        print(f"Updated: {path.relative_to(root)}")
    for backup in backups:
        print(f"Backup: {backup.name}")
    print("Local eclipse maxima are now returned as absolute UT Julian Days; browser no longer reconstructs ancient dates from an hour-only UTC value.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
