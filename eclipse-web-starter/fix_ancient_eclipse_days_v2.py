from __future__ import annotations

import argparse
import shutil
import sys
import re
from datetime import datetime
from pathlib import Path


HELPERS = '''type JulianCalendarParts = {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
  second: number;
};

/**
 * Converts an astronomical Julian Day to the same hybrid calendar used by
 * the eclipse catalogue: Julian dates before 1582-10-15, Gregorian after.
 * For negative JD values it uses the same +14,610,000-day shift as C++/Python.
 */
function julianDayToCalendarParts(julianDay: number): JulianCalendarParts {
  const needsShift = julianDay + 0.5 < 0;
  const workingJd = needsShift ? julianDay + 14_610_000 : julianDay;
  const z = Math.floor(workingJd + 0.5);
  const fraction = (workingJd + 0.5) - z;

  let a = z;
  if (!needsShift && z >= 2_299_161) {
    const alpha = Math.floor((z - 1_867_216.25) / 36_524.25);
    a = z + 1 + alpha - Math.floor(alpha / 4);
  }

  const b = a + 1524;
  const c = Math.floor((b - 122.1) / 365.25);
  const d = Math.floor(365.25 * c);
  const e = Math.floor((b - d) / 30.6001);
  const day = b - d - Math.floor(30.6001 * e);
  const month = e < 14 ? e - 1 : e - 13;
  let year = month > 2 ? c - 4716 : c - 4715;
  if (needsShift) year -= 40_000;

  const secondsOfDay = Math.max(0, Math.min(86_399, Math.floor(fraction * 86_400 + 1e-7)));
  const hour = Math.floor(secondsOfDay / 3600);
  const minute = Math.floor((secondsOfDay % 3600) / 60);
  const second = secondsOfDay % 60;
  return { year, month, day, hour, minute, second };
}

function dateToJulianCalendarParts(value: Date): JulianCalendarParts {
  const julianDay = value.getTime() / 86_400_000 + 2_440_587.5;
  return julianDayToCalendarParts(julianDay);
}

/** Calendar date/time -> JD, matching backend/app/catalog.py::calendar_to_jd. */
function calendarDateToJulianDay(year: number, month: number, day: number, hour: number): number {
  let y = year;
  let m = month;
  if (m <= 2) {
    y -= 1;
    m += 12;
  }
  const gregorian = year > 1582 ||
    (year === 1582 && (month > 10 || (month === 10 && day >= 15)));
  let correction = 0;
  if (gregorian) {
    const a = Math.floor(y / 100);
    correction = 2 - a + Math.floor(a / 4);
  }
  return Math.floor(365.25 * (y + 4716)) +
    Math.floor(30.6001 * (m + 1)) + day + correction - 1524.5 + hour / 24;
}

/** Create Cesium time directly from the absolute UT Julian Day; never round-trip ancient dates through JS calendar fields. */
function cesiumJulianDateFromUt(julianDay: number): JulianDate {
  const dayNumber = Math.floor(julianDay + 0.5);
  const secondsOfDay = (julianDay + 0.5 - dayNumber) * 86_400;
  return new JulianDate(dayNumber, secondsOfDay, TimeStandard.UTC);
}

function formatCalendarYear(year: number): string {
  if (year >= 0 && year <= 9999) return String(year).padStart(4, '0');
  return `${year < 0 ? '-' : '+'}${String(Math.abs(year)).padStart(6, '0')}`;
}

function formatCalendarDate(parts: Pick<JulianCalendarParts, 'year' | 'month' | 'day'>): string {
  return `${formatCalendarYear(parts.year)}-${String(parts.month).padStart(2, '0')}-${String(parts.day).padStart(2, '0')}`;
}

function formatCalendarDateLabel(parts: Pick<JulianCalendarParts, 'year' | 'month' | 'day'>): string {
  const yearLabel = parts.year < 0 ? `${Math.abs(parts.year)} BC` : String(parts.year).padStart(4, '0');
  return `${String(parts.day).padStart(2, '0')}.${String(parts.month).padStart(2, '0')}.${yearLabel}`;
}

function formatCalendarDateTime(value: Date): string {
  const parts = dateToJulianCalendarParts(value);
  return `${formatCalendarDate(parts)} ${String(parts.hour).padStart(2, '0')}:${String(parts.minute).padStart(2, '0')}:${String(parts.second).padStart(2, '0')} UTC`;
}

'''

