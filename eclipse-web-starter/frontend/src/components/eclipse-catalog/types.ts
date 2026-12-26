export type EclipseCatalogKind = 'solar' | 'lunar';

export type EclipseCatalogEvent = {
  id: string;
  kind: EclipseCatalogKind;
  source_line: number;
  year: number;
  month: number;
  day: number;
  hour_utc: number;
  minute_utc: number;
  second_utc: number;
  hour_decimal_utc: number;
  date_label: string;
  utc_label: string;
  time_utc: string;
  name: string;
  eclipse_type: string;
  type_label: string;
  coverage?: number;
  magnitude: number;
  magnitude_label?: 'Pmag' | 'Umag';
  pmag?: number;
  umag?: number;
  type_number?: number;
  saros: number;
  gamma: number;
  latitude: number;
  longitude: number;
  /** Signed hours from greatest eclipse (TT), from the original lunar catalogue. */
  p1?: number | null;
  u1?: number | null;
  u2?: number | null;
  u3?: number | null;
  u4?: number | null;
  p4?: number | null;
  /** Original lunar-catalogue U3-U2 duration, in minutes (totality only). */
  totality_duration_minutes?: number | null;
  delta_t_seconds: number;
  /** Absolute Terrestrial Time Julian Date from the source eclipse catalogue. */
  jd_tt?: number;
  /** Absolute Universal Time Julian Date; preserves ancient Julian-calendar events. */
  jd_ut?: number;
  local_type?: string;
};

export type EclipseCatalogResponse = {
  kind: EclipseCatalogKind;
  catalog_available: boolean;
  message: string | null;
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
  year_bounds?: { min: number; max: number };
  events: EclipseCatalogEvent[];
};

export type EclipseCatalogDetails = {
  title: string;
  kind: EclipseCatalogKind;
  eclipse_type: string;
  date: string;
  time_utc: string;
  stats: Array<{ label: string; value: string; accent: string }>;
  visibility_note?: string;
  cities_available: boolean;
  cities_note: string | null;
  cities_total?: number;
  cities_country_count?: number;
  cities_dataset_points?: number;
  cities_dataset_countries?: number;
};

export type EclipseCityRow = {
  rank: number;
  city: string;
  country: string;
  latitude: number;
  longitude: number;
  altitude_m: number;
  magnitude: number;
  offset_minutes: number;
  /** Absolute TT Julian Day of this location's refined local eclipse maximum. */
  maximum_tt_jd?: number | null;
  /** Absolute UT Julian Day of this location's refined local eclipse maximum. */
  maximum_ut_jd?: number | null;
  max_utc_hour: number;
  flags: number;
  central: boolean;
  total: boolean;
};

export type EclipseCityVisibilityResponse = {
  event_id: string;
  kind: EclipseCatalogKind;
  available: boolean;
  total: number;
  filtered_total: number;
  countries_count: number;
  offset: number;
  limit: number;
  has_more: boolean;
  search: string;
  cities: EclipseCityRow[];
  dataset_points: number;
  dataset_countries: number;
  source: string;
};

export type EclipseObserver = {
  latitude: number;
  longitude: number;
  elevation_m: number;
};
