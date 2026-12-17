#!/usr/bin/env python3
"""Install the Saved Locations / Bookmarks panel in the Eclipse Simulator frontend.

Run from eclipse-web-starter/frontend:
    python3 install_bookmarks.py

The installer only edits src/App.tsx and creates two new component files.
It checks every required anchor before writing and creates timestamped backups.
"""
from __future__ import annotations

import datetime as _dt
import re
import shutil
import sys
from pathlib import Path

MARKER = "BOOKMARK_MANAGER_WEB_V1"

COMPONENT_TSX = r'''import { useEffect, useMemo, useState, type ChangeEvent, type FormEvent } from 'react';
import './bookmarks.css';

export type BookmarkTrackingTarget =
  | 'Free (None)' | 'Sun' | 'Moon' | 'Mercury' | 'Venus' | 'Mars'
  | 'Jupiter' | 'Saturn' | 'Uranus' | 'Neptune';

export type BookmarkCurrentData = {
  dateTimeUtc: string;
  latitude: number;
  longitude: number;
  altitudeM: number;
  fovDeg: number;
  trackingTarget: BookmarkTrackingTarget;
};

export type SimulatorBookmark = BookmarkCurrentData & {
  id: string;
  title: string;
  description: string;
  createdAt: string;
};

type BookmarkManagerProps = {
  onClose: () => void;
  getCurrentData: () => BookmarkCurrentData | null;
  onVisit: (bookmark: SimulatorBookmark) => void;
};

type BookmarkForm = {
  title: string;
  description: string;
  dateTimeLocal: string;
  latitude: string;
  longitude: string;
  altitudeM: string;
  fovDeg: string;
  trackingTarget: BookmarkTrackingTarget;
};

const STORAGE_KEY = 'eclipse-simulator-bookmarks-v1';
const MAX_BOOKMARKS = 200;
const TRACKING_TARGETS: BookmarkTrackingTarget[] = [
  'Free (None)', 'Sun', 'Moon', 'Mercury', 'Venus', 'Mars',
  'Jupiter', 'Saturn', 'Uranus', 'Neptune',
];

function utcToInput(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : date.toISOString().slice(0, 19);
}

// datetime-local has no timezone suffix. The UI explicitly labels this field UTC,
// so parse its components as UTC rather than the machine's local timezone.
function inputToUtc(value: string): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(value);
  if (!match) return null;
  const [, y, mo, d, h, mi, sec = '0'] = match;
  const date = new Date(Date.UTC(Number(y), Number(mo) - 1, Number(d), Number(h), Number(mi), Number(sec)));
  if (date.getUTCFullYear() !== Number(y) || date.getUTCMonth() !== Number(mo) - 1 ||
      date.getUTCDate() !== Number(d) || date.getUTCHours() !== Number(h) ||
      date.getUTCMinutes() !== Number(mi) || date.getUTCSeconds() !== Number(sec)) return null;
  return date.toISOString();
}

function isBookmark(value: unknown): value is SimulatorBookmark {
  if (!value || typeof value !== 'object') return false;
  const item = value as Record<string, unknown>;
  return typeof item.id === 'string' && typeof item.title === 'string' &&
    typeof item.description === 'string' && typeof item.dateTimeUtc === 'string' &&
    typeof item.latitude === 'number' && Number.isFinite(item.latitude) &&
    typeof item.longitude === 'number' && Number.isFinite(item.longitude) &&
    typeof item.altitudeM === 'number' && Number.isFinite(item.altitudeM) &&
    typeof item.fovDeg === 'number' && Number.isFinite(item.fovDeg) &&
    typeof item.trackingTarget === 'string' && TRACKING_TARGETS.includes(item.trackingTarget as BookmarkTrackingTarget);
}

function loadBookmarks(): SimulatorBookmark[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(isBookmark).slice(0, MAX_BOOKMARKS);
  } catch (error) {
    console.warn('[Bookmarks] Could not read saved locations:', error);
    return [];
  }
}

function makeEmptyForm(): BookmarkForm {
  return {
    title: '', description: '', dateTimeLocal: utcToInput(new Date().toISOString()),
    latitude: '41.64714', longitude: '-0.88565', altitudeM: '230', fovDeg: '90',
    trackingTarget: 'Free (None)',
  };
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Invalid UTC date';
  return new Intl.DateTimeFormat('en-GB', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false, timeZone: 'UTC',
  }).format(date) + ' UTC';
}

function makeId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return `bookmark-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function BookmarkManager({ onClose, getCurrentData, onVisit }: BookmarkManagerProps) {
  const [bookmarks, setBookmarks] = useState<SimulatorBookmark[]>(() => loadBookmarks());
  const [form, setForm] = useState<BookmarkForm>(() => makeEmptyForm());
  const [message, setMessage] = useState('Bookmarks are saved in this browser and remain available after restarting the simulator.');
  const [error, setError] = useState('');

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(bookmarks));
    } catch (storageError) {
      console.error('[Bookmarks] Could not persist saved locations:', storageError);
      setError('The browser could not save bookmarks. Check local storage / private browsing settings.');
    }
  }, [bookmarks]);

  const countLabel = useMemo(() => `${bookmarks.length} / ${MAX_BOOKMARKS} SAVED`, [bookmarks.length]);

  const updateForm = <K extends keyof BookmarkForm>(key: K, value: BookmarkForm[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setError('');
  };

  const readCurrentData = () => {
    const current = getCurrentData();
    if (!current) {
      setError('The Cesium viewer or drone telemetry is not ready yet.');
      return;
    }
    setForm((previous) => ({
      ...previous,
      dateTimeLocal: utcToInput(current.dateTimeUtc),
      latitude: current.latitude.toFixed(6),
      longitude: current.longitude.toFixed(6),
      altitudeM: current.altitudeM.toFixed(1),
      fovDeg: current.fovDeg.toFixed(5),
      trackingTarget: current.trackingTarget,
    }));
    setError('');
    setMessage('Current simulation time, drone position, altitude, optical FOV and tracking target copied into the form.');
  };

  const saveBookmark = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    if (bookmarks.length >= MAX_BOOKMARKS) {
      setError(`You have reached the limit of ${MAX_BOOKMARKS} bookmarks. Delete one before adding another.`);
      return;
    }
    const title = form.title.trim() || `Bookmark ${bookmarks.length + 1}`;
    const latitude = Number(form.latitude);
    const longitude = Number(form.longitude);
    const altitudeM = Number(form.altitudeM);
    const fovDeg = Number(form.fovDeg);
    const dateTimeUtc = inputToUtc(form.dateTimeLocal);
    if (!dateTimeUtc) return setError('Enter a valid date and time in UTC.');
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90) return setError('Latitude must be between −90° and +90°.');
    if (!Number.isFinite(longitude) || longitude < -180 || longitude > 180) return setError('Longitude must be between −180° and +180°.');
    if (!Number.isFinite(altitudeM) || altitudeM < -500 || altitudeM > 100000) return setError('Altitude must be between −500 m and 100,000 m WGS84.');
    if (!Number.isFinite(fovDeg) || fovDeg < 0.00001 || fovDeg > 135) return setError('Optical FOV must be between 0.00001° and 135°.');

    const bookmark: SimulatorBookmark = {
      id: makeId(), title, description: form.description.trim(), dateTimeUtc,
      latitude, longitude, altitudeM, fovDeg, trackingTarget: form.trackingTarget,
      createdAt: new Date().toISOString(),
    };
    setBookmarks((current) => [bookmark, ...current]);
    setForm((current) => ({ ...current, title: '', description: '' }));
    setMessage(`Saved “${title}”. Use VISIT to restore its time, GPS position, altitude and optical settings.`);
  };

  const deleteBookmark = (id: string) => {
    const item = bookmarks.find((bookmark) => bookmark.id === id);
    setBookmarks((current) => current.filter((bookmark) => bookmark.id !== id));
    setMessage(item ? `Deleted “${item.title}”.` : 'Bookmark deleted.');
    setError('');
  };

  const handleVisit = (bookmark: SimulatorBookmark) => {
    onVisit(bookmark);
  };

  const exportBookmarks = () => {
    const blob = new Blob([JSON.stringify({ version: 1, bookmarks }, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'eclipse-simulator-bookmarks.json';
    link.click();
    URL.revokeObjectURL(url);
  };

  const importBookmarks = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    try {
      const parsed: unknown = JSON.parse(await file.text());
      const list = Array.isArray(parsed) ? parsed : (parsed as { bookmarks?: unknown[] } | null)?.bookmarks;
      if (!Array.isArray(list)) throw new Error('The selected JSON file does not contain a bookmarks list.');
      const valid = list.filter(isBookmark);
      if (!valid.length && list.length) throw new Error('No valid bookmarks were found in this file.');
      setBookmarks((current) => {
        const byId = new Map(current.map((item) => [item.id, item]));
        for (const item of valid) byId.set(item.id, item);
        return Array.from(byId.values()).slice(0, MAX_BOOKMARKS);
      });
      setMessage(`Imported ${valid.length} bookmark(s). Existing IDs were updated; other saved bookmarks were kept.`);
      setError('');
    } catch (importError) {
      setError(importError instanceof Error ? importError.message : String(importError));
    }
  };

  return (
    <section className="bookmarks-overlay" role="dialog" aria-modal="true" aria-label="Saved locations and bookmarks">
      <div className="bookmarks-window">
        <header className="bookmarks-header">
          <div>
            <span className="bookmarks-kicker">ECLIPSE SIMULATOR · SAVED SCENES</span>
            <h2>SAVED LOCATIONS (BOOKMARKS)</h2>
          </div>
          <button type="button" className="bookmarks-close" onClick={onClose} aria-label="Close bookmarks">×</button>
        </header>

        <div className="bookmarks-content">
          <section className="bookmarks-create-section">
            <div className="bookmarks-section-heading"><h3>ADD A NEW BOOKMARK</h3><span>{countLabel}</span></div>
            <form onSubmit={saveBookmark}>
              <div className="bookmarks-form-grid">
                <label className="bookmarks-field bookmarks-field-wide">BOOKMARK TITLE
                  <input value={form.title} onChange={(event) => updateForm('title', event.target.value)} placeholder="e.g. Total Eclipse · Spain 2026 (optional)" maxLength={90}/>
                </label>
                <label className="bookmarks-field bookmarks-field-wide">DESCRIPTION / PERSONAL NOTES (OPTIONAL)
                  <textarea value={form.description} onChange={(event) => updateForm('description', event.target.value)} placeholder="Add notes about this observation, camera setup or location…" maxLength={500} rows={2}/>
                </label>
                <div className="bookmarks-field bookmarks-field-wide">
                  <span className="bookmarks-field-label">DATE AND TIME <small>UTC</small></span>
                  <input type="datetime-local" step="1" value={form.dateTimeLocal} onChange={(event) => updateForm('dateTimeLocal', event.target.value)} required/>
                </div>
                <label className="bookmarks-field">LATITUDE (°)
                  <input type="number" min="-90" max="90" step="any" value={form.latitude} onChange={(event) => updateForm('latitude', event.target.value)} required/>
                </label>
                <label className="bookmarks-field">LONGITUDE (°)
                  <input type="number" min="-180" max="180" step="any" value={form.longitude} onChange={(event) => updateForm('longitude', event.target.value)} required/>
                </label>
                <label className="bookmarks-field">ALTITUDE · WGS84 (m)
                  <input type="number" min="-500" max="100000" step="0.1" value={form.altitudeM} onChange={(event) => updateForm('altitudeM', event.target.value)} required/>
                </label>
                <label className="bookmarks-field">OPTICAL FOV (°)
                  <input type="number" min="0.00001" max="135" step="any" value={form.fovDeg} onChange={(event) => updateForm('fovDeg', event.target.value)} required/>
                </label>
                <label className="bookmarks-field bookmarks-field-wide">OPTICS · TRACKING TARGET
                  <select value={form.trackingTarget} onChange={(event) => updateForm('trackingTarget', event.target.value as BookmarkTrackingTarget)}>
                    {TRACKING_TARGETS.map((target) => <option value={target} key={target}>{target}</option>)}
                  </select>
                </label>
              </div>
              <div className="bookmarks-form-actions">
                <button type="button" className="bookmarks-read-current" onClick={readCurrentData}>READ ALL CURRENT DATA</button>
                <button type="submit" className="bookmarks-save">SAVE BOOKMARK</button>
              </div>
            </form>
            <p className="bookmarks-help">READ ALL CURRENT DATA copies the live simulation clock, drone GPS position, altitude, current FOV and tracking target into this form. You can edit any value before saving.</p>
          </section>

          <section className="bookmarks-list-section">
            <div className="bookmarks-section-heading"><h3>SAVED LOCATIONS LIST</h3><div className="bookmarks-list-tools"><button type="button" onClick={exportBookmarks} disabled={!bookmarks.length}>EXPORT JSON</button><label className="bookmarks-import-button">IMPORT JSON<input type="file" accept="application/json,.json" onChange={(event) => void importBookmarks(event)} /></label></div></div>
            {!bookmarks.length ? (
              <div className="bookmarks-empty"><strong>NO SAVED LOCATIONS YET</strong><span>Use the form above, or press READ ALL CURRENT DATA to capture the current simulation frame.</span></div>
            ) : (
              <div className="bookmarks-list">
                {bookmarks.map((bookmark) => (
                  <article className="bookmarks-item" key={bookmark.id}>
                    <div className="bookmarks-item-copy">
                      <strong>{bookmark.title}</strong>
                      <span>{formatDate(bookmark.dateTimeUtc)} · LAT {bookmark.latitude.toFixed(4)}° · LON {bookmark.longitude.toFixed(4)}° · ALT {bookmark.altitudeM.toFixed(1)} m</span>
                      {bookmark.description && <p>{bookmark.description}</p>}
                      <small>FOV {bookmark.fovDeg.toFixed(4)}° · TRACKING {bookmark.trackingTarget}</small>
                    </div>
                    <div className="bookmarks-item-actions">
                      <button type="button" className="bookmarks-visit" onClick={() => handleVisit(bookmark)}>VISIT</button>
                      <button type="button" className="bookmarks-delete" onClick={() => deleteBookmark(bookmark.id)} aria-label={`Delete ${bookmark.title}`}>×</button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        </div>
        <footer className="bookmarks-footer">
          <div role="status" className={error ? 'bookmarks-status is-error' : 'bookmarks-status'}>{error || message}</div>
          <button type="button" onClick={onClose}>CLOSE</button>
        </footer>
      </div>
    </section>
  );
}
'''

