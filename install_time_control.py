#!/usr/bin/env python3
"""
Install the Unreal-inspired Time Control panel into Eclipse Simulator.

Run from:
  Proiect_Eclipsa_desktop/
or:
  eclipse-web-starter/

This script updates frontend/src/App.tsx and frontend/src/simulator-menus.css.
It creates backups outside the repository before writing either file.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one matching source block, found {count}. "
            "No project files have been modified."
        )
    return source.replace(old, new, 1)


def locate_frontend_root() -> Path:
    candidates = [
        Path.cwd(),
        Path.cwd() / "eclipse-web-starter",
        Path(__file__).resolve().parent,
        Path(__file__).resolve().parent / "eclipse-web-starter",
    ]
    for candidate in candidates:
        if (
            candidate / "frontend/src/App.tsx"
        ).is_file() and (
            candidate / "frontend/src/simulator-menus.css"
        ).is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate frontend/src/App.tsx. Run from Proiect_Eclipsa_desktop "
        "or eclipse-web-starter."
    )


def main() -> int:
    web_root = locate_frontend_root()
    app_path = web_root / "frontend/src/App.tsx"
    css_path = web_root / "frontend/src/simulator-menus.css"

    app = app_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")

    if "const openTimeControl = useCallback(" in app or "time-control-panel" in css:
        print("Time Control appears to be installed already. No files changed.")
        return 0

    # Hook state.
    app = replace_once(
        app,
        "  const [activeMainMenuEntry, setActiveMainMenuEntry] = useState('catalog');",
        """  const [activeMainMenuEntry, setActiveMainMenuEntry] = useState('catalog');
  const [timeControlOpen, setTimeControlOpen] = useState(false);
  const [dayInput, setDayInput] = useState('12');
  const [monthInput, setMonthInput] = useState('08');
  const [yearInput, setYearInput] = useState('2026');
  const [calendarMonth, setCalendarMonth] = useState(7);
  const [calendarYear, setCalendarYear] = useState(2026);
  const [timeLocalHour, setTimeLocalHour] = useState('12');
  const [timeLocalMinute, setTimeLocalMinute] = useState('00');
  const [timeLocalSecond, setTimeLocalSecond] = useState('00');
  const [timeUtcHour, setTimeUtcHour] = useState('12');
  const [timeUtcMinute, setTimeUtcMinute] = useState('00');
  const [timeUtcSecond, setTimeUtcSecond] = useState('00');
  const [timeOffsetLabel, setTimeOffsetLabel] = useState('UTC+00:00:00');
  const [timeSpeedInput, setTimeSpeedInput] = useState('300');
  const [timeDirection, setTimeDirection] = useState<'forward' | 'reverse' | 'pause'>('pause');
  const [timeError, setTimeError] = useState('');""",
        "Time Control state",
    )

    # Read functions before the menu callback, so it can safely depend on openTimeControl.
    menu_regex = None
    import re
    menu_regex = re.compile(
        r"  const selectMainMenuEntry = useCallback\(\(entry: MainMenuEntry\) => \{[\s\S]*?\n  \}, \[\]\);\n\n"
    )
    menu_matches = list(menu_regex.finditer(app))
    if len(menu_matches) != 1:
        raise RuntimeError(
            "Could not isolate selectMainMenuEntry. No project files have been modified."
        )
    old_menu_callback = menu_matches[0].group(0)
    app = app.replace(old_menu_callback, "", 1)

    time_callbacks = """  const formatClockFields = useCallback((instant: Date, longitude: number) => {
    const solarOffsetSeconds = Math.round(longitude * 240);
    const solarDate = new Date(instant.getTime() + solarOffsetSeconds * 1000);
    setTimeUtcHour(String(instant.getUTCHours()).padStart(2, '0'));
    setTimeUtcMinute(String(instant.getUTCMinutes()).padStart(2, '0'));
    setTimeUtcSecond(String(instant.getUTCSeconds()).padStart(2, '0'));
    setTimeLocalHour(String(solarDate.getUTCHours()).padStart(2, '0'));
    setTimeLocalMinute(String(solarDate.getUTCMinutes()).padStart(2, '0'));
    setTimeLocalSecond(String(solarDate.getUTCSeconds()).padStart(2, '0'));
    const absOffset = Math.abs(solarOffsetSeconds);
    const sign = solarOffsetSeconds >= 0 ? '+' : '-';
    const hh = Math.floor(absOffset / 3600);
    const mm = Math.floor((absOffset % 3600) / 60);
    const ss = absOffset % 60;
    setTimeOffsetLabel(`UTC${sign}${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')} · MEAN SOLAR OFFSET`);
  }, []);

  const setViewerInstant = useCallback((instant: Date, pauseAfterApply = true) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed() || Number.isNaN(instant.getTime())) return false;
    viewer.clock.currentTime = JulianDate.fromDate(instant);
    if (pauseAfterApply) {
      viewer.clock.multiplier = 0;
      viewer.clock.shouldAnimate = false;
      clockPlayingRef.current = false;
      setPlaying(false);
      setTimeDirection('pause');
    }
    const iso = instant.toISOString().replace('T', ' ').replace('.000Z', ' UTC');
    setSimulationTime(iso);
    setDate(`${String(instant.getUTCFullYear()).padStart(4, '0')}-${String(instant.getUTCMonth() + 1).padStart(2, '0')}-${String(instant.getUTCDate()).padStart(2, '0')}`);
    setHour(String(instant.getUTCHours()));
    setMinute(String(instant.getUTCMinutes()));
    setDayInput(String(instant.getUTCDate()).padStart(2, '0'));
    setMonthInput(String(instant.getUTCMonth() + 1).padStart(2, '0'));
    setYearInput(String(instant.getUTCFullYear()));
    setCalendarMonth(instant.getUTCMonth());
    setCalendarYear(instant.getUTCFullYear());
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    formatClockFields(instant, longitude);
    viewer.scene.requestRender();
    return true;
  }, [formatClockFields, droneTelemetry.longitude]);

  const getCurrentViewerDate = useCallback(() => {
    const viewer = viewerRef.current;
    return viewer && !viewer.isDestroyed() ? JulianDate.toDate(viewer.clock.currentTime) : null;
  }, []);

  const getLocalSolarTime = useCallback(() => {
    const h = Number(timeLocalHour), m = Number(timeLocalMinute), s = Number(timeLocalSecond);
    if (![h, m, s].every(Number.isInteger) || h < 0 || h > 23 || m < 0 || m > 59 || s < 0 || s > 59) return null;
    const current = getCurrentViewerDate();
    if (!current) return null;
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    const offsetSeconds = Math.round(longitude * 240);
    const solarSeconds = h * 3600 + m * 60 + s;
    const utcSeconds = ((solarSeconds - offsetSeconds) % 86400 + 86400) % 86400;
    const target = new Date(current);
    target.setUTCHours(Math.floor(utcSeconds / 3600), Math.floor((utcSeconds % 3600) / 60), utcSeconds % 60, 0);
    return target;
  }, [timeLocalHour, timeLocalMinute, timeLocalSecond, droneTelemetry.longitude, getCurrentViewerDate]);

  const getUtcTime = useCallback(() => {
    const h = Number(timeUtcHour), m = Number(timeUtcMinute), s = Number(timeUtcSecond);
    if (![h, m, s].every(Number.isInteger) || h < 0 || h > 23 || m < 0 || m > 59 || s < 0 || s > 59) return null;
    const current = getCurrentViewerDate();
    if (!current) return null;
    current.setUTCHours(h, m, s, 0);
    return current;
  }, [timeUtcHour, timeUtcMinute, timeUtcSecond, getCurrentViewerDate]);

  const applyDateTime = useCallback(() => {
    const year = Number(yearInput), month = Number(monthInput), day = Number(dayInput);
    const validYear = Number.isInteger(year) && year >= -13000 && year <= 17000;
    const validMonth = Number.isInteger(month) && month >= 1 && month <= 12;
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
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
  }, [yearInput, monthInput, dayInput, getUtcTime, setViewerInstant]);

  const changeTimeOfDay = useCallback((source: 'utc' | 'solar') => {
    const target = source === 'utc' ? getUtcTime() : getLocalSolarTime();
    if (!target) {
      setTimeError(source === 'utc' ? 'Enter a valid UTC time (HH:MM:SS).' : 'Enter a valid solar time (HH:MM:SS).');
      return;
    }
    setTimeError('');
    setViewerInstant(target, true);
  }, [getUtcTime, getLocalSolarTime, setViewerInstant]);

  const setClockSpeed = useCallback((direction: 'forward' | 'reverse' | 'pause', magnitudeOverride?: number) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    if (direction === 'pause') {
      viewer.clock.multiplier = 0;
      viewer.clock.shouldAnimate = false;
      clockPlayingRef.current = false;
      setPlaying(false);
      setTimeDirection('pause');
      return;
    }
    const raw = magnitudeOverride ?? Math.abs(Number(timeSpeedInput));
    const magnitude = Number.isFinite(raw) && raw > 0 ? Math.min(1_000_000, Math.max(0.01, raw)) : 1;
    const signed = direction === 'reverse' ? -magnitude : magnitude;
    viewer.clock.multiplier = signed;
    viewer.clock.shouldAnimate = true;
    clockPlayingRef.current = true;
    setPlaying(true);
    setTimeDirection(direction);
    setTimeSpeedInput(String(magnitude));
  }, [timeSpeedInput]);

  const changeSpeedFactor = useCallback((factor: 0.5 | 2) => {
    const raw = Number(timeSpeedInput);
    const current = Number.isFinite(raw) && raw > 0 ? raw : 1;
    const next = current * factor;
    setTimeSpeedInput(String(next));
    if (timeDirection !== 'pause') setClockSpeed(timeDirection, next);
  }, [timeSpeedInput, timeDirection, setClockSpeed]);

  const openTimeControl = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setTimeError('The astronomical clock is not ready yet.');
      return;
    }
    const instant = JulianDate.toDate(viewer.clock.currentTime);
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    formatClockFields(instant, longitude);
    setDayInput(String(instant.getUTCDate()).padStart(2, '0'));
    setMonthInput(String(instant.getUTCMonth() + 1).padStart(2, '0'));
    setYearInput(String(instant.getUTCFullYear()));
    setCalendarMonth(instant.getUTCMonth());
    setCalendarYear(instant.getUTCFullYear());
    const speed = viewer.clock.shouldAnimate ? viewer.clock.multiplier : 0;
    setTimeDirection(speed < 0 ? 'reverse' : speed > 0 ? 'forward' : 'pause');
    setTimeSpeedInput(String(Math.abs(speed || 1)));
    setActiveMainMenuEntry('time');
    setTimeControlOpen(true);
    setMainMenuOpen(false);
    setTimeError('');
  }, [formatClockFields, droneTelemetry.longitude]);

  const moveCalendarMonth = useCallback((delta: -1 | 1) => {
    const next = new Date(Date.UTC(calendarYear, calendarMonth + delta, 1));
    setCalendarMonth(next.getUTCMonth());
    setCalendarYear(next.getUTCFullYear());
  }, [calendarYear, calendarMonth]);

  const selectCalendarDay = useCallback((day: number) => {
    setDayInput(String(day).padStart(2, '0'));
    setMonthInput(String(calendarMonth + 1).padStart(2, '0'));
    setYearInput(String(calendarYear));
  }, [calendarMonth, calendarYear]);

