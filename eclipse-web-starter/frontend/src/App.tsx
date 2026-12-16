import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Cartesian2,
  Cartesian3,
  CallbackPositionProperty,
  CallbackProperty,
  Cartographic,
  CesiumTerrainProvider,
  Credit,
  ClockRange,
  Color,
  ColorMaterialProperty,
  ImageMaterialProperty,
  ConstantPositionProperty,
  ConstantProperty,
  Ellipsoid,
  GeoJsonDataSource,
  HeadingPitchRoll,
  Ion,
  IonImageryProvider,
  IonResource,
  JulianDate,
  LabelGraphics,
  LabelStyle,
  Matrix4,
  Model,
  Quaternion,
  Math as CesiumMath,
  OpenStreetMapImageryProvider,
  ScreenSpaceEventHandler,
  ScreenSpaceEventType,
  sampleTerrainMostDetailed,
  Transforms,
  Viewer,
  WebMapServiceImageryProvider,
  WebMercatorTilingScheme,
  type ImageryLayer,
} from 'cesium';
import { calculateCelestialPositions, calculateLocal, calculatePath, type CelestialBodyPosition, type EclipseResult } from './api';
import { EclipseCatalog } from './components/eclipse-catalog/EclipseCatalog';
import { LocationPlacement } from './components/location-placement/LocationPlacement';
import type { EclipseCatalogEvent, EclipseCityRow } from './components/eclipse-catalog/types';
import './simulator-menus.css';
import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';

type CameraMode = 'ground' | 'overhead';
type DroneState = {
  longitude: number;
  latitude: number;
  altitude: number;
  heading: number;
  pitch: number;
  velocityEast: number;
  velocityNorth: number;
  velocityUp: number;
};

const CESIUM_ION_TOKEN = (import.meta.env.VITE_CESIUM_ION_TOKEN ?? '').trim();
const WORLD_IMAGERY_ASSET_ID = 2;
const WORLD_TERRAIN_ASSET_ID = 1;
const INITIAL_DATE = '2026-08-12';
const INITIAL_HOUR = '12';
const INITIAL_MINUTE = '0';
const INITIAL_LATITUDE = 41.64714;
const INITIAL_LONGITUDE = -0.88565;

// The original Unreal pawn starts at the surface and uses acceleration, air drag,
// a 100 m/s speed cap, mouse look and a spring-arm chase camera.
const DRONE_START_REFERENCE_OFFSET_M = 3;
const DRONE_MIN_REFERENCE_OFFSET_M = 0.6;
const DRONE_MAX_REFERENCE_OFFSET_M = 12_000;
const DRONE_ACCELERATION_MPS2 = 20;
const DRONE_AIR_DRAG = 0.025;
const DRONE_MAX_SPEED_MPS = 100;
const GROUND_CAMERA_DISTANCE_M = 16;
const GROUND_CAMERA_HEIGHT_M = 7;
const GROUND_CAMERA_PITCH_DEG = -12;
// Free-look elevation limits relative to the local horizon. Positive is skyward.
const GROUND_CAMERA_MIN_PITCH_DEG = -85;
const GROUND_CAMERA_MAX_PITCH_DEG = 89;
// Mouse-look sensitivity in radians per pixel. A larger value makes vertical
// inspection easier without translating the drone or changing optical FOV.
const DRONE_LOOK_PITCH_SENSITIVITY = 0.0035;
const DRONE_LOOK_PITCH_MIN_RAD = -1.35;
const DRONE_LOOK_PITCH_MAX_RAD = 1.76;
const OVERHEAD_CAMERA_HEIGHT_M = 850;
// Top-view zoom: close inspection down to a few metres, out to a full-Earth view.
const OVERHEAD_CAMERA_MIN_HEIGHT_M = 2;
const OVERHEAD_CAMERA_MAX_HEIGHT_M = 20_000_000;
const SIMULATION_RATE = 300; // 5 simulated minutes per real second.
const NASA_CLOUD_LAYER_ID = 'VIIRS_SNPP_CorrectedReflectance_TrueColor';
// Axele de înclinare vizuală în spațiul local al nodului Body (după axis-correction-ul din GLB).
// Pitch (W/S) = în jurul axei laterale, roll (A/D) = în jurul axei longitudinale.
const DRONE_LEAN_PITCH_AXIS = Cartesian3.UNIT_Y;
const DRONE_LEAN_ROLL_AXIS = Cartesian3.UNIT_X;
const DRONE_LEAN_PITCH_SIGN = -1;
const DRONE_LEAN_ROLL_SIGN = 1;

// A single GLB contains the imported Unreal hierarchy:
// DroneRoot -> Body -> Rotor_FL / Rotor_FR / Rotor_BL / Rotor_BR.
// All source dimensions and component scales (including FBX cm -> metres) are
// baked into the GLB, so Cesium loads the whole drone at scale 1.
const DRONE_MODEL_URL = '/meshes/drone.glb';
const DRONE_VISUAL_LEAN_DEG = 25;
// The GLB DroneRoot already contains the FBX->glTF axis conversion:
// source forward (-Y) becomes model forward (+Z), so no extra yaw offset is needed.
const DRONE_MESH_HEADING_OFFSET_DEG = 0;
const DRONE_ROTOR_NODE_NAMES = ['Rotor_FL', 'Rotor_FR', 'Rotor_BL', 'Rotor_BR'] as const;
const DRONE_ROTOR_SPIN_SIGNS = [1, -1, -1, 1] as const; // FL, FR, BL, BR
const DRONE_ROTOR_SPIN_AXIS = Cartesian3.UNIT_Z; // Rotor node local axes remain in the source FBX frame; shaft is FBX +Z.

type DroneTransformNode = NonNullable<ReturnType<Model['getNode']>>;

/**
 * Wait until Cesium has created the Model's runtime nodes and WebGL resources.
 * `fromGltfAsync` resolves ready on current Cesium releases, but this explicit
 * readyEvent gate also covers versions/builds where the primitive is not fully
 * initialized until it has been added to the scene and rendered once.
 */
async function waitForDroneModelReady(model: Model): Promise<void> {
  if (model.ready) return;

  await new Promise<void>((resolve, reject) => {
    let settled = false;
    let removeReadyListener: (() => void) | undefined;
    let removeErrorListener: (() => void) | undefined;
    let timeoutId: number | undefined;

    const cleanup = () => {
      if (removeReadyListener) removeReadyListener();
      if (removeErrorListener) removeErrorListener();
      if (timeoutId !== undefined) window.clearTimeout(timeoutId);
    };

    const finish = (error?: unknown) => {
      if (settled) return;
      settled = true;
      cleanup();
      if (error !== undefined) reject(error);
      else resolve();
    };

    removeReadyListener = model.readyEvent.addEventListener(() => finish());
    removeErrorListener = model.errorEvent.addEventListener((modelError) => finish(modelError));
    timeoutId = window.setTimeout(
      () => finish(new Error('Timed out waiting for Cesium drone model readyEvent.')),
      30000,
    );

    // Close the race where the ready event fires between the first check and
    // listener registration.
    if (model.ready) finish();
  });
}

type DroneModelRig = {
  model: Model;
  bodyNode: DroneTransformNode;
  rotorNodes: DroneTransformNode[];
  bodyBaseMatrix: Matrix4;
  rotorBaseMatrices: Matrix4[];
  modelMatrix: Matrix4;
  spinAngle: number;
};

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
const wrapLongitude = (value: number) => ((value + 180) % 360 + 360) % 360 - 180;

// CELESTIAL_DYNAMIC_CALLBACK_RENDER_FIX
function makeLiveCelestialPositionProperty(
  positions: Record<string, Cartesian3>,
  key: string,
): CallbackPositionProperty {
  return new CallbackPositionProperty((_time, result) => {
    const value = positions[key];
    return value ? Cartesian3.clone(value, result) : undefined;
  }, false);
}

function makeLiveCelestialRadiiProperty(
  radii: Record<string, Cartesian3>,
  key: string,
): CallbackProperty {
  return new CallbackProperty((_time, result) => {
    const value = radii[key];
    return value ? Cartesian3.clone(value, result) : undefined;
  }, false);
}


// Unreal-style celestial rendering: keep sky objects close to the camera,
// while their directions come from global ECEF coordinates and physical sizes.
const CELESTIAL_VISUAL_DISTANCE_M = 50_000_000; // 50,000 km, same as OrbitalManager.
const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS = 1_800;
const CELESTIAL_ECEF_MAX_OFFSET_SECONDS = 3_600;

type CelestialEcefSamples = [number, number, number][];

function interpolateCelestialEcefKm(
  samples: CelestialEcefSamples | undefined,
  deltaSeconds: number,
): Cartesian3 | null {
  if (!samples || samples.length !== 5) return null;
  const x = clamp(
    deltaSeconds / CELESTIAL_ECEF_SAMPLE_STEP_SECONDS,
    -2,
    2,
  );
  const nodes = [-2, -1, 0, 1, 2];
  let px = 0;
  let py = 0;
  let pz = 0;
  for (let i = 0; i < nodes.length; i += 1) {
    let weight = 1;
    for (let j = 0; j < nodes.length; j += 1) {
      if (i !== j) weight *= (x - nodes[j]) / (nodes[i] - nodes[j]);
    }
    px += samples[i][0] * weight;
    py += samples[i][1] * weight;
    pz += samples[i][2] * weight;
  }
  return new Cartesian3(px, py, pz);
}

/** Samples only the terrain provider (not clouds, entities or other scene primitives).
 * Cesium terrain Cartographic heights are WGS84 ellipsoid heights in metres.
 */
async function sampleGroundHeight(
  provider: CesiumTerrainProvider,
  longitude: number,
  latitude: number,
): Promise<number | null> {
  const positions = await sampleTerrainMostDetailed(
    provider,
    [Cartographic.fromDegrees(longitude, latitude)],
    true,
  );
  const height = positions[0]?.height;
  return typeof height === 'number' && Number.isFinite(height) ? height : null;
}

function createNasaCloudImageryProvider(dateValue: string): WebMapServiceImageryProvider {
  return new WebMapServiceImageryProvider({
    url: 'https://gibs.earthdata.nasa.gov/wms/epsg3857/best/wms.cgi',
    layers: NASA_CLOUD_LAYER_ID,
    parameters: {
      service: 'WMS',
      version: '1.1.1',
      format: 'image/jpeg',
      transparent: false,
      styles: '',
      TIME: dateValue,
    },
    tilingScheme: new WebMercatorTilingScheme(),
    tileWidth: 256,
    tileHeight: 256,
    maximumLevel: 9,
    credit: new Credit('NASA GIBS · Suomi NPP / VIIRS true-colour daily imagery'),
  });
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function isTypingTarget(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  if (!element) return false;
  return element.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(element.tagName);
}

function formatCoordinate(value: number, latitude = false): string {
  const suffix = latitude ? (value >= 0 ? 'N' : 'S') : (value >= 0 ? 'E' : 'W');
  return `${Math.abs(value).toFixed(5)}° ${suffix}`;
}

function formatUtc(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.toISOString().replace('T', ' ').replace('Z', '')} UTC`;
}

/** NOAA-style solar position used to point the observation camera at the Sun. */
function solarHorizontalPosition(
  date: Date,
  latitudeDegrees: number,
  longitudeDegrees: number,
): { azimuth: number; elevation: number } {
  const toRadians = (degrees: number) => degrees * Math.PI / 180;
  const normalizeDegrees = (degrees: number) => ((degrees % 360) + 360) % 360;
  const julianDay = date.getTime() / 86_400_000 + 2_440_587.5;
  const century = (julianDay - 2_451_545) / 36_525;

  const meanLongitude = normalizeDegrees(280.46646 + century * (36_000.76983 + century * 0.0003032));
  const meanAnomaly = toRadians(normalizeDegrees(357.52911 + century * (35_999.05029 - 0.0001537 * century)));
  const eccentricity = 0.016708634 - century * (0.000042037 + 0.0000001267 * century);
  const equationOfCenter =
    Math.sin(meanAnomaly) * (1.914602 - century * (0.004817 + 0.000014 * century)) +
    Math.sin(2 * meanAnomaly) * (0.019993 - 0.000101 * century) +
    Math.sin(3 * meanAnomaly) * 0.000289;
  const trueLongitude = meanLongitude + equationOfCenter;
  const omega = 125.04 - 1934.136 * century;
  const apparentLongitude = trueLongitude - 0.00569 - 0.00478 * Math.sin(toRadians(omega));
  const meanObliquitySeconds = 21.448 - century * (46.8150 + century * (0.00059 - century * 0.001813));
  const meanObliquity = 23 + (26 + meanObliquitySeconds / 60) / 60;
  const obliquity = toRadians(meanObliquity + 0.00256 * Math.cos(toRadians(omega)));
  const apparentLongitudeRadians = toRadians(apparentLongitude);
  const declination = Math.asin(Math.sin(obliquity) * Math.sin(apparentLongitudeRadians));

  const y = Math.tan(obliquity / 2) ** 2;
  const meanLongitudeRadians = toRadians(meanLongitude);
  const equationOfTime = 4 * (180 / Math.PI) * (
    y * Math.sin(2 * meanLongitudeRadians) -
    2 * eccentricity * Math.sin(meanAnomaly) +
    4 * eccentricity * y * Math.sin(meanAnomaly) * Math.cos(2 * meanLongitudeRadians) -
    0.5 * y * y * Math.sin(4 * meanLongitudeRadians) -
    1.25 * eccentricity * eccentricity * Math.sin(2 * meanAnomaly)
  );

  const utcMinutes = date.getUTCHours() * 60 + date.getUTCMinutes() + date.getUTCSeconds() / 60;
  const solarMinutes = ((utcMinutes + equationOfTime + 4 * longitudeDegrees) % 1440 + 1440) % 1440;
  let hourAngleDegrees = solarMinutes / 4 - 180;
  if (hourAngleDegrees < -180) hourAngleDegrees += 360;

  const latitude = toRadians(latitudeDegrees);
  const hourAngle = toRadians(hourAngleDegrees);
  const cosineZenith = Math.sin(latitude) * Math.sin(declination) +
    Math.cos(latitude) * Math.cos(declination) * Math.cos(hourAngle);
  const elevation = Math.asin(clamp(cosineZenith, -1, 1));
  const azimuth = (
    Math.atan2(
      Math.sin(hourAngle),
      Math.cos(hourAngle) * Math.sin(latitude) - Math.tan(declination) * Math.cos(latitude),
    ) + Math.PI + 2 * Math.PI
  ) % (2 * Math.PI);

  return { azimuth, elevation };
}

function makeDroneIcon(): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
    <defs><filter id="g"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
    <g stroke="#142536" stroke-width="6" stroke-linecap="round" stroke-linejoin="round" filter="url(#g)">
      <path d="M34 34 L94 94 M94 34 L34 94" stroke="#b6c8d8" stroke-width="8"/>
      <path d="M34 34 L94 94 M94 34 L34 94" stroke="#314b62" stroke-width="3"/>
      <path d="M44 55 Q64 42 84 55 L84 73 Q64 86 44 73 Z" fill="#496782"/>
      <path d="M64 46 L75 64 L64 82 L53 64 Z" fill="#d4e4ee" stroke="#122333" stroke-width="3"/>
      <g fill="#102337" stroke="#72e4f0" stroke-width="4"><ellipse cx="30" cy="30" rx="17" ry="10"/><ellipse cx="98" cy="30" rx="17" ry="10"/><ellipse cx="30" cy="98" rx="17" ry="10"/><ellipse cx="98" cy="98" rx="17" ry="10"/></g>
      <circle cx="64" cy="64" r="5" fill="#41e4ee" stroke="none"/>
      <path d="M64 8 L64 28 M56 19 L64 8 L72 19" stroke="#36dfed" stroke-width="5" fill="none"/>
    </g></svg>`;
  return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
}

const DRONE_ICON = makeDroneIcon();

type MainMenuEntry = { id: string; label: string; icon: string };
const MAIN_MENU_ENTRIES: MainMenuEntry[] = [
  { id: 'catalog', label: 'Eclipse Catalog', icon: '☼' },
  { id: 'location', label: 'Location Placement', icon: '⌖' },
  { id: 'time', label: 'Time Control', icon: '◷' },
  { id: 'optics', label: 'Optics & Telescope', icon: '◎' },
  { id: 'overlays', label: 'Overlays & Telemetry', icon: '▤' },
  { id: 'export', label: 'Video / Timelapse Export', icon: '▣' },
  { id: 'camera', label: 'Camera Perspectives', icon: '◉' },
  { id: 'live', label: 'Live Telemetry', icon: '⌁' },
  { id: 'vfx', label: 'VFX / Graphics', icon: '✧' },
  { id: 'settings', label: 'Settings / Performance', icon: '⚙' },
  { id: 'weather', label: 'Weather Conditions', icon: '☁' },
  { id: 'map', label: '2D Eclipse Path Map', icon: '▱' },
  { id: 'help', label: 'Help / Search', icon: '?' },
  { id: 'bookmarks', label: 'Locations / Bookmarks', icon: '☆' },
  { id: 'exit', label: 'Exit Application', icon: '↪' },
];

type LocalCircumstanceRow = {
  event: string;
  utcTime: string;
  limbCorrection: string;
  altitude: string;
  azimuth: string;
  positionAngle: string;
};
type LocalObserverSnapshot = {
  latitude: number;
  longitude: number;
  elevationM: number;
  dateTimeUtc: string;
};

function parseLocalCircumstanceRows(report: string): LocalCircumstanceRow[] {
  const parsed = new Map<string, { event: string; utcTime: string; altitude: string; azimuth: string; positionAngle: string }>();
  for (const line of report.split(/\r?\n/)) {
    if (!line.includes('|')) continue;
    const cells = line.split('|').map((cell) => cell.trim());
    if (cells.length < 5) continue;
    const event = cells[0].toUpperCase();
    if (!/^(C[1-4]L?|MAXL?|SUNRISE|SUNSET|RASARIT|APUS)$/.test(event)) continue;
    if (!cells[1] || !cells[2] || !cells[3] || !cells[4]) continue;
    parsed.set(event, { event, utcTime: cells[1], altitude: cells[2], azimuth: cells[3], positionAngle: cells[4] });
  }

  const rows: LocalCircumstanceRow[] = [];
  for (const event of ['C1', 'C2', 'MAX', 'C3', 'C4']) {
    const base = parsed.get(event);
    if (!base) continue;
    const corrected = parsed.get(`${event}L`);
    let limbCorrection = 'OFF';
    if (corrected) {
      const toSeconds = (value: string): number | null => {
        const match = value.match(/^(\d{1,2}):(\d{2}):(\d{2}(?:\.\d+)?)$/);
        if (!match) return null;
        return Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3]);
      };
      const baseSeconds = toSeconds(base.utcTime);
      const correctedSeconds = toSeconds(corrected.utcTime);
      if (baseSeconds !== null && correctedSeconds !== null) {
        let delta = correctedSeconds - baseSeconds;
        if (delta > 43200) delta -= 86400;
        if (delta < -43200) delta += 86400;
        limbCorrection = `${delta >= 0 ? '+' : ''}${delta.toFixed(1)}s`;
      } else {
        limbCorrection = 'CORRECTED';
      }
    }
    rows.push({ event, utcTime: base.utcTime, limbCorrection, altitude: base.altitude, azimuth: base.azimuth, positionAngle: base.positionAngle });
  }
  return rows;
}

