#!/usr/bin/env python3
"""Fix ancient-date handling in local-eclipse and eclipse-path API calls.

Updates:
- backend/app/main.py: accept astronomical signed-year dates instead of datetime.date
- frontend/src/App.tsx: convert Cesium's absolute instant back to the catalogue calendar
  before local-circumstance and eclipse-path requests
- frontend/src/api.ts: render structured FastAPI validation details readably

The installer is idempotent, creates timestamped backups, and validates all
replacements before writing any file.
"""
from __future__ import annotations

import argparse
import datetime as _datetime
import math
import re
import shutil
import sys
from pathlib import Path


IMPORTS_OLD = "import csv\nimport os\n"
IMPORTS_NEW = "import csv\nimport os\nimport re\n"
DATE_FIELD_OLD = "    date: date\n"
DATE_FIELD_NEW = "    date: str = Field(min_length=10, max_length=13)\n"

PATH_REQUEST_MARKER = """class PathRequest(BaseModel):
    date: str = Field(min_length=10, max_length=13)
    hour: int = Field(default=12, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    second: float = Field(default=0.0, ge=0, lt=60)



class CelestialPositionsRequest(BaseModel):"""

PATH_REQUEST_REPLACEMENT = """class PathRequest(BaseModel):
    date: str = Field(min_length=10, max_length=13)
    hour: int = Field(default=12, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    second: float = Field(default=0.0, ge=0, lt=60)


def parse_astronomical_date(value: str) -> tuple[int, int, int]:
    \"\"\"Parse YYYY-MM-DD or signed extended astronomical years such as -013000-MM-DD.\"\"\"
    match = re.fullmatch(r\"([+-]?\\d{1,6})-(\\d{2})-(\\d{2})\", value.strip())
    if not match:
        raise ValueError(f\"Invalid astronomical date {value!r}; expected YYYY-MM-DD or ±YYYYYY-MM-DD.\")
    year, month, day = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    if not (-13200 <= year <= 17191):
        raise ValueError(\"Date is outside the supported astronomical range (-13200 to +17191).\")
    if not (1 <= month <= 12):
        raise ValueError(\"Month must be between 01 and 12.\")

    # Match the original Server.py convention: Julian through all of 1582,
    # Gregorian from 1583 onward.
    gregorian = year > 1582
    leap = (year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)) if gregorian else (year % 4 == 0)
    days_per_month = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if not (1 <= day <= days_per_month[month - 1]):
        raise ValueError(f\"Day {day:02d} is invalid for {year:+d}-{month:02d}.\")
    return year, month, day


class CelestialPositionsRequest(BaseModel):"""

LOCAL_ROUTE_OLD = """        return engine.calculate_local(
            year=payload.date.year, month=payload.date.month, day=payload.date.day,
            hour=payload.hour, minute=payload.minute, second=payload.second,
            lat=payload.latitude, lon=payload.longitude,
            elevation_m=payload.elevation_m, language=payload.language,
        )"""
LOCAL_ROUTE_NEW = """        year, month, day = parse_astronomical_date(payload.date)
        return engine.calculate_local(
            year=year, month=month, day=day,
            hour=payload.hour, minute=payload.minute, second=payload.second,
            lat=payload.latitude, lon=payload.longitude,
            elevation_m=payload.elevation_m, language=payload.language,
        )"""

PATH_ROUTE_OLD = """        return engine.calculate_path(
            year=payload.date.year, month=payload.date.month, day=payload.date.day,
            hour=payload.hour, minute=payload.minute, second=payload.second,
        )"""
PATH_ROUTE_NEW = """        year, month, day = parse_astronomical_date(payload.date)
        return engine.calculate_path(
            year=year, month=month, day=day,
            hour=payload.hour, minute=payload.minute, second=payload.second,
        )"""

PATH_FRONTEND_OLD = """    const dateValue = `${String(instant.getUTCFullYear()).padStart(4, '0')}-${String(instant.getUTCMonth()+1).padStart(2, '0')}-${String(instant.getUTCDate()).padStart(2, '0')}`;
    setEclipsePathLoading(true);"""
PATH_FRONTEND_NEW = """    const calendarParts = dateToJulianCalendarParts(instant);
    const dateValue = formatCalendarDate(calendarParts);
    setEclipsePathLoading(true);"""
PATH_REQUEST_FRONTEND_OLD = """      const path = await calculatePath({ date: dateValue, hour: instant.getUTCHours(), minute: instant.getUTCMinutes(), second: instant.getUTCSeconds() + instant.getUTCMilliseconds()/1000 });"""
PATH_REQUEST_FRONTEND_NEW = """      const path = await calculatePath({
        date: dateValue,
        hour: calendarParts.hour,
        minute: calendarParts.minute,
        second: calendarParts.second + instant.getUTCMilliseconds() / 1000,
      });"""

