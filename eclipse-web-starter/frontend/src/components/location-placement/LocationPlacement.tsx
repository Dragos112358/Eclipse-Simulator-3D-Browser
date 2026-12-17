import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type WheelEvent as ReactWheelEvent } from 'react';
import { searchLocationCities, type LocationSearchResult } from '../../api';
import './location-placement.css';

type CoordinateFormat = 'dd' | 'dm' | 'dmm' | 'dms';
type LocationDraft = { latitude: number; longitude: number; elevation_m: number };
type Props = {
  initialLocation: LocationDraft;
  onClose: () => void;
  onApply: (location: LocationDraft) => void;
  altitudeMode?: 'msl' | 'agl';
};

// LOCATION_PLACEMENT_ALTITUDE_MODE_V1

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

export function LocationPlacement({ initialLocation, onClose, onApply, altitudeMode = 'msl' }: Props) {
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
  const [isMapDragging, setIsMapDragging] = useState(false);
  const mapAreaRef = useRef<HTMLDivElement>(null);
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
    if (altitudeMode === 'msl') setAltitudeText(String(Math.round(city.altitude_m)));
  };

  const changeFormat = (nextFormat: CoordinateFormat) => {
    const currentLatitude = latitudeAbsolute ?? Math.abs(initialLocation.latitude);
    const currentLongitude = longitudeAbsolute ?? Math.abs(initialLocation.longitude);
    setCoordinateFormat(nextFormat);
    setLatitudeText(formatCoordinate(currentLatitude, nextFormat));
    setLongitudeText(formatCoordinate(currentLongitude, nextFormat));
  };

  /* MAP_DRAG_PAN_AND_CURSOR_ZOOM */
  const zoomMapAt = (clientX: number, clientY: number, factor: number) => {
    const area = mapAreaRef.current;
    if (!area) return;
    const rect = area.getBoundingClientRect();
    const anchorX = clientX - rect.left - rect.width / 2;
    const anchorY = clientY - rect.top - rect.height / 2;

    setMapTransform((current) => {
      const zoom = Math.min(8, Math.max(1, current.zoom * factor));
      const ratio = zoom / current.zoom;
      const maxPanX = Math.max(0, rect.width * (zoom - 1) / 2);
      const maxPanY = Math.max(0, rect.height * (zoom - 1) / 2);
      const x = anchorX * (1 - ratio) + current.x * ratio;
      const y = anchorY * (1 - ratio) + current.y * ratio;
      return {
        zoom,
        x: Math.min(maxPanX, Math.max(-maxPanX, x)),
        y: Math.min(maxPanY, Math.max(-maxPanY, y)),
      };
    });
  };

  const zoomMapBy = (factor: number) => {
    const rect = mapAreaRef.current?.getBoundingClientRect();
    if (!rect) return;
    zoomMapAt(rect.left + rect.width / 2, rect.top + rect.height / 2, factor);
  };

  const handleMapPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement | null)?.closest('.location-map-zoom')) return;
    // Left drag pans the map; a short left click still selects coordinates.
    // Right drag remains available as an alternative pan gesture.
    if (event.button !== 0 && event.button !== 2) return;

    event.preventDefault();
    mapPointerRef.current = {
      pointerId: event.pointerId,
      button: event.button,
      startX: event.clientX,
      startY: event.clientY,
      startOffsetX: mapTransform.x,
      startOffsetY: mapTransform.y,
      moved: false,
    };
    setIsMapDragging(false);
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handleMapPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = mapPointerRef.current;
    if (!pointer || pointer.pointerId !== event.pointerId) return;

    const dx = event.clientX - pointer.startX;
    const dy = event.clientY - pointer.startY;
    if (!pointer.moved && Math.hypot(dx, dy) > 4) {
      pointer.moved = true;
      setIsMapDragging(true);
    }
    if (!pointer.moved) return;

    const rect = mapAreaRef.current?.getBoundingClientRect();
    if (!rect) return;
    setMapTransform((current) => {
      // Keep the map covering the viewport: dragging cannot expose empty edges.
      const maxPanX = Math.max(0, rect.width * (current.zoom - 1) / 2);
      const maxPanY = Math.max(0, rect.height * (current.zoom - 1) / 2);
      const x = pointer.startOffsetX + dx;
      const y = pointer.startOffsetY + dy;
      return {
        ...current,
        x: Math.min(maxPanX, Math.max(-maxPanX, x)),
        y: Math.min(maxPanY, Math.max(-maxPanY, y)),
      };
    });
  };

  const handleMapPointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = mapPointerRef.current;
    if (!pointer || pointer.pointerId !== event.pointerId) return;
    mapPointerRef.current = null;
    setIsMapDragging(false);

    // A right click is never a location pick. A moved left pointer is a pan.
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
    // Zoom toward the point under the pointer, just like a desktop map.
    zoomMapAt(event.clientX, event.clientY, Math.exp(-event.deltaY * 0.0012));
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
        if (altitudeMode === 'msl') setAltitudeText(String(Math.round(altitude ?? 0)));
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
          ref={mapAreaRef}
          className={`location-map-area ${isMapDragging ? 'is-dragging' : ''}`}
          onPointerDown={handleMapPointerDown}
          onPointerMove={handleMapPointerMove}
          onPointerUp={handleMapPointerUp}
          onPointerCancel={() => { mapPointerRef.current = null; setIsMapDragging(false); }}
          onLostPointerCapture={() => { mapPointerRef.current = null; setIsMapDragging(false); }}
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
          <div className="location-map-hint">DRAG · PAN MAP &nbsp;|&nbsp; CLICK · PICK LOCATION &nbsp;|&nbsp; SCROLL · ZOOM</div>
          <div className="location-map-zoom">
            <button type="button" onClick={() => zoomMapBy(1.25)} aria-label="Zoom in">+</button>
            <button type="button" onClick={() => zoomMapBy(1 / 1.25)} aria-label="Zoom out">−</button>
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
            <label className="location-format-row"><span>{altitudeMode === 'agl' ? 'Alt AGL (m):' : 'Alt MSL (m):'}</span>
              <input type="number" value={altitudeText} onChange={(event) => setAltitudeText(event.target.value)} min={-500} max={100000} step="1"/>
            </label>
            <small>{altitudeMode === 'agl' ? 'Drone height above the local ground, in metres.' : 'Altitude above mean sea level, in metres.'}</small>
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
