#!/usr/bin/env python3
"""Install the Location Placement menu in Eclipse Simulator.

Run from Proiect_Eclipsa_desktop or eclipse-web-starter:
    python3 install_location_placement.py

Adds a NASA Blue Marble map, searchable city autocomplete backed by CountryPoints.csv,
coordinate entry in DD / DM / DMM / DMS, browser geolocation, and Apply Coordinates.
It deliberately does NOT add a 'Teleport to Shadow' action.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}. No files were modified.")
    return source.replace(old, new, 1)


def locate_web_root() -> Path:
    cwd = Path.cwd()
    candidates = [cwd, cwd / "eclipse-web-starter", Path(__file__).resolve().parent,
                  Path(__file__).resolve().parent / "eclipse-web-starter"]
    for candidate in candidates:
        if ((candidate / "frontend/src/App.tsx").is_file()
            and (candidate / "frontend/src/api.ts").is_file()
            and (candidate / "backend/app/main.py").is_file()):
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run this script from Proiect_Eclipsa_desktop "
        "or from the eclipse-web-starter folder."
    )


LOCATION_COMPONENT = r'''import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type WheelEvent as ReactWheelEvent } from 'react';
import { searchLocationCities, type LocationSearchResult } from '../../api';
import './location-placement.css';

type CoordinateFormat = 'dd' | 'dm' | 'dmm' | 'dms';
type LocationDraft = { latitude: number; longitude: number; elevation_m: number };
type Props = {
  initialLocation: LocationDraft;
  onClose: () => void;
  onApply: (location: LocationDraft) => void;
};

type MapTransform = { zoom: number; x: number; y: number };
type MapPointer = {
  pointerId: number;
  button: number;
  startX: number;
  startY: number;
  startOffsetX: number;
  startOffsetY: number;
  moved: boolean;
};

const BLUE_MARBLE_URL = 'https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a002900/a002915/bluemarble-1024.png';

function formatCoordinate(value: number, format: CoordinateFormat): string {
  const absolute = Math.abs(value);
  let degrees = Math.floor(absolute);
  const decimalMinutes = (absolute - degrees) * 60;
  if (format === 'dd') return absolute.toFixed(5);
  if (format === 'dm') {
    let minutes = Math.round(decimalMinutes);
    if (minutes >= 60) { degrees += 1; minutes = 0; }
    return `${degrees}° ${String(minutes).padStart(2, '0')}′`;
  }
  if (format === 'dmm') return `${degrees}° ${decimalMinutes.toFixed(4)}′`;
  let minutes = Math.floor(decimalMinutes);
  let seconds = (decimalMinutes - minutes) * 60;
  seconds = Math.round(seconds * 100) / 100;
  if (seconds >= 60) { seconds = 0; minutes += 1; }
  if (minutes >= 60) { minutes = 0; degrees += 1; }
  return `${degrees}° ${String(minutes).padStart(2, '0')}′ ${seconds.toFixed(2)}″`;
}

function parseCoordinate(value: string, format: CoordinateFormat, maximum: number): number | null {
  const cleaned = value.trim()
    .replace(/[°º]/g, ' ')
    .replace(/[′’']/g, ' ')
    .replace(/[″”"]/g, ' ')
    .replace(/[dD]/g, ' ')
    .replace(/[mM]/g, ' ')
    .replace(/[sS]/g, ' ')
    .replace(/,/g, '.')
    .replace(/\s+/g, ' ')
    .trim();
  if (!cleaned) return null;
  const parts = cleaned.split(' ').map(Number);
  if (parts.some((part) => !Number.isFinite(part) || part < 0)) return null;
  if (format === 'dd' && parts.length !== 1) return null;
  if ((format === 'dm' || format === 'dmm') && parts.length !== 2) return null;
  if (format === 'dms' && parts.length !== 3) return null;
  const degrees = parts[0];
  const minutes = parts[1] ?? 0;
  const seconds = parts[2] ?? 0;
  if (minutes >= 60 || seconds >= 60) return null;
  if (format === 'dm' && !Number.isInteger(minutes)) return null;
  const decimal = degrees + minutes / 60 + seconds / 3600;
  if (decimal > maximum || (degrees === maximum && (minutes > 0 || seconds > 0))) return null;
  return decimal;
}

export function LocationPlacement({ initialLocation, onClose, onApply }: Props) {
  const [coordinateFormat, setCoordinateFormat] = useState<CoordinateFormat>('dd');
  const [latitudeText, setLatitudeText] = useState(() => formatCoordinate(initialLocation.latitude, 'dd'));
  const [longitudeText, setLongitudeText] = useState(() => formatCoordinate(initialLocation.longitude, 'dd'));
  const [latitudeHemisphere, setLatitudeHemisphere] = useState<'N' | 'S'>(initialLocation.latitude < 0 ? 'S' : 'N');
  const [longitudeHemisphere, setLongitudeHemisphere] = useState<'E' | 'W'>(initialLocation.longitude < 0 ? 'W' : 'E');
  const [altitudeText, setAltitudeText] = useState(String(Math.round(initialLocation.elevation_m)));
  const [cityQuery, setCityQuery] = useState('');
  const [cityResults, setCityResults] = useState<LocationSearchResult[]>([]);
  const [selectedCity, setSelectedCity] = useState<LocationSearchResult | null>(null);
  const [cityLoading, setCityLoading] = useState(false);
  const [cityError, setCityError] = useState('');
  const [formError, setFormError] = useState('');
  const [geoLoading, setGeoLoading] = useState(false);
  const [mapImageFailed, setMapImageFailed] = useState(false);
  const [mapTransform, setMapTransform] = useState<MapTransform>({ zoom: 1, x: 0, y: 0 });
  const mapPointerRef = useRef<MapPointer | null>(null);
  const suppressSearchRef = useRef(false);

  const latitudeAbsolute = parseCoordinate(latitudeText, coordinateFormat, 90);
  const longitudeAbsolute = parseCoordinate(longitudeText, coordinateFormat, 180);
  const markerLatitude = latitudeAbsolute === null ? initialLocation.latitude : (latitudeHemisphere === 'S' ? -latitudeAbsolute : latitudeAbsolute);
  const markerLongitude = longitudeAbsolute === null ? initialLocation.longitude : (longitudeHemisphere === 'W' ? -longitudeAbsolute : longitudeAbsolute);

  useEffect(() => {
    const query = cityQuery.trim();
    if (suppressSearchRef.current) {
      suppressSearchRef.current = false;
      setCityResults([]);
      setCityLoading(false);
      return;
    }
    if (query.length < 2 || (selectedCity && query === selectedCity.city)) {
      setCityResults([]);
      setCityLoading(false);
      setCityError('');
      return;
    }
    const controller = new AbortController();
    const timeout = window.setTimeout(async () => {
      setCityLoading(true);
      setCityError('');
      try {
        const response = await searchLocationCities(query, controller.signal);
        if (!controller.signal.aborted) setCityResults(response.results ?? []);
      } catch (error) {
        if (!controller.signal.aborted) {
          setCityResults([]);
          setCityError(error instanceof Error ? error.message : String(error));
        }
      } finally {
        if (!controller.signal.aborted) setCityLoading(false);
      }
    }, 240);
    return () => {
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [cityQuery, selectedCity]);

  const setDraftCoordinates = (latitude: number, longitude: number) => {
    setLatitudeHemisphere(latitude < 0 ? 'S' : 'N');
    setLongitudeHemisphere(longitude < 0 ? 'W' : 'E');
    setLatitudeText(formatCoordinate(latitude, coordinateFormat));
    setLongitudeText(formatCoordinate(longitude, coordinateFormat));
    setSelectedCity(null);
    setCityQuery('');
    setFormError('');
  };

  const chooseCity = (city: LocationSearchResult) => {
    setMapTransform({ zoom: 1, x: 0, y: 0 });
    setDraftCoordinates(city.latitude, city.longitude);
    suppressSearchRef.current = true;
    setCityQuery(city.city);
    setCityResults([]);
    setSelectedCity(city);
    setAltitudeText(String(Math.round(city.altitude_m)));
  };

  const changeFormat = (nextFormat: CoordinateFormat) => {
    const currentLatitude = latitudeAbsolute ?? Math.abs(initialLocation.latitude);
    const currentLongitude = longitudeAbsolute ?? Math.abs(initialLocation.longitude);
    setCoordinateFormat(nextFormat);
    setLatitudeText(formatCoordinate(currentLatitude, nextFormat));
    setLongitudeText(formatCoordinate(currentLongitude, nextFormat));
  };

  const handleMapPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement | null)?.closest('.location-map-zoom')) return;
    if (event.button !== 0 && event.button !== 2) return;
    mapPointerRef.current = {
      pointerId: event.pointerId,
      button: event.button,
      startX: event.clientX,
      startY: event.clientY,
      startOffsetX: mapTransform.x,
      startOffsetY: mapTransform.y,
      moved: false,
    };
    if (event.button === 2) {
      event.preventDefault();
      event.currentTarget.setPointerCapture(event.pointerId);
    }
  };

  const handleMapPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = mapPointerRef.current;
    if (!pointer || pointer.pointerId !== event.pointerId) return;
    const dx = event.clientX - pointer.startX;
    const dy = event.clientY - pointer.startY;
    if (Math.hypot(dx, dy) > 4) pointer.moved = true;
    if (pointer.button === 2 && pointer.moved) {
      setMapTransform((current) => ({
        ...current,
        x: pointer.startOffsetX + dx,
        y: pointer.startOffsetY + dy,
      }));
    }
  };

  const handleMapPointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = mapPointerRef.current;
    if (!pointer || pointer.pointerId !== event.pointerId) return;
    mapPointerRef.current = null;
    if (pointer.button !== 0 || pointer.moved) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const localX = (event.clientX - rect.left - rect.width / 2 - mapTransform.x) / mapTransform.zoom + rect.width / 2;
    const localY = (event.clientY - rect.top - rect.height / 2 - mapTransform.y) / mapTransform.zoom + rect.height / 2;
    const normalizedX = Math.min(1, Math.max(0, localX / rect.width));
    const normalizedY = Math.min(1, Math.max(0, localY / rect.height));
    const longitude = normalizedX * 360 - 180;
    const latitude = 90 - normalizedY * 180;
    setDraftCoordinates(latitude, longitude);
  };

  const handleMapWheel = (event: ReactWheelEvent<HTMLDivElement>) => {
    event.preventDefault();
    setMapTransform((current) => ({
      ...current,
      zoom: Math.min(5, Math.max(1, current.zoom * Math.exp(-event.deltaY * 0.0012))),
    }));
  };

  const useCurrentLocation = () => {
    setFormError('');
    setGeoLoading(true);
    if (!navigator.geolocation) {
      setGeoLoading(false);
      setFormError('Browser geolocation is not available in this browser.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const { latitude, longitude, altitude } = position.coords;
        setMapTransform({ zoom: 1, x: 0, y: 0 });
        setDraftCoordinates(latitude, longitude);
        setAltitudeText(String(Math.round(altitude ?? 0)));
        setGeoLoading(false);
      },
      (error) => {
        setGeoLoading(false);
        setFormError(error.code === error.PERMISSION_DENIED
          ? 'Location permission was denied. Allow location access in the browser and try again.'
          : error.code === error.TIMEOUT
            ? 'The location request timed out. Try again.'
            : 'Could not determine the current location.');
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 },
    );
  };

  const applyCoordinates = () => {
    const latitudeValue = parseCoordinate(latitudeText, coordinateFormat, 90);
    const longitudeValue = parseCoordinate(longitudeText, coordinateFormat, 180);
    const altitudeValue = Number(altitudeText);
    if (altitudeText.trim() === '' || !Number.isFinite(altitudeValue) || altitudeValue < -500 || altitudeValue > 100000) {
      setFormError('Altitude must be a number between -500 and 100,000 metres.');
      return;
    }
    if (latitudeValue === null) {
      setFormError('Latitude is invalid for the selected coordinate format. Check degrees, minutes and seconds.');
      return;
    }
    if (longitudeValue === null) {
      setFormError('Longitude is invalid for the selected coordinate format. Check degrees, minutes and seconds.');
      return;
    }
    setFormError('');
    onApply({
      latitude: latitudeHemisphere === 'S' ? -latitudeValue : latitudeValue,
      longitude: longitudeHemisphere === 'W' ? -longitudeValue : longitudeValue,
      elevation_m: altitudeValue,
    });
  };

  return (
    <div className="location-placement-overlay" role="dialog" aria-modal="true" aria-label="Location placement">
      <section className="location-placement-window">
        <header className="location-placement-header">
          <div>
            <span className="location-placement-kicker">ECLIPSE SIMULATOR · OBSERVER SETUP</span>
            <h2>LOCATION PLACEMENT</h2>
          </div>
          <button type="button" className="location-placement-close" onClick={onClose} aria-label="Close location placement">×</button>
        </header>

        <div
          className="location-map-area"
          onPointerDown={handleMapPointerDown}
          onPointerMove={handleMapPointerMove}
          onPointerUp={handleMapPointerUp}
          onPointerCancel={() => { mapPointerRef.current = null; }}
          onContextMenu={(event) => event.preventDefault()}
          onWheel={handleMapWheel}
          aria-label="World map. Left click to pick coordinates, right drag to pan, scroll to zoom."
        >
          <div
            className="location-map-artwork"
            style={{ transform: `translate(${mapTransform.x}px, ${mapTransform.y}px) scale(${mapTransform.zoom})` }}
          >
            {!mapImageFailed ? (
              <img src={BLUE_MARBLE_URL} alt="NASA Blue Marble satellite map of Earth" draggable={false} onError={() => setMapImageFailed(true)}/>
            ) : (
              <div className="location-map-fallback"><span>WORLD MAP IMAGE UNAVAILABLE</span><small>Coordinates can still be entered manually below.</small></div>
            )}
            <span
              className="location-map-marker"
              style={{ left: `${((markerLongitude + 180) / 360) * 100}%`, top: `${((90 - markerLatitude) / 180) * 100}%` }}
              title={`${markerLatitude.toFixed(5)}, ${markerLongitude.toFixed(5)}`}
            />
          </div>
          <div className="location-map-grid" aria-hidden="true"/>
          <div className="location-map-hint">LEFT CLICK · PICK LOCATION &nbsp;|&nbsp; RIGHT DRAG · PAN MAP &nbsp;|&nbsp; SCROLL · ZOOM</div>
          <div className="location-map-zoom">
            <button type="button" onClick={() => setMapTransform((current) => ({ ...current, zoom: Math.min(5, current.zoom * 1.25) }))} aria-label="Zoom in">+</button>
            <button type="button" onClick={() => setMapTransform((current) => ({ ...current, zoom: Math.max(1, current.zoom / 1.25) }))} aria-label="Zoom out">−</button>
            <button type="button" onClick={() => setMapTransform({ zoom: 1, x: 0, y: 0 })} aria-label="Reset map view">⌂</button>
          </div>
          <div className="location-map-coordinate-readout">{markerLatitude.toFixed(4)}° {latitudeHemisphere} &nbsp;·&nbsp; {markerLongitude.toFixed(4)}° {longitudeHemisphere}</div>
        </div>

        <div className="location-placement-controls">
          <section className="location-control-card location-city-card">
            <h3>CITY SEARCH</h3>
            <div className="location-city-search-wrap">
              <input
                type="search"
                value={cityQuery}
                onChange={(event) => { setCityQuery(event.target.value); setSelectedCity(null); }}
                placeholder="Type city name… (e.g. New York)"
                autoComplete="off"
                aria-label="Search city or country"
              />
              {cityLoading && <span className="location-search-spinner" aria-label="Searching cities"/>}
              {cityQuery.trim().length >= 2 && cityResults.length > 0 && (
                <div className="location-city-results" role="listbox" aria-label="City search results">
                  {cityResults.map((city) => (
                    <button key={`${city.city}-${city.country}-${city.latitude}-${city.longitude}`} type="button" role="option" onClick={() => chooseCity(city)}>
                      <span><strong>{city.city}</strong><small>{city.country}</small></span>
                      <span className="location-city-result-coords">{city.latitude.toFixed(3)}, {city.longitude.toFixed(3)}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
            {selectedCity ? (
              <div className="location-selected-city">SELECTED · {selectedCity.city}, {selectedCity.country}</div>
            ) : cityError ? (
              <div className="location-search-note error">{cityError}</div>
            ) : cityQuery.trim().length >= 2 && !cityLoading && cityResults.length === 0 ? (
              <div className="location-search-note">No matching city found.</div>
            ) : (
              <div className="location-search-note">Searches the complete CountryPoints city database.</div>
            )}
          </section>

          <section className="location-control-card location-gps-card">
            <h3>GPS COORDINATES</h3>
            <label className="location-coordinate-row">
              <span>LAT:</span>
              <select value={latitudeHemisphere} onChange={(event) => setLatitudeHemisphere(event.target.value as 'N' | 'S')} aria-label="Latitude hemisphere">
                <option value="N">N</option><option value="S">S</option>
              </select>
              <input value={latitudeText} onChange={(event) => { setLatitudeText(event.target.value); setSelectedCity(null); }} aria-label="Latitude value" spellCheck={false}/>
            </label>
            <label className="location-coordinate-row">
              <span>LON:</span>
              <select value={longitudeHemisphere} onChange={(event) => setLongitudeHemisphere(event.target.value as 'E' | 'W')} aria-label="Longitude hemisphere">
                <option value="E">E</option><option value="W">W</option>
              </select>
              <input value={longitudeText} onChange={(event) => { setLongitudeText(event.target.value); setSelectedCity(null); }} aria-label="Longitude value" spellCheck={false}/>
            </label>
            <small>Enter coordinates in the selected format. N/S and E/W set the hemisphere.</small>
          </section>

          <section className="location-control-card location-format-card">
            <h3>FORMAT &amp; ALTITUDE</h3>
            <label className="location-format-row"><span>Format:</span>
              <select value={coordinateFormat} onChange={(event) => changeFormat(event.target.value as CoordinateFormat)}>
                <option value="dd">DD (Decimal Degrees)</option>
                <option value="dm">DM (Degrees &amp; whole Minutes)</option>
                <option value="dmm">DMM (Degrees &amp; Decimal Minutes)</option>
                <option value="dms">DMS (Degrees, Minutes &amp; Seconds)</option>
              </select>
            </label>
            <label className="location-format-row"><span>Alt (m):</span>
              <input type="number" value={altitudeText} onChange={(event) => setAltitudeText(event.target.value)} min={-500} max={100000} step="1"/>
            </label>
            <small>Altitude above mean sea level, in metres.</small>
          </section>
        </div>

        {formError && <div className="location-placement-error" role="alert">{formError}</div>}
        <footer className="location-placement-actions">
          <button type="button" className="location-current-button" onClick={useCurrentLocation} disabled={geoLoading}>
            {geoLoading ? 'LOCATING…' : 'GET CURRENT LOCATION'}
          </button>
          <button type="button" className="location-apply-button" onClick={applyCoordinates}>APPLY COORDINATES</button>
        </footer>
        <div className="location-placement-credit">MAP IMAGE · NASA BLUE MARBLE / MODIS · NASA GODDARD SPACE FLIGHT CENTER</div>
      </section>
    </div>
  );
}
'''

LOCATION_CSS = r'''/* Unreal-inspired Location Placement screen. */
.location-placement-overlay {
  position: fixed;
  z-index: 80;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  background: rgba(3, 7, 17, .92);
  color: #e8edf5;
  font-family: 'DM Sans', 'Segoe UI', sans-serif;
}
.location-placement-window {
  width: min(1600px, 100%);
  max-height: calc(100dvh - 36px);
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  overflow: auto;
  border: 1px solid rgba(84, 134, 181, .62);
  border-radius: 5px;
  background: #111827;
  box-shadow: 0 24px 80px rgba(0,0,0,.62);
  scrollbar-width: thin;
  scrollbar-color: #506b86 #121a27;
}
.location-placement-header {
  min-height: 45px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 3px 4px;
}
.location-placement-kicker {
  display: block;
  color: #88a6bf;
  font: 8px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  letter-spacing: .16em;
}
.location-placement-header h2 {
  margin: 4px 0 0;
  color: #f3f6fa;
  font: 800 20px/1 'DM Sans', 'Segoe UI', sans-serif;
  letter-spacing: .06em;
}
.location-placement-close {
  width: 42px;
  height: 36px;
  border: 1px solid #b1c6d9;
  border-radius: 3px;
  background: #a63e47;
  color: #fff;
  font: 800 23px/1 Arial, sans-serif;
  cursor: pointer;
}
.location-placement-close:hover { background: #c34a54; }
.location-map-area {
  position: relative;
  width: 100%;
  height: clamp(270px, 51vh, 590px);
  min-height: 230px;
  overflow: hidden;
  border: 1px solid #2d4d69;
  border-radius: 2px;
  background: #080d27;
  cursor: crosshair;
  touch-action: pan-y;
  user-select: none;
}
.location-map-artwork {
  position: absolute;
  inset: 0;
  transform-origin: center center;
  will-change: transform;
}
.location-map-artwork img {
  width: 100%;
  height: 100%;
  display: block;
  object-fit: fill;
  pointer-events: none;
  -webkit-user-drag: none;
}
.location-map-fallback {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background:
    linear-gradient(rgba(67,110,145,.13) 1px, transparent 1px),
    linear-gradient(90deg, rgba(67,110,145,.13) 1px, transparent 1px),
    radial-gradient(ellipse at 50% 50%, #1a4860, #07142a 72%);
  background-size: 8% 12%, 8% 12%, auto;
  color: #d7e7f2;
  font: 800 12px ui-monospace, monospace;
  letter-spacing: .12em;
}
.location-map-fallback small { color: #a4bacd; font: 10px 'DM Sans', sans-serif; letter-spacing: 0; }
.location-map-grid {
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: .13;
  background-image: linear-gradient(rgba(185,221,240,.3) 1px, transparent 1px), linear-gradient(90deg, rgba(185,221,240,.3) 1px, transparent 1px);
  background-size: 16.6667% 25%;
}
.location-map-marker {
  position: absolute;
  width: 17px;
  height: 17px;
  border: 3px solid #fff;
  border-radius: 50%;
  background: #b51e34;
  box-shadow: 0 0 0 5px rgba(227, 49, 73, .22), 0 0 18px rgba(255, 61, 93, .95);
  transform: translate(-50%, -50%);
  pointer-events: none;
}
.location-map-marker::after {
  position: absolute;
  inset: -9px;
  border: 1px solid rgba(255,255,255,.82);
  border-radius: 50%;
  content: '';
}
.location-map-hint {
  position: absolute;
  left: 50%;
  bottom: 7px;
  max-width: calc(100% - 150px);
  padding: 5px 9px;
  transform: translateX(-50%);
  border: 1px solid rgba(181,205,225,.24);
  border-radius: 2px;
  background: rgba(5, 11, 24, .78);
  color: #d8e6f0;
  font: 700 8px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  text-align: center;
  letter-spacing: .04em;
  pointer-events: none;
  white-space: nowrap;
}
.location-map-zoom {
  position: absolute;
  top: 10px;
  right: 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.location-map-zoom button {
  width: 31px;
  height: 29px;
  border: 1px solid rgba(196,218,237,.56);
  border-radius: 3px;
  background: rgba(13, 27, 44, .9);
  color: #fff;
  font: 800 17px/1 Arial, sans-serif;
  cursor: pointer;
}
.location-map-zoom button:hover { background: #285070; }
.location-map-coordinate-readout {
  position: absolute;
  top: 10px;
  left: 10px;
  padding: 6px 9px;
  border: 1px solid rgba(196,218,237,.30);
  border-radius: 2px;
  background: rgba(9, 20, 35, .82);
  color: #bfe9fa;
  font: 700 9px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  pointer-events: none;
}
.location-placement-controls {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: 10px;
}
.location-control-card {
  position: relative;
  min-width: 0;
  min-height: 104px;
  padding: 10px 12px;
  border: 1px solid #384255;
  border-radius: 2px;
  background: #242a3b;
}
.location-control-card h3 {
  margin: 0 0 8px;
  color: #65cbe7;
  font: 800 10px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  letter-spacing: .07em;
}
.location-gps-card h3 { color: #9bd6a9; }
.location-format-card h3 { color: #e5c15d; }
.location-city-search-wrap { position: relative; }
.location-city-search-wrap > input,
.location-coordinate-row > input,
.location-format-row > input,
.location-format-row > select {
  min-width: 0;
  height: 30px;
  border: 1px solid #53586a;
  border-radius: 2px;
  background: #44495b;
  color: #f5f7fb;
  font: 600 12px 'DM Sans', 'Segoe UI', sans-serif;
}
.location-city-search-wrap > input { width: 100%; padding: 0 9px; }
.location-city-search-wrap > input::placeholder { color: #afb5c1; }
.location-search-spinner {
  position: absolute;
  top: 8px;
  right: 10px;
  width: 13px;
  height: 13px;
  border: 2px solid rgba(176,220,239,.25);
  border-top-color: #7ed9f3;
  border-radius: 50%;
  animation: location-spin .75s linear infinite;
}
@keyframes location-spin { to { transform: rotate(360deg); } }
.location-city-results {
  position: absolute;
  z-index: 8;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  max-height: 230px;
  overflow-y: auto;
  border: 1px solid #63809b;
  border-radius: 2px;
  background: #141d2b;
  box-shadow: 0 12px 30px rgba(0,0,0,.55);
}
.location-city-results button {
  width: 100%;
  min-height: 42px;
  padding: 6px 9px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  border: 0;
  border-bottom: 1px solid rgba(165,190,211,.13);
  background: transparent;
  color: #e9f1f7;
  text-align: left;
  cursor: pointer;
}
.location-city-results button:hover { background: #29455d; }
.location-city-results button > span:first-child { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.location-city-results strong { overflow: hidden; color: #f5f8fc; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.location-city-results small { color: #9cb2c5; font: 9px ui-monospace, monospace; }
.location-city-result-coords { flex: 0 0 auto; color: #7fd0e6; font: 8px ui-monospace, monospace; }
.location-search-note,
.location-selected-city {
  min-height: 18px;
  margin-top: 6px;
  color: #98a8bb;
  font: 8px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.location-selected-city { color: #9be0b4; font-weight: 800; }
.location-search-note.error { color: #ff9a9f; }
.location-coordinate-row {
  display: grid;
  grid-template-columns: 39px 54px minmax(0, 1fr);
  align-items: center;
  gap: 7px;
  margin-bottom: 6px;
  color: #d9e2ed;
  font: 700 10px 'DM Sans', sans-serif;
}
.location-coordinate-row > span { color: #e2e8ef; }
.location-coordinate-row > select {
  width: 54px;
  height: 29px;
  border: 1px solid #53677d;
  border-radius: 2px;
  background: #111923;
  color: #f2f6fa;
  font: 800 11px ui-monospace, monospace;
}
.location-coordinate-row > input { width: 100%; padding: 0 9px; text-align: center; font-variant-numeric: tabular-nums; }
.location-control-card > small {
  display: block;
  margin-top: 3px;
  color: #8e9db0;
  font: 8px/1.35 ui-monospace, monospace;
}
.location-format-row {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr);
  align-items: center;
  gap: 7px;
  margin-bottom: 6px;
  color: #e0e5ed;
  font: 700 10px 'DM Sans', sans-serif;
}
.location-format-row > select,
.location-format-row > input { width: 100%; padding: 0 9px; }
.location-format-row > select { font-size: 10px; }
.location-format-row > input { text-align: center; font-variant-numeric: tabular-nums; }
.location-placement-error {
  padding: 8px 10px;
  border: 1px solid #8e4149;
  border-radius: 2px;
  background: rgba(91, 24, 35, .45);
  color: #ffb6bc;
  font: 10px/1.4 'DM Sans', sans-serif;
}
.location-placement-actions {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 10px;
}
.location-placement-actions button {
  min-height: 37px;
  border: 1px solid rgba(194,216,233,.55);
  border-radius: 3px;
  color: #f7fbff;
  font: 800 9px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  letter-spacing: .055em;
  cursor: pointer;
  transition: filter .12s ease, transform .12s ease;
}
.location-placement-actions button:hover:not(:disabled) { filter: brightness(1.17); transform: translateY(-1px); }
.location-placement-actions button:disabled { opacity: .55; cursor: wait; }
.location-current-button { background: #356582; }
.location-apply-button { background: #38844f; }
.location-placement-credit {
  color: #697e91;
  text-align: right;
  font: 7px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  letter-spacing: .08em;
}
@media (max-width: 850px) {
  .location-placement-overlay { padding: 8px; }
  .location-placement-window { max-height: calc(100dvh - 16px); padding: 8px; gap: 8px; }
  .location-map-area { height: clamp(225px, 42vh, 410px); }
  .location-placement-controls { grid-template-columns: 1fr 1fr; }
  .location-city-card { grid-column: 1 / -1; }
}
@media (max-width: 560px) {
  .location-placement-header h2 { font-size: 15px; }
  .location-map-area { height: 34vh; min-height: 190px; }
  .location-placement-controls { grid-template-columns: 1fr; }
  .location-city-card { grid-column: auto; }
  .location-control-card { min-height: auto; }
  .location-map-hint { max-width: calc(100% - 20px); font-size: 6px; white-space: normal; }
  .location-map-coordinate-readout { font-size: 7px; }
  .location-placement-actions { grid-template-columns: 1fr; gap: 7px; }
}
'''


def main() -> int:
    web_root = locate_web_root()
    app_path = web_root / "frontend/src/App.tsx"
    api_path = web_root / "frontend/src/api.ts"
    backend_path = web_root / "backend/app/main.py"
    component_dir = web_root / "frontend/src/components/location-placement"
    component_path = component_dir / "LocationPlacement.tsx"
    component_css_path = component_dir / "location-placement.css"

    app = app_path.read_text(encoding="utf-8")
    api = api_path.read_text(encoding="utf-8")
    backend = backend_path.read_text(encoding="utf-8")

    if "./components/location-placement/LocationPlacement" in app:
        print("Location Placement already appears to be installed. No files changed.")
        return 0

    app = replace_once(
        app,
        "import { EclipseCatalog } from './components/eclipse-catalog/EclipseCatalog';\n",
        "import { EclipseCatalog } from './components/eclipse-catalog/EclipseCatalog';\nimport { LocationPlacement } from './components/location-placement/LocationPlacement';\n",
        "App LocationPlacement import",
    )
    app = replace_once(
        app,
        "  const [mainMenuOpen, setMainMenuOpen] = useState(false);\n  const [activeMainMenuEntry, setActiveMainMenuEntry] = useState('catalog');",
        "  const [mainMenuOpen, setMainMenuOpen] = useState(false);\n  const [locationPlacementOpen, setLocationPlacementOpen] = useState(false);\n  const [activeMainMenuEntry, setActiveMainMenuEntry] = useState('catalog');",
        "App Location Placement state",
    )
    app = replace_once(
        app,
        "    if (entry.id === 'exit') {\n      setMapNotice('Close this browser tab to exit the web application.');\n      return;\n    }\n",
        "    if (entry.id === 'location') {\n      setLocalCircumstancesOpen(false);\n      setEclipseCalculatorOpen(false);\n      setEclipsePanelOpen(false);\n      setLocationPlacementOpen(true);\n      setMapNotice('');\n      return;\n    }\n    if (entry.id === 'exit') {\n      setMapNotice('Close this browser tab to exit the web application.');\n      return;\n    }\n",
        "Location menu selection handler",
    )

    apply_handler = r'''  const handleApplyLocationPlacement = useCallback((location: { latitude: number; longitude: number; elevation_m: number }) => {
    const currentViewer = viewerRef.current;
    const state = droneStateRef.current;
    if (!currentViewer || currentViewer.isDestroyed() || !state) {
      setMapNotice('The 3D simulator is not ready yet. Wait for the globe and drone to finish loading.');
      return;
    }

    const lat = location.latitude;
    const lon = wrapLongitude(location.longitude);
    const elevationM = location.elevation_m;
    const ticket = ++cityTeleportRequestIdRef.current;

    // Applying a location is a deliberate observer teleport, not a flight input.
    cameraAnchorTransformRef.current = null;
    cameraAnchorInverseRef.current = null;
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;
    state.latitude = lat;
    state.longitude = lon;
    state.velocityEast = 0;
    state.velocityNorth = 0;
    state.velocityUp = 0;
    droneAltitudeOffsetRef.current = DRONE_START_REFERENCE_OFFSET_M;
    droneReferenceElevationRef.current = elevationM;
    state.altitude = elevationM + DRONE_START_REFERENCE_OFFSET_M;

    cameraModeRef.current = 'ground';
    setCameraMode('ground');
    setLatitude(lat.toFixed(5));
    setLongitude(lon.toFixed(5));
    setElevation(elevationM.toFixed(1));
    setResult(null);
    setLocalCircumstancesResult(null);
    setLocalCircumstancesOpen(false);
    setEclipsePanelOpen(false);
    setEclipseCalculatorOpen(false);
    setLocationPlacementOpen(false);
    setMainMenuOpen(false);
    currentViewer.entities.removeById('eclipse-observer');
    setDroneTelemetry((current) => ({
      ...current,
      altitude: DRONE_START_REFERENCE_OFFSET_M,
      absoluteAltitude: elevationM + DRONE_START_REFERENCE_OFFSET_M,
      speed: 0,
      verticalSpeed: 0,
      latitude: lat,
      longitude: lon,
    }));
    setMapNotice(`Observer location applied · ${lat.toFixed(5)}°, ${lon.toFixed(5)}° · ${elevationM.toFixed(1)} m. Refining terrain height…`);

    const provider = terrainProviderRef.current;
    if (provider) {
      void sampleGroundHeight(provider, lon, lat).then((groundHeight) => {
        const liveState = droneStateRef.current;
        if (
          ticket !== cityTeleportRequestIdRef.current ||
          viewerRef.current !== currentViewer ||
          currentViewer.isDestroyed() ||
          !liveState ||
          groundHeight === null
        ) return;
        if (Math.abs(liveState.longitude - lon) > 1e-9 || Math.abs(liveState.latitude - lat) > 1e-9) return;
        droneReferenceElevationRef.current = groundHeight;
        liveState.altitude = groundHeight + droneAltitudeOffsetRef.current;
        cameraAnchorTransformRef.current = null;
        cameraAnchorInverseRef.current = null;
        setDroneTelemetry((current) => ({
          ...current,
          absoluteAltitude: groundHeight + droneAltitudeOffsetRef.current,
        }));
        setMapNotice(`Observer location applied · ${lat.toFixed(5)}°, ${lon.toFixed(5)}° · terrain ${groundHeight.toFixed(1)} m WGS84.`);
        currentViewer.scene.requestRender();
      }).catch((terrainError) => {
        console.warn('[Location Placement] Terrain refinement failed; using entered altitude.', terrainError);
        if (ticket === cityTeleportRequestIdRef.current) {
          setMapNotice('Observer location applied. Terrain refinement unavailable; using the entered altitude.');
        }
      });
    } else {
      setMapNotice('Observer location applied. Detailed terrain is not available; using the entered altitude.');
    }
    currentViewer.scene.requestRender();
  }, []);

'''
    app = replace_once(
        app,
        "  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';",
        apply_handler + "  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';",
        "Location Placement apply handler",
    )

    render_component = r'''      {locationPlacementOpen && (
        <LocationPlacement
          initialLocation={{
            latitude: droneTelemetry.latitude,
            longitude: droneTelemetry.longitude,
            elevation_m: elevation.trim() !== '' && Number.isFinite(Number(elevation)) ? Number(elevation) : droneTelemetry.absoluteAltitude,
          }}
          onClose={() => setLocationPlacementOpen(false)}
          onApply={handleApplyLocationPlacement}
        />
      )}

'''
    app = replace_once(
        app,
        "      <div className=\"brand-lockup\">",
        render_component + "      <div className=\"brand-lockup\">",
        "Location Placement render slot",
    )

    api = replace_once(
        api,
        "export const calculatePath = (payload: Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>) =>\n  postJson<FeatureCollection>('/api/v1/eclipse/path', payload);\n",
        """export const calculatePath = (payload: Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>) =>
  postJson<FeatureCollection>('/api/v1/eclipse/path', payload);