OLD_HUD = '''function formatHudDateTime(value: Date | null): { date: string; time: string } {
  if (!value || Number.isNaN(value.getTime())) return { date: '—', time: '—' };
  const year = value.getUTCFullYear();
  const yearText = year >= 0 && year <= 9999
    ? String(year).padStart(4, '0')
    : `${year < 0 ? '-' : '+'}${String(Math.abs(year)).padStart(6, '0')}`;
  const date = `${yearText}-${String(value.getUTCMonth() + 1).padStart(2, '0')}-${String(value.getUTCDate()).padStart(2, '0')}`;
  const time = `${String(value.getUTCHours()).padStart(2, '0')}:${String(value.getUTCMinutes()).padStart(2, '0')}:${String(value.getUTCSeconds()).padStart(2, '0')}`;
  return { date, time };
}'''

NEW_HUD = '''function formatHudDateTime(value: Date | null): { date: string; time: string } {
  if (!value || Number.isNaN(value.getTime())) return { date: '—', time: '—' };
  const parts = dateToJulianCalendarParts(value);
  const date = formatCalendarDate(parts);
  const time = `${String(parts.hour).padStart(2, '0')}:${String(parts.minute).padStart(2, '0')}:${String(parts.second).padStart(2, '0')}`;
  return { date, time };
}'''

OLD_SET_VIEWER_INSTANT = '''    const iso = instant.toISOString().replace('T', ' ').replace('.000Z', ' UTC');
    setSimulationTime(iso);
    setDate(`${String(instant.getUTCFullYear()).padStart(4, '0')}-${String(instant.getUTCMonth() + 1).padStart(2, '0')}-${String(instant.getUTCDate()).padStart(2, '0')}`);
    setHour(String(instant.getUTCHours()));
    setMinute(String(instant.getUTCMinutes()));
    setDayInput(String(instant.getUTCDate()).padStart(2, '0'));
    setMonthInput(String(instant.getUTCMonth() + 1).padStart(2, '0'));
    setYearInput(String(instant.getUTCFullYear()));
    setCalendarMonth(instant.getUTCMonth());
    setCalendarYear(instant.getUTCFullYear());'''

NEW_SET_VIEWER_INSTANT = '''    const calendarParts = dateToJulianCalendarParts(instant);
    setSimulationTime(formatCalendarDateTime(instant));
    setDate(calendarParts.year >= 1 && calendarParts.year <= 9999 ? formatCalendarDate(calendarParts) : '');
    setHour(String(calendarParts.hour));
    setMinute(String(calendarParts.minute));
    setDayInput(String(calendarParts.day).padStart(2, '0'));
    setMonthInput(String(calendarParts.month).padStart(2, '0'));
    setYearInput(String(calendarParts.year));
    setCalendarMonth(calendarParts.month - 1);
    setCalendarYear(calendarParts.year);'''

OLD_APPLY_DATE = '''    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const daysInMonth = validMonth ? [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1] : 0;
    if (!validYear || !validMonth || !Number.isInteger(day) || day < 1 || day > daysInMonth) {
      setTimeError('Enter a valid day, month and year.');
      return;
    }
    const utcTime = getUtcTime();
    if (!utcTime) {
      setTimeError('Enter a valid UTC time (HH:MM:SS).');
      return;
    }
    utcTime.setUTCFullYear(year, month - 1, day);
    if (utcTime.getUTCMonth() !== month - 1 || utcTime.getUTCDate() !== day) {
      setTimeError('The selected date is not valid.');
      return;
    }
    setTimeError('');
    setViewerInstant(utcTime, true);
  }, [yearInput, monthInput, dayInput, getUtcTime, setViewerInstant]);'''