function readReportMetric(report: string, labels: string[]): string {
  for (const label of labels) {
    const escaped = label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const match = report.match(new RegExp(`(?:^|[\\n|])\\s*${escaped}\\s*:\\s*([^|\\n]+)`, 'i'));
    if (match?.[1]) return match[1].trim();
  }
  return '—';
}

function Icon({ name }: { name: 'view' | 'eclipse' | 'cloud' | 'play' | 'pause' | 'close' | 'minus' | 'plus' }) {
  const common = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  switch (name) {
    case 'view':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><circle {...common} cx="16" cy="16" r="11"/><path {...common} d="M5 16h22M16 5c4 3 6 7 6 11s-2 8-6 11M16 5c-4 3-6 7-6 11s2 8 6 11"/><path {...common} d="M9 24l14-16" opacity=".55"/></svg>;
    case 'eclipse':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><circle {...common} cx="14" cy="16" r="10"/><circle cx="19" cy="13" r="9" fill="currentColor"/><path {...common} d="M5 27h22"/></svg>;
    case 'cloud':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><path {...common} d="M8 24h16a5 5 0 0 0 .4-10 8.5 8.5 0 0 0-16.3-1.6A5.8 5.8 0 0 0 8 24Z"/><path {...common} d="M11 28h13" opacity=".55"/></svg>;
    case 'play':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M11 7.5 25 16 11 24.5Z" fill="currentColor"/></svg>;
    case 'pause':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M10 8h4v16h-4zM19 8h4v16h-4z" fill="currentColor"/></svg>;
    case 'close':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><path {...common} d="m9 9 14 14M23 9 9 23"/></svg>;
    case 'plus':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><path {...common} d="M16 6v20M6 16h20"/></svg>;
    case 'minus':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><path {...common} d="M6 16h20"/></svg>;
  }
}

function EclipseDisc({ result }: { result: EclipseResult }) {
  const sunRadius = 60;
  const solarRadius = Number.isFinite(result.solar_radius_deg) ? result.solar_radius_deg : 0;
  const lunarRadius = Number.isFinite(result.lunar_radius_deg) ? result.lunar_radius_deg : 0;
  const separation = Number.isFinite(result.separation_deg) ? (result.separation_deg ?? 0) : 0;
  const moonRadius = result.eclipse_visible && solarRadius > 0
    ? Math.max(4, Math.min(75, sunRadius * lunarRadius / solarRadius))
    : 0;
  const angle = ((result.position_angle_deg || 0) - 90) * Math.PI / 180;
  const offset = result.eclipse_visible ? Math.min(105, (separation / Math.max(solarRadius, 1e-8)) * sunRadius) : 0;
  return (
    <div className="eclipse-disc-card">
      <div className="mini-label">SOLAR DISC · MAXIMUM</div>
      <svg viewBox="0 0 180 180" role="img" aria-label="Schematic solar and lunar discs">
        <defs>
          <radialGradient id="sun-gradient"><stop offset="0%" stopColor="#fff5c8"/><stop offset="75%" stopColor="#ffcb67"/><stop offset="100%" stopColor="#ee8d32"/></radialGradient>
          <filter id="sun-glow"><feGaussianBlur stdDeviation="5" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
        </defs>
        <circle cx="90" cy="90" r={sunRadius} fill="url(#sun-gradient)" filter="url(#sun-glow)"/>
        {result.eclipse_visible && <circle cx={90 + Math.sin(angle) * offset} cy={90 - Math.cos(angle) * offset} r={moonRadius} fill="#07111e" stroke="#9db2c5" strokeWidth="1.2"/>}
        {!result.eclipse_visible && <text x="90" y="95" textAnchor="middle" fill="#07111e" fontSize="10">NO ECLIPSE</text>}
      </svg>
      <div className="disc-legend"><span><i className="sun-dot"/> SUN</span><span><i className="moon-dot"/> MOON</span></div>
      <small>Geometric schematic from the Python result.</small>
    </div>
  );
}

