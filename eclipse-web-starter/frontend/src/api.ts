export type EclipsePayload = {
  date: string;
  latitude: number;
  longitude: number;
  elevation_m: number;
  hour: number;
  minute: number;
  second: number;
  language: 'English' | 'Romana';
};

export type EclipseResult = {
  eclipse_visible: boolean;
  eclipse_type: string;
  maximum_utc: string | null;
  magnitude: number;
  obscuration_percent: number;
  sun_altitude_deg: number;
  sun_azimuth_deg: number;
  solar_radius_deg: number;
  lunar_radius_deg: number;
  separation_deg: number | null;
  position_angle_deg: number;
  contacts_utc: Record<string, string>;
  report: string;
  source: string;
};

export type FeatureCollection = {
  type: 'FeatureCollection';
  features: Array<{ type: string; geometry: { type: string; coordinates: number[][] | number[][][] }; properties: Record<string, unknown> }>;
  properties?: Record<string, unknown>;
};

export type EclipsePathResponse = FeatureCollection & {
  properties?: {
    message?: string;
    eclipse_type?: 'total' | 'annular' | 'partial' | 'none' | string;
    maximum_tt_jd?: number;
    maximum_ut_jd?: number;
    maximum_utc?: string;
    greatest_eclipse_latitude?: number;
    greatest_eclipse_longitude?: number;
    /** Refined local surface maximum for annular/partial VIEW spawn. */
    spawn_latitude?: number;
    spawn_longitude?: number;
    spawn_magnitude?: number;
    spawn_tt_jd?: number;
    spawn_ut_jd?: number;
    points?: number;
    source_function?: string;
    band_width_km_min?: number;
    band_width_km_max?: number;
    [key: string]: unknown;
  };
};

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');

async function postJson<T>(path: string, payload: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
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
  return body as T;
}

export const calculateLocal = (payload: EclipsePayload) => postJson<EclipseResult>('/api/v1/eclipse/local', payload);
// ECLIPSE_PATH_MAP_V1
export type EclipsePathRequest =
  | Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>
  | {
      jd_tt: number;
      ref_year: number;
      ref_month: number;
      spawn_mode?: 'annular' | 'partial';
      seed_latitude?: number;
      seed_longitude?: number;
      seed_offset_minutes?: number;
    };

export const calculatePath = (payload: EclipsePathRequest) =>
  postJson<EclipsePathResponse>('/api/v1/eclipse/path', payload);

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
export type ReverseGeocodeResponse = {
  found: boolean;
  label: string | null;
  attribution: string;
};

export async function reverseGeocodeLocation(
  latitude: number,
  longitude: number,
  signal?: AbortSignal,
): Promise<ReverseGeocodeResponse> {
  const params = new URLSearchParams({
    latitude: latitude.toFixed(5),
    longitude: longitude.toFixed(5),
  });
  const response = await fetch(`${API_BASE}/api/v1/location/reverse?${params.toString()}`, { signal });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `Reverse geocoding failed (${response.status})`);
  return body as ReverseGeocodeResponse;
}

export type CelestialPositionsRequest = {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
  second: number;
  latitude: number;
  longitude: number;
  elevation_m: number;
  sample_step_seconds?: number; // DYNAMIC_CELESTIAL_INTERPOLATION_WINDOW_V12
};

export type CelestialBodyPosition = {
  name: string;
  position_reference: 'body_center' | 'planetary_system_barycenter';
  altitude_deg: number;
  azimuth_deg: number;
  distance_km: number;
  distance_au: number;
  physical_radius_km: number;
  angular_diameter_deg: number;
  angular_diameter_arcsec: number;
  right_ascension_deg: number;
  declination_deg: number;
  direction_enu: [number, number, number];
  /** Seven global ECEF points at -3600…+3600 simulated seconds, spaced by rate_interval_seconds. */
  position_ecef_samples_km: [number, number, number][];
  direction_rate_enu_per_s: [number, number, number];
  direction_acceleration_enu_per_s2: [number, number, number];
  altitude_rate_deg_per_s: number;
  altitude_acceleration_deg_per_s2: number;
  azimuth_rate_deg_per_s: number;
  distance_rate_km_per_s: number;
  distance_acceleration_km_per_s2: number;
  angular_diameter_rate_arcsec_per_s: number;
  above_horizon: boolean;
  ring_outer_radius_km?: number;
  ring_projected_ratio?: number;
  ring_position_angle_deg?: number;
  saturn_pole_altitude_deg?: number;
  saturn_pole_azimuth_deg?: number;
};

// CELESTIAL_SMOOTH_INTERPOLATION_V4
export type CelestialPositionsResponse = {
  ephemeris: string;
  rate_interval_seconds: number;
  simulation_time: {
    year: number;
    month: number;
    day: number;
    hour: number;
    minute: number;
    second: number;
  };
  observer: {
    latitude: number;
    longitude: number;
    elevation_m: number;
    horizon_dip_deg: number;
  };
  bodies: Record<string, CelestialBodyPosition>;
};

export const calculateCelestialPositions = (payload: CelestialPositionsRequest) =>
  postJson<CelestialPositionsResponse>('/api/v1/celestial/positions', payload);