NEW_APPLY_DATE = '''    const gregorian = year > 1582 ||
      (year === 1582 && (month > 10 || (month === 10 && day >= 15)));
    const leap = gregorian
      ? year % 400 === 0 || (year % 4 === 0 && year % 100 !== 0)
      : year % 4 === 0;
    const daysInMonth = validMonth ? [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1] : 0;
    if (!validYear || !validMonth || !Number.isInteger(day) || day < 1 || day > daysInMonth) {
      setTimeError('Enter a valid day, month and year.');
      return;
    }
    const utcHour = Number(timeUtcHour);
    const utcMinute = Number(timeUtcMinute);
    const utcSecond = Number(timeUtcSecond);
    if (![utcHour, utcMinute, utcSecond].every(Number.isInteger) || utcHour < 0 || utcHour > 23 || utcMinute < 0 || utcMinute > 59 || utcSecond < 0 || utcSecond > 59) {
      setTimeError('Enter a valid UTC time (HH:MM:SS).');
      return;
    }
    const decimalHour = utcHour + utcMinute / 60 + utcSecond / 3600;
    const julianDay = calendarDateToJulianDay(year, month, day, decimalHour);
    const utcInstant = new Date((julianDay - 2_440_587.5) * 86_400_000);
    if (Number.isNaN(utcInstant.getTime())) {
      setTimeError('The selected date is outside the supported simulation range.');
      return;
    }
    setTimeError('');
    setViewerInstant(utcInstant, true);
  }, [yearInput, monthInput, dayInput, timeUtcHour, timeUtcMinute, timeUtcSecond, setViewerInstant]);'''

OLD_OPEN_TIME = '''    const instant = JulianDate.toDate(viewer.clock.currentTime);
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    formatClockFields(instant, longitude);
    setDayInput(String(instant.getUTCDate()).padStart(2, '0'));
    setMonthInput(String(instant.getUTCMonth() + 1).padStart(2, '0'));
    setYearInput(String(instant.getUTCFullYear()));
    setCalendarMonth(instant.getUTCMonth());
    setCalendarYear(instant.getUTCFullYear());'''

NEW_OPEN_TIME = '''    const instant = JulianDate.toDate(viewer.clock.currentTime);
    const calendarParts = dateToJulianCalendarParts(instant);
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    formatClockFields(instant, longitude);
    setDayInput(String(calendarParts.day).padStart(2, '0'));
    setMonthInput(String(calendarParts.month).padStart(2, '0'));
    setYearInput(String(calendarParts.year));
    setCalendarMonth(calendarParts.month - 1);
    setCalendarYear(calendarParts.year);'''

OLD_TELEPORT = '''    // The city solver returns the local maximum as decimal UTC hours.
    const rawMaxUtcHour = Number.isFinite(city.max_utc_hour)
      ? city.max_utc_hour
      : event.hour_decimal_utc;
    const secondsOfDay = Math.round((((rawMaxUtcHour % 24) + 24) % 24) * 3600) % 86_400;
    const utcHour = Math.floor(secondsOfDay / 3600);
    const utcMinute = Math.floor((secondsOfDay % 3600) / 60);
    const utcSecond = secondsOfDay % 60;
    const eventDate = new Date(0);
    eventDate.setUTCFullYear(event.year, event.month - 1, event.day);
    eventDate.setUTCHours(utcHour, utcMinute, utcSecond, 0);

    currentViewer.clock.currentTime = JulianDate.fromDate(eventDate);
    currentViewer.clock.shouldAnimate = false;
    clockPlayingRef.current = false;
    setPlaying(false);
    if (event.year >= 1 && event.year <= 9999) {
      setDate(`${String(event.year).padStart(4, '0')}-${String(event.month).padStart(2, '0')}-${String(event.day).padStart(2, '0')}`);
    }
    setHour(String(utcHour));
    setMinute(String(utcMinute));

    const utcLabel = `${String(utcHour).padStart(2, '0')}:${String(utcMinute).padStart(2, '0')}:${String(utcSecond).padStart(2, '0')}`;
    const timeLabel = `${event.date_label} · ${utcLabel} UTC`;
    setSimulationTime(timeLabel);'''

