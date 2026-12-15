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
  features: Array<{ type: string; geometry: { type: string; coordinates: number[][] }; properties: Record<string, unknown> }>;
  properties?: Record<string, unknown>;
};

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');

async function postJson<T>(path: string, payload: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `API request failed (${response.status})`);
  return body as T;
}

export const calculateLocal = (payload: EclipsePayload) => postJson<EclipseResult>('/api/v1/eclipse/local', payload);
export const calculatePath = (payload: Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>) =>
  postJson<FeatureCollection>('/api/v1/eclipse/path', payload);