"""
    app = replace_once(
        app,
        "  const refreshLocalCircumstances = useCallback(async () => {",
        time_callbacks + "  const refreshLocalCircumstances = useCallback(async () => {",
        "Insert Time Control callbacks",
    )

    # Put the menu callback after openTimeControl to avoid referencing a const before initialization.
    menu_callback = """  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {
    setActiveMainMenuEntry(entry.id);
    setMainMenuOpen(false);
    if (entry.id === 'catalog') {
      setLocalCircumstancesOpen(false);
      setTimeControlOpen(false);
      setEclipseCalculatorOpen(false);
      setEclipsePanelOpen(true);
      setMapNotice('');
      return;
    }
    if (entry.id === 'time') {
      openTimeControl();
      return;
    }
    if (entry.id === 'exit') {
      setMapNotice('Close this browser tab to exit the web application.');
      return;
    }
    setMapNotice(`${entry.label} is listed in the original simulator menu. Its dedicated web controls have not been ported yet.`);
  }, [openTimeControl]);

"""
    # No previous callback remains, so insert the new callback at the top of the next UI-related callbacks.
    app = replace_once(
        app,
        "  const refreshLocalCircumstances = useCallback(async () => {",
        menu_callback + "  const refreshLocalCircumstances = useCallback(async () => {",
        "Insert Time Control menu callback",
    )

    # Existing toolbar Play/Pause should use the same signed time speed.
    app = replace_once(
        app,
        """  const togglePlay = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    const next = !viewer.clock.shouldAnimate;
    viewer.clock.multiplier = SIMULATION_RATE;
    viewer.clock.shouldAnimate = next;
    clockPlayingRef.current = next;
    setPlaying(next);
  }, []);""",
        """  const togglePlay = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    if (viewer.clock.shouldAnimate) setClockSpeed('pause');
    else setClockSpeed('forward');
  }, [setClockSpeed]);""",
        "Synchronize toolbar playback",
    )

    panel_jsx = """      {timeControlOpen && (
        <aside className="time-control-panel" role="dialog" aria-label="Time control">
          <header className="time-control-header">
            <div>
              <span className="time-control-kicker">ASTRONOMICAL SIMULATION</span>
              <h2>TIME CONTROL</h2>
              <p>Calendar · UTC / Solar time · Playback speed</p>
            </div>
            <button type="button" className="time-control-close" onClick={() => setTimeControlOpen(false)} aria-label="Close time control">×</button>
          </header>
          <div className="time-control-content">
            <section className="time-control-card">
              <div className="time-control-section-title"><span>01</span> ASTRONOMICAL CALENDAR</div>
              <div className="time-calendar-heading">
                <button type="button" onClick={() => moveCalendarMonth(-1)} aria-label="Previous month">‹</button>
                <strong>{new Intl.DateTimeFormat('en', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(Date.UTC(calendarYear, calendarMonth, 1)))}</strong>
                <button type="button" onClick={() => moveCalendarMonth(1)} aria-label="Next month">›</button>
              </div>
              <div className="time-calendar-grid">
                {['MO','TU','WE','TH','FR','SA','SU'].map((day) => <span className="time-calendar-weekday" key={day}>{day}</span>)}
                {Array.from({length: new Date(Date.UTC(calendarYear, calendarMonth, 1)).getUTCDay() === 0 ? 6 : new Date(Date.UTC(calendarYear, calendarMonth, 1)).getUTCDay() - 1}, (_,i) => <span className="time-calendar-empty" key={`blank-${i}`}/>)}
                {Array.from({length: new Date(Date.UTC(calendarYear, calendarMonth + 1, 0)).getUTCDate()}, (_,i) => {
                  const day = i + 1;
                  const selected = Number(dayInput) === day && Number(monthInput) === calendarMonth + 1 && Number(yearInput) === calendarYear;
                  return <button type="button" key={day} className={selected ? 'selected' : ''} onClick={() => selectCalendarDay(day)}>{day}</button>;
                })}
              </div>
              <div className="time-date-inputs">
                <label>DAY<input value={dayInput} onChange={(e) => setDayInput(e.target.value)} inputMode="numeric"/></label>
                <label>MONTH<input value={monthInput} onChange={(e) => setMonthInput(e.target.value)} inputMode="numeric"/></label>
                <label>YEAR<input value={yearInput} onChange={(e) => setYearInput(e.target.value)} inputMode="numeric"/></label>
              </div>
            </section>
            <section className="time-control-card">
              <div className="time-control-section-title"><span>02</span> DUAL TIME · UTC & SOLAR</div>
              <div className="time-control-time-grid">
                <div className="time-control-time-column">
                  <div className="time-control-field-title">TIME (UTC)</div>
                  <div className="time-control-clock-inputs">
                    <input aria-label="UTC hour" inputMode="numeric" value={timeUtcHour} onChange={(e) => setTimeUtcHour(e.target.value)}/>
                    <b>:</b><input aria-label="UTC minute" inputMode="numeric" value={timeUtcMinute} onChange={(e) => setTimeUtcMinute(e.target.value)}/>
                    <b>:</b><input aria-label="UTC second" inputMode="numeric" value={timeUtcSecond} onChange={(e) => setTimeUtcSecond(e.target.value)}/>
                  </div>
                  <button type="button" className="time-control-apply-utc" onClick={() => changeTimeOfDay('utc')}>APPLY UTC TIME</button>
                </div>
                <div className="time-control-time-column">
                  <div className="time-control-field-title">TIME (SOLAR)</div>
                  <div className="time-control-clock-inputs">
                    <input aria-label="Solar hour" inputMode="numeric" value={timeLocalHour} onChange={(e) => setTimeLocalHour(e.target.value)}/>
                    <b>:</b><input aria-label="Solar minute" inputMode="numeric" value={timeLocalMinute} onChange={(e) => setTimeLocalMinute(e.target.value)}/>
                    <b>:</b><input aria-label="Solar second" inputMode="numeric" value={timeLocalSecond} onChange={(e) => setTimeLocalSecond(e.target.value)}/>
                  </div>
                  <button type="button" className="time-control-apply-local" onClick={() => changeTimeOfDay('solar')}>APPLY SOLAR TIME</button>
                </div>
              </div>
              <div className="time-control-offset">{timeOffsetLabel} · LONGITUDE {droneTelemetry.longitude.toFixed(4)}°</div>
              <p className="time-control-note">Solar time is mean solar time derived from observer longitude (15° = 1 hour); it is not civil time or daylight-saving time.</p>
              <button type="button" className="time-control-apply-date" onClick={applyDateTime}>APPLY DATE AND TIME</button>
            </section>
            <section className="time-control-card">
              <div className="time-control-section-title"><span>03</span> TIME SPEED & PLAYBACK</div>
              <div className="time-speed-control-row">
                <button type="button" onClick={() => changeSpeedFactor(0.5)}>÷ 2</button>
                <label><span>TIME MULTIPLIER</span><input value={timeSpeedInput} inputMode="decimal" onChange={(e) => setTimeSpeedInput(e.target.value)} onBlur={() => {
                  const v = Number(timeSpeedInput);
                  if (!Number.isFinite(v) || v <= 0) setTimeSpeedInput('1');
                }}/></label>
                <button type="button" onClick={() => changeSpeedFactor(2)}>× 2</button>
              </div>
              <div className="time-control-playback">
                <button type="button" className={timeDirection === 'reverse' ? 'active reverse' : ''} onClick={() => setClockSpeed('reverse')}>‹‹ REV</button>
                <button type="button" className={timeDirection === 'pause' ? 'active pause' : ''} onClick={() => setClockSpeed('pause')}>Ⅱ PAUSE</button>
                <button type="button" className={timeDirection === 'forward' ? 'active forward' : ''} onClick={() => setClockSpeed('forward')}>PLAY ››</button>
              </div>
              <div className="time-control-current"><span>CURRENT SIMULATION TIME</span><strong>{simulationTime}</strong></div>
            </section>
            {timeError && <div className="time-control-error" role="alert">{timeError}</div>}
          </div>
          <footer className="time-control-footer"><span>CESIUM CLOCK · UTC EPOCH · MEAN SOLAR OFFSET</span><button type="button" onClick={() => setTimeControlOpen(false)}>CLOSE</button></footer>
        </aside>
      )}