NEW_TELEPORT = '''    // Use the event's absolute JD_UT. The event Y/M/D values are Julian-calendar
    // fields for ancient dates; JavaScript Date would reinterpret them as Gregorian.
    const rawMaxUtcHour = Number.isFinite(city.max_utc_hour)
      ? city.max_utc_hour
      : event.hour_decimal_utc;
    const targetHour = ((rawMaxUtcHour % 24) + 24) % 24;
    const rawDeltaHours = targetHour - event.hour_decimal_utc;
    const deltaHours = ((rawDeltaHours + 12) % 24 + 24) % 24 - 12;
    const eventJdUt = Number.isFinite(event.jd_ut)
      ? Number(event.jd_ut)
      : calendarDateToJulianDay(event.year, event.month, event.day, event.hour_decimal_utc);
    const targetJdUt = eventJdUt + deltaHours / 24;
    const targetCalendar = julianDayToCalendarParts(targetJdUt);
    const utcHour = targetCalendar.hour;
    const utcMinute = targetCalendar.minute;
    const utcSecond = targetCalendar.second;
    const eventJulianDate = cesiumJulianDateFromUt(targetJdUt);
    const eventDate = JulianDate.toDate(eventJulianDate);

    currentViewer.clock.currentTime = eventJulianDate;
    currentViewer.clock.shouldAnimate = false;
    clockPlayingRef.current = false;
    setPlaying(false);
    if (targetCalendar.year >= 1 && targetCalendar.year <= 9999) {
      setDate(formatCalendarDate(targetCalendar));
    }
    setHour(String(utcHour));
    setMinute(String(utcMinute));

    const utcLabel = `${String(utcHour).padStart(2, '0')}:${String(utcMinute).padStart(2, '0')}:${String(utcSecond).padStart(2, '0')}`;
    const timeLabel = `${formatCalendarDateLabel(targetCalendar)} · ${utcLabel} UTC`;
    setSimulationTime(timeLabel);'''

OLD_LUNAR_CAMERA = '''        year: event.year,
        month: event.month,
        day: event.day,
        hour: utcHour,
        minute: utcMinute,
        second: utcSecond,'''

NEW_LUNAR_CAMERA = '''        year: targetCalendar.year,
        month: targetCalendar.month,
        day: targetCalendar.day,
        hour: utcHour,
        minute: utcMinute,
        second: utcSecond,'''

OLD_REFRESH = '''      const ephemerisSampleTime = JulianDate.clone(currentViewer.clock.currentTime);
      const instant = JulianDate.toDate(ephemerisSampleTime);
      try {
        const sample = await calculateCelestialPositions({
          year: instant.getUTCFullYear(),
          month: instant.getUTCMonth() + 1,
          day: instant.getUTCDate(),
          hour: instant.getUTCHours(),'''

NEW_REFRESH = '''      const ephemerisSampleTime = JulianDate.clone(currentViewer.clock.currentTime);
      const instant = JulianDate.toDate(ephemerisSampleTime);
      const calendarParts = dateToJulianCalendarParts(instant);
      try {
        const sample = await calculateCelestialPositions({
          year: calendarParts.year,
          month: calendarParts.month,
          day: calendarParts.day,
          hour: instant.getUTCHours(),'''

OLD_TIMELAPSE_SAMPLE = '''        const exactSample = await calculateCelestialPositions({
          year: startTime.getUTCFullYear(),
          month: startTime.getUTCMonth() + 1,
          day: startTime.getUTCDate(),
          hour: startTime.getUTCHours(),'''

NEW_TIMELAPSE_SAMPLE = '''        const startCalendarParts = dateToJulianCalendarParts(startTime);
        const exactSample = await calculateCelestialPositions({
          year: startCalendarParts.year,
          month: startCalendarParts.month,
          day: startCalendarParts.day,
          hour: startTime.getUTCHours(),'''


