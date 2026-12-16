#!/usr/bin/env python3
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path


def fail(message: str) -> "NoReturn":
    print(f"[ERROR] {message}", file=sys.stderr)
    raise SystemExit(1)


def find_root() -> Path:
    candidates = [Path.cwd(), Path(__file__).resolve().parent, *Path.cwd().parents]
    for base in candidates:
        for root in (base, base / "eclipse-web-starter"):
            if (root / "backend/app/main.py").is_file() and (root / "frontend/src/App.tsx").is_file():
                return root.resolve()
    fail(
        "Nu gasesc radacina eclipse-web-starter. Ruleaza scriptul din folderul "
        "eclipse-web-starter sau frontend, unde exista backend/ si frontend/."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(f"Nu pot identifica exact fragmentul '{label}' (aparitii gasite: {count}). "
             "Nu am modificat niciun fisier. Actualizeaza repository-ul sau cere o versiune noua a patch-ului.")
    return source.replace(old, new, 1)


def replace_optional_once(source: str, old: str, new: str, label: str) -> str:
    """Apply a cosmetic text replacement when the exact old label is present.

    The Optics subtitle is presentation-only; forks may have translated or
    edited it. Its absence must not block the actual DE440 integration.
    """
    count = source.count(old)
    if count == 1:
        return source.replace(old, new, 1)
    if count == 0:
        if new in source:
            print(f"[INFO] Fragmentul optional '{label}' este deja actualizat.")
        else:
            print(f"[INFO] Am pastrat textul existent pentru '{label}'; integrarea DE440 continua.")
        return source
    fail(f"Fragmentul optional '{label}' apare de {count} ori; nu pot face inlocuirea in siguranta.")


def replace_range(source: str, start_marker: str, end_marker: str, replacement: str, label: str) -> str:
    start = source.find(start_marker)
    if start < 0:
        fail(f"Lipseste inceputul sectiunii '{label}'. Nu am modificat niciun fisier.")
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        fail(f"Lipseste sfarsitul sectiunii '{label}'. Nu am modificat niciun fisier.")
    return source[:start] + replacement + source[end:]


ROOT = find_root()
SCRIPT_DIR = Path(__file__).resolve().parent
TEXTURE_SOURCE = SCRIPT_DIR / "planet-textures"

required_textures = [
    "Mercury.jpg", "Venus.jpg", "Mars.jpg", "Jupiter.jpg",
    "Uranus.jpg", "Neptune.jpg", "Saturn_rings.png",
]
missing = [name for name in required_textures if not (TEXTURE_SOURCE / name).is_file()]
if missing:
    fail("Arhiva nu contine texturile necesare: " + ", ".join(missing))

app_path = ROOT / "frontend/src/App.tsx"
api_path = ROOT / "frontend/src/api.ts"
css_path = ROOT / "frontend/src/simulator-menus.css"
main_path = ROOT / "backend/app/main.py"
celestial_path = ROOT / "backend/app/celestial.py"
textures_module_path = ROOT / "frontend/src/celestial-textures.ts"

app = app_path.read_text(encoding="utf-8")
api = api_path.read_text(encoding="utf-8")
css = css_path.read_text(encoding="utf-8")
main = main_path.read_text(encoding="utf-8")

# Prepare every source change in memory and validate all anchors before writing.
celestial_source_path = SCRIPT_DIR / "celestial.py"
if not celestial_source_path.is_file():
    fail("Arhiva nu contine celestial.py. Extrage toate fisierele din ZIP in acelasi folder.")
celestial_source = celestial_source_path.read_text(encoding="utf-8")
if celestial_path.exists() and celestial_path.read_text(encoding="utf-8") != celestial_source:
    fail("backend/app/celestial.py exista deja si are continut diferit. Am pastrat fisierul existent.")
if textures_module_path.exists() and textures_module_path.read_text(encoding="utf-8") != "export const PLANET_TEXTURES: Record<string, string> = {\n  Mercury: '/textures/planets/Mercury.jpg',\n  Venus: '/textures/planets/Venus.jpg',\n  Mars: '/textures/planets/Mars.jpg',\n  Jupiter: '/textures/planets/Jupiter.jpg',\n  Uranus: '/textures/planets/Uranus.jpg',\n  Neptune: '/textures/planets/Neptune.jpg',\n};\n\n// Transparent, user-supplied Saturn ring map. Saturn's globe currently uses a\n// neutral material because the uploaded Saturn2 asset is also a ring image.\nexport const SATURN_RINGS_TEXTURE = '/textures/planets/Saturn_rings.png';\n":
    fail("frontend/src/celestial-textures.ts exista deja si are continut diferit. Am pastrat fisierul existent.")

main = replace_once(
    main,
    "from .engine import EngineNotReady, engine\n",
    "from .engine import EngineNotReady, engine\nfrom .celestial import calculate_celestial_positions\n",
    "backend import",
)
main = replace_once(
    main,
    "def resolve_original_server_path() -> Path:\n",
    '\nclass CelestialPositionsRequest(BaseModel):\n    # JPL DE440 covers 1550 through 2650; reject dates outside its actual span.\n    year: int = Field(ge=1550, le=2650)\n    month: int = Field(ge=1, le=12)\n    day: int = Field(ge=1, le=31)\n    hour: int = Field(default=12, ge=0, le=23)\n    minute: int = Field(default=0, ge=0, le=59)\n    second: float = Field(default=0.0, ge=0, lt=60)\n    latitude: float = Field(ge=-90, le=90)\n    longitude: float = Field(ge=-180, le=180)\n    elevation_m: float = Field(default=0.0, ge=-500, le=100000)\n\n\n' + "def resolve_original_server_path() -> Path:\n",
    "CelestialPositionsRequest model",
)
main = replace_once(
    main,
    "# The historical catalogues and CountryPoints.csv are read server-side;\n",
    '\n@app.post("/api/v1/celestial/positions")\ndef celestial_positions(payload: CelestialPositionsRequest):\n    if not engine.ready:\n        raise HTTPException(\n            status_code=503,\n            detail=getattr(app.state, "startup_error", "Astronomy engine not initialized"),\n        )\n    try:\n        # The eclipse engine already serializes all access to its Skyfield kernel.\n        with engine._lock:\n            module = engine._get_module()\n            return calculate_celestial_positions(\n                module,\n                year=payload.year,\n                month=payload.month,\n                day=payload.day,\n                hour=payload.hour,\n                minute=payload.minute,\n                second=payload.second,\n                latitude=payload.latitude,\n                longitude=payload.longitude,\n                elevation_m=payload.elevation_m,\n                ephemeris_name=engine.ephemeris_name,\n            )\n    except EngineNotReady as exc:\n        raise HTTPException(status_code=503, detail=str(exc)) from exc\n    except Exception as exc:\n        raise HTTPException(status_code=422, detail=f"Celestial position calculation failed: {exc}") from exc\n\n\n' + "# The historical catalogues and CountryPoints.csv are read server-side;\n",
    "DE440 endpoint",
)

api = api.rstrip() + "\n" + "export type CelestialPositionsRequest = {\n  year: number;\n  month: number;\n  day: number;\n  hour: number;\n  minute: number;\n  second: number;\n  latitude: number;\n  longitude: number;\n  elevation_m: number;\n};\n\nexport type CelestialBodyPosition = {\n  name: string;\n  position_reference: 'body_center' | 'planetary_system_barycenter';\n  altitude_deg: number;\n  azimuth_deg: number;\n  distance_km: number;\n  distance_au: number;\n  physical_radius_km: number;\n  angular_diameter_deg: number;\n  angular_diameter_arcsec: number;\n  right_ascension_deg: number;\n  declination_deg: number;\n  direction_enu: [number, number, number];\n  direction_rate_enu_per_s: [number, number, number];\n  direction_acceleration_enu_per_s2: [number, number, number];\n  altitude_rate_deg_per_s: number;\n  altitude_acceleration_deg_per_s2: number;\n  azimuth_rate_deg_per_s: number;\n  distance_rate_km_per_s: number;\n  distance_acceleration_km_per_s2: number;\n  angular_diameter_rate_arcsec_per_s: number;\n  above_horizon: boolean;\n  ring_outer_radius_km?: number;\n  ring_projected_ratio?: number;\n  ring_position_angle_deg?: number;\n  saturn_pole_altitude_deg?: number;\n  saturn_pole_azimuth_deg?: number;\n};\n\nexport type CelestialPositionsResponse = {\n  ephemeris: string;\n  rate_interval_seconds: number;\n  simulation_time: {\n    year: number;\n    month: number;\n    day: number;\n    hour: number;\n    minute: number;\n    second: number;\n  };\n  observer: {\n    latitude: number;\n    longitude: number;\n    elevation_m: number;\n    horizon_dip_deg: number;\n  };\n  bodies: Record<string, CelestialBodyPosition>;\n};\n\nexport const calculateCelestialPositions = (payload: CelestialPositionsRequest) =>\n  postJson<CelestialPositionsResponse>('/api/v1/celestial/positions', payload);".strip() + "\n"

app = replace_once(
    app,
    "  Color,\n  ConstantPositionProperty,\n",
    "  Color,\n  ColorMaterialProperty,\n  ImageMaterialProperty,\n  ConstantPositionProperty,\n",
    "Cesium material imports",
)
app = replace_once(
    app,
    "import { calculateLocal, calculatePath, type EclipseResult } from './api';",
    "import { calculateCelestialPositions, calculateLocal, calculatePath, type CelestialBodyPosition, type EclipseResult } from './api';",
    "API import",
)
app = replace_once(
    app,
    "import './simulator-menus.css';\n",
    "import './simulator-menus.css';\nimport { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';\n",
    "texture URL import",
)
app = replace_once(
    app,
    "  const opticsFovRef = useRef(90);\n",
    "  const opticsFovRef = useRef(90);\n  const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});\n",
    "DE440 positions ref",
)
app = replace_once(
    app,
    "  const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});\n",
    "  const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});\n  const celestialSampleTimeRef = useRef<JulianDate | null>(null);\n  const celestialHorizonDipRef = useRef(0);\n",
    "DE440 interpolation refs",
)
app = replace_once(
    app,
    "  const [opticsError, setOpticsError] = useState('');\n",
    "  const [opticsError, setOpticsError] = useState('');\n  const [opticsBodyInfo, setOpticsBodyInfo] = useState<CelestialBodyPosition | null>(null);\n",
    "DE440 live status state",
)
app = replace_once(
    app,
    "    const safeFov = clamp(value, 0.001, 135);",
    "    const safeFov = clamp(value, 0.00001, 135);",
    "FOV minimum",
)

optics_callbacks = r'''  const setOpticsTargetState = useCallback((target: string) => {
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

'''
app = replace_range(
    app,
    "  const setOpticsTargetState = useCallback((target: string) => {",
    "  const resetOptics = useCallback(() => {",
    optics_callbacks,
    "DE440 target and fit callbacks",
)
app = replace_once(
    app,
    "    opticsTargetRef.current = 'Free (None)';\n    if (pose) {",
    "    opticsTargetRef.current = 'Free (None)';\n    setOpticsTarget('Free (None)');\n    setOpticsBodyInfo(null);\n    if (pose) {",
    "restore optics target React state",
)
app = replace_once(
    app,
    "    setOpticsMessage('Choose a target and adjust optical FOV. Fit controls activate once ephemeris distances are connected.');",
    "    setOpticsMessage('Live topocentric tracking · DE440 ephemerides · true physical radii and distances.');",
    "Optics open message",
)
app = replace_once(
    app,
    "    setMainMenuOpen(false);\n    if (entry.id === 'catalog')",
    "    setMainMenuOpen(false);\n    if (entry.id !== 'optics' && opticsModeRef.current) {\n      setOpticsOpen(false);\n      restoreOpticsCamera();\n    }\n    if (entry.id === 'catalog')",
    "restore optical tracking when switching main menus",
)
app = replace_once(
    app,
    "  }, [openTimeControl, openOptics]);",
    "  }, [openTimeControl, openOptics, restoreOpticsCamera]);",
    "menu callback dependencies",
)
app = replace_optional_once(
    app,
    "                <p>Optical zoom · Field of view · Target selection</p>",
    "                <p>DE440 live tracking · Physical angular diameter · Telescope FOV</p>",
    "Optics subtitle",
)
app = replace_once(
    app,
    '<span>HORIZONTAL FIELD OF VIEW</span>',
    '<span>CAMERA FIELD OF VIEW</span>',
    "frustum label independent of portrait/landscape orientation",
)
app = replace_once(
    app,
    '<input className="optics-fov-slider" aria-label="Optical field of view" type="range" min="0.001" max="135" step="0.001" value={opticsFov}',
    '<input className="optics-fov-slider" aria-label="Optical field of view" type="range" min="0.00001" max="135" step="0.00001" value={opticsFov}',
    "FOV slider range",
)
app = replace_once(
    app,
    '<input id="optics-fov-number" type="number" min="0.001" max="135" step="0.001" value={opticsFov}',
    '<input id="optics-fov-number" type="number" min="0.00001" max="135" step="0.00001" value={opticsFov}',
    "FOV numeric range",
)
app = replace_once(
    app,
    '              <p className="optics-hint">Only the Sun, Moon and the eight planets are selectable.</p>',
    r'''              <p className="optics-hint">Sun, Moon and planets are positioned from the DE440 apparent ephemeris. Spheres use their physical radii and observer-relative distances.</p>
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
              )}''',
    "Optics DE440 status hint",
)
app = replace_once(
    app,
    '<footer className="optics-footer"><span>CESIUM CAMERA · PERSPECTIVE FRUSTUM</span>',
    '<footer className="optics-footer"><span>SKYFIELD · DE440 · TRUE DISTANCE / RADIUS</span>',
    "Optics footer",
)

camera_branch = r'''          const trackedBody = opticsModeRef.current
            ? celestialPositionsRef.current[opticsTargetRef.current]
            : undefined;
          if (trackedBody) {
            // Keep the camera just above the observer and continuously align it
            // with the current DE440 topocentric altitude/azimuth of the selected body.
            cameraOffsetEnu = new Cartesian3(0, 0, 2.5);
            directionEnu = new Cartesian3(
              trackedBody.direction_enu[0] + trackedBody.direction_rate_enu_per_s[0] * celestialDeltaSeconds + 0.5 * trackedBody.direction_acceleration_enu_per_s2[0] * celestialDeltaSeconds * celestialDeltaSeconds,
              trackedBody.direction_enu[1] + trackedBody.direction_rate_enu_per_s[1] * celestialDeltaSeconds + 0.5 * trackedBody.direction_acceleration_enu_per_s2[1] * celestialDeltaSeconds * celestialDeltaSeconds,
              trackedBody.direction_enu[2] + trackedBody.direction_rate_enu_per_s[2] * celestialDeltaSeconds + 0.5 * trackedBody.direction_acceleration_enu_per_s2[2] * celestialDeltaSeconds * celestialDeltaSeconds,
            );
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
              CesiumMath.toRadians(-75),
              CesiumMath.toRadians(35),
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
'''
app = replace_range(
    app,
    "          if (cameraModeRef.current === 'ground') {\n            const distance = groundCameraDistanceRef.current;",
    "          // Convert the moving drone and its local camera axes into the fixed\n",
    camera_branch,
    "live tracked camera orientation",
)
app = replace_once(
    app,
    '          const droneEnuFrame = Transforms.eastNorthUpToFixedFrame(\n            dronePosition,\n            Ellipsoid.WGS84,\n            new Matrix4(),\n          );\n',
    "          const droneEnuFrame = Transforms.eastNorthUpToFixedFrame(\n            dronePosition,\n            Ellipsoid.WGS84,\n            new Matrix4(),\n          );\n          const celestialDeltaSeconds = celestialSampleTimeRef.current\n            ? clamp(JulianDate.secondsDifference(current.clock.currentTime, celestialSampleTimeRef.current), -3600, 3600)\n            : 0;\n          if (celestialSampleTimeRef.current) {\n            for (const [bodyName, body] of Object.entries(celestialPositionsRef.current)) {\n              const altitudeDegrees = body.altitude_deg + (body.altitude_rate_deg_per_s ?? 0) * celestialDeltaSeconds + 0.5 * (body.altitude_acceleration_deg_per_s2 ?? 0) * celestialDeltaSeconds * celestialDeltaSeconds;\n              const directionEnu = new Cartesian3(\n                body.direction_enu[0] + body.direction_rate_enu_per_s[0] * celestialDeltaSeconds + 0.5 * body.direction_acceleration_enu_per_s2[0] * celestialDeltaSeconds * celestialDeltaSeconds,\n                body.direction_enu[1] + body.direction_rate_enu_per_s[1] * celestialDeltaSeconds,\n                body.direction_enu[2] + body.direction_rate_enu_per_s[2] * celestialDeltaSeconds,\n              );\n              Cartesian3.normalize(directionEnu, directionEnu);\n              const directionFixed = Matrix4.multiplyByPointAsVector(\n                droneEnuFrame,\n                directionEnu,\n                new Cartesian3(),\n              );\n              Cartesian3.normalize(directionFixed, directionFixed);\n              const distanceKm = Math.max(\n                1,\n                body.distance_km + (body.distance_rate_km_per_s ?? 0) * celestialDeltaSeconds + 0.5 * (body.distance_acceleration_km_per_s2 ?? 0) * celestialDeltaSeconds * celestialDeltaSeconds,\n              );\n              const bodyPosition = Cartesian3.add(\n                dronePosition,\n                Cartesian3.multiplyByScalar(directionFixed, distanceKm * 1000, new Cartesian3()),\n                new Cartesian3(),\n              );\n              const bodyEntity = current.entities.getById(`celestial-${bodyName.toLowerCase()}`);\n              if (bodyEntity) {\n                if (bodyEntity.position instanceof ConstantPositionProperty) {\n                  bodyEntity.position.setValue(bodyPosition);\n                } else {\n                  bodyEntity.position = new ConstantPositionProperty(bodyPosition);\n                }\n                const angularRadiusDegrees = CesiumMath.toDegrees(\n                  Math.asin(clamp(body.physical_radius_km / distanceKm, 0, 1)),\n                );\n                bodyEntity.show = altitudeDegrees + angularRadiusDegrees >= -celestialHorizonDipRef.current;\n              }\n              if (bodyName === 'Saturn') {\n                const rings = current.entities.getById('celestial-saturn-rings');\n                if (rings) {\n                  if (rings.position instanceof ConstantPositionProperty) {\n                    rings.position.setValue(bodyPosition);\n                  } else {\n                    rings.position = new ConstantPositionProperty(bodyPosition);\n                  }\n                  rings.show = bodyEntity?.show ?? false;\n                }\n              }\n            }\n          }\n",
    "smooth DE440 body positions during accelerated playback",
)

celestial_effect = '''  useEffect(() => {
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
        const worldPositions: Record<string, Cartesian3> = {};
        let maximumDistanceM = 0;

        for (const [name, body] of Object.entries(sample.bodies)) {
          const altitude = CesiumMath.toRadians(body.altitude_deg);
          const azimuth = CesiumMath.toRadians(body.azimuth_deg);
          const horizontal = Math.cos(altitude);
          const directionEnu = new Cartesian3(
            Math.sin(azimuth) * horizontal,
            Math.cos(azimuth) * horizontal,
            Math.sin(altitude),
          );
          const directionFixed = Matrix4.multiplyByPointAsVector(
            enuToFixed,
            directionEnu,
            new Cartesian3(),
          );
          Cartesian3.normalize(directionFixed, directionFixed);
          const distanceM = body.distance_km * 1000;
          const radiusM = body.physical_radius_km * 1000;
          const position = Cartesian3.add(
            observerPosition,
            Cartesian3.multiplyByScalar(directionFixed, distanceM, new Cartesian3()),
            new Cartesian3(),
          );
          worldPositions[name] = position;
          maximumDistanceM = Math.max(maximumDistanceM, distanceM + radiusM);

          const entityId = `celestial-${name.toLowerCase()}`;
          const textureUrl = PLANET_TEXTURES[name];
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          const material = textureUrl
            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
          const radii = new Cartesian3(radiusM, radiusM, radiusM);
          let entity = currentViewer.entities.getById(entityId);
          if (!entity) {
            entity = currentViewer.entities.add({
              id: entityId,
              name: `DE440 ${name}`,
              position,
              show: body.above_horizon,
              ellipsoid: {
                radii,
                material,
                fill: true,
                outline: false,
              },
              label: {
                text: name,
                font: 'bold 12px sans-serif',
                fillColor: Color.WHITE,
                outlineColor: Color.BLACK,
                outlineWidth: 3,
                style: LabelStyle.FILL_AND_OUTLINE,
                pixelOffset: new Cartesian2(0, -18),
                disableDepthTestDistance: Number.POSITIVE_INFINITY,
              },
            });
          } else {
            if (entity.position instanceof ConstantPositionProperty) {
              entity.position.setValue(position);
            } else {
              entity.position = new ConstantPositionProperty(position);
            }
            entity.show = body.above_horizon;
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

          const ringWidthM = saturn.ring_outer_radius_km * 2000;
          const projectedRatio = clamp(saturn.ring_projected_ratio ?? 0, 0.001, 1);
          const ringHeightM = ringWidthM * projectedRatio;
          const ringId = 'celestial-saturn-rings';
          let ringEntity = currentViewer.entities.getById(ringId);
          if (!ringEntity) {
            ringEntity = currentViewer.entities.add({
              id: ringId,
              name: 'Saturn rings · DE440 orientation',
              position: saturnPosition,
              show: saturn.above_horizon,
              billboard: {
                image: SATURN_RINGS_TEXTURE,
                width: ringWidthM,
                height: ringHeightM,
                sizeInMeters: true,
                rotation: ringRotation,
              },
            });
          } else {
            if (ringEntity.position instanceof ConstantPositionProperty) {
              ringEntity.position.setValue(saturnPosition);
            } else {
              ringEntity.position = new ConstantPositionProperty(saturnPosition);
            }
            ringEntity.show = saturn.above_horizon;
            if (ringEntity.billboard) {
              ringEntity.billboard.width = new ConstantProperty(ringWidthM);
              ringEntity.billboard.height = new ConstantProperty(ringHeightM);
              ringEntity.billboard.rotation = new ConstantProperty(ringRotation);
            }
          }
        }

        const frustum = currentViewer.camera.frustum;
        if ('far' in frustum && typeof frustum.far === 'number') {
          frustum.far = Math.max(frustum.far, maximumDistanceM * 1.08);
        }

        const selectedTarget = opticsTargetRef.current;
        setOpticsBodyInfo(selectedTarget === 'Free (None)' ? null : sample.bodies[selectedTarget] ?? null);
        currentViewer.scene.requestRender();
        const clockRate = Math.abs(currentViewer.clock.multiplier);
        scheduleNext(clockRate > 0 ? clamp(30_000 / clockRate, 50, 500) : 500);
      } catch (requestError) {
        if (active) {
          console.warn('[DE440] Celestial position update failed:', requestError);
          // Never leave stale bodies at a previous date or observer position.
          celestialPositionsRef.current = {};
          celestialSampleTimeRef.current = null;
          const failedViewer = viewerRef.current;
          if (failedViewer && !failedViewer.isDestroyed()) {
            for (const bodyName of ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune']) {
              const staleEntity = failedViewer.entities.getById(`celestial-${bodyName.toLowerCase()}`);
              if (staleEntity) staleEntity.show = false;
            }
            const staleRings = failedViewer.entities.getById('celestial-saturn-rings');
            if (staleRings) staleRings.show = false;
          }
          setOpticsBodyInfo(null);
          if (opticsTargetRef.current !== 'Free (None)') {
            setOpticsError(`DE440 update failed: ${errorMessage(requestError)}`);
          }
          scheduleNext(1500);
        }
      }
    };

    void refreshPositions();
    return () => {
      active = false;
      if (timerId) window.clearTimeout(timerId);
    };
  }, [globeReady]);

'''
app = replace_once(
    app,
    "  useEffect(() => {\n    setCloudImageryDateRef.current?.(date);\n  }, [date]);\n",
    "  useEffect(() => {\n    setCloudImageryDateRef.current?.(date);\n  }, [date]);\n\n" + celestial_effect,
    "DE440 live polling effect",
)

css = replace_once(css, "min=\"0.001\"", "min=\"0.00001\"", "CSS FOV minimum") if "min=\"0.001\"" in css else css

writes = {
    main_path: main.encode("utf-8"),
    api_path: api.encode("utf-8"),
    app_path: app.encode("utf-8"),
    celestial_path: celestial_source.encode("utf-8"),
    textures_module_path: "export const PLANET_TEXTURES: Record<string, string> = {\n  Mercury: '/textures/planets/Mercury.jpg',\n  Venus: '/textures/planets/Venus.jpg',\n  Mars: '/textures/planets/Mars.jpg',\n  Jupiter: '/textures/planets/Jupiter.jpg',\n  Uranus: '/textures/planets/Uranus.jpg',\n  Neptune: '/textures/planets/Neptune.jpg',\n};\n\n// Transparent, user-supplied Saturn ring map. Saturn's globe currently uses a\n// neutral material because the uploaded Saturn2 asset is also a ring image.\nexport const SATURN_RINGS_TEXTURE = '/textures/planets/Saturn_rings.png';\n".encode("utf-8"),
    css_path: css.encode("utf-8"),
}
texture_dest = ROOT / "frontend/public/textures/planets"
for name in required_textures:
    writes[texture_dest / name] = (TEXTURE_SOURCE / name).read_bytes()

backup_root = Path.home() / ".eclipse-simulator-backups"
backup_dir = backup_root / f"de440-celestial-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
for target in writes:
    if target.exists():
        relative = target.relative_to(ROOT)
        backup_target = backup_dir / relative
        backup_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup_target)

for target, data in writes.items():
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".de440.tmp")
    temp.write_bytes(data)
    temp.replace(target)

print("[OK] DE440 celestial tracking installed.")
print(f"[OK] Repository root: {ROOT}")
print(f"[OK] Backup: {backup_dir}")
print("[OK] Added backend endpoint: POST /api/v1/celestial/positions")
print("[OK] Added real-distance 3D bodies, apparent angular size, tracking and Saturn rings.")
print("[OK] Installed textures: " + ", ".join(required_textures))
print()
print("Next:")
print(f"  cd {ROOT / 'frontend'}")
print("  npm run build")
print()
print("Then restart the FastAPI backend and verify /health/ready.")
print("DE440 date range supported by this endpoint: 1550–2650.")