COMPONENT_CSS = r'''/* Saved Locations / Bookmarks panel */
.bookmarks-overlay {
  position: fixed;
  inset: 0;
  z-index: 1250;
  display: grid;
  place-items: center;
  padding: 18px;
  background: rgba(3, 8, 18, .72);
  backdrop-filter: blur(7px);
}
.bookmarks-window {
  width: min(940px, calc(100vw - 36px));
  max-height: min(900px, calc(100vh - 36px));
  display: flex;
  flex-direction: column;
  overflow: hidden;
  color: #eef4fa;
  background: #222333;
  border: 1px solid rgba(135, 174, 203, .32);
  border-radius: 7px;
  box-shadow: 0 24px 80px rgba(0, 0, 0, .56);
}
.bookmarks-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 15px 20px;
  background: #555663;
  border-bottom: 1px solid rgba(255,255,255,.08);
}
.bookmarks-kicker { display:block; margin-bottom:4px; color:#9fd5e8; font:700 9px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace; letter-spacing:.16em; }
.bookmarks-header h2 { margin:0; color:#fff; font-size:17px; font-weight:800; letter-spacing:.035em; }
.bookmarks-close { width:35px; height:35px; flex:none; border:0; border-radius:4px; color:#fff; background:#a83c42; font-size:25px; line-height:1; cursor:pointer; }
.bookmarks-close:hover,.bookmarks-delete:hover { background:#c94c51; }
.bookmarks-content { overflow:auto; padding:16px; }
.bookmarks-create-section { padding:14px; background:#393a49; border:1px solid rgba(255,255,255,.06); border-radius:5px; }
.bookmarks-section-heading { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:12px; }
.bookmarks-section-heading h3 { margin:0; color:#a9d8e9; font-size:12px; font-weight:800; letter-spacing:.04em; }
.bookmarks-section-heading > span { color:#9aa8b7; font:700 10px ui-monospace,monospace; }
.bookmarks-form-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; }
.bookmarks-field { display:flex; min-width:0; flex-direction:column; gap:6px; color:#bdc8d4; font-size:10px; font-weight:800; letter-spacing:.035em; }
.bookmarks-field-wide { grid-column:1 / -1; }
.bookmarks-field-label { color:#bdc8d4; font-size:10px; font-weight:800; }
.bookmarks-field-label small { margin-left:6px; color:#71b7d2; }
.bookmarks-field input,.bookmarks-field textarea,.bookmarks-field select {
  width:100%; min-width:0; box-sizing:border-box; padding:10px 11px;
  border:1px solid rgba(176,193,211,.2); border-radius:3px;
  color:#f1f5f9; background:#252634; outline:none; color-scheme:dark;
  font:500 13px/1.35 Inter,system-ui,sans-serif;
}
.bookmarks-field input:focus,.bookmarks-field textarea:focus,.bookmarks-field select:focus { border-color:#64b8d7; box-shadow:0 0 0 2px rgba(72,166,205,.14); }
.bookmarks-field textarea { resize:vertical; min-height:54px; }
.bookmarks-form-actions { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:14px; }
.bookmarks-form-actions button,.bookmarks-footer button,.bookmarks-item-actions button {
  min-height:39px; border:1px solid rgba(255,255,255,.18); border-radius:4px;
  color:#fff; font-size:11px; font-weight:800; letter-spacing:.025em; cursor:pointer;
}
.bookmarks-read-current { background:#476d9e; }
.bookmarks-read-current:hover { background:#5884b7; }
.bookmarks-save,.bookmarks-visit { background:#378d4b; }
.bookmarks-save:hover,.bookmarks-visit:hover { background:#43a65a; }
.bookmarks-help { margin:10px 0 0; color:#aab1bf; font-size:11px; line-height:1.45; }
.bookmarks-list-section { margin-top:17px; }
.bookmarks-list-tools { display:flex; align-items:center; gap:7px; }
.bookmarks-list-tools button,.bookmarks-import-button {
  display:inline-flex; align-items:center; justify-content:center; min-height:28px; padding:0 9px;
  border:1px solid rgba(151,187,209,.25); border-radius:3px; color:#bcd8e9; background:#303444;
  font-size:9px; font-weight:800; cursor:pointer;
}
.bookmarks-list-tools button:disabled { opacity:.4; cursor:not-allowed; }
.bookmarks-import-button input { display:none; }
.bookmarks-list { display:flex; flex-direction:column; gap:6px; }
.bookmarks-item { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:10px 11px; background:#51515d; border:1px solid rgba(255,255,255,.08); border-radius:4px; }
.bookmarks-item-copy { display:flex; min-width:0; flex:1; flex-direction:column; gap:4px; }
.bookmarks-item-copy strong { color:#fff; font-size:13px; font-weight:800; overflow-wrap:anywhere; }
.bookmarks-item-copy span { color:#c6d6e5; font:500 10px/1.4 ui-monospace,SFMono-Regular,monospace; }
.bookmarks-item-copy p { margin:2px 0; color:#e0e0e5; font-size:11px; line-height:1.4; overflow-wrap:anywhere; }
.bookmarks-item-copy small { color:#b9c0cc; font:600 9px/1.4 ui-monospace,SFMono-Regular,monospace; }
.bookmarks-item-actions { display:flex; flex:none; align-items:center; gap:5px; }
.bookmarks-item-actions button { min-width:66px; padding:0 12px; }
.bookmarks-delete { min-width:37px!important; padding:0!important; background:#9a4146; font-size:19px!important; }
.bookmarks-empty { display:flex; flex-direction:column; align-items:center; gap:7px; padding:28px 16px; border:1px dashed rgba(160,181,203,.24); border-radius:4px; color:#aeb8c7; text-align:center; }
.bookmarks-empty strong { color:#dae5f0; font-size:11px; letter-spacing:.05em; }
.bookmarks-empty span { max-width:440px; font-size:11px; line-height:1.5; }
.bookmarks-footer { display:flex; align-items:center; justify-content:space-between; gap:14px; padding:11px 16px; background:#272838; border-top:1px solid rgba(255,255,255,.08); }
.bookmarks-status { flex:1; color:#8fc9d9; font:600 10px/1.4 ui-monospace,SFMono-Regular,monospace; }
.bookmarks-status.is-error { color:#ff9b9b; }
.bookmarks-footer button { min-width:105px; padding:0 16px; background:#4d6780; }
.bookmarks-footer button:hover { background:#607f9c; }
@media (max-width:680px) {
  .bookmarks-overlay { padding:8px; }
  .bookmarks-window { width:calc(100vw - 16px); max-height:calc(100vh - 16px); }
  .bookmarks-content { padding:10px; }
  .bookmarks-create-section { padding:10px; }
  .bookmarks-form-grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:9px; }
  .bookmarks-item { align-items:flex-start; flex-direction:column; }
  .bookmarks-item-actions { width:100%; }
  .bookmarks-item-actions .bookmarks-visit { flex:1; }
  .bookmarks-section-heading { align-items:flex-start; }
  .bookmarks-form-actions { grid-template-columns:1fr; }
}
'''


