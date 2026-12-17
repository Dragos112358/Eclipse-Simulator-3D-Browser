import { useEffect, useMemo, useState, type ChangeEvent, type FormEvent } from 'react';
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
