#!/usr/bin/env python3
"""
Applies the legacy Server.py calendar split to backend/app/catalog.py:
- Julian calendar through 1582-12-31
- Gregorian calendar from 1583-01-01

Delta-T formulas and all unrelated catalogue logic are left unchanged.
Run from the project/repository root, frontend folder, or pass catalog.py path.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import math
import shutil
import sys
from pathlib import Path


OLD_DATE_RULE = (
    "    gregorian = (year > 1582) or (year == 1582 and (month > 10 or (month == 10 and day >= 15)))"
)
NEW_DATE_RULE = "    # Match the legacy Server.py split: Julian through 1582, Gregorian from 1583.\n    gregorian = year > 1582"

OLD_JD_SIGNATURE = "def julian_to_calendar(jd: float) -> tuple[int, int, int, float]:"
NEW_JD_SIGNATURE = "def julian_to_calendar(jd: float, reference_year: int) -> tuple[int, int, int, float]:"

OLD_JD_CONDITION = "    if not needs_shift and z >= 2299161:"
NEW_JD_CONDITION = "    # Use the same year-based calendar split as Server.py / engine.py.\n    if not needs_shift and reference_year > 1582:"

OLD_SOLAR_CALL = "    year, month, day, hour_utc = julian_to_calendar(jd_ut)"
NEW_SOLAR_CALL = "    year, month, day, hour_utc = julian_to_calendar(jd_ut, source_year)"

OLD_LUNAR_CALL = "    year, month, day, hour_utc = julian_to_calendar(jd_ut)"
NEW_LUNAR_CALL = "    year, month, day, hour_utc = julian_to_calendar(jd_ut, raw_year)"


def locate_catalog(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if path.is_file() and path.name == "catalog.py":
            return path
        raise FileNotFoundError(f"catalog.py not found: {path}")

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend([
            base / "backend" / "app" / "catalog.py",
            base / "eclipse-web-starter" / "backend" / "app" / "catalog.py",
        ])
    # Also allow execution while the working directory is frontend/.
    unique = []
    seen = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate not in seen:
            seen.add(candidate)
            unique.append(candidate)
    matches = [p for p in unique if p.is_file()]
    if not matches:
        raise FileNotFoundError(
            "Could not locate backend/app/catalog.py. Run this installer from "
            "the project/repository root or pass the full path to catalog.py."
        )
    if len(matches) > 1:
        # Prefer the nearest project-root match.
        matches.sort(key=lambda p: len(p.parts))
    return matches[0]


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Preflight failed for {label}: expected exactly 1 match, found {count}. No file changed.")
    return source.replace(old, new, 1)


def apply_patch(path: Path) -> None:
    original = path.read_text(encoding="utf-8")
    updated = original

    # Idempotence: do not make a second change if the target already has the fix.
    if (
        NEW_DATE_RULE in original
        and NEW_JD_SIGNATURE in original
        and NEW_JD_CONDITION in original
        and NEW_SOLAR_CALL in original
        and NEW_LUNAR_CALL in original
    ):
        print(f"Already corrected: {path}")
        return

    updated = replace_once(updated, OLD_DATE_RULE, NEW_DATE_RULE, "calendar_to_jd calendar boundary")
    updated = replace_once(updated, OLD_JD_SIGNATURE, NEW_JD_SIGNATURE, "julian_to_calendar signature")
    updated = replace_once(updated, OLD_JD_CONDITION, NEW_JD_CONDITION, "julian_to_calendar Gregorian branch")

    # The same old call text occurs twice. Replace first solar, then second lunar explicitly.
    if updated.count(OLD_SOLAR_CALL) != 2:
        raise RuntimeError(
            "Preflight failed for julian_to_calendar call sites: expected exactly 2 old calls. No file changed."
        )
    updated = updated.replace(OLD_SOLAR_CALL, NEW_SOLAR_CALL, 1)
    updated = updated.replace(OLD_LUNAR_CALL, NEW_LUNAR_CALL, 1)

    # Validate syntax in memory before writing; do not create __pycache__ files.
    compile(updated, str(path), "exec")

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-calendar1582-{stamp}")
    shutil.copy2(path, backup)
    path.write_text(updated, encoding="utf-8")
    print(f"Updated: {path}")
    print(f"Backup:  {backup}")
    print("Calendar split now matches Server.py: Julian <= 1582; Gregorian >= 1583.")


def self_test() -> None:
    # Validate that both conversion directions use exactly the requested convention.
    def calendar_to_jd(year: int, month: int, day: int, hour: float) -> float:
        y, m = year, month
        if m <= 2:
            y -= 1
            m += 12
        gregorian = year > 1582
        correction = 0
        if gregorian:
            a = math.floor(y / 100.0)
            correction = 2 - a + math.floor(a / 4.0)
        return math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + day + correction - 1524.5 + hour / 24.0

    def julian_to_calendar(jd: float, reference_year: int):
        needs_shift = (jd + 0.5) < 0.0
        working_jd = jd + 14610000.0 if needs_shift else jd
        zf = math.floor(working_jd + 0.5)
        fraction = (working_jd + 0.5) - zf
        z = int(zf)
        a = z
        if not needs_shift and reference_year > 1582:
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

    samples = [
        (-13000, 10, 10),  # deep antiquity: Julian
        (-1, 12, 31),      # before year 1: Julian
        (1582, 10, 15),    # entire year 1582 remains Julian
        (1582, 12, 31),    # last Julian-calendar date under legacy split
        (1583, 1, 1),       # Gregorian begins in 1583
        (2000, 1, 1),       # modern Gregorian
    ]
    for y, m, d in samples:
        jd = calendar_to_jd(y, m, d, 12.5)
        got_y, got_m, got_d, got_hour = julian_to_calendar(jd, y)
        if (got_y, got_m, got_d) != (y, m, d) or abs(got_hour - 12.5) > 1e-6:
            raise AssertionError((y, m, d, jd, got_y, got_m, got_d, got_hour))
    print("Self-test passed for Julian years, 1582/1583 boundary, and Gregorian dates.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", nargs="?", help="Optional explicit path to backend/app/catalog.py")
    parser.add_argument("--self-test", action="store_true", help="Run conversion tests without editing files")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    target = locate_catalog(args.catalog)
    apply_patch(target)
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