export default function App() {
  const globeHost = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<Viewer | null>(null);
  const terrainProviderRef = useRef<CesiumTerrainProvider | null>(null);
  const droneEntityRef = useRef<ReturnType<Viewer['entities']['add']> | null>(null);
  const droneModelRigRef = useRef<DroneModelRig | null>(null);
  const droneVisualPitchRef = useRef(0);
  const droneVisualRollRef = useRef(0);
  const droneStateRef = useRef<DroneState | null>(null);
  const cityTeleportRequestIdRef = useRef(0);
  const droneKeysRef = useRef<Set<string>>(new Set());
  const cloudSatelliteLayerRef = useRef<ImageryLayer | null>(null);
  const baseImageryLayersRef = useRef<ImageryLayer[]>([]);
  const cloudImageryDateRef = useRef('');
  const setCloudImageryDateRef = useRef<((dateValue: string) => void) | null>(null);
  const cloudsVisibleRef = useRef(false);
  const cameraModeRef = useRef<CameraMode>('ground');
  const groundCameraDistanceRef = useRef(GROUND_CAMERA_DISTANCE_M);
  const overheadCameraHeightRef = useRef(OVERHEAD_CAMERA_HEIGHT_M);
  // Keep the Cesium camera in one stable launch/teleport ENU frame. Replacing
  // camera.transform every render frame makes its basis chase the drone and can
  // cause visible jitter even when the aircraft's motion is smooth.
  const cameraAnchorTransformRef = useRef<Matrix4 | null>(null);
  const cameraAnchorInverseRef = useRef<Matrix4 | null>(null);
  const droneReferenceElevationRef = useRef(227);
  const droneAltitudeOffsetRef = useRef(DRONE_START_REFERENCE_OFFSET_M);
  const dronePointerRef = useRef({ active: false, dx: 0, dy: 0 });
  const requestIdRef = useRef(0);
  const clockPlayingRef = useRef(false);
  const opticsModeRef = useRef(false);
  const opticsSavedFovRef = useRef(90);
  const opticsSavedPoseRef = useRef<{ position: Cartesian3; direction: Cartesian3; up: Cartesian3 } | null>(null);
  const opticsTargetRef = useRef('Free (None)');
  const opticsOpenRef = useRef(false);
  const lastOpticsInfoUpdateRef = useRef(0);
  const opticsFovRef = useRef(90);
  const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});
  const celestialSampleTimeRef = useRef<JulianDate | null>(null);
  // Stable mutable buffers read by Cesium's dynamic geometry updater.
  // Never mutate a ConstantPositionProperty every frame: that makes Cesium
  // invalidate static ellipsoid batches and can flash/re-upload textures.
  const celestialRenderPositionsRef = useRef<Record<string, Cartesian3>>({});
  const celestialRenderRadiiRef = useRef<Record<string, Cartesian3>>({});
  const celestialHorizonDipRef = useRef(0);

  const [date, setDate] = useState(INITIAL_DATE);
  const [latitude, setLatitude] = useState(String(INITIAL_LATITUDE));
  const [longitude, setLongitude] = useState(String(INITIAL_LONGITUDE));
  const [elevation, setElevation] = useState('227');
  const [hour, setHour] = useState(INITIAL_HOUR);
  const [minute, setMinute] = useState(INITIAL_MINUTE);
  const [language, setLanguage] = useState<'English' | 'Romana'>('English');

  const [cameraMode, setCameraMode] = useState<CameraMode>('ground');
  const [cloudsVisible, setCloudsVisible] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [eclipsePanelOpen, setEclipsePanelOpen] = useState(false);
  const [eclipseCalculatorOpen, setEclipseCalculatorOpen] = useState(false);
  const [mainMenuOpen, setMainMenuOpen] = useState(false);
  const [locationPlacementOpen, setLocationPlacementOpen] = useState(false);
  const [activeMainMenuEntry, setActiveMainMenuEntry] = useState('catalog');
  const [timeControlOpen, setTimeControlOpen] = useState(false);
  const [dayInput, setDayInput] = useState('12');
  const [monthInput, setMonthInput] = useState('08');
  const [yearInput, setYearInput] = useState('2026');
  const [calendarMonth, setCalendarMonth] = useState(7);
  const [calendarYear, setCalendarYear] = useState(2026);
  const [timeLocalHour, setTimeLocalHour] = useState('12');
  const [timeLocalMinute, setTimeLocalMinute] = useState('00');
  const [timeLocalSecond, setTimeLocalSecond] = useState('00');
  const [timeUtcHour, setTimeUtcHour] = useState('12');
  const [timeUtcMinute, setTimeUtcMinute] = useState('00');
  const [timeUtcSecond, setTimeUtcSecond] = useState('00');
  const [timeOffsetLabel, setTimeOffsetLabel] = useState('UTC+00:00:00');
  const [timeSpeedInput, setTimeSpeedInput] = useState('300');
  const [timeDirection, setTimeDirection] = useState<'forward' | 'reverse' | 'pause'>('pause');
  const [timeError, setTimeError] = useState('');
  const [opticsOpen, setOpticsOpen] = useState(false);
  const [opticsTarget, setOpticsTarget] = useState('Free (None)');
  const [opticsFov, setOpticsFov] = useState(90);
  const [opticsAspectMode, setOpticsAspectMode] = useState<'width' | 'height'>('width');
  const [opticsMessage, setOpticsMessage] = useState('');
  const [opticsError, setOpticsError] = useState('');
  const [opticsBodyInfo, setOpticsBodyInfo] = useState<CelestialBodyPosition | null>(null);
  const [localCircumstancesOpen, setLocalCircumstancesOpen] = useState(false);
  const [localCircumstancesLoading, setLocalCircumstancesLoading] = useState(false);
  const [localCircumstancesError, setLocalCircumstancesError] = useState('');
  const [localCircumstancesResult, setLocalCircumstancesResult] = useState<EclipseResult | null>(null);
  const [localObserverSnapshot, setLocalObserverSnapshot] = useState<LocalObserverSnapshot | null>(null);
  const [simulationTime, setSimulationTime] = useState('2026-08-12 12:00:00 UTC');
  const [droneTelemetry, setDroneTelemetry] = useState({
    altitude: DRONE_START_REFERENCE_OFFSET_M,
    absoluteAltitude: 233,
    speed: 0,
    verticalSpeed: 0,
    heading: 0,
    latitude: INITIAL_LATITUDE,
    longitude: INITIAL_LONGITUDE,
  });

  const [result, setResult] = useState<EclipseResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [mapNotice, setMapNotice] = useState('');
  const [globeReady, setGlobeReady] = useState(false);
  const [imageryStatus, setImageryStatus] = useState('LOADING IMAGERY');
  const [terrainStatus, setTerrainStatus] = useState('LOADING TERRAIN');

  const closeEclipsePanel = useCallback(() => {
    setEclipseCalculatorOpen(false);
    setEclipsePanelOpen(false);
  }, []);

  const formatClockFields = useCallback((instant: Date, longitude: number) => {
    const solarOffsetSeconds = Math.round(longitude * 240);
    const solarDate = new Date(instant.getTime() + solarOffsetSeconds * 1000);
    setTimeUtcHour(String(instant.getUTCHours()).padStart(2, '0'));
    setTimeUtcMinute(String(instant.getUTCMinutes()).padStart(2, '0'));
    setTimeUtcSecond(String(instant.getUTCSeconds()).padStart(2, '0'));
    setTimeLocalHour(String(solarDate.getUTCHours()).padStart(2, '0'));
    setTimeLocalMinute(String(solarDate.getUTCMinutes()).padStart(2, '0'));
    setTimeLocalSecond(String(solarDate.getUTCSeconds()).padStart(2, '0'));
    const absOffset = Math.abs(solarOffsetSeconds);
    const sign = solarOffsetSeconds >= 0 ? '+' : '-';
    const hh = Math.floor(absOffset / 3600);
    const mm = Math.floor((absOffset % 3600) / 60);
    const ss = absOffset % 60;
    setTimeOffsetLabel(`UTC${sign}${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')} · MEAN SOLAR OFFSET`);
  }, []);

  const setViewerInstant = useCallback((instant: Date, pauseAfterApply = true) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed() || Number.isNaN(instant.getTime())) return false;
    viewer.clock.currentTime = JulianDate.fromDate(instant);
    if (pauseAfterApply) {
      viewer.clock.multiplier = 0;
      viewer.clock.shouldAnimate = false;
      clockPlayingRef.current = false;
      setPlaying(false);
      setTimeDirection('pause');
    }
    const iso = instant.toISOString().replace('T', ' ').replace('.000Z', ' UTC');
    setSimulationTime(iso);
    setDate(`${String(instant.getUTCFullYear()).padStart(4, '0')}-${String(instant.getUTCMonth() + 1).padStart(2, '0')}-${String(instant.getUTCDate()).padStart(2, '0')}`);
    setHour(String(instant.getUTCHours()));
    setMinute(String(instant.getUTCMinutes()));
    setDayInput(String(instant.getUTCDate()).padStart(2, '0'));
    setMonthInput(String(instant.getUTCMonth() + 1).padStart(2, '0'));
    setYearInput(String(instant.getUTCFullYear()));
    setCalendarMonth(instant.getUTCMonth());
    setCalendarYear(instant.getUTCFullYear());
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    formatClockFields(instant, longitude);
    viewer.scene.requestRender();
    return true;
  }, [formatClockFields, droneTelemetry.longitude]);

  const getCurrentViewerDate = useCallback(() => {
    const viewer = viewerRef.current;
    return viewer && !viewer.isDestroyed() ? JulianDate.toDate(viewer.clock.currentTime) : null;
  }, []);

  const getLocalSolarTime = useCallback(() => {
    const h = Number(timeLocalHour), m = Number(timeLocalMinute), s = Number(timeLocalSecond);
    if (![h, m, s].every(Number.isInteger) || h < 0 || h > 23 || m < 0 || m > 59 || s < 0 || s > 59) return null;
    const current = getCurrentViewerDate();
    if (!current) return null;
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    const offsetSeconds = Math.round(longitude * 240);
    const solarSeconds = h * 3600 + m * 60 + s;
    const utcSeconds = ((solarSeconds - offsetSeconds) % 86400 + 86400) % 86400;
    const target = new Date(current);
    target.setUTCHours(Math.floor(utcSeconds / 3600), Math.floor((utcSeconds % 3600) / 60), utcSeconds % 60, 0);
    return target;
  }, [timeLocalHour, timeLocalMinute, timeLocalSecond, droneTelemetry.longitude, getCurrentViewerDate]);

  const getUtcTime = useCallback(() => {
    const h = Number(timeUtcHour), m = Number(timeUtcMinute), s = Number(timeUtcSecond);
    if (![h, m, s].every(Number.isInteger) || h < 0 || h > 23 || m < 0 || m > 59 || s < 0 || s > 59) return null;
    const current = getCurrentViewerDate();
    if (!current) return null;
    current.setUTCHours(h, m, s, 0);
    return current;
  }, [timeUtcHour, timeUtcMinute, timeUtcSecond, getCurrentViewerDate]);

  const applyDateTime = useCallback(() => {
    const year = Number(yearInput), month = Number(monthInput), day = Number(dayInput);
    const validYear = Number.isInteger(year) && year >= -13000 && year <= 17000;
    const validMonth = Number.isInteger(month) && month >= 1 && month <= 12;
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const daysInMonth = validMonth ? [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1] : 0;
    if (!validYear || !validMonth || !Number.isInteger(day) || day < 1 || day > daysInMonth) {
      setTimeError('Enter a valid day, month and year.');
      return;
    }
    const utcTime = getUtcTime();
    if (!utcTime) {
      setTimeError('Enter a valid UTC time (HH:MM:SS).');
      return;
    }
    utcTime.setUTCFullYear(year, month - 1, day);
    if (utcTime.getUTCMonth() !== month - 1 || utcTime.getUTCDate() !== day) {
      setTimeError('The selected date is not valid.');
      return;
    }
    setTimeError('');
    setViewerInstant(utcTime, true);
  }, [yearInput, monthInput, dayInput, getUtcTime, setViewerInstant]);

  const changeTimeOfDay = useCallback((source: 'utc' | 'solar') => {
    const target = source === 'utc' ? getUtcTime() : getLocalSolarTime();
    if (!target) {
      setTimeError(source === 'utc' ? 'Enter a valid UTC time (HH:MM:SS).' : 'Enter a valid solar time (HH:MM:SS).');
      return;
    }
    setTimeError('');
    setViewerInstant(target, true);
  }, [getUtcTime, getLocalSolarTime, setViewerInstant]);

  const setClockSpeed = useCallback((direction: 'forward' | 'reverse' | 'pause', magnitudeOverride?: number) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    if (direction === 'pause') {
      viewer.clock.multiplier = 0;
      viewer.clock.shouldAnimate = false;
      clockPlayingRef.current = false;
      setPlaying(false);
      setTimeDirection('pause');
      return;
    }
    const raw = magnitudeOverride ?? Math.abs(Number(timeSpeedInput));
    const requestedMagnitude = Number.isFinite(raw) && raw > 0 ? Math.max(0.01, raw) : 1;
    const magnitude = Math.min(3_000, requestedMagnitude);
    if (requestedMagnitude > 3_000) {
      setTimeError('Maximum smooth astronomical playback is 3,000×. Higher speeds skip too much sky motion per rendered frame.');
    } else {
      setTimeError('');
    }
    const signed = direction === 'reverse' ? -magnitude : magnitude;
    viewer.clock.multiplier = signed;
    viewer.clock.shouldAnimate = true;
    clockPlayingRef.current = true;
    setPlaying(true);
    setTimeDirection(direction);
    setTimeSpeedInput(String(magnitude));
  }, [timeSpeedInput]);

  const changeSpeedFactor = useCallback((factor: 0.5 | 2) => {
    const raw = Number(timeSpeedInput);
    const current = Number.isFinite(raw) && raw > 0 ? raw : 1;
    const next = current * factor;
    setTimeSpeedInput(String(next));
    if (timeDirection !== 'pause') setClockSpeed(timeDirection, next);
  }, [timeSpeedInput, timeDirection, setClockSpeed]);

  const openTimeControl = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setTimeError('The astronomical clock is not ready yet.');
      return;
    }
    const instant = JulianDate.toDate(viewer.clock.currentTime);
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    formatClockFields(instant, longitude);
    setDayInput(String(instant.getUTCDate()).padStart(2, '0'));
    setMonthInput(String(instant.getUTCMonth() + 1).padStart(2, '0'));
    setYearInput(String(instant.getUTCFullYear()));
    setCalendarMonth(instant.getUTCMonth());
    setCalendarYear(instant.getUTCFullYear());
    const speed = viewer.clock.shouldAnimate ? viewer.clock.multiplier : 0;
    setTimeDirection(speed < 0 ? 'reverse' : speed > 0 ? 'forward' : 'pause');
    setTimeSpeedInput(String(Math.abs(speed || 1)));
    setActiveMainMenuEntry('time');
    setTimeControlOpen(true);
    setMainMenuOpen(false);
    setTimeError('');
  }, [formatClockFields, droneTelemetry.longitude]);

  const moveCalendarMonth = useCallback((delta: -1 | 1) => {
    const next = new Date(Date.UTC(calendarYear, calendarMonth + delta, 1));
    setCalendarMonth(next.getUTCMonth());
    setCalendarYear(next.getUTCFullYear());
  }, [calendarYear, calendarMonth]);

  const selectCalendarDay = useCallback((day: number) => {
    setDayInput(String(day).padStart(2, '0'));
    setMonthInput(String(calendarMonth + 1).padStart(2, '0'));
    setYearInput(String(calendarYear));
  }, [calendarMonth, calendarYear]);

  const setOpticsFovValue = useCallback((value: number) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed() || !Number.isFinite(value)) return;
    const safeFov = clamp(value, 0.00001, 135);
    const frustum = viewer.camera.frustum;
    if (!('fov' in frustum) || typeof frustum.fov !== 'number') {
      setOpticsError('The active Cesium camera frustum does not support perspective FOV controls.');
      return;
    }
    opticsFovRef.current = safeFov;
    setOpticsFov(safeFov);
    // Cesium PerspectiveFrustum.fov is horizontal when aspect ratio >= 1.
    frustum.fov = CesiumMath.toRadians(safeFov);
    setOpticsError('');
    viewer.scene.requestRender();
  }, []);

  const setOpticsZoom = useCallback((direction: -1 | 1) => {
    // Decrease FOV to zoom in; increase FOV to zoom out.
    setOpticsFovValue(opticsFovRef.current * (direction < 0 ? 0.8 : 1.25));
  }, [setOpticsFovValue]);

  const saveOpticsCamera = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return false;
    const camera = viewer.camera;
    opticsSavedPoseRef.current = {
      position: Cartesian3.clone(camera.position),
      direction: Cartesian3.clone(camera.direction),
      up: Cartesian3.clone(camera.up),
    };
    const savedFrustum = camera.frustum;
    if ('fov' in savedFrustum && typeof savedFrustum.fov === 'number') {
      opticsSavedFovRef.current = CesiumMath.toDegrees(savedFrustum.fov);
    } else {
      opticsSavedFovRef.current = opticsFovRef.current;
    }
    return true;
  }, []);

  const restoreOpticsCamera = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    // Release only the celestial lock. The scene preUpdate loop will put the
    // camera back on the drone's current live chase pose; restoring a saved
    // pose here would jump backwards if the drone moved while tracking.
    opticsModeRef.current = false;
    opticsTargetRef.current = 'Free (None)';
    opticsSavedPoseRef.current = null;
    setOpticsTarget('Free (None)');
    setOpticsBodyInfo(null);
    // Keep the current optical FOV. Zoom is global and remains active in free
    // drone mode, not only while an astronomical target is selected.
    viewer.scene.requestRender();
  }, []);

  const setOpticsTargetState = useCallback((target: string) => {
    const allowed = ['Free (None)', 'Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune'];
    if (!allowed.includes(target)) {
      setOpticsError('Only the Sun, Moon and eight planets are available.');
      return;
    }
    opticsTargetRef.current = target;
    setOpticsTarget(target);
    setOpticsError('');
    if (target === 'Free (None)') {
      setOpticsBodyInfo(null);
      restoreOpticsCamera();
      setOpticsMessage('Free view selected. Celestial bodies remain placed from DE440.');
      return;
    }
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setOpticsError('The 3D camera is not ready yet.');
      return;
    }
    if (!opticsModeRef.current) {
      if (!saveOpticsCamera()) return;
      opticsModeRef.current = true;
    }
    const body = celestialPositionsRef.current[target];
    setOpticsBodyInfo(body ?? null);
    setOpticsMessage(body
      ? `Tracking ${target} with the live DE440 apparent position.`
      : `Tracking ${target}: waiting for the first DE440 position sample…`);
    viewer.scene.requestRender();
  }, [restoreOpticsCamera, saveOpticsCamera]);

  const fitSelectedBody = useCallback((fit: 'width' | 'height') => {
    const target = opticsTargetRef.current;
    if (target === 'Free (None)') {
      setOpticsError('Select the Sun, Moon or a planet before using Fit.');
      return;
    }
    const body = celestialPositionsRef.current[target];
    const viewer = viewerRef.current;
    if (!body || !viewer || viewer.isDestroyed()) {
      setOpticsError(`No DE440 distance is available for ${target} yet. Wait for the ephemeris update.`);
      return;
    }
    if (!(body.angular_diameter_deg > 0) || !Number.isFinite(body.angular_diameter_deg)) {
      setOpticsError(`DE440 returned an invalid angular diameter for ${target}.`);
      return;
    }
    setOpticsError('');
    setOpticsAspectMode(fit);
    const aspect = Math.max(0.01, viewer.canvas.clientWidth / Math.max(1, viewer.canvas.clientHeight));
    // Keep a 15% breathing margin while matching the real apparent angular diameter.
    const desiredDiameter = CesiumMath.toRadians(body.angular_diameter_deg * 1.15);
    const halfTangent = Math.tan(desiredDiameter / 2);
    // Cesium PerspectiveFrustum.fov is horizontal in landscape and vertical in portrait.
    const fovRadians = fit === 'width'
      ? (aspect >= 1 ? 2 * Math.atan(halfTangent) : 2 * Math.atan(halfTangent / aspect))
      : (aspect >= 1 ? 2 * Math.atan(halfTangent * aspect) : 2 * Math.atan(halfTangent));
    setOpticsFovValue(CesiumMath.toDegrees(fovRadians));
    setOpticsMessage(
      `${target} fitted to ${fit === 'width' ? 'width' : 'height'} using its DE440 topocentric angular diameter (${body.angular_diameter_arcsec.toFixed(3)} arcsec).`,
    );
  }, [setOpticsFovValue]);

  const resetOptics = useCallback(() => {
    setOpticsError('');
    setOpticsAspectMode('width');
    setOpticsTargetState('Free (None)');
    setOpticsFovValue(90);
    setOpticsMessage('Optics reset to 90° · Free view.');
  }, [setOpticsTargetState, setOpticsFovValue]);

  const closeOptics = useCallback(() => {
    // The panel is only a control surface. Keep the selected DE440 target locked.
    opticsOpenRef.current = false;
    setOpticsOpen(false);
    setOpticsMessage('Tracking is still active; closing this panel does not release the target.');
  }, []);

  const openOptics = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setOpticsError('The 3D camera is not ready yet.');
      return;
    }
    opticsOpenRef.current = true;
    setOpticsOpen(true);
    const currentTarget = opticsTargetRef.current;
    setOpticsBodyInfo(currentTarget === 'Free (None)' ? null : celestialPositionsRef.current[currentTarget] ?? null);
    setOpticsError('');
    setOpticsMessage('Live topocentric tracking · DE440 ephemerides · true physical radii and distances.');
    setActiveMainMenuEntry('optics');
    setMainMenuOpen(false);
    const currentFrustum = viewer.camera.frustum;
    if ('fov' in currentFrustum && typeof currentFrustum.fov === 'number') {
      opticsFovRef.current = CesiumMath.toDegrees(currentFrustum.fov);
      setOpticsFov(opticsFovRef.current);
    } else {
      setOpticsError('The active Cesium camera frustum is not perspective.');
    }
  }, []);

  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {
    setActiveMainMenuEntry(entry.id);
    setMainMenuOpen(false);
    if (entry.id === 'catalog') {
      setLocalCircumstancesOpen(false);
      setTimeControlOpen(false);
      opticsOpenRef.current = false;
      setOpticsOpen(false);
      setEclipseCalculatorOpen(false);
      setEclipsePanelOpen(true);
      setMapNotice('');
      return;
    }
    if (entry.id === 'time') {
      openTimeControl();
      return;
    }
    if (entry.id === 'optics') {
      openOptics();
      return;
    }
    if (entry.id === 'exit') {
      setMapNotice('Close this browser tab to exit the web application.');
      return;
    }
    setMapNotice(`${entry.label} is listed in the original simulator menu. Its dedicated web controls have not been ported yet.`);
  }, [openTimeControl, openOptics]);

  const refreshLocalCircumstances = useCallback(async () => {
    setLocalCircumstancesLoading(true);
    setLocalCircumstancesError('');
    setLocalCircumstancesResult(null);
    try {
      const viewer = viewerRef.current;
      const now = viewer && !viewer.isDestroyed()
        ? JulianDate.toDate(viewer.clock.currentTime)
        : new Date(`${date}T${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00Z`);
      if (Number.isNaN(now.getTime())) throw new Error('The simulation clock does not contain a valid UTC date/time.');

      // Read the current drone observer pose only. Do not write to the drone state,
      // camera anchor, velocity, orientation or flight controls from this workflow.
      const drone = droneStateRef.current;
      const lat = drone?.latitude ?? droneTelemetry.latitude;
      const lon = drone?.longitude ?? droneTelemetry.longitude;
      const elevationM = drone?.altitude ?? droneTelemetry.absoluteAltitude;
      const dateValue = `${String(now.getUTCFullYear()).padStart(4, '0')}-${String(now.getUTCMonth() + 1).padStart(2, '0')}-${String(now.getUTCDate()).padStart(2, '0')}`;
      setLocalObserverSnapshot({ latitude: lat, longitude: lon, elevationM, dateTimeUtc: now.toISOString() });

      const localResult = await calculateLocal({
        date: dateValue,
        latitude: lat,
        longitude: lon,
        elevation_m: elevationM,
        hour: now.getUTCHours(),
        minute: now.getUTCMinutes(),
        second: now.getUTCSeconds() + now.getUTCMilliseconds() / 1000,
        language,
      });
      setLocalCircumstancesResult(localResult);
    } catch (calculationError) {
      setLocalCircumstancesError(errorMessage(calculationError));
    } finally {
      setLocalCircumstancesLoading(false);
    }
  }, [date, hour, minute, droneTelemetry.latitude, droneTelemetry.longitude, droneTelemetry.absoluteAltitude, language]);

  const toggleLocalCircumstances = useCallback(() => {
    if (localCircumstancesOpen) {
      setLocalCircumstancesOpen(false);
      return;
    }
    setMainMenuOpen(false);
    setEclipsePanelOpen(false);
    setEclipseCalculatorOpen(false);
    setLocalCircumstancesOpen(true);
    void refreshLocalCircumstances();
  }, [localCircumstancesOpen, refreshLocalCircumstances]);

  const exportLocalCircumstances = useCallback((format: 'csv' | 'txt') => {
    if (!localCircumstancesResult || !localObserverSnapshot) return;
    const rows = parseLocalCircumstanceRows(localCircumstancesResult.report);
    const summary = [
      'LOCAL SOLAR CIRCUMSTANCES',
      `Date/Time UTC: ${localObserverSnapshot.dateTimeUtc}`,
      `Latitude: ${localObserverSnapshot.latitude.toFixed(6)}`,
      `Longitude: ${localObserverSnapshot.longitude.toFixed(6)}`,
      `Elevation: ${localObserverSnapshot.elevationM.toFixed(1)} m`,
      `Type: ${localCircumstancesResult.eclipse_type}`,
      `Magnitude: ${localCircumstancesResult.magnitude.toFixed(5)}`,
      `Obscuration: ${localCircumstancesResult.obscuration_percent.toFixed(2)}%`,
    ];
    const columns = ['Event', 'UTC Time', 'Limb Correction', 'Altitude', 'Azimuth', 'P'];
    const escapeCsv = (value: string) => `"${value.replace(/"/g, '""')}"`;
    const tableRows = rows.map((row) => [row.event, row.utcTime, row.limbCorrection, row.altitude, row.azimuth, row.positionAngle]);
    const content = format === 'csv'
      ? `${columns.map(escapeCsv).join(',')}\n${tableRows.map((row) => row.map(escapeCsv).join(',')).join('\n')}\n`
      : `${summary.join('\n')}\n\n${columns.join(' | ')}\n${tableRows.map((row) => row.join(' | ')).join('\n')}\n\n${localCircumstancesResult.report}`;
    const blob = new Blob([content], { type: format === 'csv' ? 'text/csv;charset=utf-8' : 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `local-solar-circumstances-${localObserverSnapshot.dateTimeUtc.slice(0, 10)}.${format}`;
    anchor.click();
    URL.revokeObjectURL(url);
  }, [localCircumstancesResult, localObserverSnapshot]);

  const zoomBy = useCallback((direction: -1 | 1) => {
    // Global zoom is optical in every camera mode, with or without a target.
    // FOV changes only; camera position, chase distance and drone altitude stay put.
    setOpticsFovValue(
      clamp(opticsFovRef.current * (direction > 0 ? 1.25 : 0.8), 0.00001, 135),
    );
  }, [setOpticsFovValue]);

  const toggleCameraMode = useCallback(() => {
    const next: CameraMode = cameraModeRef.current === 'ground' ? 'overhead' : 'ground';
    cameraModeRef.current = next;
    setCameraMode(next);
  }, []);

  const toggleClouds = useCallback(() => {
    const layer = cloudSatelliteLayerRef.current;
    if (!layer) {
      setMapNotice('NASA satellite imagery is still initializing. Try again in a moment.');
      return;
    }
    const next = !cloudsVisibleRef.current;
    cloudsVisibleRef.current = next;
    layer.show = next;
    for (const baseLayer of baseImageryLayersRef.current) {
      if (baseLayer && !baseLayer.isDestroyed()) baseLayer.show = !next;
    }
    setCloudsVisible(next);
    setMapNotice(next
      ? 'NASA VIIRS daily true-colour imagery enabled. It shows observed clouds in the satellite scene; it is not a 3D volumetric cloud simulation.'
      : 'Restored Cesium ion / fallback basemap.');
    viewerRef.current?.scene.requestRender();
  }, []);

  const togglePlay = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    if (viewer.clock.shouldAnimate) setClockSpeed('pause');
    else setClockSpeed('forward');
  }, [setClockSpeed]);

  useEffect(() => {
    const host = globeHost.current;
    if (!host) return undefined;

    let cancelled = false;
    let viewer: Viewer | null = null;
    let clickHandler: ScreenSpaceEventHandler | null = null;
    let fallbackLayer: ImageryLayer | null = null;
    let ionLayer: ImageryLayer | null = null;
    let satelliteCloudLayer: ImageryLayer | null = null;
    let teleportRequestId = 0;
    let telemetryTimer = 0;
    let clockUiTimer = 0;
    const keys = droneKeysRef.current;
    // Keep physical KeyboardEvent.code values so multiple held keys are tracked
    // independently. This also distinguishes left/right Shift and avoids relying
    // on browser key-repeat events to keep a key logically pressed.
    const controlByCode: Record<string, string> = {
      KeyW: 'w', KeyA: 'a', KeyS: 's', KeyD: 'd',
      KeyQ: 'q', KeyE: 'e', ShiftLeft: 'shift', ShiftRight: 'shift',
    };
    const getStoredControlKey = (event: KeyboardEvent): string | null => {
      if (controlByCode[event.code]) return event.code;
      const fallback = event.key.toLowerCase();
      return ['w', 'a', 's', 'd', 'q', 'e', 'shift'].includes(fallback) ? fallback : null;
    };
    const clearFlightKeys = () => { keys.clear(); };
    let onKeyDown: ((event: KeyboardEvent) => void) | null = null;
    let onKeyUp: ((event: KeyboardEvent) => void) | null = null;
    let onBlur: (() => void) | null = null;
    let onVisibilityChange: (() => void) | null = null;
    let onPointerDown: ((event: PointerEvent) => void) | null = null;
    let onPointerMove: ((event: PointerEvent) => void) | null = null;
    let onPointerUp: (() => void) | null = null;
    let onWheel: ((event: WheelEvent) => void) | null = null;
    let onClockTick: (() => void) | null = null;
    let onDronePreUpdate: (() => void) | null = null;
    let lastDroneFrameTimestamp: number | null = null;
    let onSceneRenderError: ((scene: unknown, error: unknown) => void) | null = null;

    const activeViewer = () => !cancelled && viewer && !viewer.isDestroyed() ? viewer : null;

    const showFallbackImagery = (reason?: string) => {
      const current = activeViewer();
      if (!current || fallbackLayer) return;
      try {
        fallbackLayer = current.imageryLayers.addImageryProvider(new OpenStreetMapImageryProvider({
          url: 'https://tile.openstreetmap.org/',
        }));
        baseImageryLayersRef.current = [fallbackLayer];
        fallbackLayer.show = !cloudsVisibleRef.current;
        setImageryStatus('OPENSTREETMAP FALLBACK');
        if (reason) setMapNotice(reason);
      } catch (fallbackError) {
        console.error('[Cesium] Fallback imagery could not be created:', fallbackError);
        setImageryStatus('NO IMAGERY');
      }
    };

    const applySimulationTime = (clockViewer: Viewer, dateValue: string, hourValue: string, minuteValue: string) => {
      const [year, month, day] = dateValue.split('-').map(Number);
      const h = Number(hourValue);
      const m = Number(minuteValue);
      const dateObject = new Date(Date.UTC(year, month - 1, day, h, m, 0));
      clockViewer.clock.currentTime = JulianDate.fromDate(dateObject);
      clockViewer.clock.multiplier = SIMULATION_RATE;
      const iso = dateObject.toISOString().replace('T', ' ').replace('.000Z', ' UTC');
      setSimulationTime(iso);
    };

    try {
      if (CESIUM_ION_TOKEN) Ion.defaultAccessToken = CESIUM_ION_TOKEN;
      viewer = new Viewer(host, {
        animation: false,
        timeline: false,
        geocoder: false,
        homeButton: false,
        sceneModePicker: false,
        baseLayerPicker: false,
        navigationHelpButton: false,
        infoBox: false,
        selectionIndicator: false,
        fullscreenButton: false,
        baseLayer: false,
        scene3DOnly: true,
        requestRenderMode: false,
        shouldAnimate: false,
      });
      viewerRef.current = viewer;
      // The optical FOV is global, including the free drone-camera mode.
      // Start from Cesium's actual frustum value so the first wheel movement
      // never jumps from a hard-coded 90 degrees.
      const initialCameraFrustum = viewer.camera.frustum;
      if ('fov' in initialCameraFrustum && typeof initialCameraFrustum.fov === 'number') {
        const initialCameraFov = CesiumMath.toDegrees(initialCameraFrustum.fov);
        opticsFovRef.current = initialCameraFov;
        opticsSavedFovRef.current = initialCameraFov;
        setOpticsFov(initialCameraFov);
      }
      viewer.scene.backgroundColor = Color.fromCssColorString('#07111b') ?? Color.BLACK;
      viewer.scene.globe.baseColor = Color.fromCssColorString('#18334a') ?? Color.BLUE;
      viewer.scene.globe.enableLighting = true;
      // Keep near-surface drone/labels out of the depth-buffer LOD flicker path.
      // Cesium warns that terrain depth testing can make primitives disappear
      // intermittently when terrain tiles refine or numerical noise changes.
      viewer.scene.globe.depthTestAgainstTerrain = false;
      // Keep neighbouring terrain tiles resident while the drone moves quickly.
      // A slightly relaxed screen-space error reduces rapid high/low LOD swapping.
      viewer.scene.globe.tileCacheSize = 768;
      viewer.scene.globe.preloadAncestors = true;
      viewer.scene.globe.preloadSiblings = true;
      // A modestly relaxed LOD threshold avoids aggressive high-detail tile churn
      // while retaining a sharp close-range terrain image.
      viewer.scene.globe.maximumScreenSpaceError = 3.5;
      // Do not let an optional visual layer stop the whole globe from rendering.
      viewer.scene.rethrowRenderErrors = false;
      onSceneRenderError = (_scene, renderError) => {
        const message = errorMessage(renderError);
        console.error('[Cesium] Scene render error:', renderError);
        if (/maximum texture size|texture size \(0\)/i.test(message)) {
          if (satelliteCloudLayer) satelliteCloudLayer.show = false;
          cloudsVisibleRef.current = false;
          setCloudsVisible(false);
          for (const baseLayer of baseImageryLayersRef.current) {
            if (baseLayer && !baseLayer.isDestroyed()) baseLayer.show = true;
          }
          setMapNotice('The optional NASA satellite layer was disabled after a WebGL texture error. The globe and drone remain available.');
        }
      };
      viewer.scene.renderError.addEventListener(onSceneRenderError);
      viewer.scene.screenSpaceCameraController.enableInputs = false;
      viewer.clock.clockRange = ClockRange.UNBOUNDED;
      viewer.clock.multiplier = SIMULATION_RATE;
      viewer.clock.shouldAnimate = false;
      applySimulationTime(viewer, INITIAL_DATE, INITIAL_HOUR, INITIAL_MINUTE);

      // Keep a visible globe immediately; replace OSM with ion imagery when ready.
      showFallbackImagery();
      // NASA GIBS VIIRS true-colour daily imagery contains real observed clouds.
      // It follows the selected simulation date (not the computer's current date).
      const installNasaCloudImagery = (dateValue: string) => {
        const current = activeViewer();
        if (!current) return;
        const normalizedDate = /^\d{4}-\d{2}-\d{2}$/.test(dateValue) ? dateValue : INITIAL_DATE;
        if (cloudImageryDateRef.current === normalizedDate && satelliteCloudLayer) return;

        if (satelliteCloudLayer) {
          current.imageryLayers.remove(satelliteCloudLayer, true);
          satelliteCloudLayer = null;
        }

        const provider = createNasaCloudImageryProvider(normalizedDate);
        const nextLayer = current.imageryLayers.addImageryProvider(provider);
        nextLayer.show = cloudsVisibleRef.current;
        satelliteCloudLayer = nextLayer;
        cloudSatelliteLayerRef.current = nextLayer;
        cloudImageryDateRef.current = normalizedDate;

        provider.errorEvent.addEventListener((providerError) => {
          console.warn('[NASA GIBS] Satellite cloud imagery request failed:', providerError);
          if (!activeViewer() || cloudSatelliteLayerRef.current !== nextLayer) return;
          nextLayer.show = false;
          if (cloudsVisibleRef.current) {
            cloudsVisibleRef.current = false;
            setCloudsVisible(false);
            for (const baseLayer of baseImageryLayersRef.current) {
              if (baseLayer && !baseLayer.isDestroyed()) baseLayer.show = true;
            }
            setMapNotice('NASA GIBS imagery is temporarily unavailable; restored the normal basemap.');
          }
        });
      };
      setCloudImageryDateRef.current = installNasaCloudImagery;
      installNasaCloudImagery(INITIAL_DATE);

      const initialState: DroneState = {
        longitude: INITIAL_LONGITUDE,
        latitude: INITIAL_LATITUDE,
        altitude: 227 + DRONE_START_REFERENCE_OFFSET_M,
        heading: CesiumMath.toRadians(20),
        pitch: 0,
        velocityEast: 0,
        velocityNorth: 0,
        velocityUp: 0,
      };
      droneReferenceElevationRef.current = 227;
      droneAltitudeOffsetRef.current = DRONE_START_REFERENCE_OFFSET_M;
      droneStateRef.current = initialState;
      const initialPosition = Cartesian3.fromDegrees(initialState.longitude, initialState.latitude, initialState.altitude);
      const initialOrientation = Transforms.headingPitchRollQuaternion(
        initialPosition,
        new HeadingPitchRoll(initialState.heading, 0, 0),
      );
      const dronePositionProperty = new ConstantPositionProperty(initialPosition);
      const droneOrientationProperty = new ConstantProperty(initialOrientation);
      const droneAlignedAxisProperty = new ConstantProperty(
        Ellipsoid.WGS84.geodeticSurfaceNormal(initialPosition, new Cartesian3()),
      );
      const droneBillboardRotationProperty = new ConstantProperty(-initialState.heading);
      // Keep a typed handle to the billboard visibility property so it can be
      // switched off after the GLB meshes are ready.
      const droneBillboardShowProperty = new ConstantProperty(true);

      // The billboard is only a temporary fallback while the two real meshes load.
      // It is hidden automatically as soon as the 3D body and four rotors are ready.
      const droneEntity = viewer.entities.add({
        id: 'eclipse-simulator-drone-marker',
        position: dronePositionProperty,
        orientation: droneOrientationProperty,
        billboard: {
          image: DRONE_ICON,
          width: 68,
          height: 68,
          alignedAxis: droneAlignedAxisProperty,
          rotation: droneBillboardRotationProperty,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
          show: droneBillboardShowProperty,
        },
        label: {
          text: 'DRONE',
          font: 'bold 11px monospace',
          fillColor: Color.CYAN,
          outlineColor: Color.BLACK,
          outlineWidth: 3,
          pixelOffset: new Cartesian2(0, -38),
          show: false,
          disableDepthTestDistance: 1000,
        },
      });
      droneEntityRef.current = droneEntity;

      // Capture a non-null Viewer instance before entering the async loader.
      // The effect owns this instance until cleanup destroys it.
      if (!viewer) throw new Error('Cesium viewer was not initialized before drone mesh setup.');
      const meshViewer = viewer;

      // One GLB now contains the real Unreal hierarchy. Its Body node owns the
      // four rotor nodes, just like PropComp->SetupAttachment(DroneMesh, SocketName).
      void (async () => {
        let droneModel: Model | null = null;
        let modelWasAdded = false;
        try {
          const assetResponse = await fetch(DRONE_MODEL_URL, { method: 'HEAD' });
          if (!assetResponse.ok) {
            throw new Error(`Missing ${DRONE_MODEL_URL} (HTTP ${assetResponse.status}).`);
          }

          const initialModelMatrix = Transforms.headingPitchRollToFixedFrame(
            initialPosition,
            new HeadingPitchRoll(
              initialState.heading + CesiumMath.toRadians(DRONE_MESH_HEADING_OFFSET_DEG),
              0,
              0,
            ),
            Ellipsoid.WGS84,
          );

          droneModel = await Model.fromGltfAsync({
            url: DRONE_MODEL_URL,
            modelMatrix: Matrix4.clone(initialModelMatrix, new Matrix4()),
            scale: 1.0,
            minimumPixelSize: 24,
            maximumScale: 100,
            allowPicking: false,
          });

          if (cancelled || meshViewer.isDestroyed()) {
            droneModel.destroy();
            return;
          }

          // Put the primitive into the scene before waiting. Some Cesium builds
          // finish runtime-node initialization on the scene update/render cycle.
          meshViewer.scene.primitives.add(droneModel);
          modelWasAdded = true;
          meshViewer.scene.requestRender();
          await waitForDroneModelReady(droneModel);

          if (cancelled || meshViewer.isDestroyed() || droneModel.isDestroyed()) {
            if (!droneModel.isDestroyed()) {
              if (!meshViewer.isDestroyed()) meshViewer.scene.primitives.remove(droneModel);
              if (!droneModel.isDestroyed()) droneModel.destroy();
            }
            return;
          }
          if (!droneModel.ready) {
            throw new Error('Cesium signalled model readiness, but Model.ready is still false.');
          }

          // Only access runtime nodes after the explicit readyEvent / ready gate.
          // Keep the original matrices so each prop spins around its own pivot.
          const bodyNode = droneModel.getNode('Body');
          const rotorNodes = DRONE_ROTOR_NODE_NAMES.map((nodeName) => droneModel!.getNode(nodeName));
          if (!bodyNode || rotorNodes.some((node) => !node)) {
            const found = DRONE_ROTOR_NODE_NAMES.filter((_name, index) => !rotorNodes[index]);
            throw new Error(`The GLB hierarchy is incomplete. Missing Body or rotor nodes: ${found.join(', ') || 'Body'}.`);
          }

          const resolvedRotorNodes = rotorNodes as DroneTransformNode[];
          droneModelRigRef.current = {
            model: droneModel,
            bodyNode,
            rotorNodes: resolvedRotorNodes,
            bodyBaseMatrix: Matrix4.clone(bodyNode.originalMatrix, new Matrix4()),
            rotorBaseMatrices: resolvedRotorNodes.map((node) => Matrix4.clone(node.originalMatrix, new Matrix4())),
            modelMatrix: Matrix4.clone(initialModelMatrix, new Matrix4()),
            spinAngle: 0,
          };
          droneVisualPitchRef.current = 0;
          droneVisualRollRef.current = 0;
          droneBillboardShowProperty.setValue(false);
          console.info('[Drone] Loaded Unreal FBX-derived GLB with four animated rotors:', DRONE_MODEL_URL);
        } catch (meshError) {
          if (droneModel && !droneModel.isDestroyed()) {
            if (modelWasAdded && !meshViewer.isDestroyed()) {
              meshViewer.scene.primitives.remove(droneModel);
            } else {
              droneModel.destroy();
            }
          }
          console.error('[Drone] Could not load the 3D mesh rig:', meshError);
          if (!cancelled) {
            setMapNotice(`3D drone mesh load failed: ${errorMessage(meshError)}. The navigation marker remains active.`);
          }
        }
      })();

      // Terrain samples are fetched from the terrain provider only; the NASA cloud layer is imagery.

      onKeyDown = (event) => {
        if (isTypingTarget(event.target)) return;
        const storedKey = getStoredControlKey(event);
        if (storedKey) {
          event.preventDefault();
          keys.add(storedKey);
        }
        if (event.key.toLowerCase() === 'escape') setEclipsePanelOpen(false);
      };
      onKeyUp = (event) => {
        const storedKey = getStoredControlKey(event);
        if (storedKey) keys.delete(storedKey);
      };
      onBlur = clearFlightKeys;
      onVisibilityChange = () => {
        if (document.visibilityState !== 'visible') clearFlightKeys();
      };
      // Capture-phase document listeners reliably receive keyup even when a UI
      // child or Cesium canvas currently owns focus.
      document.addEventListener('keydown', onKeyDown, true);
      document.addEventListener('keyup', onKeyUp, true);
      window.addEventListener('blur', onBlur);
      document.addEventListener('visibilitychange', onVisibilityChange);

      onPointerDown = (event) => {
        if (event.button !== 0) return;
        if ((event.target as HTMLElement | null)?.closest(
          '.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .time-control-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'
        )) return;

        if (opticsModeRef.current && opticsTargetRef.current !== 'Free (None)') {
          // A click on the 3D scene is the explicit "unlock" gesture.
          setOpticsOpen(false);
          restoreOpticsCamera();
          setOpticsMessage('Tracking released. Free drone camera controls are active.');
        }

        if (cameraModeRef.current === 'overhead') return;
        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        host.setPointerCapture?.(event.pointerId);
      };
      onPointerMove = (event) => {
        if (!dronePointerRef.current.active || event.buttons === 0) return;
        dronePointerRef.current.dx += event.movementX;
        dronePointerRef.current.dy += event.movementY;
      };
      onPointerUp = () => { dronePointerRef.current.active = false; };
      host.addEventListener('pointerdown', onPointerDown);
      window.addEventListener('pointermove', onPointerMove);
      window.addEventListener('pointerup', onPointerUp);

      onWheel = (event) => {
        const target = event.target as HTMLElement | null;
        if (target?.closest(
          '.optics-panel, .time-control-panel, .main-menu-panel, .eclipse-panel, .local-circumstances-panel, .location-placement-panel, input, textarea, select'
        )) return;

        event.preventDefault();
        const multiplier = Math.exp(event.deltaY * 0.0012);
        // Wheel zoom always changes FOV, in ground/overhead mode and whether
        // a celestial target is selected or not. It never translates the camera.
        const currentViewer = activeViewer();
        const frustum = currentViewer?.camera.frustum;
        const actualFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
          ? CesiumMath.toDegrees(frustum.fov)
          : opticsFovRef.current;
        setOpticsFovValue(clamp(actualFov * multiplier, 0.00001, 135));
      };
      host.addEventListener('wheel', onWheel, { passive: false });

      clickHandler = new ScreenSpaceEventHandler(viewer.scene.canvas);
      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        if (cameraModeRef.current !== 'overhead') return;
        const current = activeViewer();
        const state = droneStateRef.current;
        if (!current || !state) return;

        // Intersect the actual rendered globe/terrain. Do not use scene.pickPosition:
        // it can return a cloud, label, marker or another depth-buffer primitive.
        const pickRay = current.camera.getPickRay(movement.position);
        let picked: Cartesian3 | undefined;
        if (pickRay) {
          picked = current.scene.globe.pick(pickRay, current.scene) ?? undefined;
        }
        // If the terrain tile under the cursor is not loaded yet, use the visible
        // surface/ellipsoid for the immediate move and refine the reference once.
        picked ??= current.camera.pickEllipsoid(movement.position, current.scene.globe.ellipsoid);
        if (!picked) {
          setMapNotice('No Earth surface at that point. Click directly on the globe.');
          return;
        }

        const carto = Cartographic.fromCartesian(picked);
        const lat = CesiumMath.toDegrees(carto.latitude);
        const lon = wrapLongitude(CesiumMath.toDegrees(carto.longitude));
        const clickedGround = Number.isFinite(carto.height)
          ? carto.height
          : droneReferenceElevationRef.current;

        // Teleport the aircraft itself, preserve its vertical offset from the
        // reference point, and remove old momentum so it does not drift away.
        const ticket = ++teleportRequestId;
        const retainedReferenceOffset = clamp(droneAltitudeOffsetRef.current, DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
        // A map teleport is an explicit re-anchor event; normal flight never
        // changes the camera's reference transform.
        cameraAnchorTransformRef.current = null;
        cameraAnchorInverseRef.current = null;
        lastDroneFrameTimestamp = null;
        state.longitude = lon;
        state.latitude = lat;
        state.velocityEast = 0;
        state.velocityNorth = 0;
        state.velocityUp = 0;
        droneReferenceElevationRef.current = clickedGround;
        droneAltitudeOffsetRef.current = retainedReferenceOffset;
        state.altitude = clickedGround + retainedReferenceOffset;

        setLatitude(lat.toFixed(5));
        setLongitude(lon.toFixed(5));
        setMapNotice(`Drone teleported to ${lat.toFixed(5)}°, ${lon.toFixed(5)}°. Refining terrain height…`);

        const provider = terrainProviderRef.current;
        if (provider) {
          void sampleGroundHeight(provider, lon, lat).then((groundHeight) => {
            const liveState = droneStateRef.current;
            if (ticket !== teleportRequestId || !activeViewer() || !liveState || groundHeight === null) return;
            // Ignore an older response if the drone has since been moved elsewhere.
            if (Math.abs(liveState.longitude - lon) > 1e-9 || Math.abs(liveState.latitude - lat) > 1e-9) return;
            droneReferenceElevationRef.current = groundHeight;
            liveState.altitude = groundHeight + droneAltitudeOffsetRef.current;
            cameraAnchorTransformRef.current = null;
            cameraAnchorInverseRef.current = null;
            setMapNotice(`Drone positioned at ${lat.toFixed(5)}°, ${lon.toFixed(5)}° · terrain elevation ${groundHeight.toFixed(1)} m WGS84.`);
          }).catch((sampleError) => {
            console.warn('[Drone] Teleport terrain refinement failed; using rendered surface height.', sampleError);
            if (ticket === teleportRequestId) {
              setMapNotice('Drone teleported. Terrain refinement unavailable; using the visible surface height.');
            }
          });
        } else {
          setMapNotice('Drone teleported on the WGS84 ellipsoid. Detailed terrain is not available.');
        }
      }, ScreenSpaceEventType.LEFT_CLICK);

      const stepDrone = () => {
        const timestamp = performance.now();
        const current = activeViewer();
        const state = droneStateRef.current;
        if (!current || !state) return;
        const previous = lastDroneFrameTimestamp ?? timestamp;
        const dt = clamp((timestamp - previous) / 1000, 0, 0.05);
        lastDroneFrameTimestamp = timestamp;

        if (dt > 0) {
          // Read each physical key independently. No watchdog timeout is used:
          // keyup, window blur and page visibility changes release the controls.
          const isDown = (code: string, fallback: string) => keys.has(code) || keys.has(fallback);
          let forward = Number(isDown('KeyW', 'w')) - Number(isDown('KeyS', 's'));
          let right = Number(isDown('KeyD', 'd')) - Number(isDown('KeyA', 'a'));
          const vertical = Number(isDown('KeyE', 'e')) - Number(isDown('KeyQ', 'q'));
          const boost = isDown('ShiftLeft', 'shift') || isDown('ShiftRight', 'shift') ? 2 : 1;

          // Normalize only the horizontal pair, so W+D keeps a constant horizontal
          // speed. Vertical thrust is an independent axis: W+E applies full forward
          // and full climb acceleration simultaneously instead of weakening W.
          const horizontalMagnitude = Math.hypot(forward, right);
          if (horizontalMagnitude > 1) {
            forward /= horizontalMagnitude;
            right /= horizontalMagnitude;
          }
          const hasHorizontalInput = horizontalMagnitude > 0.001;
          const hasInput = hasHorizontalInput || Math.abs(vertical) > 0.001;
          const heading = state.heading;
          const sinH = Math.sin(heading);
          const cosH = Math.cos(heading);

          // Unreal-equivalent free-flight physics in the local tangent frame.
          // Positive vertical input is E (climb); negative is Q (descend).
          // All three axes receive the same thrust, quadratic drag and braking.
          const accelerationEast = (forward * sinH + right * cosH) * DRONE_ACCELERATION_MPS2 * boost;
          const accelerationNorth = (forward * cosH - right * sinH) * DRONE_ACCELERATION_MPS2 * boost;
          const accelerationUp = vertical * DRONE_ACCELERATION_MPS2 * boost;

          const speedBefore = Math.hypot(
            state.velocityEast,
            state.velocityNorth,
            state.velocityUp,
          );
          const activeBraking = hasInput ? 1 : 3;
          const quadraticDrag = DRONE_AIR_DRAG * speedBefore * activeBraking;

          state.velocityEast += (accelerationEast - state.velocityEast * quadraticDrag) * dt;
          state.velocityNorth += (accelerationNorth - state.velocityNorth * quadraticDrag) * dt;
          state.velocityUp += (accelerationUp - state.velocityUp * quadraticDrag) * dt;

          // Unreal's original low-speed brake is 2000 cm/s², i.e. 20 m/s².
          const speedAfterForce = Math.hypot(
            state.velocityEast,
            state.velocityNorth,
            state.velocityUp,
          );
          if (!hasInput && speedAfterForce < 10) {
            const reducedSpeed = Math.max(0, speedAfterForce - 20 * dt);
            const ratio = speedAfterForce > 0 ? reducedSpeed / speedAfterForce : 0;
            state.velocityEast *= ratio;
            state.velocityNorth *= ratio;
            state.velocityUp *= ratio;
            if (reducedSpeed < 0.02) {
              state.velocityEast = 0;
              state.velocityNorth = 0;
              state.velocityUp = 0;
            }
          }

          const maxSpeed = DRONE_MAX_SPEED_MPS * boost;
          const speedNow = Math.hypot(
            state.velocityEast,
            state.velocityNorth,
            state.velocityUp,
          );
          if (speedNow > maxSpeed) {
            const ratio = maxSpeed / speedNow;
            state.velocityEast *= ratio;
            state.velocityNorth *= ratio;
            state.velocityUp *= ratio;
          }

          // Vertical movement is measured from the fixed launch/teleport reference,
          // not from the terrain mesh under the aircraft. Cesium terrain tiles can
          // change elevation slightly when their LOD is refined; that must never
          // feed back into the aircraft's world altitude while it is in flight.
          const previousReferenceOffset = droneAltitudeOffsetRef.current;
          const nextReferenceOffset = clamp(
            previousReferenceOffset + state.velocityUp * dt,
            DRONE_MIN_REFERENCE_OFFSET_M,
            DRONE_MAX_REFERENCE_OFFSET_M,
          );
          if ((nextReferenceOffset <= DRONE_MIN_REFERENCE_OFFSET_M && state.velocityUp < 0) ||
              (nextReferenceOffset >= DRONE_MAX_REFERENCE_OFFSET_M && state.velocityUp > 0)) {
            state.velocityUp = 0;
          }
          droneAltitudeOffsetRef.current = nextReferenceOffset;
          // Integrate in the WGS84 local tangent frame: east/north metres -> lon/lat.
          const latitudeRad = CesiumMath.toRadians(state.latitude);
          // Distances are divided by metres-per-radian, then converted to degrees.
          // The previous code used metres-per-degree AND multiplied by degrees-per-radian,
          // creating a 57.3x movement error and sampling terrain several kilometres away.
          const earthRadiusM = Ellipsoid.WGS84.maximumRadius;
          const metersPerRadianLat = earthRadiusM;
          const metersPerRadianLon = earthRadiusM * Math.max(0.01, Math.cos(latitudeRad));
          state.longitude = wrapLongitude(
            state.longitude + (state.velocityEast * dt / metersPerRadianLon) * CesiumMath.DEGREES_PER_RADIAN,
          );
          state.latitude = clamp(
            state.latitude + (state.velocityNorth * dt / metersPerRadianLat) * CesiumMath.DEGREES_PER_RADIAN,
            -89.9,
            89.9,
          );
          state.altitude = droneReferenceElevationRef.current + droneAltitudeOffsetRef.current;

          if (dronePointerRef.current.active) {
            state.heading = (state.heading + dronePointerRef.current.dx * 0.0025) % (Math.PI * 2);
            state.pitch = clamp(state.pitch - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY, DRONE_LOOK_PITCH_MIN_RAD, DRONE_LOOK_PITCH_MAX_RAD);
            dronePointerRef.current.dx = 0;
            dronePointerRef.current.dy = 0;
          }

          // Do not query terrain here. The vertical reference is frozen until the
          // next explicit spawn/teleport, so terrain LOD refinement cannot move the
          // aircraft up/down as the globe streams in detail.

          const dronePosition = Cartesian3.fromDegrees(state.longitude, state.latitude, state.altitude);
          const orientation = Transforms.headingPitchRollQuaternion(
            dronePosition,
            new HeadingPitchRoll(state.heading, state.pitch, 0),
          );
          if (droneEntityRef.current) {
            // Keep the label/fallback marker aligned with the authoritative flight state.
            dronePositionProperty.setValue(dronePosition);
            droneOrientationProperty.setValue(orientation);
            droneAlignedAxisProperty.setValue(
              Ellipsoid.WGS84.geodeticSurfaceNormal(dronePosition, new Cartesian3()),
            );
            droneBillboardRotationProperty.setValue(-state.heading);
          }

          const droneRig = droneModelRigRef.current;
          if (droneRig) {
            // Match Unreal's DroneMesh lean in the source FBX component frame:
            // pitch is around local right (+X); roll is around local forward (-Y).
            // The GLB's DroneRoot applies the FBX->glTF axis conversion above these nodes,
            // so Body-node rotations must remain expressed in the original FBX axes.
            // Both are interpolated with RInterpTo(..., speed 5).
            const leanAlpha = 1 - Math.exp(-5 * dt);
            const targetVisualPitch = -forward * CesiumMath.toRadians(DRONE_VISUAL_LEAN_DEG);
            const targetVisualRoll = right * CesiumMath.toRadians(DRONE_VISUAL_LEAN_DEG);
            droneVisualPitchRef.current += (targetVisualPitch - droneVisualPitchRef.current) * leanAlpha;
            droneVisualRollRef.current += (targetVisualRoll - droneVisualRollRef.current) * leanAlpha;

            // The GLB keeps the Unreal parent-child relationship: actor/modelMatrix
            // moves the complete DroneRoot; Body gets the interpolated flight lean;
            // each Rotor_* node spins around its own local FBX +Z shaft.
            const actorMatrix = Transforms.headingPitchRollToFixedFrame(
              dronePosition,
              new HeadingPitchRoll(
                state.heading + CesiumMath.toRadians(DRONE_MESH_HEADING_OFFSET_DEG),
                0,
                0,
              ),
              Ellipsoid.WGS84,
              undefined,
              droneRig.modelMatrix,
            );
            droneRig.model.modelMatrix = Matrix4.clone(actorMatrix, droneRig.modelMatrix);

            // Unreal FRotator(Pitch, 0, Roll): in the exported FBX frame, local
            // Unreal-right is +X and local Unreal-forward is -Y.
            const pitchRotation = Quaternion.fromAxisAngle(
              DRONE_LEAN_PITCH_AXIS,
              DRONE_LEAN_PITCH_SIGN * droneVisualPitchRef.current,
              new Quaternion(),
            );
            const rollRotation = Quaternion.fromAxisAngle(
              DRONE_LEAN_ROLL_AXIS,
              DRONE_LEAN_ROLL_SIGN * droneVisualRollRef.current,
              new Quaternion(),
            );
            const bodyLeanRotation = Quaternion.multiply(rollRotation, pitchRotation, new Quaternion());
            const bodyLeanMatrix = Matrix4.fromTranslationQuaternionRotationScale(
              Cartesian3.ZERO,
              bodyLeanRotation,
              new Cartesian3(1, 1, 1),
              new Matrix4(),
            );
            droneRig.bodyNode.matrix = Matrix4.multiply(
              droneRig.bodyBaseMatrix,
              bodyLeanMatrix,
              new Matrix4(),
            );

            // Unreal uses 800°/s idle rotation, +2500°/s under acceleration,
            // plus 0.5°/s per m/s of speed. The four rotors spin in opposite pairs.
            const rotorSpeedDegreesPerSecond =
              800 + (Math.hypot(accelerationEast, accelerationNorth, accelerationUp) > 10 ? 2500 : 0) + speedNow * 0.5;
            droneRig.spinAngle = (droneRig.spinAngle + CesiumMath.toRadians(rotorSpeedDegreesPerSecond) * dt) % (Math.PI * 2);

            for (let rotorIndex = 0; rotorIndex < droneRig.rotorNodes.length; rotorIndex += 1) {
              const spinQuaternion = Quaternion.fromAxisAngle(
                DRONE_ROTOR_SPIN_AXIS,
                droneRig.spinAngle * DRONE_ROTOR_SPIN_SIGNS[rotorIndex],
                new Quaternion(),
              );
              const spinMatrix = Matrix4.fromTranslationQuaternionRotationScale(
                Cartesian3.ZERO,
                spinQuaternion,
                new Cartesian3(1, 1, 1),
                new Matrix4(),
              );
              droneRig.rotorNodes[rotorIndex].matrix = Matrix4.multiply(
                droneRig.rotorBaseMatrices[rotorIndex],
                spinMatrix,
                new Matrix4(),
              );
            }
          }

          // The camera transform is fixed at spawn/teleport, like the
          // CesiumGeoreference origin in the original Unreal pawn. The drone may
          // move every frame, but the camera's coordinate basis must not.
          const droneEnuFrame = Transforms.eastNorthUpToFixedFrame(
            dronePosition,
            Ellipsoid.WGS84,
            new Matrix4(),
          );
          const celestialDeltaSeconds = celestialSampleTimeRef.current
            ? clamp(
                JulianDate.secondsDifference(current.clock.currentTime, celestialSampleTimeRef.current),
                -CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
                CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
              )
            : 0;
          const celestialDirectionsEnu: Record<string, Cartesian3> = {};
          const celestialTargetsEcef: Record<string, Cartesian3> = {};
          if (celestialSampleTimeRef.current) {
            const fixedToEnu = Matrix4.inverseTransformation(droneEnuFrame, new Matrix4());
            for (const [bodyName, body] of Object.entries(celestialPositionsRef.current)) {
              const ecefKm = interpolateCelestialEcefKm(body.position_ecef_samples_km, celestialDeltaSeconds);
              if (!ecefKm) continue;
              const targetEcef = Cartesian3.multiplyByScalar(ecefKm, 1000, new Cartesian3());
              const observerToBody = Cartesian3.subtract(targetEcef, dronePosition, new Cartesian3());
              const distanceM = Cartesian3.magnitude(observerToBody);
              if (!Number.isFinite(distanceM) || distanceM <= 1) continue;
              const directionFixed = Cartesian3.divideByScalar(observerToBody, distanceM, new Cartesian3());
              const directionEnu = Matrix4.multiplyByPointAsVector(
                fixedToEnu,
                directionFixed,
                new Cartesian3(),
              );
              Cartesian3.normalize(directionEnu, directionEnu);
              celestialDirectionsEnu[bodyName] = directionEnu;
              celestialTargetsEcef[bodyName] = targetEcef;
            }
          }
          if (!cameraAnchorTransformRef.current || !cameraAnchorInverseRef.current) {
            const anchorTransform = Matrix4.clone(droneEnuFrame, new Matrix4());
            cameraAnchorTransformRef.current = anchorTransform;
            cameraAnchorInverseRef.current = Matrix4.inverseTransformation(
              anchorTransform,
              new Matrix4(),
            );
            // This call happens only at launch or an intentional teleport, never
            // during ordinary frame-by-frame movement.
            current.camera.lookAtTransform(anchorTransform);
          }
          const anchorInverse = cameraAnchorInverseRef.current;
          if (!anchorInverse) return;
          const dronePositionInAnchor = Matrix4.multiplyByPoint(
            anchorInverse,
            dronePosition,
            new Cartesian3(),
          );
          const droneEnuToAnchor = Matrix4.multiply(
            anchorInverse,
            droneEnuFrame,
            new Matrix4(),
          );

          let cameraOffsetEnu: Cartesian3;
          let directionEnu: Cartesian3;
          let upEnu: Cartesian3;

          const trackedBody = opticsModeRef.current
            ? celestialPositionsRef.current[opticsTargetRef.current]
            : undefined;
          if (trackedBody) {
            // Keep the camera just above the observer and continuously align it
            // with the current DE440 topocentric altitude/azimuth of the selected body.
            cameraOffsetEnu = new Cartesian3(0, 0, 2.5);
            directionEnu = celestialDirectionsEnu[opticsTargetRef.current]
              ? Cartesian3.clone(celestialDirectionsEnu[opticsTargetRef.current], new Cartesian3())
              : new Cartesian3(...trackedBody.direction_enu);
            Cartesian3.normalize(directionEnu, directionEnu);
            // Preserve camera roll continuously as the target crosses zenith.
            // Project the previous camera-up vector into the new view plane.
            const anchorToDroneEnu = Matrix4.inverseTransformation(droneEnuToAnchor, new Matrix4());
            const previousUpEnu = Matrix4.multiplyByPointAsVector(
              anchorToDroneEnu,
              current.camera.up,
              new Cartesian3(),
            );
            upEnu = Cartesian3.subtract(
              previousUpEnu,
              Cartesian3.multiplyByScalar(
                directionEnu,
                Cartesian3.dot(previousUpEnu, directionEnu),
                new Cartesian3(),
              ),
              new Cartesian3(),
            );
            if (Cartesian3.magnitudeSquared(upEnu) < 1e-10) {
              const fallbackUp = new Cartesian3(0, 0, 1);
              upEnu = Cartesian3.subtract(
                fallbackUp,
                Cartesian3.multiplyByScalar(
                  directionEnu,
                  Cartesian3.dot(fallbackUp, directionEnu),
                  new Cartesian3(),
                ),
                new Cartesian3(),
              );
              if (Cartesian3.magnitudeSquared(upEnu) < 1e-10) {
                upEnu = new Cartesian3(0, 1, 0);
              }
            }
            Cartesian3.normalize(upEnu, upEnu);
          } else if (cameraModeRef.current === 'ground') {
            const distance = groundCameraDistanceRef.current;
            cameraOffsetEnu = new Cartesian3(
              -Math.sin(state.heading) * distance,
              -Math.cos(state.heading) * distance,
              GROUND_CAMERA_HEIGHT_M,
            );

            const cameraPitch = clamp(
              CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG) + state.pitch,
              CesiumMath.toRadians(GROUND_CAMERA_MIN_PITCH_DEG),
              CesiumMath.toRadians(GROUND_CAMERA_MAX_PITCH_DEG),
            );
            const cosPitch = Math.cos(cameraPitch);
            const sinPitch = Math.sin(cameraPitch);
            directionEnu = new Cartesian3(
              Math.sin(state.heading) * cosPitch,
              Math.cos(state.heading) * cosPitch,
              sinPitch,
            );
            upEnu = new Cartesian3(
              -Math.sin(state.heading) * sinPitch,
              -Math.cos(state.heading) * sinPitch,
              cosPitch,
            );
          } else {
            cameraOffsetEnu = new Cartesian3(0, 0, overheadCameraHeightRef.current);
            directionEnu = new Cartesian3(0, 0, -1);
            upEnu = new Cartesian3(0, 1, 0);
          }
          // Convert the moving drone and its local camera axes into the fixed
          // launch frame. Only pose values change; camera.transform stays stable.
          const cameraOffsetInAnchor = Matrix4.multiplyByPointAsVector(
            droneEnuToAnchor,
            cameraOffsetEnu,
            new Cartesian3(),
          );
          Cartesian3.add(dronePositionInAnchor, cameraOffsetInAnchor, current.camera.position);
          Matrix4.multiplyByPointAsVector(droneEnuToAnchor, directionEnu, current.camera.direction);
          Cartesian3.normalize(current.camera.direction, current.camera.direction);
          Matrix4.multiplyByPointAsVector(droneEnuToAnchor, upEnu, current.camera.up);
          Cartesian3.normalize(current.camera.up, current.camera.up);
          Cartesian3.cross(current.camera.direction, current.camera.up, current.camera.right);
          Cartesian3.normalize(current.camera.right, current.camera.right);

          // Place the 50,000 km visual proxies from the camera's *current* world
          // position, after setting this frame's camera pose. The real ECEF target
          // is retained above, so all objects use the same time and observer frame.
          const celestialAnchorTransform = cameraAnchorTransformRef.current;
          const celestialCameraWorldPosition = celestialAnchorTransform
            ? Matrix4.multiplyByPoint(
                celestialAnchorTransform,
                current.camera.position,
                new Cartesian3(),
              )
            : Cartesian3.clone(current.camera.positionWC, new Cartesian3());
          for (const [bodyName, targetEcef] of Object.entries(celestialTargetsEcef)) {
            const cameraToBody = Cartesian3.subtract(
              targetEcef,
              celestialCameraWorldPosition,
              new Cartesian3(),
            );
            const cameraDistance = Cartesian3.magnitude(cameraToBody);
            if (!Number.isFinite(cameraDistance) || cameraDistance <= 1) continue;
            Cartesian3.divideByScalar(cameraToBody, cameraDistance, cameraToBody);
            const bodyPosition = Cartesian3.add(
              celestialCameraWorldPosition,
              Cartesian3.multiplyByScalar(
                cameraToBody,
                CELESTIAL_VISUAL_DISTANCE_M,
                new Cartesian3(),
              ),
              new Cartesian3(),
            );
            const renderPosition = celestialRenderPositionsRef.current[bodyName];
            if (renderPosition) Cartesian3.clone(bodyPosition, renderPosition);
            else celestialRenderPositionsRef.current[bodyName] = Cartesian3.clone(bodyPosition);

            // Update apparent angular size without rebuilding EllipsoidGeometry.
            const bodyData = celestialPositionsRef.current[bodyName];
            if (bodyData) {
              const angularRadius = Math.asin(clamp(bodyData.physical_radius_km * 1000 / cameraDistance, 0, 1));
              const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * CELESTIAL_VISUAL_DISTANCE_M);
              const radiiBuffer = celestialRenderRadiiRef.current[bodyName];
              if (radiiBuffer) {
                radiiBuffer.x = visualRadiusM;
                radiiBuffer.y = visualRadiusM;
                radiiBuffer.z = visualRadiusM;
              } else {
                celestialRenderRadiiRef.current[bodyName] = new Cartesian3(visualRadiusM, visualRadiusM, visualRadiusM);
              }
            }

            const bodyEntity = current.entities.getById(`celestial-${bodyName.toLowerCase()}`);
            if (bodyEntity) bodyEntity.show = true;
            if (bodyName === 'Saturn') {
              const ringPosition = celestialRenderPositionsRef.current.SaturnRings;
              if (ringPosition) Cartesian3.clone(bodyPosition, ringPosition);
              else celestialRenderPositionsRef.current.SaturnRings = Cartesian3.clone(bodyPosition);
              const rings = current.entities.getById('celestial-saturn-rings');
              if (rings) rings.show = true;
            }
          }

          telemetryTimer += dt;
          if (telemetryTimer >= 0.2) {
            telemetryTimer = 0;
            setDroneTelemetry({
              altitude: Math.round(droneAltitudeOffsetRef.current * 10) / 10,
              absoluteAltitude: Math.round(state.altitude * 10) / 10,
              speed: Math.round(Math.hypot(state.velocityEast, state.velocityNorth, state.velocityUp) * 3.6),
              verticalSpeed: Math.round(state.velocityUp * 10) / 10,
              heading: (Math.round(CesiumMath.toDegrees(state.heading)) + 360) % 360,
              latitude: state.latitude,
              longitude: state.longitude,
            });
            setSimulationTime(JulianDate.toDate(current.clock.currentTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC'));
          }
        }
      };
      // Run flight integration and camera updates immediately before Cesium renders.
      // This keeps the camera transform and terrain frame in sync, avoiding the
      // independent React/browser animation loop that caused visible map judder.
      onDronePreUpdate = stepDrone;
      viewer.scene.preUpdate.addEventListener(stepDrone);

      onClockTick = () => {
        if (!activeViewer()) return;
        clockUiTimer += 1;
        if (clockUiTimer % 6 === 0) {
          const current = activeViewer();
          if (current) setSimulationTime(JulianDate.toDate(current.clock.currentTime).toISOString().replace('T', ' ').replace('.000Z', ' UTC'));
        }
      };
      viewer.clock.onTick.addEventListener(onClockTick);

      // Imagery and terrain are independent services; a failure in one cannot hide the other.
      if (CESIUM_ION_TOKEN) {
        void (async () => {
          try {
            const provider = await IonImageryProvider.fromAssetId(WORLD_IMAGERY_ASSET_ID, { accessToken: CESIUM_ION_TOKEN });
            const current = activeViewer();
            if (!current) return;
            ionLayer = current.imageryLayers.addImageryProvider(provider);
            baseImageryLayersRef.current = [ionLayer];
            ionLayer.show = !cloudsVisibleRef.current;
            provider.errorEvent.addEventListener((providerError) => {
              const active = activeViewer();
              if (!active) return;
              console.error('[Cesium] Imagery tile request failed:', providerError);
              if (ionLayer) {
                active.imageryLayers.remove(ionLayer, true);
                ionLayer = null;
                baseImageryLayersRef.current = fallbackLayer ? [fallbackLayer] : [];
              }
              showFallbackImagery('Cesium ion imagery failed; using OpenStreetMap as a fallback.');
            });
            if (fallbackLayer) {
              current.imageryLayers.remove(fallbackLayer, true);
              fallbackLayer = null;
              baseImageryLayersRef.current = [ionLayer];
            }
            setImageryStatus('CESIUM ION IMAGERY');
          } catch (imageryError) {
            console.error('[Cesium] Imagery initialization failed:', imageryError);
            if (activeViewer()) showFallbackImagery(`Imagery fallback: ${errorMessage(imageryError)}`);
          }
        })();

        void (async () => {
          try {
            const resource = await IonResource.fromAssetId(WORLD_TERRAIN_ASSET_ID, { accessToken: CESIUM_ION_TOKEN });
            if (!activeViewer()) return;
            const provider = await CesiumTerrainProvider.fromUrl(resource, {
              requestVertexNormals: true,
              requestWaterMask: true,
              requestMetadata: true,
            });
            const current = activeViewer();
            if (!current) return;
            current.terrainProvider = provider;
            terrainProviderRef.current = provider;
            // Sample the launch point once to establish a fixed vertical reference.
            // Never update this reference from streaming terrain while in flight.
            void sampleGroundHeight(provider, initialState.longitude, initialState.latitude).then((groundHeight) => {
              const liveState = droneStateRef.current;
              if (!activeViewer() || !liveState || groundHeight === null) return;
              // Ignore a late startup sample if the user has already moved or teleported.
              if (Math.abs(liveState.longitude - initialState.longitude) > 1e-9 ||
                  Math.abs(liveState.latitude - initialState.latitude) > 1e-9) return;
              droneReferenceElevationRef.current = groundHeight;
              liveState.altitude = groundHeight + droneAltitudeOffsetRef.current;
              cameraAnchorTransformRef.current = null;
              cameraAnchorInverseRef.current = null;
            }).catch((sampleError) => {
              console.warn('[Drone] Initial terrain-only sample failed; keeping the provisional launch elevation.', sampleError);
            });
            provider.errorEvent.addEventListener((terrainError) => {
              console.error('[Cesium] Terrain tile request failed:', terrainError);
              if (activeViewer()) setTerrainStatus('TERRAIN TILE ERROR');
            });
            setTerrainStatus('CESIUM WORLD TERRAIN');
          } catch (terrainError) {
            console.error('[Cesium] Terrain initialization failed:', terrainError);
            if (activeViewer()) setTerrainStatus('ELLIPSOID FALLBACK');
          }
        })();
      } else {
        setTerrainStatus('ELLIPSOID · ION TOKEN MISSING');
        setMapNotice('Cesium ion token is missing. The drone will still fly over the WGS84 ellipsoid, without detailed terrain.');
      }

      setGlobeReady(true);
    } catch (viewerError) {
      console.error('[Cesium] Viewer initialization failed:', viewerError);
      setGlobeReady(false);
      setMapNotice(`The 3D globe could not start: ${errorMessage(viewerError)}`);
    }

    return () => {
      cancelled = true;
      if (onKeyDown) document.removeEventListener('keydown', onKeyDown, true);
      if (onKeyUp) document.removeEventListener('keyup', onKeyUp, true);
      if (onBlur) window.removeEventListener('blur', onBlur);
      if (onVisibilityChange) document.removeEventListener('visibilitychange', onVisibilityChange);
      if (onPointerDown) host.removeEventListener('pointerdown', onPointerDown);
      if (onPointerMove) window.removeEventListener('pointermove', onPointerMove);
      if (onPointerUp) window.removeEventListener('pointerup', onPointerUp);
      if (onWheel) host.removeEventListener('wheel', onWheel);
      if (viewer && onDronePreUpdate) viewer.scene.preUpdate.removeEventListener(onDronePreUpdate);
      lastDroneFrameTimestamp = null;
      clearFlightKeys();
      if (clickHandler && !clickHandler.isDestroyed()) clickHandler.destroy();
      if (viewer && onClockTick) viewer.clock.onTick.removeEventListener(onClockTick);
      if (viewer && onSceneRenderError) viewer.scene.renderError.removeEventListener(onSceneRenderError);
      if (satelliteCloudLayer && !viewer?.isDestroyed()) satelliteCloudLayer.show = false;
      if (viewer && !viewer.isDestroyed()) viewer.destroy();
      viewerRef.current = null;
      terrainProviderRef.current = null;
      droneEntityRef.current = null;
      droneModelRigRef.current = null;
      droneVisualPitchRef.current = 0;
      droneVisualRollRef.current = 0;
      droneStateRef.current = null;
      celestialRenderPositionsRef.current = {};
      celestialRenderRadiiRef.current = {};
      cameraAnchorTransformRef.current = null;
      cameraAnchorInverseRef.current = null;
      cloudSatelliteLayerRef.current = null;
      baseImageryLayersRef.current = [];
      setCloudImageryDateRef.current = null;
      cloudImageryDateRef.current = '';
    };
  }, []);

  useEffect(() => {
    setCloudImageryDateRef.current?.(date);
  }, [date]);

  useEffect(() => {
    if (!globeReady) return undefined;
    let active = true;
    let timerId = 0;

    const scheduleNext = (delayMs: number) => {
      if (active) timerId = window.setTimeout(() => { void refreshPositions(); }, delayMs);
    };

    const refreshPositions = async () => {
      if (!active) return;
      const currentViewer = viewerRef.current;
      const observer = droneStateRef.current;
      if (!currentViewer || currentViewer.isDestroyed() || !observer) {
        scheduleNext(500);
        return;
      }

      const requestStartedAt = performance.now();
      const ephemerisSampleTime = JulianDate.clone(currentViewer.clock.currentTime);
      const instant = JulianDate.toDate(ephemerisSampleTime);
      try {
        const sample = await calculateCelestialPositions({
          year: instant.getUTCFullYear(),
          month: instant.getUTCMonth() + 1,
          day: instant.getUTCDate(),
          hour: instant.getUTCHours(),
          minute: instant.getUTCMinutes(),
          second: instant.getUTCSeconds() + instant.getUTCMilliseconds() / 1000,
          latitude: observer.latitude,
          longitude: observer.longitude,
          elevation_m: observer.altitude,
        });
        if (!active || viewerRef.current !== currentViewer || currentViewer.isDestroyed()) return;

        celestialPositionsRef.current = sample.bodies;
        celestialSampleTimeRef.current = ephemerisSampleTime;
        if (opticsTargetRef.current !== 'Free (None)') setOpticsError('');
        celestialHorizonDipRef.current = sample.observer.horizon_dip_deg;
        const observerPosition = Cartesian3.fromDegrees(
          observer.longitude,
          observer.latitude,
          observer.altitude,
        );
        const enuToFixed = Transforms.eastNorthUpToFixedFrame(
          observerPosition,
          Ellipsoid.WGS84,
          new Matrix4(),
        );
        const cameraPosition = Cartesian3.clone(currentViewer.camera.positionWC, new Cartesian3());
        const worldPositions: Record<string, Cartesian3> = {};
        let maximumDistanceM = CELESTIAL_VISUAL_DISTANCE_M * 1.15;
        const sampleDeltaSeconds = clamp(
          JulianDate.secondsDifference(currentViewer.clock.currentTime, ephemerisSampleTime),
          -CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
          CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
        );

        for (const [name, body] of Object.entries(sample.bodies)) {
          const ecefKm = interpolateCelestialEcefKm(body.position_ecef_samples_km, sampleDeltaSeconds);
          if (!ecefKm) throw new Error(`DE440 ${name}: missing five-point ECEF interpolation data.`);
          const targetEcef = Cartesian3.multiplyByScalar(ecefKm, 1000, new Cartesian3());
          const cameraToBody = Cartesian3.subtract(targetEcef, cameraPosition, new Cartesian3());
          const cameraDistance = Cartesian3.magnitude(cameraToBody);
          if (!Number.isFinite(cameraDistance) || cameraDistance <= 1) {
            throw new Error(`DE440 ${name}: invalid ECEF distance.`);
          }
          Cartesian3.divideByScalar(cameraToBody, cameraDistance, cameraToBody);
          const position = Cartesian3.add(
            cameraPosition,
            Cartesian3.multiplyByScalar(cameraToBody, CELESTIAL_VISUAL_DISTANCE_M, new Cartesian3()),
            new Cartesian3(),
          );
          worldPositions[name] = position;

          const textureUrl = PLANET_TEXTURES[name];
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          const material = textureUrl
            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
          const visualRadiusM = Math.max(
            0.01,
            Math.tan(CesiumMath.toRadians(body.angular_diameter_deg / 2)) * CELESTIAL_VISUAL_DISTANCE_M,
          );
          // Seed stable buffers. Cesium reads these through isConstant=false
          // properties and updates the existing GPU primitive's model matrix.
          const positionBuffer = celestialRenderPositionsRef.current[name] ??
            (celestialRenderPositionsRef.current[name] = new Cartesian3());
          Cartesian3.clone(position, positionBuffer);
          const radiiBuffer = celestialRenderRadiiRef.current[name] ??
            (celestialRenderRadiiRef.current[name] = new Cartesian3());
          radiiBuffer.x = visualRadiusM;
          radiiBuffer.y = visualRadiusM;
          radiiBuffer.z = visualRadiusM;

          const entityId = `celestial-${name.toLowerCase()}`;
          let entity = currentViewer.entities.getById(entityId);
          if (!entity) {
            entity = currentViewer.entities.add({
              id: entityId,
              name: `DE440 ${name}`,
              position: makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name),
              show: true,
              ellipsoid: {
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
              },
              label: {
                text: name,
                font: 'bold 14px sans-serif',
                fillColor: Color.WHITE,
                outlineColor: Color.BLACK,
                outlineWidth: 4,
                style: LabelStyle.FILL_AND_OUTLINE,
                pixelOffset: new Cartesian2(0, -24),
                disableDepthTestDistance: Number.POSITIVE_INFINITY,
                showBackground: true,
                backgroundColor: new Color(0.02, 0.04, 0.08, 0.82),
                backgroundPadding: new Cartesian2(5, 3),
              },
            });
          } else {
            if (!(entity.position instanceof CallbackPositionProperty)) {
              entity.position = makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name);
            }
            if (entity.ellipsoid && !(entity.ellipsoid.radii instanceof CallbackProperty)) {
              entity.ellipsoid.radii = makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name);
            }
            entity.show = true;
          }

          // Restore a missing label once. Do not recreate its Property objects
          // on every ephemeris response.
          if (!entity.label) {
            const restoredLabel = new LabelGraphics();
            restoredLabel.text = new ConstantProperty(name);
            restoredLabel.show = new ConstantProperty(true);
            restoredLabel.font = new ConstantProperty('bold 14px sans-serif');
            restoredLabel.fillColor = new ConstantProperty(Color.WHITE);
            restoredLabel.outlineColor = new ConstantProperty(Color.BLACK);
            restoredLabel.outlineWidth = new ConstantProperty(4);
            restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
            restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -24));
            restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
            restoredLabel.showBackground = new ConstantProperty(true);
            restoredLabel.backgroundColor = new ConstantProperty(new Color(0.02, 0.04, 0.08, 0.82));
            restoredLabel.backgroundPadding = new ConstantProperty(new Cartesian2(5, 3));
            entity.label = restoredLabel;
          }
        }

        // Saturn's ring billboard has real metre dimensions and the projected
        // opening angle from the ephemeris-derived pole direction.
        const saturn = sample.bodies.Saturn;
        const saturnPosition = worldPositions.Saturn;
        if (saturn && saturnPosition && saturn.ring_outer_radius_km) {
          const poleAltitude = CesiumMath.toRadians(saturn.saturn_pole_altitude_deg ?? 0);
          const poleAzimuth = CesiumMath.toRadians(saturn.saturn_pole_azimuth_deg ?? 0);
          const enuVector = (alt: number, az: number) => new Cartesian3(
            Math.sin(az) * Math.cos(alt),
            Math.cos(az) * Math.cos(alt),
            Math.sin(alt),
          );
          const line = new Cartesian3(
            saturn.direction_enu[0],
            saturn.direction_enu[1],
            saturn.direction_enu[2],
          );
          const pole = enuVector(poleAltitude, poleAzimuth);
          const poleDot = Cartesian3.dot(line, pole);
          const projectedPole = Cartesian3.subtract(
            pole,
            Cartesian3.multiplyByScalar(line, poleDot, new Cartesian3()),
            new Cartesian3(),
          );
          const projectedPoleMagnitude = Cartesian3.magnitudeSquared(projectedPole);
          let majorEnu: Cartesian3;
          if (projectedPoleMagnitude > 1e-12) {
            Cartesian3.normalize(projectedPole, projectedPole);
            majorEnu = Cartesian3.cross(line, projectedPole, new Cartesian3());
          } else {
            // If we see Saturn almost pole-on, its projected rings are circular;
            // choose an arbitrary stable in-plane axis because the rotation is moot.
            const referenceAxis = Math.abs(line.z) < 0.9 ? Cartesian3.UNIT_Z : Cartesian3.UNIT_Y;
            const fallbackProjected = Cartesian3.subtract(
              referenceAxis,
              Cartesian3.multiplyByScalar(
                line,
                Cartesian3.dot(referenceAxis, line),
                new Cartesian3(),
              ),
              new Cartesian3(),
            );
            majorEnu = Cartesian3.cross(line, fallbackProjected, new Cartesian3());
          }
          Cartesian3.normalize(majorEnu, majorEnu);
          const majorFixed = Matrix4.multiplyByPointAsVector(
            enuToFixed,
            majorEnu,
            new Cartesian3(),
          );
          let ringRotation = CesiumMath.toRadians(saturn.ring_position_angle_deg ?? 0);
          const anchorInverse = cameraAnchorInverseRef.current;
          if (anchorInverse) {
            const majorAnchor = Matrix4.multiplyByPointAsVector(
              anchorInverse,
              majorFixed,
              new Cartesian3(),
            );
            ringRotation = Math.atan2(
              Cartesian3.dot(majorAnchor, currentViewer.camera.up),
              Cartesian3.dot(majorAnchor, currentViewer.camera.right),
            );
          }

          const ringWidthM = (saturn.ring_outer_radius_km * 2 / saturn.distance_km) * CELESTIAL_VISUAL_DISTANCE_M;
          const projectedRatio = clamp(saturn.ring_projected_ratio ?? 0, 0.001, 1);
          const ringHeightM = ringWidthM * projectedRatio;
          const ringId = 'celestial-saturn-rings';
          const ringPositionBuffer = celestialRenderPositionsRef.current.SaturnRings ??
            (celestialRenderPositionsRef.current.SaturnRings = new Cartesian3());
          Cartesian3.clone(saturnPosition, ringPositionBuffer);
          let ringEntity = currentViewer.entities.getById(ringId);
          if (!ringEntity) {
            ringEntity = currentViewer.entities.add({
              id: ringId,
              name: 'Saturn rings · DE440 orientation',
              position: makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, 'SaturnRings'),
              show: true,
              billboard: {
                image: SATURN_RINGS_TEXTURE,
                width: ringWidthM,
                height: ringHeightM,
                sizeInMeters: true,
                rotation: ringRotation,
              },
            });
          } else {
            if (!(ringEntity.position instanceof CallbackPositionProperty)) {
              ringEntity.position = makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, 'SaturnRings');
            }
            ringEntity.show = true;
            if (ringEntity.billboard) {
              ringEntity.billboard.width = new ConstantProperty(ringWidthM);
              ringEntity.billboard.height = new ConstantProperty(ringHeightM);
              ringEntity.billboard.rotation = new ConstantProperty(ringRotation);
            }
          }
        }

        const frustum = currentViewer.camera.frustum;
        if ('far' in frustum && typeof frustum.far === 'number') {
          // Keep the depth range finite; the sky bodies are visual proxies near the camera.
          frustum.far = Math.max(75_000_000, maximumDistanceM * 1.08);
        }

        const selectedTarget = opticsTargetRef.current;
        if (opticsOpenRef.current && selectedTarget !== 'Free (None)') {
          const uiNow = performance.now();
          if (uiNow - lastOpticsInfoUpdateRef.current >= 750) {
            setOpticsBodyInfo(sample.bodies[selectedTarget] ?? null);
            lastOpticsInfoUpdateRef.current = uiNow;
          }
        }
        currentViewer.scene.requestRender();
        const clockRate = Math.abs(currentViewer.clock.multiplier);
        // Maximum two DE440 requests per second; the frame loop interpolates local ECEF samples.
        const requestIntervalMs = clockRate > 0
          ? clamp(500_000 / clockRate, 500, 2000)
          : 2000;
        scheduleNext(Math.max(0, requestIntervalMs - (performance.now() - requestStartedAt)));
      } catch (requestError) {
        if (active) {
          console.warn('[DE440] Celestial position update failed:', requestError);
          // Keep the last valid ECEF sample visible during a transient request
          // failure. It is bounded to the interpolation window and replaced as
          // soon as the next successful DE440 sample arrives.
          if (opticsTargetRef.current !== 'Free (None)') {
            setOpticsError(`DE440 update failed: ${errorMessage(requestError)}`);
          }
          scheduleNext(2000);
        }
      }
    };

    void refreshPositions();
    return () => {
      active = false;
      if (timerId) window.clearTimeout(timerId);
    };
  }, [globeReady]);


  const runEclipseCalculation = async () => {
    const requestId = ++requestIdRef.current;
    setBusy(true);
    setError('');
    setMapNotice('');
    setResult(null);
    try {
      if (!date) throw new Error('Select an eclipse date.');
      if (![latitude, longitude, elevation, hour, minute].every((v) => v.trim() !== '' && Number.isFinite(Number(v)))) {
        throw new Error('Enter valid coordinates, elevation and UTC time.');
      }
      const lat = Number(latitude);
      const lon = Number(longitude);
      const elevationM = Number(elevation);
      const utcHour = Number(hour);
      const utcMinute = Number(minute);
      if (lat < -90 || lat > 90) throw new Error('Latitude must be between −90° and +90°.');
      if (lon < -180 || lon > 180) throw new Error('Longitude must be between −180° and +180°.');
      if (elevationM < -500 || elevationM > 100_000) throw new Error('Elevation is outside the accepted range.');
      if (!Number.isInteger(utcHour) || utcHour < 0 || utcHour > 23) throw new Error('UTC hour must be an integer from 0 to 23.');
      if (!Number.isInteger(utcMinute) || utcMinute < 0 || utcMinute > 59) throw new Error('Minute must be an integer from 0 to 59.');

      const viewer = viewerRef.current;
      if (viewer && !viewer.isDestroyed()) {
        const dateObject = new Date(Date.UTC(Number(date.slice(0, 4)), Number(date.slice(5, 7)) - 1, Number(date.slice(8, 10)), utcHour, utcMinute, 0));
        viewer.clock.currentTime = JulianDate.fromDate(dateObject);
        viewer.clock.shouldAnimate = false;
        clockPlayingRef.current = false;
        setPlaying(false);
        setSimulationTime(dateObject.toISOString().replace('T', ' ').replace('.000Z', ' UTC'));
      }

      // The selected observation point becomes the drone's new ground launch point.
      const state = droneStateRef.current;
      if (state) {
        // Choosing a new observation location is a deliberate camera-anchor reset.
        cameraAnchorTransformRef.current = null;
        cameraAnchorInverseRef.current = null;
        state.longitude = lon;
        state.latitude = lat;
        state.velocityEast = 0;
        state.velocityNorth = 0;
        state.velocityUp = 0;
        // The form's elevation_m is the observer elevation sent to the Python
        // engine (mean-sea-level datum). Drone navigation uses Cesium's WGS84
        // ellipsoid terrain height, so do not mix these vertical datums.
        droneAltitudeOffsetRef.current = DRONE_START_REFERENCE_OFFSET_M;
        state.altitude = droneReferenceElevationRef.current + DRONE_START_REFERENCE_OFFSET_M;
        const terrainProvider = terrainProviderRef.current;
        if (terrainProvider) {
          void sampleGroundHeight(terrainProvider, lon, lat).then((groundHeight) => {
            const liveState = droneStateRef.current;
            if (!liveState || groundHeight === null) return;
            if (Math.abs(liveState.longitude - lon) > 1e-9 || Math.abs(liveState.latitude - lat) > 1e-9) return;
            droneReferenceElevationRef.current = groundHeight;
            liveState.altitude = groundHeight + droneAltitudeOffsetRef.current;
            cameraAnchorTransformRef.current = null;
            cameraAnchorInverseRef.current = null;
          }).catch((sampleError) => console.debug('[Drone] Selected-point terrain sample failed:', sampleError));
        } else {
          // Provisional only until Cesium World Terrain becomes available.
          droneReferenceElevationRef.current = elevationM;
          state.altitude = elevationM + DRONE_START_REFERENCE_OFFSET_M;
        }
      }

      const payload = {
        date,
        latitude: lat,
        longitude: lon,
        elevation_m: elevationM,
        hour: utcHour,
        minute: utcMinute,
        second: 0,
        language,
      };
      const localResult = await calculateLocal(payload);
      if (requestId !== requestIdRef.current) return;
      setResult(localResult);

      if (viewer && !viewer.isDestroyed()) {
        viewer.entities.removeById('eclipse-observer');
        viewer.entities.add({
          id: 'eclipse-observer',
          position: Cartesian3.fromDegrees(lon, lat, elevationM),
          point: { pixelSize: 10, color: Color.CYAN, outlineColor: Color.WHITE, outlineWidth: 2, disableDepthTestDistance: Number.POSITIVE_INFINITY },
          label: { text: 'OBSERVATION POINT', font: '11px monospace', fillColor: Color.WHITE, outlineColor: Color.BLACK, outlineWidth: 2, style: LabelStyle.FILL_AND_OUTLINE, pixelOffset: new Cartesian2(0, -20), disableDepthTestDistance: Number.POSITIVE_INFINITY },
        });
      }

      try {
        const path = await calculatePath({ date, hour: utcHour, minute: utcMinute, second: 0 });
        if (requestId !== requestIdRef.current) return;
        if (viewer && !viewer.isDestroyed()) {
          viewer.dataSources.removeAll(true);
          if (path.features.length > 0) {
            const source = await GeoJsonDataSource.load(path as unknown as object, {
              stroke: Color.ORANGE,
              strokeWidth: 4,
              clampToGround: true,
            });
            if (requestId === requestIdRef.current && !viewer.isDestroyed()) await viewer.dataSources.add(source);
          } else {
            setMapNotice('The local eclipse calculation succeeded, but the path endpoint returned no line features.');
          }
        }
      } catch (pathError) {
        if (requestId === requestIdRef.current) setMapNotice(`Local circumstances are ready; the global eclipse path could not be loaded: ${errorMessage(pathError)}`);
      }
    } catch (calculationError) {
      if (requestId === requestIdRef.current) setError(errorMessage(calculationError));
    } finally {
      if (requestId === requestIdRef.current) setBusy(false);
    }
  };

  const handleCatalogView = useCallback((event: EclipseCatalogEvent) => {
    const eventDate = new Date(0);
    eventDate.setUTCFullYear(event.year, event.month - 1, event.day);
    eventDate.setUTCHours(event.hour_utc, event.minute_utc, event.second_utc, 0);

    const viewer = viewerRef.current;
    if (viewer && !viewer.isDestroyed()) {
      viewer.clock.currentTime = JulianDate.fromDate(eventDate);
      viewer.clock.shouldAnimate = false;
      clockPlayingRef.current = false;
      setPlaying(false);
    }

    // Keep the existing calculator date input usable for Common Era dates.
    // Ancient/future astronomical years remain selectable in the catalogue,
    // while no drone coordinates or movement state are changed by VIEW.
    if (event.year >= 1 && event.year <= 9999) {
      setDate(`${String(event.year).padStart(4, '0')}-${String(event.month).padStart(2, '0')}-${String(event.day).padStart(2, '0')}`);
    }
    setHour(String(event.hour_utc));
    setMinute(String(event.minute_utc));
    const timeLabel = `${event.date_label} · ${event.utc_label}`;
    setSimulationTime(timeLabel);
    setMapNotice(`Simulation time set to ${event.name} · ${timeLabel}. Drone position and flight controls were left unchanged.`);
  }, []);

  const handleCityTeleport = useCallback((event: EclipseCatalogEvent, city: EclipseCityRow) => {
    const lat = Number(city.latitude);
    const lon = wrapLongitude(Number(city.longitude));
    if (!Number.isFinite(lat) || lat < -90 || lat > 90 || !Number.isFinite(lon)) {
      setMapNotice(`Cannot teleport to ${city.city}: the stored coordinates are invalid.`);
      return;
    }

    const currentViewer = viewerRef.current;
    const state = droneStateRef.current;
    if (!currentViewer || currentViewer.isDestroyed() || !state) {
      setMapNotice('The 3D simulator is not ready yet. Wait for the drone and globe to finish loading.');
      return;
    }

    // The city solver returns the local maximum as decimal UTC hours.
    const rawMaxUtcHour = Number.isFinite(city.max_utc_hour)
      ? city.max_utc_hour
      : event.hour_decimal_utc;
    const secondsOfDay = Math.round((((rawMaxUtcHour % 24) + 24) % 24) * 3600) % 86_400;
    const utcHour = Math.floor(secondsOfDay / 3600);
    const utcMinute = Math.floor((secondsOfDay % 3600) / 60);
    const utcSecond = secondsOfDay % 60;
    const eventDate = new Date(0);
    eventDate.setUTCFullYear(event.year, event.month - 1, event.day);
    eventDate.setUTCHours(utcHour, utcMinute, utcSecond, 0);

    currentViewer.clock.currentTime = JulianDate.fromDate(eventDate);
    currentViewer.clock.shouldAnimate = false;
    clockPlayingRef.current = false;
    setPlaying(false);
    if (event.year >= 1 && event.year <= 9999) {
      setDate(`${String(event.year).padStart(4, '0')}-${String(event.month).padStart(2, '0')}-${String(event.day).padStart(2, '0')}`);
    }
    setHour(String(utcHour));
    setMinute(String(utcMinute));

    const utcLabel = `${String(utcHour).padStart(2, '0')}:${String(utcMinute).padStart(2, '0')}:${String(utcSecond).padStart(2, '0')}`;
    const timeLabel = `${event.date_label} · ${utcLabel} UTC`;
    setSimulationTime(timeLabel);

    const groundFallback = Number.isFinite(city.altitude_m) ? city.altitude_m : 0;
    const retainedReferenceOffset = clamp(
      droneAltitudeOffsetRef.current,
      DRONE_MIN_REFERENCE_OFFSET_M,
      DRONE_MAX_REFERENCE_OFFSET_M,
    );
    const ticket = ++cityTeleportRequestIdRef.current;

    // Re-anchor the local camera frame at the selected city and stop all drift.
    cameraAnchorTransformRef.current = null;
    cameraAnchorInverseRef.current = null;
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;
    state.longitude = lon;
    state.latitude = lat;
    state.velocityEast = 0;
    state.velocityNorth = 0;
    state.velocityUp = 0;
    droneReferenceElevationRef.current = groundFallback;
    droneAltitudeOffsetRef.current = retainedReferenceOffset;
    state.altitude = groundFallback + retainedReferenceOffset;

    // Switch to the chase camera and aim it at the Sun at this city's local maximum.
    cameraModeRef.current = 'ground';
    setCameraMode('ground');
    if (event.kind === 'solar') {
      const sun = solarHorizontalPosition(eventDate, lat, lon);
      state.heading = sun.azimuth;
      state.pitch = clamp(
        sun.elevation - CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG),
        DRONE_LOOK_PITCH_MIN_RAD,
        DRONE_LOOK_PITCH_MAX_RAD,
      );
    }

    const shownElevation = groundFallback.toFixed(1);
    setLatitude(lat.toFixed(5));
    setLongitude(lon.toFixed(5));
    setElevation(shownElevation);
    setResult(null);
    setLocalCircumstancesResult(null);
    setLocalCircumstancesOpen(false);
    setDroneTelemetry((current) => ({
      ...current,
      altitude: retainedReferenceOffset,
      absoluteAltitude: groundFallback + retainedReferenceOffset,
      speed: 0,
      verticalSpeed: 0,
      heading: (Math.round(CesiumMath.toDegrees(state.heading)) + 360) % 360,
      latitude: lat,
      longitude: lon,
    }));

    // Close the catalogue so the user immediately sees the 3D observation view.
    setEclipsePanelOpen(false);
    setEclipseCalculatorOpen(false);
    setMainMenuOpen(false);
    setMapNotice(`Teleported to ${city.city}, ${city.country}. Simulation set to local maximum at ${utcLabel} UTC; camera aimed at the Sun.`);

    currentViewer.entities.removeById('eclipse-observer');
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
        setElevation(groundFallback.toFixed(1));
        setDroneTelemetry((current) => ({
          ...current,
          absoluteAltitude: groundHeight + droneAltitudeOffsetRef.current,
        }));
        setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC · terrain ${groundHeight.toFixed(1)} m WGS84. Camera is aimed at the Sun.`);
        currentViewer.scene.requestRender();
      }).catch((sampleError) => {
        console.warn('[Drone] City teleport terrain refinement failed; using the city dataset elevation.', sampleError);
        if (ticket === cityTeleportRequestIdRef.current) {
          setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC. Terrain refinement unavailable; using the city elevation.`);
        }
      });
    } else {
      setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC. Detailed terrain is unavailable; using the city elevation.`);
    }
    currentViewer.scene.requestRender();
  }, []);

  const handleApplyLocationPlacement = useCallback((location: { latitude: number; longitude: number; elevation_m: number }) => {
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

  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';
  const headingCardinal = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][Math.round(droneTelemetry.heading / 45) % 8];

  return (
    <main className="simulator-shell">
      <div className="globe-stage" ref={globeHost} />
      <div className="scene-vignette" />

      <div className="top-controls-row">
        <button
          type="button"
          className={`main-menu-toggle ${mainMenuOpen ? 'active' : ''}`}
          onClick={() => setMainMenuOpen((value) => !value)}
          aria-expanded={mainMenuOpen}
          aria-controls="simulator-main-menu"
        >
          {mainMenuOpen ? 'CLOSE MENU' : 'MENU'}
        </button>
        <nav className="toolbar" aria-label="Simulator controls">
          <button type="button" className={`tool-button ${cameraMode === 'ground' ? 'selected' : ''}`} onClick={toggleCameraMode} title={cameraMode === 'ground' ? 'Switch to 90° top-down view' : 'Switch to ground-level view'}>
            <span className="tool-icon"><Icon name="view"/></span>
            <span className="tool-caption">{cameraMode === 'ground' ? 'GROUND VIEW' : 'TOP VIEW'}</span>
          </button>
          <button type="button" className={`tool-button ${localCircumstancesOpen ? 'selected' : ''}`} onClick={toggleLocalCircumstances} title="Show local solar-eclipse circumstances for the drone position and current simulation time">
            <span className="tool-icon"><Icon name="eclipse"/></span>
            <span className="tool-caption">LOCAL DATA</span>
          </button>
          <button type="button" className={`tool-button ${cloudsVisible ? 'selected' : ''}`} onClick={toggleClouds} title={cloudsVisible ? 'Return to Cesium ion imagery' : 'Show observed cloud cover in NASA VIIRS satellite imagery'}>
            <span className="tool-icon"><Icon name="cloud"/></span>
            <span className="tool-caption">CLOUDS {cloudsVisible ? 'SATELLITE' : 'OFF'}</span>
          </button>
          <button type="button" className={`tool-button play-button ${playing ? 'playing' : ''}`} onClick={togglePlay} title={playing ? 'Pause simulation time' : 'Play simulation time'}>
            <span className="tool-icon"><Icon name={playing ? 'pause' : 'play'}/></span>
            <span className="tool-caption">{playing ? 'PAUSE' : 'PLAY'}</span>
          </button>
        </nav>
      </div>
      {mainMenuOpen && (
        <aside className="main-menu-panel" id="simulator-main-menu" aria-label="Main simulator menu">
          <div className="main-menu-heading"><span>SIMULATOR MENU</span><button type="button" onClick={() => setMainMenuOpen(false)} aria-label="Close main menu">×</button></div>
          <nav className="main-menu-list">
            {MAIN_MENU_ENTRIES.map((entry) => (
              <button
                key={entry.id}
                type="button"
                className={`main-menu-entry ${activeMainMenuEntry === entry.id ? 'active' : ''}`}
                onClick={() => selectMainMenuEntry(entry)}
              >
                <span className="main-menu-entry-icon" aria-hidden="true">{entry.icon}</span>
                <span>{entry.label}</span>
                <span className="main-menu-entry-chevron">›</span>
              </button>
            ))}
          </nav>
          <div className="main-menu-foot">ECLIPSE SIMULATOR · WEB EDITION</div>
        </aside>
      )}

      {locationPlacementOpen && (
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

      <div className="brand-lockup">
        <div className="brand-symbol">◉</div>
        <div><strong>ECLIPSE SIMULATOR</strong><span>EARTH FLIGHT · ORIGINAL PYTHON ENGINE</span></div>
      </div>

      {!eclipsePanelOpen && <aside className="flight-hud">
        <div className="hud-head"><span className="status-dot"/> DRONE LINK <strong>{globeReady ? 'ONLINE' : 'STARTING'}</strong></div>
        <div className="hud-clock"><span>UTC SIMULATION</span><strong>{simulationTime}</strong></div>
        <div className="hud-speed"><strong>{droneTelemetry.speed}</strong><span>KM/H</span></div>
        <div className="hud-divider"/>
        <div className="hud-grid">
          <div><span>ALT · REF POINT</span><strong>{droneTelemetry.altitude.toFixed(1)} m</strong></div>
          <div><span>ABS ALT · WGS84</span><strong>{droneTelemetry.absoluteAltitude.toFixed(1)} m</strong></div>
          <div><span>LATITUDE</span><strong>{formatCoordinate(droneTelemetry.latitude, true)}</strong></div>
          <div><span>LONGITUDE</span><strong>{formatCoordinate(droneTelemetry.longitude)}</strong></div>
          <div><span>HEADING</span><strong>{String(droneTelemetry.heading).padStart(3, '0')}° {headingCardinal}</strong></div>
          <div><span>VERTICAL SPEED</span><strong>{droneTelemetry.verticalSpeed > 0.05 ? `+${droneTelemetry.verticalSpeed.toFixed(1)} m/s` : droneTelemetry.verticalSpeed < -0.05 ? `${droneTelemetry.verticalSpeed.toFixed(1)} m/s` : '0.0 m/s'}</strong></div>
          <div><span>CAMERA</span><strong>{cameraMode === 'ground' ? 'SURFACE' : 'NADIR · 90°'}</strong></div>
        </div>
        {result && (
          <div className="hud-eclipse-status">
            <span>LOCAL ECLIPSE</span>
            <strong>{result.eclipse_visible ? `${resultTitle} · ${result.obscuration_percent.toFixed(2)}%` : 'NO ECLIPSE AT POSITION'}</strong>
          </div>
        )}
      </aside>}

      <div className="compass-widget" aria-label={`Heading ${droneTelemetry.heading} degrees`}>
        <div className="compass-ring"><span className="north">N</span><span className="east">E</span><span className="south">S</span><span className="west">W</span><div className="compass-needle" style={{ transform: `translate(-50%, -50%) rotate(${droneTelemetry.heading}deg)` }}><i/></div><b/></div>
        <small>{String(droneTelemetry.heading).padStart(3, '0')}°</small>
      </div>

      <div className="zoom-controls" aria-label="Camera zoom">
        <button type="button" onClick={() => zoomBy(-1)} title={cameraMode === 'overhead' ? 'Zoom in on the terrain' : 'Zoom in'}><Icon name="plus"/></button>
        <button type="button" onClick={() => zoomBy(1)} title={cameraMode === 'overhead' ? 'Zoom out to a wider Earth view' : 'Zoom out'}><Icon name="minus"/></button>
      </div>

      <div className="bottom-hints">
        {cameraMode === 'overhead' ? (
          <>
            <span>CLICK TERRAIN · TELEPORT DRONE</span>
            <span>SCROLL OR ± · ZOOM</span>
            <span>TOP-DOWN · NADIR</span>
          </>
        ) : (
          <>
            <span><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> MOVE</span>
            <span><kbd>Q</kbd> DESCEND</span>
            <span><kbd>E</kbd> CLIMB</span>
            <span><kbd>SHIFT</kbd> BOOST</span>
            <span>DRAG MOUSE · LOOK</span>
            <span>SCROLL · ZOOM</span>
          </>
        )}
      </div>

      <div className="scene-status"><span>{imageryStatus}</span><i/> <span>{terrainStatus}</span>{cloudsVisible && <><i/><span>NASA VIIRS TRUE-COLOUR · DAILY</span></>}</div>

      {mapNotice && <div className="scene-notice" role="status">{mapNotice}</div>}

      {opticsOpen && (
        <aside className="optics-panel" role="dialog" aria-label="Optics and telescope">
          <header className="optics-header">
            <div>
              <span className="optics-kicker">OBSERVATION SYSTEM</span>
              <h2>OPTICS & TELESCOPE</h2>
              <p>Optical zoom · Field of view · Target selection</p>
            </div>
            <button type="button" className="optics-close" onClick={closeOptics} aria-label="Close optics">×</button>
          </header>
          <div className="optics-content">
            <section className="optics-card">
              <div className="optics-section-title"><span>01</span> TRACKING TARGET</div>
              <label className="optics-label" htmlFor="optics-target">CELESTIAL BODY</label>
              <select id="optics-target" value={opticsTarget} onChange={(e) => setOpticsTargetState(e.target.value)}>
                <option value="Free (None)">Free (None)</option>
                <option value="Sun">Sun</option>
                <option value="Moon">Moon</option>
                <option value="Mercury">Mercury</option>
                <option value="Venus">Venus</option>
                <option value="Mars">Mars</option>
                <option value="Jupiter">Jupiter</option>
                <option value="Saturn">Saturn</option>
                <option value="Uranus">Uranus</option>
                <option value="Neptune">Neptune</option>
              </select>
              <p className="optics-hint">Sun, Moon and planets are positioned from the DE440 apparent ephemeris. Spheres use their physical radii and observer-relative distances.</p>
              {opticsBodyInfo && opticsBodyInfo.name === opticsTarget && (
                <p className="optics-hint">
                  {opticsBodyInfo.above_horizon ? 'ABOVE HORIZON' : 'BELOW HORIZON'} · DISTANCE {opticsBodyInfo.distance_km >= 1e9
                    ? `${(opticsBodyInfo.distance_km / 1e9).toFixed(3)} billion km`
                    : opticsBodyInfo.distance_km >= 1e6
                      ? `${(opticsBodyInfo.distance_km / 1e6).toFixed(3)} million km`
                      : `${Math.round(opticsBodyInfo.distance_km).toLocaleString()} km`}
                  {opticsBodyInfo.position_reference === 'planetary_system_barycenter' ? ' · DE440 SYSTEM BARYCENTRE' : ' · BODY CENTRE'}
                  · DIAMETER {opticsBodyInfo.angular_diameter_arcsec >= 3600
                    ? `${opticsBodyInfo.angular_diameter_deg.toFixed(4)}°`
                    : `${opticsBodyInfo.angular_diameter_arcsec.toFixed(3)} arcsec`}
                </p>
              )}
            </section>
            <section className="optics-card">
              <div className="optics-section-title"><span>02</span> OPTICAL ZOOM · FOV</div>
              <div className="optics-fov-heading"><span>CAMERA FIELD OF VIEW</span><strong>{opticsFov.toFixed(5)}°</strong></div>
              <input className="optics-fov-slider" aria-label="Optical field of view" type="range" min="0.00001" max="135" step="0.00001" value={opticsFov} onChange={(e) => setOpticsFovValue(Number(e.target.value))}/>
              <div className="optics-fov-entry"><label htmlFor="optics-fov-number">FOV (DEGREES)</label><input id="optics-fov-number" type="number" min="0.00001" max="135" step="0.00001" value={opticsFov} onChange={(e) => setOpticsFovValue(Number(e.target.value))}/></div>
              <div className="optics-zoom-buttons">
                <button type="button" onClick={() => setOpticsZoom(-1)}><span>＋</span> ZOOM IN</button>
                <button type="button" onClick={() => setOpticsZoom(1)}><span>－</span> ZOOM OUT</button>
              </div>
              <div className="optics-fit-label">AUTO FIT SELECTED TARGET</div>
              <div className="optics-fit-buttons">
                <button type="button" className={opticsAspectMode === 'width' ? 'active' : ''} onClick={() => fitSelectedBody('width')}>FIT WIDTH</button>
                <button type="button" className={opticsAspectMode === 'height' ? 'active' : ''} onClick={() => fitSelectedBody('height')}>FIT HEIGHT</button>
              </div>
              <button type="button" className="optics-reset" onClick={resetOptics}>RESET TO DEFAULT · 90°</button>
            </section>
            {opticsMessage && <div className="optics-message" role="status">{opticsMessage}</div>}
            {opticsError && <div className="optics-error" role="alert">{opticsError}</div>}
          </div>
          <footer className="optics-footer"><span>SKYFIELD · DE440 · TRUE DISTANCE / RADIUS</span><button type="button" onClick={closeOptics}>CLOSE</button></footer>
        </aside>
      )}

      {timeControlOpen && (
        <aside className="time-control-panel" role="dialog" aria-label="Time control">
          <header className="time-control-header">
            <div>
              <span className="time-control-kicker">ASTRONOMICAL SIMULATION</span>
              <h2>TIME CONTROL</h2>
              <p>Calendar · UTC / Solar time · Playback speed</p>
            </div>
            <button type="button" className="time-control-close" onClick={() => setTimeControlOpen(false)} aria-label="Close time control">×</button>
          </header>
          <div className="time-control-content">
            <section className="time-control-card">
              <div className="time-control-section-title"><span>01</span> ASTRONOMICAL CALENDAR</div>
              <div className="time-calendar-heading">
                <button type="button" onClick={() => moveCalendarMonth(-1)} aria-label="Previous month">‹</button>
                <strong>{new Intl.DateTimeFormat('en', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(Date.UTC(calendarYear, calendarMonth, 1)))}</strong>
                <button type="button" onClick={() => moveCalendarMonth(1)} aria-label="Next month">›</button>
              </div>
              <div className="time-calendar-grid">
                {['MO','TU','WE','TH','FR','SA','SU'].map((day) => <span className="time-calendar-weekday" key={day}>{day}</span>)}
                {Array.from({length: new Date(Date.UTC(calendarYear, calendarMonth, 1)).getUTCDay() === 0 ? 6 : new Date(Date.UTC(calendarYear, calendarMonth, 1)).getUTCDay() - 1}, (_,i) => <span className="time-calendar-empty" key={`blank-${i}`}/>)}
                {Array.from({length: new Date(Date.UTC(calendarYear, calendarMonth + 1, 0)).getUTCDate()}, (_,i) => {
                  const day = i + 1;
                  const selected = Number(dayInput) === day && Number(monthInput) === calendarMonth + 1 && Number(yearInput) === calendarYear;
                  return <button type="button" key={day} className={selected ? 'selected' : ''} onClick={() => selectCalendarDay(day)}>{day}</button>;
                })}
              </div>
              <div className="time-date-inputs">
                <label>DAY<input value={dayInput} onChange={(e) => setDayInput(e.target.value)} inputMode="numeric"/></label>
                <label>MONTH<input value={monthInput} onChange={(e) => setMonthInput(e.target.value)} inputMode="numeric"/></label>
                <label>YEAR<input value={yearInput} onChange={(e) => setYearInput(e.target.value)} inputMode="numeric"/></label>
              </div>
            </section>
            <section className="time-control-card">
              <div className="time-control-section-title"><span>02</span> DUAL TIME · UTC & SOLAR</div>
              <div className="time-control-time-grid">
                <div className="time-control-time-column">
                  <div className="time-control-field-title">TIME (UTC)</div>
                  <div className="time-control-clock-inputs">
                    <input aria-label="UTC hour" inputMode="numeric" value={timeUtcHour} onChange={(e) => setTimeUtcHour(e.target.value)}/>
                    <b>:</b><input aria-label="UTC minute" inputMode="numeric" value={timeUtcMinute} onChange={(e) => setTimeUtcMinute(e.target.value)}/>
                    <b>:</b><input aria-label="UTC second" inputMode="numeric" value={timeUtcSecond} onChange={(e) => setTimeUtcSecond(e.target.value)}/>
                  </div>
                  <button type="button" className="time-control-apply-utc" onClick={() => changeTimeOfDay('utc')}>APPLY UTC TIME</button>
                </div>
                <div className="time-control-time-column">
                  <div className="time-control-field-title">TIME (SOLAR)</div>
                  <div className="time-control-clock-inputs">
                    <input aria-label="Solar hour" inputMode="numeric" value={timeLocalHour} onChange={(e) => setTimeLocalHour(e.target.value)}/>
                    <b>:</b><input aria-label="Solar minute" inputMode="numeric" value={timeLocalMinute} onChange={(e) => setTimeLocalMinute(e.target.value)}/>
                    <b>:</b><input aria-label="Solar second" inputMode="numeric" value={timeLocalSecond} onChange={(e) => setTimeLocalSecond(e.target.value)}/>
                  </div>
                  <button type="button" className="time-control-apply-local" onClick={() => changeTimeOfDay('solar')}>APPLY SOLAR TIME</button>
                </div>
              </div>
              <div className="time-control-offset">{timeOffsetLabel} · LONGITUDE {droneTelemetry.longitude.toFixed(4)}°</div>
              <p className="time-control-note">Solar time is mean solar time derived from observer longitude (15° = 1 hour); it is not civil time or daylight-saving time.</p>
              <button type="button" className="time-control-apply-date" onClick={applyDateTime}>APPLY DATE AND TIME</button>
            </section>
            <section className="time-control-card">
              <div className="time-control-section-title"><span>03</span> TIME SPEED & PLAYBACK</div>
              <div className="time-speed-control-row">
                <button type="button" onClick={() => changeSpeedFactor(0.5)}>÷ 2</button>
                <label><span>TIME MULTIPLIER</span><input value={timeSpeedInput} inputMode="decimal" onChange={(e) => setTimeSpeedInput(e.target.value)} onBlur={() => {
                  const v = Number(timeSpeedInput);
                  if (!Number.isFinite(v) || v <= 0) setTimeSpeedInput('1');
                }}/></label>
                <button type="button" onClick={() => changeSpeedFactor(2)}>× 2</button>
              </div>
              <div className="time-control-playback">
                <button type="button" className={timeDirection === 'reverse' ? 'active reverse' : ''} onClick={() => setClockSpeed('reverse')}>‹‹ REV</button>
                <button type="button" className={timeDirection === 'pause' ? 'active pause' : ''} onClick={() => setClockSpeed('pause')}>Ⅱ PAUSE</button>
                <button type="button" className={timeDirection === 'forward' ? 'active forward' : ''} onClick={() => setClockSpeed('forward')}>PLAY ››</button>
              </div>
              <div className="time-control-current"><span>CURRENT SIMULATION TIME</span><strong>{simulationTime}</strong></div>
            </section>
            {timeError && <div className="time-control-error" role="alert">{timeError}</div>}
          </div>
          <footer className="time-control-footer"><span>CESIUM CLOCK · UTC EPOCH · MEAN SOLAR OFFSET</span><button type="button" onClick={() => setTimeControlOpen(false)}>CLOSE</button></footer>
        </aside>
      )}

      {localCircumstancesOpen && (
        <section className="local-circumstances-panel" role="dialog" aria-label="Local solar eclipse circumstances">
          <header className="local-circumstances-header">
            <div>
              <span className="local-circumstances-kicker">LOCAL OBSERVATION · XAVIER JUBIER STYLE</span>
              <h2>LOCAL SOLAR ECLIPSE CIRCUMSTANCES</h2>
              {localObserverSnapshot && <p>{localObserverSnapshot.latitude.toFixed(4)}° · {localObserverSnapshot.longitude.toFixed(4)}° · {localObserverSnapshot.dateTimeUtc.replace('T', ' ').replace('Z', ' UTC')}</p>}
            </div>
            <div className="local-circumstances-header-actions">
              <button type="button" onClick={() => void refreshLocalCircumstances()} disabled={localCircumstancesLoading}>↻ REFRESH</button>
              <button type="button" className="local-circumstances-close" onClick={() => setLocalCircumstancesOpen(false)} aria-label="Close local circumstances">×</button>
            </div>
          </header>
          <div className="local-circumstances-content">
            {localCircumstancesLoading && <div className="local-circumstances-state"><span className="spinner"/> CALCULATING LOCAL CONTACTS WITH THE ORIGINAL PYTHON ENGINE…</div>}
            {localCircumstancesError && <div className="local-circumstances-error" role="alert">{localCircumstancesError}</div>}
            {!localCircumstancesLoading && localCircumstancesResult && (() => {
              const result = localCircumstancesResult;
              const rows = parseLocalCircumstanceRows(result.report);
              const duration = readReportMetric(result.report, ['Duration', 'Durata']);
              const limbDuration = readReportMetric(result.report, ['Lunar Limb Duration', 'Durata corectata']);
              const ratio = readReportMetric(result.report, ['Ratio', 'Raport']);
              const velocity = readReportMetric(result.report, ['Umb. Vel', 'Vit. Umbra']);
              const width = readReportMetric(result.report, ['Width', 'Latime']);
              const depth = readReportMetric(result.report, ['Umb. Depth', 'Adancime Umbra']);
              const constellation = readReportMetric(result.report, ['Constellation', 'Constelatie']);
              const skyObjects = readReportMetric(result.report, ['Sky Objects', 'Planete Vizibile']);
              return <>
                <div className="local-circumstances-overview">
                  <div className="local-circumstances-facts">
                    <div className="local-fact-row"><span>COORDS</span><strong>{localObserverSnapshot?.latitude.toFixed(4)}, {localObserverSnapshot?.longitude.toFixed(4)}</strong></div>
                    <div className="local-fact-row"><span>TYPE</span><strong className={result.eclipse_visible ? 'local-type-visible' : ''}>{result.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE'}</strong></div>
                    <div className="local-fact-row"><span>DURATION</span><strong>{duration}</strong></div>
                    <div className="local-fact-row"><span>LUNAR LIMB DURATION</span><strong>{limbDuration}</strong></div>
                    <div className="local-fact-row"><span>MAGNITUDE</span><strong>{result.magnitude.toFixed(5)}</strong></div>
                    <div className="local-fact-row"><span>RATIO</span><strong>{ratio}</strong></div>
                    <div className="local-fact-row"><span>OBSCURATION</span><strong>{result.obscuration_percent.toFixed(2)}%</strong></div>
                    <div className="local-fact-row"><span>UMBRAL VELOCITY</span><strong>{velocity}</strong></div>
                    <div className="local-fact-row"><span>WIDTH</span><strong>{width}</strong></div>
                    <div className="local-fact-row"><span>UMBRA DEPTH</span><strong>{depth}</strong></div>
                    <div className="local-fact-row"><span>CONSTELLATION</span><strong>{constellation}</strong></div>
                    <div className="local-fact-row"><span>SKY OBJECTS</span><strong>{skyObjects}</strong></div>
                  </div>
                  <div className="local-circumstances-visual">
                    <EclipseDisc result={result}/>
                    <div className="local-visibility-stats">
                      <div><span>SUN ALT</span><strong>{result.sun_altitude_deg.toFixed(1)}°</strong></div>
                      <div><span>SUN AZI</span><strong>{result.sun_azimuth_deg.toFixed(1)}°</strong></div>
                      <div><span>MAX UTC</span><strong>{result.maximum_utc ? new Date(result.maximum_utc).toISOString().slice(11, 19) : '—'}</strong></div>
                    </div>
                  </div>
                </div>
                <div className="local-contact-heading"><strong>LOCAL CONTACTS</strong><span>UTC · ALTITUDE · AZIMUTH · POSITION ANGLE</span><small>LIMB CORRECTION: OFF (NEURAL LIMB MODEL NOT LOADED)</small></div>
                {rows.length > 0 ? (
                  <div className="local-contact-table-wrap">
                    <table className="local-contact-table">
                      <thead><tr><th>EVENT</th><th>UTC TIME</th><th>LIMB CORRECTION</th><th>ALT</th><th>AZI</th><th>P</th></tr></thead>
                      <tbody>{rows.map((row) => <tr key={row.event}><td>{row.event}</td><td>{row.utcTime}</td><td>{row.limbCorrection}</td><td>{row.altitude}</td><td>{row.azimuth}</td><td>{row.positionAngle}</td></tr>)}</tbody>
                    </table>
                  </div>
                ) : <div className="local-no-contacts">{result.report}</div>}
                <details className="local-technical-report"><summary>ORIGINAL PYTHON TECHNICAL REPORT</summary><pre>{result.report}</pre><small>{result.source}</small></details>
              </>;
            })()}
          </div>
          <footer className="local-circumstances-footer">
            <span>OBSERVER POSITION IS READ FROM THE LIVE DRONE TELEMETRY · FLIGHT CONTROLS ARE NOT CHANGED</span>
            <div><button type="button" onClick={() => exportLocalCircumstances('txt')} disabled={!localCircumstancesResult}>SAVE TXT</button><button type="button" onClick={() => exportLocalCircumstances('csv')} disabled={!localCircumstancesResult}>SAVE CSV (EXCEL)</button></div>
          </footer>
        </section>
      )}

      {eclipsePanelOpen && !eclipseCalculatorOpen && (
        <EclipseCatalog
          open={eclipsePanelOpen && !eclipseCalculatorOpen}
          observer={{
            latitude: droneTelemetry.latitude,
            longitude: droneTelemetry.longitude,
            elevation_m: droneTelemetry.absoluteAltitude,
          }}
          onClose={closeEclipsePanel}
          onOpenCalculator={() => setEclipseCalculatorOpen(true)}
          onView={handleCatalogView}
          onTeleportToCity={handleCityTeleport}
        />
      )}

      {eclipsePanelOpen && eclipseCalculatorOpen && (
        <aside className="eclipse-panel" aria-label="Local eclipse calculator">
          <div className="panel-topline"><div><span className="panel-index">LOCAL OBSERVATION</span><h2>ECLIPSE CALCULATOR</h2></div><div className="panel-header-actions"><button type="button" className="catalog-return-button" onClick={() => setEclipseCalculatorOpen(false)}>‹ CATALOGUE</button><button type="button" className="close-panel" onClick={closeEclipsePanel} aria-label="Close panel"><Icon name="close"/></button></div></div>
          <p className="panel-intro">Date, UTC time and observing position are sent to the original Python / Skyfield backend.</p>
          <label>EVENT DATE<input type="date" value={date} onChange={(event) => setDate(event.target.value)}/></label>
          <div className="form-two-col">
            <label>UTC HOUR<input type="number" min="0" max="23" value={hour} onChange={(event) => setHour(event.target.value)}/></label>
            <label>MINUTE<input type="number" min="0" max="59" value={minute} onChange={(event) => setMinute(event.target.value)}/></label>
          </div>
          <div className="form-section-title">OBSERVING POINT</div>
          <div className="form-two-col">
            <label>LATITUDE<input inputMode="decimal" value={latitude} onChange={(event) => setLatitude(event.target.value)}/></label>
            <label>LONGITUDE<input inputMode="decimal" value={longitude} onChange={(event) => setLongitude(event.target.value)}/></label>
          </div>
          <label>ELEVATION · METERS<input inputMode="decimal" value={elevation} onChange={(event) => setElevation(event.target.value)}/></label>
          <label>REPORT LANGUAGE<select value={language} onChange={(event) => setLanguage(event.target.value as 'English' | 'Romana')}><option value="English">English</option><option value="Romana">Română</option></select></label>
          {error && <div className="panel-error" role="alert">{error}</div>}
          <button type="button" className="calculate-button" onClick={runEclipseCalculation} disabled={busy}>
            {busy ? <><span className="spinner"/> CALCULATING WITH PYTHON…</> : 'CALCULATE ECLIPSE'}
          </button>
          {result && (
            <div className="eclipse-results">
              <div className="result-topline"><div><span className="panel-index">02 / RESULT</span><h3>{resultTitle}</h3></div><div className="result-magnitude"><strong>{result.magnitude.toFixed(5)}</strong><small>MAGNITUDE</small></div></div>
              <p className="result-max">{result.maximum_utc ? `Maximum · ${formatUtc(result.maximum_utc)}` : 'No local maximum contact for this observing point.'}</p>
              <div className="result-metrics">
                <div><span>OBSCURATION</span><strong>{result.obscuration_percent.toFixed(2)}%</strong></div>
                <div><span>SUN ALTITUDE</span><strong>{result.sun_altitude_deg.toFixed(1)}°</strong></div>
                <div><span>SUN AZIMUTH</span><strong>{result.sun_azimuth_deg.toFixed(1)}°</strong></div>
                <div><span>CONTACTS</span><strong>{Object.keys(result.contacts_utc ?? {}).length}</strong></div>
              </div>
              <div className="result-detail-grid">
                <EclipseDisc result={result}/>
                <div className="contact-card"><div className="mini-label">CONTACTS · UTC</div>{['C1', 'C2', 'MAX', 'C3', 'C4'].map((key) => {
                  const value = key === 'MAX' ? result.maximum_utc : result.contacts_utc?.[key];
                  return <div className="contact-row" key={key}><span>{key}</span><strong>{value ? formatUtc(value) : '—'}</strong></div>;
                })}</div>
              </div>
              <div className="python-report"><div className="mini-label">ORIGINAL PYTHON REPORT</div><pre>{result.report}</pre><small>{result.source}</small></div>
            </div>
          )}
        </aside>
      )}
    </main>
  );
}
