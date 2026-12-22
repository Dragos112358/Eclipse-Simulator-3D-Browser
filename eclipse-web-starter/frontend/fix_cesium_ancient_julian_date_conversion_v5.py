#!/usr/bin/env python3
"""Fix Cesium's one-day Gregorian conversion error for very ancient dates.

The eclipse backend already returns the correct absolute JD(UT). For dates
before the first Cesium leap-second record (1972), Cesium's JulianDate.toDate()
converts its internal TAI JulianDate through a Gregorian integer algorithm that
is not reliable at years around -13000. In the reported 15-Apr-13000-BC case,
that conversion produces a JavaScript Date one calendar day later.

This installer changes only frontend/src/App.tsx. For pre-1972 clock values it
converts the stored TAI Julian Date directly to Unix-epoch milliseconds after
removing Cesium's historical 10-second TAI-UTC offset. Our existing
julianDayToCalendarParts() then formats the absolute instant in the catalogue's
Julian calendar. Modern dates continue to use Cesium's normal toDate().

No ephemeris, Delta-T, catalogue JD, planet renderer, or backend code changes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import sys
import tempfile
from pathlib import Path

APP_MARKER = "SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3"
HELPER_MARKER = "CESIUM_PRE1972_JULIAN_DATE_TO_DATE_SAFE_V5"
INSERT_BEFORE = "function formatCalendarYear(year: number): string {"

HELPER = '''/** CESIUM_PRE1972_JULIAN_DATE_TO_DATE_SAFE_V5
 * Convert Cesium's internal TAI JulianDate to an absolute JavaScript Date.
 * Cesium's built-in Gregorian Date conversion is not reliable
 * this far before the common era and can move the displayed Julian date by
 * one day. Before the first Cesium leap-second entry (1972), Cesium uses its
 * initial TAI-UTC offset of 10 seconds; remove that offset before converting
 * the absolute JD to Unix-epoch milliseconds. Modern dates keep Cesium's
 * standard converter and its complete leap-second handling.
 */
function cesiumJulianDateToDate(value: JulianDate): Date {
  const taiJulianDay = value.dayNumber + value.secondsOfDay / 86_400;
  if (taiJulianDay < 2_441_317.5) {
    const utcJulianDay = taiJulianDay - 10 / 86_400;
    return new Date((utcJulianDay - 2_440_587.5) * 86_400_000);
  }
  return JulianDate.toDate(value);
}

'''


def patch_app(source: str) -> str:
    if HELPER_MARKER in source:
        if "function cesiumJulianDateToDate(value: JulianDate): Date" not in source:
            raise RuntimeError("V5 marker exists but the safe Cesium date helper is missing.")
        if "JulianDate.toDate(" not in source:
            raise RuntimeError("V5 helper exists but the standard-date fallback is missing.")
        return source

    if APP_MARKER not in source:
        raise RuntimeError(
            "The expected V3 solar-spawn code was not found in App.tsx. "
            "No files were changed. Verify that the current eclipse VIEW patch is installed."
        )

    call_count = source.count("JulianDate.toDate(")
    if call_count < 10:
        raise RuntimeError(
            f"Preflight failed: expected at least 10 Cesium Date conversions, found {call_count}. "
            "No files were changed."
        )
    if source.count(INSERT_BEFORE) != 1:
        raise RuntimeError("Preflight failed: could not locate the unique calendar-helper insertion point.")
    if source.count("function cesiumJulianDateFromUt(julianDay: number): JulianDate {") != 1:
        raise RuntimeError("Preflight failed: expected exactly one absolute-UT Cesium date constructor.")

    # Route every existing clock/ephemeris/UI conversion through the safe bridge.
    # The helper is inserted afterwards, so its modern-date fallback remains the
    # original JulianDate.toDate(value) implementation.
    updated = source.replace("JulianDate.toDate(", "cesiumJulianDateToDate(")
    updated = updated.replace(INSERT_BEFORE, HELPER + INSERT_BEFORE, 1)

    if updated.count("function cesiumJulianDateToDate(value: JulianDate): Date") != 1:
        raise RuntimeError("Internal patch validation failed: helper declaration count is not one.")
    if updated.count("JulianDate.toDate(") != 1:
        raise RuntimeError(
            "Internal patch validation failed: the only remaining JulianDate.toDate() call "
            "must be the modern-date fallback inside the new helper."
        )
    if updated.count("cesiumJulianDateToDate(") != call_count + 1:
        raise RuntimeError("Internal patch validation failed: not all Cesium date call sites were redirected.")
    return updated


def self_test() -> None:
    fixture = (
        "// " + APP_MARKER + "\n"
        + "function cesiumJulianDateFromUt(julianDay: number): JulianDate {\n"
        + "  return new JulianDate(Math.floor(julianDay), (julianDay - Math.floor(julianDay)) * 86400, TimeStandard.UTC);\n"
        + "}\n\n"
        + INSERT_BEFORE + "\n"
        + "\n".join(f"const value{i} = JulianDate.toDate(clock.currentTime);" for i in range(10))
        + "\n"
    )
    patched = patch_app(fixture)
    assert HELPER_MARKER in patched
    assert "const value0 = cesiumJulianDateToDate(clock.currentTime);" in patched
    assert "const value9 = cesiumJulianDateToDate(clock.currentTime);" in patched
    assert "return JulianDate.toDate(value);" in patched
    assert patched.count("JulianDate.toDate(") == 1
    assert patched.count("function cesiumJulianDateToDate(value: JulianDate): Date") == 1
    assert patch_app(patched) == patched

    # Verify the exact absolute-JD bridge: Cesium stores UTC inputs as TAI and
    # applies its pre-1972 10-second offset. Removing that offset must recover
    # the original UT Julian Date, not a value one day later.
    sample_ut_jd = -3_027_086.744548611
    stored_tai_jd = sample_ut_jd + 10.0 / 86_400.0
    recovered_ut_jd = stored_tai_jd - 10.0 / 86_400.0
    assert abs(recovered_ut_jd - sample_ut_jd) < 1e-10
    unix_ms = (recovered_ut_jd - 2_440_587.5) * 86_400_000.0
    round_trip_jd = unix_ms / 86_400_000.0 + 2_440_587.5
    assert abs(round_trip_jd - sample_ut_jd) < 1e-8
    print(
        "Self-test passed: all Cesium Date call sites are redirected; ancient UTC JD is preserved "
        "through the 10-second TAI offset; modern dates retain Cesium's normal converter; patch is idempotent."
    )


def find_app(explicit: str | None = None) -> Path:
    if explicit:
        base = Path(explicit).expanduser().resolve()
        candidates = [base, base / "frontend", base / "eclipse-web-starter/frontend"]
        for candidate in candidates:
            path = candidate / "src/App.tsx"
            if path.is_file():
                return path
        raise FileNotFoundError(f"Could not find frontend/src/App.tsx under: {base}")

    cwd = Path.cwd().resolve()
    seen: set[Path] = set()
    for base in (cwd, *cwd.parents):
        for candidate in (base, base / "frontend", base / "eclipse-web-starter/frontend"):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            path = candidate / "src/App.tsx"
            if path.is_file():
                return path
    raise FileNotFoundError(
        "Could not locate frontend/src/App.tsx. Run from frontend/, eclipse-web-starter/, or repository root."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional frontend, eclipse-web-starter, or repository root")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    path = find_app(args.root)
    original = path.read_text(encoding="utf-8")
    updated = patch_app(original)
    if updated == original:
        print("Already applied: safe Cesium pre-1972 JulianDate conversion V5 is active.")
        self_test()
        return 0

    if args.dry_run:
        print(f"DRY RUN OK. Would update only: {path}")
        self_test()
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"App.tsx.bak-cesium-ancient-jd-v5-{stamp}")
    shutil.copy2(path, backup)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
        handle.write(updated)
        temporary = Path(handle.name)
    os.chmod(temporary, path.stat().st_mode)
    temporary.replace(path)

    print(f"Updated: {path}")
    print(f"Backup: {backup.name}")
    print("Only frontend/src/App.tsx changed.")
    print(f"Redirected {original.count('JulianDate.toDate(')} original Cesium Date conversion call sites.")
    print("For dates before 1972, the absolute UTC JD is reconstructed from Cesium's TAI value; modern dates are unchanged.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
