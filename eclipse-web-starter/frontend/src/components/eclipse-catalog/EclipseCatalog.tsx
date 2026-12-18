import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { fetchCatalogCountries, fetchEclipseCatalog, fetchEclipseCities, fetchEclipseDetails } from './catalog-api';
import type { EclipseCatalogDetails, EclipseCatalogEvent, EclipseCatalogKind, EclipseCityRow, EclipseObserver } from './types';
import './eclipse-catalog.css';

const SOLAR_FILTERS = [
  { key: 'total', label: 'Total', color: 'total' },
  { key: 'partial', label: 'Partial', color: 'partial' },
  { key: 'annular', label: 'Annular', color: 'annular' },
  { key: 'hybrid', label: 'Hybrid', color: 'hybrid' },
] as const;

const LUNAR_FILTERS = [
  { key: 'penumbral_partial', label: 'Penumbral Partial', color: 'penumbral-partial' },
  { key: 'penumbral_total', label: 'Penumbral Total', color: 'penumbral-total' },
  { key: 'umbral_partial', label: 'Umbral Partial', color: 'umbral-partial' },
  { key: 'umbral_total', label: 'Umbral Total', color: 'umbral-total' },
  { key: 'umbral_central', label: 'Umbral Central', color: 'umbral-central' },
] as const;

type Props = {
  open: boolean;
  observer: EclipseObserver;
  onClose: () => void;
  onOpenCalculator: () => void;
  onView: (event: EclipseCatalogEvent) => void;
  onTeleportToCity: (event: EclipseCatalogEvent, city: EclipseCityRow) => void;
};

function formatUtcHour(value: number): string {
  const normalized = ((value % 24) + 24) % 24;
  const hours = Math.floor(normalized);
  const minutesValue = (normalized - hours) * 60;
  const minutes = Math.floor(minutesValue);
  const seconds = Math.round((minutesValue - minutes) * 60);
  const carryMinutes = seconds >= 60 ? 1 : 0;
  const shownSeconds = seconds >= 60 ? 0 : seconds;
  const shownMinutes = minutes + carryMinutes;
  const finalHours = shownMinutes >= 60 ? (hours + 1) % 24 : hours;
  return `${String(finalHours).padStart(2, '0')}:${String(shownMinutes % 60).padStart(2, '0')}:${String(shownSeconds).padStart(2, '0')}`;
}

function csvCell(value: string | number): string {
  return `"${String(value).replace(/"/g, '""')}"`;
}

function formatMagnitude(event: EclipseCatalogEvent): string {
  if (event.kind === 'lunar') {
    const value = event.magnitude_label === 'Pmag' ? event.pmag : event.umag;
    return `${event.magnitude_label ?? 'Mag'} ${(value ?? event.magnitude).toFixed(3)}`;
  }
  return `${((event.coverage ?? event.magnitude) * 100).toFixed(1)}%`;
}

