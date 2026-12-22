#!/usr/bin/env python3
"""Make catalog.julian_to_calendar backward-compatible without changing explicit callers.

Fixes the backend test failure where julian_to_calendar(jd) is called with one
argument while the production parser passes reference_year explicitly.

When reference_year is omitted, the function selects the Gregorian branch from
the standard Julian Day cutover (JD 2299161); dates before that remain Julian.
Negative JDs continue to use the project's +14,610,000-day shift.
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import math
import shutil
import sys
from pathlib import Path

MARKER = "JULIAN_TO_CALENDAR_OPTIONAL_REFERENCE_YEAR_V1"
OLD_SIGNATURE = "def julian_to_calendar(jd: float, reference_year: int) -> tuple[int, int, int, float]:"
NEW_SIGNATURE = "def julian_to_calendar(jd: float, reference_year: int | None = None) -> tuple[int, int, int, float]:  # " + MARKER
OLD_CONDITION = "    if not needs_shift and reference_year > 1582:\n"
NEW_CONDITION = "    # If omitted, infer the calendar from the JD cutover; explicit callers retain their reference-year rule.\n    if not needs_shift and (reference_year > 1582 if reference_year is not None else z >= 2_299_161):\n"


def find_backend_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "app" / "catalog.py").is_file():
            return root
        raise FileNotFoundError(f"Not a backend root (missing app/catalog.py): {root}")

    cwd = Path.cwd().resolve()
    candidates = [cwd, *cwd.parents]
    for base in candidates:
        for candidate in (base, base / "backend", base / "eclipse-web-starter" / "backend"):
            if (candidate / "app" / "catalog.py").is_file():
                return candidate.resolve()
    raise FileNotFoundError("Could not find backend/app/catalog.py. Run from backend/ or pass --backend-root.")


def patch_source(source: str) -> str:
    if MARKER in source:
        if NEW_CONDITION.strip() not in source:
            raise RuntimeError("Patch marker exists but the expected calendar fallback is missing.")
        return source

    if source.count(OLD_SIGNATURE) != 1:
        raise RuntimeError(
            f"Preflight failed: expected exactly one julian_to_calendar signature, found {source.count(OLD_SIGNATURE)}."
        )
    if source.count(OLD_CONDITION) != 1:
        raise RuntimeError(
            f"Preflight failed: expected exactly one reference_year calendar condition, found {source.count(OLD_CONDITION)}."
        )

    patched = source.replace(OLD_SIGNATURE, NEW_SIGNATURE, 1)
    patched = patched.replace(OLD_CONDITION, NEW_CONDITION, 1)
    ast.parse(patched)
    return patched


def _calendar_to_jd(year: int, month: int, day: int, hour: float) -> float:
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


def self_test() -> None:
    fixture = '''import math\n\ndef julian_to_calendar(jd: float, reference_year: int) -> tuple[int, int, int, float]:\n    needs_shift = (jd + 0.5) < 0.0\n    working_jd = jd + 14610000.0 if needs_shift else jd\n    zf = math.floor(working_jd + 0.5)\n    fraction = (working_jd + 0.5) - zf\n    z = int(zf)\n    a = z\n    if not needs_shift and reference_year > 1582:\n        alpha = math.floor((z - 1867216.25) / 36524.25)\n        a = z + 1 + alpha - math.floor(alpha / 4.0)\n    b = a + 1524\n    c = math.floor((b - 122.1) / 365.25)\n    d = math.floor(365.25 * c)\n    e = math.floor((b - d) / 30.6001)\n    day = b - d - math.floor(30.6001 * e)\n    month = e - 1 if e < 14 else e - 13\n    year = c - 4716 if month > 2 else c - 4715\n    if needs_shift:\n        year -= 40000\n    return int(year), int(month), int(day), fraction * 24.0\n'''
    patched = patch_source(fixture)
    namespace: dict[str, object] = {}
    exec(compile(patched, "catalog_fixture.py", "exec"), namespace)
    convert = namespace["julian_to_calendar"]

    modern_jd = _calendar_to_jd(2026, 8, 12, 17.25)
    modern = convert(modern_jd)  # type: ignore[operator]
    if modern[:3] != (2026, 8, 12) or abs(float(modern[3]) - 17.25) > 1e-8:
        raise AssertionError(f"Modern one-argument round trip failed: {modern!r}")

    ancient_jd = _calendar_to_jd(-12999, 10, 10, 6.5)
    ancient_default = convert(ancient_jd)  # type: ignore[operator]
    ancient_explicit = convert(ancient_jd, -12999)  # type: ignore[operator]
    if ancient_default[:3] != (-12999, 10, 10) or ancient_explicit[:3] != (-12999, 10, 10):
        raise AssertionError(f"Ancient Julian round trip failed: {ancient_default!r}, {ancient_explicit!r}")
    if abs(float(ancient_default[3]) - 6.5) > 1e-6:
        raise AssertionError(f"Ancient hour round trip failed: {ancient_default!r}")

    if patch_source(patched) != patched:
        raise AssertionError("Patch is not idempotent.")
    print("Self-test passed: modern one-argument round-trip, ancient negative-JD Julian round-trip, explicit callers, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-root", help="Path to eclipse-web-starter/backend")
    parser.add_argument("--self-test", action="store_true", help="Run isolated conversion and idempotency tests")
    parser.add_argument("--dry-run", action="store_true", help="Validate the patch without changing files")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        if not args.dry_run:
            return 0

    backend = find_backend_root(args.backend_root)
    target = backend / "app" / "catalog.py"
    original = target.read_text(encoding="utf-8")
    patched = patch_source(original)

    if patched == original:
        print("Already patched; no files changed.")
        return 0
    if args.dry_run:
        print("DRY RUN OK. The following file would be updated:")
        print(f"  - {target.relative_to(backend)}")
        print("No files were changed.")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"catalog.py.bak-julian-optional-ref-{stamp}")
    shutil.copy2(target, backup)
    target.write_text(patched, encoding="utf-8")
    print(f"Updated: {target}")
    print(f"Backup:  {backup}")
    print("The explicit reference_year behaviour is unchanged; omitted reference_year now uses the JD calendar cutover.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
