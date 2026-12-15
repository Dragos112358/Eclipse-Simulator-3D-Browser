import type {
  EclipseCatalogDetails,
  EclipseCatalogEvent,
  EclipseCatalogKind,
  EclipseCatalogResponse,
  EclipseCityVisibilityResponse,
  EclipseObserver,
} from './types';

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');

export type CatalogQuery = {
  kind: EclipseCatalogKind;
  minYear: number;
  maxYear: number;
  sort: string;
  types: string[];
  saros: number | null;
  offset: number;
  limit: number;
  location: 'all' | 'drone' | 'country';
  observer: EclipseObserver;
  country: string;
};

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { method: 'GET' });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = (body as { detail?: unknown }).detail;
    throw new Error(typeof detail === 'string' ? detail : `API request failed (${response.status})`);
  }
  return body as T;
}

export async function fetchEclipseCatalog(query: CatalogQuery): Promise<EclipseCatalogResponse> {
  const params = new URLSearchParams({
    kind: query.kind,
    min_year: String(query.minYear),
    max_year: String(query.maxYear),
    sort: query.sort,
    types: query.types.join(','),
    offset: String(query.offset),
    limit: String(query.limit),
    location: query.location,
  });
  if (query.saros !== null) params.set('saros', String(query.saros));
  if (query.location === 'drone') {
    params.set('latitude', String(query.observer.latitude));
    params.set('longitude', String(query.observer.longitude));
    params.set('elevation_m', String(query.observer.elevation_m));
  }
  if (query.location === 'country' && query.country) params.set('country', query.country);
  return getJson<EclipseCatalogResponse>(`/api/v1/eclipse/catalog?${params.toString()}`);
}

export function fetchEclipseDetails(id: string): Promise<EclipseCatalogDetails> {
  return getJson<EclipseCatalogDetails>(`/api/v1/eclipse/catalog/${encodeURIComponent(id)}/details`);
}

export function fetchEclipseCities(
  id: string,
  search = '',
  offset = 0,
  limit = 250,
): Promise<EclipseCityVisibilityResponse> {
  const params = new URLSearchParams({ search, offset: String(offset), limit: String(limit) });
  return getJson<EclipseCityVisibilityResponse>(`/api/v1/eclipse/catalog/${encodeURIComponent(id)}/cities?${params.toString()}`);
}

export async function fetchCatalogCountries(): Promise<string[]> {
  const response = await getJson<{ countries: string[] }>('/api/v1/eclipse/catalog/countries');
  return response.countries ?? [];
}

export type { EclipseCatalogEvent, EclipseCatalogKind } from './types';