export type LocationSearchResult = {
  city: string;
  country: string;
  latitude: number;
  longitude: number;
  altitude_m: number;
};

export type LocationSearchResponse = {
  query: string;
  total: number;
  results: LocationSearchResult[];
};

export async function searchLocationCities(query: string, signal?: AbortSignal): Promise<LocationSearchResponse> {
  const params = new URLSearchParams({ q: query, limit: '12' });
  const response = await fetch(`${API_BASE}/api/v1/location/search?${params.toString()}`, { signal });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `City search failed (${response.status})`);
  return body as LocationSearchResponse;
}
""",
        "Location search API helper",
    )

    backend = replace_once(
        backend,
        "import os\nfrom contextlib import asynccontextmanager\n",
        "import csv\nimport os\nfrom functools import lru_cache\nfrom contextlib import asynccontextmanager\n",
        "backend CSV and cache imports",
    )

    backend_search = r'''

@lru_cache(maxsize=1)
def _load_location_search_index(csv_path: str) -> tuple[dict[str, object], ...]:
    """Load the complete CountryPoints city dataset once for location autocomplete."""
    rows: list[dict[str, object]] = []
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        for row in reader:
            try:
                city = (row.get("City") or "").strip()
                country = (row.get("Country") or "").strip()
                latitude = float(row.get("Latitude", ""))
                longitude = float(row.get("Longitude", ""))
                altitude_m = float(row.get("Elevation_m") or 0.0)
                if not city or not country:
                    continue
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    continue
                rows.append({
                    "city": city,
                    "country": country,
                    "latitude": latitude,
                    "longitude": longitude,
                    "altitude_m": altitude_m,
                })
            except (TypeError, ValueError, OverflowError):
                continue
    return tuple(rows)


@app.get("/api/v1/location/search")
def search_location_cities(
    q: str = Query(min_length=2, max_length=100),
    limit: int = Query(default=12, ge=1, le=30),
):
    """Search all entries in CountryPoints.csv, independently of eclipse visibility."""
    csv_path = catalog.paths.countries
    if not csv_path.is_file():
        raise HTTPException(status_code=503, detail=f"CountryPoints.csv was not found: {csv_path}")
    try:
        rows = _load_location_search_index(str(csv_path.resolve()))
    except (OSError, csv.Error) as exc:
        raise HTTPException(status_code=503, detail=f"Could not load the city database: {exc}") from exc

    needle = q.strip().casefold()
    if len(needle) < 2:
        return {"query": q, "total": 0, "results": []}

    matches: list[tuple[int, str, str, dict[str, object]]] = []
    for row in rows:
        city = str(row["city"])
        country = str(row["country"])
        city_key = city.casefold()
        country_key = country.casefold()
        if needle not in city_key and needle not in country_key:
            continue
        if city_key == needle:
            rank = 0
        elif city_key.startswith(needle):
            rank = 1
        elif country_key.startswith(needle):
            rank = 2
        elif needle in city_key:
            rank = 3
        else:
            rank = 4
        matches.append((rank, city_key, country_key, row))

    matches.sort(key=lambda item: (item[0], item[1], item[2]))
    return {
        "query": q,
        "total": len(matches),
        "results": [item[3] for item in matches[:limit]],
    }
'''
    backend = replace_once(
        backend,
        "@app.get(\"/api/v1/eclipse/catalog\")\ndef list_eclipse_catalog(\n",
        backend_search + "\n\n@app.get(\"/api/v1/eclipse/catalog\")\ndef list_eclipse_catalog(\n",
        "backend location search endpoint insertion",
    )

    # Validate that the source changes connect from menu -> component -> city API -> CSV endpoint.
    checks = {
        "App imports LocationPlacement": "./components/location-placement/LocationPlacement" in app,
        "Location menu opens the panel": "setLocationPlacementOpen(true)" in app,
        "Location apply handler updates drone": "handleApplyLocationPlacement" in app and "state.longitude = lon" in app,
        "Panel rendered": "<LocationPlacement" in app,
        "API search function": "searchLocationCities" in api,
        "Backend city search route": '@app.get("/api/v1/location/search")' in backend,
        "CountryPoints CSV used": "catalog.paths.countries" in backend_search,
        "DD/DM/DMM/DMS formats": all(x in LOCATION_COMPONENT for x in ["value=\"dd\"", "value=\"dm\"", "value=\"dmm\"", "value=\"dms\""]),
        "No shadow teleport button": "TELEPORT TO SHADOW" not in LOCATION_COMPONENT,
    }
    if not all(checks.values()):
        failures = [name for name, passed in checks.items() if not passed]
        raise RuntimeError("Validation failed: " + ", ".join(failures) + ". No files were modified.")

    # Make all backups outside the repository before writing anything.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = Path.home() / ".eclipse-simulator-backups" / f"location-placement-{stamp}"
    existing_files = [app_path, api_path, backend_path]
    for path in existing_files:
        relative = path.relative_to(web_root)
        backup = backup_root / relative
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup)
    if component_dir.exists():
        shutil.copytree(component_dir, backup_root / "frontend/src/components/location-placement")

    component_dir.mkdir(parents=True, exist_ok=True)
    app_path.write_text(app, encoding="utf-8")
    api_path.write_text(api, encoding="utf-8")
    backend_path.write_text(backend, encoding="utf-8")
    component_path.write_text(LOCATION_COMPONENT, encoding="utf-8")
    component_css_path.write_text(LOCATION_CSS, encoding="utf-8")

    print("Location Placement installed.")
    print(f"Project: {web_root}")
    print(f"Backups: {backup_root}")
    print("Created:")
    print(f"  - {component_path.relative_to(web_root)}")
    print(f"  - {component_css_path.relative_to(web_root)}")
    print("Updated:")
    for path in (app_path, api_path, backend_path):
        print(f"  - {path.relative_to(web_root)}")
    print("\nNext checks:")
    print("  1. In frontend/: npm run build")
    print("  2. In backend/: python -m compileall -q app")
    print("  3. Restart FastAPI and Vite, then open MENU > Location Placement.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