LOCAL_FRONTEND_OLD = """      const dateValue = `${String(now.getUTCFullYear()).padStart(4, '0')}-${String(now.getUTCMonth() + 1).padStart(2, '0')}-${String(now.getUTCDate()).padStart(2, '0')}`;
      setLocalObserverSnapshot({ latitude: lat, longitude: lon, elevationM, dateTimeUtc: now.toISOString() });

      const localResult = await calculateLocal({
        date: dateValue,
        latitude: lat,
        longitude: lon,
        elevation_m: elevationM,
        hour: now.getUTCHours(),
        minute: now.getUTCMinutes(),
        second: now.getUTCSeconds() + now.getUTCMilliseconds() / 1000,
        language,
      });"""
LOCAL_FRONTEND_NEW = """      // JulianDate.toDate() is a proleptic-Gregorian JavaScript Date. Convert its
      // absolute instant back to the catalogue calendar before sending it to Python.
      const calendarParts = dateToJulianCalendarParts(now);
      const dateValue = formatCalendarDate(calendarParts);
      const second = calendarParts.second + now.getUTCMilliseconds() / 1000;
      const dateTimeUtc = `${dateValue}T${String(calendarParts.hour).padStart(2, '0')}:${String(calendarParts.minute).padStart(2, '0')}:${second.toFixed(3).padStart(6, '0')}Z`;
      setLocalObserverSnapshot({ latitude: lat, longitude: lon, elevationM, dateTimeUtc });

      const localResult = await calculateLocal({
        date: dateValue,
        latitude: lat,
        longitude: lon,
        elevation_m: elevationM,
        hour: calendarParts.hour,
        minute: calendarParts.minute,
        second,
        language,
      });"""

API_POST_OLD = """  if (!response.ok) throw new Error(body.detail || `API request failed (${response.status})`);
  return body as T;"""
API_POST_NEW = """  if (!response.ok) {
    const detail = body.detail;
    const detailText = typeof detail === 'string'
      ? detail
      : Array.isArray(detail)
        ? detail.map((item: unknown) => {
            if (typeof item === 'string') return item;
            if (item && typeof item === 'object' && 'msg' in item) return String((item as { msg: unknown }).msg);
            return JSON.stringify(item);
          }).join('; ')
        : detail && typeof detail === 'object'
          ? JSON.stringify(detail)
          : `API request failed (${response.status})`;
    throw new Error(detailText || `API request failed (${response.status})`);
  }
  return body as T;"""


def replace_exact(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"Preflight failed for {label}: expected 1 exact match, found {count}.")
    return text.replace(old, new, 1)