def require_once(text: str, anchor: str, label: str) -> None:
    count = text.count(anchor)
    if count != 1:
        raise RuntimeError(f"Required anchor '{label}' should occur once; found {count}.")


def main() -> int:
    frontend = Path.cwd()
    if not (frontend / 'package.json').is_file() or not (frontend / 'src' / 'App.tsx').is_file():
        print('ERROR: Run this script from eclipse-web-starter/frontend (the folder containing package.json and src/App.tsx).')
        return 2

    app_path = frontend / 'src' / 'App.tsx'
    component_dir = frontend / 'src' / 'components' / 'bookmarks'
    component_path = component_dir / 'BookmarkManager.tsx'
    css_path = component_dir / 'bookmarks.css'
    original = app_path.read_text(encoding='utf-8')

    if MARKER in original and component_path.exists() and css_path.exists():
        print('Bookmarks are already installed. No files were changed.')
        return 0

    edits: list[tuple[str, str, str]] = []

    import_anchor = "import { LocationPlacement } from './components/location-placement/LocationPlacement';"
    import_insert = import_anchor + "\nimport { BookmarkManager, type BookmarkCurrentData, type SimulatorBookmark } from './components/bookmarks/BookmarkManager';"
    require_once(original, import_anchor, 'LocationPlacement import')
    edits.append((import_anchor, import_insert, 'add BookmarkManager import'))

    state_anchor = "  const [locationPlacementOpen, setLocationPlacementOpen] = useState(false);"
    state_insert = state_anchor + "\n  const [bookmarksOpen, setBookmarksOpen] = useState(false); // BOOKMARK_MANAGER_WEB_V1"
    require_once(original, state_anchor, 'locationPlacementOpen state')
    edits.append((state_anchor, state_insert, 'add bookmarksOpen state'))

    callback_anchor = "  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {"
    callback_block = r'''  // BOOKMARK_MANAGER_WEB_V1: capture and restore a complete astronomical observation frame.
  const getCurrentBookmarkData = useCallback((): BookmarkCurrentData | null => {
    const viewer = viewerRef.current;
    const state = droneStateRef.current;
    if (!viewer || viewer.isDestroyed() || !state) return null;
    return {
      dateTimeUtc: JulianDate.toDate(viewer.clock.currentTime).toISOString(),
      latitude: state.latitude,
      longitude: state.longitude,
      altitudeM: state.altitude,
      fovDeg: opticsFovRef.current,
      trackingTarget: opticsTargetRef.current as BookmarkCurrentData['trackingTarget'],
    };
  }, []);

  const visitBookmark = useCallback((bookmark: SimulatorBookmark) => {
    const viewer = viewerRef.current;
    const state = droneStateRef.current;
    const instant = new Date(bookmark.dateTimeUtc);
    if (!viewer || viewer.isDestroyed() || !state || Number.isNaN(instant.getTime())) {
      setMapNotice('The saved bookmark could not be restored because the simulator is not ready or its date is invalid.');
      return;
    }
    if (opticsModeRef.current) restoreOpticsCamera();
    const longitude = wrapLongitude(bookmark.longitude);
    const altitude = clamp(bookmark.altitudeM, -500, 100000);
    const retainedOffset = clamp(droneAltitudeOffsetRef.current, DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
    droneAltitudeOffsetRef.current = retainedOffset;
    droneReferenceElevationRef.current = altitude - retainedOffset;
    state.latitude = bookmark.latitude;
    state.longitude = longitude;
    state.altitude = altitude;
    state.velocityEast = 0;
    state.velocityNorth = 0;
    state.velocityUp = 0;
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;
    orbitalMotionRef.current = null;
    cameraAnchorTransformRef.current = null;
    cameraAnchorInverseRef.current = null;
    cameraModeRef.current = 'ground';
    setCameraMode('ground');
    viewer.entities.removeById('eclipse-observer');
    setViewerInstant(instant, true);
    setLatitude(bookmark.latitude.toFixed(5));
    setLongitude(longitude.toFixed(5));
    setElevation(altitude.toFixed(1));
    setDroneTelemetry((current) => ({
      ...current,
      altitude: retainedOffset,
      absoluteAltitude: altitude,
      speed: 0,
      verticalSpeed: 0,
      latitude: bookmark.latitude,
      longitude,
    }));
    setOpticsFovValue(bookmark.fovDeg);
    setOpticsTargetState(bookmark.trackingTarget);
    setBookmarksOpen(false);
    setMainMenuOpen(false);
    setMapNotice(`Bookmark restored: ${bookmark.title} · ${bookmark.latitude.toFixed(4)}°, ${longitude.toFixed(4)}° · ${instant.toISOString()}`);
    viewer.scene.requestRender();
  }, [restoreOpticsCamera, setViewerInstant, setOpticsFovValue, setOpticsTargetState]);

'''
    require_once(original, callback_anchor, 'selectMainMenuEntry callback')
    edits.append((callback_anchor, callback_block + callback_anchor, 'add bookmark capture/restore callbacks'))

    route_anchor = "    if (entry.id === 'exit') {\n      setMapNotice('Close this browser tab to exit the web application.');\n      return;\n    }"
    route_block = r'''    if (entry.id === 'bookmarks') {
      setEclipsePathOpen(false);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocalCircumstancesOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setSettingsOpen(false);
      setSettingsCreditsOpen(false);
      setSettingsLocationPickerOpen(false);
      setLocationPlacementOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      setBookmarksOpen(true);
      setMapNotice('');
      return;
    }

'''
    require_once(original, route_anchor, 'exit menu route')
    edits.append((route_anchor, route_block + route_anchor, 'connect Bookmarks menu route'))

    jsx_anchor = "      {eclipsePathOpen && ("
    jsx_block = r'''      {bookmarksOpen && (
        <BookmarkManager
          onClose={() => setBookmarksOpen(false)}
          getCurrentData={getCurrentBookmarkData}
          onVisit={visitBookmark}
        />
      )}

'''
    require_once(original, jsx_anchor, 'Eclipse Path JSX panel')
    edits.append((jsx_anchor, jsx_block + jsx_anchor, 'render BookmarkManager panel'))

    # Verify all expected target ids and the existing menu entry before modifying anything.
    if "{ id: 'bookmarks', label: 'Locations / Bookmarks', icon: '☆' }" not in original:
        raise RuntimeError("The existing 'Locations / Bookmarks' menu entry was not found. No files were changed.")
    if 'const setViewerInstant = useCallback' not in original or 'const setOpticsTargetState = useCallback' not in original:
        raise RuntimeError('Required Cesium clock / optics callbacks were not found. No files were changed.')

    updated = original
    for old, new, _label in edits:
        updated = updated.replace(old, new, 1)
    if updated.count(MARKER) != 2:
        # One marker is on the state, one on the capture callback; the import/component contain their own file marker.
        raise RuntimeError('Internal patch validation failed (expected exactly two App.tsx markers). No files were changed.')

    # Verify the generated component has the required actual actions and UTC parsing.
    for required in ['READ ALL CURRENT DATA', 'SAVE BOOKMARK', 'VISIT', 'deleteBookmark', 'localStorage', 'inputToUtc', 'setViewerInstant']:
        if required == 'setViewerInstant':
            continue
        if required not in COMPONENT_TSX:
            raise RuntimeError(f'Generated component validation failed: missing {required}. No files were changed.')

    stamp = _dt.datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_path = app_path.with_name(f'App.tsx.bookmarks-backup-{stamp}')
    app_path.parent.mkdir(parents=True, exist_ok=True)
    component_dir.mkdir(parents=True, exist_ok=True)

    # Back up all files that would be replaced. Existing component files are not overwritten silently.
    if component_path.exists() and MARKER not in component_path.read_text(encoding='utf-8', errors='ignore'):
        raise RuntimeError(f'{component_path} already exists and is not this installer output. No files were changed.')
    if css_path.exists() and 'Saved Locations / Bookmarks panel' not in css_path.read_text(encoding='utf-8', errors='ignore'):
        raise RuntimeError(f'{css_path} already exists and is not this installer output. No files were changed.')

    shutil.copy2(app_path, backup_path)
    try:
        app_path.write_text(updated, encoding='utf-8')
        component_path.write_text(COMPONENT_TSX, encoding='utf-8')
        css_path.write_text(COMPONENT_CSS, encoding='utf-8')
    except Exception:
        # Restore App.tsx if a later file operation fails.
        shutil.copy2(backup_path, app_path)
        raise

    print('Bookmarks installed successfully.')
    print(f'  Updated: {app_path.relative_to(frontend)}')
    print(f'  Created: {component_path.relative_to(frontend)}')
    print(f'  Created: {css_path.relative_to(frontend)}')
    print(f'  Backup:  {backup_path.name}')
    print('Next: run `npm run build`, then `npm run dev`.')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f'ERROR: {exc}')
        print('No partial patch should be left behind. Check the listed backup if a filesystem error occurred.')
        raise SystemExit(1)