"""
    app = replace_once(app, "      {localCircumstancesOpen && (", panel_jsx + "      {localCircumstancesOpen && (", "Time Control JSX")

    css += """

/* Time Control: calendar, dual clocks and reversible simulation playback. */
.time-control-panel {
  position: absolute; z-index: 18; top: 50%; left: 50%; display: flex; flex-direction: column;
  width: min(520px, calc(100vw - 32px)); max-height: calc(100dvh - 38px);
  transform: translate(-50%, -50%); overflow: hidden; border: 1px solid rgba(126,166,199,.62);
  border-radius: 5px; background: rgba(15,22,32,.97); color: #eef4fa;
  box-shadow: 0 22px 65px rgba(0,0,0,.58); backdrop-filter: blur(13px); font-family: 'DM Sans',sans-serif;
}
.time-control-header {
  min-height: 67px; display: flex; align-items: flex-start; justify-content: space-between; gap: 14px;
  padding: 14px 17px 11px; border-bottom: 1px solid rgba(155,190,218,.22);
  background: linear-gradient(110deg,rgba(28,55,80,.92),rgba(20,29,43,.96));
}
.time-control-kicker { color: #79b7d8; font: 800 8px ui-monospace,monospace; letter-spacing: .16em; }
.time-control-header h2 { margin: 4px 0 2px; font-size: 17px; font-weight: 850; letter-spacing: .06em; }
.time-control-header p { margin: 0; color: #94a8b8; font-size: 9px; }
.time-control-close { width: 29px; min-width: 29px; height: 29px; border: 1px solid #86434a; border-radius: 3px; background: #9e252d; color: white; font: 800 19px/1 Arial; cursor: pointer; }
.time-control-content { min-height: 0; flex: 1 1 auto; overflow-y: auto; padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; scrollbar-width: thin; scrollbar-color: #536b81 #111a24; }
.time-control-card { padding: 11px 12px; border: 1px solid rgba(119,151,177,.25); border-radius: 4px; background: rgba(31,40,52,.76); }
.time-control-section-title { display: flex; align-items: center; gap: 9px; margin-bottom: 9px; color: #e4edf4; font: 800 9px ui-monospace,monospace; letter-spacing: .08em; }
.time-control-section-title span { display: grid; place-items: center; width: 19px; height: 19px; border-radius: 3px; background: #24465d; color: #82c9e8; font-size: 8px; }
.time-calendar-heading { display: flex; align-items: center; justify-content: space-between; padding: 0 3px 8px; }
.time-calendar-heading strong { color: #dce8f1; font: 800 12px ui-monospace,monospace; }
.time-calendar-heading button { width: 27px; height: 25px; border: 1px solid #40566b; border-radius: 3px; background: #172635; color: #c9e3f2; font-size: 18px; line-height: 1; cursor: pointer; }
.time-calendar-grid { display: grid; grid-template-columns: repeat(7,minmax(0,1fr)); gap: 3px; }
.time-calendar-weekday { padding: 4px 0; color: #7d94a6; text-align: center; font: 800 8px ui-monospace,monospace; }
.time-calendar-grid button { min-height: 26px; border: 1px solid transparent; border-radius: 3px; background: rgba(9,16,24,.55); color: #c9d6df; cursor: pointer; font: 10px ui-monospace,monospace; }
.time-calendar-grid button:hover { border-color: #568ba8; background: #1d3b50; }
.time-calendar-grid button.selected { border-color: #69c5df; background: #275b73; color: white; font-weight: 900; }
.time-calendar-empty { min-height: 26px; }
.time-date-inputs { display: grid; grid-template-columns: 1fr 1fr 1.5fr; gap: 7px; margin-top: 9px; }
.time-date-inputs label { display: flex; flex-direction: column; gap: 4px; color: #8ca1b1; font: 800 7px ui-monospace,monospace; letter-spacing: .08em; }
.time-date-inputs input,.time-control-clock-inputs input,.time-speed-control input { min-width: 0; height: 31px; border: 1px solid #3b4b5a; border-radius: 3px; background: #101923; color: #f0f5f8; padding: 0 7px; text-align: center; font: 700 12px ui-monospace,monospace; }
.time-control-time-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 9px; }
.time-control-time-column { padding: 9px; border: 1px solid rgba(125,155,178,.18); border-radius: 3px; background: rgba(7,14,22,.35); }
.time-control-field-title { margin-bottom: 6px; color: #96a9b9; font: 800 8px ui-monospace,monospace; letter-spacing: .1em; }
.time-control-clock-inputs { display: grid; grid-template-columns: 1fr 7px 1fr 7px 1fr; align-items: center; gap: 3px; }
.time-control-clock-inputs input { width: 100%; padding: 0 2px; font-size: 15px; }
.time-control-clock-inputs b { color: #7d96a9; text-align: center; }
.time-control-time-column button,.time-control-apply-date { width: 100%; min-height: 29px; margin-top: 7px; border: 1px solid #3d6784; border-radius: 3px; background: #24445b; color: #dcedf6; cursor: pointer; font: 800 7px ui-monospace,monospace; letter-spacing: .04em; }
.time-control-apply-local { background: #4a3c22 !important; border-color: #8d7442 !important; }
.time-control-apply-utc { background: #1d4353 !important; border-color: #367d93 !important; }
.time-control-offset { margin-top: 8px; color: #75c4d2; font: 800 7px ui-monospace,monospace; letter-spacing: .04em; }
.time-control-note { margin: 5px 0 0; color: #7f909c; font-size: 8px; line-height: 1.4; }
.time-control-apply-date { min-height: 32px; margin-top: 9px; background: #244e76; border-color: #3b79a5; }
.time-speed-control-row { display: grid; grid-template-columns: 54px minmax(0,1fr) 54px; gap: 7px; align-items: center; }
.time-speed-control-row > button { min-height: 32px; border: 1px solid #465666; border-radius: 3px; background: #222b35; color: #dce9f1; cursor: pointer; font: 900 12px ui-monospace,monospace; }
.time-speed-control-row label { display: flex; flex-direction: column; gap: 4px; color: #8fa3b3; font: 800 7px ui-monospace,monospace; }
.time-speed-control-row input { width: 100%; height: 32px; text-align: center; }
.time-control-playback { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 5px; margin-top: 9px; }
.time-control-playback button { min-height: 34px; border: 1px solid #47515c; border-radius: 3px; background: #282f37; color: #dce7ed; cursor: pointer; font: 800 9px ui-monospace,monospace; }
.time-control-playback button.active.reverse { background: #75551f; border-color: #b28a37; }
.time-control-playback button.active.pause { background: #792d35; border-color: #b34a55; }
.time-control-playback button.active.forward { background: #24633f; border-color: #3da96a; }
.time-control-current { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 8px; padding: 8px; border-radius: 3px; background: rgba(7,14,22,.55); }
.time-control-current span { color: #768c9e; font: 800 7px ui-monospace,monospace; }
.time-control-current strong { color: #67d5e8; font: 800 9px ui-monospace,monospace; }
.time-control-error { padding: 8px 10px; border: 1px solid #84434a; border-radius: 3px; background: rgba(105,28,37,.22); color: #ffb6bc; font: 8px ui-monospace,monospace; }
.time-control-footer { min-height: 39px; display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 6px 12px; border-top: 1px solid rgba(155,190,218,.18); background: #111b26; }
.time-control-footer span { color: #647d90; font: 6px ui-monospace,monospace; letter-spacing: .08em; }
.time-control-footer button { min-width: 78px; min-height: 28px; border: 1px solid #438565; border-radius: 3px; background: #275b42; color: white; font: 800 7px ui-monospace,monospace; cursor: pointer; }
@media (max-width: 600px) {
  .time-control-panel { width: calc(100vw - 14px); max-height: calc(100dvh - 14px); }
  .time-control-time-grid { grid-template-columns: 1fr; }
  .time-control-current { align-items: flex-start; flex-direction: column; }
}
"""

    sanity = [
        "timeControlOpen" in app,
        "const formatClockFields" in app,
        "const applyDateTime" in app,
        "const changeTimeOfDay" in app,
        "const setClockSpeed" in app,
        "const openTimeControl" in app,
        "const moveCalendarMonth" in app,
        "if (entry.id === 'time')" in app,
        'className="time-control-panel"' in app,
        ".time-control-panel" in css,
        app.count("const selectMainMenuEntry = useCallback") == 1,
    ]
    if not all(sanity):
        raise RuntimeError("Sanity checks failed: " + repr(sanity) + ". No project files have been modified.")

    # The script writes only after all transformations have succeeded.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = Path.home() / ".eclipse-simulator-backups" / f"time-control-{stamp}"
    for path in (app_path, css_path):
        target = backup_root / path.relative_to(web_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)

    app_path.write_text(app, encoding="utf-8")
    css_path.write_text(css, encoding="utf-8")

    print("Time Control installed.")
    print(f"Frontend root: {web_root}")
    print(f"Backups: {backup_root}")
    print("Updated:")
    print("  - frontend/src/App.tsx")
    print("  - frontend/src/simulator-menus.css")
    print()
    print("Next: cd frontend && npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