def find_project_root(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if (p / "backend/app/main.py").is_file() and (p / "frontend/src/App.tsx").is_file():
            return p
        if (p / "eclipse-web-starter/backend/app/main.py").is_file():
            return p / "eclipse-web-starter"
        raise FileNotFoundError(f"Project root not found at {p}")

    cwd = Path.cwd().resolve()
    for base in (cwd, *cwd.parents):
        if (base / "backend/app/main.py").is_file() and (base / "frontend/src/App.tsx").is_file():
            return base
        if (base / "eclipse-web-starter/backend/app/main.py").is_file():
            return base / "eclipse-web-starter"
    raise FileNotFoundError("Could not find backend/app/main.py and frontend/src/App.tsx. Run from eclipse-web-starter or pass its path.")


def patch_files(root: Path) -> list[Path]:
    main_path = root / "backend/app/main.py"
    app_path = root / "frontend/src/App.tsx"
    api_path = root / "frontend/src/api.ts"
    for path in (main_path, app_path, api_path):
        if not path.is_file():
            raise FileNotFoundError(f"Required project file not found: {path}")

    main = main_path.read_text(encoding="utf-8")
    app = app_path.read_text(encoding="utf-8")
    api = api_path.read_text(encoding="utf-8")

    # Idempotence: all markers indicate the complete fix is already installed.
    if (
        "def parse_astronomical_date(value: str)" in main
        and "date: str = Field(min_length=10, max_length=13)" in main
        and "const calendarParts = dateToJulianCalendarParts(now);" in app
        and "const calendarParts = dateToJulianCalendarParts(instant);" in app
        and "const detailText = typeof detail === 'string'" in api
    ):
        print("The ancient-date API/calendar fix is already installed.")
        return []

    new_main = replace_exact(main, IMPORTS_OLD, IMPORTS_NEW, "main.py regex import")
    # Two request models use datetime.date, which cannot represent year -13000.
    if new_main.count(DATE_FIELD_OLD) != 2:
        raise RuntimeError(f"Preflight failed for main.py date fields: expected 2, found {new_main.count(DATE_FIELD_OLD)}.")
    new_main = new_main.replace(DATE_FIELD_OLD, DATE_FIELD_NEW)
    new_main = replace_exact(new_main, PATH_REQUEST_MARKER, PATH_REQUEST_REPLACEMENT, "astronomical date parser insertion")
    new_main = replace_exact(new_main, LOCAL_ROUTE_OLD, LOCAL_ROUTE_NEW, "local eclipse route date parsing")
    new_main = replace_exact(new_main, PATH_ROUTE_OLD, PATH_ROUTE_NEW, "eclipse path route date parsing")

    new_app = app
    new_app = replace_exact(new_app, PATH_FRONTEND_OLD, PATH_FRONTEND_NEW, "eclipse path calendar conversion")
    new_app = replace_exact(new_app, PATH_REQUEST_FRONTEND_OLD, PATH_REQUEST_FRONTEND_NEW, "eclipse path UTC fields")
    new_app = replace_exact(new_app, LOCAL_FRONTEND_OLD, LOCAL_FRONTEND_NEW, "local circumstances calendar conversion")

    new_api = replace_exact(api, API_POST_OLD, API_POST_NEW, "structured API error formatting")

    # Syntax-check Python before touching project files.
    compile(new_main, str(main_path), "exec")

    changed = []
    stamp = _datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    for path, content in ((main_path, new_main), (app_path, new_app), (api_path, new_api)):
        original = path.read_text(encoding="utf-8")
        if content == original:
            continue
        backup = path.with_name(f"{path.name}.bak-ancient-date-api-{stamp}")
        shutil.copy2(path, backup)
        path.write_text(content, encoding="utf-8")
        print(f"Updated: {path}")
        print(f"Backup:  {backup}")
        changed.append(path)
    return changed


def self_test() -> None:
    def parse_astronomical_date(value: str) -> tuple[int, int, int]:
        match = re.fullmatch(r"([+-]?\d{1,6})-(\d{2})-(\d{2})", value.strip())
        if not match:
            raise ValueError(value)
        year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
        gregorian = year > 1582
        leap = (year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)) if gregorian else (year % 4 == 0)
        mdays = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        if not -13200 <= year <= 17191 or not 1 <= month <= 12 or not 1 <= day <= mdays[month - 1]:
            raise ValueError(value)
        return year, month, day

    tests = {
        "-013000-10-10": (-13000, 10, 10),
        "-13000-10-10": (-13000, 10, 10),
        "0000-02-29": (0, 2, 29),
        "1582-12-31": (1582, 12, 31),
        "1583-01-01": (1583, 1, 1),
        "+017000-06-15": (17000, 6, 15),
        "2026-12-21": (2026, 12, 21),
    }
    for text, expected in tests.items():
        actual = parse_astronomical_date(text)
        if actual != expected:
            raise AssertionError((text, actual, expected))
    for invalid in ("-013000-02-30", "1583-02-29", "-15000-01-01", "not-a-date"):
        try:
            parse_astronomical_date(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Invalid date unexpectedly accepted: {invalid}")

    # The calendar helper's negative-JD shift must map the same absolute JD
    # back to the Julian-calendar date used by the legacy astronomical engine.
    def calendar_to_jd(y: int, m: int, d: int, h: float) -> float:
        yy, mm = y, m
        if mm <= 2:
            yy -= 1
            mm += 12
        return math.floor(365.25 * (yy + 4716)) + math.floor(30.6001 * (mm + 1)) + d - 1524.5 + h / 24

    jd = calendar_to_jd(-13000, 10, 10, 19 + 59 / 60 + 18 / 3600)
    needs_shift = jd + 0.5 < 0
    working = jd + 14_610_000 if needs_shift else jd
    z = math.floor(working + 0.5)
    frac = working + 0.5 - z
    a = z
    b = a + 1524
    c = math.floor((b - 122.1) / 365.25)
    dd = math.floor(365.25 * c)
    e = math.floor((b - dd) / 30.6001)
    day = b - dd - math.floor(30.6001 * e)
    month = e - 1 if e < 14 else e - 13
    year = (c - 4716) if month > 2 else (c - 4715)
    if needs_shift:
        year -= 40_000
    if (year, month, day) != (-13000, 10, 10):
        raise AssertionError((year, month, day))
    print("Self-test passed: signed astronomical dates, leap rules, and -13000-10-10 Julian-calendar round trip.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_root", nargs="?", help="Path to eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Run self-test without editing files")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    root = find_project_root(args.project_root)
    changed = patch_files(root)
    self_test()
    if changed:
        print("\nAncient-date local eclipse API fix applied. Rebuild the frontend and restart the Python backend.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
