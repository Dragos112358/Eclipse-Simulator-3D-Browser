#!/usr/bin/env python3
"""Install the V57 Stellarium-style playback dock and eclipse contact timeline.

Targets the Eclipse Simulator 3D Browser workspace. The script patches only:
  frontend/src/App.tsx
  frontend/src/components/eclipse-catalog/types.ts
  frontend/src/simulator-menus.css

Backups are written outside the repository. No backend changes are required:
the current API already exposes local solar contacts, and the lunar catalogue
contains the signed contact offsets relative to greatest eclipse.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import sys

APP_STATE_ANCHOR = "  const [localCircumstancesResult, setLocalCircumstancesResult] = useState<EclipseResult | null>(null);"
APP_RESULT_ANCHOR = "      setResult(localResult);\n\n      if (viewer && !viewer.isDestroyed()) {"
APP_CALC_START_ANCHOR = "  const runEclipseCalculation = async () => {\n    const requestId = ++requestIdRef.current;\n    setBusy(true);\n    setError('');\n    setMapNotice('');\n    setResult(null);"
APP_CITY_ANCHOR = "    const ticket = ++cityTeleportRequestIdRef.current;\n\n    // Re-anchor the local camera frame at the selected city and stop all drift."
APP_JD_HELPER_ANCHOR = "function cesiumJulianDateFromUt(julianDay: number): JulianDate {"
APP_UI_ANCHOR = "      {timeControlOpen && ("
TYPE_ANCHOR = "  /** Original lunar-catalogue U3-U2 duration, in minutes (totality only). */"

APP_STATE_PATCH = r'''  const [localCircumstancesResult, setLocalCircumstancesResult] = useState<EclipseResult | null>(null);
  // ECLIPSE_TIMELINE_STATE_V57: exact UTC contact instants, represented as UT Julian Days.
  const [eclipseTimeline, setEclipseTimeline] = useState<{
    title: string;
    kind: 'solar' | 'lunar';
    markers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }>;
  } | null>(null);'''

APP_JD_HELPER_PATCH = r'''/** ECLIPSE_TIMELINE_V57_UTC_PARSER
 * Parse the backend's signed/extended ISO UTC timestamps without Date's
 * Gregorian-only handling of ancient Julian-calendar dates.
 */
function eclipseIsoUtcToJulianDay(value: string | null | undefined): number | null {
  if (!value) return null;
  const match = /^([+-]?\d{1,6})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z$/.exec(value.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const hour = Number(match[4]);
  const minute = Number(match[5]);
  const second = Number(match[6]) + Number(`0.${match[7] ?? '0'}`);
  if (!Number.isInteger(year) || month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second >= 61) return null;
  return calendarDateToJulianDay(year, month, day, hour + minute / 60 + second / 3600);
}

function formatEclipseTimelineUtc(julianDayUt: number): string {
  const parts = julianDayToCalendarParts(julianDayUt);
  return `${formatCalendarDateLabel(parts)} ${String(parts.hour).padStart(2, '0')}:${String(parts.minute).padStart(2, '0')}:${String(parts.second).padStart(2, '0')} UTC`;
}

function cesiumJulianDateFromUt(julianDay: number): JulianDate {'''

APP_RESULT_PATCH = r'''      setResult(localResult);

      // ECLIPSE_TIMELINE_LOCAL_SOLAR_V57: show only contacts returned by Skyfield.
      if (localResult.eclipse_visible) {
        const localMarkers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }> = [];
        const addLocalMarker = (key: string, label: string, instant: string | null | undefined) => {
          const julianDayUt = eclipseIsoUtcToJulianDay(instant);
          if (julianDayUt === null || !Number.isFinite(julianDayUt)) return;
          localMarkers.push({ key, label, utcLabel: formatEclipseTimelineUtc(julianDayUt), julianDayUt });
        };
        addLocalMarker('C1', 'Partial phase begins', localResult.contacts_utc?.C1);
        addLocalMarker('C2', 'Central phase begins', localResult.contacts_utc?.C2);
        addLocalMarker('MAX', 'Greatest eclipse', localResult.maximum_utc);
        addLocalMarker('C3', 'Central phase ends', localResult.contacts_utc?.C3);
        addLocalMarker('C4', 'Partial phase ends', localResult.contacts_utc?.C4);
        localMarkers.sort((a, b) => a.julianDayUt - b.julianDayUt);
        setEclipseTimeline(localMarkers.length ? { title: 'LOCAL SOLAR ECLIPSE CONTACTS', kind: 'solar', markers: localMarkers } : null);
      } else {
        setEclipseTimeline(null);
      }

      if (viewer && !viewer.isDestroyed()) {'''

APP_CITY_PATCH = r'''    const ticket = ++cityTeleportRequestIdRef.current;

    // ECLIPSE_TIMELINE_CATALOG_V57: lunar contacts come from signed TT offsets
    // in the original lunar catalogue; convert each to UTC using the event ΔT.
    if (event.kind === 'lunar') {
      const lunarMarkers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }> = [];
      const maxJdUt = Number.isFinite(event.jd_ut) ? Number(event.jd_ut) : eventJdUt;
      const maxJdTt = Number.isFinite(event.jd_tt) ? Number(event.jd_tt) : maxJdUt + (Number(event.delta_t_seconds) || 0) / 86400;
      const deltaTDays = (Number(event.delta_t_seconds) || 0) / 86400;
      const addLunarContact = (key: string, label: string, offsetHours: number | null | undefined) => {
        if (offsetHours === null || offsetHours === undefined || !Number.isFinite(Number(offsetHours))) return;
        const julianDayUt = Number.isFinite(event.jd_tt)
          ? maxJdTt + Number(offsetHours) / 24 - deltaTDays
          : maxJdUt + Number(offsetHours) / 24;
        lunarMarkers.push({ key, label, utcLabel: formatEclipseTimelineUtc(julianDayUt), julianDayUt });
      };
      addLunarContact('P1', 'Penumbral phase begins', event.p1);
      addLunarContact('U1', 'Umbral phase begins', event.u1);
      addLunarContact('U2', 'Totality begins', event.u2);
      lunarMarkers.push({ key: 'MAX', label: 'Greatest eclipse', utcLabel: formatEclipseTimelineUtc(maxJdUt), julianDayUt: maxJdUt });
      addLunarContact('U3', 'Totality ends', event.u3);
      addLunarContact('U4', 'Umbral phase ends', event.u4);
      addLunarContact('P4', 'Penumbral phase ends', event.p4);
      lunarMarkers.sort((a, b) => a.julianDayUt - b.julianDayUt);
      setEclipseTimeline(lunarMarkers.length > 1 ? { title: 'LUNAR ECLIPSE CONTACTS · CATALOGUE', kind: 'lunar', markers: lunarMarkers } : null);
    } else {
      // Solar catalogue VIEW can select a refined local maximum; calculate the
      // actual local contacts for that observer point, rather than using global
      // catalogue approximations. The async ticket prevents stale UI updates.
      setEclipseTimeline(null);
      const targetParts = julianDayToCalendarParts(targetJdUt);
      void calculateLocal({
        date: formatCalendarDate(targetParts),
        latitude: lat,
        longitude: lon,
        elevation_m: groundFallback,
        hour: targetParts.hour,
        minute: targetParts.minute,
        second: targetParts.second,
        language: 'English',
      }).then((localEclipse) => {
        if (ticket !== cityTeleportRequestIdRef.current) return;
        if (!localEclipse.eclipse_visible) {
          setEclipseTimeline(null);
          return;
        }
        const solarMarkers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }> = [];
        const addSolarMarker = (key: string, label: string, instant: string | null | undefined) => {
          const julianDayUt = eclipseIsoUtcToJulianDay(instant);
          if (julianDayUt === null || !Number.isFinite(julianDayUt)) return;
          solarMarkers.push({ key, label, utcLabel: formatEclipseTimelineUtc(julianDayUt), julianDayUt });
        };
        addSolarMarker('C1', 'Partial phase begins', localEclipse.contacts_utc?.C1);
        addSolarMarker('C2', 'Central phase begins', localEclipse.contacts_utc?.C2);
        addSolarMarker('MAX', 'Greatest eclipse', localEclipse.maximum_utc);
        addSolarMarker('C3', 'Central phase ends', localEclipse.contacts_utc?.C3);
        addSolarMarker('C4', 'Partial phase ends', localEclipse.contacts_utc?.C4);
        solarMarkers.sort((a, b) => a.julianDayUt - b.julianDayUt);
        setEclipseTimeline(solarMarkers.length > 1 ? { title: 'LOCAL SOLAR ECLIPSE CONTACTS', kind: 'solar', markers: solarMarkers } : null);
      }).catch((contactError) => {
        if (ticket === cityTeleportRequestIdRef.current) {
          console.warn('[Eclipse timeline] Local solar contact calculation failed:', contactError);
          setEclipseTimeline(null);
        }
      });
    }

    // Re-anchor the local camera frame at the selected city and stop all drift.'''

APP_UI_PATCH = r'''      {/* SIMULATION_PLAYBACK_DOCK_V57: persistent Stellarium-style transport and speed controls. */}
      <section className="simulation-playback-dock" aria-label="Simulation time playback">
        <div className="simulation-playback-clock" title="Current simulation UTC time">{simulationTime}</div>
        <div className="simulation-playback-transport" aria-label="Playback direction">
          <button type="button" className={timeDirection === 'reverse' ? 'active' : ''} onClick={() => setClockSpeed('reverse')} title="Run backwards" aria-label="Run simulation backwards">◀◀</button>
          <button type="button" className="simulation-playback-toggle" onClick={() => setClockSpeed(timeDirection === 'pause' ? 'forward' : 'pause')} title={timeDirection === 'pause' ? 'Play' : 'Pause'} aria-label={timeDirection === 'pause' ? 'Play simulation' : 'Pause simulation'}>{timeDirection === 'pause' ? '▶' : 'Ⅱ'}</button>
          <button type="button" className={timeDirection === 'forward' ? 'active' : ''} onClick={() => setClockSpeed('forward')} title="Run forwards" aria-label="Run simulation forwards">▶▶</button>
        </div>
        <div className="simulation-playback-rate" title="Simulated seconds per real second">
          <label htmlFor="simulation-playback-rate-input">RATE</label>
          <input id="simulation-playback-rate-input" type="number" min="0.01" max={MAX_TIME_MULTIPLIER} step="any" value={timeSpeedInput} onChange={(event) => setTimeSpeedInput(event.target.value)} />
          <span>sim s / real s</span>
          <button type="button" onClick={() => {
            const requested = Number(timeSpeedInput);
            if (!Number.isFinite(requested) || requested <= 0) { setTimeError('Enter a playback rate greater than zero.'); return; }
            const magnitude = Math.min(MAX_TIME_MULTIPLIER, Math.max(0.01, requested));
            setTimeSpeedInput(String(magnitude));
            setTimeError('');
            const viewer = viewerRef.current;
            if (!viewer || viewer.isDestroyed()) return;
            if (timeDirection === 'pause') {
              viewer.clock.multiplier = magnitude;
              viewer.clock.shouldAnimate = false;
              clockPlayingRef.current = false;
              setPlaying(false);
            } else {
              setClockSpeed(timeDirection, magnitude);
            }
          }}>APPLY</button>
        </div>
        <div className="simulation-playback-presets" aria-label="Playback speed presets">
          {[{ value: 1, label: '1×' }, { value: 60, label: '60×' }, { value: 300, label: '300×' }, { value: 3600, label: '1h/s' }, { value: 86400, label: '1d/s' }].map((preset) => (
            <button type="button" key={preset.value} className={Number(timeSpeedInput) === preset.value ? 'active' : ''} onClick={() => {
              setTimeSpeedInput(String(preset.value));
              const viewer = viewerRef.current;
              if (!viewer || viewer.isDestroyed()) return;
              if (timeDirection === 'pause') {
                viewer.clock.multiplier = preset.value;
                viewer.clock.shouldAnimate = false;
                clockPlayingRef.current = false;
                setPlaying(false);
              } else {
                setClockSpeed(timeDirection, preset.value);
              }
            }}>{preset.label}</button>
          ))}
        </div>
        <button type="button" className="simulation-playback-calendar" onClick={openTimeControl} title="Open full calendar and UTC / solar time control">TIME</button>
      </section>

      {/* ECLIPSE_CONTACT_TIMELINE_V57: click any verified contact to seek the Cesium clock. */}
      {eclipseTimeline && eclipseTimeline.markers.length > 1 && (
        <section className={`eclipse-contact-timeline eclipse-contact-timeline-${eclipseTimeline.kind}`} aria-label="Eclipse contact timeline">
          <div className="eclipse-contact-timeline-heading">
            <span>{eclipseTimeline.title}</span>
            <small>SELECT A CONTACT TO JUMP TO ITS UTC TIME</small>
            <button type="button" onClick={() => setEclipseTimeline(null)} aria-label="Close eclipse timeline">×</button>
          </div>
          <div className="eclipse-contact-timeline-track">
            {eclipseTimeline.markers.map((marker, index) => (
              <button type="button" className={`eclipse-contact-marker${marker.key === 'MAX' ? ' is-maximum' : ''}`} key={`${marker.key}-${marker.julianDayUt}`} onClick={() => {
                const viewer = viewerRef.current;
                if (!viewer || viewer.isDestroyed()) return;
                viewer.clock.currentTime = cesiumJulianDateFromUt(marker.julianDayUt);
                viewer.clock.multiplier = 0;
                viewer.clock.shouldAnimate = false;
                clockPlayingRef.current = false;
                setPlaying(false);
                setTimeDirection('pause');
                const parts = julianDayToCalendarParts(marker.julianDayUt);
                setSimulationTime(marker.utcLabel);
                setHour(String(parts.hour));
                setMinute(String(parts.minute));
                if (parts.year >= 1 && parts.year <= 9999) {
                  setDate(formatCalendarDate(parts));
                  setDayInput(String(parts.day).padStart(2, '0'));
                  setMonthInput(String(parts.month).padStart(2, '0'));
                  setYearInput(String(parts.year));
                  setCalendarMonth(parts.month - 1);
                  setCalendarYear(parts.year);
                } else {
                  setDate('');
                }
                viewer.scene.requestRender();
              }} title={`Jump to ${marker.label} · ${marker.utcLabel}`}>
                <span className="eclipse-contact-marker-key">{marker.key}</span>
                <span className="eclipse-contact-marker-label">{marker.label}</span>
                <strong>{marker.utcLabel}</strong>
              </button>
            ))}
          </div>
        </section>
      )}

      {timeControlOpen && ('''

CSS_PATCH = r'''

/* SIMULATION_PLAYBACK_AND_ECLIPSE_TIMELINE_V57 */
.simulation-playback-dock {
  position: absolute;
  z-index: 17;
  left: 50%;
  bottom: max(10px, env(safe-area-inset-bottom));
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 7px;
  width: max-content;
  max-width: calc(100vw - 24px);
  padding: 8px 10px;
  border: 1px solid rgba(126,166,199,.45);
  border-radius: 6px;
  background: rgba(10,17,27,.91);
  color: #e7f0f7;
  box-shadow: 0 7px 25px rgba(0,0,0,.42);
  backdrop-filter: blur(12px);
  font-family: 'DM Sans',sans-serif;
}
.simulation-playback-clock {
  max-width: 220px;
  overflow: hidden;
  color: #9dcce4;
  font: 700 10px/1.2 ui-monospace,monospace;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.simulation-playback-transport,
.simulation-playback-presets,
.simulation-playback-rate { display: flex; align-items: center; gap: 4px; }
.simulation-playback-dock button {
  min-height: 27px;
  padding: 4px 8px;
  border: 1px solid rgba(135,164,188,.35);
  border-radius: 3px;
  background: rgba(36,51,68,.92);
  color: #dceaf3;
  font: 800 10px/1 ui-monospace,monospace;
  cursor: pointer;
  white-space: nowrap;
}
.simulation-playback-dock button:hover,
.simulation-playback-dock button.active {
  border-color: #77c4ec;
  background: rgba(34,105,143,.78);
  color: #fff;
}
.simulation-playback-dock .simulation-playback-toggle {
  min-width: 34px;
  background: rgba(44,119,150,.9);
  color: white;
  font-size: 13px;
}
.simulation-playback-rate { padding-left: 6px; border-left: 1px solid rgba(144,170,191,.25); }
.simulation-playback-rate label { color: #81a9c1; font: 800 8px ui-monospace,monospace; letter-spacing: .08em; }
.simulation-playback-rate input {
  width: 76px;
  height: 27px;
  box-sizing: border-box;
  padding: 3px 5px;
  border: 1px solid rgba(135,164,188,.4);
  border-radius: 3px;
  background: rgba(2,9,16,.9);
  color: #fff;
  font: 700 10px ui-monospace,monospace;
  font-variant-numeric: tabular-nums;
}
.simulation-playback-rate span { color: #92a7b7; font: 8px ui-monospace,monospace; white-space: nowrap; }
.simulation-playback-dock .simulation-playback-calendar { border-color: rgba(119,196,236,.5); color: #9ed5f0; }

.eclipse-contact-timeline {
  position: absolute;
  z-index: 17;
  left: 50%;
  bottom: calc(max(10px, env(safe-area-inset-bottom)) + 58px);
  transform: translateX(-50%);
  width: min(1120px, calc(100vw - 28px));
  max-width: calc(100vw - 28px);
  box-sizing: border-box;
  padding: 8px 10px 9px;
  border: 1px solid rgba(210,179,105,.48);
  border-radius: 5px;
  background: rgba(17,19,24,.94);
  color: #f2ead8;
  box-shadow: 0 8px 28px rgba(0,0,0,.44);
  backdrop-filter: blur(12px);
}
.eclipse-contact-timeline-lunar { border-color: rgba(140,167,197,.55); }
.eclipse-contact-timeline-heading { display: flex; align-items: center; gap: 10px; margin-bottom: 7px; }
.eclipse-contact-timeline-heading > span { color: #f0cb78; font: 800 9px ui-monospace,monospace; letter-spacing: .09em; }
.eclipse-contact-timeline-lunar .eclipse-contact-timeline-heading > span { color: #b6d2ed; }
.eclipse-contact-timeline-heading small { color: #8e9ba8; font: 7px ui-monospace,monospace; letter-spacing: .06em; }
.eclipse-contact-timeline-heading > button {
  margin-left: auto;
  width: 22px; height: 22px;
  border: 1px solid rgba(166,179,193,.3); border-radius: 3px;
  background: rgba(72,79,88,.55); color: #e3e9ee;
  font: 17px/1 Arial; cursor: pointer;
}
.eclipse-contact-timeline-track { display: flex; align-items: stretch; gap: 6px; overflow-x: auto; padding: 1px 1px 4px; scrollbar-width: thin; }
.eclipse-contact-marker {
  position: relative;
  flex: 1 0 142px;
  min-width: 142px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  padding: 7px 9px;
  border: 1px solid rgba(199,180,136,.28);
  border-top: 2px solid rgba(219,179,88,.7);
  border-radius: 3px;
  background: rgba(66,57,38,.44);
  color: #e8dfcd;
  text-align: left;
  cursor: pointer;
}
.eclipse-contact-timeline-lunar .eclipse-contact-marker { border-top-color: rgba(135,181,227,.8); background: rgba(35,52,71,.52); }
.eclipse-contact-marker:hover { border-color: rgba(244,208,129,.8); background: rgba(94,76,43,.65); }
.eclipse-contact-timeline-lunar .eclipse-contact-marker:hover { border-color: rgba(160,203,246,.85); background: rgba(45,72,101,.72); }
.eclipse-contact-marker.is-maximum { border-color: rgba(255,215,120,.72); border-top-width: 3px; background: rgba(105,78,27,.55); }
.eclipse-contact-marker-key { color: #f1c96e; font: 900 12px/1 ui-monospace,monospace; }
.eclipse-contact-timeline-lunar .eclipse-contact-marker-key { color: #b9d8f6; }
.eclipse-contact-marker-label { color: #c6c1b6; font: 8px/1.25 'DM Sans',sans-serif; }
.eclipse-contact-marker strong { color: #fff4d9; font: 700 9px/1.25 ui-monospace,monospace; white-space: nowrap; }
.eclipse-contact-timeline-lunar .eclipse-contact-marker strong { color: #e1efff; }

@media (max-width: 760px) {
  .simulation-playback-dock {
    bottom: max(7px, env(safe-area-inset-bottom));
    width: calc(100vw - 16px);
    max-width: calc(100vw - 16px);
    padding: 6px;
    gap: 5px;
  }
  .simulation-playback-clock { flex: 1 1 100%; max-width: none; text-align: center; }
  .simulation-playback-rate { border-left: 0; padding-left: 0; }
  .simulation-playback-presets { gap: 3px; }
  .simulation-playback-dock button { min-height: 25px; padding: 4px 6px; font-size: 9px; }
  .simulation-playback-rate input { width: 66px; }
  .simulation-playback-rate span { display: none; }
  .eclipse-contact-timeline {
    bottom: calc(max(7px, env(safe-area-inset-bottom)) + 112px);
    width: calc(100vw - 16px);
    max-width: calc(100vw - 16px);
    padding: 7px;
  }
  .eclipse-contact-timeline-heading small { display: none; }
  .eclipse-contact-marker { flex-basis: 128px; min-width: 128px; }
}
'''

TYPE_PATCH = r'''  /** Signed hours from greatest eclipse (TT), from the original lunar catalogue. */
  p1?: number | null;
  u1?: number | null;
  u2?: number | null;
  u3?: number | null;
  u4?: number | null;
  p4?: number | null;
  /** Original lunar-catalogue U3-U2 duration, in minutes (totality only). */
  totality_duration_minutes?: number | null;'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source anchor, found {count}. No files have been modified.")
    return source.replace(old, new, 1)


def transform(app: str, types: str, css: str) -> tuple[str, str, str]:
    markers = (
        "ECLIPSE_TIMELINE_STATE_V57",
        "ECLIPSE_TIMELINE_V57_UTC_PARSER",
        "ECLIPSE_TIMELINE_LOCAL_SOLAR_V57",
        "ECLIPSE_TIMELINE_CATALOG_V57",
        "SIMULATION_PLAYBACK_DOCK_V57",
        "ECLIPSE_CONTACT_TIMELINE_V57",
    )
    if all(marker in app for marker in markers) and "SIMULATION_PLAYBACK_AND_ECLIPSE_TIMELINE_V57" in css and "p1?: number | null;" in types:
        raise RuntimeError("V57 appears to be installed already; no files changed.")

    app = replace_once(app, APP_STATE_ANCHOR, APP_STATE_PATCH, "Eclipse timeline state")
    app = replace_once(app, APP_JD_HELPER_ANCHOR, APP_JD_HELPER_PATCH, "UTC / Julian Day parser")
    app = replace_once(app, APP_CALC_START_ANCHOR, APP_CALC_START_ANCHOR + "\n    setEclipseTimeline(null);", "Clear previous timeline before a new local calculation")
    app = replace_once(app, APP_RESULT_ANCHOR, APP_RESULT_PATCH, "Local solar contact timeline")
    app = replace_once(app, APP_CITY_ANCHOR, APP_CITY_PATCH, "Catalogue solar/lunar contact timeline")
    app = replace_once(app, APP_UI_ANCHOR, APP_UI_PATCH, "Playback dock and clickable timeline")
    types = replace_once(types, TYPE_ANCHOR, TYPE_PATCH, "Lunar catalogue contact fields")
    if "SIMULATION_PLAYBACK_AND_ECLIPSE_TIMELINE_V57" not in css:
        css = css.rstrip() + "\n" + CSS_PATCH + "\n"
    return app, types, css


def locate_frontend_root(explicit: Path | None) -> Path:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit.expanduser().resolve())
    script_dir = Path(__file__).resolve().parent
    candidates.extend([
        Path.cwd().resolve(),
        (Path.cwd() / "eclipse-web-starter").resolve(),
        script_dir,
        (script_dir / "eclipse-web-starter").resolve(),
    ])
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        frontend = candidate / "frontend" if (candidate / "frontend").is_dir() else candidate
        if (frontend / "src/App.tsx").is_file() and (frontend / "src/simulator-menus.css").is_file() and (frontend / "src/components/eclipse-catalog/types.ts").is_file():
            return frontend
    raise FileNotFoundError("Could not locate frontend/src/App.tsx, frontend/src/simulator-menus.css and frontend/src/components/eclipse-catalog/types.ts. Run from the repository root or eclipse-web-starter, or pass --root.")


def self_test() -> None:
    app_fixture = "\n".join([
        APP_STATE_ANCHOR,
        "function calendarDateToJulianDay() { return 0; }",
        APP_JD_HELPER_ANCHOR,
        "  return new JulianDate(0, 0, TimeStandard.UTC);\n}",
        APP_CALC_START_ANCHOR,
        APP_RESULT_ANCHOR,
        APP_CITY_ANCHOR,
        APP_UI_ANCHOR,
    ])
    types_fixture = TYPE_ANCHOR + "\n  totality_duration_minutes?: number | null;\n"
    app2, types2, css2 = transform(app_fixture, types_fixture, "/* base styles */\n")
    expected = [
        "ECLIPSE_TIMELINE_STATE_V57", "ECLIPSE_TIMELINE_V57_UTC_PARSER",
        "ECLIPSE_TIMELINE_LOCAL_SOLAR_V57", "ECLIPSE_TIMELINE_CATALOG_V57",
        "SIMULATION_PLAYBACK_DOCK_V57", "ECLIPSE_CONTACT_TIMELINE_V57",
    ]
    missing = [marker for marker in expected if marker not in app2]
    if missing or "p1?: number | null;" not in types2 or "totality_duration_minutes?: number | null;" not in types2 or "SIMULATION_PLAYBACK_AND_ECLIPSE_TIMELINE_V57" not in css2:
        raise RuntimeError(f"Self-test failed; missing patch markers: {missing}")
    if app2.count("setEclipseTimeline(") < 3:
        raise RuntimeError("Self-test failed; timeline logic was not inserted completely.")
    print("V57 self-test: PASS (all source anchors patch exactly once; timeline/type/CSS markers present).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Install V57 simulation playback controls and eclipse contact timeline.")
    parser.add_argument("--self-test", action="store_true", help="Test the patcher against isolated source fixtures; do not touch the project.")
    parser.add_argument("--dry-run", action="store_true", help="Validate all anchors and show changed files without writing.")
    parser.add_argument("--root", type=Path, help="Workspace root (repository root or eclipse-web-starter).")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    frontend = locate_frontend_root(args.root)
    targets = {
        "App.tsx": frontend / "src/App.tsx",
        "types.ts": frontend / "src/components/eclipse-catalog/types.ts",
        "simulator-menus.css": frontend / "src/simulator-menus.css",
    }
    originals = {name: path.read_text(encoding="utf-8") for name, path in targets.items()}
    updated = transform(originals["App.tsx"], originals["types.ts"], originals["simulator-menus.css"])
    changed = {
        "App.tsx": updated[0],
        "types.ts": updated[1],
        "simulator-menus.css": updated[2],
    }
    print(f"Workspace: {frontend.parent}")
    print("Validated patch targets:")
    for name in targets:
        print(f"  - {targets[name]}")
    if args.dry_run:
        print("\nDRY RUN: all source anchors matched exactly once. No files written.")
        return 0

    backup_root = Path.home() / "EclipseSimulatorBackups" / f"V57_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    backup_root.mkdir(parents=True, exist_ok=False)
    for name, path in targets.items():
        shutil.copy2(path, backup_root / name)

    # Stage all new contents before replacing any target, then use atomic per-file writes.
    staged: dict[str, Path] = {}
    try:
        for name, path in targets.items():
            temp_path = path.with_name(path.name + ".v57.tmp")
            temp_path.write_text(changed[name], encoding="utf-8", newline="\n")
            staged[name] = temp_path
        for name, path in targets.items():
            os.replace(staged[name], path)
    except Exception:
        for tmp in staged.values():
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        # Restore from the external backup if a replacement failed part-way through.
        for name, path in targets.items():
            backup = backup_root / name
            if backup.exists():
                shutil.copy2(backup, path)
        raise

    print("\nV57 installed successfully.")
    print(f"Backup: {backup_root}")
    print("Next: cd frontend && npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
