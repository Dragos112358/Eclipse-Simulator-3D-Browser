#!/usr/bin/env python3
"""Fix App.tsx rendering of BCE/ancient astronomical ISO timestamps.

The Python engine returns years such as -13000 in its timestamp strings.
JavaScript Date.parse does not accept that non-standard signed-year width,
so Date#toISOString throws. This installer formats the backend timestamp
without passing ancient calendar strings through Date.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

OLD_FORMAT_UTC = '''function formatUtc(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.toISOString().replace('T', ' ').replace('Z', '')} UTC`;
}'''

NEW_FORMAT_UTC = r'''function parseAstronomicalUtc(value: string): {
  year: string;
  month: string;
  day: string;
  hour: string;
  minute: string;
  second: string;
  fraction: string;
} | null {
  // The backend can emit e.g. -13000-10-10T19:59:18.123456Z.
  // Such a year is valid for this simulator, but not accepted consistently by JS Date.
  const match = value.match(/^([+-]\d{1,6}|\d{4,})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z$/);
  if (!match) return null;
  return {
    year: match[1],
    month: match[2],
    day: match[3],
    hour: match[4],
    minute: match[5],
    second: match[6],
    fraction: match[7] ?? '',
  };
}

function formatUtc(value: string): string {
  const astronomical = parseAstronomicalUtc(value);
  if (astronomical) {
    const fraction = astronomical.fraction.replace(/0+$/, '');
    const seconds = `${astronomical.second}${fraction ? `.${fraction}` : ''}`;
    return `${astronomical.year}-${astronomical.month}-${astronomical.day} ${astronomical.hour}:${astronomical.minute}:${seconds} UTC`;
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.toISOString().replace('T', ' ').replace('Z', '')} UTC`;
}

function formatUtcClock(value: string): string {
  const astronomical = parseAstronomicalUtc(value);
  if (astronomical) return `${astronomical.hour}:${astronomical.minute}:${astronomical.second}`;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toISOString().slice(11, 19);
}'''

OLD_MAX_UTC = "{result.maximum_utc ? new Date(result.maximum_utc).toISOString().slice(11, 19) : '—'}"
NEW_MAX_UTC = "{result.maximum_utc ? formatUtcClock(result.maximum_utc) : '—'}"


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
        raise FileNotFoundError('Could not locate frontend/src/App.tsx. Run from the project root or pass its path.')
    found.sort(key=lambda p: len(p.parts))
    return found[0]


def apply(path: Path) -> None:
    source = path.read_text(encoding='utf-8')
    has_formatter = 'function parseAstronomicalUtc(value: string)' in source
    has_safe_clock = NEW_MAX_UTC in source
    if has_formatter and has_safe_clock:
        print(f'Already corrected: {path}')
        return
    if has_formatter != has_safe_clock:
        raise RuntimeError('Partial/unknown prior edit detected. No file changed; inspect App.tsx before retrying.')
    if source.count(OLD_FORMAT_UTC) != 1:
        raise RuntimeError(f'Expected exactly one old formatUtc helper, found {source.count(OLD_FORMAT_UTC)}. No file changed.')
    if source.count(OLD_MAX_UTC) != 1:
        raise RuntimeError(f'Expected exactly one unsafe MAX UTC formatter, found {source.count(OLD_MAX_UTC)}. No file changed.')
    updated = source.replace(OLD_FORMAT_UTC, NEW_FORMAT_UTC, 1).replace(OLD_MAX_UTC, NEW_MAX_UTC, 1)
    # TypeScript-source sanity checks before writing.
    if updated.count('function parseAstronomicalUtc(value: string)') != 1:
        raise RuntimeError('Formatter insertion sanity check failed.')
    if 'new Date(result.maximum_utc).toISOString()' in updated:
        raise RuntimeError('Unsafe MAX UTC Date conversion remains.')
    backup = path.with_name(f"{path.name}.bak-ancient-date-format-{dt.datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(path, backup)
    path.write_text(updated, encoding='utf-8')
    print(f'Updated: {path}')
    print(f'Backup:  {backup}')


def self_test() -> None:
    import re
    pattern = re.compile(r'^([+-]\d{1,6}|\d{4,})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z$')
    test_cases = {
        '-13000-10-10T19:59:18.123456Z': ('-13000', '10', '10', '19', '59', '18', '123456'),
        '-0001-01-01T00:00:00.000000Z': ('-0001', '01', '01', '00', '00', '00', '000000'),
        '+017000-12-31T23:59:59.500000Z': ('+017000', '12', '31', '23', '59', '59', '500000'),
        '2026-12-21T12:43:00.000000Z': ('2026', '12', '21', '12', '43', '00', '000000'),
    }
    for text, expected in test_cases.items():
        match = pattern.match(text)
        if not match or match.groups() != expected:
            raise AssertionError((text, match.groups() if match else None, expected))
    print('Self-test passed: BCE, year -1, extended future year, and modern ISO timestamps.')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', nargs='?', help='Optional explicit path to frontend/src/App.tsx')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    path = locate_app(args.app)
    apply(path)
    self_test()
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        raise SystemExit(1)
