#!/usr/bin/env python3
"""Fix the 12-hour JD-to-Cesium conversion offset in frontend/src/App.tsx.

Cesium JulianDate stores the integer day and seconds relative to the Julian
noon boundary. Split an absolute JD using floor(JD), not floor(JD + 0.5).
This installer only changes cesiumJulianDateFromUt(); it leaves the calendar
cutover, Delta-T, parsers, and ephemeris calculations untouched.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

OLD_BODY = '''function cesiumJulianDateFromUt(julianDay: number): JulianDate {
  const dayNumber = Math.floor(julianDay + 0.5);
  const secondsOfDay = (julianDay + 0.5 - dayNumber) * 86_400;
  return new JulianDate(dayNumber, secondsOfDay, TimeStandard.UTC);
}'''

NEW_BODY = '''function cesiumJulianDateFromUt(julianDay: number): JulianDate {
  // Cesium's JulianDate dayNumber/secondsOfDay are noon-based.
  // Splitting at JD + 0.5 shifts the clock by exactly 12 hours.
  const dayNumber = Math.floor(julianDay);
  const secondsOfDay = (julianDay - dayNumber) * 86_400;
  return new JulianDate(dayNumber, secondsOfDay, TimeStandard.UTC);
}'''


def locate_app(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if p.is_file() and p.name == 'App.tsx':
            return p
        raise FileNotFoundError(f'App.tsx not found: {p}')

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend([
            base / 'frontend' / 'src' / 'App.tsx',
            base / 'eclipse-web-starter' / 'frontend' / 'src' / 'App.tsx',
        ])
    unique = list(dict.fromkeys(p.resolve() for p in candidates))
    found = [p for p in unique if p.is_file()]
    if not found:
        raise FileNotFoundError(
            'Cannot locate frontend/src/App.tsx. Run from project root or pass its full path.'
        )
    found.sort(key=lambda p: len(p.parts))
    return found[0]


def self_test() -> None:
    # The corrected split must reconstruct the original JD without +/- 0.5 day.
    samples = [
        -3026908.9791666665,  # illustrative ancient JD with fractional UTC day
        2451545.0,
        2440587.5,
        2461265.75,
    ]
    for jd in samples:
        day_number = int(__import__('math').floor(jd))
        seconds_of_day = (jd - day_number) * 86400.0
        rebuilt = day_number + seconds_of_day / 86400.0
        assert abs(rebuilt - jd) < 1e-9, (jd, rebuilt)

        # Verify the previous implementation's characteristic half-day error.
        old_day = int(__import__('math').floor(jd + 0.5))
        old_seconds = (jd + 0.5 - old_day) * 86400.0
        old_rebuilt = old_day + old_seconds / 86400.0
        assert abs((old_rebuilt - jd) - 0.5) < 1e-8, (jd, old_rebuilt)
    print('Self-test passed: corrected JD split round-trips exactly; old split is +12 hours.')


def patch(path: Path) -> None:
    source = path.read_text(encoding='utf-8')
    if NEW_BODY in source:
        print(f'Already fixed: {path}')
        return
    if source.count(OLD_BODY) != 1:
        raise RuntimeError(
            'Preflight stopped: expected exactly one old cesiumJulianDateFromUt() '
            f'body, found {source.count(OLD_BODY)}. No file was changed.'
        )
    updated = source.replace(OLD_BODY, NEW_BODY, 1)
    # TypeScript source is unchanged apart from the two arithmetic expressions.
    if updated.count('function cesiumJulianDateFromUt(julianDay: number): JulianDate {') != 1:
        raise RuntimeError('Postflight stopped: unexpected helper count. No file was changed.')

    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    backup = path.with_name(f'{path.name}.bak-cesium-noon-offset-{stamp}')
    shutil.copy2(path, backup)
    path.write_text(updated, encoding='utf-8')
    print(f'Updated: {path}')
    print(f'Backup:  {backup}')
    print('Only the JD-to-Cesium noon-based split was changed.')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app_tsx', nargs='?', help='Optional full path to frontend/src/App.tsx')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    path = locate_app(args.app_tsx)
    patch(path)
    self_test()
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        raise SystemExit(1)