def replace_exact(text: str, old: str, new: str, label: str, *, optional: bool = False) -> str:
    count = text.count(old)
    if count == 0 and optional:
        return text
    if count != 1:
        raise RuntimeError(f"Preflight failed for {label}: expected exactly 1 match, found {count}.")
    return text.replace(old, new, 1)


def find_project_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / "backend/app/catalog.py").is_file() and (candidate / "frontend/src/App.tsx").is_file():
            return candidate
        nested = candidate / "eclipse-web-starter"
        if (nested / "backend/app/catalog.py").is_file() and (nested / "frontend/src/App.tsx").is_file():
            return nested
    raise RuntimeError("Cannot find project root. Run this from eclipse-web-starter, frontend, or a subfolder.")


def patch_catalog(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    solar_start = text.find("def parse_solar_line(")
    lunar_start = text.find("def parse_lunar_line(")
    if solar_start < 0 or lunar_start < 0:
        raise RuntimeError("catalog.py does not contain the expected solar/lunar parser functions.")
    solar = text[solar_start:lunar_start]
    if '"jd_ut": jd_ut' not in solar:
        marker = '        "jd_tt": raw_jd_tt,\n'
        if solar.count(marker) != 1:
            raise RuntimeError("Could not locate the solar parser's jd_tt output field.")
        text = text[:solar_start] + solar.replace(marker, marker + '        "jd_ut": jd_ut,\n', 1) + text[lunar_start:]
    return text


def patch_types(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if "jd_ut?: number;" in text:
        return text
    marker = "  delta_t_seconds: number;\n"
    if text.count(marker) != 1:
        raise RuntimeError("Could not locate EclipseCatalogEvent.delta_t_seconds in types.ts.")
    return text.replace(marker, marker + "  /** Absolute Universal Time Julian Date; preserves ancient Julian-calendar events. */\n  jd_ut?: number;\n", 1)


def patch_app(path: Path) -> str:
    text = path.read_text(encoding="utf-8")

    # Cesium constructor needs TimeStandard.UTC.
    if "  TimeStandard," not in text:
        text = replace_exact(text, "  Transforms,\n  Viewer,", "  TimeStandard,\n  Transforms,\n  Viewer,", "Cesium TimeStandard import")

    if "function julianDayToCalendarParts(" not in text:
        text = replace_exact(text, "function formatHudDateTime(value: Date | null)", HELPERS + "function formatHudDateTime(value: Date | null)", "calendar helper insertion")

    if OLD_HUD in text:
        text = replace_exact(text, OLD_HUD, NEW_HUD, "HUD date formatter")
    elif NEW_HUD not in text:
        raise RuntimeError("Could not locate the expected HUD date formatter.")

    if OLD_SET_VIEWER_INSTANT in text:
        text = replace_exact(text, OLD_SET_VIEWER_INSTANT, NEW_SET_VIEWER_INSTANT, "setViewerInstant date fields")
    elif NEW_SET_VIEWER_INSTANT not in text:
        raise RuntimeError("Could not locate setViewerInstant date fields.")

    if OLD_APPLY_DATE in text:
        text = replace_exact(text, OLD_APPLY_DATE, NEW_APPLY_DATE, "manual date/time application")
    elif NEW_APPLY_DATE not in text:
        raise RuntimeError("Could not locate manual date/time application block.")

    if OLD_OPEN_TIME in text:
        text = replace_exact(text, OLD_OPEN_TIME, NEW_OPEN_TIME, "open time control date fields")
    elif NEW_OPEN_TIME not in text:
        raise RuntimeError("Could not locate openTimeControl date fields.")

    if OLD_TELEPORT in text:
        text = replace_exact(text, OLD_TELEPORT, NEW_TELEPORT, "eclipse teleport clock construction")
    elif NEW_TELEPORT not in text:
        # Also upgrade the earlier JD_UT patch, which still routed the instant
        # through JavaScript Date before passing it to Cesium.
        teleport_pattern = re.compile(
            r"    // The city solver returns the local maximum as decimal UTC hours\.\n"
            r"[\s\S]*?    setSimulationTime\(timeLabel\);"
        )
        text, count = teleport_pattern.subn(NEW_TELEPORT, text, count=1)
        if count != 1:
            raise RuntimeError("Could not locate the eclipse teleport block (original or previous patch version).")

    if OLD_LUNAR_CAMERA in text:
        text = replace_exact(text, OLD_LUNAR_CAMERA, NEW_LUNAR_CAMERA, "lunar camera date fields")
    elif NEW_LUNAR_CAMERA not in text:
        raise RuntimeError("Could not locate lunar camera date fields.")

    if OLD_REFRESH in text:
        text = replace_exact(text, OLD_REFRESH, NEW_REFRESH, "live celestial refresh date fields")
    elif NEW_REFRESH not in text:
        raise RuntimeError("Could not locate live celestial refresh date fields.")

    if OLD_TIMELAPSE_SAMPLE in text:
        text = replace_exact(text, OLD_TIMELAPSE_SAMPLE, NEW_TIMELAPSE_SAMPLE, "timelapse initial DE441 date fields")
    elif NEW_TIMELAPSE_SAMPLE not in text:
        raise RuntimeError("Could not locate timelapse initial sample date fields.")

    # Keep displayed simulation time in the same Julian/Gregorian calendar as the catalogue.
    replacements = {
        "JulianDate.toDate(current.clock.currentTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC')": "formatCalendarDateTime(JulianDate.toDate(current.clock.currentTime))",
        "JulianDate.toDate(viewer.clock.currentTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC')": "formatCalendarDateTime(JulianDate.toDate(viewer.clock.currentTime))",
        "JulianDate.toDate(activeSession.previousClockTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC')": "formatCalendarDateTime(JulianDate.toDate(activeSession.previousClockTime))",
        "JulianDate.toDate(snapshot.clockTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC')": "formatCalendarDateTime(JulianDate.toDate(snapshot.clockTime))",
        "startTime.toISOString().replace('T', ' ').replace('.000Z', ' UTC')": "formatCalendarDateTime(startTime)",
        "instant.toISOString().replace('T', ' ').replace('.000Z', ' UTC')": "formatCalendarDateTime(instant)",
        "JulianDate.toDate(viewer.clock.currentTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC')}`);": "formatCalendarDateTime(JulianDate.toDate(viewer.clock.currentTime))}`);",
    }
    for old, new in replacements.items():
        if old in text:
            text = text.replace(old, new)

    # Explicitly avoid Date.toISOString for the event-time HUD; other ISO uses are API/export formats.
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix ancient eclipse date/calendar handling in the Cesium frontend and catalog API.")
    parser.add_argument("--project-root", type=Path, help="Path to eclipse-web-starter (auto-detected when omitted).")
    args = parser.parse_args()

    root = args.project_root.resolve() if args.project_root else find_project_root(Path.cwd().resolve())
    paths = {
        root / "backend/app/catalog.py": patch_catalog,
        root / "frontend/src/components/eclipse-catalog/types.ts": patch_types,
        root / "frontend/src/App.tsx": patch_app,
    }
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise RuntimeError("Missing expected source file(s):\n" + "\n".join(missing))

    # Preflight every transformation before writing any file.
    updated = {path: transform(path) for path, transform in paths.items()}
    changed = [path for path, value in updated.items() if path.read_text(encoding="utf-8") != value]
    if not changed:
        print("Ancient-eclipse Julian-date correction is already installed.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for path in changed:
        backup = path.with_name(path.name + f".bak-ancient-eclipse-{stamp}")
        shutil.copy2(path, backup)
    for path in changed:
        path.write_text(updated[path], encoding="utf-8")

    print("Ancient-eclipse date correction installed.")
    print(f"Project: {root}")
    for path in changed:
        print(f"UPDATED: {path.relative_to(root)}")
        print(f"BACKUP:  {path.name}.bak-ancient-eclipse-{stamp}")
    print("Next: run `npm run build` in frontend and the backend tests/health check.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