export function EclipseCatalog({ open, observer, onClose, onOpenCalculator, onView, onTeleportToCity }: Props) {
  const [kind, setKind] = useState<EclipseCatalogKind>('solar');
  const [sort, setSort] = useState('date_asc');
  const [solarTypes, setSolarTypes] = useState<string[]>(SOLAR_FILTERS.map((filter) => filter.key));
  const [lunarTypes, setLunarTypes] = useState<string[]>(LUNAR_FILTERS.map((filter) => filter.key));
  const [filterOpen, setFilterOpen] = useState(false);
  const [minYear, setMinYear] = useState('-13000');
  const [maxYear, setMaxYear] = useState('17000');
  const [appliedMinYear, setAppliedMinYear] = useState(-13000);
  const [appliedMaxYear, setAppliedMaxYear] = useState(17000);
  const [location, setLocation] = useState<'all' | 'drone' | 'country'>('all');
  const [country, setCountry] = useState('');
  const [countries, setCountries] = useState<string[]>([]);
  const [sarosFilter, setSarosFilter] = useState<number | null>(null);
  const [reloadVersion, setReloadVersion] = useState(0);
  const [events, setEvents] = useState<EclipseCatalogEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [catalogAvailable, setCatalogAvailable] = useState(true);
  const [catalogMessage, setCatalogMessage] = useState('');
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState('');
  const [page, setPage] = useState<'list' | 'details'>('list');
  const [selectedEvent, setSelectedEvent] = useState<EclipseCatalogEvent | null>(null);
  const [details, setDetails] = useState<EclipseCatalogDetails | null>(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [citySearch, setCitySearch] = useState('');
  const [cityRows, setCityRows] = useState<EclipseCityRow[]>([]);
  const [cityTotal, setCityTotal] = useState(0);
  const [cityFilteredTotal, setCityFilteredTotal] = useState(0);
  const [cityCountriesCount, setCityCountriesCount] = useState(0);
  const [cityHasMore, setCityHasMore] = useState(false);
  const [cityLoading, setCityLoading] = useState(false);
  const [cityError, setCityError] = useState('');
  const observerRef = useRef(observer);

  // The drone telemetry updates continuously. Keep the latest coordinates, but
  // only run a catalogue request when the user changes a filter or presses Search.
  useEffect(() => {
    observerRef.current = observer;
  }, [observer.latitude, observer.longitude, observer.elevation_m]);

  const availableFilters = kind === 'solar' ? SOLAR_FILTERS : LUNAR_FILTERS;
  const activeTypes = kind === 'solar' ? solarTypes : lunarTypes;
  const activeTypesKey = activeTypes.join(',');
  const filterLabel = useMemo(() => {
    if (activeTypes.length === availableFilters.length) return 'Filter: All';
    if (activeTypes.length === 0) return 'Filter: None';
    return activeTypes.map((key) => availableFilters.find((filter) => filter.key === key)?.label ?? key).join(', ');
  }, [activeTypes, availableFilters]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    void fetchCatalogCountries()
      .then((values) => { if (!cancelled) setCountries(values); })
      .catch(() => { if (!cancelled) setCountries([]); });
    return () => { cancelled = true; };
  }, [open]);

  useEffect(() => {
    if (!open || page !== 'list') return;
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setError('');
      setEvents([]);
      setTotal(0);
      setHasMore(false);
      setCatalogMessage('');
      try {
        const response = await fetchEclipseCatalog({
          kind,
          minYear: appliedMinYear,
          maxYear: appliedMaxYear,
          sort,
          types: activeTypes,
          saros: sarosFilter,
          offset: 0,
          limit: 50,
          location: kind === 'lunar' ? 'all' : location,
          observer: observerRef.current,
          country,
        });
        if (cancelled) return;
        setCatalogAvailable(response.catalog_available);
        setCatalogMessage(response.message ?? '');
        setEvents(response.events ?? []);
        setTotal(response.total ?? 0);
        setHasMore(Boolean(response.has_more));
      } catch (loadError) {
        if (!cancelled) setError(loadError instanceof Error ? loadError.message : String(loadError));
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void load();
    return () => { cancelled = true; };
  }, [open, page, kind, sort, activeTypesKey, sarosFilter, reloadVersion, location, country, appliedMinYear, appliedMaxYear]);

  const changeKind = useCallback((next: EclipseCatalogKind) => {
    setKind(next);
    setSort('date_asc');
    setFilterOpen(false);
    setSarosFilter(null);
    if (next === 'lunar') setLocation('all');
  }, []);

  const toggleType = useCallback((key: string) => {
    if (kind === 'solar') {
      setSolarTypes((current) => current.includes(key) ? current.filter((value) => value !== key) : [...current, key]);
    } else {
      setLunarTypes((current) => current.includes(key) ? current.filter((value) => value !== key) : [...current, key]);
    }
  }, [kind]);

  const loadMore = useCallback(async () => {
    if (loadingMore || !hasMore) return;
    setLoadingMore(true);
    setError('');
    try {
      const response = await fetchEclipseCatalog({
        kind,
        minYear: appliedMinYear,
        maxYear: appliedMaxYear,
        sort,
        types: activeTypes,
        saros: sarosFilter,
        offset: events.length,
        limit: 50,
        location: kind === 'lunar' ? 'all' : location,
        observer: observerRef.current,
        country,
      });
      setEvents((current) => [...current, ...(response.events ?? [])]);
      setHasMore(Boolean(response.has_more));
      setTotal(response.total ?? total);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : String(loadError));
    } finally {
      setLoadingMore(false);
    }
  }, [loadingMore, hasMore, appliedMinYear, appliedMaxYear, kind, sort, activeTypes, sarosFilter, events.length, location, country, total]);

  const applyYearFilter = useCallback(() => {
    const minInput = Number.parseInt(minYear, 10);
    const maxInput = Number.parseInt(maxYear, 10);
    if (!Number.isInteger(minInput) || !Number.isInteger(maxInput)) {
      setError('Enter valid minimum and maximum years.');
      return;
    }
    let nextMin = Math.min(17000, Math.max(-13000, minInput));
    let nextMax = Math.min(17000, Math.max(-13000, maxInput));
    if (nextMin > nextMax) [nextMin, nextMax] = [nextMax, nextMin];
    setMinYear(String(nextMin));
    setMaxYear(String(nextMax));
    setAppliedMinYear(nextMin);
    setAppliedMaxYear(nextMax);
    setReloadVersion((value) => value + 1);
    setError('');
  }, [minYear, maxYear]);

  const applySaros = useCallback((event: EclipseCatalogEvent) => {
    setSarosFilter(event.saros);
    setPage('list');
    setFilterOpen(false);
  }, []);

  const openDetails = useCallback(async (event: EclipseCatalogEvent) => {
    setSelectedEvent(event);
    setPage('details');
    setDetails(null);
    setCitySearch('');
    setCityRows([]);
    setCityTotal(0);
    setCityFilteredTotal(0);
    setCityCountriesCount(0);
    setCityHasMore(false);
    setCityError('');
    setDetailsLoading(true);
    setError('');
    try {
      const response = await fetchEclipseDetails(event.id);
      setDetails(response);
    } catch (detailError) {
      setError(detailError instanceof Error ? detailError.message : String(detailError));
    } finally {
      setDetailsLoading(false);
    }
  }, []);

  // Search and paging use the original Server.py city solver through FastAPI.
  // The backend caches each event's complete visibility solution, so typing
  // into this field only filters the already-computed result set.
  useEffect(() => {
    if (page !== 'details' || !selectedEvent || !details?.cities_available) return;
    let cancelled = false;
    const timeout = window.setTimeout(async () => {
      setCityLoading(true);
      setCityError('');
      try {
        const response = await fetchEclipseCities(selectedEvent.id, citySearch, 0, 250);
        if (cancelled) return;
        setCityRows(response.cities ?? []);
        setCityTotal(response.total ?? 0);
        setCityFilteredTotal(response.filtered_total ?? 0);
        setCityCountriesCount(response.countries_count ?? 0);
        setCityHasMore(Boolean(response.has_more));
      } catch (loadError) {
        if (!cancelled) {
          setCityRows([]);
          setCityError(loadError instanceof Error ? loadError.message : String(loadError));
        }
      } finally {
        if (!cancelled) setCityLoading(false);
      }
    }, citySearch ? 220 : 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timeout);
    };
  }, [page, selectedEvent?.id, details?.cities_available, citySearch]);

  const loadMoreCities = useCallback(async () => {
    if (!selectedEvent || cityLoading || !cityHasMore) return;
    setCityLoading(true);
    setCityError('');
    try {
      const response = await fetchEclipseCities(selectedEvent.id, citySearch, cityRows.length, 250);
      setCityRows((current) => [...current, ...(response.cities ?? [])]);
      setCityHasMore(Boolean(response.has_more));
      setCityFilteredTotal(response.filtered_total ?? cityFilteredTotal);
    } catch (loadError) {
      setCityError(loadError instanceof Error ? loadError.message : String(loadError));
    } finally {
      setCityLoading(false);
    }
  }, [selectedEvent, cityLoading, cityHasMore, citySearch, cityRows.length, cityFilteredTotal]);

  const backToList = useCallback(() => {
    setPage('list');
    setSelectedEvent(null);
    setDetails(null);
  }, []);

  const resetSaros = useCallback(() => setSarosFilter(null), []);

  const exportCityReport = useCallback(async (format: 'csv' | 'txt') => {
    if (!selectedEvent || !details?.cities_available) return;
    setCityError('');
    try {
      const response = await fetchEclipseCities(selectedEvent.id, citySearch, 0, 10000);
      const rows = response.cities ?? [];
      const lines = format === 'csv'
        ? [
            ['Rank', 'City', 'Country', 'Latitude', 'Longitude', 'Altitude (m)', 'Local Magnitude', 'Offset from Maximum (min)', 'Maximum UTC', 'Visibility'].map(csvCell).join(','),
            ...rows.map((row) => [
              row.rank, row.city, row.country, row.latitude.toFixed(5), row.longitude.toFixed(5),
              row.altitude_m.toFixed(1), row.magnitude.toFixed(5), row.offset_minutes.toFixed(2),
              formatUtcHour(row.max_utc_hour), row.total ? 'TOTAL' : row.central ? (selectedEvent.kind === 'solar' ? 'CENTRAL' : 'PARTIAL') : (selectedEvent.kind === 'solar' ? 'PARTIAL / VISIBLE' : 'MOON ABOVE HORIZON'),
            ].map(csvCell).join(',')),
          ].join('\n')
        : [
            'ECLIPSE SIMULATOR — CITY VISIBILITY REPORT',
            `Event: ${selectedEvent.name}`,
            `Date: ${selectedEvent.date_label} · ${selectedEvent.utc_label}`,
            `Visible cities: ${response.filtered_total} · Countries: ${response.countries_count}`,
            '',
            'RANK | CITY | COUNTRY | LAT | LON | ALT m | LOCAL MAG | OFFSET min | MAX UTC | VISIBILITY',
            ...rows.map((row) => [
              row.rank, row.city, row.country, row.latitude.toFixed(5), row.longitude.toFixed(5),
              row.altitude_m.toFixed(1), row.magnitude.toFixed(5), row.offset_minutes.toFixed(2),
              formatUtcHour(row.max_utc_hour), row.total ? 'TOTAL' : row.central ? (selectedEvent.kind === 'solar' ? 'CENTRAL' : 'PARTIAL') : (selectedEvent.kind === 'solar' ? 'PARTIAL / VISIBLE' : 'MOON ABOVE HORIZON'),
            ].join(' | ')),
          ].join('\n');
      const blob = new Blob([`\uFEFF${lines}`], { type: format === 'csv' ? 'text/csv;charset=utf-8' : 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${selectedEvent.id}-cities.${format}`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (exportError) {
      setCityError(exportError instanceof Error ? exportError.message : String(exportError));
    }
  }, [selectedEvent, details, citySearch]);

  if (!open) return null;

  return (
    <div className="eclipse-catalog-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="eclipse-catalog-window" role="dialog" aria-modal="true" aria-label="Eclipse catalogue">
        <header className="eclipse-catalog-header">
          <div className="eclipse-catalog-title-wrap">
            {page === 'details' && <button className="eclipse-catalog-back" type="button" onClick={backToList}>‹ BACK</button>}
            <div className="eclipse-catalog-title-block">
              <span className="eclipse-catalog-kicker">ASTRONOMICAL EVENT DATABASE</span>
              <h2>{page === 'details' ? 'ECLIPSE DETAILS' : 'ECLIPSE CATALOGUE'}</h2>
            </div>
          </div>
          <div className="eclipse-catalog-header-actions">
            {page === 'list' && <button className="eclipse-catalog-secondary" type="button" onClick={onOpenCalculator}>LOCAL CALCULATOR</button>}
            {page === 'list' && (
              <div className="eclipse-catalog-tabs" role="tablist" aria-label="Eclipse category">
                <button type="button" role="tab" aria-selected={kind === 'solar'} className={kind === 'solar' ? 'active' : ''} onClick={() => changeKind('solar')}>☼ SUN</button>
                <button type="button" role="tab" aria-selected={kind === 'lunar'} className={kind === 'lunar' ? 'active' : ''} onClick={() => changeKind('lunar')}>◐ MOON</button>
              </div>
            )}
            <button type="button" className="eclipse-catalog-close" onClick={onClose} aria-label="Close eclipse catalogue">×</button>
          </div>
        </header>

        {page === 'list' ? (
          <>
            <div className="eclipse-catalog-filterbar">
              <label className="catalog-field catalog-sort-field">
                <span>Sort by</span>
                <select value={sort} onChange={(event) => setSort(event.target.value)}>
                  <option value="date_asc">Year (Ascending)</option>
                  <option value="date_desc">Year (Descending)</option>
                  {kind === 'solar'
                    ? <option value="coverage_desc">Coverage (Max)</option>
                    : <option value="magnitude_desc">Umbral Magnitude (Umag Max)</option>}
                </select>
              </label>
              <div className="catalog-filter-menu-wrap">
                <span className="catalog-field-label">Filter</span>
                <button className={`catalog-filter-trigger ${filterOpen ? 'is-open' : ''}`} type="button" onClick={() => setFilterOpen((value) => !value)}>
                  <span>{filterLabel}</span><b>⌄</b>
                </button>
                {filterOpen && (
                  <div className={`catalog-filter-dropdown ${kind}`}>
                    {availableFilters.map((filter) => {
                      const active = activeTypes.includes(filter.key);
                      return (
                        <button
                          key={filter.key}
                          type="button"
                          className={`catalog-type-toggle ${filter.color} ${active ? 'selected' : ''}`}
                          aria-pressed={active}
                          onClick={() => toggleType(filter.key)}
                        >
                          <span className="catalog-toggle-check">{active ? '✓' : ''}</span>{filter.label}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
              <div className="catalog-year-fields">
                <label className="catalog-field"><span>Min Yr</span><input type="number" value={minYear} onChange={(event) => setMinYear(event.target.value)} /></label>
                <label className="catalog-field"><span>Max Yr</span><input type="number" value={maxYear} onChange={(event) => setMaxYear(event.target.value)} /></label>
                <button className="catalog-search-button" type="button" onClick={applyYearFilter}>SEARCH</button>
              </div>
              {kind === 'solar' && (
                <label className="catalog-field catalog-location-field">
                  <span>Location</span>
                  <select value={location} onChange={(event) => setLocation(event.target.value as 'all' | 'drone' | 'country')}>
                    <option value="all">All Locations</option>
                    <option value="drone">Only Here (Drone)</option>
                    <option value="country">Country</option>
                  </select>
                </label>
              )}
              {kind === 'solar' && location === 'country' && (
                <label className="catalog-field catalog-country-field">
                  <span>Country</span>
                  <select value={country} onChange={(event) => setCountry(event.target.value)}>
                    <option value="">Select country</option>
                    {countries.map((value) => <option key={value} value={value}>{value}</option>)}
                  </select>
                </label>
              )}
            </div>

            <div className="eclipse-catalog-list-head">
              <div><strong>{kind === 'solar' ? 'SOLAR ECLIPSES' : 'LUNAR ECLIPSES'}</strong><span>{catalogAvailable ? `${total.toLocaleString()} EVENTS FOUND` : 'CATALOGUE NOT LOADED'}</span></div>
              <span>SHOWING {events.length.toLocaleString()} / {total.toLocaleString()}</span>
            </div>

            {sarosFilter !== null && (
              <div className="catalog-saros-banner">
                <span>FILTERED BY SAROS SERIES <strong>{sarosFilter}</strong></span>
                <button type="button" onClick={resetSaros}>× CLOSE SAROS MODE</button>
              </div>
            )}

            <div className={`eclipse-catalog-list ${kind}`}>
              {loading ? (
                <div className="catalog-state"><span className="catalog-spinner"/> LOADING ORIGINAL ECLIPSE CATALOGUE…</div>
              ) : !catalogAvailable ? (
                <div className="catalog-state catalog-state-warning"><strong>ORIGINAL CATALOGUE NOT FOUND</strong><p>{catalogMessage}</p></div>
              ) : events.length === 0 ? (
                <div className="catalog-state"><strong>NO ECLIPSES MATCH THESE FILTERS</strong><p>Change the year range or activate one or more eclipse types.</p></div>
              ) : kind === 'solar' ? (
                <>
                  <div className="solar-list-header">
                    <span>DATE</span><span>ECLIPSE EVENT</span><span>TYPE</span><span>MAX COVERAGE</span><span>ACTIONS</span>
                  </div>
                  {events.map((event) => (
                    <div className="solar-eclipse-row" key={event.id}>
                      <div className="solar-date-cell"><strong>{event.date_label}</strong></div>
                      <div className="solar-name-cell"><strong>{event.name}</strong></div>
                      <div><span className={`eclipse-type-badge solar-${event.eclipse_type}`}>{event.type_label}</span></div>
                      <div className="solar-coverage-cell">{(((event.coverage ?? event.magnitude) * 100)).toFixed(1)}%</div>
                      <div className="catalog-row-actions">
                        <button type="button" className="catalog-action-view" onClick={() => onView(event)}>VIEW</button>
                        <button type="button" className="catalog-action-saros" onClick={() => applySaros(event)}>VIEW SAROS CYCLE</button>
                        <button type="button" className="catalog-action-details" onClick={() => void openDetails(event)}>DETAILS</button>
                      </div>
                    </div>
                  ))}
                </>
              ) : (
                events.map((event) => (
                  <div className="lunar-eclipse-row" key={event.id}>
                    <div className={`lunar-row-accent lunar-${event.type_number ?? 0}`}/>
                    <div className="lunar-date-cell"><strong>{event.date_label}</strong></div>
                    <div className="lunar-type-cell"><span className={`eclipse-type-badge lunar-badge-${event.type_number ?? 0}`}>{event.type_label}</span></div>
                    <div className="lunar-magnitude-cell">
                      <strong>{formatMagnitude(event)}</strong>
                      <small>MAGNITUDE</small>
                      {event.totality_duration_minutes != null && Number.isFinite(event.totality_duration_minutes) && (
                        <small className="lunar-totality-duration">TOTALITY · {event.totality_duration_minutes.toFixed(1)} MIN</small>
                      )}
                    </div>
                    <div className="catalog-row-actions">
                      <button type="button" className="catalog-action-view" onClick={() => onView(event)}>VIEW</button>
                      <button type="button" className="catalog-action-saros" onClick={() => applySaros(event)}>VIEW SAROS CYCLE</button>
                      <button type="button" className="catalog-action-details" onClick={() => void openDetails(event)}>DETAILS</button>
                    </div>
                  </div>
                ))
              )}
            </div>

            {error && <div className="catalog-error" role="alert">{error}</div>}
            <footer className="eclipse-catalog-footer">
              <div><span className="catalog-footer-dot"/> SOURCE · ORIGINAL ECLIPSE-SIMULATOR-3D CATALOGUES</div>
              <button type="button" className="catalog-load-more" onClick={() => void loadMore()} disabled={!hasMore || loadingMore || loading || !catalogAvailable}>
                {loadingMore ? 'LOADING…' : hasMore ? 'SHOW NEXT 50…' : 'END OF CATALOGUE'}
              </button>
            </footer>
          </>
        ) : (
          <div className="eclipse-catalog-details-page">
            {detailsLoading ? (
              <div className="catalog-state"><span className="catalog-spinner"/> SYNCHRONIZING ASTRONOMICAL DATA…</div>
            ) : details ? (
              <>
                <div className="catalog-details-heading">
                  <div><span className="eclipse-catalog-kicker">{kind === 'solar' ? 'SOLAR EVENT' : 'LUNAR EVENT'} · ORIGINAL CATALOGUE</span><h3>{details.title}</h3></div>
                  <span className={`eclipse-type-badge ${kind === 'solar' ? `solar-${selectedEvent?.eclipse_type ?? 'partial'}` : `lunar-badge-${selectedEvent?.type_number ?? 0}`}`}>{details.eclipse_type}</span>
                </div>
                <div className="catalog-stat-grid">
                  {details.stats.map((stat) => (
                    <div className={`catalog-stat-card accent-${stat.accent}`} key={stat.label}>
                      <i/><span>{stat.label}</span><strong>{stat.value}</strong>
                    </div>
                  ))}
                </div>
                {details.visibility_note && <p className="catalog-visibility-note">{details.visibility_note}</p>}
                <div className="catalog-cities-header">
                  <div>
                    <h4>{kind === 'solar' ? 'CITIES WITH A LOCAL SOLAR ECLIPSE' : 'CITIES ON THE LUNAR ECLIPSE NIGHT SIDE'}</h4>
                    <span>
                      {details.cities_available
                        ? `${cityFilteredTotal.toLocaleString()} MATCHES · ${cityCountriesCount.toLocaleString()} COUNTRIES · ${details.cities_dataset_points?.toLocaleString() ?? '—'} POINTS IN COUNTRYPOINTS.CSV`
                        : 'ORIGINAL SERVER.PY CITY VISIBILITY'}
                    </span>
                  </div>
                  <div className="catalog-export-actions">
                    <button type="button" disabled={!details.cities_available || cityLoading || cityFilteredTotal === 0} onClick={() => void exportCityReport('csv')}>EXPORT CSV</button>
                    <button type="button" disabled={!details.cities_available || cityLoading || cityFilteredTotal === 0} onClick={() => void exportCityReport('txt')}>EXPORT TXT</button>
                  </div>
                </div>
                <div className="catalog-cities-search"><span>⌕</span><input value={citySearch} onChange={(event) => setCitySearch(event.target.value)} placeholder="Search city or country…" disabled={!details.cities_available}/></div>
                {!details.cities_available ? (
                  <div className="catalog-cities-empty">
                    <strong>CITY VISIBILITY DATA UNAVAILABLE</strong>
                    <p>{details.cities_note || 'The original CountryPoints.csv dataset or the original Server.py astronomy engine is not available.'}</p>
                    <small>Expected data: backend/original/Content/Encoder/CountryPoints.csv</small>
                  </div>
                ) : cityError ? (
                  <div className="catalog-cities-empty catalog-cities-error"><strong>CITY VISIBILITY REQUEST FAILED</strong><p>{cityError}</p></div>
                ) : cityLoading && cityRows.length === 0 ? (
                  <div className="catalog-cities-empty"><span className="catalog-spinner"/><strong>CALCULATING VISIBLE CITIES WITH ORIGINAL SERVER.PY…</strong></div>
                ) : cityRows.length === 0 ? (
                  <div className="catalog-cities-empty">
                    <strong>{citySearch ? 'NO CITIES MATCH THIS SEARCH' : 'NO CITIES FOUND FOR THIS ECLIPSE'}</strong>
                    <p>{citySearch ? 'Try another city or country name.' : kind === 'solar' ? 'No city in CountryPoints.csv has a local solar eclipse for this event.' : 'No city in CountryPoints.csv has the Moon above the horizon at maximum eclipse.'}</p>
                    <small>{citySearch ? `${cityTotal.toLocaleString()} cities were identified before applying the search.` : 'Visibility is calculated from the original Server.py solver.'}</small>
                  </div>
                ) : (
                  <>
                    <div className="catalog-city-table-wrap">
                      <table className={`catalog-city-table ${kind}`}>
                        <thead><tr>
                          <th>#</th><th>CITY</th><th>COUNTRY</th><th>LATITUDE</th><th>LONGITUDE</th><th>ALT (m)</th>
                          {kind === 'solar' && <th>LOCAL MAG.</th>}
                          {kind === 'solar' && <th>OFFSET (min)</th>}
                          <th>MAX UTC</th><th>VISIBILITY</th><th>ACTION</th>
                        </tr></thead>
                        <tbody>{cityRows.map((row) => (
                          <tr key={`${row.rank}-${row.city}-${row.country}`}>
                            <td className="city-rank">{row.rank}</td>
                            <td className="city-name">{row.city}</td>
                            <td>{row.country}</td>
                            <td>{row.latitude.toFixed(4)}°</td>
                            <td>{row.longitude.toFixed(4)}°</td>
                            <td>{row.altitude_m.toFixed(0)}</td>
                            {kind === 'solar' && <td className="city-magnitude">{row.magnitude.toFixed(4)}</td>}
                            {kind === 'solar' && <td>{row.offset_minutes >= 0 ? '+' : ''}{row.offset_minutes.toFixed(1)}</td>}
                            <td className="city-time">{formatUtcHour(row.max_utc_hour)}</td>
                            <td><span className={`city-visibility-badge ${row.total ? 'total' : row.central ? 'central' : 'partial'}`}>{row.total ? 'TOTAL' : row.central ? (kind === 'solar' ? 'CENTRAL' : 'PARTIAL') : kind === 'solar' ? 'PARTIAL' : 'MOON UP'}</span></td>
                            <td className="city-action-cell">
                              <button
                                type="button"
                                className="city-teleport-button"
                                onClick={() => onTeleportToCity(selectedEvent!, row)}
                                title={`Teleport to ${row.city}, ${row.country} at its local eclipse maximum`}
                                aria-label={`Go to ${row.city}, ${row.country} and view the eclipse at ${formatUtcHour(row.max_utc_hour)} UTC`}
                              >
                                GO TO <span aria-hidden="true">↗</span>
                              </button>
                            </td>
                          </tr>
                        ))}</tbody>
                      </table>
                    </div>
                    <div className="catalog-city-pagination">
                      <span>SHOWING {cityRows.length.toLocaleString()} / {cityFilteredTotal.toLocaleString()} · {cityTotal.toLocaleString()} TOTAL IDENTIFIED</span>
                      <button type="button" disabled={!cityHasMore || cityLoading} onClick={() => void loadMoreCities()}>{cityLoading ? 'LOADING…' : cityHasMore ? 'SHOW NEXT 250…' : 'ALL CITIES LOADED'}</button>
                    </div>
                  </>
                )}
              </>
            ) : (
              <div className="catalog-state catalog-state-warning">{error || 'Could not load eclipse details.'}</div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
