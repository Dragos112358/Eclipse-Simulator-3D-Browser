import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Cartesian2,
  Cartesian3,
  Cartographic,
  CesiumTerrainProvider,
  Credit,
  ClockRange,
  Color,
  ConstantPositionProperty,
  ConstantProperty,
  Ellipsoid,
  GeoJsonDataSource,
  HeadingPitchRoll,
  Ion,
  IonImageryProvider,
  IonResource,
  JulianDate,
  LabelStyle,
  Matrix4,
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
import { calculateLocal, calculatePath, type EclipseResult } from './api';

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
const DRONE_START_AGL_M = 3;
const DRONE_MIN_CLEARANCE_M = 0.6;
const DRONE_MAX_AGL_M = 12_000;
const DRONE_ACCELERATION_MPS2 = 20;
const DRONE_AIR_DRAG = 0.025;
const DRONE_MAX_SPEED_MPS = 100;
const GROUND_CAMERA_DISTANCE_M = 16;
const GROUND_CAMERA_HEIGHT_M = 7;
const CAMERA_TERRAIN_CLEARANCE_M = 9;
const GROUND_CAMERA_PITCH_DEG = -12;
const OVERHEAD_CAMERA_HEIGHT_M = 850;
// Top-view zoom: close inspection down to a few metres, out to a full-Earth view.
const OVERHEAD_CAMERA_MIN_HEIGHT_M = 2;
const OVERHEAD_CAMERA_MAX_HEIGHT_M = 20_000_000;
const SIMULATION_RATE = 300; // 5 simulated minutes per real second.
const NASA_CLOUD_LAYER_ID = 'VIIRS_SNPP_CorrectedReflectance_TrueColor';

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
const wrapLongitude = (value: number) => ((value + 180) % 360 + 360) % 360 - 180;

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
  const droneStateRef = useRef<DroneState | null>(null);
  const droneKeysRef = useRef<Set<string>>(new Set());
  const cloudSatelliteLayerRef = useRef<ImageryLayer | null>(null);
  const baseImageryLayersRef = useRef<ImageryLayer[]>([]);
  const cloudImageryDateRef = useRef('');
  const setCloudImageryDateRef = useRef<((dateValue: string) => void) | null>(null);
  const cloudsVisibleRef = useRef(false);
  const cameraModeRef = useRef<CameraMode>('ground');
  const groundCameraDistanceRef = useRef(GROUND_CAMERA_DISTANCE_M);
  const overheadCameraHeightRef = useRef(OVERHEAD_CAMERA_HEIGHT_M);
  const droneGroundAltitudeRef = useRef(227);
  const cameraGroundAltitudeRef = useRef(227);
  const droneAglRef = useRef(DRONE_START_AGL_M);
  const dronePointerRef = useRef({ active: false, dx: 0, dy: 0 });
  const requestIdRef = useRef(0);
  const clockPlayingRef = useRef(false);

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
  const [simulationTime, setSimulationTime] = useState('2026-08-12 12:00:00 UTC');
  const [droneTelemetry, setDroneTelemetry] = useState({
    altitude: DRONE_START_AGL_M,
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

  const closeEclipsePanel = useCallback(() => setEclipsePanelOpen(false), []);

  const zoomBy = useCallback((direction: -1 | 1) => {
    if (cameraModeRef.current === 'ground') {
      groundCameraDistanceRef.current = clamp(groundCameraDistanceRef.current * (direction > 0 ? 1.2 : 1 / 1.2), 5, 120);
    } else {
      overheadCameraHeightRef.current = clamp(
        overheadCameraHeightRef.current * (direction > 0 ? 1.3 : 1 / 1.3),
        OVERHEAD_CAMERA_MIN_HEIGHT_M,
        OVERHEAD_CAMERA_MAX_HEIGHT_M,
      );
    }
  }, []);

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
    const next = !viewer.clock.shouldAnimate;
    viewer.clock.multiplier = SIMULATION_RATE;
    viewer.clock.shouldAnimate = next;
    clockPlayingRef.current = next;
    setPlaying(next);
  }, []);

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
    // Track physical keyboard codes as well as a short watchdog timestamp.
    // This prevents a lost browser keyup event from leaving a flight axis stuck.
    const keyLastDownAt = new Map<string, number>();
    const controlByCode: Record<string, string> = {
      KeyW: 'w', KeyA: 'a', KeyS: 's', KeyD: 'd',
      KeyQ: 'q', KeyE: 'e', ShiftLeft: 'shift', ShiftRight: 'shift',
    };
    const clearFlightKeys = () => { keys.clear(); keyLastDownAt.clear(); };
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
        altitude: 227 + DRONE_START_AGL_M,
        heading: CesiumMath.toRadians(20),
        pitch: 0,
        velocityEast: 0,
        velocityNorth: 0,
        velocityUp: 0,
      };
      droneGroundAltitudeRef.current = 227;
      cameraGroundAltitudeRef.current = 227;
      droneAglRef.current = DRONE_START_AGL_M;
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

      const droneEntity = viewer.entities.add({
        id: 'eclipse-simulator-drone',
        position: dronePositionProperty,
        orientation: droneOrientationProperty,
        billboard: {
          image: DRONE_ICON,
          width: 68,
          height: 68,
          alignedAxis: droneAlignedAxisProperty,
          rotation: droneBillboardRotationProperty,
          // This is a navigation marker, not a physical mesh. Keep it visible
          // while terrain tiles swap LOD beneath it.
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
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

      // Terrain samples are fetched from the terrain provider only; the NASA cloud layer is imagery.

      onKeyDown = (event) => {
        if (isTypingTarget(event.target)) return;
        const key = controlByCode[event.code] ?? event.key.toLowerCase();
        if (['w', 'a', 's', 'd', 'q', 'e', 'shift'].includes(key)) {
          event.preventDefault();
          keys.add(key);
          // Repeated keydown events refresh this timestamp while a key is held.
          keyLastDownAt.set(key, performance.now());
        }
        if (key === 'escape') setEclipsePanelOpen(false);
      };
      onKeyUp = (event) => {
        const key = controlByCode[event.code] ?? event.key.toLowerCase();
        keys.delete(key);
        keyLastDownAt.delete(key);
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
        if (cameraModeRef.current === 'overhead') return;
        if (event.button !== 0 || (event.target as HTMLElement | null)?.closest('.toolbar, .eclipse-panel, .zoom-controls')) return;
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
        event.preventDefault();
        const multiplier = Math.exp(event.deltaY * 0.0012);
        if (cameraModeRef.current === 'ground') {
          groundCameraDistanceRef.current = clamp(groundCameraDistanceRef.current * multiplier, 5, 120);
        } else {
          overheadCameraHeightRef.current = clamp(
            overheadCameraHeightRef.current * multiplier,
            OVERHEAD_CAMERA_MIN_HEIGHT_M,
            OVERHEAD_CAMERA_MAX_HEIGHT_M,
          );
        }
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
        // If the terrain tile under the cursor is not loaded yet, use the WGS84
        // ellipsoid for the immediate move and refine altitude from the terrain provider.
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
          : droneGroundAltitudeRef.current;

        // Teleport the aircraft itself (not just the form fields), preserve its
        // current AGL clearance, and remove old momentum so it does not drift away.
        const ticket = ++teleportRequestId;
        const retainedAgl = clamp(droneAglRef.current, DRONE_MIN_CLEARANCE_M, DRONE_MAX_AGL_M);
        state.longitude = lon;
        state.latitude = lat;
        state.velocityEast = 0;
        state.velocityNorth = 0;
        state.velocityUp = 0;
        droneGroundAltitudeRef.current = clickedGround;
        cameraGroundAltitudeRef.current = clickedGround;
        droneAglRef.current = retainedAgl;
        state.altitude = clickedGround + retainedAgl;

        setLatitude(lat.toFixed(5));
        setLongitude(lon.toFixed(5));
        setMapNotice(`Drone teleported to ${lat.toFixed(5)}°, ${lon.toFixed(5)}°. Refining terrain height…`);

        const provider = terrainProviderRef.current;
        if (provider) {
          void sampleGroundHeight(provider, lon, lat).then((groundHeight) => {
            const liveState = droneStateRef.current;
            if (ticket !== teleportRequestId || !activeViewer() || !liveState || groundHeight === null) return;
            // Ignore an older response if the drone has since been moved elsewhere.
            if (Math.abs(liveState.longitude - lon) > 0.00005 || Math.abs(liveState.latitude - lat) > 0.00005) return;
            droneGroundAltitudeRef.current = groundHeight;
            cameraGroundAltitudeRef.current = groundHeight;
            liveState.altitude = groundHeight + droneAglRef.current;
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
          // A key can occasionally remain logically pressed if the browser loses
          // the matching keyup (tab switch, focus change, remote desktop). Normal
          // held keys generate repeat events, so expire only stale states.
          for (const [key, lastDownAt] of keyLastDownAt) {
            if (timestamp - lastDownAt > 1500) {
              keys.delete(key);
              keyLastDownAt.delete(key);
            }
          }

          let forward = Number(keys.has('w')) - Number(keys.has('s'));
          let right = Number(keys.has('d')) - Number(keys.has('a'));
          let vertical = Number(keys.has('e')) - Number(keys.has('q'));
          const boost = keys.has('shift') ? 2 : 1;

          // Match the original Unreal pawn: clamp the combined 3D input vector,
          // then apply the same propulsion, quadratic air drag and low-speed braking
          // to east, north and up. Q/E therefore accelerate exactly like WASD.
          const inputMagnitude = Math.hypot(forward, right, vertical);
          if (inputMagnitude > 1) {
            forward /= inputMagnitude;
            right /= inputMagnitude;
            vertical /= inputMagnitude;
          }
          const hasInput = inputMagnitude > 0.001;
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

          const previousAgl = droneAglRef.current;
          const nextAgl = clamp(
            previousAgl + state.velocityUp * dt,
            DRONE_MIN_CLEARANCE_M,
            DRONE_MAX_AGL_M,
          );
          // Stop vertical momentum at the clearance ceiling/floor.
          if ((nextAgl <= DRONE_MIN_CLEARANCE_M && state.velocityUp < 0) ||
              (nextAgl >= DRONE_MAX_AGL_M && state.velocityUp > 0)) {
            state.velocityUp = 0;
          }
          droneAglRef.current = nextAgl;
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
          state.altitude = droneGroundAltitudeRef.current + droneAglRef.current;

          if (dronePointerRef.current.active) {
            state.heading = (state.heading + dronePointerRef.current.dx * 0.0025) % (Math.PI * 2);
            state.pitch = clamp(state.pitch - dronePointerRef.current.dy * 0.0018, -1.15, 1.15);
            dronePointerRef.current.dx = 0;
            dronePointerRef.current.dy = 0;
          }

          // Read terrain height from Cesium's already-rendered terrain mesh.
          // Do not call sampleTerrainMostDetailed continuously while flying: that
          // starts extra terrain requests at every new coordinate and causes
          // unnecessary tile churn. The detailed provider sample remains reserved
          // for spawn/teleport; getHeight is a zero-network query on resident tiles.
          const droneCartographic = Cartographic.fromDegrees(state.longitude, state.latitude);
          const renderedGroundHeight = current.scene.globe.getHeight(droneCartographic);
          if (typeof renderedGroundHeight === 'number' && Number.isFinite(renderedGroundHeight)) {
            droneGroundAltitudeRef.current = renderedGroundHeight;
          }
          state.altitude = droneGroundAltitudeRef.current + droneAglRef.current;

          const dronePosition = Cartesian3.fromDegrees(state.longitude, state.latitude, state.altitude);
          const orientation = Transforms.headingPitchRollQuaternion(dronePosition, new HeadingPitchRoll(state.heading, state.pitch, 0));
          if (droneEntityRef.current) {
            // Reuse ConstantProperty instances instead of allocating four new wrappers
            // on every animation frame (less garbage collection in the browser).
            dronePositionProperty.setValue(dronePosition);
            droneOrientationProperty.setValue(orientation);
            droneAlignedAxisProperty.setValue(
              Ellipsoid.WGS84.geodeticSurfaceNormal(dronePosition, new Cartesian3()),
            );
            droneBillboardRotationProperty.setValue(-state.heading);
          }

          // Re-anchor the camera to a local ENU frame centred on the drone.
          // This is the browser-side equivalent of the CesiumGeoreference anchor
          // used by DronaMea in Unreal: the camera operates with small local metre
          // offsets instead of a new, very large ECEF camera position every frame.
          const enuFrame = Transforms.eastNorthUpToFixedFrame(
            dronePosition,
            Ellipsoid.WGS84,
            new Matrix4(),
          );

          let cameraLocalPosition: Cartesian3;
          let directionLocal: Cartesian3;
          let upLocal: Cartesian3;

          if (cameraModeRef.current === 'ground') {
            const distance = groundCameraDistanceRef.current;
            const latitudeRad = CesiumMath.toRadians(state.latitude);
            const metersPerRadianLon = Ellipsoid.WGS84.maximumRadius * Math.max(0.01, Math.cos(latitudeRad));
            const cameraLat = clamp(
              state.latitude - (Math.cos(state.heading) * distance / Ellipsoid.WGS84.maximumRadius) * CesiumMath.DEGREES_PER_RADIAN,
              -89.9,
              89.9,
            );
            const cameraLon = wrapLongitude(
              state.longitude - (Math.sin(state.heading) * distance / metersPerRadianLon) * CesiumMath.DEGREES_PER_RADIAN,
            );

            // Use only the already-loaded terrain mesh beneath the chase camera.
            // This is a synchronous read: it never starts a second terrain request.
            const cameraCartographic = Cartographic.fromDegrees(cameraLon, cameraLat);
            const renderedCameraGround = current.scene.globe.getHeight(cameraCartographic);
            if (typeof renderedCameraGround === 'number' && Number.isFinite(renderedCameraGround)) {
              cameraGroundAltitudeRef.current = renderedCameraGround;
            }

            const requiredCameraHeight = Math.max(
              GROUND_CAMERA_HEIGHT_M,
              cameraGroundAltitudeRef.current - droneGroundAltitudeRef.current + CAMERA_TERRAIN_CLEARANCE_M,
            );
            cameraLocalPosition = new Cartesian3(
              -Math.sin(state.heading) * distance,
              -Math.cos(state.heading) * distance,
              requiredCameraHeight,
            );

            const cameraPitch = clamp(
              CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG) + state.pitch,
              CesiumMath.toRadians(-75),
              CesiumMath.toRadians(35),
            );
            const cosPitch = Math.cos(cameraPitch);
            const sinPitch = Math.sin(cameraPitch);
            directionLocal = new Cartesian3(
              Math.sin(state.heading) * cosPitch,
              Math.cos(state.heading) * cosPitch,
              sinPitch,
            );
            upLocal = new Cartesian3(
              -Math.sin(state.heading) * sinPitch,
              -Math.cos(state.heading) * sinPitch,
              cosPitch,
            );
          } else {
            // The nadir camera remains anchored to the same local ENU frame.
            cameraLocalPosition = new Cartesian3(0, 0, overheadCameraHeightRef.current);
            directionLocal = new Cartesian3(0, 0, -1);
            upLocal = new Cartesian3(0, 1, 0);
          }

          // Switch the camera transform to the drone-centred ENU anchor, then set
          // its position and orientation in local metres. Avoid setView(ECEF) on
          // every frame: that repeatedly rebuilds a global camera transform.
          current.camera.lookAtTransform(enuFrame);
          Cartesian3.clone(cameraLocalPosition, current.camera.position);
          Cartesian3.clone(directionLocal, current.camera.direction);
          Cartesian3.normalize(current.camera.direction, current.camera.direction);
          Cartesian3.clone(upLocal, current.camera.up);
          Cartesian3.normalize(current.camera.up, current.camera.up);
          Cartesian3.cross(current.camera.direction, current.camera.up, current.camera.right);
          Cartesian3.normalize(current.camera.right, current.camera.right);

          telemetryTimer += dt;
          if (telemetryTimer >= 0.2) {
            telemetryTimer = 0;
            setDroneTelemetry({
              altitude: Math.round(droneAglRef.current * 10) / 10,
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
            // Sample the initial launch point directly from Cesium World Terrain.
            // This excludes clouds/markers and returns a WGS84 ellipsoid height.
            void sampleGroundHeight(provider, initialState.longitude, initialState.latitude).then((groundHeight) => {
              if (!activeViewer() || !droneStateRef.current || groundHeight === null) return;
              droneGroundAltitudeRef.current = groundHeight;
              cameraGroundAltitudeRef.current = groundHeight;
              droneStateRef.current.altitude = groundHeight + droneAglRef.current;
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
      droneStateRef.current = null;
      cloudSatelliteLayerRef.current = null;
      baseImageryLayersRef.current = [];
      setCloudImageryDateRef.current = null;
      cloudImageryDateRef.current = '';
    };
  }, []);

  useEffect(() => {
    setCloudImageryDateRef.current?.(date);
  }, [date]);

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
        state.longitude = lon;
        state.latitude = lat;
        state.velocityEast = 0;
        state.velocityNorth = 0;
        state.velocityUp = 0;
        // The form's elevation_m is the observer elevation sent to the Python
        // engine (mean-sea-level datum). Drone navigation uses Cesium's WGS84
        // ellipsoid terrain height, so do not mix these vertical datums.
        droneAglRef.current = DRONE_START_AGL_M;
        state.altitude = droneGroundAltitudeRef.current + DRONE_START_AGL_M;
        const terrainProvider = terrainProviderRef.current;
        if (terrainProvider) {
          void sampleGroundHeight(terrainProvider, lon, lat).then((groundHeight) => {
            const liveState = droneStateRef.current;
            if (!liveState || groundHeight === null) return;
            if (Math.abs(liveState.longitude - lon) > 0.0005 || Math.abs(liveState.latitude - lat) > 0.0005) return;
            droneGroundAltitudeRef.current = groundHeight;
            cameraGroundAltitudeRef.current = groundHeight;
            liveState.altitude = groundHeight + droneAglRef.current;
          }).catch((sampleError) => console.debug('[Drone] Selected-point terrain sample failed:', sampleError));
        } else {
          // Provisional only until Cesium World Terrain becomes available.
          droneGroundAltitudeRef.current = elevationM;
          state.altitude = elevationM + DRONE_START_AGL_M;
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

  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';
  const headingCardinal = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][Math.round(droneTelemetry.heading / 45) % 8];

  return (
    <main className="simulator-shell">
      <div className="globe-stage" ref={globeHost} />
      <div className="scene-vignette" />

      <div className="brand-lockup">
        <div className="brand-symbol">◉</div>
        <div><strong>ECLIPSE SIMULATOR</strong><span>EARTH FLIGHT · ORIGINAL PYTHON ENGINE</span></div>
      </div>

      <nav className="toolbar" aria-label="Simulator controls">
        <button type="button" className={`tool-button ${cameraMode === 'ground' ? 'selected' : ''}`} onClick={toggleCameraMode} title={cameraMode === 'ground' ? 'Switch to 90° top-down view' : 'Switch to ground-level view'}>
          <span className="tool-icon"><Icon name="view"/></span>
          <span className="tool-caption">{cameraMode === 'ground' ? 'GROUND VIEW' : 'TOP VIEW'}</span>
        </button>
        <button type="button" className={`tool-button ${eclipsePanelOpen ? 'selected' : ''}`} onClick={() => setEclipsePanelOpen((open) => !open)} title="Eclipse data and Python calculation">
          <span className="tool-icon"><Icon name="eclipse"/></span>
          <span className="tool-caption">ECLIPSE DATA</span>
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

      {!eclipsePanelOpen && <aside className="flight-hud">
        <div className="hud-head"><span className="status-dot"/> DRONE LINK <strong>{globeReady ? 'ONLINE' : 'STARTING'}</strong></div>
        <div className="hud-clock"><span>UTC SIMULATION</span><strong>{simulationTime}</strong></div>
        <div className="hud-speed"><strong>{droneTelemetry.speed}</strong><span>KM/H</span></div>
        <div className="hud-divider"/>
        <div className="hud-grid">
          <div><span>GND ALT · AGL</span><strong>{droneTelemetry.altitude.toFixed(1)} m</strong></div>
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

      {eclipsePanelOpen && (
        <aside className="eclipse-panel" aria-label="Eclipse data panel">
          <div className="panel-topline"><div><span className="panel-index">01 / ASTRONOMY</span><h2>ECLIPSE DATA</h2></div><button type="button" className="close-panel" onClick={closeEclipsePanel} aria-label="Close panel"><Icon name="close"/></button></div>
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
