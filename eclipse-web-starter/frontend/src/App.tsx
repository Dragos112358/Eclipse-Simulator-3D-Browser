import { useCallback, useEffect, useRef, useState, type ChangeEvent, type PointerEvent as ReactPointerEvent } from 'react';
import {
  Cartesian2,
  Cartesian3,
  DirectionalLight,
  CallbackPositionProperty,
  CallbackProperty,
  Cartographic,
  CesiumTerrainProvider,
  ClockRange,
  Color,
  ColorMaterialProperty,
  IonGeocodeProviderType,
  createGooglePhotorealistic3DTileset,
  ConstantPositionProperty,
  ConstantProperty,
  Ellipsoid,
  EllipsoidGraphics,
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
  SceneTransforms,
  sampleTerrainMostDetailed,
  TimeStandard,
  Transforms,
  Viewer,
  type ImageryLayer,
} from 'cesium';
import { calculateCelestialPositions, calculateLocal, calculatePath, reverseGeocodeLocation, type CelestialBodyPosition, type EclipseResult } from './api';
import { SolarEclipseShadowCones } from './solar-eclipse-cones';
import { EclipseOpticalEffects, SOLAR_PROXY_DEPTH_OFFSET_M } from './eclipse-optical-effects';
import { CelestialDiscRenderer } from './celestial-disc-renderer';
import { WeatherSystem, DEFAULT_WEATHER_SETTINGS, WEATHER_GROUND_VIEW_MAX_AGL_M, type WeatherSettings } from './weather-system';
import { WeatherPanel } from './components/weather/WeatherPanel';
// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4
import { SkyGridOverlay, SKY_GRID_SHELL_RADIUS_M } from './sky-grid';
import { StarFieldOverlay, STAR_FIELD_SHELL_RADIUS_M, parseStarCatalogCsv, parseConstellationCsv, STAR_EXTRA_STORAGE_KEY, CONSTELLATION_EXTRA_STORAGE_KEY, type StarCatalogEntry, type StarConstellationSegment, type StarConstellationGroup } from './star-field';
import { ConstellationArtOverlay } from './constellation-art';
import './eclipse-path-map.css';
import { EclipseCatalog } from './components/eclipse-catalog/EclipseCatalog';
import { fetchEclipseCities } from './components/eclipse-catalog/catalog-api';
import { LocationPlacement } from './components/location-placement/LocationPlacement';
import { BookmarkManager, type BookmarkCurrentData, type SimulatorBookmark } from './components/bookmarks/BookmarkManager';
import { HelpSearch, type HelpNavigation } from './components/help-search/HelpSearch';
import type { EclipseCatalogEvent, EclipseCityRow } from './components/eclipse-catalog/types';
import './simulator-menus.css';
import './simulator-settings.css';
import { PLANET_TEXTURES } from './celestial-textures';
// SATURN_IAU_ORIENTED_3D_RING_MESH_AND_CRISP_LABELS_V8
import { PlanetaryMeshRenderer } from './planetary-mesh-renderer';

// CAMERA_PERSPECTIVES_WSL_PATCH_V1
// CAMERA_ORBIT_DYNAMICS_V2
// ORBITAL_MOUSE_LOOK_NADIR_V1
// LIVE_ASTRONOMICAL_TELEMETRY_V1
type CameraMode = 'ground' | 'overhead' | 'fpv' | 'orbit' | 'leo' | 'geo';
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

type OrbitalMode = 'leo' | 'geo';
type OrbitalReturnPose = {
  latitude: number;
  longitude: number;
  altitude: number;
  referenceElevation: number;
  altitudeOffset: number;
};
type OrbitalMotion = {
  mode: OrbitalMode;
  radialUnitEci: Cartesian3;
  tangentUnitEci: Cartesian3;
  radiusM: number;
  angularRateRadS: number;
  orbitalSpeedMps: number;
  elapsedSeconds: number;
  // User-controlled yaw and camera pitch; orbit trajectory is not affected.
  lookYawOffsetRad: number;
  lookPitchRad: number;
  returnPose: OrbitalReturnPose;
};

// Two-body circular-orbit values. GEO radius is derived from Earth's rotation,
// so the satellite remains above one longitude in the Earth-fixed Cesium scene.
const EARTH_GRAVITATIONAL_PARAMETER_M3_S2 = 3.986004418e14;
const EARTH_ROTATION_RATE_RAD_S = 7.2921150e-5;
const GEO_ORBIT_RADIUS_M = Math.cbrt(
  EARTH_GRAVITATIONAL_PARAMETER_M3_S2 / (EARTH_ROTATION_RATE_RAD_S ** 2),
);
const GEO_ORBIT_ALTITUDE_M = GEO_ORBIT_RADIUS_M - Ellipsoid.WGS84.maximumRadius;
const LEO_ORBIT_ALTITUDE_M = 550_000;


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

// ECLIPSE_SIMULATOR_SETTINGS_V1
// Preferences are stored in this browser only. Cesium Ion tokens are kept in
// localStorage so the next page load can initialise Cesium with the same token.
type SettingsQualityPreset = 'performance' | 'balanced' | 'quality' | 'ultra';
type SettingsTerrainQuality = 'performance' | 'balanced' | 'quality' | 'ultra';
type SimulatorSettings = {
  displayMode: 'windowed' | 'fullscreen';
  qualityPreset: SettingsQualityPreset;
  terrainQuality: SettingsTerrainQuality;
  cacheTiles: 256 | 512 | 768 | 1024;
  fpsLimit: 30 | 40 | 60 | 0;
  resolutionScale: number;
  brightness: number;
  enableLighting: boolean;
  groundAtmosphere: boolean;
  waterEffect: boolean;
  showDrone: boolean;
  showHudTelemetry: boolean;
  // OPTIONAL_PHOTOREALISTIC_BUILDING_COLLISIONS_V22
  buildingCollisionsEnabled: boolean;
  hideUi: boolean;
  mouseSensitivity: number;
  defaultFov: number;
  cesiumIonToken: string;
  startLatitude: number;
  startLongitude: number;
  startAltitudeOffset: number;
  umbraShadowColor: string;
  umbraShadowOpacity: number;
  penumbraShadowColor: string;
  penumbraShadowOpacity: number;
  antumbraShadowColor: string;
  antumbraShadowOpacity: number;
};

const SIMULATOR_SETTINGS_STORAGE_KEY = 'eclipse-simulator-browser-settings-v1';
const DEFAULT_SIMULATOR_SETTINGS: SimulatorSettings = {
  displayMode: 'windowed',
  qualityPreset: 'quality',
  terrainQuality: 'quality',
  cacheTiles: 768,
  fpsLimit: 60,
  resolutionScale: 90,
  brightness: 1,
  enableLighting: true,
  groundAtmosphere: true,
  waterEffect: true,
  showDrone: true,
  showHudTelemetry: true,
  buildingCollisionsEnabled: false,
  hideUi: false,
  mouseSensitivity: 1,
  defaultFov: 90,
  cesiumIonToken: '',
  startLatitude: INITIAL_LATITUDE,
  startLongitude: INITIAL_LONGITUDE,
  startAltitudeOffset: DRONE_START_REFERENCE_OFFSET_M,
  umbraShadowColor: '#080D19',
  umbraShadowOpacity: 0.54,
  penumbraShadowColor: '#33291B',
  penumbraShadowOpacity: 0.17,
  antumbraShadowColor: '#49306A',
  antumbraShadowOpacity: 0.46,
};

const QUALITY_PRESET_VALUES: Record<SettingsQualityPreset, Pick<SimulatorSettings,
  'terrainQuality' | 'cacheTiles' | 'resolutionScale' | 'fpsLimit'>> = {
  performance: { terrainQuality: 'performance', cacheTiles: 256, resolutionScale: 55, fpsLimit: 30 },
  balanced: { terrainQuality: 'balanced', cacheTiles: 512, resolutionScale: 72, fpsLimit: 40 },
  quality: { terrainQuality: 'quality', cacheTiles: 768, resolutionScale: 90, fpsLimit: 60 },
  ultra: { terrainQuality: 'ultra', cacheTiles: 1024, resolutionScale: 100, fpsLimit: 60 },
};

function normalizeHexColor(raw: unknown, fallback: string): string {
  return typeof raw === 'string' && /^#[0-9a-f]{6}$/i.test(raw) ? raw.toUpperCase() : fallback;
}

function normalizeSimulatorSettings(input: Partial<SimulatorSettings> | null | undefined): SimulatorSettings {
  const value = { ...DEFAULT_SIMULATOR_SETTINGS, ...(input ?? {}) } as SimulatorSettings;
  const clampNumber = (raw: unknown, fallback: number, min: number, max: number) => {
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? Math.min(max, Math.max(min, parsed)) : fallback;
  };
  const allowed = <T extends string,>(raw: unknown, options: readonly T[], fallback: T): T =>
    options.includes(raw as T) ? raw as T : fallback;
  const cache = Number(value.cacheTiles);
  const fps = Number(value.fpsLimit);
  return {
    displayMode: allowed(value.displayMode, ['windowed', 'fullscreen'] as const, DEFAULT_SIMULATOR_SETTINGS.displayMode),
    qualityPreset: allowed(value.qualityPreset, ['performance', 'balanced', 'quality', 'ultra'] as const, DEFAULT_SIMULATOR_SETTINGS.qualityPreset),
    terrainQuality: allowed(value.terrainQuality, ['performance', 'balanced', 'quality', 'ultra'] as const, DEFAULT_SIMULATOR_SETTINGS.terrainQuality),
    cacheTiles: ([256, 512, 768, 1024].includes(cache) ? cache : DEFAULT_SIMULATOR_SETTINGS.cacheTiles) as SimulatorSettings['cacheTiles'],
    fpsLimit: ([0, 30, 40, 60].includes(fps) ? fps : DEFAULT_SIMULATOR_SETTINGS.fpsLimit) as SimulatorSettings['fpsLimit'],
    resolutionScale: clampNumber(value.resolutionScale, DEFAULT_SIMULATOR_SETTINGS.resolutionScale, 50, 100),
    brightness: clampNumber(value.brightness, DEFAULT_SIMULATOR_SETTINGS.brightness, 0.7, 1.5),
    enableLighting: Boolean(value.enableLighting),
    groundAtmosphere: Boolean(value.groundAtmosphere),
    waterEffect: Boolean(value.waterEffect),
    showDrone: Boolean(value.showDrone),
    showHudTelemetry: value.showHudTelemetry !== false,
    buildingCollisionsEnabled: value.buildingCollisionsEnabled === true,
    hideUi: Boolean(value.hideUi),
    mouseSensitivity: clampNumber(value.mouseSensitivity, DEFAULT_SIMULATOR_SETTINGS.mouseSensitivity, 0.25, 2.5),
    defaultFov: clampNumber(value.defaultFov, DEFAULT_SIMULATOR_SETTINGS.defaultFov, 35, 115),
    cesiumIonToken: typeof value.cesiumIonToken === 'string' ? value.cesiumIonToken.trim() : '',
    startLatitude: clampNumber(value.startLatitude, DEFAULT_SIMULATOR_SETTINGS.startLatitude, -89.9, 89.9),
    startLongitude: clampNumber(value.startLongitude, DEFAULT_SIMULATOR_SETTINGS.startLongitude, -180, 180),
    startAltitudeOffset: clampNumber(value.startAltitudeOffset, DEFAULT_SIMULATOR_SETTINGS.startAltitudeOffset, 0.6, 12000),
    umbraShadowColor: normalizeHexColor(value.umbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.umbraShadowColor),
    umbraShadowOpacity: clampNumber(value.umbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.umbraShadowOpacity, 0, 1),
    penumbraShadowColor: normalizeHexColor(value.penumbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.penumbraShadowColor),
    penumbraShadowOpacity: clampNumber(value.penumbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.penumbraShadowOpacity, 0, 1),
    antumbraShadowColor: normalizeHexColor(value.antumbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.antumbraShadowColor),
    antumbraShadowOpacity: clampNumber(value.antumbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.antumbraShadowOpacity, 0, 1),
  };
}

// ECLIPSE_SIMULATOR_SETTINGS_V2_LOCATION_AND_CREDITS
// Credits retained from the original desktop application and adapted to the
// browser implementation where the underlying rendering technology differs.
type SimulatorCreditEntry = { title: string; details: string; url?: string };
type SimulatorCreditSection = { title: string; entries: SimulatorCreditEntry[] };
const SIMULATOR_CREDITS: SimulatorCreditSection[] = [
  {
    title: 'DEVELOPMENT',
    entries: [
      { title: 'Thesis Supervisor', details: 'Assoc. Prof. Victor-Iosif Asavei, PhD' },
      { title: 'Thesis Supervisor', details: 'Lect. Florin-Catalin Tudose, PhD' },
      { title: 'Scientific Coordinator', details: 'Astronomer Catalin Beldea' },
      { title: 'Developer', details: 'Dragos-Eduard-Gabriel Boncan' },
    ],
  },
  {
    title: 'SOFTWARE & ASTRONOMY ENGINE',
    entries: [
      { title: '3D Globe Rendering', details: 'CesiumJS and Cesium ion power the browser edition. The original native desktop edition used Cesium for Unreal.', url: 'https://cesium.com/' },
      { title: 'Astronomical Calculations', details: 'Powered by Skyfield (Brandon Rhodes).', url: 'https://rhodesmill.org/skyfield/' },
      { title: 'Ephemeris Data', details: 'NASA JPL DE441/DE441 SPICE kernels supplied by NASA NAIF.', url: 'https://naif.jpl.nasa.gov/' },
      { title: 'Solar Eclipses Catalog', details: 'Historical eclipse database (13000 BC – 17000 AD) compiled by John Irwin.', url: 'http://www.jir1667.plus.com/eclipse/eclipsecats3/index.html' },
      { title: 'Earth Rotation Data', details: 'finals2000A.all supplied by the International Earth Rotation and Reference Systems Service (IERS).', url: 'https://www.iers.org/IERS/EN/DataProducts/EarthOrientationData/eop.html' },
      { title: 'Background Stars Catalog', details: 'HYG Database by David Nash / Astronexus (CC BY-SA 4.0).', url: 'https://www.astronexus.com/hyg' },
      { title: 'Video Processing (FFmpeg)', details: 'This project uses FFmpeg, open-source software licensed under GPLv3. Source code is available on the official website.', url: 'https://ffmpeg.org/' },
      { title: 'Fallback Map Imagery', details: 'OpenStreetMap raster tiles. Map data © OpenStreetMap contributors; attribution and ODbL terms apply.', url: 'https://www.openstreetmap.org/copyright' },
      { title: 'Geocoding Service', details: 'Powered by Nominatim. Map data © OpenStreetMap contributors.', url: 'https://www.openstreetmap.org/copyright' },
      { title: 'Python Language', details: 'Backend server powered by Python Software Foundation technology.', url: 'https://www.python.org/' },
      { title: 'NumPy Library', details: 'Scientific computing library for Python (BSD license).', url: 'https://numpy.org/' },
      { title: 'GeoPy Library', details: 'Geocoding client for Python (MIT license).', url: 'https://geopy.readthedocs.io/' },
    ],
  },
  {
    title: 'VISUAL CONTENT (TEXTURES & 3D MODELS)',
    entries: [
      { title: 'Earth 2D Texture', details: 'NASA Scientific Visualization Studio (Public Domain).', url: 'https://svs.gsfc.nasa.gov/2915' },
      { title: 'Moon Texture', details: 'NASA Scientific Visualization Studio (Public Domain).', url: 'https://svs.gsfc.nasa.gov/4720/' },
      { title: 'Total Solar Eclipse Photo', details: 'NASA Science (Public Domain).', url: 'https://science.nasa.gov/solar-system/skywatching/april-8-total-solar-eclipse-through-the-eyes-of-nasa/' },
      { title: 'Planetary Textures', details: 'Provided by SolarSystemScope.com (CC BY 4.0).', url: 'https://www.solarsystemscope.com/textures/' },
      { title: 'Europa Texture', details: 'USGS Astrogeology Science Center (Public Domain).', url: 'https://astrogeology.usgs.gov/search/map/europa_voyager_galileo_ssi_global_mosaic_500m' },
      { title: 'Io Texture', details: 'USGS Astrogeology Science Center (Public Domain).', url: 'https://astrogeology.usgs.gov/search/map/io_galileo_ssi_voyager_color_merged_global_mosaic_1km' },
      { title: 'Ganymede Texture', details: 'NASA Science 3D Resources (Public Domain).', url: 'https://science.nasa.gov/3d-resources/jupiter-ganymede/' },
      { title: 'Callisto Texture', details: 'By Askaniy via Wikimedia Commons (CC BY-SA).', url: 'https://commons.wikimedia.org/wiki/File:Callisto_map_by_Askaniy.png' },
      { title: 'Triton Texture', details: 'By Askaniy via DeviantArt (CC BY-SA).', url: 'https://www.deviantart.com/askaniy/art/Triton-Texture-Map-14K-761940736' },
      { title: 'Titan Atmosphere Texture', details: 'Based on original radar work by FarGetaNik (Celestia Motherlode), processed under CC BY-SA.', url: 'http://www.celestiamotherlode.net/addon/addon_1675.html' },
      { title: '3D Drone Model', details: '“DJI FPV by SDC” by SDC PERFORMANCE (CC BY 4.0).', url: 'https://sketchfab.com/3d-models/dji-fpv-by-sdc-high-performance-drone-d471ea8c6235457b8e131842e2cf3783' },
      { title: 'Constellation Illustrations', details: 'Western Skycultures from Stellarium (GPL).', url: 'https://github.com/Stellarium/stellarium-skycultures/tree/master/western/illustrations' },
    ],
  },
  {
    title: 'RESEARCH & INSPIRATION',
    entries: [
      { title: 'Eclipse Geometry & Concepts', details: 'Inspired by the work of Xavier Jubier.', url: 'http://xjubier.free.fr/en/site_pages/solar_eclipses/TSE_2026_GoogleMapFull.html' },
      { title: 'User Interface Icons', details: 'Generated with the assistance of Anthropic Claude.', url: 'https://www.anthropic.com/' },
    ],
  },
];

function loadSimulatorSettings(): SimulatorSettings {
  if (typeof window === 'undefined') return DEFAULT_SIMULATOR_SETTINGS;
  try {
    const raw = window.localStorage.getItem(SIMULATOR_SETTINGS_STORAGE_KEY);
    return raw ? normalizeSimulatorSettings(JSON.parse(raw) as Partial<SimulatorSettings>) : DEFAULT_SIMULATOR_SETTINGS;
  } catch (error) {
    console.warn('[Settings] Could not read saved browser settings; using defaults.', error);
    return DEFAULT_SIMULATOR_SETTINGS;
  }
}

const DRONE_MIN_REFERENCE_OFFSET_M = 0.6;
const DRONE_MAX_REFERENCE_OFFSET_M = 12_000;
// DRONE_FLIGHT_FEEL_TUNE_V18
// Faster response with stronger quadratic air resistance; the hard 300 km/h cap is unchanged.
const DRONE_ACCELERATION_MPS2 = 36;
const DRONE_AIR_DRAG = 0.0032;
const DRONE_MAX_SPEED_MPS = 300 / 3.6; // Exactly 300 km/h; Shift changes acceleration, not top speed.
// PHOTOREALISTIC_3D_TILE_COLLISION_V20
const DRONE_BUILDING_COLLISION_INTERVAL_MS = 80;
const DRONE_BUILDING_COLLISION_LOOKAHEAD_SECONDS = 0.12;
const DRONE_BUILDING_COLLISION_CLEARANCE_M = 0.25;
const DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M = 1.0;
const DRONE_VISIBLE_GROUND_SAMPLE_WIDTH_M = 4.0;
// CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
// A small collision skin prevents numerical terrain penetration without moving
// or respawning the drone. Terrain queries are asynchronous and batched.
const DRONE_NATURAL_TERRAIN_CLEARANCE_M = 0.35;
const DRONE_NATURAL_TERRAIN_REFRESH_MS = 300;
const DRONE_NATURAL_TERRAIN_STATIONARY_REFRESH_MS = 600;
const DRONE_NATURAL_TERRAIN_LOOKAHEAD_SECONDS = 0.45;
// Earth-cast shadow volumes extend behind the globe to the lunar-orbit region.
const EARTH_SHADOW_CONE_LENGTH_M = 2_000_000_000;
const DRONE_VIRTUAL_YAW_RATE_RAD_S = CesiumMath.toRadians(110); // Full deflection turns the aircraft at 110°/s.
const GROUND_CAMERA_DISTANCE_M = 16;
const GROUND_CAMERA_HEIGHT_M = 7;
const GROUND_CAMERA_PITCH_DEG = -12;
// Free-look elevation limits relative to the local horizon. Positive is skyward.
const GROUND_CAMERA_MIN_PITCH_DEG = -85;
const GROUND_CAMERA_MAX_PITCH_DEG = 89;
// Mouse-look sensitivity in radians per pixel. A larger value makes vertical
// inspection easier without translating the drone or changing optical FOV.
const DRONE_LOOK_PITCH_SENSITIVITY = 0.0009;
const DRONE_LOOK_YAW_SENSITIVITY = 0.00065;

// FOV_MOUSE_LOOK_SENSITIVITY_V47
// FOV still reduces sensitivity for narrow optical zooms. Starting at 45°,
// smoothly add up to 35% extra response so wide views feel less sluggish.
// At 90° and above, the multiplier over V46 is exactly 1.35.
const DRONE_LOOK_REFERENCE_FOV_DEG = 90;
const DRONE_LOOK_BOOST_START_FOV_DEG = 45;
const DRONE_LOOK_WIDE_FOV_BOOST = 1.35;
function getDroneLookFovScale(fovDegrees: number): number {
  const safeFovDegrees = Number.isFinite(fovDegrees)
    ? Math.min(135, Math.max(0.00001, fovDegrees))
    : DRONE_LOOK_REFERENCE_FOV_DEG;
  const currentHalfAngleTangent = Math.tan(safeFovDegrees * Math.PI / 360);
  const referenceHalfAngleTangent = Math.tan(DRONE_LOOK_REFERENCE_FOV_DEG * Math.PI / 360);
  const fovScale = currentHalfAngleTangent / referenceHalfAngleTangent;
  const boostProgress = Math.min(1, Math.max(0,
    (safeFovDegrees - DRONE_LOOK_BOOST_START_FOV_DEG) /
    (DRONE_LOOK_REFERENCE_FOV_DEG - DRONE_LOOK_BOOST_START_FOV_DEG),
  ));
  // Smoothstep avoids a sensitivity jump at the 45° and 90° transition points.
  const smoothBoost = boostProgress * boostProgress * (3 - 2 * boostProgress);
  const wideFovBoost = 1 + (DRONE_LOOK_WIDE_FOV_BOOST - 1) * smoothBoost;
  const scale = fovScale * wideFovBoost;
  return Number.isFinite(scale) && scale >= 0 ? scale : 1;
}
const OVERHEAD_MAP_MAX_METRES_PER_PIXEL = 1_000;
const DRONE_LOOK_PITCH_MIN_RAD = -1.35;
const DRONE_LOOK_PITCH_MAX_RAD = 1.76;
const OVERHEAD_CAMERA_HEIGHT_M = 850;
// Top-view zoom: close inspection down to a few metres, out to a full-Earth view.
const OVERHEAD_CAMERA_MIN_HEIGHT_M = 2;
const OVERHEAD_CAMERA_MAX_HEIGHT_M = 2_000_000_000; // 100,000 km · wide Earth overview
const SIMULATION_RATE = 300; // Default remains 5 simulated minutes per real second.
const MAX_TIME_MULTIPLIER = 1_000_000;
const CELESTIAL_ECEF_MAX_SAMPLE_STEP_SECONDS = 360_000;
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
const CELESTIAL_VISUAL_DISTANCE_M = 5_000_000; // 5,000 km visual proxy for ground/LEO views.
const CELESTIAL_GEO_VISUAL_DISTANCE_M = 50_000_000; // Keep GEO proxies beyond the Earth surface.
const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS = 3_600;
const CELESTIAL_ECEF_MAX_OFFSET_SECONDS = 10_800;

// Keep the celestial proxy outside the visible Earth surface while avoiding
// unnecessarily large GPU/depth-buffer distances in normal ground observations.
function getCelestialVisualDistance(mode: CameraMode, overheadHeightM: number): number {
  if (mode === 'geo') return CELESTIAL_GEO_VISUAL_DISTANCE_M;
  if (mode === 'overhead') return Math.max(CELESTIAL_VISUAL_DISTANCE_M, overheadHeightM + 7_000_000);
  return CELESTIAL_VISUAL_DISTANCE_M;
}

function getCelestialFarPlane(mode: CameraMode, overheadHeightM: number): number {
  const visualDistance = getCelestialVisualDistance(mode, overheadHeightM);
  if (mode === 'geo') return 75_000_000;
  if (mode === 'leo') return 20_000_000;
  if (mode === 'overhead') return Math.max(visualDistance * 1.5, overheadHeightM + 12_000_000);
  return visualDistance * 1.6;
}

type CelestialEcefSamples = [number, number, number][];

// CELESTIAL_SMOOTH_INTERPOLATION_V4
const CELESTIAL_FIRST_DERIVATIVE_WEIGHTS: number[][] = [
  [-25 / 12, 4, -3, 4 / 3, -1 / 4],
  [-1 / 4, -5 / 6, 3 / 2, -1 / 2, 1 / 12],
  [1 / 12, -2 / 3, 0, 2 / 3, -1 / 12],
  [-1 / 12, 1 / 2, -3 / 2, 5 / 6, 1 / 4],
  [1 / 4, -4 / 3, 3, -4, 25 / 12],
];
const CELESTIAL_SECOND_DERIVATIVE_WEIGHTS: number[][] = [
  [35 / 12, -26 / 3, 19 / 2, -14 / 3, 11 / 12],
  [11 / 12, -5 / 3, 1 / 2, 1 / 3, -1 / 12],
  [-1 / 12, 4 / 3, -5 / 2, 4 / 3, -1 / 12],
  [-1 / 12, 1 / 3, 1 / 2, -5 / 3, 11 / 12],
  [11 / 12, -14 / 3, 19 / 2, -26 / 3, 35 / 12],
];

// Piecewise quintic Hermite interpolation. Position, velocity and acceleration
// are shared at every node, so adjacent segments join with C2 continuity.
// The sample cadence is read from the backend response; frontend/backend
// version skew can therefore no longer reinterpret 30-minute data as 20-minute data.
function interpolateCelestialEcefKm(
  samples: CelestialEcefSamples | undefined,
  deltaSeconds: number,
  sampleStepSeconds = CELESTIAL_ECEF_SAMPLE_STEP_SECONDS,
): Cartesian3 | null {
  if (!samples || samples.length < 5 || samples.length % 2 === 0) return null;
  if (!Number.isFinite(deltaSeconds) || !Number.isFinite(sampleStepSeconds) || sampleStepSeconds <= 0) return null;
  const count = samples.length;
  const halfSpan = (count - 1) / 2;
  const x = clamp(deltaSeconds / sampleStepSeconds, -halfSpan, halfSpan);
  const segment = Math.min(count - 2, Math.max(0, Math.floor(x + halfSpan)));
  const t = clamp(x - (segment - halfSpan), 0, 1);
  const t2 = t * t;
  const t3 = t2 * t;
  const t4 = t3 * t;
  const t5 = t4 * t;

  const h00 = 1 - 10 * t3 + 15 * t4 - 6 * t5;
  const h01 = 10 * t3 - 15 * t4 + 6 * t5;
  const h10 = t - 6 * t3 + 8 * t4 - 3 * t5;
  const h11 = -4 * t3 + 7 * t4 - 3 * t5;
  const h20 = 0.5 * (t2 - 3 * t3 + 3 * t4 - t5);
  const h21 = 0.5 * (t3 - 2 * t4 + t5);

  const evaluateAxis = (axis: 0 | 1 | 2): number => {
    const p = (index: number) => samples[index][axis];
    // Five-point finite-difference stencils are shared by all bodies/frames.
    const derivativeAt = (index: number, weights: number[][]): number => {
      const stencilStart = Math.max(0, Math.min(count - 5, index - 2));
      const stencilPosition = index - stencilStart;
      return weights[stencilPosition].reduce(
        (sum, weight, offset) => sum + weight * p(stencilStart + offset),
        0,
      );
    };

    const p0 = p(segment);
    const p1 = p(segment + 1);
    const v0 = derivativeAt(segment, CELESTIAL_FIRST_DERIVATIVE_WEIGHTS);
    const v1 = derivativeAt(segment + 1, CELESTIAL_FIRST_DERIVATIVE_WEIGHTS);
    const a0 = derivativeAt(segment, CELESTIAL_SECOND_DERIVATIVE_WEIGHTS);
    const a1 = derivativeAt(segment + 1, CELESTIAL_SECOND_DERIVATIVE_WEIGHTS);
    return h00 * p0 + h01 * p1 + h10 * v0 + h11 * v1 + h20 * a0 + h21 * a1;
  };

  return new Cartesian3(evaluateAxis(0), evaluateAxis(1), evaluateAxis(2));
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

// OVERHEAD_CLICK_TERRAIN_FIX_V1 · sample the highest available terrain LOD.
// A failed/empty sample is retried; we never silently treat the ellipsoid as ground.
async function sampleGroundHeightWithRetry(
  provider: CesiumTerrainProvider,
  longitude: number,
  latitude: number,
  attempts = 3,
): Promise<number> {
  let lastError: unknown = null;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      const height = await sampleGroundHeight(provider, longitude, latitude);
      if (height !== null) return height;
      lastError = new Error('Terrain provider returned no finite elevation.');
    } catch (error) {
      lastError = error;
    }
    if (attempt + 1 < attempts) {
      await new Promise<void>((resolve) => window.setTimeout(resolve, 300 * (attempt + 1)));
    }
  }
  throw new Error(`Terrain elevation could not be sampled after ${attempts} attempts: ${errorMessage(lastError)}`);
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

type LiveSolarDiscTelemetry = { coveragePercent: number; magnitudePercent: number; status: string };

function calculateLiveSolarDiscTelemetry(
  bodies: Partial<Record<string, CelestialBodyPosition>>,
): LiveSolarDiscTelemetry | null {
  const sun = bodies.Sun;
  const moon = bodies.Moon;
  if (!sun || !moon) return null;
  const sunRadius = sun.angular_diameter_deg / 2;
  const moonRadius = moon.angular_diameter_deg / 2;
  if (![sunRadius, moonRadius, ...sun.direction_enu, ...moon.direction_enu].every(Number.isFinite) || sunRadius <= 0 || moonRadius <= 0) return null;

  const dot = clamp(
    sun.direction_enu[0] * moon.direction_enu[0] +
    sun.direction_enu[1] * moon.direction_enu[1] +
    sun.direction_enu[2] * moon.direction_enu[2],
    -1,
    1,
  );
  const crossX = sun.direction_enu[1] * moon.direction_enu[2] - sun.direction_enu[2] * moon.direction_enu[1];
  const crossY = sun.direction_enu[2] * moon.direction_enu[0] - sun.direction_enu[0] * moon.direction_enu[2];
  const crossZ = sun.direction_enu[0] * moon.direction_enu[1] - sun.direction_enu[1] * moon.direction_enu[0];
  const separation = CesiumMath.toDegrees(Math.atan2(Math.hypot(crossX, crossY, crossZ), dot));
  const sumRadii = sunRadius + moonRadius;
  let overlapArea = 0;
  if (separation >= sumRadii) {
    overlapArea = 0;
  } else if (separation <= Math.abs(sunRadius - moonRadius)) {
    overlapArea = Math.PI * Math.min(sunRadius, moonRadius) ** 2;
  } else {
    const d = Math.max(separation, 1e-12);
    const sunTerm = clamp((d * d + sunRadius * sunRadius - moonRadius * moonRadius) / (2 * d * sunRadius), -1, 1);
    const moonTerm = clamp((d * d + moonRadius * moonRadius - sunRadius * sunRadius) / (2 * d * moonRadius), -1, 1);
    const radicand = Math.max(0,
      (-d + sunRadius + moonRadius) * (d + sunRadius - moonRadius) *
      (d - sunRadius + moonRadius) * (d + sunRadius + moonRadius),
    );
    overlapArea = sunRadius * sunRadius * Math.acos(sunTerm) +
      moonRadius * moonRadius * Math.acos(moonTerm) - 0.5 * Math.sqrt(radicand);
  }
  const coveragePercent = clamp((overlapArea / (Math.PI * sunRadius * sunRadius)) * 100, 0, 100);

  // Match backend/app/engine.py and the catalog's Local Mag. exactly:
  // magnitude = (lunar radius + solar radius - centre separation) / (2 * solar radius).
  // This is a diameter-based eclipse magnitude, not area obscuration, so it can
  // exceed 100% during totality. Keep coveragePercent separately capped at 100%.
  const magnitudePercent = Math.max(
    0,
    ((moonRadius + sunRadius - separation) / (2 * sunRadius)) * 100,
  );
  let status = 'NO ECLIPSE';
  if (coveragePercent > 0.0001) {
    if (separation + sunRadius <= moonRadius) status = 'TOTAL ECLIPSE';
    else if (separation + moonRadius <= sunRadius) status = 'ANNULAR ECLIPSE';
    else status = 'PARTIAL ECLIPSE';
  }
  return { coveragePercent, magnitudePercent, status };
}

type JulianCalendarParts = {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
  second: number;
};

/**
 * Converts an astronomical Julian Day to the same hybrid calendar used by
 * the eclipse catalogue: Julian dates before 1582-10-15, Gregorian after.
 * For negative JD values it uses the same +14,610,000-day shift as C++/Python.
 */
function julianDayToCalendarParts(julianDay: number): JulianCalendarParts {
  const needsShift = julianDay + 0.5 < 0;
  const workingJd = needsShift ? julianDay + 14_610_000 : julianDay;
  const z = Math.floor(workingJd + 0.5);
  const fraction = (workingJd + 0.5) - z;

  let a = z;
  if (!needsShift && z >= 2_299_161) {
    const alpha = Math.floor((z - 1_867_216.25) / 36_524.25);
    a = z + 1 + alpha - Math.floor(alpha / 4);
  }

  const b = a + 1524;
  const c = Math.floor((b - 122.1) / 365.25);
  const d = Math.floor(365.25 * c);
  const e = Math.floor((b - d) / 30.6001);
  const day = b - d - Math.floor(30.6001 * e);
  const month = e < 14 ? e - 1 : e - 13;
  let year = month > 2 ? c - 4716 : c - 4715;
  if (needsShift) year -= 40_000;

  const secondsOfDay = Math.max(0, Math.min(86_399, Math.floor(fraction * 86_400 + 1e-7)));
  const hour = Math.floor(secondsOfDay / 3600);
  const minute = Math.floor((secondsOfDay % 3600) / 60);
  const second = secondsOfDay % 60;
  return { year, month, day, hour, minute, second };
}

function dateToJulianCalendarParts(value: Date): JulianCalendarParts {
  const julianDay = value.getTime() / 86_400_000 + 2_440_587.5;
  return julianDayToCalendarParts(julianDay);
}

/** Calendar date/time -> JD, matching backend/app/catalog.py::calendar_to_jd. */
function calendarDateToJulianDay(year: number, month: number, day: number, hour: number): number {
  let y = year;
  let m = month;
  if (m <= 2) {
    y -= 1;
    m += 12;
  }
  const gregorian = year > 1582 ||
    (year === 1582 && (month > 10 || (month === 10 && day >= 15)));
  let correction = 0;
  if (gregorian) {
    const a = Math.floor(y / 100);
    correction = 2 - a + Math.floor(a / 4);
  }
  return Math.floor(365.25 * (y + 4716)) +
    Math.floor(30.6001 * (m + 1)) + day + correction - 1524.5 + hour / 24;
}

/** Create Cesium time directly from the absolute UT Julian Day; never round-trip ancient dates through JS calendar fields. */
/** ECLIPSE_TIMELINE_V57_UTC_PARSER
 * Parse the backend's signed/extended ISO UTC timestamps without Date's
 * Gregorian-only handling of ancient Julian-calendar dates.
 */
function eclipseIsoUtcToJulianDay(value: string | null | undefined): number | null {
  if (!value) return null;
  const match = /^([+-]?\d{1,6})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z$/.exec(value.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const hour = Number(match[4]);
  const minute = Number(match[5]);
  const second = Number(match[6]) + Number(`0.${match[7] ?? '0'}`);
  if (!Number.isInteger(year) || month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second >= 61) return null;
  return calendarDateToJulianDay(year, month, day, hour + minute / 60 + second / 3600);
}

function formatEclipseTimelineUtc(julianDayUt: number): string {
  const parts = julianDayToCalendarParts(julianDayUt);
  return `${formatCalendarDateLabel(parts)} ${String(parts.hour).padStart(2, '0')}:${String(parts.minute).padStart(2, '0')}:${String(parts.second).padStart(2, '0')} UTC`;
}

function cesiumJulianDateFromUt(julianDay: number): JulianDate {
  // Cesium's JulianDate dayNumber/secondsOfDay are noon-based.
  // Splitting at JD + 0.5 shifts the clock by exactly 12 hours.
  const dayNumber = Math.floor(julianDay);
  const secondsOfDay = (julianDay - dayNumber) * 86_400;
  return new JulianDate(dayNumber, secondsOfDay, TimeStandard.UTC);
}

/** CESIUM_PRE1972_JULIAN_DATE_TO_DATE_SAFE_V5
 * Convert Cesium's internal TAI JulianDate to an absolute JavaScript Date.
 * Cesium's built-in Gregorian Date conversion is not reliable
 * this far before the common era and can move the displayed Julian date by
 * one day. Before the first Cesium leap-second entry (1972), Cesium uses its
 * initial TAI-UTC offset of 10 seconds; remove that offset before converting
 * the absolute JD to Unix-epoch milliseconds. Modern dates keep Cesium's
 * standard converter and its complete leap-second handling.
 */
function cesiumJulianDateToDate(value: JulianDate): Date {
  const taiJulianDay = value.dayNumber + value.secondsOfDay / 86_400;
  if (taiJulianDay < 2_441_317.5) {
    const utcJulianDay = taiJulianDay - 10 / 86_400;
    return new Date((utcJulianDay - 2_440_587.5) * 86_400_000);
  }
  return JulianDate.toDate(value);
}

function formatCalendarYear(year: number): string {
  if (year >= 0 && year <= 9999) return String(year).padStart(4, '0');
  return `${year < 0 ? '-' : '+'}${String(Math.abs(year)).padStart(6, '0')}`;
}

function formatCalendarDate(parts: Pick<JulianCalendarParts, 'year' | 'month' | 'day'>): string {
  return `${formatCalendarYear(parts.year)}-${String(parts.month).padStart(2, '0')}-${String(parts.day).padStart(2, '0')}`;
}

function formatCalendarDateLabel(parts: Pick<JulianCalendarParts, 'year' | 'month' | 'day'>): string {
  const yearLabel = parts.year < 0 ? `${Math.abs(parts.year)} BC` : String(parts.year).padStart(4, '0');
  return `${String(parts.day).padStart(2, '0')}.${String(parts.month).padStart(2, '0')}.${yearLabel}`;
}

function formatCalendarDateTime(value: Date): string {
  const parts = dateToJulianCalendarParts(value);
  return `${formatCalendarDate(parts)} ${String(parts.hour).padStart(2, '0')}:${String(parts.minute).padStart(2, '0')}:${String(parts.second).padStart(2, '0')} UTC`;
}

function formatHudDateTime(value: Date | null): { date: string; time: string } {
  if (!value || Number.isNaN(value.getTime())) return { date: '—', time: '—' };
  const parts = dateToJulianCalendarParts(value);
  const date = formatCalendarDate(parts);
  const time = `${String(parts.hour).padStart(2, '0')}:${String(parts.minute).padStart(2, '0')}:${String(parts.second).padStart(2, '0')}`;
  return { date, time };
}

function parseAstronomicalUtc(value: string): {
  year: string;
  month: string;
  day: string;
  hour: string;
  minute: string;
  second: string;
  fraction: string;
} | null {
  // The backend can emit e.g. -13000-10-10T19:59:18.123456Z.
  // Such a year is valid for this simulator, but not accepted consistently by JS Date.
  const match = value.match(/^([+-]\d{1,6}|\d{4,})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z$/);
  if (!match) return null;
  return {
    year: match[1],
    month: match[2],
    day: match[3],
    hour: match[4],
    minute: match[5],
    second: match[6],
    fraction: match[7] ?? '',
  };
}

function formatUtc(value: string): string {
  const astronomical = parseAstronomicalUtc(value);
  if (astronomical) {
    const fraction = astronomical.fraction.replace(/0+$/, '');
    const seconds = `${astronomical.second}${fraction ? `.${fraction}` : ''}`;
    return `${astronomical.year}-${astronomical.month}-${astronomical.day} ${astronomical.hour}:${astronomical.minute}:${seconds} UTC`;
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.toISOString().replace('T', ' ').replace('Z', '')} UTC`;
}

function formatUtcClock(value: string): string {
  const astronomical = parseAstronomicalUtc(value);
  if (astronomical) return `${astronomical.hour}:${astronomical.minute}:${astronomical.second}`;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toISOString().slice(11, 19);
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


type AstronomicalTelemetry = {
  name: string;
  classification: string;
  distanceKm: number;
  distanceAu: number;
  lightMinutes: number;
  angularDiameterDeg: number;
  angularDiameterArcsec: number;
  magnitude: number | null;
  altitudeDeg: number;
  azimuthDeg: number;
  illuminationPercent: number;
  elongationDeg: number;
  phaseName: string;
  radiusKm: number;
};

// PLANET_AXIAL_ROTATION_CALLBACK_V2
// Visual spin periods (wall-clock seconds per revolution); negative = retrograde.
// Axial tilts are approximate visual values. This animation does not alter DE441 positions.
const PLANET_VISUAL_SPIN: Record<string, { periodSeconds: number; axialTiltDeg: number }> = {
  Mercury: { periodSeconds: 58, axialTiltDeg: 0.03 },
  Venus: { periodSeconds: -92, axialTiltDeg: 177.36 },
  Mars: { periodSeconds: 48, axialTiltDeg: 25.19 },
  Jupiter: { periodSeconds: 22, axialTiltDeg: 3.13 },
  Saturn: { periodSeconds: 24, axialTiltDeg: 26.73 },
  Uranus: { periodSeconds: -30, axialTiltDeg: 97.77 },
  Neptune: { periodSeconds: 29, axialTiltDeg: 28.32 },
};

const ASTRONOMICAL_RADII_KM: Record<string, number> = {
  Sun: 696340, Moon: 1737.4, Mercury: 2439.7, Venus: 6051.8,
  Mars: 3389.5, Jupiter: 71492, Saturn: 58232, Uranus: 25362, Neptune: 24622,
};
const ASTRONOMICAL_V10_MAGNITUDES: Record<string, number> = {
  Mercury: -0.60, Venus: -4.40, Mars: -1.52, Jupiter: -9.40,
  Saturn: -8.88, Uranus: -7.19, Neptune: -6.87,
};
const ASTRONOMICAL_NAMES: Record<string, string> = {
  Sun: 'SUN', Moon: 'MOON', Mercury: 'MERCURY', Venus: 'VENUS', Mars: 'MARS',
  Jupiter: 'JUPITER', Saturn: 'SATURN', Uranus: 'URANUS', Neptune: 'NEPTUNE',
};

function formatAstronomicalDistance(distanceKm: number): string {
  if (distanceKm >= 1e9) return `${(distanceKm / 1e9).toFixed(3)} billion km`;
  if (distanceKm >= 1e6) return `${(distanceKm / 1e6).toFixed(3)} million km`;
  return `${Math.round(distanceKm).toLocaleString()} km`;
}

function buildAstronomicalTelemetry(
  name: string,
  bodies: Record<string, CelestialBodyPosition>,
  sunCoveragePercent: number,
): AstronomicalTelemetry | null {
  const body = bodies[name];
  const sun = bodies.Sun;
  if (!body) return null;
  const radiusKm = ASTRONOMICAL_RADII_KM[name] ?? body.physical_radius_km;
  const distanceKm = body.distance_km;
  const angularDiameterDeg = body.angular_diameter_deg;
  const angularDiameterArcsec = body.angular_diameter_arcsec;
  const AU_KM = 149597870.7;
  const sunDistanceKm = sun?.distance_km ?? AU_KM;
  const separationCos = sun && body
    ? clamp(
        body.direction_enu[0] * sun.direction_enu[0] +
        body.direction_enu[1] * sun.direction_enu[1] +
        body.direction_enu[2] * sun.direction_enu[2], -1, 1,
      )
    : 1;
  const elongationDeg = CesiumMath.toDegrees(Math.acos(separationCos));
  const observerToSunKm = sunDistanceKm;
  const observerToBodyKm = distanceKm;
  const sunBodyDistanceKm = Math.sqrt(Math.max(0,
    observerToSunKm ** 2 + observerToBodyKm ** 2 - 2 * observerToSunKm * observerToBodyKm * separationCos,
  ));
  let illumination = 100;
  let magnitude: number | null = null;
  let phaseName = 'FULL PHASE';

  if (name === 'Sun') {
    const coverage = clamp(sunCoveragePercent, 0, 100);
    const flux = Math.max(1 - coverage / 100, 0.00001);
    magnitude = -26.74 - 2.5 * Math.log10(flux);
    phaseName = coverage > 0 ? `ECLIPSE · ${coverage.toFixed(2)}% COVERED` : 'G2V MAIN-SEQUENCE STAR';
  } else {
    const phaseCos = name === 'Moon' ? separationCos :
      (observerToBodyKm ** 2 + sunBodyDistanceKm ** 2 - observerToSunKm ** 2) /
      Math.max(2 * observerToBodyKm * sunBodyDistanceKm, 1e-12);
    illumination = name === 'Moon'
      ? clamp((1 - separationCos) * 50, 0, 100)
      : clamp((1 + phaseCos) * 50, 0, 100);
    if (name === 'Moon') {
      const phaseFlux = Math.max((1 - separationCos) / 2, 0.001);
      magnitude = -12.74 + 5 * Math.log10(distanceKm / 384400) - 2.5 * Math.log10(phaseFlux);
    } else {
      const v10 = ASTRONOMICAL_V10_MAGNITUDES[name];
      if (Number.isFinite(v10)) {
        const deltaAu = distanceKm / AU_KM;
        const rAu = sunBodyDistanceKm / AU_KM;
        magnitude = v10 + 5 * Math.log10(Math.max(deltaAu * rAu, 1e-12));
      }
    }
    phaseName = illumination >= 99 ? 'FULL / NEAR FULL' : illumination <= 1 ? 'NEW / NEAR NEW' :
      illumination < 50 ? 'CRESCENT / GIBBOUS' : 'GIBBOUS / CRESCENT';
  }

  return {
    name,
    classification: name === 'Sun' ? 'G2V STAR' : name === 'Moon' ? 'NATURAL SATELLITE' : 'PLANET',
    distanceKm,
    distanceAu: distanceKm / AU_KM,
    lightMinutes: distanceKm * 1000 / 299792458 / 60,
    angularDiameterDeg,
    angularDiameterArcsec,
    magnitude,
    altitudeDeg: body.altitude_deg,
    azimuthDeg: body.azimuth_deg,
    illuminationPercent: illumination,
    elongationDeg,
    phaseName,
    radiusKm,
  };
}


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
  { id: 'settings', label: 'Settings / Performance', icon: '⚙' },
  { id: 'weather', label: 'Weather Conditions', icon: '☁' },
  { id: 'map', label: '2D Eclipse Path Map', icon: '▱' },
  { id: 'help', label: 'Help / Search', icon: '?' },
  { id: 'bookmarks', label: 'Locations / Bookmarks', icon: '☆' },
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

type VideoExportMode = 'timelapse' | 'live';
type VideoExportFormat = 'auto' | 'webm' | 'mp4';
type ScreenshotFormat = 'png' | 'jpeg' | 'webp';
type VideoExportSession = {
  viewer: Viewer;
  mode: VideoExportMode;
  recorder: MediaRecorder;
  stream: MediaStream;
  canvas: HTMLCanvasElement;
  context: CanvasRenderingContext2D;
  chunks: Blob[];
  startTime: Date;
  stopTime: Date | null;
  previousResolutionScale: number;
  previousClockMultiplier: number;
  previousClockShouldAnimate: boolean;
  previousClockTime: JulianDate;
  previousDroneEntityShow: boolean;
  previousDroneModelShow: boolean;
  lastUiUpdate: number;
  finalized: boolean;
  completedNaturally: boolean;
  removePostRender: (() => void) | null;
};

function videoExportUtcFields(value: Date): { date: string; time: string } {
  const year = value.getUTCFullYear();
  const yearText = year >= 0 && year <= 9999
    ? String(year).padStart(4, '0')
    : `${year < 0 ? '-' : '+'}${String(Math.abs(year)).padStart(6, '0')}`;
  const month = String(value.getUTCMonth() + 1).padStart(2, '0');
  const day = String(value.getUTCDate()).padStart(2, '0');
  const hour = String(value.getUTCHours()).padStart(2, '0');
  const minute = String(value.getUTCMinutes()).padStart(2, '0');
  const second = String(value.getUTCSeconds()).padStart(2, '0');
  return { date: `${yearText}-${month}-${day}`, time: `${hour}:${minute}:${second}` };
}

function parseVideoExportUtc(dateValue: string, timeValue: string): Date | null {
  if (!/^(?:\d{4}|[+-]\d{6})-\d{2}-\d{2}$/.test(dateValue) || !/^\d{2}:\d{2}:\d{2}$/.test(timeValue)) return null;
  const parsed = new Date(`${dateValue}T${timeValue}Z`);
  if (Number.isNaN(parsed.getTime())) return null;
  const year = parsed.getUTCFullYear();
  if (year < -13000 || year > 17000) return null;
  const fields = videoExportUtcFields(parsed);
  return fields.date === dateValue && fields.time === timeValue ? parsed : null;
}

function supportedVideoMimeType(format: VideoExportFormat): string | null {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') return null;
  const candidates: Record<VideoExportFormat, string[]> = {
    auto: ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm', 'video/mp4;codecs=avc1.42E01E', 'video/mp4'],
    webm: ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'],
    mp4: ['video/mp4;codecs=avc1.42E01E', 'video/mp4'],
  };
  return candidates[format].find((candidate) => MediaRecorder.isTypeSupported(candidate)) ?? null;
}

function downloadVideoExportBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = fileName;
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

function drawVideoExportFrame(
  context: CanvasRenderingContext2D,
  source: HTMLCanvasElement,
  width: number,
  height: number,
): void {
  context.fillStyle = '#07111b';
  context.fillRect(0, 0, width, height);
  if (source.width < 1 || source.height < 1) return;
  // Fit without distortion. Non-16:9 browser windows receive subtle letterboxing.
  const scale = Math.min(width / source.width, height / source.height);
  const drawWidth = source.width * scale;
  const drawHeight = source.height * scale;
  context.imageSmoothingEnabled = true;
  context.imageSmoothingQuality = 'high';
  context.drawImage(source, (width - drawWidth) / 2, (height - drawHeight) / 2, drawWidth, drawHeight);
}

function waitForVideoExportRender(viewer: Viewer, onRendered?: () => void): Promise<void> {
  return new Promise((resolve, reject) => {
    let completed = false;
    let removeListener: (() => void) | undefined;
    let timeoutId = 0;
    const cleanup = () => {
      if (removeListener) removeListener();
      window.clearTimeout(timeoutId);
    };
    const finish = () => {
      if (completed) return;
      completed = true;
      cleanup();
      try {
        // Copy the WebGL canvas while Cesium is still inside postRender; outside
        // this callback some browsers may already have discarded the drawing buffer.
        onRendered?.();
        resolve();
      } catch (error) {
        reject(error);
      }
    };
    removeListener = viewer.scene.postRender.addEventListener(finish);
    timeoutId = window.setTimeout(() => {
      if (completed) return;
      completed = true;
      cleanup();
      reject(new Error('Timed out waiting for the Cesium scene to render a capture frame.'));
    }, 1800);
    viewer.scene.requestRender();
  });
}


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

function Icon({ name }: { name: 'view' | 'eclipse' | 'play' | 'pause' | 'close' | 'minus' | 'plus' }) {
  const common = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  switch (name) {
    case 'view':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><circle {...common} cx="16" cy="16" r="11"/><path {...common} d="M5 16h22M16 5c4 3 6 7 6 11s-2 8-6 11M16 5c-4 3-6 7-6 11s2 8 6 11"/><path {...common} d="M9 24l14-16" opacity=".55"/></svg>;
    case 'eclipse':
      return <svg viewBox="0 0 32 32" aria-hidden="true"><circle {...common} cx="14" cy="16" r="10"/><circle cx="19" cy="13" r="9" fill="currentColor"/><path {...common} d="M5 27h22"/></svg>;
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

// SOLAR_ECLIPSE_SHADOW_CONES_V1
// SOLAR_SHADOW_GROUND_PROJECTIONS_AND_STYLE_V1
// REALISTIC_SUN_MOON_ANGULAR_DISCS_V3
// REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1
// OVERHEAD_CAMERA_PAN_ZOOM_V1
// OVERHEAD_CLICK_TERRAIN_FIX_V1
type VirtualJoystickProps = {
  side: 'left' | 'right';
  onChange: (x: number, y: number) => void;
};

// VIRTUAL_DRONE_JOYSTICKS_V18: clean, icon-only direction markings; no keyboard-key legends.
// VIRTUAL_JOYSTICKS_MINIMAL_OVERLAY_AND_COMPACT_HUD_V19
function VirtualJoystick({ side, onChange }: VirtualJoystickProps) {
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const activePointerRef = useRef<number | null>(null);

  const updateFromPointer = useCallback((event: ReactPointerEvent<HTMLButtonElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const radiusX = Math.max(1, rect.width * 0.34);
    const radiusY = Math.max(1, rect.height * 0.34);
    let x = (event.clientX - (rect.left + rect.width / 2)) / radiusX;
    let y = (event.clientY - (rect.top + rect.height / 2)) / radiusY;
    const magnitude = Math.hypot(x, y);
    if (magnitude > 1) {
      x /= magnitude;
      y /= magnitude;
    }
    if (Math.hypot(x, y) < 0.045) {
      x = 0;
      y = 0;
    }
    setOffset({ x, y });
    onChange(x, y);
  }, [onChange]);

  const endPointer = useCallback((event: ReactPointerEvent<HTMLButtonElement>) => {
    if (activePointerRef.current !== event.pointerId) return;
    activePointerRef.current = null;
    setOffset({ x: 0, y: 0 });
    onChange(0, 0);
  }, [onChange]);

  useEffect(() => {
    const reset = () => {
      activePointerRef.current = null;
      setOffset({ x: 0, y: 0 });
      onChange(0, 0);
    };
    window.addEventListener('blur', reset);
    return () => {
      window.removeEventListener('blur', reset);
      onChange(0, 0);
    };
  }, [onChange]);

  return (
    <button
      type="button"
      className={`virtual-stick virtual-stick-${side}`}
      aria-label={side === 'left' ? 'Flight movement joystick' : 'Yaw and altitude joystick'}
      onPointerDown={(event) => {
        if (event.pointerType === 'mouse' && event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        activePointerRef.current = event.pointerId;
        try { event.currentTarget.setPointerCapture(event.pointerId); } catch { /* pointer may already be captured by the browser */ }
        updateFromPointer(event);
      }}
      onPointerMove={(event) => {
        if (activePointerRef.current !== event.pointerId) return;
        event.preventDefault();
        event.stopPropagation();
        updateFromPointer(event);
      }}
      onPointerUp={endPointer}
      onPointerCancel={endPointer}
      onLostPointerCapture={endPointer}
      onContextMenu={(event) => event.preventDefault()}
    >
      <span className="virtual-stick-base" aria-hidden="true">
        <i className="virtual-stick-axis virtual-stick-axis-x" />
        <i className="virtual-stick-axis virtual-stick-axis-y" />
        <i className="virtual-stick-direction virtual-stick-direction-up">↑</i>
        <i className="virtual-stick-direction virtual-stick-direction-right">→</i>
        <i className="virtual-stick-direction virtual-stick-direction-down">↓</i>
        <i className="virtual-stick-direction virtual-stick-direction-left">←</i>
        <span
          className="virtual-stick-knob"
          style={{ transform: `translate(calc(-50% + ${offset.x * 34}px), calc(-50% + ${offset.y * 34}px))` }}
        />
      </span>
    </button>
  );
}

// CELESTIAL_LABELS_DEPTH_OCCLUDED_AND_PHOTOREAL_BUILDING_COLLISION_V20
export default function App() {
  const globeHost = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<Viewer | null>(null);
  const eclipsePathDataSourceRef = useRef<GeoJsonDataSource | null>(null);
  const terrainProviderRef = useRef<CesiumTerrainProvider | null>(null);
  const droneEntityRef = useRef<ReturnType<Viewer['entities']['add']> | null>(null);
  const droneModelRigRef = useRef<DroneModelRig | null>(null);
  const droneVisualPitchRef = useRef(0);
  const droneVisualRollRef = useRef(0);
  const droneStateRef = useRef<DroneState | null>(null);
  const cityTeleportRequestIdRef = useRef(0);
  // AUTO_LOCAL_ECLIPSE_CONTACTS_ON_SPAWN_AND_MOVE_V1
  // Debounced observer-local eclipse scan. Position updates arrive several
  // times per second, so only meaningful moves or a changed simulation day
  // trigger a Skyfield request.
  const autoLocalEclipseRef = useRef<{
    timer: number | null;
    requestId: number;
    pending: boolean;
    lastRequestedAt: number;
    lastLatitude: number;
    lastLongitude: number;
    lastDate: string;
    latest: { latitude: number; longitude: number; date: string; elevationM: number };
  }>({
    timer: null,
    requestId: 0,
    pending: false,
    lastRequestedAt: 0,
    lastLatitude: Number.NaN,
    lastLongitude: Number.NaN,
    lastDate: '',
    latest: { latitude: Number.NaN, longitude: Number.NaN, date: '', elevationM: 0 },
  });
  const droneKeysRef = useRef<Set<string>>(new Set());
  const droneJoystickRef = useRef({ leftX: 0, leftY: 0, rightX: 0, rightY: 0 });
  const handleLeftJoystickChange = useCallback((x: number, y: number) => {
    droneJoystickRef.current.leftX = x;
    droneJoystickRef.current.leftY = y;
  }, []);
  const handleRightJoystickChange = useCallback((x: number, y: number) => {
    droneJoystickRef.current.rightX = x;
    droneJoystickRef.current.rightY = y;
  }, []);
  const cameraModeRef = useRef<CameraMode>('ground');
  const orbitalMotionRef = useRef<OrbitalMotion | null>(null);
  const groundCameraDistanceRef = useRef(GROUND_CAMERA_DISTANCE_M);
  const overheadCameraHeightRef = useRef(OVERHEAD_CAMERA_HEIGHT_M);
  // Keep the Cesium camera in one stable launch/teleport ENU frame. Replacing
  // camera.transform every render frame makes its basis chase the drone and can
  // cause visible jitter even when the aircraft's motion is smooth.
  const cameraAnchorTransformRef = useRef<Matrix4 | null>(null);
  const cameraAnchorInverseRef = useRef<Matrix4 | null>(null);
  const droneReferenceElevationRef = useRef(227);
  const droneAltitudeOffsetRef = useRef(DRONE_START_REFERENCE_OFFSET_M);
  const dronePointerRef = useRef({ active: false, dx: 0, dy: 0, lastX: 0, lastY: 0 });
  // OVERHEAD_CAMERA_PAN_ZOOM_V1 · map drag state; separate from flight look.
  const overheadPanRef = useRef({ active: false, lastX: 0, lastY: 0, moved: false, startX: 0, startY: 0, startLatitude: 0, startLongitude: 0 });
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
  // Use the cadence that came with the active payload, not a hard-coded frontend guess.
  const celestialSampleStepSecondsRef = useRef(CELESTIAL_ECEF_SAMPLE_STEP_SECONDS);
  // Keep the previous ephemeris window briefly so a new response cannot snap the rendered sky.
  const celestialPreviousPositionsRef = useRef<Record<string, CelestialBodyPosition> | null>(null);
  const celestialPreviousSampleTimeRef = useRef<JulianDate | null>(null);
  const celestialPreviousSampleStepSecondsRef = useRef(CELESTIAL_ECEF_SAMPLE_STEP_SECONDS);
  const celestialSampleBlendStartRef = useRef(0);
  // Stable mutable buffers read by Cesium's dynamic geometry updater.
  // Never mutate a ConstantPositionProperty every frame: that makes Cesium
  // invalidate static ellipsoid batches and can flash/re-upload textures.
  const celestialRenderPositionsRef = useRef<Record<string, Cartesian3>>({});
  const celestialRenderRadiiRef = useRef<Record<string, Cartesian3>>({});

  // PLANET_AXIAL_ROTATION_PROPERTIES_V2
  // Keep the CallbackProperty objects stable across DE441 refreshes.
  const planetRotationPropertiesRef = useRef<Record<string, CallbackProperty>>({});
  // CELESTIAL_SINGLE_RENDER_WRITER_V5 · one frame snapshot for camera aim and body geometry.
  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});


  // SOLAR_ECLIPSE_SHADOW_CONES_V1
  const solarEclipseShadowRef = useRef<SolarEclipseShadowCones | null>(null);
  const eclipseOpticalEffectsRef = useRef<EclipseOpticalEffects | null>(null);
  const celestialDiscRendererRef = useRef<CelestialDiscRenderer | null>(null);
  const planetaryMeshRendererRef = useRef<PlanetaryMeshRenderer | null>(null);
  // WEATHER_PANEL_VOLUMETRIC_CLOUDS_V1
  const weatherSystemRef = useRef<WeatherSystem | null>(null);
  // SOLAR_SHADOW_DISTINCT_UMBRA_PENUMBRA_ANTUMBRA_V1
  const showUmbraConeRef = useRef(false);
  const showPenumbraConeRef = useRef(false);
  const showAntumbraConeRef = useRef(false);
  // EARTH_UMBRA_PENUMBRA_OVERLAY_CONTROLS_V24
  const showEarthUmbraConeRef = useRef(false);
  const showEarthPenumbraConeRef = useRef(false);
  const showUmbraGroundProjectionRef = useRef(true);
  const showPenumbraGroundProjectionRef = useRef(false);
  const showAntumbraGroundProjectionRef = useRef(false);
  const celestialHorizonDipRef = useRef(0);
  // VIDEO_EXPORT_MENU_V1: capture state is kept outside React renders so the
  // Cesium render loop and MediaRecorder callbacks share one stable session.
  const videoExportRecorderRef = useRef<MediaRecorder | null>(null);
  const videoExportSessionRef = useRef<VideoExportSession | null>(null);
  const videoExportFrameLoopRef = useRef<number | null>(null);
  const videoExportStopRef = useRef<((completedNaturally?: boolean) => void) | null>(null);
  const videoExportHideDroneRef = useRef(false);
  const videoExportTimelapseLockRef = useRef(false);
  // SIMULATOR_EXIT_MENU_V1 · freeze the simulation while the exit screen is active.
  const exitScreenOpenRef = useRef(false);
  const exitClockSnapshotRef = useRef<{ multiplier: number; shouldAnimate: boolean } | null>(null);

  const [simulatorSettings, setSimulatorSettings] = useState<SimulatorSettings>(() => loadSimulatorSettings());
  const simulatorSettingsRef = useRef<SimulatorSettings>(simulatorSettings);
  const mouseSensitivityRef = useRef(simulatorSettings.mouseSensitivity);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsDraft, setSettingsDraft] = useState<SimulatorSettings>(simulatorSettings);
  const [settingsShowToken, setSettingsShowToken] = useState(false);
  const [settingsMessage, setSettingsMessage] = useState('');
  const [settingsCreditsOpen, setSettingsCreditsOpen] = useState(false);
  const [settingsLocationPickerOpen, setSettingsLocationPickerOpen] = useState(false);
  // HELP_SEARCH_WEB_V1
  const [helpSearchOpen, setHelpSearchOpen] = useState(false);
  // ECLIPSE_SIMULATOR_SETTINGS_V2_LOCATION_AND_CREDITS

  const [date, setDate] = useState(INITIAL_DATE);
  const [latitude, setLatitude] = useState(String(simulatorSettings.startLatitude));
  const [longitude, setLongitude] = useState(String(simulatorSettings.startLongitude));
  const [elevation, setElevation] = useState('227');
  const [hour, setHour] = useState(INITIAL_HOUR);
  const [minute, setMinute] = useState(INITIAL_MINUTE);
  const [language, setLanguage] = useState<'English' | 'Romana'>('English');

  const [cameraMode, setCameraMode] = useState<CameraMode>('ground');
  const [cameraPerspectivesOpen, setCameraPerspectivesOpen] = useState(false);
  const [playing, setPlaying] = useState(false);
  // WEATHER_PANEL_VOLUMETRIC_CLOUDS_V1
  const [weatherOpen, setWeatherOpen] = useState(false);
  const [weatherSettings, setWeatherSettings] = useState<WeatherSettings>(() => ({ ...DEFAULT_WEATHER_SETTINGS }));
  const [eclipsePanelOpen, setEclipsePanelOpen] = useState(false);
  const [eclipseCalculatorOpen, setEclipseCalculatorOpen] = useState(false);
  const [mainMenuOpen, setMainMenuOpen] = useState(false);
  // SIMULATOR_EXIT_MENU_V1
  const [exitDialogOpen, setExitDialogOpen] = useState(false);
  const [exitScreenOpen, setExitScreenOpen] = useState(false);
  const [exitCloseNotice, setExitCloseNotice] = useState('');
  const [locationPlacementOpen, setLocationPlacementOpen] = useState(false);
  const [bookmarksOpen, setBookmarksOpen] = useState(false); // BOOKMARK_MANAGER_WEB_V1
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
  const [astronomicalTelemetryOpen, setAstronomicalTelemetryOpen] = useState(false);
  const [astronomicalTelemetryBody, setAstronomicalTelemetryBody] = useState<AstronomicalTelemetry | null>(null);
  const [astronomicalTelemetryStatus, setAstronomicalTelemetryStatus] = useState('CLICK A PLANET, THE SUN OR THE MOON');
  const [overlaysPanelOpen, setOverlaysPanelOpen] = useState(false);
  const [showUmbraCone, setShowUmbraCone] = useState(false);
  const [showPenumbraCone, setShowPenumbraCone] = useState(false);
  const [showAntumbraCone, setShowAntumbraCone] = useState(false);
  // Independent Earth-cast shadow volumes for lunar-eclipse visualization.
  const [showEarthUmbraCone, setShowEarthUmbraCone] = useState(false);
  const [showEarthPenumbraCone, setShowEarthPenumbraCone] = useState(false);
  const [showUmbraGroundProjection, setShowUmbraGroundProjection] = useState(true);
  const [showPenumbraGroundProjection, setShowPenumbraGroundProjection] = useState(false);
  const [showAntumbraGroundProjection, setShowAntumbraGroundProjection] = useState(false);
  // SKY_COORDINATE_GRIDS_STELLARIUM_V1
  const [showAzimuthalSkyGrid, setShowAzimuthalSkyGrid] = useState(false);
  const [showEquatorialSkyGrid, setShowEquatorialSkyGrid] = useState(false);
  const showAzimuthalSkyGridRef = useRef(false);
  const showEquatorialSkyGridRef = useRef(false);
  const skyGridOverlayRef = useRef<SkyGridOverlay | null>(null);
  // STELLAR_CATALOG_OVERLAY_V1 · defaults mirror the reference Overlays panel.
  const [showCatalogStars, setShowCatalogStars] = useState(true);
  const [showStarNames, setShowStarNames] = useState(false);
  const [showStarCatalogueIds, setShowStarCatalogueIds] = useState(false);
  const [showConstellationLines, setShowConstellationLines] = useState(true);
  const [showConstellationNames, setShowConstellationNames] = useState(false);
  // STELLAR_SKY_TWINKLE_AND_OCCLUSION_V2
  const [showStarTwinkle, setShowStarTwinkle] = useState(true);
  // CONSTELLATION_ART_OVERLAY_V1
  const [showConstellationArt, setShowConstellationArt] = useState(false);
  const [constellationArtOpacity, setConstellationArtOpacity] = useState(0.72);
  const [constellationArtScale, setConstellationArtScale] = useState(1.0);
  const [constellationArtStatus, setConstellationArtStatus] = useState('NOT LOADED');
  // STELLAR_GLOW_AND_DRAG_DAMPING_V3
  // STAR_GLOW_RANGE_1_TO_500K_AND_MAP_DRAG_3X_V1
  const [starGlowMultiplier, setStarGlowMultiplier] = useState(1000);
  const [starCatalogMessage, setStarCatalogMessage] = useState('LOADING USER STAR CATALOGUE…');
  const showCatalogStarsRef = useRef(true);
  const showStarNamesRef = useRef(false);
  const showStarCatalogueIdsRef = useRef(false);
  const showConstellationLinesRef = useRef(true);
  const showConstellationNamesRef = useRef(false);
  const showStarTwinkleRef = useRef(true);
  const starGlowMultiplierRef = useRef(1000);
  const showConstellationArtRef = useRef(false);
  const constellationArtOpacityRef = useRef(0.72);
  const constellationArtScaleRef = useRef(1.0);
  const constellationArtOverlayRef = useRef<ConstellationArtOverlay | null>(null);
  const starFieldOverlayRef = useRef<StarFieldOverlay | null>(null);
  const starsCsvInputRef = useRef<HTMLInputElement | null>(null);
  const constellationsCsvInputRef = useRef<HTMLInputElement | null>(null);
  const astronomicalTelemetryOpenRef = useRef(false);
  const astronomicalTelemetryTargetRef = useRef<string | null>(null);
  const [localCircumstancesOpen, setLocalCircumstancesOpen] = useState(false);
  const [localCircumstancesLoading, setLocalCircumstancesLoading] = useState(false);
  const [localCircumstancesError, setLocalCircumstancesError] = useState('');
  const [localCircumstancesResult, setLocalCircumstancesResult] = useState<EclipseResult | null>(null);
  // ECLIPSE_TIMELINE_STATE_V57: exact UTC contact instants, represented as UT Julian Days.
  const [eclipseTimeline, setEclipseTimeline] = useState<{
    title: string;
    kind: 'solar' | 'lunar';
    markers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }>;
  } | null>(null);
  const [localObserverSnapshot, setLocalObserverSnapshot] = useState<LocalObserverSnapshot | null>(null);
  const [videoExportOpen, setVideoExportOpen] = useState(false);
  const [videoExportMode, setVideoExportMode] = useState<VideoExportMode>('timelapse');
  const [videoExportStartDate, setVideoExportStartDate] = useState(INITIAL_DATE);
  const [videoExportStartTime, setVideoExportStartTime] = useState('12:00:00');
  const [videoExportStopDate, setVideoExportStopDate] = useState(INITIAL_DATE);
  const [videoExportStopTime, setVideoExportStopTime] = useState('14:00:00');
  const [videoExportLatitude, setVideoExportLatitude] = useState(String(INITIAL_LATITUDE));
  const [videoExportLongitude, setVideoExportLongitude] = useState(String(INITIAL_LONGITUDE));
  const [videoExportAltitude, setVideoExportAltitude] = useState('230');
  const [videoExportTarget, setVideoExportTarget] = useState('Free (None)');
  const [videoExportFov, setVideoExportFov] = useState('90');
  const [videoExportResolution, setVideoExportResolution] = useState<'1920x1080' | '3840x2160'>('1920x1080');
  const [videoExportFps, setVideoExportFps] = useState<'30' | '60'>('60');
  const [videoExportSpeed, setVideoExportSpeed] = useState('60');
  const [videoExportFormat, setVideoExportFormat] = useState<VideoExportFormat>('auto');
  const [videoExportScreenshotFormat, setVideoExportScreenshotFormat] = useState<ScreenshotFormat>('png');
  const [videoExportFileName, setVideoExportFileName] = useState('Eclipsa_Timelapse');
  const [videoExportHideDrone, setVideoExportHideDrone] = useState(true);
  const [videoExportRecording, setVideoExportRecording] = useState(false);
  const [videoExportBusy, setVideoExportBusy] = useState(false);
  const [videoExportProgress, setVideoExportProgress] = useState(0);
  const [videoExportStatus, setVideoExportStatus] = useState('Ready. The export contains the Cesium 3D scene, without HTML menus.');
  const [videoExportError, setVideoExportError] = useState('');

  const [simulationTime, setSimulationTime] = useState('2026-08-12 12:00:00 UTC');
  // HUD_TELEMETRY_AND_DRONE_VISIBILITY_V1
  const [hudFps, setHudFps] = useState(0);
  const [droneTelemetry, setDroneTelemetry] = useState({
    altitude: DRONE_START_REFERENCE_OFFSET_M,
    absoluteAltitude: 233,
    speed: 0,
    verticalSpeed: 0,
    heading: 0,
    latitude: simulatorSettings.startLatitude,
    longitude: simulatorSettings.startLongitude,
  });

  // HUD_REVERSE_GEOCODING_V1
  // Resolve a human-readable locality only after meaningful movement. The
  // 15-second interval keeps requests below four per minute per active client.
  const [hudLocationName, setHudLocationName] = useState('LOCATING…');
  const hudReverseGeocodeRef = useRef<{
    latestLatitude: number;
    latestLongitude: number;
    requestedLatitude: number;
    requestedLongitude: number;
    requestedAt: number;
    requestId: number;
    pending: boolean;
    timer: number | null;
    controller: AbortController | null;
  }>({
    latestLatitude: Number.NaN,
    latestLongitude: Number.NaN,
    requestedLatitude: Number.NaN,
    requestedLongitude: Number.NaN,
    requestedAt: 0,
    requestId: 0,
    pending: false,
    timer: null,
    controller: null,
  });

  useEffect(() => {
    const tracker = hudReverseGeocodeRef.current;
    const latitude = droneTelemetry.latitude;
    const longitude = droneTelemetry.longitude;
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;

    // Keep the latest position while a throttled lookup is waiting to run.
    tracker.latestLatitude = latitude;
    tracker.latestLongitude = longitude;
    if (tracker.pending || tracker.timer !== null) return;

    let delayMs = 0;
    if (tracker.requestedAt > 0) {
      const radians = Math.PI / 180;
      const lat1 = tracker.requestedLatitude * radians;
      const lat2 = latitude * radians;
      const dLat = (latitude - tracker.requestedLatitude) * radians;
      const dLon = (longitude - tracker.requestedLongitude) * radians;
      const haversine = Math.sin(dLat / 2) ** 2 +
        Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
      const movedMeters = 6371008.8 * 2 * Math.atan2(
        Math.sqrt(haversine),
        Math.sqrt(Math.max(0, 1 - haversine)),
      );
      // Do not repeatedly query while hovering inside the same neighbourhood.
      if (movedMeters < 500) return;
      delayMs = Math.max(0, 15_000 - (Date.now() - tracker.requestedAt));
    }

    tracker.timer = window.setTimeout(() => {
      tracker.timer = null;
      if (tracker.pending) return;
      const requestLatitude = tracker.latestLatitude;
      const requestLongitude = tracker.latestLongitude;
      tracker.pending = true;
      tracker.requestedAt = Date.now();
      tracker.requestedLatitude = requestLatitude;
      tracker.requestedLongitude = requestLongitude;
      const requestId = ++tracker.requestId;
      const controller = new AbortController();
      tracker.controller = controller;

      void reverseGeocodeLocation(requestLatitude, requestLongitude, controller.signal)
        .then((result) => {
          if (controller.signal.aborted || tracker.requestId !== requestId) return;
          setHudLocationName(result.found && result.label ? result.label : 'LOCATION UNAVAILABLE');
        })
        .catch((lookupError: unknown) => {
          if (controller.signal.aborted || tracker.requestId !== requestId) return;
          console.warn('[HUD] Reverse geocoding failed:', lookupError);
          setHudLocationName('LOCATION UNAVAILABLE');
        })
        .finally(() => {
          if (tracker.requestId === requestId) {
            tracker.pending = false;
            tracker.controller = null;
          }
        });
    }, delayMs);
  }, [droneTelemetry.latitude, droneTelemetry.longitude]);

  useEffect(() => () => {
    const tracker = hudReverseGeocodeRef.current;
    if (tracker.timer !== null) window.clearTimeout(tracker.timer);
    tracker.controller?.abort();
    tracker.requestId += 1;
  }, []);

  const [result, setResult] = useState<EclipseResult | null>(null);
  // ECLIPSE_PATH_MAP_V1
  const [eclipsePathOpen, setEclipsePathOpen] = useState(false);
  const [eclipsePathLoading, setEclipsePathLoading] = useState(false);
  const [eclipsePathError, setEclipsePathError] = useState('');
  const [eclipsePathData, setEclipsePathData] = useState<Awaited<ReturnType<typeof calculatePath>> | null>(null);
  const [showEclipseBand, setShowEclipseBand] = useState(true);
  const [showEclipseAxis, setShowEclipseAxis] = useState(true);
  const [showEclipsePathOnGlobe, setShowEclipsePathOnGlobe] = useState(false);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [mapNotice, setMapNotice] = useState('');

  // SCENE_NOTICE_AUTO_DISMISS_V62
  // Keep scene notices readable, then dismiss them automatically. A changed
  // notice restarts the timer; cleanup prevents an older timer clearing a newer one.
  useEffect(() => {
    if (!mapNotice) return;
    const noticeTimeout = window.setTimeout(() => setMapNotice(''), 10_000);
    return () => window.clearTimeout(noticeTimeout);
  }, [mapNotice]);
  const [globeReady, setGlobeReady] = useState(false);
  const [imageryStatus, setImageryStatus] = useState('LOADING IMAGERY');
  const [terrainStatus, setTerrainStatus] = useState('LOADING TERRAIN');

  // AUTO_LOCAL_ECLIPSE_CONTACTS_ON_SPAWN_AND_MOVE_V1
  // Calculate the local solar contacts automatically at startup, after a
  // meaningful observer move/teleport, or when the simulation crosses to a
  // different day. The backend scans +/-12 hours around UTC noon, covering
  // the selected UTC calendar day without requiring the user to open the
  // eclipse calculator.
  useEffect(() => {
    if (!globeReady) return;

    const tracker = autoLocalEclipseRef.current;
    const currentLatitude = droneTelemetry.latitude;
    const currentLongitude = droneTelemetry.longitude;
    const currentDate = (simulationTime.split(/\s+/)[0] ?? '').trim();
    const dateMatch = /^([+-]?\d{1,6})-(\d{2})-(\d{2})$/.exec(currentDate);

    tracker.latest = {
      latitude: currentLatitude,
      longitude: currentLongitude,
      date: currentDate,
      elevationM: Number.isFinite(droneTelemetry.absoluteAltitude) ? droneTelemetry.absoluteAltitude : 0,
    };

    if (
      !Number.isFinite(currentLatitude) || currentLatitude < -90 || currentLatitude > 90 ||
      !Number.isFinite(currentLongitude) || currentLongitude < -180 || currentLongitude > 180 ||
      !dateMatch
    ) return;

    const year = Number(dateMatch[1]);
    const month = Number(dateMatch[2]);
    const day = Number(dateMatch[3]);
    if (!Number.isInteger(year) || month < 1 || month > 12 || day < 1 || day > 31) return;

    const distanceMeters = (lat1: number, lon1: number, lat2: number, lon2: number) => {
      const radians = Math.PI / 180;
      const phi1 = lat1 * radians;
      const phi2 = lat2 * radians;
      const deltaPhi = (lat2 - lat1) * radians;
      const deltaLambda = (lon2 - lon1) * radians;
      const a = Math.sin(deltaPhi / 2) ** 2 +
        Math.cos(phi1) * Math.cos(phi2) * Math.sin(deltaLambda / 2) ** 2;
      return 6_371_008.8 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
    };

    const dateChanged = tracker.lastDate !== currentDate;
    const movedMeters = Number.isFinite(tracker.lastLatitude) && Number.isFinite(tracker.lastLongitude)
      ? distanceMeters(tracker.lastLatitude, tracker.lastLongitude, currentLatitude, currentLongitude)
      : Number.POSITIVE_INFINITY;

    // Ignore normal telemetry refreshes. A 2.5 km move is enough to refresh
    // local contacts; a 12-second cooldown prevents repeated calls while flying.
    if (!dateChanged && movedMeters < 2_500) return;
    if (tracker.pending || tracker.timer !== null) return;

    const observerTeleported = movedMeters > 10_000;
    const cooldownMs = tracker.lastRequestedAt > 0
      ? Math.max(0, 12_000 - (Date.now() - tracker.lastRequestedAt))
      : 0;
    // Large location jumps (city search / observer placement) recalculate
    // promptly; continuous joystick flight remains rate-limited.
    const delayMs = dateChanged || tracker.lastRequestedAt === 0 || observerTeleported
      ? 700
      : Math.max(700, cooldownMs);

    tracker.timer = window.setTimeout(() => {
      tracker.timer = null;
      if (tracker.pending) return;

      const request = { ...tracker.latest };
      const requestMatch = /^([+-]?\d{1,6})-(\d{2})-(\d{2})$/.exec(request.date);
      if (!requestMatch) return;

      tracker.pending = true;
      const requestId = ++tracker.requestId;
      tracker.lastRequestedAt = Date.now();
      tracker.lastLatitude = request.latitude;
      tracker.lastLongitude = request.longitude;
      tracker.lastDate = request.date;

      void calculateLocal({
        date: request.date,
        latitude: request.latitude,
        longitude: request.longitude,
        elevation_m: request.elevationM,
        hour: 12,
        minute: 0,
        second: 0,
        language: 'English',
      }).then((localResult) => {
        if (tracker.requestId !== requestId) return;

        // Discard a result if the drone moved to another area while the
        // request was in flight. The next telemetry update will schedule
        // a fresh calculation for the new observer position.
        const movedDuringRequest = distanceMeters(
          request.latitude,
          request.longitude,
          tracker.latest.latitude,
          tracker.latest.longitude,
        );
        if (tracker.latest.date !== request.date || movedDuringRequest > 2_500) return;

        if (!localResult.eclipse_visible) {
          // Do not erase a catalogue-selected lunar contact timeline.
          setEclipseTimeline((current) => current?.kind === 'lunar' ? current : null);
          return;
        }

        const markers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }> = [];
        const addMarker = (key: string, label: string, instant: string | null | undefined) => {
          const julianDayUt = eclipseIsoUtcToJulianDay(instant);
          if (julianDayUt === null || !Number.isFinite(julianDayUt)) return;
          markers.push({
            key,
            label,
            utcLabel: formatEclipseTimelineUtc(julianDayUt),
            julianDayUt,
          });
        };

        addMarker('C1', 'Partial phase begins', localResult.contacts_utc?.C1);
        addMarker('C2', 'Central phase begins', localResult.contacts_utc?.C2);
        addMarker('MAX', 'Greatest eclipse', localResult.maximum_utc);
        addMarker('C3', 'Central phase ends', localResult.contacts_utc?.C3);
        addMarker('C4', 'Partial phase ends', localResult.contacts_utc?.C4);
        markers.sort((a, b) => a.julianDayUt - b.julianDayUt);

        setEclipseTimeline(markers.length > 1
          ? { title: 'LOCAL SOLAR ECLIPSE CONTACTS', kind: 'solar', markers }
          : null);
      }).catch((calculationError: unknown) => {
        console.warn('[Auto eclipse contacts] Local calculation failed:', calculationError);
      }).finally(() => {
        if (tracker.requestId === requestId) tracker.pending = false;
      });
    }, delayMs);
  }, [
    globeReady,
    droneTelemetry.latitude,
    droneTelemetry.longitude,
    droneTelemetry.absoluteAltitude,
    simulationTime,
  ]);

  useEffect(() => () => {
    const tracker = autoLocalEclipseRef.current;
    if (tracker.timer !== null) window.clearTimeout(tracker.timer);
    tracker.requestId += 1;
    tracker.pending = false;
  }, []);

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
    const calendarParts = dateToJulianCalendarParts(instant);
    setSimulationTime(formatCalendarDateTime(instant));
    setDate(calendarParts.year >= 1 && calendarParts.year <= 9999 ? formatCalendarDate(calendarParts) : '');
    setHour(String(calendarParts.hour));
    setMinute(String(calendarParts.minute));
    setDayInput(String(calendarParts.day).padStart(2, '0'));
    setMonthInput(String(calendarParts.month).padStart(2, '0'));
    setYearInput(String(calendarParts.year));
    setCalendarMonth(calendarParts.month - 1);
    setCalendarYear(calendarParts.year);
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    formatClockFields(instant, longitude);
    viewer.scene.requestRender();
    return true;
  }, [formatClockFields, droneTelemetry.longitude]);

  const getCurrentViewerDate = useCallback(() => {
    const viewer = viewerRef.current;
    return viewer && !viewer.isDestroyed() ? cesiumJulianDateToDate(viewer.clock.currentTime) : null;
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
    const gregorian = year > 1582 ||
      (year === 1582 && (month > 10 || (month === 10 && day >= 15)));
    const leap = gregorian
      ? year % 400 === 0 || (year % 4 === 0 && year % 100 !== 0)
      : year % 4 === 0;
    const daysInMonth = validMonth ? [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1] : 0;
    if (!validYear || !validMonth || !Number.isInteger(day) || day < 1 || day > daysInMonth) {
      setTimeError('Enter a valid day, month and year.');
      return;
    }
    const utcHour = Number(timeUtcHour);
    const utcMinute = Number(timeUtcMinute);
    const utcSecond = Number(timeUtcSecond);
    if (![utcHour, utcMinute, utcSecond].every(Number.isInteger) || utcHour < 0 || utcHour > 23 || utcMinute < 0 || utcMinute > 59 || utcSecond < 0 || utcSecond > 59) {
      setTimeError('Enter a valid UTC time (HH:MM:SS).');
      return;
    }
    const decimalHour = utcHour + utcMinute / 60 + utcSecond / 3600;
    const julianDay = calendarDateToJulianDay(year, month, day, decimalHour);
    const utcInstant = new Date((julianDay - 2_440_587.5) * 86_400_000);
    if (Number.isNaN(utcInstant.getTime())) {
      setTimeError('The selected date is outside the supported simulation range.');
      return;
    }
    setTimeError('');
    setViewerInstant(utcInstant, true);
  }, [yearInput, monthInput, dayInput, timeUtcHour, timeUtcMinute, timeUtcSecond, setViewerInstant]);

  const changeTimeOfDay = useCallback((source: 'utc' | 'solar') => {
    const target = source === 'utc' ? getUtcTime() : getLocalSolarTime();
    if (!target) {
      setTimeError(source === 'utc' ? 'Enter a valid UTC time (HH:MM:SS).' : 'Enter a valid solar time (HH:MM:SS).');
      return;
    }
    setTimeError('');
    setViewerInstant(target, true);
  }, [getUtcTime, getLocalSolarTime, setViewerInstant]);

  // TIME_CONTROL_TOP_VIEW_SHADOWS_AND_HIGH_RATE_CELESTIAL_WINDOW_V12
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
    const magnitude = Math.min(MAX_TIME_MULTIPLIER, requestedMagnitude);
    if (requestedMagnitude > MAX_TIME_MULTIPLIER) {
      setTimeError(`Maximum astronomical playback is ${MAX_TIME_MULTIPLIER.toLocaleString('en-US')}×.`);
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
    const next = Math.min(MAX_TIME_MULTIPLIER, Math.max(0.01, current * factor));
    setTimeSpeedInput(String(next));
    if (timeDirection !== 'pause') setClockSpeed(timeDirection, next);
  }, [timeSpeedInput, timeDirection, setClockSpeed]);

  const openTimeControl = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setTimeError('The astronomical clock is not ready yet.');
      return;
    }
    const instant = cesiumJulianDateToDate(viewer.clock.currentTime);
    const calendarParts = dateToJulianCalendarParts(instant);
    const longitude = droneStateRef.current?.longitude ?? droneTelemetry.longitude;
    formatClockFields(instant, longitude);
    setDayInput(String(calendarParts.day).padStart(2, '0'));
    setMonthInput(String(calendarParts.month).padStart(2, '0'));
    setYearInput(String(calendarParts.year));
    setCalendarMonth(calendarParts.month - 1);
    setCalendarYear(calendarParts.year);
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
    // TOP_VIEW_NO_CELESTIAL_PICK_OR_TRACK_V26: Top View is map-only; do not
    // allow a panel/dropdown action to re-enable a celestial camera lock.
    if (cameraModeRef.current === 'overhead' && target !== 'Free (None)') {
      setOpticsError('Celestial tracking is disabled in Top View. Switch to a drone camera perspective to select a target.');
      return;
    }
    const allowed = ['Free (None)', 'Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune'];
    if (!allowed.includes(target)) {
      setOpticsError('Only the Sun, Moon and eight planets are available.');
      return;
    }
    if (target === 'Free (None)') {
      opticsTargetRef.current = target;
      setOpticsTarget(target);
      setOpticsBodyInfo(null);
      setOpticsError('');
      restoreOpticsCamera();
      setOpticsMessage('Free view selected. Celestial bodies remain placed from DE441.');
      return;
    }

    // Validate every dependency before mutating the active target. This
    // prevents a failed selection from leaving the camera locked to a name
    // for which no valid current ephemeris sample exists.
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setOpticsError('The 3D camera is not ready yet.');
      return;
    }
    const body = celestialPositionsRef.current[target];
    if (!body || !Array.isArray(body.direction_enu) || body.direction_enu.length !== 3 ||
        !body.direction_enu.every(Number.isFinite)) {
      setOpticsError(`No valid DE441 direction is available for ${target} yet. Wait for the next ephemeris update.`);
      return;
    }
    if (!opticsModeRef.current && !saveOpticsCamera()) {
      setOpticsError('The camera pose could not be saved; the target was not changed.');
      return;
    }

    // Commit the new target atomically after validation. If already
    // tracking, retain the original free-camera pose but switch target now.
    opticsTargetRef.current = target;
    setOpticsTarget(target);
    opticsModeRef.current = true;
    setOpticsBodyInfo(body);
    setOpticsError('');
    setOpticsMessage(`Tracking ${target} with the live DE441 apparent position.`);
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
      setOpticsError(`No DE441 distance is available for ${target} yet. Wait for the ephemeris update.`);
      return;
    }
    if (!(body.angular_diameter_deg > 0) || !Number.isFinite(body.angular_diameter_deg)) {
      setOpticsError(`DE441 returned an invalid angular diameter for ${target}.`);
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
      `${target} fitted to ${fit === 'width' ? 'width' : 'height'} using its DE441 topocentric angular diameter (${body.angular_diameter_arcsec.toFixed(3)} arcsec).`,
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
    // The panel is only a control surface. Keep the selected DE441 target locked.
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
    setOpticsMessage('Live topocentric tracking · DE441 ephemerides · true physical radii and distances.');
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



  const openVideoExport = useCallback(() => {
    const viewer = viewerRef.current;
    const now = viewer && !viewer.isDestroyed() ? cesiumJulianDateToDate(viewer.clock.currentTime) : new Date();
    const end = new Date(now.getTime() + 2 * 60 * 60 * 1000);
    const startFields = videoExportUtcFields(now);
    const stopFields = videoExportUtcFields(end);
    const observer = droneStateRef.current;
    setVideoExportStartDate(startFields.date);
    setVideoExportStartTime(startFields.time);
    setVideoExportStopDate(stopFields.date);
    setVideoExportStopTime(stopFields.time);
    setVideoExportLatitude((observer?.latitude ?? droneTelemetry.latitude).toFixed(5));
    setVideoExportLongitude((observer?.longitude ?? droneTelemetry.longitude).toFixed(5));
    setVideoExportAltitude((observer?.altitude ?? droneTelemetry.absoluteAltitude).toFixed(1));
    setVideoExportTarget(opticsTargetRef.current);
    const frustum = viewer?.camera.frustum;
    if (frustum && 'fov' in frustum && typeof frustum.fov === 'number') {
      setVideoExportFov(String(CesiumMath.toDegrees(frustum.fov)));
    } else {
      setVideoExportFov(String(opticsFovRef.current));
    }
    setVideoExportProgress(0);
    setVideoExportError('');
    setVideoExportStatus('Ready. Choose a UTC interval for a timelapse, or Live for a manual recording.');
    setVideoExportOpen(true);
    setMainMenuOpen(false);
    setTimeControlOpen(false);
    setEclipsePanelOpen(false);
    setEclipseCalculatorOpen(false);
    setLocalCircumstancesOpen(false);
    opticsOpenRef.current = false;
    setOpticsOpen(false);
    setActiveMainMenuEntry('export');
  }, [droneTelemetry.latitude, droneTelemetry.longitude, droneTelemetry.absoluteAltitude]);

  // ECLIPSE_PATH_MAP_V1: request global path from the same Skyfield engine.
  const loadEclipsePathForCurrentTime = useCallback(async () => {
    const viewer = viewerRef.current;
    const instant = viewer && !viewer.isDestroyed()
      ? cesiumJulianDateToDate(viewer.clock.currentTime)
      : new Date(`${date}T${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00Z`);
    if (Number.isNaN(instant.getTime())) {
      setEclipsePathError('The simulation clock does not contain a valid date/time.');
      return;
    }
    const calendarParts = dateToJulianCalendarParts(instant);
    const dateValue = formatCalendarDate(calendarParts);
    setEclipsePathLoading(true);
    setEclipsePathError('');
    setEclipsePathData(null);
    const previousSource = eclipsePathDataSourceRef.current;
    if (previousSource && viewer && !viewer.isDestroyed()) viewer.dataSources.remove(previousSource, true);
    eclipsePathDataSourceRef.current = null;
    setShowEclipsePathOnGlobe(false);
    try {
      const path = await calculatePath({
        date: dateValue,
        hour: calendarParts.hour,
        minute: calendarParts.minute,
        second: calendarParts.second + instant.getUTCMilliseconds() / 1000,
      });
      setEclipsePathData(path);
      if (!path.features.length && path.properties?.message) setEclipsePathError(String(path.properties.message));
    } catch (error) {
      setEclipsePathError(errorMessage(error));
    } finally {
      setEclipsePathLoading(false);
    }
  }, [date, hour, minute]);

  const applyEclipsePathToGlobe = useCallback(async (enabled: boolean) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setEclipsePathError('Cesium globe is not ready yet.');
      return;
    }
    if (!enabled) {
      const existing = eclipsePathDataSourceRef.current;
      if (existing) viewer.dataSources.remove(existing, true);
      eclipsePathDataSourceRef.current = null;
      setShowEclipsePathOnGlobe(false);
      return;
    }
    if (!eclipsePathData || !eclipsePathData.features.length) {
      setEclipsePathError('No central totality/annularity band is available for this date. Calculate a valid eclipse path first.');
      return;
    }
    const selected = {
      type: 'FeatureCollection',
      features: eclipsePathData.features.filter((feature) => {
        const kind = String(feature.properties?.kind ?? '');
        return (kind === 'central_shadow_band' && showEclipseBand) || (kind === 'central_shadow_axis' && showEclipseAxis);
      }),
    };
    const old = eclipsePathDataSourceRef.current;
    if (old) viewer.dataSources.remove(old, true);
    eclipsePathDataSourceRef.current = null;
    if (!selected.features.length) {
      setShowEclipsePathOnGlobe(false);
      setEclipsePathError('Choose the band or centreline before displaying it on Cesium.');
      return;
    }
    try {
      const source = await GeoJsonDataSource.load(selected as unknown as object, {
        clampToGround: true,
        stroke: Color.fromCssColorString('#ff3b35'),
        strokeWidth: 3,
        fill: Color.fromCssColorString('#ff3030').withAlpha(0.30),
        markerSize: 0,
      });
      if (viewer.isDestroyed()) return;
      // Show the 3D corridor only from map/orbital camera modes.
      source.show = ['overhead', 'leo', 'geo'].includes(cameraModeRef.current);
      await viewer.dataSources.add(source);
      eclipsePathDataSourceRef.current = source;
      setShowEclipsePathOnGlobe(true);
      viewer.scene.requestRender();
      setEclipsePathError('');
    } catch (error) {
      setEclipsePathError(`Could not add the eclipse corridor to Cesium: ${errorMessage(error)}`);
    }
  }, [eclipsePathData, showEclipseBand, showEclipseAxis]);

  // ECLIPSE_PATH_CAMERA_VISIBILITY_MODES_V1
  // The surface corridor is visible only in TOP VIEW / SATELLITE, LEO and GEO.
  // Ground, FPV and cinematic Orbit hide it so the clamped polygon cannot tint
  // the entire near-field terrain view. The 2D path map is unaffected.
  useEffect(() => {
    const source = eclipsePathDataSourceRef.current;
    const viewer = viewerRef.current;
    if (!source || !viewer || viewer.isDestroyed()) return;

    const allowed = cameraMode === 'overhead' || cameraMode === 'leo' || cameraMode === 'geo';
    source.show = allowed;
    viewer.scene.requestRender();
  }, [cameraMode, showEclipsePathOnGlobe]);

  // BOOKMARK_MANAGER_WEB_V1: capture and restore a complete astronomical observation frame.
  const getCurrentBookmarkData = useCallback((): BookmarkCurrentData | null => {
    const viewer = viewerRef.current;
    const state = droneStateRef.current;
    if (!viewer || viewer.isDestroyed() || !state) return null;
    return {
      dateTimeUtc: cesiumJulianDateToDate(viewer.clock.currentTime).toISOString(),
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
    solarEclipseShadowRef.current?.setTopViewEnabled(false);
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

  // SIMULATOR_EXIT_MENU_V1
  const requestExitApplication = useCallback(() => {
    setMainMenuOpen(false);
    setExitCloseNotice('');
    setExitDialogOpen(true);
  }, []);

  const confirmExitApplication = useCallback(() => {
    const currentViewer = viewerRef.current;
    if (currentViewer && !currentViewer.isDestroyed()) {
      exitClockSnapshotRef.current = {
        multiplier: currentViewer.clock.multiplier,
        shouldAnimate: currentViewer.clock.shouldAnimate,
      };
      currentViewer.clock.multiplier = 0;
      currentViewer.clock.shouldAnimate = false;
      currentViewer.scene.requestRender();
    }

    // Stop physical movement/input but keep the observation state available for Return.
    const state = droneStateRef.current;
    if (state) {
      state.velocityEast = 0;
      state.velocityNorth = 0;
      state.velocityUp = 0;
    }
    droneKeysRef.current.clear();
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;
    clockPlayingRef.current = false;
    setPlaying(false);
    setTimeDirection('pause');

    // Do not leave an in-progress capture running behind the exit screen.
    if (videoExportSessionRef.current) videoExportStopRef.current?.(false);

    exitScreenOpenRef.current = true;
    setExitDialogOpen(false);
    setMainMenuOpen(false);

    // SIMULATOR_EXIT_MENU_V1_2: try to close the current tab as soon as the user confirms.
    // Browsers usually block this when the user opened the URL manually.
    try {
      window.close();
    } catch (closeError) {
      console.debug('[Exit] Browser prevented automatic tab closing.', closeError);
    }
    window.setTimeout(() => {
      if (!window.closed) {
        setExitCloseNotice('Browserul a blocat închiderea automată a filei. O poți închide manual din bara browserului.');
        setExitScreenOpen(true);
      }
    }, 250);
  }, []);

  const returnToSimulator = useCallback(() => {
    exitScreenOpenRef.current = false;
    droneKeysRef.current.clear();
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;

    const currentViewer = viewerRef.current;
    const previousClock = exitClockSnapshotRef.current;
    if (currentViewer && !currentViewer.isDestroyed() && previousClock) {
      currentViewer.clock.multiplier = previousClock.multiplier;
      currentViewer.clock.shouldAnimate = previousClock.shouldAnimate;
      const resumed = previousClock.shouldAnimate && previousClock.multiplier !== 0;
      clockPlayingRef.current = resumed;
      setPlaying(resumed);
      setTimeDirection(resumed
        ? (previousClock.multiplier < 0 ? 'reverse' : 'forward')
        : 'pause');
      currentViewer.scene.requestRender();
    }
    exitClockSnapshotRef.current = null;
    setExitScreenOpen(false);
    setExitCloseNotice('');
  }, []);

  const tryCloseBrowserTab = useCallback(() => {
    try {
      // Browsers allow this only when the current tab/window was script-opened.
      window.close();
    } catch (closeError) {
      console.debug('[Exit] Browser prevented automatic tab closing.', closeError);
    }
    setExitCloseNotice('Browserul nu a permis închiderea automată a acestei file. O poți închide manual din bara browserului.');
  }, []);

  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {
    setActiveMainMenuEntry(entry.id);
    setMainMenuOpen(false);
    if (entry.id !== 'weather') setWeatherOpen(false);
    if (entry.id === 'overlays') {
      setOverlaysPanelOpen(true);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setEclipsePathOpen(false);
      setSettingsOpen(false);
      setBookmarksOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      return;
    }
    if (entry.id === 'weather') {
      setWeatherOpen(true);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setEclipsePathOpen(false);
      setSettingsOpen(false);
      setSettingsCreditsOpen(false);
      setSettingsLocationPickerOpen(false);
      setBookmarksOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      setHelpSearchOpen(false);
      return;
    }

    setOverlaysPanelOpen(false);
    // LOCATION_PLACEMENT_MENU_FIX_V1
    // Reuse the already implemented LocationPlacement component and handler.
    if (entry.id === 'location') {
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocalCircumstancesOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setSettingsOpen(false);
      setSettingsLocationPickerOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      setLocationPlacementOpen(true);
      setMapNotice('');
      return;
    }

    if (entry.id === 'help') {
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setSettingsOpen(false);
      setSettingsLocationPickerOpen(false);
      setSettingsCreditsOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setLocalCircumstancesOpen(false);
      setEclipsePathOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      setHelpSearchOpen(true);
      return;
    }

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
    if (entry.id === 'export') {
      openVideoExport();
      return;
    }
    if (entry.id === 'map') {
      setEclipsePathOpen(true);
      setEclipsePathError('');
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setSettingsOpen(false);
      setSettingsLocationPickerOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      void loadEclipsePathForCurrentTime();
      return;
    }

    if (entry.id === 'settings') {
      setSettingsDraft(simulatorSettingsRef.current);
      setSettingsMessage('');
      setSettingsCreditsOpen(false);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setSettingsOpen(true);
      return;
    }
    if (entry.id === 'camera') {
      setCameraPerspectivesOpen(true);
      setMainMenuOpen(false);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      return;
    }

    if (entry.id === 'live') {
      astronomicalTelemetryOpenRef.current = true;
      setAstronomicalTelemetryOpen(true);
      if (!astronomicalTelemetryTargetRef.current) {
        setAstronomicalTelemetryStatus('CLICK A PLANET, THE SUN OR THE MOON');
      }
      setMainMenuOpen(false);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      return;
    }

    if (entry.id === 'bookmarks') {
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

    if (entry.id === 'exit') {
      requestExitApplication();
      return;
    }
    setMapNotice(`${entry.label} is listed in the original simulator menu. Its dedicated web controls have not been ported yet.`);
  }, [openTimeControl, openOptics, openVideoExport, loadEclipsePathForCurrentTime, requestExitApplication]);

  const refreshLocalCircumstances = useCallback(async () => {
    setLocalCircumstancesLoading(true);
    setLocalCircumstancesError('');
    setLocalCircumstancesResult(null);
    try {
      const viewer = viewerRef.current;
      const now = viewer && !viewer.isDestroyed()
        ? cesiumJulianDateToDate(viewer.clock.currentTime)
        : new Date(`${date}T${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00Z`);
      if (Number.isNaN(now.getTime())) throw new Error('The simulation clock does not contain a valid UTC date/time.');

      // Read the current drone observer pose only. Do not write to the drone state,
      // camera anchor, velocity, orientation or flight controls from this workflow.
      const drone = droneStateRef.current;
      const lat = drone?.latitude ?? droneTelemetry.latitude;
      const lon = drone?.longitude ?? droneTelemetry.longitude;
      const elevationM = drone?.altitude ?? droneTelemetry.absoluteAltitude;
      // cesiumJulianDateToDate() is a proleptic-Gregorian JavaScript Date. Convert its
      // absolute instant back to the catalogue calendar before sending it to Python.
      const calendarParts = dateToJulianCalendarParts(now);
      const dateValue = formatCalendarDate(calendarParts);
      const second = calendarParts.second + now.getUTCMilliseconds() / 1000;
      const dateTimeUtc = `${dateValue}T${String(calendarParts.hour).padStart(2, '0')}:${String(calendarParts.minute).padStart(2, '0')}:${second.toFixed(3).padStart(6, '0')}Z`;
      setLocalObserverSnapshot({ latitude: lat, longitude: lon, elevationM, dateTimeUtc });

      const localResult = await calculateLocal({
        date: dateValue,
        latitude: lat,
        longitude: lon,
        elevation_m: elevationM,
        hour: calendarParts.hour,
        minute: calendarParts.minute,
        second,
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

  // HELP_SEARCH_WEB_V1: every GO THERE action routes to an existing browser menu.
  const navigateFromHelp = useCallback((destination: HelpNavigation) => {
    setHelpSearchOpen(false);

    if (destination.target === 'local-data') {
      void toggleLocalCircumstances();
      return;
    }

    const menuEntries: Record<Exclude<HelpNavigation['target'], 'local-data'>, MainMenuEntry> = {
      settings: { id: 'settings', label: 'Settings / Performance', icon: '⚙' },
      time: { id: 'time', label: 'Time Control', icon: '◷' },
      optics: { id: 'optics', label: 'Optics & Telescope', icon: '◎' },
      location: { id: 'location', label: 'Location Placement', icon: '⌖' },
      camera: { id: 'camera', label: 'Camera Perspectives', icon: '◉' },
      live: { id: 'live', label: 'Live Telemetry', icon: '⌁' },
      catalog: { id: 'catalog', label: 'Eclipse Catalog', icon: '☼' },
      map: { id: 'map', label: '2D Eclipse Path Map', icon: '▱' },
      export: { id: 'export', label: 'Video / Timelapse Export', icon: '▣' },
    };

    selectMainMenuEntry(menuEntries[destination.target]);

    if (destination.section === 'credits') {
      window.requestAnimationFrame(() => setSettingsCreditsOpen(true));
      return;
    }
    if (destination.section) {
      const sectionId = `help-anchor-${destination.section}`;
      window.requestAnimationFrame(() => window.requestAnimationFrame(() => {
        document.getElementById(sectionId)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }));
    }
  }, [selectMainMenuEntry, toggleLocalCircumstances]);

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

  // OVERHEAD_CAMERA_PAN_ZOOM_V1 · in top view zoom by moving the camera along
  // the local nadir axis. FOV-only zoom cannot produce a useful full-Earth view.
  const scaleOverheadCameraHeight = useCallback((factor: number) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed() || !Number.isFinite(factor) || factor <= 0) return;
    overheadCameraHeightRef.current = clamp(
      overheadCameraHeightRef.current * factor,
      OVERHEAD_CAMERA_MIN_HEIGHT_M,
      OVERHEAD_CAMERA_MAX_HEIGHT_M,
    );
    viewer.scene.requestRender();
  }, []);

  const zoomBy = useCallback((direction: -1 | 1) => {
    if (cameraModeRef.current === 'overhead') {
      scaleOverheadCameraHeight(direction > 0 ? 1.25 : 0.8);
      return;
    }
    // All non-overhead modes retain the existing optical/FOV zoom behaviour.
    setOpticsFovValue(
      clamp(opticsFovRef.current * (direction > 0 ? 1.25 : 0.8), 0.00001, 135),
    );
  }, [setOpticsFovValue, scaleOverheadCameraHeight]);

  const selectCameraPerspective = useCallback((nextMode: CameraMode) => {
    const state = droneStateRef.current;
    if (!state) return;

    const previousOrbit = orbitalMotionRef.current;
    if (nextMode === 'leo' || nextMode === 'geo') {
      const returnPose: OrbitalReturnPose = previousOrbit?.returnPose ?? {
        latitude: state.latitude,
        longitude: state.longitude,
        altitude: state.altitude,
        referenceElevation: droneReferenceElevationRef.current,
        altitudeOffset: droneAltitudeOffsetRef.current,
      };
      const altitudeM = nextMode === 'leo' ? LEO_ORBIT_ALTITUDE_M : GEO_ORBIT_ALTITUDE_M;
      const latitude = nextMode === 'geo' ? 0 : state.latitude;
      const longitude = state.longitude;
      const startPosition = Cartesian3.fromDegrees(longitude, latitude, altitudeM, Ellipsoid.WGS84);
      const radiusM = nextMode === 'geo' ? GEO_ORBIT_RADIUS_M : Cartesian3.magnitude(startPosition);
      const radialUnitEci = Cartesian3.normalize(startPosition, new Cartesian3());
      const longitudeRad = CesiumMath.toRadians(longitude);
      const east = new Cartesian3(-Math.sin(longitudeRad), Math.cos(longitudeRad), 0);
      const north = Cartesian3.cross(radialUnitEci, east, new Cartesian3());
      Cartesian3.normalize(north, north);
      const heading = nextMode === 'geo' ? Math.PI / 2 : state.heading;
      const tangentUnitEci = Cartesian3.add(
        Cartesian3.multiplyByScalar(east, Math.sin(heading), new Cartesian3()),
        Cartesian3.multiplyByScalar(north, Math.cos(heading), new Cartesian3()),
        new Cartesian3(),
      );
      Cartesian3.normalize(tangentUnitEci, tangentUnitEci);
      const speedMps = Math.sqrt(EARTH_GRAVITATIONAL_PARAMETER_M3_S2 / radiusM);

      orbitalMotionRef.current = {
        mode: nextMode,
        radialUnitEci,
        tangentUnitEci,
        radiusM,
        angularRateRadS: speedMps / radiusM,
        orbitalSpeedMps: speedMps,
        elapsedSeconds: 0,
        lookYawOffsetRad: 0,
        lookPitchRad: CesiumMath.toRadians(-80),
        returnPose,
      };
      state.latitude = latitude;
      state.longitude = longitude;
      state.altitude = altitudeM;
      state.heading = heading;
      state.pitch = 0;
      state.velocityEast = speedMps * Math.sin(heading);
      state.velocityNorth = speedMps * Math.cos(heading);
      state.velocityUp = 0;
      droneReferenceElevationRef.current = 0;
      droneAltitudeOffsetRef.current = altitudeM;
      setLatitude(latitude.toFixed(5));
      setLongitude(longitude.toFixed(5));
      setElevation(altitudeM.toFixed(1));
      setMapNotice(nextMode === 'leo'
        ? `LEO circular orbit activated · 550 km altitude · ${(speedMps / 1000).toFixed(2)} km/s · ${(2 * Math.PI / (speedMps / radiusM) / 60).toFixed(1)} min period.`
        : `GEO activated · 35,786 km altitude · ${(speedMps / 1000).toFixed(2)} km/s · 23 h 56 min period. It remains above the same longitude as Earth rotates.`);
    } else {
      if (previousOrbit) {
        const home = previousOrbit.returnPose;
        state.latitude = home.latitude;
        state.longitude = home.longitude;
        state.altitude = home.altitude;
        state.velocityEast = 0;
        state.velocityNorth = 0;
        state.velocityUp = 0;
        droneReferenceElevationRef.current = home.referenceElevation;
        droneAltitudeOffsetRef.current = home.altitudeOffset;
        state.pitch = 0;
        setLatitude(home.latitude.toFixed(5));
        setLongitude(home.longitude.toFixed(5));
        setElevation(home.referenceElevation.toFixed(1));
        setMapNotice('Orbital mode ended · drone returned to its saved surface position.');
      }
      orbitalMotionRef.current = null;
    }

    // TOP_VIEW_NO_FLIGHT_CONTROLS_OR_COLLISION_QUERIES_V21
    // Top view is a map-navigation mode, not a flight mode. Freeze any residual
    // inertia and discard held inputs so the globe/camera cannot drift under the map.
    if (nextMode === 'overhead') {
      // TOP_VIEW_NO_CELESTIAL_PICK_OR_TRACK_V26
      // A celestial lock belongs to drone observation, never to the map camera.
      // Release it before the overhead camera becomes active so the preRender
      // tracking pass cannot overwrite the top-down orientation on the next frame.
      const wasFollowingCelestialTarget =
        opticsModeRef.current || opticsTargetRef.current !== 'Free (None)';
      if (wasFollowingCelestialTarget) {
        restoreOpticsCamera();
        setOpticsMessage('Celestial tracking released automatically when entering Top View.');
      }
      astronomicalTelemetryTargetRef.current = null;
      setAstronomicalTelemetryBody(null);
      setAstronomicalTelemetryStatus('TOP VIEW · CELESTIAL OBJECT SELECTION DISABLED');

      state.velocityEast = 0;
      state.velocityNorth = 0;
      state.velocityUp = 0;
      droneKeysRef.current.clear();
      droneJoystickRef.current.leftX = 0;
      droneJoystickRef.current.leftY = 0;
      droneJoystickRef.current.rightX = 0;
      droneJoystickRef.current.rightY = 0;
      dronePointerRef.current.active = false;
      dronePointerRef.current.dx = 0;
      dronePointerRef.current.dy = 0;
    }

    // Re-anchor Cesium's stable camera frame at the drone's new position.
    cameraAnchorTransformRef.current = null;
    cameraAnchorInverseRef.current = null;
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;
    cameraModeRef.current = nextMode;
    solarEclipseShadowRef.current?.setTopViewEnabled(nextMode === 'overhead');
    setCameraMode(nextMode);
    setCameraPerspectivesOpen(false);
    const activeViewer = viewerRef.current;
    if (activeViewer && !activeViewer.isDestroyed()) activeViewer.scene.requestRender();
  }, [restoreOpticsCamera]);

  const toggleCameraMode = useCallback(() => {
    const next: CameraMode = cameraModeRef.current === 'ground' ? 'overhead' : 'ground';
    selectCameraPerspective(next);
  }, [selectCameraPerspective]);

  const togglePlay = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    if (viewer.clock.shouldAnimate) setClockSpeed('pause');
    else setClockSpeed('forward');
  }, [setClockSpeed]);

  const handleStarCatalogCsvImport = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    try {
      const imported = parseStarCatalogCsv(await file.text());
      const stored = JSON.parse(localStorage.getItem(STAR_EXTRA_STORAGE_KEY) ?? '[]') as StarCatalogEntry[];
      const merged = new Map<string, StarCatalogEntry>();
      for (const star of [...stored, ...imported]) merged.set(star.name, star);
      const values = [...merged.values()];
      localStorage.setItem(STAR_EXTRA_STORAGE_KEY, JSON.stringify(values));
      starFieldOverlayRef.current?.setAdditionalStars(values);
      setStarCatalogMessage(`IMPORTED ${imported.length} STAR ROWS · ${values.length} CUSTOM STARS SAVED LOCALLY`);
    } catch (error) {
      setStarCatalogMessage(`STAR CSV ERROR · ${error instanceof Error ? error.message : String(error)}`);
    } finally {
      input.value = '';
    }
  };

  const handleConstellationCsvImport = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    try {
      const storedStars = JSON.parse(localStorage.getItem(STAR_EXTRA_STORAGE_KEY) ?? '[]') as StarCatalogEntry[];
      const knownNames = new Set([...(starFieldOverlayRef.current?.getStarNames() ?? []), ...storedStars.map((star) => star.name)]);
      const parsed = parseConstellationCsv(await file.text(), knownNames);
      const storedSegments = JSON.parse(localStorage.getItem(CONSTELLATION_EXTRA_STORAGE_KEY) ?? '{"segments":[],"groups":[]}') as { segments: StarConstellationSegment[]; groups: StarConstellationGroup[] };
      const segmentKey = (segment: StarConstellationSegment) => [segment.a, segment.b].sort().join('|');
      const mergedSegments = new Map<string, StarConstellationSegment>();
      for (const segment of [...storedSegments.segments, ...parsed.segments]) mergedSegments.set(segmentKey(segment), segment);
      const groupMap = new Map<string, StarConstellationGroup>();
      for (const group of [...storedSegments.groups, ...parsed.groups]) groupMap.set(group.id, group);
      const extra = { segments: [...mergedSegments.values()], groups: [...groupMap.values()] };
      localStorage.setItem(CONSTELLATION_EXTRA_STORAGE_KEY, JSON.stringify(extra));
      starFieldOverlayRef.current?.setAdditionalConstellations(extra.segments, extra.groups);
      setStarCatalogMessage(`IMPORTED ${parsed.segments.length} CONSTELLATION SEGMENTS · ${extra.groups.length} CUSTOM GROUPS · ${parsed.unresolved} UNRESOLVED ROWS`);
    } catch (error) {
      setStarCatalogMessage(`CONSTELLATION CSV ERROR · ${error instanceof Error ? error.message : String(error)}`);
    } finally {
      input.value = '';
    }
  };

  const clearImportedStarData = () => {
    try {
      localStorage.removeItem(STAR_EXTRA_STORAGE_KEY);
      localStorage.removeItem(CONSTELLATION_EXTRA_STORAGE_KEY);
    } catch (storageError) {
      console.warn('[Stars] Browser storage could not be cleared:', storageError);
    }
    starFieldOverlayRef.current?.setAdditionalStars([]);
    starFieldOverlayRef.current?.setAdditionalConstellations([], []);
    setStarCatalogMessage('IMPORTED ADDITIONS CLEARED · BUILT-IN 5,069-STAR CATALOGUE RETAINED');
  };

  useEffect(() => {
    const host = globeHost.current;
    if (!host) return undefined;

    // CESIUM_SESSION_TARGET_RESET_V6
    // A tracked body and its saved camera pose belong to exactly one Viewer.
    // Never carry those references across a destroyed/recreated WebGL context.
    opticsModeRef.current = false;
    opticsTargetRef.current = 'Free (None)';
    opticsSavedPoseRef.current = null;
    opticsOpenRef.current = false;
    astronomicalTelemetryTargetRef.current = null;
    astronomicalTelemetryOpenRef.current = false;
    celestialFrameTargetsEcefRef.current = {};
    celestialPositionsRef.current = {};
    celestialRenderPositionsRef.current = {};
    celestialRenderRadiiRef.current = {};
    setOpticsTarget('Free (None)');
    setOpticsBodyInfo(null);
    setAstronomicalTelemetryBody(null);
    setAstronomicalTelemetryOpen(false);

    let cancelled = false;
    let viewer: Viewer | null = null;
    let clickHandler: ScreenSpaceEventHandler | null = null;
    // GOOGLE_PHOTOREALISTIC_IMAGERY_LAYER_STATE_V16 — mutable holder keeps async callback updates visible to TS control-flow analysis.
    const imageryLayerState: { fallback: ImageryLayer | null; ion: ImageryLayer | null } = {
      fallback: null,
      ion: null,
    };
    const setImageryLayerVisibility = (which: 'fallback' | 'ion', visible: boolean) => {
      const layer: ImageryLayer | null = imageryLayerState[which];
      if (layer) layer.show = visible;
    };
    // DRONE_300_KMH_AND_CESIUM_OSM_BUILDINGS_3D_V13 — one OSM 3D Tileset belongs to this Viewer only.
    // GOOGLE_PHOTOREALISTIC_3D_TILES_V15 — one photorealistic mesh tileset belongs to this Viewer only.
    let photorealisticTileset: Awaited<ReturnType<typeof createGooglePhotorealistic3DTileset>> | null = null;
    let teleportRequestId = 0;
    let telemetryTimer = 0;
    let clockUiTimer = 0;
    let hudFpsFrameCount = 0;
    let hudFpsWindowStart = performance.now();
    const keys = droneKeysRef.current;
    // Keep physical KeyboardEvent.code values so multiple held keys are tracked
    // independently. This also distinguishes left/right Shift and avoids relying
    // on browser key-repeat events to keep a key logically pressed.
    // DRONE_KEYBOARD_YAW_ZX_V51: Z = yaw left, X = yaw right.
    const controlByCode: Record<string, string> = {
      KeyW: 'w', KeyA: 'a', KeyS: 's', KeyD: 'd',
      KeyQ: 'q', KeyE: 'e', KeyZ: 'z', KeyX: 'x',
      ShiftLeft: 'shift', ShiftRight: 'shift',
    };
    const getStoredControlKey = (event: KeyboardEvent): string | null => {
      if (controlByCode[event.code]) return event.code;
      const fallback = event.key.toLowerCase();
      return ['w', 'a', 's', 'd', 'q', 'e', 'z', 'x', 'shift'].includes(fallback) ? fallback : null;
    };
    const clearFlightKeys = () => { keys.clear(); };
    let onKeyDown: ((event: KeyboardEvent) => void) | null = null;
    let onKeyUp: ((event: KeyboardEvent) => void) | null = null;
    let onBlur: (() => void) | null = null;
    let onVisibilityChange: (() => void) | null = null;
    let onPointerDown: ((event: PointerEvent) => void) | null = null;
    let onPointerMove: ((event: PointerEvent) => void) | null = null;
    let onPointerUp: ((event: PointerEvent) => void) | null = null;
    let previousCanvasTouchActions: string[] = [];
    let onNativeCanvasClick: ((event: MouseEvent) => void) | null = null;
    let onNativeCanvasContextMenu: ((event: MouseEvent) => void) | null = null;
    let onNativeCanvasAuxClick: ((event: MouseEvent) => void) | null = null;
    let onWheel: ((event: WheelEvent) => void) | null = null;
    // MOBILE_PERFORMANCE_PINCH_WEATHER_V1: pointer-pair state for native two-finger pinch.
    const touchPointers = new Map<number, { x: number; y: number }>();
    let previousPinchDistance = 0;
    let onClockTick: (() => void) | null = null;
    let onDronePreUpdate: (() => void) | null = null;
    let onCelestialPreRender: (() => void) | null = null;
    let lastDroneFrameTimestamp: number | null = null;
    let lastBuildingCollisionCheckAt = 0;
    // Keep inertia at a 3D blocker; clamp displacement between scene sweeps.
    let buildingCollisionBlockDirection: { east: number; north: number } | null = null;
    let buildingCollisionBlockAt = 0;
    // CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
    // Latest asynchronously sampled corridor along the drone's current path.
    // It is read synchronously by the integrator; no terrain request runs per frame.
    let naturalTerrainGuardInFlight = false;
    let lastNaturalTerrainGuardRequestAt = 0;
    let naturalTerrainGuardRequestOrigin: { latitude: number; longitude: number } | null = null;
    let naturalTerrainGuardAnchor: {
      latitude: number;
      longitude: number;
      eastUnit: number;
      northUnit: number;
      lookAheadM: number;
      sampledAt: number;
      samples: Array<{ distanceM: number; heightM: number }>;
    } | null = null;
    // LOCAL_AGL_GROUND_TRACKING_V48: keep the sampled ground tied to its coordinates.
    let localGroundSample: {
      latitude: number;
      longitude: number;
      heightM: number;
      source: 'google-photorealistic-3d-tiles' | 'cesium-world-terrain';
    } | null = null;
    let localGroundSampleInFlight = false;
    let lastLocalGroundSampleAt = 0;
    let lastPhotorealisticGroundAttemptAt = 0;
    let onSceneRenderError: ((scene: unknown, error: unknown) => void) | null = null;

    const activeViewer = () => !cancelled && viewer && !viewer.isDestroyed() ? viewer : null;
    // LOCAL_AGL_GROUND_TRACKING_V48
    // Google Photorealistic 3D Tiles are the surface the user actually sees.
    // Prefer sampling that mesh when available; fall back to the independent
    // Cesium World Terrain provider if the 3D Tiles surface is not sampleable.
    const horizontalDistanceMeters = (lat1: number, lon1: number, lat2: number, lon2: number) => {
      const meanLatitude = CesiumMath.toRadians((lat1 + lat2) / 2);
      const northMeters = CesiumMath.toRadians(lat2 - lat1) * Ellipsoid.WGS84.maximumRadius;
      const eastMeters = CesiumMath.toRadians(wrapLongitude(lon2 - lon1)) *
        Ellipsoid.WGS84.maximumRadius * Math.max(0.01, Math.cos(meanLatitude));
      return Math.hypot(northMeters, eastMeters);
    };

    const sampleVisibleGroundHeight = async (
      targetViewer: Viewer,
      provider: CesiumTerrainProvider,
      longitude: number,
      latitude: number,
    ): Promise<{
      latitude: number;
      longitude: number;
      heightM: number;
      source: 'google-photorealistic-3d-tiles' | 'cesium-world-terrain';
    }> => {
      if (photorealisticTileset && !photorealisticTileset.isDestroyed() && targetViewer.scene.sampleHeightSupported) {
        const excludedObjects: object[] = [];
        // Sample only the Google photorealistic mesh, not UI markers, the drone,
        // eclipse primitives, stars, or other application geometry.
        for (let index = 0; index < targetViewer.scene.primitives.length; index += 1) {
          const primitive = targetViewer.scene.primitives.get(index);
          if (primitive && primitive !== photorealisticTileset) excludedObjects.push(primitive);
        }
        for (const entity of targetViewer.entities.values) excludedObjects.push(entity);
        const positions = [Cartographic.fromDegrees(longitude, latitude, 0)];
        try {
          const sampled = await targetViewer.scene.sampleHeightMostDetailed(
            positions,
            excludedObjects,
            DRONE_VISIBLE_GROUND_SAMPLE_WIDTH_M,
          );
          const height = sampled[0]?.height;
          if (typeof height === 'number' && Number.isFinite(height)) {
            return {
              latitude,
              longitude,
              heightM: height,
              source: 'google-photorealistic-3d-tiles',
            };
          }
        } catch (sampleError) {
          console.debug('[Drone] Google 3D surface sampling unavailable; falling back to Cesium World Terrain.', sampleError);
        }
      }

      const height = await sampleGroundHeightWithRetry(provider, longitude, latitude);
      return {
        latitude,
        longitude,
        heightM: height,
        source: 'cesium-world-terrain',
      };
    };

    const localAglMetersAt = (latitude: number, longitude: number, absoluteAltitude: number): number => {
      if (!localGroundSample) return droneAltitudeOffsetRef.current;
      const sampleDistance = horizontalDistanceMeters(
        latitude,
        longitude,
        localGroundSample.latitude,
        localGroundSample.longitude,
      );
      // Do not present an old terrain sample as the current AGL after a long move.
      if (sampleDistance > 120) return droneAltitudeOffsetRef.current;
      return absoluteAltitude - localGroundSample.heightM;
    };

    const currentLocalAglMeters = (state: DroneState): number =>
      localAglMetersAt(state.latitude, state.longitude, state.altitude);
    // CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
    // Sample the natural terrain provider only (not the Google building mesh).
    // The points form a short corridor in the direction of travel. The request is
    // asynchronous and is refreshed at a low cadence, never inside every frame.
    const requestNaturalTerrainGuardSample = (
      targetViewer: Viewer,
      provider: CesiumTerrainProvider,
      state: DroneState,
      timestamp: number,
    ): void => {
      if (naturalTerrainGuardInFlight || cameraModeRef.current === 'overhead') return;
      const horizontalSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
      const hasPath = horizontalSpeed >= 0.75;
      const eastUnit = hasPath ? state.velocityEast / horizontalSpeed : 0;
      const northUnit = hasPath ? state.velocityNorth / horizontalSpeed : 0;
      const lookAheadM = hasPath
        ? clamp(horizontalSpeed * DRONE_NATURAL_TERRAIN_LOOKAHEAD_SECONDS + 5, 10, 52)
        : 0;
      const sampleCount = hasPath ? 7 : 1;
      const latitudeRad = CesiumMath.toRadians(state.latitude);
      const metresPerRadianLongitude = Ellipsoid.WGS84.maximumRadius * Math.max(0.01, Math.cos(latitudeRad));
      const positions = Array.from({ length: sampleCount }, (_, index) => {
        const distanceM = sampleCount > 1 ? lookAheadM * index / (sampleCount - 1) : 0;
        const eastM = eastUnit * distanceM;
        const northM = northUnit * distanceM;
        const latitude = clamp(
          state.latitude + (northM / Ellipsoid.WGS84.maximumRadius) * CesiumMath.DEGREES_PER_RADIAN,
          -89.9,
          89.9,
        );
        const longitude = wrapLongitude(
          state.longitude + (eastM / metresPerRadianLongitude) * CesiumMath.DEGREES_PER_RADIAN,
        );
        return { position: Cartographic.fromDegrees(longitude, latitude), distanceM };
      });
      const requestedLatitude = state.latitude;
      const requestedLongitude = state.longitude;
      const requestedSpeed = horizontalSpeed;
      naturalTerrainGuardInFlight = true;
      lastNaturalTerrainGuardRequestAt = timestamp;
      naturalTerrainGuardRequestOrigin = { latitude: requestedLatitude, longitude: requestedLongitude };

      void sampleTerrainMostDetailed(provider, positions.map((entry) => entry.position), true)
        .then((sampledPositions) => {
          const liveState = droneStateRef.current;
          if (!liveState || activeViewer() !== targetViewer) return;
          const movedSinceRequest = horizontalDistanceMeters(
            requestedLatitude,
            requestedLongitude,
            liveState.latitude,
            liveState.longitude,
          );
          // Reject stale samples after a fast flight or a sharp change of direction.
          const staleDistanceLimit = Math.max(24, Math.min(60, requestedSpeed * 0.65 + 12));
          if (movedSinceRequest > staleDistanceLimit) return;
          const samples = sampledPositions.flatMap((sampled, index) => {
            const heightM = sampled?.height;
            if (typeof heightM !== 'number' || !Number.isFinite(heightM)) return [];
            return [{ distanceM: positions[index].distanceM, heightM }];
          });
          if (samples.length === 0) return;
          naturalTerrainGuardAnchor = {
            latitude: requestedLatitude,
            longitude: requestedLongitude,
            eastUnit,
            northUnit,
            lookAheadM,
            sampledAt: performance.now(),
            samples,
          };
        })
        .catch((terrainError: unknown) => {
          // An unavailable tile must not freeze the flight loop. The next scheduled
          // batch retries; no zero-elevation fallback is ever substituted.
          console.debug('[Drone] Natural-terrain guard sample unavailable; retrying asynchronously.', terrainError);
        })
        .finally(() => {
          naturalTerrainGuardInFlight = false;
        });
    };
    // MOBILE_PERFORMANCE_PINCH_WEATHER_V1
    // Mobile-only runtime overrides: preserve saved settings and all desktop values.
    // Phone-only profile: do not classify touch laptops or tablets as phones.
    const isMobilePerformanceDevice =
      /iPhone|iPod|Android.*Mobile|Windows Phone/i.test(navigator.userAgent);
    const savedStartupSettings = simulatorSettingsRef.current;
    const startupSettings = isMobilePerformanceDevice
      ? {
          ...savedStartupSettings,
          terrainQuality: 'performance' as const,
          cacheTiles: 256 as const,
          fpsLimit: 30 as const,
          resolutionScale: Math.min(savedStartupSettings.resolutionScale, 55),
          // Preserve Cesium atmospheric scattering so daytime has a blue sky.
          // Keep the solar terminator and atmospheric daylight tied to simulation UTC.
          enableLighting: true,
          groundAtmosphere: true,
          waterEffect: false,
          // Keep enableLighting: DE441 day/night and eclipse illumination must remain active.
        }
      : savedStartupSettings;
    const runtimeIonToken = (startupSettings.cesiumIonToken || CESIUM_ION_TOKEN).trim();
    const showFallbackImagery = (reason?: string) => {
      const current = activeViewer();
      if (!current || imageryLayerState.fallback) return;
      try {
        imageryLayerState.fallback = current.imageryLayers.addImageryProvider(new OpenStreetMapImageryProvider({
          url: 'https://tile.openstreetmap.org/',
        }));
        imageryLayerState.fallback.show = true;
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
      if (runtimeIonToken) Ion.defaultAccessToken = runtimeIonToken;
      viewer = new Viewer(host, {
        animation: false,
        timeline: false,
        geocoder: IonGeocodeProviderType.GOOGLE,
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
      if (isMobilePerformanceDevice) {
        const mobileSkyAtmosphere = viewer.scene.skyAtmosphere;
        if (mobileSkyAtmosphere) mobileSkyAtmosphere.show = true;
      }
      // GOOGLE_PHOTOREALISTIC_3D_TILES_V15
      // Google Photorealistic 3D Tiles are textured reality meshes (buildings, roofs,
      // trees and terrain), not OSM footprint extrusions. The official Cesium helper
      // streams the partner asset through the already-configured Cesium ion token.
      if (runtimeIonToken) {
        void (async () => {
          let loadedTileset: Awaited<ReturnType<typeof createGooglePhotorealistic3DTileset>> | null = null;
          try {
            loadedTileset = await createGooglePhotorealistic3DTileset(
              { onlyUsingWithGoogleGeocoder: true },
              {
                maximumScreenSpaceError: isMobilePerformanceDevice ? 24 : 12,
                cacheBytes: isMobilePerformanceDevice ? 128 * 1024 * 1024 : 768 * 1024 * 1024,
                maximumCacheOverflowBytes: isMobilePerformanceDevice ? 64 * 1024 * 1024 : 256 * 1024 * 1024,
              },
            );
            const current = activeViewer();
            if (!current) {
              if (!loadedTileset.isDestroyed()) loadedTileset.destroy();
              return;
            }
            current.scene.primitives.add(loadedTileset);
            photorealisticTileset = loadedTileset;
            // GOOGLE_PHOTOREALISTIC_3D_TILES_V15
            // Desktop retains the original tiles-only path. On phones, keep the
            // WGS84 globe underneath the photorealistic mesh so Cesium can use its
            // normal globe/vertex SkyAtmosphere path instead of the hidden-globe
            // per-fragment atmosphere path, which is unreliable on some older
            // Android Adreno drivers. The OSM layer is only an underlay/fallback;
            // Google photorealistic tiles remain the detailed foreground surface.
            if (current.scene.globe) {
              if (isMobilePerformanceDevice) {
                current.scene.globe.show = true;
                current.scene.globe.enableLighting = true;
                current.scene.globe.showGroundAtmosphere = true;
                current.scene.globe.dynamicAtmosphereLighting = true;
                current.scene.globe.dynamicAtmosphereLightingFromSun = true;
              } else {
                current.scene.globe.show = false;
              }
            }
            if (isMobilePerformanceDevice) {
              if (current.scene.skyAtmosphere) current.scene.skyAtmosphere.show = true;
              setImageryLayerVisibility('ion', false);
              setImageryLayerVisibility('fallback', true);
            } else {
              setImageryLayerVisibility('ion', false);
              setImageryLayerVisibility('fallback', false);
            }
            console.info('[Mobile atmosphere fallback]', {
              mobile: isMobilePerformanceDevice,
              globeVisible: current.scene.globe?.show ?? false,
              globeLighting: current.scene.globe?.enableLighting ?? false,
              groundAtmosphere: current.scene.globe?.showGroundAtmosphere ?? false,
              dynamicAtmosphereLighting: current.scene.globe?.dynamicAtmosphereLighting ?? false,
              dynamicAtmosphereLightingFromSun: current.scene.globe?.dynamicAtmosphereLightingFromSun ?? false,
              skyAtmosphereVisible: current.scene.skyAtmosphere?.show ?? false,
              fallbackImageryVisible: isMobilePerformanceDevice,
            });
            current.scene.requestRender();
            console.info('[Buildings 3D] Google Photorealistic 3D Tiles attached via Cesium ion.');
          } catch (photorealisticError) {
            if (loadedTileset && !loadedTileset.isDestroyed()) loadedTileset.destroy();
            const current = activeViewer();
            if (current) {
              if (current.scene.globe) current.scene.globe.show = true;
              setImageryLayerVisibility('ion', true);
              setImageryLayerVisibility('fallback', true);
              current.scene.requestRender();
              console.error(
                '[Buildings 3D] Google Photorealistic 3D Tiles could not be loaded. Check Cesium ion token permissions and that Google Photorealistic 3D Tiles are enabled for the account.',
                photorealisticError,
              );
            }
          }
        })();
      } else {
        console.warn('[Buildings 3D] A Cesium ion token is required for Google Photorealistic 3D Tiles.');
      }
      // CESIUM_OPTIONAL_SUN_MOON_GUARD_V1
      // These built-in renderers are optional in Cesium's Scene type.
      // Guard them explicitly so strict TypeScript builds remain valid.
      const cesiumBuiltinSun = viewer.scene.sun;
      if (cesiumBuiltinSun) {
        cesiumBuiltinSun.show = false;
        cesiumBuiltinSun.glowFactor = 0.0;
      }
      const cesiumBuiltinMoon = viewer.scene.moon;
      if (cesiumBuiltinMoon) {
        cesiumBuiltinMoon.show = false;
      }
      eclipseOpticalEffectsRef.current = new EclipseOpticalEffects(viewer);
      // WEATHER_PANEL_VOLUMETRIC_CLOUDS_V1: independent post-process weather layer.
      weatherSystemRef.current = new WeatherSystem(viewer);
      weatherSystemRef.current.setSettings(weatherSettings);
      celestialDiscRendererRef.current = new CelestialDiscRenderer(viewer);
      planetaryMeshRendererRef.current = new PlanetaryMeshRenderer(viewer, PLANET_TEXTURES);
      // SOLAR_ECLIPSE_SHADOW_CONES_V1 · physical ECEF cone renderer.
      solarEclipseShadowRef.current = new SolarEclipseShadowCones(viewer);
      solarEclipseShadowRef.current.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current, showAntumbraConeRef.current);
      solarEclipseShadowRef.current.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, showPenumbraGroundProjectionRef.current, showAntumbraGroundProjectionRef.current);
      solarEclipseShadowRef.current.setTopViewEnabled(cameraModeRef.current === 'overhead');
      solarEclipseShadowRef.current.setAppearance({
        umbraColor: startupSettings.umbraShadowColor,
        umbraOpacity: startupSettings.umbraShadowOpacity,
        penumbraColor: startupSettings.penumbraShadowColor,
        penumbraOpacity: startupSettings.penumbraShadowOpacity,
        antumbraColor: startupSettings.antumbraShadowColor,
        antumbraOpacity: startupSettings.antumbraShadowOpacity,
      });
      // Cesium uses undefined to let the browser choose the requestAnimationFrame rate.
      (viewer as unknown as { targetFrameRate: number | undefined }).targetFrameRate =
        startupSettings.fpsLimit === 0 ? undefined : startupSettings.fpsLimit;
      viewer.resolutionScale = startupSettings.resolutionScale / 100;
      viewer.resize();
      viewer.scene.globe.maximumScreenSpaceError = ({ performance: 12, balanced: 6, quality: 3.5, ultra: 2 } as const)[startupSettings.terrainQuality];
      viewer.scene.globe.tileCacheSize = startupSettings.cacheTiles;
      viewer.scene.globe.enableLighting = startupSettings.enableLighting;
      viewer.scene.globe.showGroundAtmosphere = startupSettings.groundAtmosphere;
      viewer.scene.globe.showWaterEffect = startupSettings.waterEffect;
      host.style.filter = `brightness(${startupSettings.brightness})`;
      // The optical FOV is global, including the free drone-camera mode.
      // Start from Cesium's actual frustum value so the first wheel movement
      // never jumps from a hard-coded 90 degrees.
      const initialCameraFrustum = viewer.camera.frustum;
      if ('fov' in initialCameraFrustum && typeof initialCameraFrustum.fov === 'number') {
        const initialCameraFov = startupSettings.defaultFov;
        initialCameraFrustum.fov = CesiumMath.toRadians(initialCameraFov);
        opticsFovRef.current = initialCameraFov;
        opticsSavedFovRef.current = initialCameraFov;
        setOpticsFov(initialCameraFov);
      }
      viewer.scene.backgroundColor = Color.fromCssColorString('#07111b') ?? Color.BLACK;
      viewer.scene.globe.baseColor = Color.fromCssColorString('#18334a') ?? Color.BLUE;
      viewer.scene.globe.enableLighting = startupSettings.enableLighting;
      // Keep near-surface drone/labels out of the depth-buffer LOD flicker path.
      // Cesium warns that terrain depth testing can make primitives disappear
      // intermittently when terrain tiles refine or numerical noise changes.
      viewer.scene.globe.depthTestAgainstTerrain = false;
      // Keep neighbouring terrain tiles resident while the drone moves quickly.
      // A slightly relaxed screen-space error reduces rapid high/low LOD swapping.
      viewer.scene.globe.tileCacheSize = startupSettings.cacheTiles;
      viewer.scene.globe.preloadAncestors = true;
      viewer.scene.globe.preloadSiblings = true;
      // A modestly relaxed LOD threshold avoids aggressive high-detail tile churn
      // while retaining a sharp close-range terrain image.
      viewer.scene.globe.maximumScreenSpaceError = ({ performance: 12, balanced: 6, quality: 3.5, ultra: 2 } as const)[startupSettings.terrainQuality];
      // Do not let an optional visual layer stop the whole globe from rendering.
      viewer.scene.rethrowRenderErrors = false;
      onSceneRenderError = (_scene, renderError) => {
        const message = errorMessage(renderError);
        console.error('[Cesium] Scene render error:', renderError);
        if (/maximum texture size|texture size \(0\)/i.test(message)) {
          setMapNotice('A WebGL texture-size issue was detected. Try reducing terrain detail or 3D resolution in Settings.');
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
      const initialState: DroneState = {
        longitude: startupSettings.startLongitude,
        latitude: startupSettings.startLatitude,
        altitude: (Math.abs(startupSettings.startLatitude - INITIAL_LATITUDE) < 1e-8 && Math.abs(startupSettings.startLongitude - INITIAL_LONGITUDE) < 1e-8 ? 227 : 0) + startupSettings.startAltitudeOffset,
        heading: CesiumMath.toRadians(20),
        pitch: 0,
        velocityEast: 0,
        velocityNorth: 0,
        velocityUp: 0,
      };
      const isOriginalLaunchPoint = Math.abs(startupSettings.startLatitude - INITIAL_LATITUDE) < 1e-8 && Math.abs(startupSettings.startLongitude - INITIAL_LONGITUDE) < 1e-8;
      droneReferenceElevationRef.current = isOriginalLaunchPoint ? 227 : 0;
      droneAltitudeOffsetRef.current = startupSettings.startAltitudeOffset;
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
      droneEntity.show = simulatorSettingsRef.current.showDrone;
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
          if (videoExportHideDroneRef.current && droneModelRigRef.current) {
            droneModelRigRef.current.model.show = false;
          }
          droneVisualPitchRef.current = 0;
          droneVisualRollRef.current = 0;
          droneBillboardShowProperty.setValue(false);
          droneModel.show = simulatorSettingsRef.current.showDrone && !videoExportHideDroneRef.current;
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

      // Terrain height is sampled only from the terrain provider, never from imagery layers.

      onKeyDown = (event) => {
        if (isTypingTarget(event.target)) return;
        const storedKey = getStoredControlKey(event);
        if (storedKey) {
          event.preventDefault();
          // Keyboard flight controls are intentionally inactive in top-down map mode.
          if (cameraModeRef.current !== 'overhead') keys.add(storedKey);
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

      let celestialTrackingDragDistance = -1;
      onPointerDown = (event) => {
        const pointerTarget = event.target as HTMLElement | null;
        const isGlobeSurface = Boolean(pointerTarget?.closest('.cesium-viewer, .cesium-widget, canvas'));
        const isInteractiveUi = Boolean(pointerTarget?.closest(
          '.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .virtual-joysticks, .optics-panel, .astronomical-telemetry-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, input, textarea, select, button'
        ));
        if (event.pointerType === 'touch' && isGlobeSurface && !isInteractiveUi) {
          touchPointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
          if (touchPointers.size === 2) {
            const pair = [...touchPointers.values()];
            previousPinchDistance = Math.hypot(pair[1].x - pair[0].x, pair[1].y - pair[0].y);
            dronePointerRef.current.active = false;
            dronePointerRef.current.dx = 0;
            dronePointerRef.current.dy = 0;
            overheadPanRef.current.active = false;
            overheadPanRef.current.moved = false;
            event.preventDefault();
            return;
          }
        }
        if (event.button !== 0) return;
        if ((event.target as HTMLElement | null)?.closest(
          '.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .virtual-joysticks, .optics-panel, .astronomical-telemetry-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'
        )) return;

        // CELESTIAL_PICK_PRESERVE_TRACKING_ON_TAP_V2
        // Keep the current tracking camera through pointer-down. The click handler
        // will select a body first, or unlock only when the click hits empty sky.
        celestialTrackingDragDistance = opticsModeRef.current && opticsTargetRef.current !== 'Free (None)' ? 0 : -1;

        if (cameraModeRef.current === 'overhead') {
          const mapState = droneStateRef.current;
          overheadPanRef.current.active = true;
          overheadPanRef.current.moved = false;
          overheadPanRef.current.startX = event.clientX;
          overheadPanRef.current.startY = event.clientY;
          overheadPanRef.current.lastX = event.clientX;
          overheadPanRef.current.lastY = event.clientY;
          overheadPanRef.current.startLatitude = mapState?.latitude ?? 0;
          overheadPanRef.current.startLongitude = mapState?.longitude ?? 0;
          // Do NOT capture the pointer or pan on pointer-down. A normal click
          // must reach Cesium's LEFT_CLICK handler and remain a teleport.
          host.style.cursor = 'grab';
          return;
        }
        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        dronePointerRef.current.lastX = event.clientX;
        dronePointerRef.current.lastY = event.clientY;
        host.setPointerCapture?.(event.pointerId);
      };
      onPointerMove = (event) => {
        if (touchPointers.has(event.pointerId) && touchPointers.size >= 2) {
          touchPointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
          const pair = [...touchPointers.values()];
          const nextDistance = Math.hypot(pair[1].x - pair[0].x, pair[1].y - pair[0].y);
          if (previousPinchDistance > 0 && nextDistance > 0) {
            const ratio = previousPinchDistance / nextDistance;
            if (Math.abs(Math.log(ratio)) > 0.002) {
              if (cameraModeRef.current === 'overhead') {
                scaleOverheadCameraHeight(ratio);
              } else {
                const currentViewer = activeViewer();
                const frustum = currentViewer?.camera.frustum;
                const currentFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
                  ? CesiumMath.toDegrees(frustum.fov)
                  : opticsFovRef.current;
                setOpticsFovValue(clamp(currentFov * ratio, 0.00001, 135));
              }
            }
          }
          previousPinchDistance = nextDistance;
          event.preventDefault();
          return;
        }
        if (overheadPanRef.current.active) {
          if (event.buttons === 0) return;
          const totalDx = event.clientX - overheadPanRef.current.startX;
          const totalDy = event.clientY - overheadPanRef.current.startY;
          const totalDistance = Math.hypot(totalDx, totalDy);

          // 6 CSS pixels of tolerance separates an ordinary hand-jittered click
          // from a deliberate map drag. Until then the globe does not move.
          if (!overheadPanRef.current.moved && totalDistance < 6) {
            overheadPanRef.current.lastX = event.clientX;
            overheadPanRef.current.lastY = event.clientY;
            return;
          }
          if (!overheadPanRef.current.moved) {
            overheadPanRef.current.moved = true;
            host.style.cursor = 'grabbing';
            // Include the movement accumulated while crossing the drag threshold.
            overheadPanRef.current.lastX = overheadPanRef.current.startX;
            overheadPanRef.current.lastY = overheadPanRef.current.startY;
          }

          const dx = event.clientX - overheadPanRef.current.lastX;
          const dy = event.clientY - overheadPanRef.current.lastY;
          overheadPanRef.current.lastX = event.clientX;
          overheadPanRef.current.lastY = event.clientY;
          if (Math.abs(dx) + Math.abs(dy) < 0.01) return;

          const currentViewer = activeViewer();
          const state = droneStateRef.current;
          if (!currentViewer || !state) return;

          const canvasHeight = Math.max(1, currentViewer.canvas.clientHeight);
          const aspect = Math.max(0.01, currentViewer.canvas.clientWidth / canvasHeight);
          const frustum = currentViewer.camera.frustum;
          const horizontalOrVerticalFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
            ? frustum.fov
            : CesiumMath.toRadians(90);
          const verticalFov = aspect >= 1
            ? 2 * Math.atan(Math.tan(horizontalOrVerticalFov / 2) / aspect)
            : horizontalOrVerticalFov;
          const observerHeightAboveGround = Math.max(0, state.altitude - droneReferenceElevationRef.current);
          const cameraHeight = Math.max(
            OVERHEAD_CAMERA_MIN_HEIGHT_M,
            overheadCameraHeightRef.current + observerHeightAboveGround,
          );
          const rawMetresPerPixel = (2 * cameraHeight * Math.tan(verticalFov / 2)) / canvasHeight;
          // TOP_VIEW_ADAPTIVE_PAN_ZOOM_V49
          // The old fixed 1,000 m/px cap made panning feel almost frozen at wide views.
          // Keep the true FOV/height ground scale, with a viewport-aware safety cap:
          // dragging across the longer screen dimension can move the globe by up to ~180°.
          const mapPanViewportSize = Math.max(1, currentViewer.canvas.clientWidth, canvasHeight);
          const mapPanMaxMetresPerPixel = Math.max(
            OVERHEAD_MAP_MAX_METRES_PER_PIXEL,
            (Ellipsoid.WGS84.maximumRadius * Math.PI) / (mapPanViewportSize * 1.35),
          );
          const metresPerPixel = Math.min(rawMetresPerPixel, mapPanMaxMetresPerPixel) * 1.35;

          // Dragging the map right moves the observer west; dragging down moves
          // the observer north. Use a geodesic step so large zoom levels and
          // high latitudes do not make the linear lat/lon approximation explode.
          const eastMetres = -dx * metresPerPixel;
          const northMetres = dy * metresPerPixel;
          const travelMetres = Math.hypot(eastMetres, northMetres);
          if (travelMetres > 0) {
            const earthMeanRadiusM = 6_371_008.8;
            const angularDistance = (travelMetres / earthMeanRadiusM) % (Math.PI * 2);
            const bearing = Math.atan2(eastMetres, northMetres);
            const latitude1 = CesiumMath.toRadians(state.latitude);
            const longitude1 = CesiumMath.toRadians(state.longitude);
            const latitude2 = Math.asin(clamp(
              Math.sin(latitude1) * Math.cos(angularDistance) +
              Math.cos(latitude1) * Math.sin(angularDistance) * Math.cos(bearing),
              -1,
              1,
            ));
            const longitude2 = longitude1 + Math.atan2(
              Math.sin(bearing) * Math.sin(angularDistance) * Math.cos(latitude1),
              Math.cos(angularDistance) - Math.sin(latitude1) * Math.sin(latitude2),
            );
            state.latitude = clamp(CesiumMath.toDegrees(latitude2), -89.9, 89.9);
            state.longitude = wrapLongitude(CesiumMath.toDegrees(longitude2));
          }
          state.velocityEast = 0;
          state.velocityNorth = 0;
          state.velocityUp = 0;
          setLatitude(state.latitude.toFixed(5));
          setLongitude(state.longitude.toFixed(5));
          currentViewer.scene.requestRender();
          event.preventDefault();
          return;
        }

        if (!dronePointerRef.current.active || event.buttons === 0) return;
        // PointerEvent.movementX/Y can be reported in device pixels by some
        // browser/OS combinations. Deltas from clientX/Y are always CSS pixels.
        const pointerState = dronePointerRef.current;
        const cssDx = event.clientX - pointerState.lastX;
        const cssDy = event.clientY - pointerState.lastY;
        pointerState.lastX = event.clientX;
        pointerState.lastY = event.clientY;
        pointerState.dx += clamp(cssDx, -120, 120);
        pointerState.dy += clamp(cssDy, -120, 120);

        // CELESTIAL_TRACKING_DRAG_UNLOCK_V2
        // Accumulate the complete pointer gesture independently of the flight
        // loop, which may consume/reset dx and dy every animation frame.
        if (celestialTrackingDragDistance >= 0) {
          celestialTrackingDragDistance += Math.hypot(cssDx, cssDy);
          if (celestialTrackingDragDistance >= 10) {
            celestialTrackingDragDistance = -1;
            setOpticsOpen(false);
            opticsOpenRef.current = false;
            restoreOpticsCamera();
            setOpticsMessage('Tracking released by camera drag. Free drone camera controls are active.');
          }
        }
      };
      onPointerUp = (event) => {
        celestialTrackingDragDistance = -1;
        if (event && touchPointers.has(event.pointerId)) {
          touchPointers.delete(event.pointerId);
          if (touchPointers.size < 2) previousPinchDistance = 0;
          if (touchPointers.size === 0) {
            dronePointerRef.current.active = false;
            overheadPanRef.current.active = false;
          }
        }
        dronePointerRef.current.active = false;

        if (cameraModeRef.current === 'overhead') {
          const wasMapDrag = overheadPanRef.current.active && overheadPanRef.current.moved;
          const state = droneStateRef.current;
          const provider = terrainProviderRef.current;
          const targetLatitude = state?.latitude;
          const targetLongitude = state?.longitude;
          const startLatitude = overheadPanRef.current.startLatitude;
          const startLongitude = overheadPanRef.current.startLongitude;
          overheadPanRef.current.active = false;
          host.style.cursor = 'grab';

          if (wasMapDrag && state && Number.isFinite(targetLatitude) && Number.isFinite(targetLongitude)) {
            const restorePanStart = () => {
              const liveState = droneStateRef.current;
              if (!liveState ||
                  Math.abs(liveState.latitude - targetLatitude!) > 1e-8 ||
                  Math.abs(liveState.longitude - targetLongitude!) > 1e-8) return;
              liveState.latitude = startLatitude;
              liveState.longitude = startLongitude;
              liveState.velocityEast = 0;
              liveState.velocityNorth = 0;
              liveState.velocityUp = 0;
              setLatitude(startLatitude.toFixed(5));
              setLongitude(startLongitude.toFixed(5));
              cameraAnchorTransformRef.current = null;
              cameraAnchorInverseRef.current = null;
              activeViewer()?.scene.requestRender();
            };

            if (!provider) {
              restorePanStart();
              setMapNotice('Map pan cancelled: terrain elevation data is still loading. Wait for terrain to become available, then try again.');
            } else {
              const ticket = ++teleportRequestId;
              const retainedOffset = Math.max(
                DRONE_START_REFERENCE_OFFSET_M,
                clamp(localAglMetersAt(overheadPanRef.current.startLatitude, overheadPanRef.current.startLongitude, state.altitude), DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M),
              );
              setMapNotice('Updating observer altitude from detailed terrain…');
              const panViewer = activeViewer();
              if (!panViewer) {
                restorePanStart();
                return;
              }
              void sampleVisibleGroundHeight(panViewer, provider, targetLongitude!, targetLatitude!).then((groundSample) => {
                const groundHeight = groundSample.heightM;
                localGroundSample = groundSample;
                const liveState = droneStateRef.current;
                if (ticket !== teleportRequestId || !activeViewer() || !liveState ||
                    Math.abs(liveState.longitude - targetLongitude!) > 1e-8 ||
                    Math.abs(liveState.latitude - targetLatitude!) > 1e-8) return;
                droneReferenceElevationRef.current = groundHeight;
                droneAltitudeOffsetRef.current = retainedOffset;
                liveState.altitude = groundHeight + retainedOffset;
                cameraAnchorTransformRef.current = null;
                cameraAnchorInverseRef.current = null;
                setMapNotice(`Map moved · terrain ${groundHeight.toFixed(1)} m (WGS84 ellipsoid) · observer clearance +${retainedOffset.toFixed(1)} m.`);
                activeViewer()?.scene.requestRender();
              }).catch((sampleError) => {
                if (ticket !== teleportRequestId) return;
                console.warn('[Drone] Terrain sample after map pan failed:', sampleError);
                restorePanStart();
                setMapNotice(`Map pan cancelled because terrain elevation could not be verified: ${errorMessage(sampleError)}`);
              });
            }
          }

          // Cesium handles LEFT_CLICK during the same pointer/mouse release cycle.
          // Keep the drag flag through that event, then clear it before the next gesture.
          window.requestAnimationFrame(() => { overheadPanRef.current.moved = false; });
          return;
        }

        overheadPanRef.current.active = false;
        overheadPanRef.current.moved = false;
      };
      host.addEventListener('pointerdown', onPointerDown);
      window.addEventListener('pointermove', onPointerMove, { passive: false });
      window.addEventListener('pointerup', onPointerUp);
      window.addEventListener('pointercancel', onPointerUp);
      const touchCanvases = host.querySelectorAll('canvas');
      previousCanvasTouchActions = Array.from(touchCanvases, (canvas) => canvas.style.touchAction);
      touchCanvases.forEach((canvas) => { canvas.style.touchAction = 'none'; });

      onWheel = (event) => {
        const target = event.target as HTMLElement | null;
        if (target?.closest(
          '.optics-panel, .time-control-panel, .video-export-panel, .main-menu-panel, .eclipse-panel, .local-circumstances-panel, .location-placement-panel, input, textarea, select'
        )) return;

        event.preventDefault();
        const multiplier = Math.exp(event.deltaY * 0.0012);
        if (cameraModeRef.current === 'overhead') {
          // Wheel down raises the nadir camera; wheel up lowers it.
          scaleOverheadCameraHeight(multiplier);
          return;
        }
        // Other modes keep their established optical/FOV zoom behaviour.
        const currentViewer = activeViewer();
        const frustum = currentViewer?.camera.frustum;
        const actualFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
          ? CesiumMath.toDegrees(frustum.fov)
          : opticsFovRef.current;
        setOpticsFovValue(clamp(actualFov * multiplier, 0.00001, 135));
      };
      host.addEventListener('wheel', onWheel, { passive: false });

      // CELESTIAL_SCREEN_SPACE_PICK_V2
      // Pick against the actual projected positions used to draw the celestial
      // proxy bodies. This avoids ray/world-frame drift after the camera tracks
      // one body and then the user clicks another.
      const pickAstronomicalBody = (screenPosition: Cartesian2): string | null => {
        const current = activeViewer();
        if (!current) return null;
        const bodies = celestialPositionsRef.current;
        const canvasWidth = Math.max(1, current.canvas.clientWidth);
        const canvasHeight = Math.max(1, current.canvas.clientHeight);
        const minimumDimension = Math.min(canvasWidth, canvasHeight);
        const frustum = current.camera.frustum;
        const fov = 'fov' in frustum && typeof frustum.fov === 'number'
          ? frustum.fov
          : CesiumMath.toRadians(90);
        const aspect = canvasWidth / canvasHeight;
        const verticalFov = aspect >= 1
          ? 2 * Math.atan(Math.tan(fov / 2) / aspect)
          : fov;
        const focalPixels = canvasHeight / (2 * Math.tan(verticalFov / 2));

        // 36–84 CSS px forgiving radius for tiny planetary discs. Physical
        // apparent discs get their true projected radius plus a small margin.
        const forgivingRadiusPx = Math.min(84, Math.max(36, Math.round(minimumDimension * 0.07)));
        const maximumVisibleRadiusPx = Math.max(36, minimumDimension * 0.48);
        let best: {
          name: string;
          insidePhysicalDisc: boolean;
          screenDistance: number;
          bodyDistance: number;
        } | null = null;

        for (const [name, body] of Object.entries(bodies)) {
          if (!(name in ASTRONOMICAL_RADII_KM)) continue;
          const renderPosition = celestialRenderPositionsRef.current[name];
          if (!renderPosition) continue;
          const centre = SceneTransforms.worldToWindowCoordinates(
            current.scene,
            renderPosition,
            new Cartesian2(),
          );
          if (!centre || !Number.isFinite(centre.x) || !Number.isFinite(centre.y)) continue;

          const dx = screenPosition.x - centre.x;
          const dy = screenPosition.y - centre.y;
          const screenDistance = Math.hypot(dx, dy);
          const angularRadius = Math.atan2(
            body.physical_radius_km,
            Math.max(body.distance_km, 1),
          );
          const physicalRadiusPx = focalPixels * Math.tan(angularRadius);
          const effectiveRadiusPx = Math.min(
            maximumVisibleRadiusPx,
            Math.max(forgivingRadiusPx, physicalRadiusPx + 10),
          );
          if (screenDistance > effectiveRadiusPx) continue;

          const candidate = {
            name,
            insidePhysicalDisc: screenDistance <= physicalRadiusPx + 4,
            screenDistance,
            bodyDistance: body.distance_km,
          };
          // A hit on a visible physical disc wins. In the forgiving halo,
          // choose the nearest projected centre to avoid selecting a neighbour.
          if (!best
            || (candidate.insidePhysicalDisc && !best.insidePhysicalDisc)
            || (candidate.insidePhysicalDisc === best.insidePhysicalDisc &&
              (candidate.screenDistance < best.screenDistance - 0.5 ||
                (Math.abs(candidate.screenDistance - best.screenDistance) <= 0.5 &&
                  candidate.bodyDistance < best.bodyDistance)))) {
            best = candidate;
          }
        }
        return best?.name ?? null;
      };

      const selectAstronomicalBody = (name: string) => {
        const body = buildAstronomicalTelemetry(name, celestialPositionsRef.current, 0);
        if (!body) {
          setAstronomicalTelemetryStatus(`Waiting for DE441 ephemeris data for ${name}…`);
          return;
        }
        astronomicalTelemetryTargetRef.current = name;
        setAstronomicalTelemetryBody(body);
        astronomicalTelemetryOpenRef.current = true;
        setAstronomicalTelemetryOpen(true);
        setOpticsTargetState(name);
        fitSelectedBody('width');
        opticsOpenRef.current = false;
        setOpticsOpen(false);
        setAstronomicalTelemetryStatus(
          `LOCKED ON ${name.toUpperCase()} · SCROLL TO ZOOM · CLICK EMPTY SKY TO RELEASE`,
        );
      };

      // CELESTIAL_FORGIVING_PICK_V3
      // Deduplicate the same physical pointer click across Cesium and DOM listeners.
      let lastCelestialPick: { name: string; at: number; x: number; y: number } | null = null;
      let lastCelestialInput: { x: number; y: number; at: number } | null = null;
      const selectAstronomicalBodyAt = (position: Cartesian2): boolean => {
        // TOP_VIEW_NO_CELESTIAL_PICK_OR_TRACK_V26
        // Shared by Cesium LEFT/RIGHT_CLICK and native browser click fallbacks.
        if (cameraModeRef.current === 'overhead') {
          // Consume a click on a celestial disc without selecting it. Returning
          // true also prevents the same click falling through to a ground teleport.
          return Boolean(pickAstronomicalBody(position));
        }
        const name = pickAstronomicalBody(position);
        if (!name) {
          // CELESTIAL_EMPTY_SKY_UNLOCK_V2
          // A click only releases the active body lock after picking has had
          // the first chance to select another visible celestial body.
          if (opticsModeRef.current && opticsTargetRef.current !== 'Free (None)') {
            setOpticsOpen(false);
            opticsOpenRef.current = false;
            restoreOpticsCamera();
            setOpticsMessage('Tracking released. Free drone camera controls are active.');
            return true;
          }
          return false;
        }
        const now = performance.now();
        // Native DOM click and Cesium LEFT_CLICK can report one physical press
        // a few milliseconds apart. Coalesce only spatially identical inputs;
        // a deliberate click on another body remains selectable immediately.
        if (lastCelestialInput && now - lastCelestialInput.at < 180 &&
            Math.hypot(position.x - lastCelestialInput.x, position.y - lastCelestialInput.y) < 6) return true;
        lastCelestialInput = { x: position.x, y: position.y, at: now };
        if (lastCelestialPick?.name === name && now - lastCelestialPick.at < 180 &&
            Math.hypot(position.x - lastCelestialPick.x, position.y - lastCelestialPick.y) < 6) return true;
        lastCelestialPick = { name, at: now, x: position.x, y: position.y };
        selectAstronomicalBody(name);
        return true;
      };

      clickHandler = new ScreenSpaceEventHandler(viewer.scene.canvas);
      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        // A map drag is never a teleport. The moved flag is held until the
        // current release event has finished, then reset on the next animation frame.
        if (cameraModeRef.current === 'overhead' && overheadPanRef.current.moved) return;
        if (selectAstronomicalBodyAt(movement.position)) return;
        if (cameraModeRef.current !== 'overhead') return;
        const current = activeViewer();
        const state = droneStateRef.current;
        if (!current || !state) return;

        // Pick the surface only to obtain longitude/latitude. Do NOT trust the
        // depth-buffer/ellipsoid hit for elevation; it can be 0 m or a coarse LOD.
        const pickRay = current.camera.getPickRay(movement.position);
        let picked: Cartesian3 | undefined;
        if (pickRay) {
          picked = current.scene.globe.pick(pickRay, current.scene) ?? undefined;
        }
        picked ??= current.camera.pickEllipsoid(movement.position, current.scene.globe.ellipsoid);
        if (!picked) {
          setMapNotice('No Earth surface at that point. Click directly on the globe.');
          return;
        }

        const carto = Cartographic.fromCartesian(picked, Ellipsoid.WGS84);
        const lat = CesiumMath.toDegrees(carto.latitude);
        const lon = wrapLongitude(CesiumMath.toDegrees(carto.longitude));
        const provider = terrainProviderRef.current;
        if (!provider) {
          setMapNotice('Teleport cancelled: detailed terrain is not ready yet. Wait for CESIUM ION TERRAIN, then click again. No 0 m elevation fallback was used.');
          return;
        }

        // Do not move the drone until the highest available terrain LOD is sampled.
        // This is what prevents placements below elevated terrain (e.g. Tibet).
        const ticket = ++teleportRequestId;
        const retainedReferenceOffset = Math.max(
          DRONE_START_REFERENCE_OFFSET_M,
          clamp(currentLocalAglMeters(state), DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M),
        );
        setMapNotice(`Sampling detailed terrain elevation at ${lat.toFixed(5)}°, ${lon.toFixed(5)}°…`);
        void sampleVisibleGroundHeight(current, provider, lon, lat).then((groundSample) => {
          const groundHeight = groundSample.heightM;
          localGroundSample = groundSample;
          const liveState = droneStateRef.current;
          if (ticket !== teleportRequestId || !activeViewer() || !liveState) return;
          cameraAnchorTransformRef.current = null;
          cameraAnchorInverseRef.current = null;
          lastDroneFrameTimestamp = null;
          liveState.longitude = lon;
          liveState.latitude = lat;
          liveState.velocityEast = 0;
          liveState.velocityNorth = 0;
          liveState.velocityUp = 0;
          droneReferenceElevationRef.current = groundHeight;
          droneAltitudeOffsetRef.current = retainedReferenceOffset;
          liveState.altitude = groundHeight + retainedReferenceOffset;

          setLatitude(lat.toFixed(5));
          setLongitude(lon.toFixed(5));
          setMapNotice(`Drone positioned at ${lat.toFixed(5)}°, ${lon.toFixed(5)}° · terrain elevation ${groundHeight.toFixed(1)} m WGS84 · clearance +${retainedReferenceOffset.toFixed(1)} m.`);
          activeViewer()?.scene.requestRender();
        }).catch((sampleError) => {
          if (ticket !== teleportRequestId) return;
          console.warn('[Drone] Teleport terrain sampling failed:', sampleError);
          setMapNotice(`Teleport cancelled: terrain elevation could not be verified. The drone was not moved. ${errorMessage(sampleError)}`);
        });
      }, ScreenSpaceEventType.LEFT_CLICK);
      // Cesium right-click selects planets too, without triggering map teleport.
      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        selectAstronomicalBodyAt(movement.position);
      }, ScreenSpaceEventType.RIGHT_CLICK);

      // Native browser events provide the familiar single-click behaviour (like a link)
      // and a fallback in case Cesium's input handler misses a click after pointer capture.
      const canvas = viewer.scene.canvas;
      const positionFromMouseEvent = (event: MouseEvent): Cartesian2 => {
        const rect = canvas.getBoundingClientRect();
        return new Cartesian2(event.clientX - rect.left, event.clientY - rect.top);
      };
      const isInsideCanvas = (position: Cartesian2): boolean =>
        position.x >= 0 && position.y >= 0 &&
        position.x <= canvas.clientWidth && position.y <= canvas.clientHeight;

      onNativeCanvasClick = (event) => {
        if (event.button !== 0) return;
        const position = positionFromMouseEvent(event);
        if (!isInsideCanvas(position)) return;
        selectAstronomicalBodyAt(position);
      };
      onNativeCanvasContextMenu = (event) => {
        const position = positionFromMouseEvent(event);
        if (!isInsideCanvas(position)) return;
        event.preventDefault();
        selectAstronomicalBodyAt(position);
      };
      onNativeCanvasAuxClick = (event) => {
        if (event.button !== 2) return;
        const position = positionFromMouseEvent(event);
        if (!isInsideCanvas(position)) return;
        event.preventDefault();
        selectAstronomicalBodyAt(position);
      };
      // Listen on the host as well as Cesium's canvas: pointer capture can retarget
      // the browser's final click event to the host element.
      host.addEventListener('click', onNativeCanvasClick);
      host.addEventListener('contextmenu', onNativeCanvasContextMenu);
      host.addEventListener('auxclick', onNativeCanvasAuxClick);

      const stepDrone = () => {
        const timestamp = performance.now();
        const current = activeViewer();
        const state = droneStateRef.current;
        if (!current || !state) return;
        // Keep frame timing current while the exit view is shown; prevent hidden simulation drift.
        if (exitScreenOpenRef.current) {
          lastDroneFrameTimestamp = timestamp;
          return;
        }
        const celestialVisualDistance = getCelestialVisualDistance(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );
        const previous = lastDroneFrameTimestamp ?? timestamp;
        const elapsedSeconds = Math.max(0, (timestamp - previous) / 1000);
        const dt = clamp(elapsedSeconds, 0, 0.05);
        const lookFrustum = current.camera.frustum;
        const lookFovDegrees = 'fov' in lookFrustum && typeof lookFrustum.fov === 'number'
          ? CesiumMath.toDegrees(lookFrustum.fov)
          : opticsFovRef.current;
        const lookFovScale = getDroneLookFovScale(lookFovDegrees);
        lastDroneFrameTimestamp = timestamp;

        if (dt > 0) {
          let forward = 0;
          let right = 0;
          let accelerationEast = 0;
          let accelerationNorth = 0;
          let accelerationUp = 0;
          let speedNow = 0;
          const orbitalMotion = orbitalMotionRef.current;
          if (orbitalMotion) {
            // Exact circular two-body propagation in an inertial frame. The
            // ECEF conversion below lets Cesium render Earth rotating beneath LEO;
            // the GEO angular rate matches Earth rotation by construction.
            orbitalMotion.elapsedSeconds += elapsedSeconds;
            const phase = orbitalMotion.angularRateRadS * orbitalMotion.elapsedSeconds;
            const cosPhase = Math.cos(phase);
            const sinPhase = Math.sin(phase);
            const radius = orbitalMotion.radiusM;
            const inertialPosition = new Cartesian3(
              radius * (orbitalMotion.radialUnitEci.x * cosPhase + orbitalMotion.tangentUnitEci.x * sinPhase),
              radius * (orbitalMotion.radialUnitEci.y * cosPhase + orbitalMotion.tangentUnitEci.y * sinPhase),
              radius * (orbitalMotion.radialUnitEci.z * cosPhase + orbitalMotion.tangentUnitEci.z * sinPhase),
            );
            const orbitalSpeed = orbitalMotion.angularRateRadS * radius;
            const inertialVelocity = new Cartesian3(
              orbitalSpeed * (-orbitalMotion.radialUnitEci.x * sinPhase + orbitalMotion.tangentUnitEci.x * cosPhase),
              orbitalSpeed * (-orbitalMotion.radialUnitEci.y * sinPhase + orbitalMotion.tangentUnitEci.y * cosPhase),
              orbitalSpeed * (-orbitalMotion.radialUnitEci.z * sinPhase + orbitalMotion.tangentUnitEci.z * cosPhase),
            );

            const earthAngle = EARTH_ROTATION_RATE_RAD_S * orbitalMotion.elapsedSeconds;
            const cosEarth = Math.cos(earthAngle);
            const sinEarth = Math.sin(earthAngle);
            const earthFixedPosition = new Cartesian3(
              cosEarth * inertialPosition.x + sinEarth * inertialPosition.y,
              -sinEarth * inertialPosition.x + cosEarth * inertialPosition.y,
              inertialPosition.z,
            );
            // Keep the inertial orbital velocity for speed/heading telemetry;
            // GEO has zero ground-relative speed but still travels at ~3.07 km/s.
            const earthFixedInertialVelocity = new Cartesian3(
              cosEarth * inertialVelocity.x + sinEarth * inertialVelocity.y,
              -sinEarth * inertialVelocity.x + cosEarth * inertialVelocity.y,
              inertialVelocity.z,
            );
            const cartographic = Cartographic.fromCartesian(earthFixedPosition, Ellipsoid.WGS84);
            if (cartographic) {
              state.latitude = CesiumMath.toDegrees(cartographic.latitude);
              state.longitude = wrapLongitude(CesiumMath.toDegrees(cartographic.longitude));
              state.altitude = cartographic.height;
            }
            const latRad = CesiumMath.toRadians(state.latitude);
            const lonRad = CesiumMath.toRadians(state.longitude);
            const sinLat = Math.sin(latRad);
            const cosLat = Math.cos(latRad);
            const sinLon = Math.sin(lonRad);
            const cosLon = Math.cos(lonRad);
            const east = new Cartesian3(-sinLon, cosLon, 0);
            const north = new Cartesian3(-sinLat * cosLon, -sinLat * sinLon, cosLat);
            const up = new Cartesian3(cosLat * cosLon, cosLat * sinLon, sinLat);
            state.velocityEast = Cartesian3.dot(earthFixedInertialVelocity, east);
            state.velocityNorth = Cartesian3.dot(earthFixedInertialVelocity, north);
            state.velocityUp = Cartesian3.dot(earthFixedInertialVelocity, up);
            const orbitalTrackHeading = Math.atan2(state.velocityEast, state.velocityNorth);
            if (dronePointerRef.current.active) {
              orbitalMotion.lookYawOffsetRad += dronePointerRef.current.dx * DRONE_LOOK_YAW_SENSITIVITY * lookFovScale * mouseSensitivityRef.current;
              orbitalMotion.lookPitchRad = clamp(
                orbitalMotion.lookPitchRad - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY * lookFovScale * mouseSensitivityRef.current,
                CesiumMath.toRadians(-89),
                CesiumMath.toRadians(89),
              );
              dronePointerRef.current.dx = 0;
              dronePointerRef.current.dy = 0;
            }
            state.heading = ((orbitalTrackHeading + orbitalMotion.lookYawOffsetRad) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
            // Camera-only pitch. The model matrix below is still built with
            // zero pitch and roll, preserving the permanent belly-to-Earth attitude.
            state.pitch = orbitalMotion.lookPitchRad;
            droneAltitudeOffsetRef.current = state.altitude - droneReferenceElevationRef.current;
            speedNow = orbitalMotion.orbitalSpeedMps;
          } else {
          // Read each physical key independently. No watchdog timeout is used:
          // keyup, window blur and page visibility changes release the controls.
          const timelapseCaptureActive = videoExportTimelapseLockRef.current || videoExportSessionRef.current?.mode === 'timelapse';
          if (timelapseCaptureActive) {
            state.velocityEast = 0;
            state.velocityNorth = 0;
            state.velocityUp = 0;
            dronePointerRef.current.active = false;
            dronePointerRef.current.dx = 0;
            dronePointerRef.current.dy = 0;
          }
          const flightControlsEnabled = cameraModeRef.current !== 'overhead';
          const isDown = (code: string, fallback: string) =>
            flightControlsEnabled && !timelapseCaptureActive && (keys.has(code) || keys.has(fallback));
          const joystick = droneJoystickRef.current;
          if (!flightControlsEnabled) {
            // Defensive per-frame reset: stale touch/key state cannot move or yaw the drone.
            state.velocityEast = 0;
            state.velocityNorth = 0;
            state.velocityUp = 0;
            joystick.leftX = 0;
            joystick.leftY = 0;
            joystick.rightX = 0;
            joystick.rightY = 0;
          }
          forward = flightControlsEnabled
            ? clamp(Number(isDown('KeyW', 'w')) - Number(isDown('KeyS', 's')) - joystick.leftY, -1, 1)
            : 0;
          right = flightControlsEnabled
            ? clamp(Number(isDown('KeyD', 'd')) - Number(isDown('KeyA', 'a')) + joystick.leftX, -1, 1)
            : 0;
          const vertical = flightControlsEnabled
            ? clamp(Number(isDown('KeyE', 'e')) - Number(isDown('KeyQ', 'q')) - joystick.rightY, -1, 1)
            : 0;
          // The right stick and keyboard Z/X yaw the aircraft; positive is right/clockwise.
          // X rotates right; Z rotates left. Holding a key gives a steady 110°/s turn.
          // Keyboard yaw is flight-only and is disabled in Top View by flightControlsEnabled.
          const keyboardYaw = Number(isDown('KeyX', 'x')) - Number(isDown('KeyZ', 'z'));
          const yawInput = flightControlsEnabled
            ? clamp(joystick.rightX + keyboardYaw, -1, 1)
            : 0;
          if (Math.abs(yawInput) > 0.001) {
            state.heading = ((state.heading + yawInput * DRONE_VIRTUAL_YAW_RATE_RAD_S * dt) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
          }
          const boost = flightControlsEnabled && (isDown('ShiftLeft', 'shift') || isDown('ShiftRight', 'shift')) ? 2 : 1;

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
          accelerationEast = (forward * sinH + right * cosH) * DRONE_ACCELERATION_MPS2 * boost;
          accelerationNorth = (forward * cosH - right * sinH) * DRONE_ACCELERATION_MPS2 * boost;
          accelerationUp = vertical * DRONE_ACCELERATION_MPS2 * boost;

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

          // DRONE_300_KMH_AND_CESIUM_OSM_BUILDINGS_3D_V13 — Shift boosts acceleration only; hard top speed is always 300 km/h.
          const maxSpeed = DRONE_MAX_SPEED_MPS;
          speedNow = Math.hypot(
            state.velocityEast,
            state.velocityNorth,
            state.velocityUp,
          );
          if (speedNow > maxSpeed) {
            const ratio = maxSpeed / speedNow;
            state.velocityEast *= ratio;
            state.velocityNorth *= ratio;
            state.velocityUp *= ratio;
            speedNow = maxSpeed;
          }

          // Vertical movement is measured from the fixed launch/teleport reference,
          // not from the terrain mesh under the aircraft. Cesium terrain tiles can
          // change elevation slightly when their LOD is refined; that must never
          // feed back into the aircraft's world altitude while it is in flight.
          const previousReferenceOffset = droneAltitudeOffsetRef.current;
          let nextReferenceOffset = clamp(
            previousReferenceOffset + state.velocityUp * dt,
            DRONE_MIN_REFERENCE_OFFSET_M,
            DRONE_MAX_REFERENCE_OFFSET_M,
          );
          if ((nextReferenceOffset <= DRONE_MIN_REFERENCE_OFFSET_M && state.velocityUp < 0) ||
              (nextReferenceOffset >= DRONE_MAX_REFERENCE_OFFSET_M && state.velocityUp > 0)) {
            state.velocityUp = 0;
          }
          // CONTINUOUS_NATURAL_TERRAIN_COLLISION_V60
          // Resolve contact from the cached terrain corridor only. Moving samples
          // keep the existing 7-point / 300 ms budget; hovering remains 1 point / 600 ms.
          const terrainGuard = naturalTerrainGuardAnchor;
          if (terrainGuard && timestamp - terrainGuard.sampledAt <= 1500 && terrainGuard.samples.length > 0) {
            const guardLatitudeRad = CesiumMath.toRadians(terrainGuard.latitude);
            const northFromAnchorM = CesiumMath.toRadians(state.latitude - terrainGuard.latitude) * Ellipsoid.WGS84.maximumRadius;
            const eastFromAnchorM = CesiumMath.toRadians(wrapLongitude(state.longitude - terrainGuard.longitude)) *
              Ellipsoid.WGS84.maximumRadius * Math.max(0.01, Math.cos(guardLatitudeRad));
            const alongTrackM = eastFromAnchorM * terrainGuard.eastUnit + northFromAnchorM * terrainGuard.northUnit;
            const crossTrackM = -eastFromAnchorM * terrainGuard.northUnit + northFromAnchorM * terrainGuard.eastUnit;
            const currentHorizontalSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
            const guardForwardSpeed = state.velocityEast * terrainGuard.eastUnit + state.velocityNorth * terrainGuard.northUnit;
            const guardHeadingAligned = currentHorizontalSpeed < 0.75 ||
              guardForwardSpeed / Math.max(0.001, currentHorizontalSpeed) >= 0.35;
            const skinM = DRONE_NATURAL_TERRAIN_CLEARANCE_M;

            // Use the nearest bracketing profile samples to estimate both height
            // and the slope along the actual direction of travel.
            let terrainAtCurrentM: number | undefined;
            let terrainSlope = 0;
            let before: { distanceM: number; heightM: number } | undefined;
            let after: { distanceM: number; heightM: number } | undefined;
            if (Math.abs(crossTrackM) <= 8 && guardHeadingAligned &&
                alongTrackM >= -8 && alongTrackM <= terrainGuard.lookAheadM + 8) {
              for (const point of terrainGuard.samples) {
                if (point.distanceM <= alongTrackM && (!before || point.distanceM > before.distanceM)) before = point;
                if (point.distanceM >= alongTrackM && (!after || point.distanceM < after.distanceM)) after = point;
              }
              if (terrainGuard.samples.length === 1) {
                const distanceFromSample = horizontalDistanceMeters(
                  state.latitude, state.longitude,
                  terrainGuard.latitude, terrainGuard.longitude,
                );
                if (distanceFromSample <= 8) terrainAtCurrentM = terrainGuard.samples[0].heightM;
              } else {
                // At the ends of the corridor, use the closest segment rather than
                // dropping the collision profile at the first/last sample.
                if (!before) {
                  before = terrainGuard.samples[0];
                  after = terrainGuard.samples[1];
                } else if (!after) {
                  before = terrainGuard.samples[terrainGuard.samples.length - 2];
                  after = terrainGuard.samples[terrainGuard.samples.length - 1];
                }
                if (before && after) {
                  const span = after.distanceM - before.distanceM;
                  const t = span > 1e-6 ? clamp((alongTrackM - before.distanceM) / span, 0, 1) : 0;
                  terrainAtCurrentM = before.heightM + (after.heightM - before.heightM) * t;
                  if (span > 1e-4) terrainSlope = clamp((after.heightM - before.heightM) / span, -2.0, 2.0);
                }
              }
            }

            // Project velocity onto the local terrain tangent plane. Unlike the old
            // full horizontal stop, this removes only motion directed into the slope,
            // preserving the component that carries the aircraft along the surface.
            const projectVelocityOutOfTerrain = (slopeAlongTrack: number): boolean => {
              const normalLength = Math.sqrt(1 + slopeAlongTrack * slopeAlongTrack);
              const normalEast = -slopeAlongTrack * terrainGuard.eastUnit / normalLength;
              const normalNorth = -slopeAlongTrack * terrainGuard.northUnit / normalLength;
              const normalUp = 1 / normalLength;
              const inwardNormalSpeed = state.velocityEast * normalEast +
                state.velocityNorth * normalNorth + state.velocityUp * normalUp;
              if (inwardNormalSpeed >= -0.0001) return false;
              state.velocityEast -= inwardNormalSpeed * normalEast;
              state.velocityNorth -= inwardNormalSpeed * normalNorth;
              state.velocityUp -= inwardNormalSpeed * normalUp;
              return true;
            };

            const absoluteAltitudeBeforeStep = state.altitude;
            const previousOffsetForCollision = droneAltitudeOffsetRef.current;
            const proposedAbsoluteAltitude = droneReferenceElevationRef.current + nextReferenceOffset;
            if (terrainAtCurrentM !== undefined) {
              const contactAltitude = terrainAtCurrentM + skinM;
              const penetratedM = contactAltitude - absoluteAltitudeBeforeStep;
              const crossedSurfaceThisFrame = absoluteAltitudeBeforeStep >= contactAltitude &&
                proposedAbsoluteAltitude <= contactAltitude;
              const alreadyPenetrating = penetratedM > 0.01;
              if (crossedSurfaceThisFrame || alreadyPenetrating) {
                projectVelocityOutOfTerrain(terrainSlope);
                // Re-integrate the corrected vertical component. For an aircraft
                // already below the cached surface, recover at a bounded rate so a
                // refreshed/LOD-refined sample can never teleport it vertically.
                const projectedOffset = previousOffsetForCollision + state.velocityUp * dt;
                nextReferenceOffset = clamp(Math.max(nextReferenceOffset, projectedOffset),
                  DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
                if (alreadyPenetrating) {
                  const recoveryStepM = Math.min(
                    penetratedM,
                    Math.min(0.06, Math.max(0.004, dt * 1.2)),
                  );
                  nextReferenceOffset = clamp(Math.max(nextReferenceOffset,
                    previousOffsetForCollision + recoveryStepM),
                    DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
                }
              }
            }

            // Predict only over a short sweep-like horizon. The old 0.45 s test
            // reacted too early and stopped flight well before contact. The cached
            // profile still extends farther ahead to cover asynchronous tile latency.
            const stillAlignedWithSampledPath = currentHorizontalSpeed >= 0.75 &&
              guardForwardSpeed / Math.max(0.001, currentHorizontalSpeed) >= 0.55 &&
              Math.abs(crossTrackM) <= 8;
            if (stillAlignedWithSampledPath && terrainGuard.samples.length >= 2) {
              const predictionHorizonM = Math.min(
                terrainGuard.lookAheadM,
                Math.max(3, currentHorizontalSpeed * 0.22 + 1.5),
              );
              for (let sampleIndex = 0; sampleIndex < terrainGuard.samples.length; sampleIndex += 1) {
                const point = terrainGuard.samples[sampleIndex];
                const aheadM = point.distanceM - alongTrackM;
                if (aheadM < 0.5 || aheadM > predictionHorizonM) continue;
                const secondsToPoint = aheadM / Math.max(0.75, currentHorizontalSpeed);
                const predictedAltitude = absoluteAltitudeBeforeStep + state.velocityUp * secondsToPoint;
                if (predictedAltitude <= point.heightM + skinM) {
                  const left = terrainGuard.samples[Math.max(0, sampleIndex - 1)];
                  const right = terrainGuard.samples[Math.min(terrainGuard.samples.length - 1, sampleIndex + 1)];
                  const slopeSpan = right.distanceM - left.distanceM;
                  const impactSlope = slopeSpan > 1e-4
                    ? clamp((right.heightM - left.heightM) / slopeSpan, -2.0, 2.0)
                    : terrainSlope;
                  if (projectVelocityOutOfTerrain(impactSlope)) {
                    const projectedOffset = previousOffsetForCollision + state.velocityUp * dt;
                    nextReferenceOffset = clamp(Math.max(nextReferenceOffset, projectedOffset),
                      DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
                  }
                  break;
                }
              }
            }
          }

          // Reuse the last 3D hit between the existing 80 ms scene queries.
          // A near-tangential turn releases the latch so the drone can slide along a wall.
          let maxHorizontalCollisionStepM: number | null = null;
          if (buildingCollisionBlockDirection) {
            const latchSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
            const latchAlignment = latchSpeed > 0.75
              ? (state.velocityEast * buildingCollisionBlockDirection.east +
                 state.velocityNorth * buildingCollisionBlockDirection.north) / latchSpeed
              : -1;
            if (timestamp - buildingCollisionBlockAt <= 250 &&
                simulatorSettingsRef.current.buildingCollisionsEnabled &&
                cameraModeRef.current !== 'overhead' && latchAlignment >= 0.20) {
              maxHorizontalCollisionStepM = 0;
            } else {
              buildingCollisionBlockDirection = null;
            }
          }

          // PHOTOREALISTIC_3D_TILE_COLLISION_V20
          // Scene.sampleHeight samples the currently rendered globe/3D Tiles surface.
          // Probe the drone's current footprint plus a short predicted path so it
          // cannot pass through a building between animation frames at 300 km/h.
          // Top view is camera/map navigation only: do not run any scene-height
          // or photorealistic-building collision queries while it is active.
          // OPTIONAL_PHOTOREALISTIC_BUILDING_COLLISIONS_V22
          // Expensive scene-height queries are opt-in. Top View is always query-free.
          if (simulatorSettingsRef.current.buildingCollisionsEnabled &&
              cameraModeRef.current !== 'overhead' &&
              photorealisticTileset && !photorealisticTileset.isDestroyed() &&
              current.scene.sampleHeightSupported &&
              timestamp - lastBuildingCollisionCheckAt >= DRONE_BUILDING_COLLISION_INTERVAL_MS) {
            lastBuildingCollisionCheckAt = timestamp;
            const horizontalSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
            const predictedAltitude = droneReferenceElevationRef.current + nextReferenceOffset;
            const latitudeRadForCollision = CesiumMath.toRadians(state.latitude);
            const earthRadiusForCollision = Ellipsoid.WGS84.maximumRadius;
            const metresPerRadianLongitude = earthRadiusForCollision * Math.max(0.01, Math.cos(latitudeRadForCollision));
            const lookAheadDistance = Math.max(2.5, horizontalSpeed * DRONE_BUILDING_COLLISION_LOOKAHEAD_SECONDS + 2.0);
            const sampleCount = horizontalSpeed > 0.5
              ? Math.min(7, Math.max(2, Math.ceil(lookAheadDistance / 3.0)))
              : 0;
            const collisionExclusions: object[] = [];
            // Keep the photorealistic tileset as the collision surface, but ignore
            // the drone and other visual-only scene primitives (eclipse cones, stars, etc.).
            for (let primitiveIndex = 0; primitiveIndex < current.scene.primitives.length; primitiveIndex += 1) {
              const scenePrimitive = current.scene.primitives.get(primitiveIndex);
              if (scenePrimitive && scenePrimitive !== photorealisticTileset) collisionExclusions.push(scenePrimitive);
            }
            const collisionDroneEntity = droneEntityRef.current;
            const collisionDroneModel = droneModelRigRef.current?.model;
            if (collisionDroneEntity) collisionExclusions.push(collisionDroneEntity);
            if (collisionDroneModel) collisionExclusions.push(collisionDroneModel);
            let currentSurfaceHeight: number | undefined;
            let pathBlocked = false;
            let blockedDistanceM: number | null = null;
            for (let sampleIndex = 0; sampleIndex <= sampleCount; sampleIndex += 1) {
              const distanceAlongPath = sampleCount > 0 ? lookAheadDistance * sampleIndex / sampleCount : 0;
              const eastDistance = horizontalSpeed > 0.5 ? state.velocityEast / horizontalSpeed * distanceAlongPath : 0;
              const northDistance = horizontalSpeed > 0.5 ? state.velocityNorth / horizontalSpeed * distanceAlongPath : 0;
              const sampleLatitude = clamp(
                state.latitude + (northDistance / earthRadiusForCollision) * CesiumMath.DEGREES_PER_RADIAN,
                -89.9,
                89.9,
              );
              const sampleLongitude = wrapLongitude(
                state.longitude + (eastDistance / metresPerRadianLongitude) * CesiumMath.DEGREES_PER_RADIAN,
              );
              let sampledSurfaceHeight: number | undefined;
              try {
                sampledSurfaceHeight = current.scene.sampleHeight(
                  Cartographic.fromDegrees(sampleLongitude, sampleLatitude, 0),
                  collisionExclusions,
                  DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M,
                );
              } catch (collisionSampleError) {
                // A missing/unready tile must not freeze flight or stop the render loop.
                sampledSurfaceHeight = undefined;
              }
              if (typeof sampledSurfaceHeight !== 'number' || !Number.isFinite(sampledSurfaceHeight)) continue;
              if (sampleIndex === 0) {
                currentSurfaceHeight = sampledSurfaceHeight;
              } else if (predictedAltitude < sampledSurfaceHeight + DRONE_BUILDING_COLLISION_CLEARANCE_M) {
                pathBlocked = true;
                blockedDistanceM = distanceAlongPath;
                break;
              }
            }
            // If already over a roof/terrain and descending into it, land gently
            // on the sampled surface instead of allowing the drone to clip through.
            if (currentSurfaceHeight !== undefined &&
                predictedAltitude < currentSurfaceHeight + DRONE_BUILDING_COLLISION_CLEARANCE_M) {
              const safeOffset = currentSurfaceHeight + DRONE_BUILDING_COLLISION_CLEARANCE_M - droneReferenceElevationRef.current;
              // Recover from a late 3D Tiles hit gradually. A newly refined roof
              // sample must not snap the aircraft several metres in one frame.
              const maxSurfaceRecoveryM = Math.min(0.06, Math.max(0.004, dt * 1.2));
              const boundedSafeOffset = Math.min(safeOffset, nextReferenceOffset + maxSurfaceRecoveryM);
              nextReferenceOffset = clamp(Math.max(nextReferenceOffset, boundedSafeOffset),
                DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
              if (state.velocityUp < 0) state.velocityUp = 0;
            }
            // Preserve velocity at contact. Clamp only the current frame's swept
            // displacement and keep a short latch until the pilot turns along the face.
            if (pathBlocked) {
              const blockSpeed = Math.hypot(state.velocityEast, state.velocityNorth);
              if (blockSpeed > 1e-6) {
                if (maxHorizontalCollisionStepM === null) {
                  maxHorizontalCollisionStepM = Math.max(0, (blockedDistanceM ?? 0) - 0.55);
                }
                buildingCollisionBlockDirection = {
                  east: state.velocityEast / blockSpeed,
                  north: state.velocityNorth / blockSpeed,
                };
                buildingCollisionBlockAt = timestamp;
              }
            } else {
              buildingCollisionBlockDirection = null;
            }
          }
          speedNow = Math.hypot(state.velocityEast, state.velocityNorth, state.velocityUp);
          droneAltitudeOffsetRef.current = nextReferenceOffset;
          // Integrate in the WGS84 local tangent frame: east/north metres -> lon/lat.
          const latitudeRad = CesiumMath.toRadians(state.latitude);
          // Distances are divided by metres-per-radian, then converted to degrees.
          // The previous code used metres-per-degree AND multiplied by degrees-per-radian,
          // creating a 57.3x movement error and sampling terrain several kilometres away.
          const earthRadiusM = Ellipsoid.WGS84.maximumRadius;
          const metersPerRadianLat = earthRadiusM;
          const metersPerRadianLon = earthRadiusM * Math.max(0.01, Math.cos(latitudeRad));
          const intendedHorizontalStepM = Math.hypot(state.velocityEast, state.velocityNorth) * dt;
          const horizontalStepScale = maxHorizontalCollisionStepM !== null && intendedHorizontalStepM > 1e-6
            ? Math.min(1, maxHorizontalCollisionStepM / intendedHorizontalStepM)
            : 1;
          state.longitude = wrapLongitude(
            state.longitude + (state.velocityEast * dt * horizontalStepScale / metersPerRadianLon) * CesiumMath.DEGREES_PER_RADIAN,
          );
          state.latitude = clamp(
            state.latitude + (state.velocityNorth * dt * horizontalStepScale / metersPerRadianLat) * CesiumMath.DEGREES_PER_RADIAN,
            -89.9,
            89.9,
          );
          state.altitude = droneReferenceElevationRef.current + droneAltitudeOffsetRef.current;

          // CONTINUOUS_NATURAL_TERRAIN_COLLISION_V56
          // Keep the corridor fresh at 300 ms while moving and 600 ms while
          // hovering. This is a single asynchronous batch, not per-frame work.
          const naturalTerrainProvider = terrainProviderRef.current;
          const naturalTerrainRefreshInterval = Math.hypot(state.velocityEast, state.velocityNorth) >= 0.75
            ? DRONE_NATURAL_TERRAIN_REFRESH_MS
            : DRONE_NATURAL_TERRAIN_STATIONARY_REFRESH_MS;
          if (naturalTerrainProvider && !orbitalMotion && cameraModeRef.current !== 'overhead' &&
              !naturalTerrainGuardInFlight &&
              timestamp - lastNaturalTerrainGuardRequestAt >= naturalTerrainRefreshInterval) {
            requestNaturalTerrainGuardSample(current, naturalTerrainProvider, state, timestamp);
          }

          if (dronePointerRef.current.active) {
            state.heading = (state.heading + dronePointerRef.current.dx * DRONE_LOOK_YAW_SENSITIVITY * lookFovScale * mouseSensitivityRef.current) % (Math.PI * 2);
            state.pitch = clamp(state.pitch - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY * lookFovScale * mouseSensitivityRef.current, DRONE_LOOK_PITCH_MIN_RAD, DRONE_LOOK_PITCH_MAX_RAD);
            dronePointerRef.current.dx = 0;
            dronePointerRef.current.dy = 0;
          }

          // Do not query terrain here. The vertical reference is frozen until the
          // next explicit spawn/teleport, so terrain LOD refinement cannot move the
          // aircraft up/down as the globe streams in detail.

          }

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
          const celestialFrameTime = JulianDate.clone(current.clock.currentTime);
          const celestialDeltaSeconds = celestialSampleTimeRef.current
            ? JulianDate.secondsDifference(celestialFrameTime, celestialSampleTimeRef.current)
            : 0;
          const previousCelestialPositions = celestialPreviousPositionsRef.current;
          const previousCelestialSampleTime = celestialPreviousSampleTimeRef.current;
          const previousCelestialStep = celestialPreviousSampleStepSecondsRef.current;
          const sampleBlendT = clamp((timestamp - celestialSampleBlendStartRef.current) / 450, 0, 1);
          const sampleBlendWeight = sampleBlendT * sampleBlendT * sampleBlendT *
            (sampleBlendT * (sampleBlendT * 6 - 15) + 10);
          const blendPreviousSample = Boolean(
            previousCelestialPositions && previousCelestialSampleTime && sampleBlendT < 1,
          );
          if (!blendPreviousSample) {
            celestialPreviousPositionsRef.current = null;
            celestialPreviousSampleTimeRef.current = null;
          }
          const celestialDirectionsEnu: Record<string, Cartesian3> = {};
          const celestialTargetsEcef: Record<string, Cartesian3> = {};
          if (celestialSampleTimeRef.current) {
            const fixedToEnu = Matrix4.inverseTransformation(droneEnuFrame, new Matrix4());
            for (const [bodyName, body] of Object.entries(celestialPositionsRef.current)) {
              let ecefKm = interpolateCelestialEcefKm(
                body.position_ecef_samples_km,
                celestialDeltaSeconds,
                celestialSampleStepSecondsRef.current,
              );
              if (!ecefKm) continue;
              const previousBody = previousCelestialPositions?.[bodyName];
              if (blendPreviousSample && previousBody && previousCelestialSampleTime) {
                const previousDeltaSeconds = JulianDate.secondsDifference(
                  celestialFrameTime,
                  previousCelestialSampleTime,
                );
                const previousWindowSeconds = previousCelestialStep * ((previousBody.position_ecef_samples_km.length - 1) / 2);
                if (Math.abs(previousDeltaSeconds) <= previousWindowSeconds) {
                  const previousEcefKm = interpolateCelestialEcefKm(
                    previousBody.position_ecef_samples_km,
                    previousDeltaSeconds,
                    previousCelestialStep,
                  );
                  if (previousEcefKm) {
                    ecefKm = Cartesian3.lerp(previousEcefKm, ecefKm, sampleBlendWeight, new Cartesian3());
                  }
                }
              }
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
          // Freeze this frame's DE441 target positions for the preRender camera + geometry pass.
          celestialFrameTargetsEcefRef.current = celestialTargetsEcef;
          // Run after DE441 interpolation but before Cesium updates its primitive collection.
          // Never use celestialRenderPositionsRef: those are camera-relative visual proxies.
          solarEclipseShadowRef.current?.update(
            celestialTargetsEcef.Sun,
            celestialTargetsEcef.Moon,
            celestialPositionsRef.current.Sun?.physical_radius_km ?? 695_700,
            celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
          );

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
            // with the current DE441 topocentric altitude/azimuth of the selected body.
            cameraOffsetEnu = new Cartesian3(0, 0, 2.5);
            directionEnu = celestialDirectionsEnu[opticsTargetRef.current]
              ? Cartesian3.clone(celestialDirectionsEnu[opticsTargetRef.current], new Cartesian3())
              : new Cartesian3(...trackedBody.direction_enu);
            Cartesian3.normalize(directionEnu, directionEnu);
            // LEVEL_CELESTIAL_TRACKING_HORIZON_V1
            // Use local zenith as screen-up so the astronomical horizon stays
            // horizontal instead of preserving roll accumulated by the camera.
            // directionEnu is expressed in East/North/Up coordinates.
            const localZenith = new Cartesian3(0, 0, 1);
            upEnu = Cartesian3.subtract(
              localZenith,
              Cartesian3.multiplyByScalar(
                directionEnu,
                Cartesian3.dot(localZenith, directionEnu),
                new Cartesian3(),
              ),
              new Cartesian3(),
            );
            // At/very near zenith the projected zenith vector approaches zero.
            // Use local north as a deterministic roll reference in that case.
            if (Cartesian3.magnitudeSquared(upEnu) < 1e-6) {
              const localNorth = new Cartesian3(0, 1, 0);
              upEnu = Cartesian3.subtract(
                localNorth,
                Cartesian3.multiplyByScalar(
                  directionEnu,
                  Cartesian3.dot(localNorth, directionEnu),
                  new Cartesian3(),
                ),
                new Cartesian3(),
              );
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
          } else if (cameraModeRef.current === 'fpv') {
            // FPV: put the camera just above the drone and use the pilot heading/pitch.
            cameraOffsetEnu = new Cartesian3(0, 0, 1.6);
            const fpvPitch = clamp(state.pitch, CesiumMath.toRadians(-80), CesiumMath.toRadians(80));
            const fpvCosPitch = Math.cos(fpvPitch);
            const fpvSinPitch = Math.sin(fpvPitch);
            directionEnu = new Cartesian3(
              Math.sin(state.heading) * fpvCosPitch,
              Math.cos(state.heading) * fpvCosPitch,
              fpvSinPitch,
            );
            upEnu = new Cartesian3(
              -Math.sin(state.heading) * fpvSinPitch,
              -Math.cos(state.heading) * fpvSinPitch,
              fpvCosPitch,
            );
          } else if (cameraModeRef.current === 'orbit') {
            // CINEMATIC: a stable, extended chase camera. It does not orbit the drone.
            const cinematicDistance = 22;
            cameraOffsetEnu = new Cartesian3(
              -Math.sin(state.heading) * cinematicDistance,
              -Math.cos(state.heading) * cinematicDistance,
              8,
            );
            const cinematicPitch = clamp(
              -Math.atan2(8, 22) + state.pitch,
              CesiumMath.toRadians(GROUND_CAMERA_MIN_PITCH_DEG),
              CesiumMath.toRadians(GROUND_CAMERA_MAX_PITCH_DEG),
            );
            const cinematicCosPitch = Math.cos(cinematicPitch);
            const cinematicSinPitch = Math.sin(cinematicPitch);
            directionEnu = new Cartesian3(
              Math.sin(state.heading) * cinematicCosPitch,
              Math.cos(state.heading) * cinematicCosPitch,
              cinematicSinPitch,
            );
            upEnu = new Cartesian3(
              -Math.sin(state.heading) * cinematicSinPitch,
              -Math.cos(state.heading) * cinematicSinPitch,
              cinematicCosPitch,
            );
          } else if (cameraModeRef.current === 'leo' || cameraModeRef.current === 'geo') {
            // Orbital look: the drone stays nadir-aligned; mouse drag controls its
            // yaw around local up and the independent camera pitch/gimbal.
            const orbitalLookPitch = clamp(
              state.pitch,
              CesiumMath.toRadians(-89),
              CesiumMath.toRadians(89),
            );
            const orbitalLookCos = Math.cos(orbitalLookPitch);
            const orbitalLookSin = Math.sin(orbitalLookPitch);
            cameraOffsetEnu = new Cartesian3(
              -Math.sin(state.heading) * 2.5,
              -Math.cos(state.heading) * 2.5,
              1.8,
            );
            directionEnu = new Cartesian3(
              Math.sin(state.heading) * orbitalLookCos,
              Math.cos(state.heading) * orbitalLookCos,
              orbitalLookSin,
            );
            upEnu = new Cartesian3(
              -Math.sin(state.heading) * orbitalLookSin,
              -Math.cos(state.heading) * orbitalLookSin,
              orbitalLookCos,
            );
          } else {
            // Satellite / nadir view (the original overhead camera).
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
          // Refresh terrain only when the drone has moved meaningfully, or once
          // when Google Photorealistic Tiles become available. This is asynchronous
          // and never feeds back into the physical flight altitude.
          const aglTerrainProvider = terrainProviderRef.current;
          if (aglTerrainProvider && !orbitalMotion && cameraModeRef.current !== 'overhead' &&
              !localGroundSampleInFlight && timestamp - lastLocalGroundSampleAt >= 800) {
            const distanceFromSample = localGroundSample
              ? horizontalDistanceMeters(state.latitude, state.longitude, localGroundSample.latitude, localGroundSample.longitude)
              : Number.POSITIVE_INFINITY;
            const photorealisticReady = Boolean(
              photorealisticTileset && !photorealisticTileset.isDestroyed() && current.scene.sampleHeightSupported,
            );
            const needsPhotorealisticRefresh = photorealisticReady &&
              localGroundSample?.source !== 'google-photorealistic-3d-tiles' &&
              timestamp - lastPhotorealisticGroundAttemptAt >= 5000;
            const needsPositionRefresh = !localGroundSample || distanceFromSample >= 30;
            if (needsPositionRefresh || needsPhotorealisticRefresh) {
              localGroundSampleInFlight = true;
              lastLocalGroundSampleAt = timestamp;
              if (needsPhotorealisticRefresh) lastPhotorealisticGroundAttemptAt = timestamp;
              const requestedLatitude = state.latitude;
              const requestedLongitude = state.longitude;
              void sampleVisibleGroundHeight(current, aglTerrainProvider, requestedLongitude, requestedLatitude)
                .then((groundSample) => {
                  const liveState = droneStateRef.current;
                  if (!liveState || activeViewer() !== current) return;
                  const movedDuringSample = horizontalDistanceMeters(
                    requestedLatitude,
                    requestedLongitude,
                    liveState.latitude,
                    liveState.longitude,
                  );
                  // Discard stale asynchronous results after fast movement.
                  if (movedDuringSample > 120) return;
                  localGroundSample = groundSample;
                })
                .catch((sampleError: unknown) => {
                  console.debug('[Drone] Local AGL terrain refresh failed; retaining the last valid terrain sample.', sampleError);
                })
                .finally(() => {
                  localGroundSampleInFlight = false;
                });
            }
          }

          // Planet aim and proxy positions are owned by the single preRender pass (V5).
          telemetryTimer += dt;
          if (telemetryTimer >= 0.2) {
            telemetryTimer = 0;
            setDroneTelemetry({
              // AGL is current WGS84 altitude minus terrain under the current position,
              // not the fixed launch/teleport reference offset.
              altitude: Math.round(currentLocalAglMeters(state) * 10) / 10,
              absoluteAltitude: Math.round(state.altitude * 10) / 10,
              speed: Math.round(Math.hypot(state.velocityEast, state.velocityNorth, state.velocityUp) * 3.6),
              verticalSpeed: Math.round(state.velocityUp * 10) / 10,
              heading: (Math.round(CesiumMath.toDegrees(state.heading)) + 360) % 360,
              latitude: state.latitude,
              longitude: state.longitude,
            });
            setSimulationTime(formatCalendarDateTime(cesiumJulianDateToDate(current.clock.currentTime)));
          }
        }
      };
      // Run flight integration and camera updates immediately before Cesium renders.
      // This keeps the camera transform and terrain frame in sync, avoiding the
      // independent React/browser animation loop that caused visible map judder.
      // CELESTIAL_SINGLE_RENDER_WRITER_V5
      // This is the ONLY writer of celestial proxy position/radius buffers.
      // scene.preRender runs after Cesium's update/input stage and immediately
      // before drawing, so the camera and the rendered body use one frame snapshot.
      onCelestialPreRender = () => {
        const fpsNow = performance.now();
        hudFpsFrameCount += 1;
        const fpsElapsed = fpsNow - hudFpsWindowStart;
        if (fpsElapsed >= 1000) {
          setHudFps(Math.round((hudFpsFrameCount * 1000) / fpsElapsed));
          hudFpsFrameCount = 0;
          hudFpsWindowStart = fpsNow;
        }
        const current = activeViewer();
        if (!current) return;
        const weatherGroundViewEnabled =
          (cameraModeRef.current === 'ground' || cameraModeRef.current === 'fpv') &&
          droneAltitudeOffsetRef.current <= WEATHER_GROUND_VIEW_MAX_AGL_M;
        weatherSystemRef.current?.setViewContext(weatherGroundViewEnabled);
        const targets = celestialFrameTargetsEcefRef.current;
        if (Object.keys(targets).length === 0) return;

        const camera = current.camera;
        const anchorInverse = cameraAnchorInverseRef.current;
        if (!anchorInverse) return;

        // Aim the final camera pose at the selected apparent ECEF direction.
        // Both target and camera position are converted into the same fixed ENU anchor.
        const lockedName = opticsTargetRef.current;
        if (opticsModeRef.current && lockedName !== 'Free (None)') {
          const lockedTargetEcef = targets[lockedName];
          if (lockedTargetEcef) {
            const targetAnchor = Matrix4.multiplyByPoint(
              anchorInverse,
              lockedTargetEcef,
              new Cartesian3(),
            );
            const directionAnchor = Cartesian3.subtract(
              targetAnchor,
              camera.position,
              new Cartesian3(),
            );
            const directionLength = Cartesian3.magnitude(directionAnchor);
            if (Number.isFinite(directionLength) && directionLength > 1) {
              Cartesian3.divideByScalar(directionAnchor, directionLength, directionAnchor);
              Cartesian3.clone(directionAnchor, camera.direction);

              // CELESTIAL_TRACKING_STABLE_LOCAL_UP_AND_STAR_LABELS_V7
              // Do not parallel-transport the previous camera up vector: it is
              // reset by the drone chase-camera writer every frame, which makes
              // the tracking camera inherit heading changes as roll/spin.
              // Build a deterministic horizon frame from the fixed ENU anchor.
              const preferredUp = Math.abs(camera.direction.z) > 0.9999
                ? Cartesian3.UNIT_Y
                : Cartesian3.UNIT_Z;
              const upAnchor = Cartesian3.clone(preferredUp, new Cartesian3());
              Cartesian3.subtract(
                upAnchor,
                Cartesian3.multiplyByScalar(
                  camera.direction,
                  Cartesian3.dot(upAnchor, camera.direction),
                  new Cartesian3(),
                ),
                upAnchor,
              );
              if (Cartesian3.magnitudeSquared(upAnchor) < 1e-12) {
                Cartesian3.clone(Cartesian3.UNIT_X, upAnchor);
                Cartesian3.subtract(
                  upAnchor,
                  Cartesian3.multiplyByScalar(
                    camera.direction,
                    Cartesian3.dot(upAnchor, camera.direction),
                    new Cartesian3(),
                  ),
                  upAnchor,
                );
              }
              if (Cartesian3.magnitudeSquared(upAnchor) > 1e-12) {
                Cartesian3.normalize(upAnchor, camera.up);
                Cartesian3.cross(camera.direction, camera.up, camera.right);
                Cartesian3.normalize(camera.right, camera.right);
                Cartesian3.cross(camera.right, camera.direction, camera.up);
                Cartesian3.normalize(camera.up, camera.up);
              }
            }
          }
        }

        // CELESTIAL_BODY_LABELS_VISIBLE_V1: Sun and Moon names remain visible above their screen-space discs.
// CELESTIAL_PROXY_CAMERA_ORIGIN_ECEF_V1
        // The camera is expressed in the fixed local ENU anchor. Convert that
        // current local position explicitly to ECEF instead of relying on the
        // cached positionWC value during the preRender stage.
        const cameraAnchor = cameraAnchorTransformRef.current;
        const cameraWorldPosition = cameraAnchor
          ? Matrix4.multiplyByPoint(cameraAnchor, camera.position, new Cartesian3())
          : Cartesian3.clone(camera.positionWC, new Cartesian3());
        const visualDistance = getCelestialVisualDistance(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );
        const celestialObserver = droneStateRef.current;
        const celestialObserverEcef = celestialObserver
          ? Cartesian3.fromDegrees(
              celestialObserver.longitude,
              celestialObserver.latitude,
              celestialObserver.altitude,
              Ellipsoid.WGS84,
              new Cartesian3(),
            )
          : cameraWorldPosition;

        for (const [bodyName, targetEcef] of Object.entries(targets)) {
          // All celestial directions use one common topocentric observer origin.
          // Using a camera-local proxy position here can distort the Sun/Moon separation.
          const cameraToBody = Cartesian3.subtract(
            targetEcef,
            celestialObserverEcef,
            new Cartesian3(),
          );
          const cameraDistance = Cartesian3.magnitude(cameraToBody);
          if (!Number.isFinite(cameraDistance) || cameraDistance <= 1) continue;
          Cartesian3.divideByScalar(cameraToBody, cameraDistance, cameraToBody);

          // Keep the Sun proxy slightly behind the Moon proxy. The tiny
          // depth offset restores real foreground/background occlusion during
          // eclipses; the radius is scaled by the same distance, so angular size
          // remains exactly physical.
          const bodyVisualDistance = bodyName === 'Sun'
            ? visualDistance + SOLAR_PROXY_DEPTH_OFFSET_M
            : visualDistance;
          const proxyPosition = Cartesian3.add(
            cameraWorldPosition,
            Cartesian3.multiplyByScalar(cameraToBody, bodyVisualDistance, new Cartesian3()),
            new Cartesian3(),
          );
          const positionBuffer = celestialRenderPositionsRef.current[bodyName] ??
            (celestialRenderPositionsRef.current[bodyName] = new Cartesian3());
          Cartesian3.clone(proxyPosition, positionBuffer);

          const bodyData = celestialPositionsRef.current[bodyName];
          if (bodyData) {
            // DE441 already supplies the apparent angular diameter for this observer.
            // Use it directly so the apparent disc cannot grow with camera-anchor errors.
            // PLANET_ANGULAR_DIAMETER_ARCSEC_VALIDATION_V3
            // Prefer degrees when they agree with the independent arcseconds field.
            // If the backend ever sends inconsistent units, recover degrees from arcsec.
            const reportedDiameterDeg = bodyData.angular_diameter_deg;
            const reportedDiameterArcsec = bodyData.angular_diameter_arcsec;
            const arcsecDiameterDeg = Number.isFinite(reportedDiameterArcsec) && reportedDiameterArcsec > 0
              ? reportedDiameterArcsec / 3600
              : Number.NaN;
            const diameterFieldsDisagree = Number.isFinite(arcsecDiameterDeg) &&
              (!Number.isFinite(reportedDiameterDeg) || reportedDiameterDeg <= 0 ||
                Math.abs(reportedDiameterDeg - arcsecDiameterDeg) > Math.max(1e-7, arcsecDiameterDeg * 0.02));
            const safeDiameterDeg = diameterFieldsDisagree
              ? arcsecDiameterDeg
              : (Number.isFinite(reportedDiameterDeg) && reportedDiameterDeg > 0 ? reportedDiameterDeg : 0);
            const angularRadius = CesiumMath.toRadians(
              clamp(safeDiameterDeg * 0.5, 0, 89.9),
            );
            const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * bodyVisualDistance);
            const radiiBuffer = celestialRenderRadiiRef.current[bodyName] ??
              (celestialRenderRadiiRef.current[bodyName] = new Cartesian3());
            radiiBuffer.x = visualRadiusM;
            radiiBuffer.y = visualRadiusM;
            radiiBuffer.z = visualRadiusM;
          }
        }

        // DE441_EARTH_SURFACE_LIGHTING_V1
        // The default Cesium SunLight uses Cesium's own analytical Sun model.
        // Drive globe illumination from the same DE441 ECEF Sun vector used by
        // the simulator's Sun/Moon discs and astronomical telemetry.
        if (targets.Sun && Cartesian3.magnitudeSquared(targets.Sun) > 0) {
          const sunDirectionFromEarth = Cartesian3.normalize(
            Cartesian3.clone(targets.Sun, new Cartesian3()),
            new Cartesian3(),
          );
          // DirectionalLight.direction is the direction light rays travel
          // (from the Sun toward Earth), so it is the negative of Earth-to-Sun.
          const emittedLightDirection = Cartesian3.negate(
            sunDirectionFromEarth,
            new Cartesian3(),
          );
          const currentSceneLight = current.scene.light;
          if (currentSceneLight instanceof DirectionalLight) {
            Cartesian3.clone(emittedLightDirection, currentSceneLight.direction);
          } else {
            current.scene.light = new DirectionalLight({
              direction: emittedLightDirection,
              intensity: 2.0,
            });
          }
          if (current.scene.globe) {
            current.scene.globe.dynamicAtmosphereLighting = true;
            current.scene.globe.dynamicAtmosphereLightingFromSun = false;
          }
        }

        // Textured Sun/Moon discs use DE441 topocentric angular diameters in screen pixels.
        // Their positions use the same physical ECEF snapshot as the shadow and eclipse calculations.
        const liveObserver = droneStateRef.current;
        if (targets.Sun && targets.Moon && liveObserver) {
          const observerEcef = Cartesian3.fromDegrees(
            liveObserver.longitude, liveObserver.latitude, liveObserver.altitude,
            Ellipsoid.WGS84, new Cartesian3(),
          );
          // CELESTIAL_CAMERA_SPACE_PHYSICAL_RADII_V3
          celestialDiscRendererRef.current?.update({
            camera: current.camera,
            cameraPositionEcef: cameraWorldPosition,
            observerPositionEcef: observerEcef,
            sunEcef: targets.Sun,
            moonEcef: targets.Moon,
            sunAngularDiameterDeg: celestialPositionsRef.current.Sun?.angular_diameter_deg ?? 0.533,
            moonAngularDiameterDeg: celestialPositionsRef.current.Moon?.angular_diameter_deg ?? 0.52,
            sunRadiusKm: celestialPositionsRef.current.Sun?.physical_radius_km ?? 695_700,
            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
            visualDistanceM: visualDistance,
          });
          // PLANETARY_GPU_SPHERES_CLOCK_DRIVEN_V8
          // Use the exact same DE441 camera-relative proxy centres/radii as the
          // former discs, but render them as textured 3D sphere meshes.
          planetaryMeshRendererRef.current?.update({
            time: current.clock.currentTime,
            observerPositionEcef: observerEcef,
            planets: Object.keys(PLANET_TEXTURES)
              .filter((name) => name !== 'Sun' && name !== 'Moon')
              .map((name) => ({
                name,
                positionEcef: celestialRenderPositionsRef.current[name],
                radiusM: celestialRenderRadiiRef.current[name]?.x ?? 0,
                physicalRadiusKm: celestialPositionsRef.current[name]?.physical_radius_km,
                ringOuterRadiusKm: name === 'Saturn'
                  ? celestialPositionsRef.current.Saturn?.ring_outer_radius_km
                  : undefined,
              })),
          });
          eclipseOpticalEffectsRef.current?.update({
            cameraPositionEcef: cameraWorldPosition,
            observerPositionEcef: observerEcef,
            sunEcef: targets.Sun,
            moonEcef: targets.Moon,
            sunRadiusKm: celestialPositionsRef.current.Sun?.physical_radius_km ?? 695_700,
            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
            visualDistanceM: visualDistance,
            enabled: cameraModeRef.current !== 'overhead',
          });
        } else {
          celestialDiscRendererRef.current?.hide();
          eclipseOpticalEffectsRef.current?.hide();
        }

        // Saturn's 3D ring plane is positioned by PlanetaryMeshRenderer.

        const baseFarPlane = getCelestialFarPlane(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );
        // The physical cones extend over the Earth-Moon distance. Expand
        // the far clip only while they are enabled; restore the normal
        // camera-specific far plane as soon as both overlays are disabled.
        const skyGridVisible = skyGridOverlayRef.current?.isVisible() ?? false;
        const starFieldVisible = starFieldOverlayRef.current?.isVisible() ?? false;
        const constellationArtVisible = constellationArtOverlayRef.current?.isVisible() ?? false;
        if (constellationArtVisible) current.scene.globe.depthTestAgainstTerrain = true;
        // STELLAR_SKY_FAR_PLANE_COMBINED_V2
        const earthShadowFarPlane = cameraModeRef.current === 'overhead' &&
          (showEarthUmbraConeRef.current || showEarthPenumbraConeRef.current)
          ? overheadCameraHeightRef.current + EARTH_SHADOW_CONE_LENGTH_M + 25_000_000
          : 0;
        const farPlane = Math.max(
          baseFarPlane,
          (showUmbraConeRef.current || showPenumbraConeRef.current) ? 450_000_000 : 0,
          earthShadowFarPlane,
          skyGridVisible ? SKY_GRID_SHELL_RADIUS_M * 1.25 : 0,
          starFieldVisible ? STAR_FIELD_SHELL_RADIUS_M * 1.25 : 0,
          constellationArtVisible ? STAR_FIELD_SHELL_RADIUS_M * 1.25 : 0,
        );
        if ('far' in camera.frustum && typeof camera.frustum.far === 'number') {
          camera.frustum.far = farPlane;
        }

        // CELESTIAL_HIGH_SPEED_FRAME_SYNC_V1
        // CallbackPositionProperty / CallbackProperty buffers were written above,
        // after Cesium's normal scene update. Refresh entity visualizers now,
        // while preRender still runs before the draw, so this frame consumes the
        // current Sun/Moon/planet positions instead of the previous frame's values.
        current.dataSourceDisplay.update(current.clock.currentTime);
      };
      viewer.scene.preRender.addEventListener(onCelestialPreRender);

      onDronePreUpdate = stepDrone;
      viewer.scene.preUpdate.addEventListener(stepDrone);

      // SKY_COORDINATE_GRIDS_STELLARIUM_V1: create after the drone update so
      // each frame uses the camera pose that was just written by stepDrone.
      skyGridOverlayRef.current = new SkyGridOverlay(viewer);
      skyGridOverlayRef.current.setAzimuthalVisible(showAzimuthalSkyGridRef.current);
      skyGridOverlayRef.current.setEquatorialVisible(showEquatorialSkyGridRef.current);

      // STELLAR_CATALOG_OVERLAY_V1 · render the bundled user catalogue as Cesium primitives.
      const starField = new StarFieldOverlay(viewer, () => {
        const observer = droneStateRef.current;
        if (!observer || !Number.isFinite(observer.latitude) ||
            !Number.isFinite(observer.longitude) || !Number.isFinite(observer.altitude)) return null;
        const mode = cameraModeRef.current;
        return {
          latitudeDegrees: observer.latitude,
          longitudeDegrees: observer.longitude,
          altitudeMeters: observer.altitude,

          isOrbital: mode === 'leo' || mode === 'geo',

          // Top View keeps the celestial background visible during daytime.
          forceCelestialBackground: mode === 'overhead',

          // Reuse the existing apparent Sun/Moon disc-overlap calculation.
          totalSolarEclipse:
            calculateLiveSolarDiscTelemetry(
              celestialPositionsRef.current,
            )?.status === 'TOTAL ECLIPSE',
        };
      });
      starFieldOverlayRef.current = starField;
      starField.setTwinkleEnabled(showStarTwinkleRef.current);
      starField.setStarGlowMultiplier(starGlowMultiplierRef.current);
      starField.setStarsVisible(showCatalogStarsRef.current);
      starField.setStarNamesVisible(showStarNamesRef.current);
      starField.setCatalogueIdsVisible(showStarCatalogueIdsRef.current);
      starField.setConstellationLinesVisible(showConstellationLinesRef.current);
      starField.setConstellationNamesVisible(showConstellationNamesRef.current);
      const publicBase = import.meta.env.BASE_URL.endsWith('/') ? import.meta.env.BASE_URL : `${import.meta.env.BASE_URL}/`;
      const constellationArtOverlay = new ConstellationArtOverlay(viewer);
      constellationArtOverlayRef.current = constellationArtOverlay;
      constellationArtOverlay.setVisible(showConstellationArtRef.current);
      constellationArtOverlay.setOpacity(constellationArtOpacityRef.current);
      constellationArtOverlay.setScale(constellationArtScaleRef.current);
      void constellationArtOverlay.load(`${publicBase}astronomy/constellation-art/manifest.json`)
        .then((count) => {
          const status = `ARTWORK ${count}/88 LOADED`;
          setConstellationArtStatus(status);
          console.info(`[Constellation Art] ${status}.`);
        })
        .catch((error) => {
          const message = error instanceof Error ? error.message : String(error);
          setConstellationArtStatus(`ARTWORK LOAD FAILED: ${message}`);
          console.error('[Constellation Art] Could not load artwork:', error);
        });
      void starField.loadCatalog(`${publicBase}astronomy/stars.json`, `${publicBase}astronomy/constellations.json`).then((stats) => {
        if (!activeViewer()) return;
        try {
          const extraStars = JSON.parse(localStorage.getItem(STAR_EXTRA_STORAGE_KEY) ?? '[]') as StarCatalogEntry[];
          const extraConstellations = JSON.parse(localStorage.getItem(CONSTELLATION_EXTRA_STORAGE_KEY) ?? '{"segments":[],"groups":[]}') as { segments: StarConstellationSegment[]; groups: StarConstellationGroup[] };
          starField.setAdditionalStars(extraStars);
          starField.setAdditionalConstellations(extraConstellations.segments ?? [], extraConstellations.groups ?? []);
          setStarCatalogMessage(`${stats.stars.toLocaleString()} STARS · ${stats.segments.toLocaleString()} CONSTELLATION SEGMENTS · ${stats.groups} LINE GROUPS · 100 MILLION KM EARTH-CENTRED SKY SPHERE`);
        } catch (storageError) {
          console.warn('[Stars] Could not restore locally imported catalogue additions:', storageError);
          setStarCatalogMessage(`${stats.stars.toLocaleString()} STARS · ${stats.segments.toLocaleString()} CONSTELLATION SEGMENTS · 100 MILLION KM EARTH-CENTRED SKY SPHERE`);
        }
      }).catch((catalogError) => {
        console.error('[Stars] User catalogue could not be loaded:', catalogError);
        if (activeViewer()) setStarCatalogMessage(`STAR CATALOGUE LOAD FAILED · ${catalogError instanceof Error ? catalogError.message : String(catalogError)}`);
      });

      onClockTick = () => {
        if (!activeViewer()) return;
        clockUiTimer += 1;
        if (clockUiTimer % 6 === 0) {
          const current = activeViewer();
          if (current) setSimulationTime(formatCalendarDateTime(cesiumJulianDateToDate(current.clock.currentTime)));
        }
      };
      viewer.clock.onTick.addEventListener(onClockTick);

      // Imagery and terrain are independent services; a failure in one cannot hide the other.
      if (runtimeIonToken) {
        void (async () => {
          try {
            const provider = await IonImageryProvider.fromAssetId(WORLD_IMAGERY_ASSET_ID, { accessToken: runtimeIonToken });
            const current = activeViewer();
            if (!current) return;
            imageryLayerState.ion = current.imageryLayers.addImageryProvider(provider);
            imageryLayerState.ion.show = true;
            provider.errorEvent.addEventListener((providerError) => {
              const active = activeViewer();
              if (!active) return;
              console.error('[Cesium] Imagery tile request failed:', providerError);
              if (imageryLayerState.ion) {
                active.imageryLayers.remove(imageryLayerState.ion, true);
                imageryLayerState.ion = null;
              }
              showFallbackImagery('Cesium ion imagery failed; using OpenStreetMap as a fallback.');
            });
            if (imageryLayerState.fallback) {
              current.imageryLayers.remove(imageryLayerState.fallback, true);
              imageryLayerState.fallback = null;
            }
            setImageryStatus('CESIUM ION IMAGERY');
          } catch (imageryError) {
            console.error('[Cesium] Imagery initialization failed:', imageryError);
            if (activeViewer()) showFallbackImagery(`Imagery fallback: ${errorMessage(imageryError)}`);
          }
        })();

        void (async () => {
          try {
            const resource = await IonResource.fromAssetId(WORLD_TERRAIN_ASSET_ID, { accessToken: runtimeIonToken });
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
            void sampleVisibleGroundHeight(current, provider, initialState.longitude, initialState.latitude).then((groundSample) => {
              const groundHeight = groundSample.heightM;
              localGroundSample = groundSample;
              const liveState = droneStateRef.current;
              if (!activeViewer() || !liveState || groundHeight === null) return;
              // Ignore a late startup sample if the user has already moved or teleported.
              if (Math.abs(liveState.longitude - initialState.longitude) > 1e-9 ||
                  Math.abs(liveState.latitude - initialState.latitude) > 1e-9) return;
              droneReferenceElevationRef.current = groundHeight;
              liveState.altitude = groundHeight + droneAltitudeOffsetRef.current;
              setElevation(groundHeight.toFixed(1));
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
      if (onPointerUp) window.removeEventListener('pointercancel', onPointerUp);
      touchPointers.clear();
      host.querySelectorAll('canvas').forEach((canvas, index) => {
        canvas.style.touchAction = previousCanvasTouchActions[index] ?? '';
      });
      if (onWheel) host.removeEventListener('wheel', onWheel);
      if (onNativeCanvasClick) host.removeEventListener('click', onNativeCanvasClick);
      if (onNativeCanvasContextMenu) host.removeEventListener('contextmenu', onNativeCanvasContextMenu);
      if (onNativeCanvasAuxClick) host.removeEventListener('auxclick', onNativeCanvasAuxClick);
      if (viewer && onDronePreUpdate) viewer.scene.preUpdate.removeEventListener(onDronePreUpdate);
      if (viewer && onCelestialPreRender) viewer.scene.preRender.removeEventListener(onCelestialPreRender);
      lastDroneFrameTimestamp = null;
      clearFlightKeys();
      // CESIUM_SESSION_TARGET_RESET_V6: detach session-owned camera target state
      // before destroying any renderer or the Viewer that owns its GPU context.
      opticsModeRef.current = false;
      opticsTargetRef.current = 'Free (None)';
      opticsSavedPoseRef.current = null;
      opticsOpenRef.current = false;
      astronomicalTelemetryTargetRef.current = null;
      astronomicalTelemetryOpenRef.current = false;
      if (clickHandler && !clickHandler.isDestroyed()) clickHandler.destroy();
      if (viewer && onClockTick) viewer.clock.onTick.removeEventListener(onClockTick);
      if (viewer && onSceneRenderError) viewer.scene.renderError.removeEventListener(onSceneRenderError);
      celestialDiscRendererRef.current?.destroy();
      celestialDiscRendererRef.current = null;
      planetaryMeshRendererRef.current?.destroy();
      planetaryMeshRendererRef.current = null;
      eclipseOpticalEffectsRef.current?.destroy();
      eclipseOpticalEffectsRef.current = null;
      weatherSystemRef.current?.destroy();
      weatherSystemRef.current = null;
      solarEclipseShadowRef.current?.destroy();
      solarEclipseShadowRef.current = null;
      skyGridOverlayRef.current?.destroy();
      skyGridOverlayRef.current = null;
      starFieldOverlayRef.current?.destroy();
      starFieldOverlayRef.current = null;
       constellationArtOverlayRef.current?.destroy();
       constellationArtOverlayRef.current = null;
      // GOOGLE_PHOTOREALISTIC_3D_TILES_V15 — release the per-viewer reality mesh before Viewer teardown.
      if (viewer && !viewer.isDestroyed() && photorealisticTileset && !photorealisticTileset.isDestroyed()) {
        viewer.scene.primitives.remove(photorealisticTileset);
      }
      photorealisticTileset = null;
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
      celestialFrameTargetsEcefRef.current = {};
      celestialPositionsRef.current = {};
      celestialSampleTimeRef.current = null;
      celestialPreviousPositionsRef.current = null;
      celestialPreviousSampleTimeRef.current = null;
      celestialSampleBlendStartRef.current = 0;
      cameraAnchorTransformRef.current = null;
      cameraAnchorInverseRef.current = null;
    };
  }, [setOpticsTargetState, fitSelectedBody]);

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
      const instant = cesiumJulianDateToDate(ephemerisSampleTime);
      const calendarParts = dateToJulianCalendarParts(instant);
      const activeClockRate = currentViewer.clock.shouldAnimate
        ? Math.abs(currentViewer.clock.multiplier)
        : 0;
      const sampleStepSeconds = activeClockRate > 0
        ? clamp(activeClockRate / 2.5, CELESTIAL_ECEF_SAMPLE_STEP_SECONDS, CELESTIAL_ECEF_MAX_SAMPLE_STEP_SECONDS)
        : CELESTIAL_ECEF_SAMPLE_STEP_SECONDS;
      try {
        const sample = await calculateCelestialPositions({
          year: calendarParts.year,
          month: calendarParts.month,
          day: calendarParts.day,
          hour: instant.getUTCHours(),
          minute: instant.getUTCMinutes(),
          second: instant.getUTCSeconds() + instant.getUTCMilliseconds() / 1000,
          latitude: observer.latitude,
          longitude: observer.longitude,
          elevation_m: observer.altitude,
          sample_step_seconds: sampleStepSeconds,
        });
        if (!active || viewerRef.current !== currentViewer || currentViewer.isDestroyed()) return;
        // A time jump (including the start of a timelapse) can overtake an older
        // network request. Do not let an out-of-window response replace a newer
        // DE441 sample and pin celestial bodies at the interpolation clamp.
        const responseClockOffset = JulianDate.secondsDifference(currentViewer.clock.currentTime, ephemerisSampleTime);
        const returnedSampleStep = Number(sample.rate_interval_seconds);
        const responseWindowSeconds = Number.isFinite(returnedSampleStep) && returnedSampleStep > 0
          ? Math.max(CELESTIAL_ECEF_MAX_OFFSET_SECONDS, returnedSampleStep * 3)
          : CELESTIAL_ECEF_MAX_OFFSET_SECONDS;
        if (Math.abs(responseClockOffset) > responseWindowSeconds) {
          scheduleNext(0);
          return;
        }

        const previousPositions = celestialPositionsRef.current;
        const previousSampleTime = celestialSampleTimeRef.current;
        if (previousSampleTime && Object.keys(previousPositions).length > 0) {
          celestialPreviousPositionsRef.current = previousPositions;
          celestialPreviousSampleTimeRef.current = previousSampleTime;
          celestialPreviousSampleStepSecondsRef.current = celestialSampleStepSecondsRef.current;
          celestialSampleBlendStartRef.current = performance.now();
        } else {
          celestialPreviousPositionsRef.current = null;
          celestialPreviousSampleTimeRef.current = null;
        }
        celestialSampleStepSecondsRef.current =
          Number.isFinite(sample.rate_interval_seconds) && sample.rate_interval_seconds > 0
            ? sample.rate_interval_seconds
            : CELESTIAL_ECEF_SAMPLE_STEP_SECONDS;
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
        const celestialVisualDistance = getCelestialVisualDistance(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );

        for (const [name, body] of Object.entries(sample.bodies)) {
          // Allocate stable buffers only. scene.preRender is their sole writer.
          celestialRenderPositionsRef.current[name] ??= new Cartesian3();
          celestialRenderRadiiRef.current[name] ??= new Cartesian3();
          // Planet visual proxies are rendered by CelestialDiscRenderer's
          // texture-backed canvas billboards. Keep a harmless fallback material
          // on the hidden Entity ellipsoid used for labels/picking only.
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          const material = new ColorMaterialProperty(
            Color.fromCssColorString(fallbackColor) ?? Color.WHITE,
          );
          const entityId = `celestial-${name.toLowerCase()}`;
          let entity = currentViewer.entities.getById(entityId);
          if (!entity) {
            entity = currentViewer.entities.add({
              id: entityId,
              name: `DE441 ${name}`,
              position: makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name),
              show: true,
              ellipsoid: {
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
                show: name !== 'Sun' && name !== 'Moon',
              },
              label: {
                text: name,
                show: true,
                // Match named-star labels: clean text, black outline, no badge.
                font: 'bold 16px Arial, Helvetica, sans-serif',
                fillColor: Color.fromCssColorString('#f0f5ff') ?? Color.WHITE,
                outlineColor: Color.BLACK.withAlpha(0.94),
                outlineWidth: 2,
                style: LabelStyle.FILL_AND_OUTLINE,
                pixelOffset: new Cartesian2(0, -8),
                // Depth-test names against photorealistic buildings and the visible surface.
                disableDepthTestDistance: 0,
                showBackground: false,
              },
            });
          } else {
            if (!(entity.position instanceof CallbackPositionProperty)) {
              entity.position = makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name);
            }
            if (entity.ellipsoid) {
              if (!(entity.ellipsoid.radii instanceof CallbackProperty)) {
                entity.ellipsoid.radii = makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name);
              }
              // PLANET_TEXTURE_EXISTING_ENTITY_MATERIAL_REFRESH_V1
              // The old code only set material on creation, leaving already-existing
              // white/color-only spheres unchanged after a texture install or HMR.
              if (entity.ellipsoid.material !== material) {
                entity.ellipsoid.material = material;
              }
            } else {
              // Restore the textured ellipsoid if an older hot-reloaded entity lost it.
              // PLANET_TEXTURE_ELLIPSOID_GRAPHICS_TYPES_V1
              entity.ellipsoid = new EllipsoidGraphics({
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
                show: name !== 'Sun' && name !== 'Moon',
              });
            }
            entity.show = true;
          }
          // PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5
          // Hide all untextured white proxy spheres. Planet maps are rendered
          // by the same BillboardCollection path already used successfully by the Moon.
          if (entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }
          if ((name === 'Sun' || name === 'Moon') && entity.label) {
            entity.label.show = new ConstantProperty(true);
            // Sun/Moon names are occluded by photorealistic 3D geometry too.
            entity.label.disableDepthTestDistance = new ConstantProperty(0);
          }

          // Planet names use the plain named-star label treatment, not the old
          // boxed HUD badge. Restyle existing entities once after hot reload too.
          if (name !== 'Sun' && name !== 'Moon' && entity.label) {
            const planetLabel = entity.label;
            const currentFont = planetLabel.font instanceof ConstantProperty
              ? planetLabel.font.getValue(currentViewer.clock.currentTime)
              : planetLabel.font;
            const currentBackground = planetLabel.showBackground instanceof ConstantProperty
              ? planetLabel.showBackground.getValue(currentViewer.clock.currentTime)
              : planetLabel.showBackground;
            const currentDepthTestDistance = planetLabel.disableDepthTestDistance instanceof ConstantProperty
              ? planetLabel.disableDepthTestDistance.getValue(currentViewer.clock.currentTime)
              : planetLabel.disableDepthTestDistance;
            if (currentFont !== 'bold 16px Arial, Helvetica, sans-serif' || currentBackground !== false || currentDepthTestDistance !== 0) {
              planetLabel.font = new ConstantProperty('bold 16px Arial, Helvetica, sans-serif');
              planetLabel.fillColor = new ConstantProperty(Color.WHITE);
              planetLabel.outlineColor = new ConstantProperty(Color.fromCssColorString('#05080D') ?? Color.BLACK);
              planetLabel.outlineWidth = new ConstantProperty(3);
              planetLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
              planetLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -10));
              planetLabel.disableDepthTestDistance = new ConstantProperty(0);
              planetLabel.showBackground = new ConstantProperty(false);
            }
          }

          // Restore a missing label once. Do not recreate its Property objects
          // on every ephemeris response.
          if (!entity.label) {
            const restoredLabel = new LabelGraphics();
            restoredLabel.text = new ConstantProperty(name);
            restoredLabel.show = new ConstantProperty(true);
            restoredLabel.font = new ConstantProperty('bold 16px Arial, Helvetica, sans-serif');
            restoredLabel.fillColor = new ConstantProperty(Color.WHITE);
            restoredLabel.outlineColor = new ConstantProperty(Color.fromCssColorString('#05080D') ?? Color.BLACK);
            restoredLabel.outlineWidth = new ConstantProperty(3);
            restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
            restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -10));
            restoredLabel.disableDepthTestDistance = new ConstantProperty(0);
            restoredLabel.showBackground = new ConstantProperty(false);
            entity.label = restoredLabel;
          }

          // PLANET_AXIAL_ROTATION_ASSIGNMENT_V2
          // A separate orientation animates the textured 3D sphere; its DE441
          // position remains controlled exclusively by celestialRenderPositionsRef.
          const spinConfig = PLANET_VISUAL_SPIN[name];
          if (spinConfig && Number.isFinite(spinConfig.periodSeconds) && spinConfig.periodSeconds !== 0) {
            let rotationProperty = planetRotationPropertiesRef.current[name];
            if (!rotationProperty) {
              rotationProperty = new CallbackProperty(() => {
                const angle = ((performance.now() / 1000) / spinConfig.periodSeconds) * Math.PI * 2;
                const axialTilt = Quaternion.fromAxisAngle(
                  Cartesian3.UNIT_X,
                  CesiumMath.toRadians(spinConfig.axialTiltDeg),
                );
                const spin = Quaternion.fromAxisAngle(Cartesian3.UNIT_Z, angle);
                return Quaternion.multiply(axialTilt, spin, new Quaternion());
              }, false);
              planetRotationPropertiesRef.current[name] = rotationProperty;
            }
            if (entity.orientation !== rotationProperty) {
              entity.orientation = rotationProperty;
            }
          }
        }

        // Saturn's true 3D ring mesh is updated with the same IAU orientation as its globe.

        if (astronomicalTelemetryOpenRef.current) {
          const selectedTelemetryName = astronomicalTelemetryTargetRef.current;
          if (selectedTelemetryName) {
            const liveTelemetry = buildAstronomicalTelemetry(selectedTelemetryName, sample.bodies, 0);
            if (liveTelemetry) setAstronomicalTelemetryBody(liveTelemetry);
          }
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
        // Maximum two DE441 requests per second; the frame loop interpolates local ECEF samples.
        const requestIntervalMs = clockRate > 0
          ? clamp(500_000 / clockRate, 500, 2000)
          : 2000;
        scheduleNext(Math.max(0, requestIntervalMs - (performance.now() - requestStartedAt)));
      } catch (requestError) {
        if (active) {
          console.warn('[DE441] Celestial position update failed:', requestError);
          // Keep the last valid ECEF sample visible during a transient request
          // failure. It is bounded to the interpolation window and replaced as
          // soon as the next successful DE441 sample arrives.
          if (opticsTargetRef.current !== 'Free (None)') {
            setOpticsError(`DE441 update failed: ${errorMessage(requestError)}`);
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
    setEclipseTimeline(null);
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

      // ECLIPSE_TIMELINE_LOCAL_SOLAR_V57: show only contacts returned by Skyfield.
      if (localResult.eclipse_visible) {
        const localMarkers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }> = [];
        const addLocalMarker = (key: string, label: string, instant: string | null | undefined) => {
          const julianDayUt = eclipseIsoUtcToJulianDay(instant);
          if (julianDayUt === null || !Number.isFinite(julianDayUt)) return;
          localMarkers.push({ key, label, utcLabel: formatEclipseTimelineUtc(julianDayUt), julianDayUt });
        };
        addLocalMarker('C1', 'Partial phase begins', localResult.contacts_utc?.C1);
        addLocalMarker('C2', 'Central phase begins', localResult.contacts_utc?.C2);
        addLocalMarker('MAX', 'Greatest eclipse', localResult.maximum_utc);
        addLocalMarker('C3', 'Central phase ends', localResult.contacts_utc?.C3);
        addLocalMarker('C4', 'Partial phase ends', localResult.contacts_utc?.C4);
        localMarkers.sort((a, b) => a.julianDayUt - b.julianDayUt);
        setEclipseTimeline(localMarkers.length ? { title: 'LOCAL SOLAR ECLIPSE CONTACTS', kind: 'solar', markers: localMarkers } : null);
      } else {
        setEclipseTimeline(null);
      }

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
          const previousPathSource = eclipsePathDataSourceRef.current;
          if (previousPathSource) viewer.dataSources.remove(previousPathSource, true);
          eclipsePathDataSourceRef.current = null;
          if (path.features.length > 0) {
            const source = await GeoJsonDataSource.load(path as unknown as object, {
              stroke: Color.ORANGE,
              strokeWidth: 4,
              clampToGround: true,
            });
            if (requestId === requestIdRef.current && !viewer.isDestroyed()) {
              // Automatically generated local eclipse path follows the same camera rule.
              source.show = ['overhead', 'leo', 'geo'].includes(cameraModeRef.current);
              await viewer.dataSources.add(source);
              eclipsePathDataSourceRef.current = source;
            }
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

  const handleCityTeleport = useCallback((event: EclipseCatalogEvent, city: EclipseCityRow, exactJdUtOverride?: number) => {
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

    // Use the event's absolute JD_UT. The event Y/M/D values are Julian-calendar
    // fields for ancient dates; JavaScript Date would reinterpret them as Gregorian.
    const rawMaxUtcHour = Number.isFinite(city.max_utc_hour)
      ? city.max_utc_hour
      : event.hour_decimal_utc;
    const targetHour = ((rawMaxUtcHour % 24) + 24) % 24;
    const rawDeltaHours = targetHour - event.hour_decimal_utc;
    const deltaHours = ((rawDeltaHours + 12) % 24 + 24) % 24 - 12;
    const eventJdUt = Number.isFinite(event.jd_ut)
      ? Number(event.jd_ut)
      : calendarDateToJulianDay(event.year, event.month, event.day, event.hour_decimal_utc);
    // CATALOG_CITY_OFFSET_MINUTES_V1
    // offset_minutes is the solver's signed local-maximum offset from the
    // event centre in TT. Adding it to absolute JD_UT preserves day rollover;
    // unlike max_utc_hour subtraction, it never wraps away the date.
    const absoluteCityMaximumJdUt = city.maximum_ut_jd != null && Number.isFinite(city.maximum_ut_jd)
      ? city.maximum_ut_jd
      : Number.NaN;
    const localOffsetMinutes = Number(city.offset_minutes);
    const targetJdUt = Number.isFinite(exactJdUtOverride)
      ? Number(exactJdUtOverride)
      : Number.isFinite(absoluteCityMaximumJdUt)
        ? absoluteCityMaximumJdUt
        : Number.isFinite(localOffsetMinutes)
          ? eventJdUt + localOffsetMinutes / 1440
          : eventJdUt + deltaHours / 24;
    const targetCalendar = julianDayToCalendarParts(targetJdUt);
    const utcHour = targetCalendar.hour;
    const utcMinute = targetCalendar.minute;
    const utcSecond = targetCalendar.second;
    const eventJulianDate = cesiumJulianDateFromUt(targetJdUt);
    const eventDate = cesiumJulianDateToDate(eventJulianDate);

    currentViewer.clock.currentTime = eventJulianDate;
    currentViewer.clock.shouldAnimate = false;
    clockPlayingRef.current = false;
    setPlaying(false);
    if (targetCalendar.year >= 1 && targetCalendar.year <= 9999) {
      setDate(formatCalendarDate(targetCalendar));
    }
    setHour(String(utcHour));
    setMinute(String(utcMinute));

    const utcLabel = `${String(utcHour).padStart(2, '0')}:${String(utcMinute).padStart(2, '0')}:${String(utcSecond).padStart(2, '0')}`;
    const timeLabel = `${formatCalendarDateLabel(targetCalendar)} · ${utcLabel} UTC`;
    setSimulationTime(timeLabel);

    const groundFallback = Number.isFinite(city.altitude_m) ? city.altitude_m : 0;
    const retainedReferenceOffset = clamp(
      droneAltitudeOffsetRef.current,
      DRONE_MIN_REFERENCE_OFFSET_M,
      DRONE_MAX_REFERENCE_OFFSET_M,
    );
    const ticket = ++cityTeleportRequestIdRef.current;

    // ECLIPSE_TIMELINE_CATALOG_V57: lunar contacts come from signed TT offsets
    // in the original lunar catalogue; convert each to UTC using the event ΔT.
    if (event.kind === 'lunar') {
      const lunarMarkers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }> = [];
      const maxJdUt = Number.isFinite(event.jd_ut) ? Number(event.jd_ut) : eventJdUt;
      const maxJdTt = Number.isFinite(event.jd_tt) ? Number(event.jd_tt) : maxJdUt + (Number(event.delta_t_seconds) || 0) / 86400;
      const deltaTDays = (Number(event.delta_t_seconds) || 0) / 86400;
      const addLunarContact = (key: string, label: string, offsetHours: number | null | undefined) => {
        if (offsetHours === null || offsetHours === undefined || !Number.isFinite(Number(offsetHours))) return;
        const julianDayUt = Number.isFinite(event.jd_tt)
          ? maxJdTt + Number(offsetHours) / 24 - deltaTDays
          : maxJdUt + Number(offsetHours) / 24;
        lunarMarkers.push({ key, label, utcLabel: formatEclipseTimelineUtc(julianDayUt), julianDayUt });
      };
      addLunarContact('P1', 'Penumbral phase begins', event.p1);
      addLunarContact('U1', 'Umbral phase begins', event.u1);
      addLunarContact('U2', 'Totality begins', event.u2);
      lunarMarkers.push({ key: 'MAX', label: 'Greatest eclipse', utcLabel: formatEclipseTimelineUtc(maxJdUt), julianDayUt: maxJdUt });
      addLunarContact('U3', 'Totality ends', event.u3);
      addLunarContact('U4', 'Umbral phase ends', event.u4);
      addLunarContact('P4', 'Penumbral phase ends', event.p4);
      lunarMarkers.sort((a, b) => a.julianDayUt - b.julianDayUt);
      setEclipseTimeline(lunarMarkers.length > 1 ? { title: 'LUNAR ECLIPSE CONTACTS · CATALOGUE', kind: 'lunar', markers: lunarMarkers } : null);
    } else {
      // Solar catalogue VIEW can select a refined local maximum; calculate the
      // actual local contacts for that observer point, rather than using global
      // catalogue approximations. The async ticket prevents stale UI updates.
      setEclipseTimeline(null);
      const targetParts = julianDayToCalendarParts(targetJdUt);
      void calculateLocal({
        date: formatCalendarDate(targetParts),
        latitude: lat,
        longitude: lon,
        elevation_m: groundFallback,
        hour: targetParts.hour,
        minute: targetParts.minute,
        second: targetParts.second,
        language: 'English',
      }).then((localEclipse) => {
        if (ticket !== cityTeleportRequestIdRef.current) return;
        if (!localEclipse.eclipse_visible) {
          setEclipseTimeline(null);
          return;
        }
        const solarMarkers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }> = [];
        const addSolarMarker = (key: string, label: string, instant: string | null | undefined) => {
          const julianDayUt = eclipseIsoUtcToJulianDay(instant);
          if (julianDayUt === null || !Number.isFinite(julianDayUt)) return;
          solarMarkers.push({ key, label, utcLabel: formatEclipseTimelineUtc(julianDayUt), julianDayUt });
        };
        addSolarMarker('C1', 'Partial phase begins', localEclipse.contacts_utc?.C1);
        addSolarMarker('C2', 'Central phase begins', localEclipse.contacts_utc?.C2);
        addSolarMarker('MAX', 'Greatest eclipse', localEclipse.maximum_utc);
        addSolarMarker('C3', 'Central phase ends', localEclipse.contacts_utc?.C3);
        addSolarMarker('C4', 'Partial phase ends', localEclipse.contacts_utc?.C4);
        solarMarkers.sort((a, b) => a.julianDayUt - b.julianDayUt);
        setEclipseTimeline(solarMarkers.length > 1 ? { title: 'LOCAL SOLAR ECLIPSE CONTACTS', kind: 'solar', markers: solarMarkers } : null);
      }).catch((contactError) => {
        if (ticket === cityTeleportRequestIdRef.current) {
          console.warn('[Eclipse timeline] Local solar contact calculation failed:', contactError);
          setEclipseTimeline(null);
        }
      });
    }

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

    // Point the observation camera at the eclipsed body. For lunar events,
    // use the same DE441 topocentric solution as the live celestial engine.
    orbitalMotionRef.current = null;
    cameraModeRef.current = 'ground';
    solarEclipseShadowRef.current?.setTopViewEnabled(false);
    setCameraMode('ground');
    if (event.kind === 'solar') {
      const sun = solarHorizontalPosition(eventDate, lat, lon);
      state.heading = sun.azimuth;
      state.pitch = clamp(
        sun.elevation - CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG),
        DRONE_LOOK_PITCH_MIN_RAD,
        DRONE_LOOK_PITCH_MAX_RAD,
      );
    } else if (event.year >= -13200 && event.year <= 17191) {
      void calculateCelestialPositions({
        year: targetCalendar.year,
        month: targetCalendar.month,
        day: targetCalendar.day,
        hour: utcHour,
        minute: utcMinute,
        second: utcSecond,
        latitude: lat,
        longitude: lon,
        elevation_m: groundFallback,
      }).then((positions) => {
        const moon = positions.bodies.Moon;
        const liveState = droneStateRef.current;
        if (
          ticket !== cityTeleportRequestIdRef.current ||
          viewerRef.current !== currentViewer ||
          currentViewer.isDestroyed() ||
          !liveState ||
          !moon ||
          !Number.isFinite(moon.azimuth_deg) ||
          !Number.isFinite(moon.altitude_deg)
        ) return;
        liveState.heading = CesiumMath.toRadians(moon.azimuth_deg);
        liveState.pitch = clamp(
          CesiumMath.toRadians(moon.altitude_deg) - CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG),
          DRONE_LOOK_PITCH_MIN_RAD,
          DRONE_LOOK_PITCH_MAX_RAD,
        );
        setDroneTelemetry((current) => ({
          ...current,
          heading: (Math.round(CesiumMath.toDegrees(liveState.heading)) + 360) % 360,
        }));
        setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC · camera aimed at the eclipsed Moon.`);
        currentViewer.scene.requestRender();
      }).catch((directionError) => {
        console.warn('[Eclipse] Could not resolve the Moon camera direction:', directionError);
        if (ticket === cityTeleportRequestIdRef.current) {
          setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC. Moon direction could not be calculated; the observer was moved to the sub-lunar point.`);
        }
      });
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
    setMapNotice(event.kind === 'solar'
      ? `Teleported to ${city.city}, ${city.country}. Simulation set to global maximum at ${utcLabel} UTC; camera aimed at the Sun.`
      : `Teleported to ${city.city}, ${city.country}. Simulation set to lunar maximum at ${utcLabel} UTC; resolving the Moon camera direction…`);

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
        if (event.kind === 'solar') {
          setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC · terrain ${groundHeight.toFixed(1)} m WGS84. Camera is aimed at the Sun.`);
        }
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

  // CATALOG_VIEW_USE_DE441_MAXIMUM_V1
  // Solar VIEW resolves the ground point and instant from the same DE441
  // shadow-axis calculation that produces the displayed central band.
  // Lunar VIEW retains the catalogue sub-lunar point.
  // CATALOG_SOLAR_ANNULAR_PARTIAL_LOCAL_MAXIMUM_SPAWN_V1
  // Total eclipses keep the established DE441 central-path VIEW behaviour.
  // Annular VIEW prefers a real city/local point inside the antumbra
  // (central && !total). Partial-only eclipses have no central axis on Earth,
  // so VIEW must use the strongest verified local penumbral observation.
  // SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3
  // Annular uses the DE441 antumbra intersection as its seed and refines the
  // actual local central-annular maximum/time. This bypasses hour-only city data.
  // Partial uses the strongest city result only as a seed, then optimizes over
  // continuous WGS84 latitude/longitude/time; the result can lie over the ocean.
  const handleCatalogView = useCallback(async (event: EclipseCatalogEvent) => {
    const solarType = String(event.eclipse_type ?? '').trim().toLowerCase();
    const hasSolarJd = event.kind === 'solar' && Number.isFinite(event.jd_tt);

    if (hasSolarJd && solarType === 'annular') {
      setMapNotice(`Resolving the DE441 antumbra and its local annular maximum for ${event.name}…`);
      try {
        const path = await calculatePath({
          jd_tt: Number(event.jd_tt), ref_year: event.year, ref_month: event.month,
          spawn_mode: 'annular',
        });
        const props = path.properties;
        const latitude = Number(props?.spawn_latitude);
        const longitude = Number(props?.spawn_longitude);
        const targetUtJd = Number(props?.spawn_ut_jd);
        const magnitude = Number(props?.spawn_magnitude);

        if (event.year === -13000 && event.month === 4) {
          const formatJd = (jd: number) => {
            if (!Number.isFinite(jd)) return 'INVALID';
            const p = julianDayToCalendarParts(jd);
            return `${p.year}-${String(p.month).padStart(2, '0')}-${String(p.day).padStart(2, '0')} ${String(p.hour).padStart(2, '0')}:${String(p.minute).padStart(2, '0')}:${String(p.second).padStart(2, '0')}`;
          };

          const catalogUt = Number(event.jd_ut);
          const globalUt = Number(props?.maximum_ut_jd);

          console.table({
            catalog_date: event.date_label,
            catalog_UT: formatJd(catalogUt),
            global_DE441_UT: formatJd(globalUt),
            local_spawn_UT: formatJd(targetUtJd),
            local_minus_catalog_days: targetUtJd - catalogUt,
            global_minus_catalog_days: globalUt - catalogUt,
            catalog_JD_TT: event.jd_tt,
            local_spawn_JD_TT: props?.spawn_tt_jd,
          });
        }
        if (
          String(props?.eclipse_type ?? '').toLowerCase() === 'annular' &&
          Number.isFinite(latitude) && latitude >= -90 && latitude <= 90 &&
          Number.isFinite(longitude) && Number.isFinite(targetUtJd) && magnitude > 0
        ) {
          const syntheticCity: EclipseCityRow = {
            rank: 1, city: 'DE441 refined antumbra maximum', country: 'WGS84 surface solution',
            latitude, longitude, altitude_m: 0, magnitude, offset_minutes: 0,
            max_utc_hour: ((targetUtJd + 0.5 - Math.floor(targetUtJd + 0.5)) * 24),
            flags: 1, central: true, total: false,
          };
          handleCityTeleport(event, syntheticCity, targetUtJd);
          setMapNotice(`Viewing the refined annular maximum · ${latitude.toFixed(4)}°, ${longitude.toFixed(4)}° · local magnitude ${(magnitude * 100).toFixed(2)}%.`);
          return;
        }
        console.warn('[Eclipse VIEW] DE441 did not produce a valid central-annular spawn result; trying the verified city fallback.', props);
      } catch (error) {
        console.warn('[Eclipse VIEW] Annular surface refinement failed; trying the verified city fallback.', error);
      }
      try {
        const visibility = await fetchEclipseCities(event.id, '', 0, 10000);
        const candidates = visibility.cities.filter((row) => row.central && !row.total && Number.isFinite(row.maximum_ut_jd));
        candidates.sort((a, b) => b.magnitude - a.magnitude);
        const best = candidates[0];
        if (best) {
          handleCityTeleport(event, best, Number(best.maximum_ut_jd));
          setMapNotice(`Viewing annularity from ${best.city}, ${best.country} · local magnitude ${(best.magnitude * 100).toFixed(2)}%.`);
          return;
        }
      } catch (error) {
        console.warn('[Eclipse VIEW] Annular city fallback unavailable:', error);
      }
    }

    if (hasSolarJd && solarType === 'partial') {
      setMapNotice(`Finding the continuous WGS84 maximum of the penumbral eclipse ${event.name}…`);
      let bestCity: EclipseCityRow | undefined;
      try {
        const visibility = await fetchEclipseCities(event.id, '', 0, 10000);
        const candidates = visibility.cities.filter((row) =>
          !row.central && Number.isFinite(row.latitude) && Number.isFinite(row.longitude) &&
          Number.isFinite(row.offset_minutes) && Number.isFinite(row.magnitude) && row.magnitude > 0.001,
        );
        candidates.sort((a, b) => b.magnitude - a.magnitude);
        bestCity = candidates[0];
      } catch (error) {
        console.warn('[Eclipse VIEW] Partial city seeds unavailable; using geometric seed.', error);
      }
      try {
        const path = await calculatePath({
          jd_tt: Number(event.jd_tt), ref_year: event.year, ref_month: event.month,
          spawn_mode: 'partial',
          ...(bestCity ? {
            seed_latitude: bestCity.latitude,
            seed_longitude: bestCity.longitude,
            seed_offset_minutes: bestCity.offset_minutes,
          } : {}),
        });
        const props = path.properties;
        const latitude = Number(props?.spawn_latitude);
        const longitude = Number(props?.spawn_longitude);
        const targetUtJd = Number(props?.spawn_ut_jd);
        const magnitude = Number(props?.spawn_magnitude);
        if (
          String(props?.eclipse_type ?? '').toLowerCase() === 'partial' &&
          Number.isFinite(latitude) && latitude >= -90 && latitude <= 90 &&
          Number.isFinite(longitude) && Number.isFinite(targetUtJd) && magnitude > 0
        ) {
          const syntheticCity: EclipseCityRow = {
            rank: 1, city: 'DE441 continuous partial maximum', country: 'WGS84 surface solution',
            latitude, longitude, altitude_m: 0, magnitude, offset_minutes: 0,
            max_utc_hour: ((targetUtJd + 0.5 - Math.floor(targetUtJd + 0.5)) * 24),
            flags: 0, central: false, total: false,
          };
          handleCityTeleport(event, syntheticCity, targetUtJd);
          setMapNotice(`Viewing the refined partial-eclipse maximum · ${latitude.toFixed(4)}°, ${longitude.toFixed(4)}° · local magnitude ${(magnitude * 100).toFixed(2)}%.`);
          return;
        }
        console.warn('[Eclipse VIEW] Continuous partial maximum was not returned; falling back to the best verified location.', props);
      } catch (error) {
        console.warn('[Eclipse VIEW] Continuous partial refinement failed; falling back to the best verified location.', error);
      }
      if (bestCity) {
        const exactUt = Number(bestCity.maximum_ut_jd);
        if (Number.isFinite(exactUt)) {
          handleCityTeleport(event, bestCity, exactUt);
          setMapNotice(`Viewing the best verified partial location ${bestCity.city}, ${bestCity.country}.`);
          return;
        }
      }
    }

    // Preserve the established total-eclipse and lunar VIEW path.
    let latitude = Number(event.latitude);
    let longitude = Number(event.longitude);
    let targetJdUt = Number.isFinite(event.jd_ut)
      ? Number(event.jd_ut)
      : calendarDateToJulianDay(event.year, event.month, event.day, event.hour_decimal_utc);
    if (hasSolarJd && solarType === 'total') {
      setMapNotice(`Resolving the exact DE441 total-eclipse point for ${event.name}…`);
      try {
        const exactPath = await calculatePath({ jd_tt: Number(event.jd_tt), ref_year: event.year, ref_month: event.month });
        const properties = exactPath.properties;
        const exactLatitude = Number(properties?.greatest_eclipse_latitude);
        const exactLongitude = Number(properties?.greatest_eclipse_longitude);
        const exactUtJd = Number(properties?.maximum_ut_jd);
        if (
          Number.isFinite(exactLatitude) && exactLatitude >= -90 && exactLatitude <= 90 &&
          Number.isFinite(exactLongitude) && Number.isFinite(exactUtJd)
        ) {
          latitude = exactLatitude; longitude = exactLongitude; targetJdUt = exactUtJd;
        }
      } catch (pathError) {
        console.warn('[Eclipse VIEW] Total-path refinement failed; using catalogue point.', pathError);
      }
    }
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90 || !Number.isFinite(longitude)) {
      setMapNotice(`Cannot view ${event.name}: the catalogue maximum coordinates are invalid.`);
      return;
    }
    const totalLunar = event.kind === 'lunar' && (event.type_number ?? 0) >= 4;
    const totalSolar = event.kind === 'solar' && solarType === 'total';
    const syntheticCity: EclipseCityRow = {
      rank: 1, city: event.kind === 'solar' ? 'DE441 greatest eclipse' : 'Sub-lunar point',
      country: 'Global maximum', latitude, longitude: wrapLongitude(longitude), altitude_m: 0,
      magnitude: event.magnitude, offset_minutes: 0, max_utc_hour: event.hour_decimal_utc,
      flags: (totalLunar || totalSolar) ? 2 : 1,
      central: event.kind === 'lunar' ? totalLunar : solarType !== 'partial',
      total: totalLunar || totalSolar,
    };
    handleCityTeleport(event, syntheticCity, targetJdUt);
  }, [handleCityTeleport]);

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

    orbitalMotionRef.current = null;

    cameraModeRef.current = 'ground';
    solarEclipseShadowRef.current?.setTopViewEnabled(false);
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



  const applyVideoExportObserver = useCallback(() => {
    const viewer = viewerRef.current;
    const state = droneStateRef.current;
    if (!viewer || viewer.isDestroyed() || !state) {
      setVideoExportError('The 3D simulator is not ready yet.');
      return false;
    }
    const latitudeValue = Number(videoExportLatitude);
    const longitudeValue = Number(videoExportLongitude);
    const altitudeValue = Number(videoExportAltitude);
    if (![latitudeValue, longitudeValue, altitudeValue].every(Number.isFinite) ||
        latitudeValue < -90 || latitudeValue > 90 || longitudeValue < -180 || longitudeValue > 180 ||
        altitudeValue < -500 || altitudeValue > 100_000) {
      setVideoExportError('Enter valid coordinates: latitude −90…90°, longitude −180…180°, altitude −500…100,000 m.');
      return false;
    }

    const longitude = wrapLongitude(longitudeValue);
    const changed = Math.abs(state.latitude - latitudeValue) > 1e-7 ||
      Math.abs(state.longitude - longitude) > 1e-7 || Math.abs(state.altitude - altitudeValue) > 0.5;
    if (changed) {
      // The altitude field is the drone's absolute WGS84 height. Preserve its
      // current AGL reference offset, then re-anchor the stable ENU camera frame.
      const retainedOffset = clamp(droneAltitudeOffsetRef.current, DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M);
      droneAltitudeOffsetRef.current = retainedOffset;
      droneReferenceElevationRef.current = altitudeValue - retainedOffset;
      state.latitude = latitudeValue;
      state.longitude = longitude;
      state.altitude = altitudeValue;
      state.velocityEast = 0;
      state.velocityNorth = 0;
      state.velocityUp = 0;
      cameraAnchorTransformRef.current = null;
      cameraAnchorInverseRef.current = null;
      dronePointerRef.current.active = false;
      dronePointerRef.current.dx = 0;
      dronePointerRef.current.dy = 0;
      orbitalMotionRef.current = null;
      cameraModeRef.current = 'ground';
      solarEclipseShadowRef.current?.setTopViewEnabled(false);
      setCameraMode('ground');
      viewer.entities.removeById('eclipse-observer');
      setLatitude(latitudeValue.toFixed(5));
      setLongitude(longitude.toFixed(5));
      setElevation(altitudeValue.toFixed(1));
      setDroneTelemetry((current) => ({
        ...current,
        altitude: retainedOffset,
        absoluteAltitude: altitudeValue,
        speed: 0,
        verticalSpeed: 0,
        latitude: latitudeValue,
        longitude,
      }));
    }
    viewer.scene.requestRender();
    return true;
  }, [videoExportLatitude, videoExportLongitude, videoExportAltitude]);

  const applyVideoExportCameraSettings = useCallback(() => {
    const requestedFov = Number(videoExportFov);
    if (!Number.isFinite(requestedFov) || requestedFov < 0.00001 || requestedFov > 135) {
      setVideoExportError('FOV must be between 0.00001° and 135°.');
      return false;
    }
    if (videoExportTarget === 'Free (None)') {
      if (opticsModeRef.current) restoreOpticsCamera();
      setOpticsTarget('Free (None)');
    } else {
      setOpticsTargetState(videoExportTarget);
    }
    setOpticsFovValue(requestedFov);
    setVideoExportError('');
    return true;
  }, [videoExportFov, videoExportTarget, restoreOpticsCamera, setOpticsTargetState, setOpticsFovValue]);

  const stopVideoRecording = useCallback(() => {
    videoExportStopRef.current?.(false);
  }, []);

  const startVideoRecording = useCallback(async () => {
    if (videoExportSessionRef.current || videoExportBusy) return;
    setVideoExportBusy(true);
    setVideoExportError('');
    setVideoExportProgress(0);
    setVideoExportStatus('Preparing the scene and checking the browser video encoder…');
    videoExportTimelapseLockRef.current = videoExportMode === 'timelapse';

    let session: VideoExportSession | null = null;
    let outputStream: MediaStream | null = null;
    let preStartSnapshot: { viewer: Viewer; resolutionScale: number; clockMultiplier: number; clockShouldAnimate: boolean; clockTime: JulianDate; droneEntityShow: boolean; droneModelShow: boolean } | null = null;
    try {
      const viewer = viewerRef.current;
      if (!viewer || viewer.isDestroyed()) throw new Error('The Cesium scene is not ready.');
      if (typeof MediaRecorder === 'undefined' || typeof HTMLCanvasElement.prototype.captureStream !== 'function') {
        throw new Error('This browser does not support canvas video recording. Use a recent Chrome, Edge, Firefox or Safari version.');
      }
      const mimeType = supportedVideoMimeType(videoExportFormat);
      if (!mimeType) {
        throw new Error(videoExportFormat === 'mp4'
          ? 'MP4 recording is not supported by this browser. Choose WEBM or AUTO.'
          : 'No supported MediaRecorder video format was found in this browser.');
      }
      if (!applyVideoExportObserver() || !applyVideoExportCameraSettings()) throw new Error('Correct the highlighted observer or camera settings first.');

      const outputSize = videoExportResolution === '3840x2160' ? { width: 3840, height: 2160 } : { width: 1920, height: 1080 };
      const fps = Number(videoExportFps);
      const mode = videoExportMode;
      let startTime = cesiumJulianDateToDate(viewer.clock.currentTime);
      let stopTime: Date | null = null;
      let multiplier = 0;
      if (mode === 'timelapse') {
        const requestedStart = parseVideoExportUtc(videoExportStartDate, videoExportStartTime);
        const requestedStop = parseVideoExportUtc(videoExportStopDate, videoExportStopTime);
        if (!requestedStart || !requestedStop) throw new Error('Enter valid start and stop dates/times in UTC.');
        if (requestedStop.getTime() <= requestedStart.getTime()) throw new Error('The stop time must be later than the start time.');
        multiplier = Number(videoExportSpeed);
        if (!Number.isFinite(multiplier) || multiplier < 0.01 || multiplier > 3000) {
          throw new Error('Simulation multiplier must be between 0.01× and 3,000×.');
        }
        startTime = requestedStart;
        stopTime = requestedStop;
      }

      const previousResolutionScale = viewer.resolutionScale;
      const previousClockMultiplier = viewer.clock.multiplier;
      const previousClockShouldAnimate = viewer.clock.shouldAnimate;
      const previousClockTime = JulianDate.clone(viewer.clock.currentTime);
      const previousDroneEntityShow = droneEntityRef.current?.show ?? true;
      const previousDroneModelShow = droneModelRigRef.current?.model.show ?? true;
      preStartSnapshot = { viewer, resolutionScale: previousResolutionScale, clockMultiplier: previousClockMultiplier, clockShouldAnimate: previousClockShouldAnimate, clockTime: previousClockTime, droneEntityShow: previousDroneEntityShow, droneModelShow: previousDroneModelShow };

      if (mode === 'timelapse') {
        const observer = droneStateRef.current;
        if (!observer || !stopTime) throw new Error('The observer position is not available for the timelapse.');
        // Prime DE441 at the exact first UTC frame. The normal live refresh loop
        // then continues updating the five-point ECEF interpolation while time runs.
        const startCalendarParts = dateToJulianCalendarParts(startTime);
        const exactSample = await calculateCelestialPositions({
          year: startCalendarParts.year,
          month: startCalendarParts.month,
          day: startCalendarParts.day,
          hour: startTime.getUTCHours(),
          minute: startTime.getUTCMinutes(),
          second: startTime.getUTCSeconds() + startTime.getUTCMilliseconds() / 1000,
          latitude: observer.latitude,
          longitude: observer.longitude,
          elevation_m: observer.altitude,
        });
        if (viewerRef.current !== viewer || viewer.isDestroyed()) throw new Error('The 3D scene was closed before timelapse preparation completed.');
        celestialPositionsRef.current = exactSample.bodies;
        celestialSampleTimeRef.current = JulianDate.fromDate(startTime);
        celestialHorizonDipRef.current = exactSample.observer.horizon_dip_deg;
      }

      // Render at a higher Cesium resolution before downscaling/letterboxing into
      // the selected 16:9 export canvas. A capped scale avoids exhausting WebGL.
      const cssWidth = Math.max(1, viewer.canvas.clientWidth);
      const cssHeight = Math.max(1, viewer.canvas.clientHeight);
      const requestedScale = Math.min(outputSize.width / cssWidth, outputSize.height / cssHeight);
      viewer.resolutionScale = clamp(requestedScale, 1, 3);
      viewer.resize();

      videoExportHideDroneRef.current = videoExportHideDrone;
      if (videoExportHideDrone) {
        if (droneEntityRef.current) droneEntityRef.current.show = false;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = false;
      }

      if (mode === 'timelapse' && stopTime) {
        viewer.clock.shouldAnimate = false;
        if (!setViewerInstant(startTime, false)) throw new Error('Could not set the requested starting UTC instant.');
        viewer.clock.multiplier = multiplier;
        viewer.clock.shouldAnimate = true;
        clockPlayingRef.current = true;
        setPlaying(true);
        setTimeDirection('forward');
        setSimulationTime(formatCalendarDateTime(startTime));
      }
      const outputCanvas = document.createElement('canvas');
      outputCanvas.width = outputSize.width;
      outputCanvas.height = outputSize.height;
      const outputContext = outputCanvas.getContext('2d', { alpha: false });
      if (!outputContext) throw new Error('Could not create the video export canvas.');
      await waitForVideoExportRender(viewer, () => drawVideoExportFrame(outputContext, viewer.canvas, outputCanvas.width, outputCanvas.height));
      outputStream = outputCanvas.captureStream(fps);
      const videoBitsPerSecond = outputSize.width >= 3840 ? 32_000_000 : 16_000_000;
      const recorder = new MediaRecorder(outputStream, { mimeType, videoBitsPerSecond });
      session = {
        viewer,
        mode,
        recorder,
        stream: outputStream,
        canvas: outputCanvas,
        context: outputContext,
        chunks: [],
        startTime,
        stopTime,
        previousResolutionScale,
        previousClockMultiplier,
        previousClockShouldAnimate,
        previousClockTime,
        previousDroneEntityShow,
        previousDroneModelShow,
        lastUiUpdate: 0,
        finalized: false,
        completedNaturally: false,
        removePostRender: null,
      };
      videoExportSessionRef.current = session;
      videoExportRecorderRef.current = recorder;

      const finalize = (shouldDownload: boolean) => {
        if (session!.finalized) return;
        session!.finalized = true;
        if (videoExportFrameLoopRef.current !== null) {
          cancelAnimationFrame(videoExportFrameLoopRef.current);
          videoExportFrameLoopRef.current = null;
        }
        if (session!.mode === 'timelapse') {
          if (!viewer.isDestroyed()) {
            viewer.clock.multiplier = 0;
            viewer.clock.shouldAnimate = false;
            clockPlayingRef.current = false;
            setPlaying(false);
            setTimeDirection('pause');
            setSimulationTime(formatCalendarDateTime(cesiumJulianDateToDate(viewer.clock.currentTime)));
          }
        } else if (!viewer.isDestroyed()) {
          viewer.clock.multiplier = session!.previousClockMultiplier;
          viewer.clock.shouldAnimate = session!.previousClockShouldAnimate;
          clockPlayingRef.current = session!.previousClockShouldAnimate;
          setPlaying(session!.previousClockShouldAnimate);
          setTimeDirection(session!.previousClockShouldAnimate
            ? (session!.previousClockMultiplier < 0 ? 'reverse' : 'forward')
            : 'pause');
        }
        if (droneEntityRef.current) droneEntityRef.current.show = session!.previousDroneEntityShow;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = session!.previousDroneModelShow;
        videoExportHideDroneRef.current = false;
        if (!viewer.isDestroyed()) {
          viewer.resolutionScale = session!.previousResolutionScale;
          viewer.resize();
          viewer.scene.requestRender();
        }
        if (session!.removePostRender) {
          session!.removePostRender();
          session!.removePostRender = null;
        }
        session!.stream.getTracks().forEach((track) => track.stop());
        if (shouldDownload) {
          const blob = new Blob(session!.chunks, { type: recorder.mimeType || mimeType });
          if (blob.size > 0) {
            const extension = (recorder.mimeType || mimeType).includes('mp4') ? 'mp4' : 'webm';
            const stem = videoExportFileName.trim().replace(/[\\/:*?"<>|]+/g, '_') || 'Eclipsa_Timelapse';
            downloadVideoExportBlob(blob, `${stem}.${extension}`);
            setVideoExportStatus(`Saved ${stem}.${extension} · ${(blob.size / (1024 * 1024)).toFixed(1)} MB · ${recorder.mimeType || mimeType}.`);
            setVideoExportProgress(100);
          } else {
            setVideoExportError('The browser returned an empty recording. Try a lower resolution or 30 FPS.');
            setVideoExportStatus('Recording ended without encoded frames.');
          }
        }
        videoExportSessionRef.current = null;
        videoExportTimelapseLockRef.current = false;
        videoExportRecorderRef.current = null;
        videoExportStopRef.current = null;
        setVideoExportRecording(false);
        setVideoExportBusy(false);
      };

      recorder.ondataavailable = (event: BlobEvent) => {
        if (event.data && event.data.size > 0) session!.chunks.push(event.data);
      };
      recorder.onerror = () => {
        setVideoExportError('The browser video encoder reported an error. Try 1080p, 30 FPS or WEBM.');
        setVideoExportStatus('Video encoder error. Finalizing the partial recording…');
        if (recorder.state !== 'inactive') {
          try { recorder.stop(); } catch { finalize(false); }
        } else {
          finalize(false);
        }
      };
      recorder.onstop = () => finalize(true);

      videoExportStopRef.current = (completedNaturally = false) => {
        if (!videoExportSessionRef.current || videoExportSessionRef.current !== session) return;
        session!.completedNaturally = completedNaturally;
        if (session!.mode === 'timelapse' && !viewer.isDestroyed()) {
          setViewerInstant(cesiumJulianDateToDate(viewer.clock.currentTime), false);
          viewer.clock.multiplier = 0;
          viewer.clock.shouldAnimate = false;
          clockPlayingRef.current = false;
          setPlaying(false);
          setTimeDirection('pause');
        }
        setVideoExportStatus(completedNaturally ? 'UTC interval complete. Finalizing video…' : 'Stopping video…');
        if (recorder.state !== 'inactive') {
          try { recorder.stop(); } catch { finalize(false); }
        } else {
          finalize(true);
        }
      };

      recorder.start(1000);
      session.removePostRender = viewer.scene.postRender.addEventListener(() => {
        const activeSession = videoExportSessionRef.current;
        if (!activeSession || activeSession !== session || activeSession.finalized || viewer.isDestroyed()) return;
        try {
          drawVideoExportFrame(activeSession.context, viewer.canvas, activeSession.canvas.width, activeSession.canvas.height);
        } catch (drawError) {
          setVideoExportError(`Could not copy the Cesium frame: ${drawError instanceof Error ? drawError.message : String(drawError)}`);
          videoExportStopRef.current?.(false);
        }
      });
      setVideoExportRecording(true);
      setVideoExportBusy(false);
      setVideoExportStatus(mode === 'timelapse'
        ? `Recording timelapse · ${fps} FPS · ${multiplier.toLocaleString()}× simulation speed.`
        : `Recording live scene · ${fps} FPS · ${mimeType}.`);

      const pumpFrames = () => {
        const activeSession = videoExportSessionRef.current;
        if (!activeSession || activeSession !== session || activeSession.finalized) return;
        if (viewer.isDestroyed()) {
          videoExportStopRef.current?.(false);
          return;
        }
        if (activeSession.mode === 'timelapse' && activeSession.stopTime) {
          const currentMs = cesiumJulianDateToDate(viewer.clock.currentTime).getTime();
          const startMs = activeSession.startTime.getTime();
          const stopMs = activeSession.stopTime.getTime();
          const progress = clamp((currentMs - startMs) / (stopMs - startMs), 0, 1);
          if (performance.now() - activeSession.lastUiUpdate > 350) {
            activeSession.lastUiUpdate = performance.now();
            setVideoExportProgress(progress * 100);
            setVideoExportStatus(`Timelapse ${Math.round(progress * 100)}% · ${formatCalendarDateTime(cesiumJulianDateToDate(viewer.clock.currentTime))}`);
          }
          if (currentMs >= stopMs) {
            setViewerInstant(activeSession.stopTime, false);
            viewer.clock.multiplier = 0;
            viewer.clock.shouldAnimate = false;
            clockPlayingRef.current = false;
            setPlaying(false);
            setTimeDirection('pause');
            viewer.scene.requestRender();
            // Wait for Cesium to render the exact stop instant, copy that final
            // frame into the MediaRecorder canvas, then close the video stream.
            void waitForVideoExportRender(viewer, () => {
              if (activeSession.finalized || videoExportSessionRef.current !== activeSession) return;
              drawVideoExportFrame(activeSession.context, viewer.canvas, activeSession.canvas.width, activeSession.canvas.height);
            }).then(() => {
              if (viewer.isDestroyed() || activeSession.finalized || videoExportSessionRef.current !== activeSession) return;
              setVideoExportProgress(100);
              window.setTimeout(() => {
                if (!activeSession.finalized && videoExportSessionRef.current === activeSession) {
                  videoExportStopRef.current?.(true);
                }
              }, Math.ceil(1000 / Number(videoExportFps)) + 40);
            }).catch(() => videoExportStopRef.current?.(true));
            return;
          }
        }
        videoExportFrameLoopRef.current = requestAnimationFrame(pumpFrames);
      };
      videoExportFrameLoopRef.current = requestAnimationFrame(pumpFrames);
    } catch (startError) {
      const activeSession = videoExportSessionRef.current;
      if (activeSession && !activeSession.finalized) {
        activeSession.finalized = true;
        if (activeSession.removePostRender) {
          activeSession.removePostRender();
          activeSession.removePostRender = null;
        }
        activeSession.stream.getTracks().forEach((track) => track.stop());
        if (!activeSession.viewer.isDestroyed()) {
          activeSession.viewer.clock.currentTime = JulianDate.clone(activeSession.previousClockTime);
          activeSession.viewer.clock.multiplier = activeSession.previousClockMultiplier;
          activeSession.viewer.clock.shouldAnimate = activeSession.previousClockShouldAnimate;
          clockPlayingRef.current = activeSession.previousClockShouldAnimate;
          setPlaying(activeSession.previousClockShouldAnimate);
          setTimeDirection(activeSession.previousClockShouldAnimate
            ? (activeSession.previousClockMultiplier < 0 ? 'reverse' : 'forward')
            : 'pause');
          setSimulationTime(formatCalendarDateTime(cesiumJulianDateToDate(activeSession.previousClockTime)));
          activeSession.viewer.resolutionScale = activeSession.previousResolutionScale;
          activeSession.viewer.resize();
          activeSession.viewer.scene.requestRender();
        }
        if (droneEntityRef.current) droneEntityRef.current.show = activeSession.previousDroneEntityShow;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = activeSession.previousDroneModelShow;
        videoExportHideDroneRef.current = false;
        videoExportSessionRef.current = null;
      } else if (preStartSnapshot) {
        const snapshot = preStartSnapshot;
        if (!snapshot.viewer.isDestroyed()) {
          snapshot.viewer.clock.currentTime = JulianDate.clone(snapshot.clockTime);
          snapshot.viewer.clock.multiplier = snapshot.clockMultiplier;
          snapshot.viewer.clock.shouldAnimate = snapshot.clockShouldAnimate;
          clockPlayingRef.current = snapshot.clockShouldAnimate;
          setPlaying(snapshot.clockShouldAnimate);
          setTimeDirection(snapshot.clockShouldAnimate
            ? (snapshot.clockMultiplier < 0 ? 'reverse' : 'forward')
            : 'pause');
          setSimulationTime(formatCalendarDateTime(cesiumJulianDateToDate(snapshot.clockTime)));
          snapshot.viewer.resolutionScale = snapshot.resolutionScale;
          snapshot.viewer.resize();
          snapshot.viewer.scene.requestRender();
        }
        if (droneEntityRef.current) droneEntityRef.current.show = snapshot.droneEntityShow;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = snapshot.droneModelShow;
        videoExportHideDroneRef.current = false;
        if (outputStream) outputStream.getTracks().forEach((track) => track.stop());
      } else if (outputStream) {
        outputStream.getTracks().forEach((track) => track.stop());
      }
      videoExportRecorderRef.current = null;
      videoExportStopRef.current = null;
      videoExportTimelapseLockRef.current = false;
      setVideoExportRecording(false);
      setVideoExportBusy(false);
      setVideoExportError(startError instanceof Error ? startError.message : String(startError));
      setVideoExportStatus('Could not start video recording.');
      if (videoExportFrameLoopRef.current !== null) {
        cancelAnimationFrame(videoExportFrameLoopRef.current);
        videoExportFrameLoopRef.current = null;
      }
    }
  }, [videoExportBusy, videoExportFormat, videoExportResolution, videoExportFps, videoExportMode,
      videoExportStartDate, videoExportStartTime, videoExportStopDate, videoExportStopTime,
      videoExportSpeed, videoExportHideDrone, videoExportFileName, applyVideoExportObserver,
      applyVideoExportCameraSettings, setViewerInstant]);

  const takeVideoExportScreenshot = useCallback(async () => {
    if (videoExportBusy || videoExportSessionRef.current) return;
    setVideoExportBusy(true);
    setVideoExportError('');
    try {
      const viewer = viewerRef.current;
      if (!viewer || viewer.isDestroyed()) throw new Error('The Cesium scene is not ready.');
      if (!applyVideoExportObserver() || !applyVideoExportCameraSettings()) throw new Error('Correct the highlighted observer or camera settings first.');
      const outputSize = videoExportResolution === '3840x2160' ? { width: 3840, height: 2160 } : { width: 1920, height: 1080 };
      const previousResolutionScale = viewer.resolutionScale;
      const previousDroneEntityShow = droneEntityRef.current?.show ?? true;
      const previousDroneModelShow = droneModelRigRef.current?.model.show ?? true;
      videoExportHideDroneRef.current = videoExportHideDrone;
      try {
        const cssWidth = Math.max(1, viewer.canvas.clientWidth);
        const cssHeight = Math.max(1, viewer.canvas.clientHeight);
        const requestedScale = Math.min(outputSize.width / cssWidth, outputSize.height / cssHeight);
        viewer.resolutionScale = clamp(requestedScale, 1, 3);
        if (videoExportHideDrone) {
          if (droneEntityRef.current) droneEntityRef.current.show = false;
          if (droneModelRigRef.current) droneModelRigRef.current.model.show = false;
        }
        viewer.resize();
        const outputCanvas = document.createElement('canvas');
        outputCanvas.width = outputSize.width;
        outputCanvas.height = outputSize.height;
        const context = outputCanvas.getContext('2d', { alpha: false });
        if (!context) throw new Error('Could not create the screenshot canvas.');
        await waitForVideoExportRender(viewer, () => drawVideoExportFrame(context, viewer.canvas, outputCanvas.width, outputCanvas.height));
        const mimeType = videoExportScreenshotFormat === 'jpeg' ? 'image/jpeg'
          : videoExportScreenshotFormat === 'webp' ? 'image/webp' : 'image/png';
        const blob = await new Promise<Blob | null>((resolve) => {
          outputCanvas.toBlob(resolve, mimeType, videoExportScreenshotFormat === 'png' ? undefined : 0.94);
        });
        if (!blob) throw new Error(`The browser could not encode a ${videoExportScreenshotFormat.toUpperCase()} screenshot.`);
        const stem = videoExportFileName.trim().replace(/[\\/:*?"<>|]+/g, '_') || 'Eclipsa_Captura';
        const actualMime = blob.type || mimeType;
        const extension = actualMime === 'image/jpeg' ? 'jpg' : actualMime === 'image/webp' ? 'webp' : 'png';
        downloadVideoExportBlob(blob, `${stem}.${extension}`);
        setVideoExportStatus(`Screenshot saved · ${outputSize.width} × ${outputSize.height} · ${actualMime}.`);
      } finally {
        if (droneEntityRef.current) droneEntityRef.current.show = previousDroneEntityShow;
        if (droneModelRigRef.current) droneModelRigRef.current.model.show = previousDroneModelShow;
        videoExportHideDroneRef.current = false;
        if (!viewer.isDestroyed()) {
          viewer.resolutionScale = previousResolutionScale;
          viewer.resize();
          viewer.scene.requestRender();
        }
      }
    } catch (captureError) {
      setVideoExportError(captureError instanceof Error ? captureError.message : String(captureError));
      setVideoExportStatus('Screenshot capture failed.');
    } finally {
      setVideoExportBusy(false);
    }
  }, [videoExportBusy, videoExportResolution, videoExportScreenshotFormat, videoExportFileName,
      videoExportHideDrone, applyVideoExportObserver, applyVideoExportCameraSettings]);

  const closeVideoExport = useCallback(() => {
    if (videoExportSessionRef.current) {
      videoExportStopRef.current?.(false);
      setVideoExportStatus('Recording stopped. Finalizing the file before closing the export panel.');
      return;
    }
    setVideoExportOpen(false);
  }, []);

  const applySimulatorSettings = async (requested: SimulatorSettings) => {
    const next = normalizeSimulatorSettings(requested);
    const previousToken = simulatorSettingsRef.current.cesiumIonToken;
    let applyNotice = 'Settings applied and saved in this browser. The saved launch location is used the next time the simulator starts.';
    simulatorSettingsRef.current = next;
    mouseSensitivityRef.current = next.mouseSensitivity;
    setSimulatorSettings(next);
    setSettingsDraft(next);
    solarEclipseShadowRef.current?.setAppearance({
      umbraColor: next.umbraShadowColor,
      umbraOpacity: next.umbraShadowOpacity,
      penumbraColor: next.penumbraShadowColor,
      penumbraOpacity: next.penumbraShadowOpacity,
      antumbraColor: next.antumbraShadowColor,
      antumbraOpacity: next.antumbraShadowOpacity,
    });
    try {
      window.localStorage.setItem(SIMULATOR_SETTINGS_STORAGE_KEY, JSON.stringify(next));
    } catch (storageError) {
      console.error('[Settings] Could not persist browser settings:', storageError);
      applyNotice = 'Settings applied for this session, but browser storage is unavailable so they will not persist after closing this browser.';
    }

    const active = viewerRef.current;
    if (active && !active.isDestroyed()) {
      // Cesium uses undefined to let the browser choose the requestAnimationFrame rate.
      (active as unknown as { targetFrameRate: number | undefined }).targetFrameRate =
        next.fpsLimit === 0 ? undefined : next.fpsLimit;
      active.resolutionScale = next.resolutionScale / 100;
      active.resize();
      active.scene.globe.maximumScreenSpaceError = ({ performance: 12, balanced: 6, quality: 3.5, ultra: 2 } as const)[next.terrainQuality];
      active.scene.globe.tileCacheSize = next.cacheTiles;
      active.scene.globe.enableLighting = next.enableLighting;
      active.scene.globe.showGroundAtmosphere = next.groundAtmosphere;
      active.scene.globe.showWaterEffect = next.waterEffect;
      active.scene.requestRender();
      const frustum = active.camera.frustum;
      if ('fov' in frustum && typeof frustum.fov === 'number') {
        frustum.fov = CesiumMath.toRadians(next.defaultFov);
        opticsFovRef.current = next.defaultFov;
        opticsSavedFovRef.current = next.defaultFov;
        setOpticsFov(next.defaultFov);
      }
    }

    if (globeHost.current) globeHost.current.style.filter = `brightness(${next.brightness})`;

    if (droneEntityRef.current) droneEntityRef.current.show = next.showDrone;
    const droneRig = droneModelRigRef.current;
    if (droneRig && !droneRig.model.isDestroyed()) {
      droneRig.model.show = next.showDrone && !videoExportHideDroneRef.current;
    }

    if (next.displayMode === 'fullscreen' && !document.fullscreenElement) {
      try {
        await document.documentElement.requestFullscreen();
      } catch (fullscreenError) {
        applyNotice += ' The browser refused fullscreen; use its fullscreen control.';
      }
    } else if (next.displayMode === 'windowed' && document.fullscreenElement) {
      try { await document.exitFullscreen(); } catch (fullscreenError) {
        applyNotice += ' The browser could not exit fullscreen.';
      }
    }

    setSettingsOpen(false);
    setSettingsLocationPickerOpen(false);
    setMapNotice(applyNotice);

    if (next.cesiumIonToken !== previousToken) {
      setMapNotice('Cesium token saved. Reloading the simulator to initialise Cesium with the new token…');
      window.location.reload();
    }
  };

  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';
  const headingCardinal = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][Math.round(droneTelemetry.heading / 45) % 8];
  const hudViewer = viewerRef.current;
  const hudInstant = hudViewer && !hudViewer.isDestroyed() ? cesiumJulianDateToDate(hudViewer.clock.currentTime) : null;
  const hudUtc = formatHudDateTime(hudInstant);
  const hudLocalSolarInstant = hudInstant
    ? new Date(hudInstant.getTime() + Math.round(droneTelemetry.longitude * 240) * 1000)
    : null;
  const hudLocalSolar = formatHudDateTime(hudLocalSolarInstant);
  const hudSunDistanceKm = celestialPositionsRef.current.Sun?.distance_km;
  const hudMoonDistanceKm = celestialPositionsRef.current.Moon?.distance_km;
  const hudSolarDisc = calculateLiveSolarDiscTelemetry(celestialPositionsRef.current);
  const hudSpeedValue = orbitalMotionRef.current
    ? (orbitalMotionRef.current.orbitalSpeedMps / 1000).toFixed(2)
    : String(droneTelemetry.speed);
  const hudSpeedUnit = orbitalMotionRef.current ? 'KM/S' : 'KM/H';

  return (
    <main className={`simulator-shell ${simulatorSettings.hideUi ? 'simulator-ui-hidden' : ''}`}>
      <div className="globe-stage" ref={globeHost} />
      {simulatorSettings.hideUi && (
        <button type="button" className="ui-restore-button" onClick={() => {
          const restored = { ...simulatorSettingsRef.current, hideUi: false };
          simulatorSettingsRef.current = restored;
          setSimulatorSettings(restored);
          setSettingsDraft(restored);
          try { window.localStorage.setItem(SIMULATOR_SETTINGS_STORAGE_KEY, JSON.stringify(restored)); } catch (error) { console.warn('[Settings] UI visibility could not be saved.', error); }
        }}>SHOW UI</button>
      )}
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
            <span className="tool-caption">{cameraMode === 'ground' ? 'GROUND VIEW' : cameraMode === 'overhead' ? 'TOP VIEW' : cameraMode.toUpperCase()}</span>
          </button>
          <button type="button" className={`tool-button ${localCircumstancesOpen ? 'selected' : ''}`} onClick={toggleLocalCircumstances} title="Show local solar-eclipse circumstances for the drone position and current simulation time">
            <span className="tool-icon"><Icon name="eclipse"/></span>
            <span className="tool-caption">LOCAL DATA</span>
          </button>
          <button type="button" className={`tool-button play-button ${playing ? 'playing' : ''}`} onClick={togglePlay} title={playing ? 'Pause simulation time' : 'Play simulation time'}>
            <span className="tool-icon"><Icon name={playing ? 'pause' : 'play'}/></span>
            <span className="tool-caption">{playing ? 'PAUSE' : 'PLAY'}</span>
          </button>
        
          <button type="button" className="tool-button camera-perspectives-launch" onClick={() => { setCameraPerspectivesOpen(true); setMainMenuOpen(false); }} title="Choose one of six camera perspectives">
            <span className="tool-icon">◉</span>
            <span className="tool-caption">CAMERAS</span>
          </button>
          <button
            type="button"
            className={`tool-button weather-tool-button ${weatherOpen ? 'selected' : ''}`}
            onClick={() => { setWeatherOpen((value) => !value); setMainMenuOpen(false); }}
            aria-expanded={weatherOpen}
            title="Adjust volumetric clouds, height fog and precipitation"
          >
            <span className="tool-icon" aria-hidden="true">
              <svg viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                <path d="M8.2 23.5h15a5.1 5.1 0 0 0 .2-10.2A7.6 7.6 0 0 0 9 11.8a5.9 5.9 0 0 0-.8 11.7Z"/>
                <path d="M11 27l-1 2M17 27l-1 2M23 27l-1 2" opacity=".8"/>
              </svg>
            </span>
            <span className="tool-caption">WEATHER</span>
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

      
      {weatherOpen && (
        <WeatherPanel
          settings={weatherSettings}
          onChange={(nextSettings) => {
            setWeatherSettings(nextSettings);
            weatherSystemRef.current?.setSettings(nextSettings);
          }}
          onReset={() => {
            const defaults = { ...DEFAULT_WEATHER_SETTINGS };
            setWeatherSettings(defaults);
            weatherSystemRef.current?.setSettings(defaults);
          }}
          onClose={() => setWeatherOpen(false)}
        />
      )}

      {helpSearchOpen && (
        <HelpSearch onClose={() => setHelpSearchOpen(false)} onNavigate={navigateFromHelp} />
      )}

      {bookmarksOpen && (
        <BookmarkManager
          onClose={() => setBookmarksOpen(false)}
          getCurrentData={getCurrentBookmarkData}
          onVisit={visitBookmark}
        />
      )}

      {eclipsePathOpen && (
        <section className="eclipse-path-overlay" role="dialog" aria-modal="true" aria-label="Eclipse path map">
          <div className="eclipse-path-window">
            <header className="eclipse-path-header">
              <div><span className="eclipse-path-kicker">GLOBAL SHADOW GEOMETRY · SKYFIELD / JPL</span><h2>2D ECLIPSE PATH MAP</h2></div>
              <button type="button" className="eclipse-path-close" onClick={() => setEclipsePathOpen(false)} aria-label="Close eclipse path map">×</button>
            </header>
            <div className="eclipse-path-map-wrap">
              <div className="eclipse-path-world" role="img" aria-label="World map with calculated eclipse path">
                <svg viewBox="0 0 1200 560" preserveAspectRatio="none">
                  <defs><clipPath id="eclipse-path-map-clip"><rect x="0" y="0" width="1200" height="560"/></clipPath></defs>
                  <g clipPath="url(#eclipse-path-map-clip)">
                    {eclipsePathData?.features.map((feature, index) => {
                      const coords = feature.geometry.coordinates as number[][] | number[][][];
                      const points = feature.geometry.type === 'Polygon' ? ((coords as number[][][])[0] ?? []) : (coords as number[][]);
                      const pathD = points.map((point, pointIndex) => `${pointIndex ? 'L' : 'M'}${((point[0] + 180) / 360 * 1200).toFixed(2)},${((90 - point[1]) / 180 * 560).toFixed(2)}`).join(' ') + (feature.geometry.type === 'Polygon' ? ' Z' : '');
                      const isBand = feature.properties.kind === 'central_shadow_band';
                      if ((isBand && !showEclipseBand) || (!isBand && !showEclipseAxis)) return null;
                      return <path key={`${String(feature.properties.kind)}-${index}`} d={pathD} className={isBand ? 'eclipse-path-band' : 'eclipse-path-axis'}/>;
                    })}
                  </g>
                </svg>
                {!eclipsePathData?.features.length && <div className="eclipse-path-map-empty">{eclipsePathLoading ? 'CALCULATING GLOBAL ECLIPSE PATH…' : 'NO CENTRAL ECLIPSE PATH FOR THIS DATE'}</div>}
              </div>
              <div className="eclipse-path-map-caption">WORLD MAP · EQUIRECTANGULAR PROJECTION · WGS84 GROUND GEOMETRY</div>
            </div>
            <div className="eclipse-path-controls">
              <section className="eclipse-path-options">
                <h3>PATH VISIBILITY</h3>
                <label><input type="checkbox" checked={showEclipseBand} onChange={(event) => setShowEclipseBand(event.target.checked)}/><span>Show {eclipsePathData?.properties?.eclipse_type === 'annular' ? 'annularity' : 'totality'} band</span></label>
                <label><input type="checkbox" checked={showEclipseAxis} onChange={(event) => setShowEclipseAxis(event.target.checked)}/><span>Show central eclipse axis</span></label>
                <button type="button" className="eclipse-path-primary" disabled={eclipsePathLoading} onClick={() => void loadEclipsePathForCurrentTime()}>{eclipsePathLoading ? 'CALCULATING…' : 'RECALCULATE FOR SIMULATION DATE'}</button>
              </section>
              <section className="eclipse-path-actions">
                <h3>CESIUM GLOBE OVERLAY</h3>
                <button type="button" className="eclipse-path-toggle" onClick={() => void applyEclipsePathToGlobe(!showEclipsePathOnGlobe)} disabled={!eclipsePathData?.features.length}>{showEclipsePathOnGlobe ? 'REMOVE BAND FROM 3D GLOBE' : 'SHOW BAND ON 3D GLOBE'}</button>
                <p>The corridor is loaded as a dedicated GeoJSON data source and clamped to the Cesium terrain surface.</p>
              </section>
            </div>
            <footer className="eclipse-path-footer">
              <div className="eclipse-path-status" role="status">{eclipsePathError || (eclipsePathData?.features.length ? `ECLIPSE TYPE: ${String(eclipsePathData.properties?.eclipse_type ?? 'CENTRAL').toUpperCase()} · ${String(eclipsePathData.properties?.points ?? '—')} PATH SAMPLES` : 'Choose a simulation date with a central solar eclipse.')}</div>
              <div className="eclipse-path-footer-actions"><button type="button" onClick={() => setEclipsePathOpen(false)}>CLOSE</button></div>
            </footer>
          </div>
        </section>
      )}

      {settingsOpen && (
        <section className="simulator-settings-overlay" role="dialog" aria-modal="true" aria-label="Settings and performance">
          <div className="simulator-settings-window">
            <header className="simulator-settings-header">
              <div>
                <span className="simulator-settings-kicker">LOCAL BROWSER PREFERENCES</span>
                <h2>SETTINGS &amp; PERFORMANCE</h2>
              </div>
              <button type="button" className="simulator-settings-close" onClick={() => setSettingsOpen(false)} aria-label="Close settings">×</button>
            </header>

            <div className="simulator-settings-scroll">
              <section id="help-anchor-performance" data-help-section="performance" className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>01</span><h3>DISPLAY &amp; PERFORMANCE</h3></div>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-display-mode">Display mode</label>
                  <select id="settings-display-mode" value={settingsDraft.displayMode} onChange={(event) => setSettingsDraft((current) => ({ ...current, displayMode: event.target.value as SimulatorSettings['displayMode'] }))}>
                    <option value="windowed">Windowed</option><option value="fullscreen">Browser fullscreen</option>
                  </select>
                </div>
                <p className="simulator-settings-hint">Fullscreen is requested when you press Apply. Browsers require a user click; it cannot be forced silently after a restart.</p>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-quality">Graphics performance preset</label>
                  <select id="settings-quality" value={settingsDraft.qualityPreset} onChange={(event) => {
                    const preset = event.target.value as SettingsQualityPreset;
                    setSettingsDraft((current) => ({ ...current, qualityPreset: preset, ...QUALITY_PRESET_VALUES[preset] }));
                  }}>
                    <option value="performance">Low · Performance</option>
                    <option value="balanced">Balanced</option>
                    <option value="quality">High · Quality</option>
                    <option value="ultra">Ultra · Maximum detail</option>
                  </select>
                </div>
                <p className="simulator-settings-hint">The preset changes terrain detail, terrain cache, render resolution and FPS. Each value can still be adjusted separately below.</p>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-fps">Frame-rate limit</label>
                  <select id="settings-fps" value={String(settingsDraft.fpsLimit)} onChange={(event) => setSettingsDraft((current) => ({ ...current, fpsLimit: Number(event.target.value) as SimulatorSettings['fpsLimit'] }))}>
                    <option value="30">30 FPS</option><option value="40">40 FPS</option><option value="60">60 FPS</option><option value="0">Unlimited · browser limit</option>
                  </select>
                </div>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-resolution">3D resolution scale <strong>{Math.round(settingsDraft.resolutionScale)}%</strong></label>
                  <input id="settings-resolution" type="range" min="50" max="100" step="1" value={settingsDraft.resolutionScale} onChange={(event) => setSettingsDraft((current) => ({ ...current, resolutionScale: Number(event.target.value) }))}/>
                  <p className="simulator-settings-hint">Lower values reduce the Cesium canvas render resolution and GPU load.</p>
                </div>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-brightness">Scene brightness <strong>{settingsDraft.brightness.toFixed(2)}×</strong></label>
                  <input id="settings-brightness" type="range" min="0.7" max="1.5" step="0.01" value={settingsDraft.brightness} onChange={(event) => setSettingsDraft((current) => ({ ...current, brightness: Number(event.target.value) }))}/>
                </div>
                <div className="simulator-settings-static-row"><span>Vertical sync (VSync)</span><strong>Managed by the browser / GPU driver</strong></div>
                <p className="simulator-settings-hint">A web page cannot reliably switch the operating system's VSync setting. The browser compositor controls it.</p>
              </section>

              <section id="help-anchor-cesium" data-help-section="cesium" className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>02</span><h3>CESIUM WORLD &amp; ENVIRONMENT</h3></div>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-terrain-quality">3D terrain detail</label>
                  <select id="settings-terrain-quality" value={settingsDraft.terrainQuality} onChange={(event) => setSettingsDraft((current) => ({ ...current, terrainQuality: event.target.value as SettingsTerrainQuality }))}>
                    <option value="performance">Low · faster streaming</option><option value="balanced">Medium</option><option value="quality">High</option><option value="ultra">Epic · maximum detail</option>
                  </select>
                </div>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-cache">Terrain tile cache</label>
                  <select id="settings-cache" value={String(settingsDraft.cacheTiles)} onChange={(event) => setSettingsDraft((current) => ({ ...current, cacheTiles: Number(event.target.value) as SimulatorSettings['cacheTiles'] }))}>
                    <option value="256">256 tiles · lower memory</option><option value="512">512 tiles · standard</option><option value="768">768 tiles · gaming PC</option><option value="1024">1024 tiles · high memory</option>
                  </select>
                </div>
                <p className="simulator-settings-hint">Cesium's terrain cache is configured in tiles, not MB. Larger values retain more recently used terrain tiles in memory.</p>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.enableLighting} onChange={(event) => setSettingsDraft((current) => ({ ...current, enableLighting: event.target.checked }))}/><span>Planetary lighting</span></label>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.groundAtmosphere} onChange={(event) => setSettingsDraft((current) => ({ ...current, groundAtmosphere: event.target.checked }))}/><span>Ground atmosphere</span></label>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.waterEffect} onChange={(event) => setSettingsDraft((current) => ({ ...current, waterEffect: event.target.checked }))}/><span>Ocean water effect (when terrain provides a water mask)</span></label>

                <div className="simulator-settings-token">
                  <label htmlFor="settings-cesium-token">Cesium ion access token</label>
                  <div className="simulator-settings-token-input">
                    <input id="settings-cesium-token" type={settingsShowToken ? 'text' : 'password'} autoComplete="off" spellCheck={false} placeholder="Leave empty to use VITE_CESIUM_ION_TOKEN" value={settingsDraft.cesiumIonToken} onChange={(event) => setSettingsDraft((current) => ({ ...current, cesiumIonToken: event.target.value }))}/>
                    <button type="button" onClick={() => setSettingsShowToken((visible) => !visible)}>{settingsShowToken ? 'HIDE' : 'SHOW'}</button>
                  </div>
                  <a href="https://ion.cesium.com/" target="_blank" rel="noreferrer">Get or manage a token on Cesium ion</a>
                  <p className="simulator-settings-hint">The token is stored in this browser's localStorage. Changing it reloads the app so imagery and terrain can initialise with the new token.</p>
                </div>
              </section>

              <section id="help-anchor-flight" data-help-section="flight" className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>03</span><h3>FLIGHT, CAMERA &amp; INTERFACE</h3></div>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.showDrone} onChange={(event) => setSettingsDraft((current) => ({ ...current, showDrone: event.target.checked }))}/><span>Show drone model and marker</span></label>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.buildingCollisionsEnabled} onChange={(event) => setSettingsDraft((current) => ({ ...current, buildingCollisionsEnabled: event.target.checked }))}/><span>Building collision detection (can reduce performance)</span></label>
                <p className="simulator-settings-hint">When enabled, the simulator queries nearby Google Photorealistic 3D Tiles to stop the drone at building surfaces. Disabled by default for smoother flight. Collision queries remain off in Top View.</p>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.hideUi} onChange={(event) => setSettingsDraft((current) => ({ ...current, hideUi: event.target.checked }))}/><span>Hide simulator interface (a SHOW UI button remains)</span></label>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-sensitivity">Mouse-look sensitivity <strong>{settingsDraft.mouseSensitivity.toFixed(2)}×</strong></label>
                  <input id="settings-sensitivity" type="range" min="0.25" max="2.5" step="0.05" value={settingsDraft.mouseSensitivity} onChange={(event) => setSettingsDraft((current) => ({ ...current, mouseSensitivity: Number(event.target.value) }))}/>
                </div>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-fov">Default camera FOV <strong>{settingsDraft.defaultFov.toFixed(1)}°</strong></label>
                  <input id="settings-fov" type="range" min="35" max="115" step="1" value={settingsDraft.defaultFov} onChange={(event) => setSettingsDraft((current) => ({ ...current, defaultFov: Number(event.target.value) }))}/>
                </div>
              </section>

              <section id="help-anchor-location" data-help-section="location" className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>04</span><h3>FLIGHT START LOCATION</h3></div>
                <div className="simulator-settings-static-row simulator-settings-start-location-display">
                  <span>Saved launch coordinates</span>
                  <strong>{settingsDraft.startLatitude.toFixed(5)}°, {settingsDraft.startLongitude.toFixed(5)}° · {Math.round(settingsDraft.startAltitudeOffset)} m AGL</strong>
                </div>
                <div className="simulator-settings-button-row">
                  <button type="button" className="settings-secondary-button" onClick={() => {
                    const current = droneStateRef.current;
                    if (!current) { setSettingsMessage('Drone telemetry is not ready yet.'); return; }
                    setSettingsDraft((draft) => ({ ...draft, startLatitude: current.latitude, startLongitude: current.longitude, startAltitudeOffset: Math.max(0.6, current.altitude - droneReferenceElevationRef.current) }));
                    setSettingsMessage('Current drone position copied. Press APPLY SETTINGS to save it as the next launch point.');
                  }}>USE CURRENT DRONE POSITION</button>
                  <button type="button" className="settings-map-button" onClick={() => {
                    setSettingsOpen(false);
                    setSettingsLocationPickerOpen(true);
                  }}>OPEN INTERACTIVE MAP</button>
                </div>
                <p className="simulator-settings-hint">Search for a city, enter exact latitude / longitude, or click the 2D world map. Drag to pan and use the mouse wheel or + / − controls to zoom. The selected location is saved as the next launch point only after you press APPLY SETTINGS.</p>
              </section>

              <section id="help-anchor-shadows" data-help-section="shadows" className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>05</span><h3>UMBRA / PENUMBRA / ANTUMBRA</h3></div>
                <p className="simulator-settings-hint">These appearance settings apply to both the 3D shadow volumes and their independent terrain-clamped 2D footprints. Changes take effect when you press APPLY SETTINGS.</p>
                <div className="shadow-style-settings">
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>UMBRA</strong><small>Total central shadow · 3D cone + ground core</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-umbra-shadow-color">COLOUR</label><input id="settings-umbra-shadow-color" type="color" value={settingsDraft.umbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, umbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.umbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-umbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.umbraShadowOpacity * 100)}%</strong></label><input id="settings-umbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.umbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, umbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>ANTUMBRA</strong><small>Annular central shadow · 3D continuation + ground core</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-antumbra-shadow-color">COLOUR</label><input id="settings-antumbra-shadow-color" type="color" value={settingsDraft.antumbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, antumbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.antumbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-antumbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.antumbraShadowOpacity * 100)}%</strong></label><input id="settings-antumbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.antumbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, antumbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>PENUMBRA</strong><small>Partial outer shadow · 3D cone + ground transition</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-penumbra-shadow-color">COLOUR</label><input id="settings-penumbra-shadow-color" type="color" value={settingsDraft.penumbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, penumbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.penumbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-penumbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.penumbraShadowOpacity * 100)}%</strong></label><input id="settings-penumbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.penumbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, penumbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                </div>
                <p className="simulator-settings-hint">Ground footprints are classified on Cesium World Terrain only. If the complete cone boundary does not intersect the WGS84 ellipsoid, no closed ground footprint is drawn for that shadow.</p>
              </section>

              <section id="help-anchor-credits" data-help-section="credits" className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>06</span><h3>CREDITS &amp; LICENSES</h3></div>
                <button type="button" className="settings-secondary-button settings-credits-toggle" onClick={() => setSettingsCreditsOpen(true)}>VIEW CREDITS &amp; LICENSES</button>
                <p className="simulator-settings-hint">Development contributors, astronomy data providers, software dependencies, visual assets, licenses and research references.</p>
              </section>
            </div>

            <footer className="simulator-settings-footer">
              <div className="simulator-settings-feedback" role="status">{settingsMessage || 'Settings are saved locally in this browser when you apply them.'}</div>
              <div className="simulator-settings-actions">
                <button type="button" className="settings-reset-button" onClick={() => {
                  setSettingsDraft(DEFAULT_SIMULATOR_SETTINGS);
                  setSettingsMessage('Defaults restored in the editor. Press APPLY SETTINGS to save them.');
                }}>RESET TO DEFAULT</button>
                <button type="button" className="settings-apply-button" onClick={() => void applySimulatorSettings(settingsDraft)}>APPLY SETTINGS</button>
              </div>
            </footer>
          </div>
        </section>
      )}

      {settingsCreditsOpen && (
        <section className="simulator-credits-overlay" role="dialog" aria-modal="true" aria-label="Credits and licenses">
          <div className="simulator-credits-window">
            <header className="simulator-credits-header">
              <div>
                <span className="simulator-credits-kicker">ECLIPSE SIMULATOR · ATTRIBUTION</span>
                <h2>CREDITS &amp; LICENSES</h2>
              </div>
              <button type="button" className="simulator-credits-close" onClick={() => setSettingsCreditsOpen(false)} aria-label="Close credits">×</button>
            </header>
            <div className="simulator-credits-scroll">
              {SIMULATOR_CREDITS.map((section, sectionIndex) => (
                <section className="simulator-credits-section" key={section.title}>
                  <h3><span>{String(sectionIndex + 1).padStart(2, '0')}</span>{section.title}</h3>
                  {section.entries.map((entry, entryIndex) => (
                    <article className="simulator-credits-entry" key={`${entry.title}-${entryIndex}`}>
                      <div className="simulator-credits-entry-heading">
                        <strong>• {entry.title}</strong>
                        {entry.url && <a href={entry.url} target="_blank" rel="noreferrer">VIEW LINK ↗</a>}
                      </div>
                      <p>{entry.details}</p>
                    </article>
                  ))}
                </section>
              ))}
              <p className="simulator-credits-legal">
                This software requires an active internet connection to retrieve current ephemeris data and remote map resources.
                All textures, models, software libraries and astronomical datasets remain subject to their respective licenses and attribution requirements.
                The original native desktop edition uses Unreal® Engine. Unreal® is a trademark or registered trademark of Epic Games, Inc. in the United States and elsewhere. Unreal® Engine, Copyright 1998–2026, Epic Games, Inc. All rights reserved.
                The browser edition uses CesiumJS for 3D globe rendering; it is not an Unreal Engine runtime.
              </p>
            </div>
            <footer className="simulator-credits-footer">
              <span>THIRD-PARTY WORKS REMAIN THE PROPERTY OF THEIR RESPECTIVE AUTHORS</span>
              <button type="button" onClick={() => setSettingsCreditsOpen(false)}>CLOSE</button>
            </footer>
          </div>
        </section>
      )}
      {settingsLocationPickerOpen && (
        <LocationPlacement
          initialLocation={{
            latitude: settingsDraft.startLatitude,
            longitude: settingsDraft.startLongitude,
            elevation_m: settingsDraft.startAltitudeOffset,
          }}
          altitudeMode="agl"
          onClose={() => {
            setSettingsLocationPickerOpen(false);
            setSettingsOpen(true);
          }}
          onApply={(location) => {
            setSettingsDraft((draft) => ({
              ...draft,
              startLatitude: location.latitude,
              startLongitude: location.longitude,
              startAltitudeOffset: Math.max(0.6, location.elevation_m),
            }));
            setSettingsMessage(`Next launch point selected: ${location.latitude.toFixed(5)}°, ${location.longitude.toFixed(5)}° · ${Math.round(location.elevation_m)} m AGL. Press APPLY SETTINGS to save.`);
            setSettingsLocationPickerOpen(false);
            setSettingsOpen(true);
          }}
        />
      )}
      {cameraPerspectivesOpen && (
        <section className="camera-perspectives-panel" role="dialog" aria-modal="true" aria-label="Camera perspectives">
          <header className="camera-perspectives-header">
            <div>
              <span className="camera-perspectives-kicker">FLIGHT VIEW SYSTEM · 06 MODES</span>
              <h2>CAMERA PERSPECTIVES</h2>
              <p>Choose how you observe the Eclipse Simulator.</p>
            </div>
            <button type="button" className="camera-perspectives-close" onClick={() => setCameraPerspectivesOpen(false)} aria-label="Close camera perspectives">×</button>
          </header>
          <div className="camera-perspectives-grid">
            {([
              { id: 'ground', title: 'FOLLOW', subtitle: 'Third-person chase camera', symbol: '↗' },
              { id: 'fpv', title: 'FPV', subtitle: 'Drone cockpit / pilot view', symbol: '⊙' },
              { id: 'orbit', title: 'CINEMATIC', subtitle: 'Extended 22 m chase camera · no camera orbit', symbol: '◉' },
              { id: 'overhead', title: 'SATELLITE', subtitle: 'Vertical top-down observation', symbol: '⌖' },
              { id: 'leo', title: 'LEO · 550 KM', subtitle: 'Circular orbit · 7.59 km/s · 95.6 min', symbol: '◉' },
              { id: 'geo', title: 'GEO · 35,786 KM', subtitle: 'Geostationary · 3.07 km/s · 23 h 56 min', symbol: '◎' },
            ] as const).map((perspective) => (
              <button
                key={perspective.id}
                type="button"
                className={`camera-perspective-option ${cameraMode === perspective.id ? 'active' : ''}`}
                aria-pressed={cameraMode === perspective.id}
                onClick={() => selectCameraPerspective(perspective.id as CameraMode)}
              >
                <span className="camera-perspective-symbol" aria-hidden="true">{perspective.symbol}</span>
                <span className="camera-perspective-copy"><strong>{perspective.title}</strong><small>{perspective.subtitle}</small></span>
                <span className="camera-perspective-check" aria-hidden="true">{cameraMode === perspective.id ? '✓' : '›'}</span>
              </button>
            ))}
          </div>
          <footer className="camera-perspectives-footer"><span>CESIUM CAMERA CONTROL</span><span>SELECT A VIEW TO ACTIVATE</span></footer>
        </section>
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


      {simulatorSettings.showHudTelemetry && !eclipsePanelOpen && <aside className="flight-hud">
        <div className="hud-head"><span className="status-dot"/> DRONE LINK <strong>{globeReady ? 'ONLINE' : 'STARTING'}</strong></div>
        <div className="hud-clock">
          <div><span>DATE · UTC</span><strong>{hudUtc.date}</strong></div>
          <div><span>UTC</span><strong>{hudUtc.time}</strong></div>
          <div><span>LOCAL SOLAR</span><strong>{hudLocalSolar.time}</strong></div>
        </div>
        <div className="hud-speed"><strong>{hudSpeedValue}</strong><span>{hudSpeedUnit}</span></div>
        <div className="hud-divider"/>
        <div className="hud-section-title">SYSTEM &amp; NAVIGATION</div>
        <div className="hud-grid">
          <div><span>FPS</span><strong>{hudFps > 0 ? hudFps : '—'}</strong></div>
          <div><span>CAMERA FOV</span><strong>{opticsFov.toFixed(2)}°</strong></div>
          {/* HUD_LOCATION_IN_SYSTEM_NAVIGATION_V43 */}
          <div><span>LOCATION</span><strong style={{ whiteSpace: 'normal', lineHeight: 1.25 }}>{hudLocationName}</strong></div>
          <div><span>HEADING</span><strong>{String(droneTelemetry.heading).padStart(3, '0')}° {headingCardinal}</strong></div>
          <div><span>VERTICAL SPEED</span><strong>{droneTelemetry.verticalSpeed > 0.05 ? `+${droneTelemetry.verticalSpeed.toFixed(1)} m/s` : droneTelemetry.verticalSpeed < -0.05 ? `${droneTelemetry.verticalSpeed.toFixed(1)} m/s` : '0.0 m/s'}</strong></div>
          <div><span>CAMERA MODE</span><strong>{cameraMode === 'ground' ? 'FOLLOW' : cameraMode === 'overhead' ? 'SATELLITE' : cameraMode === 'orbit' ? 'CINEMATIC' : cameraMode.toUpperCase()}</strong></div>
        </div>
        <div className="hud-section-title">GEOGRAPHIC DATA</div>
        <div className="hud-grid">
          <div><span>GND ALT · AGL</span><strong>{droneTelemetry.altitude.toFixed(1)} m</strong></div>
          <div><span>ABS ALT · WGS84</span><strong>{droneTelemetry.absoluteAltitude.toFixed(1)} m</strong></div>
          <div><span>LATITUDE</span><strong>{formatCoordinate(droneTelemetry.latitude, true)}</strong></div>
          <div><span>LONGITUDE</span><strong>{formatCoordinate(droneTelemetry.longitude)}</strong></div>

        </div>
        <div className="hud-section-title">ASTRONOMICAL TELEMETRY · DE441</div>
        <div className="hud-grid">
          <div><span>SUN DISTANCE</span><strong>{typeof hudSunDistanceKm === 'number' ? formatAstronomicalDistance(hudSunDistanceKm) : '—'}</strong></div>
          <div><span>MOON DISTANCE</span><strong>{typeof hudMoonDistanceKm === 'number' ? formatAstronomicalDistance(hudMoonDistanceKm) : '—'}</strong></div>
          <div><span>ECLIPSE MAGNITUDE</span><strong>{hudSolarDisc ? `${hudSolarDisc.magnitudePercent.toFixed(4)}%` : '—'}</strong></div>
          <div><span>ECLIPSE STATUS</span><strong>{hudSolarDisc?.status ?? 'WAITING FOR DE441'}</strong></div>
        </div>
        <div className="hud-eclipse-status">
          <span>OBSERVER TIME REFERENCE</span>
          <strong>LOCAL MEAN SOLAR TIME · UTC OFFSET {Math.round(droneTelemetry.longitude * 240 / 60)} MIN</strong>
          <small>Altitude is WGS84 ellipsoid height, not orthometric MSL.</small>
        </div>
      </aside>}

      <div className="compass-widget" aria-label={`Heading ${droneTelemetry.heading} degrees`}>
        <div className="compass-ring"><span className="north">N</span><span className="east">E</span><span className="south">S</span><span className="west">W</span><div className="compass-needle" style={{ transform: `translate(-50%, -50%) rotate(${droneTelemetry.heading}deg)` }}><i/></div><b/></div>
        <small>{String(droneTelemetry.heading).padStart(3, '0')}°</small>
      </div>

      <div className="zoom-controls" aria-label="Camera zoom">
        <button type="button" onClick={() => zoomBy(-1)} title={cameraMode === 'overhead' ? 'Zoom in on the terrain' : 'Zoom in'}><Icon name="plus"/></button>
        <button type="button" onClick={() => zoomBy(1)} title={cameraMode === 'overhead' ? 'Zoom out to a wider Earth view' : 'Zoom out'}><Icon name="minus"/></button>
      </div>

      {(cameraMode === 'ground' || cameraMode === 'fpv' || cameraMode === 'orbit') && (
        <div className="virtual-joysticks" aria-label="Drone touch controls">
          <VirtualJoystick side="left" onChange={handleLeftJoystickChange} />
          <VirtualJoystick side="right" onChange={handleRightJoystickChange} />
        </div>
      )}
      <div className="bottom-hints">
        {cameraMode === 'leo' || cameraMode === 'geo' ? (
          <>
            <span>DRAG MOUSE · YAW / LOOK</span>
            <span>DRONE ATTITUDE · BELLY TO EARTH</span>
            <span>DEFAULT VIEW · NADIR</span>
          </>
        ) : cameraMode === 'overhead' ? (
          <>
            <span>DRAG MAP · PAN / CLICK · TELEPORT DRONE</span>
            <span>SCROLL OR ± · ZOOM</span>
            <span>TOP-DOWN · NADIR</span>
          </>
        ) : (
          <>
            <span><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> MOVE</span>
            <span><kbd>Q</kbd> DESCEND</span>
            <span><kbd>E</kbd> CLIMB</span>
            <span><kbd>Z</kbd><kbd>X</kbd> YAW</span>
            <span>DRAG MOUSE · LOOK</span>
            <span>SCROLL · ZOOM</span>
          </>
        )}
      </div>

      <div className="scene-status"><span>{imageryStatus}</span><i/> <span>{terrainStatus}</span></div>

      {mapNotice && <div className="scene-notice" role="status">{mapNotice}</div>}


      {astronomicalTelemetryOpen && (
        <aside className="astronomical-telemetry-panel" role="dialog" aria-label="Astronomical telemetry" aria-live="polite">
          <header className="astronomical-telemetry-header">
            <div>
              <span className="astronomical-telemetry-kicker">LIVE CELESTIAL TRACKING</span>
              <h2>ASTRONOMICAL TELEMETRY</h2>
            </div>
            <button type="button" className="astronomical-telemetry-close" onClick={() => { astronomicalTelemetryOpenRef.current = false; setAstronomicalTelemetryOpen(false); }} aria-label="Close astronomical telemetry">×</button>
          </header>
          <div className="astronomical-telemetry-rule" />
          {astronomicalTelemetryBody ? (
            <>
              <div className="astronomical-telemetry-target">
                <span>TARGET SELECTED</span>
                <strong>{ASTRONOMICAL_NAMES[astronomicalTelemetryBody.name] ?? astronomicalTelemetryBody.name.toUpperCase()}</strong>
                <small>{astronomicalTelemetryBody.classification} · {astronomicalTelemetryBody.phaseName}</small>
              </div>
              <div className="astronomical-telemetry-grid">
                <div><span>Distance</span><strong>{formatAstronomicalDistance(astronomicalTelemetryBody.distanceKm)}</strong></div>
                <div><span>Distance (AU)</span><strong>{astronomicalTelemetryBody.distanceAu.toFixed(3)} AU</strong></div>
                <div><span>Light Time</span><strong>{astronomicalTelemetryBody.lightMinutes < 1 ? `${(astronomicalTelemetryBody.lightMinutes * 60).toFixed(2)} sec` : `${astronomicalTelemetryBody.lightMinutes.toFixed(2)} min`}</strong></div>
                <div><span>Angular Size</span><strong>{astronomicalTelemetryBody.angularDiameterArcsec >= 3600 ? `${astronomicalTelemetryBody.angularDiameterDeg.toFixed(4)}°` : `${astronomicalTelemetryBody.angularDiameterArcsec.toFixed(2)} arcsec`}</strong></div>
                <div><span>Magnitude</span><strong>{astronomicalTelemetryBody.magnitude === null ? '—' : astronomicalTelemetryBody.magnitude.toFixed(2)}</strong></div>
                <div><span>Altitude / Azimuth</span><strong>Alt: {astronomicalTelemetryBody.altitudeDeg.toFixed(1)}° / Az: {astronomicalTelemetryBody.azimuthDeg.toFixed(1)}°</strong></div>
                <div><span>Disc Illumination</span><strong>{astronomicalTelemetryBody.illuminationPercent.toFixed(1)}%</strong></div>
                <div><span>Solar Elongation</span><strong>{astronomicalTelemetryBody.elongationDeg.toFixed(1)}°</strong></div>
                <div><span>Physical Radius</span><strong>{astronomicalTelemetryBody.radiusKm.toLocaleString()} km</strong></div>
              </div>
              <footer className="astronomical-telemetry-footnote">APPARENT TOPOCENTRIC POSITION · JPL DE441</footer>
            </>
          ) : (
            <div className="astronomical-telemetry-empty">
              <span className="astronomical-telemetry-orbit-icon">◎</span>
              <strong>SELECT A CELESTIAL BODY</strong>
              <p>{astronomicalTelemetryStatus}</p>
              <small>Sun · Moon · Mercury · Venus · Mars · Jupiter · Saturn · Uranus · Neptune</small>
            </div>
          )}
        </aside>
      )}

      {overlaysPanelOpen && (
        <aside className="astronomical-telemetry-panel solar-shadow-panel" role="dialog" aria-label="Overlays and telemetry">
          <header className="astronomical-telemetry-header">
            <div>
              <span className="astronomical-telemetry-kicker">GLOBAL ECLIPSE GEOMETRY · JPL DE441</span>
              <h2>OVERLAYS &amp; VISUALS</h2>
            </div>
            <button type="button" className="astronomical-telemetry-close" onClick={() => setOverlaysPanelOpen(false)} aria-label="Close overlays">×</button>
          </header>
          <div className="astronomical-telemetry-rule" />
          <div className="solar-shadow-section-title">HUD &amp; DRONE VISIBILITY</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Show HUD (Telemetry)</strong><small>Toggle the live navigation, geographic and astronomical telemetry panel.</small></span>
            <input type="checkbox" checked={simulatorSettings.showHudTelemetry} onChange={(event) => {
              const next = { ...simulatorSettingsRef.current, showHudTelemetry: event.target.checked };
              simulatorSettingsRef.current = next;
              setSimulatorSettings(next);
              setSettingsDraft(next);
              try { window.localStorage.setItem(SIMULATOR_SETTINGS_STORAGE_KEY, JSON.stringify(next)); }
              catch (storageError) { console.warn('[HUD] Could not persist HUD visibility:', storageError); }
            }} />
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Drone Model Visibility</strong><small>Show or hide the 3D drone and its navigation marker without changing flight or camera motion.</small></span>
            <input type="checkbox" checked={simulatorSettings.showDrone} onChange={(event) => {
              const enabled = event.target.checked;
              const next = { ...simulatorSettingsRef.current, showDrone: enabled };
              simulatorSettingsRef.current = next;
              setSimulatorSettings(next);
              setSettingsDraft(next);
              try { window.localStorage.setItem(SIMULATOR_SETTINGS_STORAGE_KEY, JSON.stringify(next)); }
              catch (storageError) { console.warn('[Drone] Could not persist model visibility:', storageError); }
              if (droneEntityRef.current) droneEntityRef.current.show = enabled;
              const rig = droneModelRigRef.current;
              if (rig && !rig.model.isDestroyed()) rig.model.show = enabled && !videoExportHideDroneRef.current;
              const currentViewer = viewerRef.current;
              if (currentViewer && !currentViewer.isDestroyed()) currentViewer.scene.requestRender();
            }} />
          </label>
          <div className="solar-shadow-section-title">SKY COORDINATE GRIDS · 50 KM CAMERA SHELL</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Sky Grid (Azimuthal)</strong>
              <small>Local horizon · azimuth and altitude · N / NE / E / SE / S / SW / W / NW.</small>
            </span>
            <input
              type="checkbox"
              checked={showAzimuthalSkyGrid}
              onChange={(event) => {
                const enabled = event.target.checked;
                showAzimuthalSkyGridRef.current = enabled;
                setShowAzimuthalSkyGrid(enabled);
                skyGridOverlayRef.current?.setAzimuthalVisible(enabled);
              }}
            />
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Sky Grid (Equatorial Z)</strong>
              <small>Right ascension and declination · 2-hour RA lines · 15° declination circles.</small>
            </span>
            <input
              type="checkbox"
              checked={showEquatorialSkyGrid}
              onChange={(event) => {
                const enabled = event.target.checked;
                showEquatorialSkyGridRef.current = enabled;
                setShowEquatorialSkyGrid(enabled);
                skyGridOverlayRef.current?.setEquatorialVisible(enabled);
              }}
            />
          </label>
          <div className="solar-shadow-note">
            Both grids are drawn on a 50 km spherical shell centred on the live camera. The Earth occludes the far side;
            the azimuthal grid follows local ENU north and horizon, while Equatorial Z follows simulated UTC and local apparent sidereal time.
          </div>
          <div className="solar-shadow-section-title">USER STAR CATALOGUE · EARTH-CENTRED CELESTIAL SPHERE</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Show Stars</strong><small>5,069 stars from the uploaded Stele.csv catalogue; colours follow B−V.</small></span>
            <input type="checkbox" checked={showCatalogStars} onChange={(event) => {
              const enabled = event.target.checked;
              showCatalogStarsRef.current = enabled;
              setShowCatalogStars(enabled);
              starFieldOverlayRef.current?.setStarsVisible(enabled);
            }}/>
          </label>
                    <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Stellar Twinkle</strong><small>Subtle independent scintillation and soft halos for bright stars.</small></span>
            <input type="checkbox" checked={showStarTwinkle} onChange={(event) => {
              const enabled = event.target.checked;
              showStarTwinkleRef.current = enabled;
              setShowStarTwinkle(enabled);
              starFieldOverlayRef.current?.setTwinkleEnabled(enabled);
            }} />
          </label>
<div className="star-glow-control">
  <div className="star-glow-control-heading"><strong>Star Glow Multiplier</strong><output>{starGlowMultiplier.toLocaleString()}</output></div>
  <input
    className="star-glow-range"
    type="range"
    min={0}
    max={1000}
    step={1}
    value={Math.round((Math.log(Math.max(1, starGlowMultiplier)) / Math.log(500_000)) * 1000)}
    aria-label="Star Glow Multiplier, 1 to 500,000, logarithmic scale"
    onChange={(event) => {
      const normalized = Number(event.target.value) / 1000;
      const value = Math.max(1, Math.round(Math.pow(500_000, normalized)));
      starGlowMultiplierRef.current = value;
      setStarGlowMultiplier(value);
      starFieldOverlayRef.current?.setStarGlowMultiplier(value);
    }}
  />
  <small>Logarithmic range 1–500,000 · 2.512<sup>−Mag</sup> photometric brightness · emissive tone mapping</small>
</div>
<label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Show Star Names</strong><small>Names from your catalogue, with overlap filtering to keep the sky readable.</small></span>
            <input type="checkbox" checked={showStarNames} onChange={(event) => {
              const enabled = event.target.checked;
              showStarNamesRef.current = enabled;
              setShowStarNames(enabled);
              starFieldOverlayRef.current?.setStarNamesVisible(enabled);
            }}/>
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Show Catalogue IDs</strong><small>Optional numeric IDs for all 4,689 unnamed catalogue entries, filtered to avoid label collisions.</small></span>
            <input type="checkbox" checked={showStarCatalogueIds} onChange={(event) => {
              const enabled = event.target.checked;
              showStarCatalogueIdsRef.current = enabled;
              setShowStarCatalogueIds(enabled);
              starFieldOverlayRef.current?.setCatalogueIdsVisible(enabled);
            }}/>
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Constellation Lines</strong><small>All 672 segments from Constelatii.csv, connected to the supplied star positions.</small></span>
            <input type="checkbox" checked={showConstellationLines} onChange={(event) => {
              const enabled = event.target.checked;
              showConstellationLinesRef.current = enabled;
              setShowConstellationLines(enabled);
              starFieldOverlayRef.current?.setConstellationLinesVisible(enabled);
            }}/>
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Show Constellation Names</strong><small>Names of the 88 connected line groups; composite groups keep both traditional names.</small></span>
            <input type="checkbox" checked={showConstellationNames} onChange={(event) => {
              const enabled = event.target.checked;
              showConstellationNamesRef.current = enabled;
              setShowConstellationNames(enabled);
              starFieldOverlayRef.current?.setConstellationNamesVisible(enabled);
            }}/>
          </label>
          <div className="solar-shadow-section-title">CONSTELLATION ILLUSTRATIONS · ALL 88 IAU CONSTELLATIONS</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Constellation Art (88)</strong>
              <small>Stellarium Western illustrations plus three supplemental vector drawings; Earth-centred celestial sphere.</small>
              <small>{constellationArtStatus}</small>
            </span>
            <input type="checkbox" checked={showConstellationArt} onChange={(event) => {
              const enabled = event.target.checked;
              showConstellationArtRef.current = enabled;
              setShowConstellationArt(enabled);
              constellationArtOverlayRef.current?.setVisible(enabled);
              const activeViewer = viewerRef.current;
              if (activeViewer && !activeViewer.isDestroyed()) {
                activeViewer.scene.globe.depthTestAgainstTerrain = enabled || (starFieldOverlayRef.current?.isVisible() ?? false);
              }
            }} />
          </label>
          <div className="star-glow-control">
            <div className="star-glow-control-heading"><strong>Constellation Art Opacity</strong><output>{Math.round(constellationArtOpacity * 100)}%</output></div>
            <input className="star-glow-range" type="range" min="0.1" max="1" step="0.05" value={constellationArtOpacity} onChange={(event) => {
              const value = Number(event.target.value);
              constellationArtOpacityRef.current = value;
              setConstellationArtOpacity(value);
              constellationArtOverlayRef.current?.setOpacity(value);
            }} />
          </div>
          <div className="star-glow-control">
            <div className="star-glow-control-heading"><strong>Constellation Art Scale</strong><output>{constellationArtScale.toFixed(2)}×</output></div>
            <input className="star-glow-range" type="range" min="0.5" max="2" step="0.05" value={constellationArtScale} onChange={(event) => {
              const value = Number(event.target.value);
              constellationArtScaleRef.current = value;
              setConstellationArtScale(value);
              constellationArtOverlayRef.current?.setScale(value);
            }} />
          </div>
          <div className="solar-shadow-note">
            Art is placed by your Unreal RA/Dec constellation centres on the same 100-million-km Earth-centred celestial sphere as the stars.
            Black backgrounds are converted to alpha, and globe/terrain depth testing hides artwork behind the Earth.
          </div>
          <div className="star-field-import-actions">
            <button type="button" onClick={() => starsCsvInputRef.current?.click()}>IMPORT STARS CSV</button>
            <button type="button" onClick={() => constellationsCsvInputRef.current?.click()}>IMPORT CONSTELLATION CSV</button>
            <button type="button" className="star-field-clear-button" onClick={clearImportedStarData}>CLEAR IMPORTS</button>
            <input ref={starsCsvInputRef} className="star-field-file-input" type="file" accept=".csv,text/csv" onChange={handleStarCatalogCsvImport}/>
            <input ref={constellationsCsvInputRef} className="star-field-file-input" type="file" accept=".csv,text/csv" onChange={handleConstellationCsvImport}/>
          </div>
          <div className="star-field-status" role="status">{starCatalogMessage}</div>
          <div className="solar-shadow-note">
            The catalogue is placed on a 100 million km Earth-centred celestial sphere. Star positions use J2000 RA/Dec precessed to the simulated date and local apparent sidereal time. Ground observers retain twilight fading; orbital cameras keep stars visible. Globe and World Terrain depth testing hide stars and constellation lines behind the Earth and terrain.
          </div>

          <div className="solar-shadow-section-title">EARTH SHADOW VOLUMES · LUNAR ECLIPSES</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Earth Umbra Cone (3D)</strong>
              <small>Earth's dark central shadow, extending away from the Sun; visible only in Top View.</small>
            </span>
            <input
              type="checkbox"
              checked={showEarthUmbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showEarthUmbraConeRef.current = enabled;
                setShowEarthUmbraCone(enabled);
                solarEclipseShadowRef.current?.setEarthShadowConeVisibility(enabled, showEarthPenumbraConeRef.current);
              }}
            />
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Earth Penumbra Cone (3D)</strong>
              <small>Earth's wider outer shadow, expanding away from the Sun; visible only in Top View.</small>
            </span>
            <input
              type="checkbox"
              checked={showEarthPenumbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showEarthPenumbraConeRef.current = enabled;
                setShowEarthPenumbraCone(enabled);
                solarEclipseShadowRef.current?.setEarthShadowConeVisibility(showEarthUmbraConeRef.current, enabled);
              }}
            />
          </label>
          <div className="solar-shadow-note">
            These are the Earth's own umbra and penumbra, calculated from the live DE441 Earth-to-Sun vector. They are separate from the Moon's solar-eclipse cones and are rendered only in Top View.
          </div>

          <div className="solar-shadow-section-title">SOLAR ECLIPSE SHADOW VOLUMES</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Full Umbra Cone (3D)</strong>
              <small>Converging central shadow cone, terminating at its physical apex.</small>
            </span>
            <input
              type="checkbox"
              checked={showUmbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showUmbraConeRef.current = enabled;
                setShowUmbraCone(enabled);
                solarEclipseShadowRef.current?.setVisibility(enabled, showPenumbraConeRef.current, showAntumbraConeRef.current);
              }}
            />
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Antumbra Cone (3D)</strong>
              <small>Diverging continuation beyond the umbral apex; visible for annular/hybrid geometry.</small>
            </span>
            <input
              type="checkbox"
              checked={showAntumbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showAntumbraConeRef.current = enabled;
                setShowAntumbraCone(enabled);
                solarEclipseShadowRef.current?.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current, enabled);
              }}
            />
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Full Penumbra Cone (3D)</strong>
              <small>Outer divergent cone from the physical Sun–Moon geometry</small>
            </span>
            <input
              type="checkbox"
              checked={showPenumbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showPenumbraConeRef.current = enabled;
                setShowPenumbraCone(enabled);
                solarEclipseShadowRef.current?.setVisibility(showUmbraConeRef.current, enabled, showAntumbraConeRef.current);
              }}
            />
          </label>
          <div className="solar-shadow-section-title">GROUND PROJECTIONS · INDEPENDENT TERRAIN LAYERS</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Umbra on Ground (2D)</strong>
              <small>Total central shadow footprint, draped over World Terrain.</small>
            </span>
            <input type="checkbox" checked={showUmbraGroundProjection} onChange={(event) => {
              const enabled = event.target.checked;
              showUmbraGroundProjectionRef.current = enabled;
              setShowUmbraGroundProjection(enabled);
              solarEclipseShadowRef.current?.setGroundProjectionVisibility(enabled, showPenumbraGroundProjectionRef.current, showAntumbraGroundProjectionRef.current);
            }}/>
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Antumbra on Ground (2D)</strong>
              <small>Annular central footprint, using its own colour and opacity.</small>
            </span>
            <input type="checkbox" checked={showAntumbraGroundProjection} onChange={(event) => {
              const enabled = event.target.checked;
              showAntumbraGroundProjectionRef.current = enabled;
              setShowAntumbraGroundProjection(enabled);
              solarEclipseShadowRef.current?.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, showPenumbraGroundProjectionRef.current, enabled);
            }}/>
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Penumbra on Ground (2D)</strong>
              <small>Outer partial-eclipse footprint, draped over World Terrain; independent of the 3D penumbra cone.</small>
            </span>
            <input type="checkbox" checked={showPenumbraGroundProjection} onChange={(event) => {
              const enabled = event.target.checked;
              showPenumbraGroundProjectionRef.current = enabled;
              setShowPenumbraGroundProjection(enabled);
              solarEclipseShadowRef.current?.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, enabled, showAntumbraGroundProjectionRef.current);
            }}/>
          </label>
          <div className="solar-shadow-note">
            Umbra, antumbra and penumbra have separate visibility and appearance controls. The 2D shader classifies the local visible surface from the apparent Sun/Moon discs, while the 3D cones use the physical DE441 ECEF geometry.
          </div>
        </aside>
      )}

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
              <p className="optics-hint">Sun, Moon and planets are positioned from the DE441 apparent ephemeris. Spheres use their physical radii and observer-relative distances.</p>
              {opticsBodyInfo && opticsBodyInfo.name === opticsTarget && (
                <p className="optics-hint">
                  {opticsBodyInfo.above_horizon ? 'ABOVE HORIZON' : 'BELOW HORIZON'} · DISTANCE {opticsBodyInfo.distance_km >= 1e9
                    ? `${(opticsBodyInfo.distance_km / 1e9).toFixed(3)} billion km`
                    : opticsBodyInfo.distance_km >= 1e6
                      ? `${(opticsBodyInfo.distance_km / 1e6).toFixed(3)} million km`
                      : `${Math.round(opticsBodyInfo.distance_km).toLocaleString()} km`}
                  {opticsBodyInfo.position_reference === 'planetary_system_barycenter' ? ' · DE441 SYSTEM BARYCENTRE' : ' · BODY CENTRE'}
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
          <footer className="optics-footer"><span>SKYFIELD · DE441 · TRUE DISTANCE / RADIUS</span><button type="button" onClick={closeOptics}>CLOSE</button></footer>
        </aside>
      )}

      {/* SIMULATION_PLAYBACK_DOCK_V57: persistent Stellarium-style transport and speed controls. */}
      <section className="simulation-playback-dock" aria-label="Simulation time playback">
        <div className="simulation-playback-clock" title="Current simulation UTC time">{simulationTime}</div>
        <div className="simulation-playback-transport" aria-label="Playback direction">
          <button type="button" className={timeDirection === 'reverse' ? 'active' : ''} onClick={() => setClockSpeed('reverse')} title="Run backwards" aria-label="Run simulation backwards">◀◀</button>
          <button type="button" className="simulation-playback-toggle" onClick={() => setClockSpeed(timeDirection === 'pause' ? 'forward' : 'pause')} title={timeDirection === 'pause' ? 'Play' : 'Pause'} aria-label={timeDirection === 'pause' ? 'Play simulation' : 'Pause simulation'}>{timeDirection === 'pause' ? '▶' : 'Ⅱ'}</button>
          <button type="button" className={timeDirection === 'forward' ? 'active' : ''} onClick={() => setClockSpeed('forward')} title="Run forwards" aria-label="Run simulation forwards">▶▶</button>
        </div>
        <div className="simulation-playback-rate" title="Simulated seconds per real second">
          <label htmlFor="simulation-playback-rate-input">RATE</label>
          <input id="simulation-playback-rate-input" type="number" min="0.01" max={MAX_TIME_MULTIPLIER} step="any" value={timeSpeedInput} onChange={(event) => setTimeSpeedInput(event.target.value)} />
          <span>sim s / real s</span>
          <button type="button" onClick={() => {
            const requested = Number(timeSpeedInput);
            if (!Number.isFinite(requested) || requested <= 0) { setTimeError('Enter a playback rate greater than zero.'); return; }
            const magnitude = Math.min(MAX_TIME_MULTIPLIER, Math.max(0.01, requested));
            setTimeSpeedInput(String(magnitude));
            setTimeError('');
            const viewer = viewerRef.current;
            if (!viewer || viewer.isDestroyed()) return;
            if (timeDirection === 'pause') {
              viewer.clock.multiplier = magnitude;
              viewer.clock.shouldAnimate = false;
              clockPlayingRef.current = false;
              setPlaying(false);
            } else {
              setClockSpeed(timeDirection, magnitude);
            }
          }}>APPLY</button>
        </div>
        <div className="simulation-playback-presets" aria-label="Playback speed presets">
          {[{ value: 1, label: '1×' }, { value: 60, label: '60×' }, { value: 300, label: '300×' }, { value: 3600, label: '1h/s' }, { value: 86400, label: '1d/s' }].map((preset) => (
            <button type="button" key={preset.value} className={Number(timeSpeedInput) === preset.value ? 'active' : ''} onClick={() => {
              setTimeSpeedInput(String(preset.value));
              const viewer = viewerRef.current;
              if (!viewer || viewer.isDestroyed()) return;
              if (timeDirection === 'pause') {
                viewer.clock.multiplier = preset.value;
                viewer.clock.shouldAnimate = false;
                clockPlayingRef.current = false;
                setPlaying(false);
              } else {
                setClockSpeed(timeDirection, preset.value);
              }
            }}>{preset.label}</button>
          ))}
        </div>
        <button type="button" className="simulation-playback-calendar" onClick={openTimeControl} title="Open full calendar and UTC / solar time control">TIME</button>
      </section>

      {/* ECLIPSE_CONTACT_TIMELINE_V57: click any verified contact to seek the Cesium clock. */}
      {eclipseTimeline && eclipseTimeline.markers.length > 1 && (
        <section className={`eclipse-contact-timeline eclipse-contact-timeline-${eclipseTimeline.kind}`} aria-label="Eclipse contact timeline">
          <div className="eclipse-contact-timeline-heading">
            <span>{eclipseTimeline.title}</span>
            <small>SELECT A CONTACT TO JUMP TO ITS UTC TIME</small>
            <button type="button" onClick={() => setEclipseTimeline(null)} aria-label="Close eclipse timeline">×</button>
          </div>
          <div className="eclipse-contact-timeline-track">
            {eclipseTimeline.markers.map((marker) => (
              <button
                type="button"
                className={`eclipse-contact-marker${marker.key === 'MAX' ? ' is-maximum' : ''}`}
                key={`${marker.key}-${marker.julianDayUt}`}
                aria-label={`Jump simulation to ${marker.key}, ${marker.label}, at ${marker.utcLabel} UTC`}
                onClick={() => {
                const viewer = viewerRef.current;
                if (!viewer || viewer.isDestroyed()) return;
                viewer.clock.currentTime = cesiumJulianDateFromUt(marker.julianDayUt);
                viewer.clock.multiplier = 0;
                viewer.clock.shouldAnimate = false;
                clockPlayingRef.current = false;
                setPlaying(false);
                setTimeDirection('pause');
                const parts = julianDayToCalendarParts(marker.julianDayUt);
                setSimulationTime(marker.utcLabel);
                setHour(String(parts.hour));
                setMinute(String(parts.minute));
                if (parts.year >= 1 && parts.year <= 9999) {
                  setDate(formatCalendarDate(parts));
                  setDayInput(String(parts.day).padStart(2, '0'));
                  setMonthInput(String(parts.month).padStart(2, '0'));
                  setYearInput(String(parts.year));
                  setCalendarMonth(parts.month - 1);
                  setCalendarYear(parts.year);
                } else {
                  setDate('');
                }
                viewer.scene.requestRender();
              }} title={`Jump to ${marker.label} · ${marker.utcLabel}`}>
                <span className="eclipse-contact-marker-key">{marker.key}</span>
                <span className="eclipse-contact-marker-label">{marker.label}</span>
                <strong>{marker.utcLabel}</strong>
              </button>
            ))}
          </div>
        </section>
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
                <label><span>TIME MULTIPLIER · MAX 1,000,000×</span><input type="number" min="0.01" max="1000000" step="any" value={timeSpeedInput} inputMode="decimal" onChange={(e) => setTimeSpeedInput(e.target.value)} onBlur={() => {
                  const v = Number(timeSpeedInput);
                  if (!Number.isFinite(v) || v <= 0) setTimeSpeedInput('1');
                  else setTimeSpeedInput(String(Math.min(MAX_TIME_MULTIPLIER, v)));
                }}/></label>
                <button type="button" onClick={() => changeSpeedFactor(2)}>× 2</button>
              </div>
              <div className="time-control-playback">
                <button type="button" className={timeDirection === 'reverse' ? 'active reverse' : ''} onClick={() => setClockSpeed('reverse')}>‹‹ REV</button>
                <button type="button" className={timeDirection === 'pause' ? 'active pause' : ''} onClick={() => setClockSpeed('pause')}>Ⅱ PAUSE</button>
                <button type="button" className={timeDirection === 'forward' ? 'active forward' : ''} onClick={() => setClockSpeed('forward')}>PLAY ››</button>
              </div>
              <p className="time-control-note">Default: 300×. Maximum: 1,000,000× (about 11.6 simulated days per real second; two weeks per second is about 1,209,600×).</p>
              <div className="time-control-current"><span>CURRENT SIMULATION TIME</span><strong>{simulationTime}</strong></div>
            </section>
            {timeError && <div className="time-control-error" role="alert">{timeError}</div>}
          </div>
          <footer className="time-control-footer"><span>CESIUM CLOCK · UTC EPOCH · MEAN SOLAR OFFSET</span><button type="button" onClick={() => setTimeControlOpen(false)}>CLOSE</button></footer>
        </aside>
      )}



      {videoExportOpen && (
        <aside className="video-export-panel" role="dialog" aria-label="Video and timelapse export">
          <header className="video-export-header">
            <div>
              <span className="video-export-kicker">CAPTURE · RENDER · DOWNLOAD</span>
              <h2>VIDEO / TIMELAPSE EXPORT</h2>
              <p>Capture the Cesium scene and save it locally.</p>
            </div>
            <button type="button" className="video-export-close" onClick={closeVideoExport} disabled={videoExportRecording || videoExportBusy} aria-label="Close video export">×</button>
          </header>
          <div className="video-export-content">
            <div className="video-export-mode-switch" role="group" aria-label="Recording mode">
              <button type="button" className={videoExportMode === 'timelapse' ? 'active' : ''} onClick={() => setVideoExportMode('timelapse')} disabled={videoExportRecording || videoExportBusy}>TIMELAPSE · UTC RANGE</button>
              <button type="button" className={videoExportMode === 'live' ? 'active' : ''} onClick={() => setVideoExportMode('live')} disabled={videoExportRecording || videoExportBusy}>LIVE RECORDING</button>
            </div>

            <section className="video-export-card">
              <div className="video-export-section-title"><span>1</span> RECORDING START TIME (UTC)</div>
              <div className="video-export-current-row"><span>Start date and time in UTC</span><button type="button" onClick={() => { const fields = videoExportUtcFields(cesiumJulianDateToDate(viewerRef.current!.clock.currentTime)); setVideoExportStartDate(fields.date); setVideoExportStartTime(fields.time); }} disabled={!globeReady || videoExportRecording || videoExportBusy}>SET CURRENT TIME (LIVE)</button></div>
              <div className="video-export-date-row">
                <label>DATE<input type="text" inputMode="text" placeholder="YYYY-MM-DD or ±YYYYYY-MM-DD" value={videoExportStartDate} onChange={(event) => setVideoExportStartDate(event.target.value)} disabled={videoExportMode === 'live' || videoExportRecording || videoExportBusy}/></label>
                <label>UTC TIME<input type="time" step="1" value={videoExportStartTime} onChange={(event) => setVideoExportStartTime(event.target.value)} disabled={videoExportMode === 'live' || videoExportRecording || videoExportBusy}/></label>
              </div>
              <p className="video-export-hint">Gregorian UTC date. Extended years are accepted as -013000 or +017000 for the simulator's astronomical range.</p>
            </section>

            <section className="video-export-card">
              <div className="video-export-section-title"><span>2</span> RECORDING STOP TIME (UTC)</div>
              <div className="video-export-current-row"><span>Stop date and time in UTC</span><button type="button" onClick={() => { const fields = videoExportUtcFields(cesiumJulianDateToDate(viewerRef.current!.clock.currentTime)); setVideoExportStopDate(fields.date); setVideoExportStopTime(fields.time); }} disabled={!globeReady || videoExportRecording || videoExportBusy || videoExportMode === 'live'}>SET CURRENT TIME (LIVE)</button></div>
              <div className="video-export-date-row">
                <label>DATE<input type="text" inputMode="text" placeholder="YYYY-MM-DD or ±YYYYYY-MM-DD" value={videoExportStopDate} onChange={(event) => setVideoExportStopDate(event.target.value)} disabled={videoExportMode === 'live' || videoExportRecording || videoExportBusy}/></label>
                <label>UTC TIME<input type="time" step="1" value={videoExportStopTime} onChange={(event) => setVideoExportStopTime(event.target.value)} disabled={videoExportMode === 'live' || videoExportRecording || videoExportBusy}/></label>
              </div>
              {videoExportMode === 'live'
                ? <p className="video-export-hint">Live mode records the current scene until you press STOP. The simulation clock keeps its existing speed.</p>
                : <div className="video-export-speed-row"><label>SIMULATION TIME MULTIPLIER (×)<input type="number" min="0.01" max="3000" step="0.01" value={videoExportSpeed} onChange={(event) => setVideoExportSpeed(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label><p>Example: 60× means one real second advances the astronomical clock by 60 simulated seconds.</p></div>}
            </section>

            <section className="video-export-card">
              <div className="video-export-section-title"><span>3</span> OBSERVER COORDINATES (GPS)</div>
              <div className="video-export-current-row"><span>Camera / drone observer position</span><button type="button" onClick={() => { const observer = droneStateRef.current; if (observer) { setVideoExportLatitude(observer.latitude.toFixed(5)); setVideoExportLongitude(observer.longitude.toFixed(5)); setVideoExportAltitude(observer.altitude.toFixed(1)); } }} disabled={!globeReady || videoExportRecording || videoExportBusy}>GET EXACT DRONE LOCATION</button></div>
              <div className="video-export-coordinate-grid">
                <label>LATITUDE<input inputMode="decimal" value={videoExportLatitude} onChange={(event) => setVideoExportLatitude(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label>
                <label>LONGITUDE<input inputMode="decimal" value={videoExportLongitude} onChange={(event) => setVideoExportLongitude(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label>
                <label>ALTITUDE · WGS84 (m)<input inputMode="decimal" value={videoExportAltitude} onChange={(event) => setVideoExportAltitude(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label>
              </div>
              <p className="video-export-hint">Changing these values moves the observer before capture. Altitude is the drone's absolute WGS84 height.</p>
            </section>

            <section className="video-export-card">
              <div className="video-export-section-title"><span>4</span> CAMERA & RENDER SETTINGS</div>
              <div className="video-export-camera-row">
                <label>CAMERA TARGET<select value={videoExportTarget} onChange={(event) => setVideoExportTarget(event.target.value)} disabled={videoExportRecording || videoExportBusy}>
                  <option>Free (None)</option><option>Sun</option><option>Moon</option><option>Mercury</option><option>Venus</option><option>Mars</option><option>Jupiter</option><option>Saturn</option><option>Uranus</option><option>Neptune</option>
                </select></label>
                <label>FOV · DEGREES<input type="number" min="0.00001" max="135" step="0.00001" value={videoExportFov} onChange={(event) => setVideoExportFov(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label>
              </div>
              <div className="video-export-camera-row three">
                <label>OUTPUT RESOLUTION<select value={videoExportResolution} onChange={(event) => setVideoExportResolution(event.target.value as '1920x1080' | '3840x2160')} disabled={videoExportRecording || videoExportBusy}><option value="1920x1080">1920 × 1080 (FHD)</option><option value="3840x2160">3840 × 2160 (4K)</option></select></label>
                <label>FRAME RATE<select value={videoExportFps} onChange={(event) => setVideoExportFps(event.target.value as '30' | '60')} disabled={videoExportRecording || videoExportBusy}><option value="30">30 FPS</option><option value="60">60 FPS</option></select></label>
                <label>VIDEO FORMAT<select value={videoExportFormat} onChange={(event) => setVideoExportFormat(event.target.value as VideoExportFormat)} disabled={videoExportRecording || videoExportBusy}><option value="auto">AUTO · WEBM / MP4</option><option value="webm">WEBM</option><option value="mp4" disabled={!supportedVideoMimeType('mp4')}>MP4{supportedVideoMimeType('mp4') ? '' : ' · NOT SUPPORTED'}</option></select></label>
              </div>
              <label className="video-export-checkbox"><input type="checkbox" checked={videoExportHideDrone} onChange={(event) => setVideoExportHideDrone(event.target.checked)} disabled={videoExportRecording || videoExportBusy}/> <span>Hide drone model in recording (Cinematic Mode)</span></label>
              <div className="video-export-filename-row"><label>OUTPUT FILE NAME<input value={videoExportFileName} onChange={(event) => setVideoExportFileName(event.target.value)} disabled={videoExportRecording || videoExportBusy}/></label></div>
              <p className="video-export-hint">The output is 16:9. If the browser window has a different aspect ratio, the scene is letterboxed without distortion. 4K may be upscaled if the display/GPU cannot render at native 4K.</p>
            </section>

            <section className="video-export-card screenshot-card">
              <div className="video-export-section-title"><span>5</span> SCREENSHOT SETTINGS</div>
              <div className="video-export-screenshot-row">
                <label>IMAGE FORMAT<select value={videoExportScreenshotFormat} onChange={(event) => setVideoExportScreenshotFormat(event.target.value as ScreenshotFormat)} disabled={videoExportBusy || videoExportRecording}><option value="png">PNG · LOSSLESS</option><option value="jpeg">JPEG · PHOTO</option><option value="webp">WEBP · COMPACT</option></select></label>
                <span>Same output resolution as selected above.</span>
              </div>
            </section>

            {videoExportRecording && <div className="video-export-progress"><div><span>{videoExportMode === 'timelapse' ? 'TIMELAPSE PROGRESS' : 'LIVE RECORDING'}</span><strong>{videoExportMode === 'timelapse' ? `${Math.round(videoExportProgress)}%` : 'REC'}</strong></div><div className="video-export-progress-track"><i style={{ width: `${videoExportMode === 'timelapse' ? videoExportProgress : 100}%` }}/></div></div>}
            {videoExportError && <div className="video-export-error" role="alert">{videoExportError}</div>}
            <div className="video-export-status" role="status">{videoExportStatus}</div>
          </div>
          <footer className="video-export-footer">
            {videoExportRecording
              ? <button type="button" className="video-export-stop" onClick={stopVideoRecording}>STOP RECORDING</button>
              : <button type="button" className="video-export-start" onClick={() => void startVideoRecording()} disabled={!globeReady || videoExportBusy}>{videoExportBusy ? 'PREPARING…' : videoExportMode === 'timelapse' ? 'START TIMELAPSE VIDEO' : 'START LIVE RECORDING'}</button>}
            <button type="button" className="video-export-screenshot" onClick={() => void takeVideoExportScreenshot()} disabled={!globeReady || videoExportBusy || videoExportRecording}>{videoExportBusy ? 'PLEASE WAIT…' : 'TAKE A SCREENSHOT'}</button>
            <small>Scene capture uses the Cesium canvas only · Browser-supported video codecs · Local download</small>
          </footer>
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
                      <div><span>MAX UTC</span><strong>{result.maximum_utc ? formatUtcClock(result.maximum_utc) : '—'}</strong></div>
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
      {/* SIMULATOR_EXIT_MENU_V1 */}
      {exitDialogOpen && (
        <div className="simulator-exit-backdrop">
          <section className="simulator-exit-card" role="dialog" aria-modal="true" aria-labelledby="simulator-exit-title">
            <div className="simulator-exit-mark" aria-hidden="true">↪</div>
            <div className="simulator-exit-kicker">ECLIPSE SIMULATOR · WEB EDITION</div>
            <h2 id="simulator-exit-title">Do you want to exit?</h2>
            <p>Are you sure you want to close Eclipse Simulator? The simulation will be paused.</p>
            <div className="simulator-exit-actions">
              <button type="button" className="simulator-exit-secondary" onClick={() => setExitDialogOpen(false)}>CANCEL</button>
              <button type="button" className="simulator-exit-primary" onClick={confirmExitApplication}>YES, EXIT</button>
            </div>
          </section>
        </div>
      )}

      {exitScreenOpen && (
        <div className="simulator-exit-backdrop simulator-exit-complete">
          <section className="simulator-exit-card" role="dialog" aria-modal="true" aria-labelledby="simulator-exited-title">
            <div className="simulator-exit-mark" aria-hidden="true">☾</div>
            <div className="simulator-exit-kicker">SESSION PAUSED</div>
            <h2 id="simulator-exited-title">You have exited Eclipse Simulator.</h2>
            <p>The simulation has been stopped. Browsers may block websites from closing tabs they did not open. You can try closing this tab or return to the simulator.</p>
            {exitCloseNotice && <p className="simulator-exit-notice" role="status">{exitCloseNotice}</p>}
            <div className="simulator-exit-actions simulator-exit-actions-stacked">
              <button type="button" className="simulator-exit-primary" onClick={tryCloseBrowserTab}>CLOSE BROWSER TAB</button>
              <button type="button" className="simulator-exit-secondary" onClick={returnToSimulator}>RETURN TO SIMULATOR</button>
            </div>
          </section>
        </div>
      )}

    </main>
  );
}

// WEATHER_GROUND_VIEW_ONLY_V2

// PLANET_TEXTURE_PERSISTENT_MATERIAL_AND_AXIAL_SPIN_V2

// PLANET_TEXTURE_STABLE_URL_MATERIAL_AND_AXIAL_SPIN_V4

// PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDERER_V5

// PLANETARY_GPU_SPHERES_APP_V8
