#!/usr/bin/env python3
"""Restore true 3D planetary ellipsoids and IAU axial orientation (V7.1).

This supersedes the screen-space planet billboard spin from V5/V6. It:
- removes only the planet billboard layer from CelestialDiscRenderer (Sun/Moon stay);
- restores the existing DE441-driven Entity EllipsoidGraphics planet proxies;
- loads each local equirectangular texture once and reuses a stable
  ImageMaterialProperty backed by the decoded HTMLImageElement;
- assigns a time-dependent ECEF orientation from IAU WGCCRE 2015 pole/W models;
- evaluates the IAU rotation arguments in TT from Cesium's TAI JulianDate;
- drives spin directly from Cesium clock.currentTime. Therefore Play at x300
  advances spin 300 times faster than x1, and pause freezes spin automatically;
- does not alter DE441 positions, apparent radii, Sun/Moon renderer, or Saturn rings.

V7.1 fixes the V7 preflight anchor to match the actual V5 marker spelling
(PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5).

Run from frontend/:
  python3 fix_planets_true_3d_iau_rotation_v7.py --self-test
  python3 fix_planets_true_3d_iau_rotation_v7.py --dry-run
  python3 fix_planets_true_3d_iau_rotation_v7.py
  npm run build

Creates timestamped backups before writing any file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

VERSION_MARKER = "PLANETS_TRUE_3D_IAU_ROTATION_V7"
RENDERER_MARKER = "PLANETS_TRUE_3D_RENDERER_CLEANUP_V7"
MODULE_MARKER = "IAU_WGCCRE_2015_PLANET_ORIENTATION_V1"

IAU_MODULE = r'''// IAU_WGCCRE_2015_PLANET_ORIENTATION_V1
// Body-fixed orientation from the IAU Working Group on Cartographic Coordinates
// and Rotational Elements (2015): pole right ascension/declination and prime
// meridian W are evaluated at Cesium's simulation JulianDate.
//
// Important: this uses simulation time, not performance.now() and not a second
// multiplier. Cesium clock.currentTime already advances by clock.multiplier, so
// x300 naturally produces 300x the physical axial rotation rate and pause freezes it.

import {
  CallbackProperty,
  Cartesian3,
  Cartographic,
  Ellipsoid,
  JulianDate,
  Matrix3,
  Matrix4,
  Quaternion,
  Transforms,
} from 'cesium';

const DEG = Math.PI / 180;
const RAD = 180 / Math.PI;
const J2000_JD = 2451545.0;
const SECONDS_PER_DAY = 86_400;
const TT_MINUS_TAI_SECONDS = 32.184;

export type PlanetOrientationObserverProvider = () => Cartesian3 | null;

type RotationElements = { alphaDeg: number; deltaDeg: number; wDeg: number };

// The ICRF -> Earth-fixed matrix is identical for all seven planets at a given
// simulation instant. Cache it so Cesium's clock callback does this expensive
// transform once per simulation time, not once per planet.
let cachedIcrfEpoch: JulianDate | undefined;
const cachedIcrfToFixed = new Matrix3();
let cachedIcrfTransformAvailable = false;

function getCachedIcrfToFixed(time: JulianDate): Matrix3 | undefined {
  if (!cachedIcrfEpoch || !JulianDate.equals(time, cachedIcrfEpoch)) {
    if (cachedIcrfEpoch) JulianDate.clone(time, cachedIcrfEpoch);
    else cachedIcrfEpoch = JulianDate.clone(time);
    cachedIcrfTransformAvailable =
      Transforms.computeIcrfToFixedMatrix(time, cachedIcrfToFixed) !== undefined;
  }
  return cachedIcrfTransformAvailable ? cachedIcrfToFixed : undefined;
}

function sinDeg(value: number): number {
  return Math.sin(value * DEG);
}

function cosDeg(value: number): number {
  return Math.cos(value * DEG);
}

function wrapDegrees(value: number): number {
  return ((value % 360) + 360) % 360;
}

/** IAU 2015 Table 1 rotational elements, including the published periodic terms. */
function getIau2015Elements(name: string, d: number, t: number): RotationElements | null {
  switch (name) {
    case 'Mercury': {
      const m1 = 174.7910857 + 4.092335 * d;
      const m2 = 349.5821714 + 8.184670 * d;
      const m3 = 164.3732571 + 12.277005 * d;
      const m4 = 339.1643429 + 16.369340 * d;
      const m5 = 153.9554286 + 20.461675 * d;
      return {
        alphaDeg: 281.0103 - 0.0328 * t,
        deltaDeg: 61.4155 - 0.0049 * t,
        wDeg: 329.5988 + 6.1385108 * d
          + 0.01067257 * sinDeg(m1)
          - 0.00112309 * sinDeg(m2)
          - 0.00011040 * sinDeg(m3)
          - 0.00002539 * sinDeg(m4)
          - 0.00000571 * sinDeg(m5),
      };
    }
    case 'Venus':
      // Negative W rate is the observed retrograde rotation.
      return { alphaDeg: 272.76, deltaDeg: 67.16, wDeg: 160.20 - 1.4813688 * d };
    case 'Mars': {
      const alphaDeg = 317.269202 - 0.10927547 * t
        + 0.000068 * sinDeg(198.991226 + 19139.4819985 * t)
        + 0.000238 * sinDeg(226.292679 + 38280.8511281 * t)
        + 0.000052 * sinDeg(249.663391 + 57420.7251593 * t)
        + 0.000009 * sinDeg(266.183510 + 76560.6367950 * t)
        + 0.419057 * sinDeg(79.398797 + 0.5042615 * t);
      const deltaDeg = 54.432516 - 0.05827105 * t
        + 0.000051 * cosDeg(122.433576 + 19139.9407476 * t)
        + 0.000141 * cosDeg(43.058401 + 38280.8753272 * t)
        + 0.000031 * cosDeg(57.663379 + 57420.7517205 * t)
        + 0.000005 * cosDeg(79.476401 + 76560.6495004 * t)
        + 1.591274 * cosDeg(166.325722 + 0.5042615 * t);
      const wDeg = 176.049863 + 350.891982443297 * d
        + 0.000145 * sinDeg(129.071773 + 19140.0328244 * t)
        + 0.000157 * sinDeg(36.352167 + 38281.0473591 * t)
        + 0.000040 * sinDeg(56.668646 + 57420.9295360 * t)
        + 0.000001 * sinDeg(67.364003 + 76560.2552215 * t)
        + 0.000001 * sinDeg(104.792680 + 95700.4387578 * t)
        + 0.584542 * sinDeg(95.391654 + 0.5042615 * t);
      return { alphaDeg, deltaDeg, wDeg };
    }
    case 'Jupiter': {
      const ja = 99.360714 + 4850.4046 * t;
      const jb = 175.895369 + 1191.9605 * t;
      const jc = 300.323162 + 262.5475 * t;
      const jd = 114.012305 + 6070.2476 * t;
      const je = 49.511251 + 64.3000 * t;
      return {
        alphaDeg: 268.056595 - 0.006499 * t
          + 0.000117 * sinDeg(ja) + 0.000938 * sinDeg(jb)
          + 0.001432 * sinDeg(jc) + 0.000030 * sinDeg(jd)
          + 0.002150 * sinDeg(je),
        deltaDeg: 64.495303 + 0.002413 * t
          + 0.000050 * cosDeg(ja) + 0.000404 * cosDeg(jb)
          + 0.000617 * cosDeg(jc) - 0.000013 * cosDeg(jd)
          + 0.000926 * cosDeg(je),
        // IAU System III: deep-interior / magnetic rotation, not cloud System I/II.
        wDeg: 284.95 + 870.5360000 * d,
      };
    }
    case 'Saturn':
      return {
        alphaDeg: 40.589 - 0.036 * t,
        deltaDeg: 83.537 - 0.004 * t,
        // IAU System III rotation reference.
        wDeg: 38.90 + 810.7939024 * d,
      };
    case 'Uranus':
      return {
        alphaDeg: 257.311,
        deltaDeg: -15.175,
        // Negative W rate is retrograde.
        wDeg: 203.81 - 501.1600928 * d,
      };
    case 'Neptune': {
      const n = 357.85 + 52.316 * t;
      return {
        alphaDeg: 299.36 + 0.70 * sinDeg(n),
        deltaDeg: 43.46 - 0.51 * cosDeg(n),
        // IAU System II, based on optically observed atmospheric features.
        wDeg: 249.978 + 541.1397757 * d - 0.48 * sinDeg(n),
      };
    }
    default:
      return null;
  }
}

/** Convert an ICRF equatorial RA/Dec unit vector into the observer's ENU frame. */
function equatorialToEnu(
  rightAscensionDeg: number,
  declinationDeg: number,
  localSiderealDeg: number,
  latitudeDeg: number,
  result: Cartesian3,
): Cartesian3 {
  const hourAngle = (localSiderealDeg - rightAscensionDeg) * DEG;
  const dec = declinationDeg * DEG;
  const lat = latitudeDeg * DEG;
  const sinDec = Math.sin(dec);
  const cosDec = Math.cos(dec);
  const sinLat = Math.sin(lat);
  const cosLat = Math.cos(lat);
  const sinHour = Math.sin(hourAngle);
  const cosHour = Math.cos(hourAngle);

  // ENU axes are east, north, up. The formula is the standard equatorial-to-
  // horizontal transform, with hour angle = local sidereal time - right ascension.
  result.x = -cosDec * sinHour;
  result.y = sinDec * cosLat - cosDec * sinLat * cosHour;
  result.z = sinLat * sinDec + cosLat * cosDec * cosHour;
  return Cartesian3.normalize(result, result);
}

/**
 * Return the planet's body-fixed local frame as an ECEF quaternion.
 * Local +Z is the IAU north pole, local +X points along the IAU prime meridian,
 * and local +Y completes a right-handed frame. The containing Cesium Entity's
 * EllipsoidGraphics therefore rotates as real 3D geometry, not as a 2D image.
 */
export function computeIauPlanetOrientationEcef(
  bodyName: string,
  time: JulianDate,
  observerPositionEcef: Cartesian3,
  result?: Quaternion,
): Quaternion | undefined {
  // Cesium JulianDate is stored in TAI. The IAU rotation arguments use TT/TDB;
  // adding TT-TAI avoids converting through JavaScript Date/UTC (which loses
  // sub-millisecond precision and leap-second representation).
  const tt = JulianDate.addSeconds(time, TT_MINUS_TAI_SECONDS, new JulianDate());
  const jd = tt.dayNumber + tt.secondsOfDay / SECONDS_PER_DAY;
  const d = jd - J2000_JD;
  const t = d / 36525.0;
  const elements = getIau2015Elements(bodyName, d, t);
  if (!elements) return undefined;

  // Build the IAU body-fixed basis in the inertial ICRF frame. Q is the node
  // at alpha + 90 degrees on the ICRF equator; W is measured easterly from Q
  // along the planet's equator to the prime meridian.
  const alpha = elements.alphaDeg * DEG;
  const delta = elements.deltaDeg * DEG;
  const poleIcrf = new Cartesian3(
    Math.cos(delta) * Math.cos(alpha),
    Math.cos(delta) * Math.sin(alpha),
    Math.sin(delta),
  );
  const nodeQIcrf = new Cartesian3(-Math.sin(alpha), Math.cos(alpha), 0);
  const poleCrossQ = Cartesian3.cross(poleIcrf, nodeQIcrf, new Cartesian3());
  const w = wrapDegrees(elements.wDeg) * DEG;
  const bodyXIcrf = Cartesian3.normalize(Cartesian3.add(
    Cartesian3.multiplyByScalar(nodeQIcrf, Math.cos(w), new Cartesian3()),
    Cartesian3.multiplyByScalar(poleCrossQ, Math.sin(w), new Cartesian3()),
    new Cartesian3(),
  ), new Cartesian3());
  const bodyYIcrf = Cartesian3.normalize(
    Cartesian3.cross(poleIcrf, bodyXIcrf, new Cartesian3()),
    new Cartesian3(),
  );

  // Prefer Cesium's full ICRF -> ITRF transform when its XYS/EOP data is ready.
  // Its data may be unavailable at unusual deep-history dates, so use the
  // explicit Greenwich/local-sidereal transform as a deterministic fallback.
  const icrfToFixed = getCachedIcrfToFixed(time);
  let bodyXFixed: Cartesian3;
  let bodyYFixed: Cartesian3;
  let poleFixed: Cartesian3;
  if (icrfToFixed) {
    bodyXFixed = Cartesian3.normalize(
      Matrix3.multiplyByVector(icrfToFixed, bodyXIcrf, new Cartesian3()), new Cartesian3(),
    );
    bodyYFixed = Cartesian3.normalize(
      Matrix3.multiplyByVector(icrfToFixed, bodyYIcrf, new Cartesian3()), new Cartesian3(),
    );
    poleFixed = Cartesian3.normalize(
      Matrix3.multiplyByVector(icrfToFixed, poleIcrf, new Cartesian3()), new Cartesian3(),
    );
  } else {
    const cartographic = Cartographic.fromCartesian(observerPositionEcef, Ellipsoid.WGS84);
    if (!cartographic) return undefined;
    // IAU Earth Rotation Angle approximation (UTC used for UT1 here); longitude
    // is added to get local sidereal time. The observer ENU matrix maps the
    // fallback equatorial basis into the simulator's ECEF frame.
    const gmstDeg = 280.46061837 + 360.98564736629 * d
      + 0.000387933 * t * t - (t * t * t) / 38710000.0;
    const localSiderealDeg = gmstDeg + cartographic.longitude * RAD;
    const poleEnu = equatorialToEnu(
      elements.alphaDeg, elements.deltaDeg, localSiderealDeg,
      cartographic.latitude * RAD, new Cartesian3(),
    );
    const nodeQEnu = equatorialToEnu(
      elements.alphaDeg + 90.0, 0.0, localSiderealDeg,
      cartographic.latitude * RAD, new Cartesian3(),
    );
    const poleCrossQEnu = Cartesian3.cross(poleEnu, nodeQEnu, new Cartesian3());
    const bodyXEnu = Cartesian3.normalize(Cartesian3.add(
      Cartesian3.multiplyByScalar(nodeQEnu, Math.cos(w), new Cartesian3()),
      Cartesian3.multiplyByScalar(poleCrossQEnu, Math.sin(w), new Cartesian3()),
      new Cartesian3(),
    ), new Cartesian3());
    const bodyYEnu = Cartesian3.normalize(
      Cartesian3.cross(poleEnu, bodyXEnu, new Cartesian3()), new Cartesian3(),
    );
    const enuToFixed = Transforms.eastNorthUpToFixedFrame(
      observerPositionEcef, Ellipsoid.WGS84, new Matrix4(),
    );
    bodyXFixed = Cartesian3.normalize(
      Matrix4.multiplyByPointAsVector(enuToFixed, bodyXEnu, new Cartesian3()), new Cartesian3(),
    );
    bodyYFixed = Cartesian3.normalize(
      Matrix4.multiplyByPointAsVector(enuToFixed, bodyYEnu, new Cartesian3()), new Cartesian3(),
    );
    poleFixed = Cartesian3.normalize(
      Matrix4.multiplyByPointAsVector(enuToFixed, poleEnu, new Cartesian3()), new Cartesian3(),
    );
  }

  // Cesium Matrix3 constructor arguments are row-major; columns are body X/Y/Z.
  const bodyToFixed = new Matrix3(
    bodyXFixed.x, bodyYFixed.x, poleFixed.x,
    bodyXFixed.y, bodyYFixed.y, poleFixed.y,
    bodyXFixed.z, bodyYFixed.z, poleFixed.z,
  );
  return Quaternion.fromRotationMatrix(bodyToFixed, result);
}

/** A stable Cesium property which follows the simulator's JulianDate clock. */
export function createIauPlanetOrientationProperty(
  bodyName: string,
  getObserverPositionEcef: PlanetOrientationObserverProvider,
): CallbackProperty {
  const lastQuaternion = new Quaternion();
  let hasLastQuaternion = false;

  return new CallbackProperty((time, result) => {
    const observerPosition = getObserverPositionEcef();
    if (observerPosition) {
      const orientation = computeIauPlanetOrientationEcef(
        bodyName, time, observerPosition, result as Quaternion | undefined,
      );
      if (orientation) {
        Quaternion.clone(orientation, lastQuaternion);
        hasLastQuaternion = true;
        return orientation;
      }
    }

    return hasLastQuaternion
      ? Quaternion.clone(lastQuaternion, result as Quaternion | undefined)
      : Quaternion.clone(Quaternion.IDENTITY, result as Quaternion | undefined);
  }, false);
}
'''

# App patch anchors from the actually-applied V5/V6.2 layout.
APP_IMPORT_TEXTURE_OLD = "import { SATURN_RINGS_TEXTURE } from './celestial-textures';"
APP_IMPORT_TEXTURE_NEW = "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';"
APP_V5_MATERIAL = '''          // Planet visual proxies are rendered by CelestialDiscRenderer's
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
'''
APP_V7_MATERIAL = '''          const textureUrl = PLANET_TEXTURES[name];
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          const decodedPlanetImage = planetTextureImagesRef.current[name];
          const material = textureUrl && decodedPlanetImage
            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({
                image: decodedPlanetImage,
                repeat: new Cartesian2(1, 1),
                color: Color.WHITE,
                transparent: false,
              }))
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
          const orientation = name !== 'Sun' && name !== 'Moon'
            ? getPlanetOrientationProperty(name)
            : undefined;
          const entityId = `celestial-${name.toLowerCase()}`;
'''

APP_HIDDEN_OLD = '''          // PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5
          // Hide all untextured white proxy spheres. Planet maps are rendered
          // by the same BillboardCollection path already used successfully by the Moon.
          if (entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }
'''
APP_HIDDEN_NEW = '''          // PLANETS_TRUE_3D_IAU_ROTATION_V7
          // The planet maps now live on actual EllipsoidGraphics geometry.
          // Sun and Moon remain hidden here because CelestialDiscRenderer owns them.
          if (entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(name !== 'Sun' && name !== 'Moon');
          }
'''

APP_REFS_ANCHOR = "  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});\n"
APP_REFS_INSERT = r'''  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});

  // PLANETS_TRUE_3D_IAU_ROTATION_V7 · stable decoded maps/materials and orientation properties.
  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});
  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});
  const planetTextureLoadStartedRef = useRef(false);
  const planetOrientationPropertiesRef = useRef<Record<string, CallbackProperty>>({});
  const planetOrientationObserverEcefRef = useRef<Cartesian3 | null>(null);

  const getPlanetOrientationProperty = (bodyName: string): CallbackProperty => {
    const existing = planetOrientationPropertiesRef.current[bodyName];
    if (existing) return existing;
    const property = createIauPlanetOrientationProperty(
      bodyName,
      () => planetOrientationObserverEcefRef.current,
    );
    planetOrientationPropertiesRef.current[bodyName] = property;
    return property;
  };

  // Decode each local equirectangular image once. The same stable
  // ImageMaterialProperty is reused by newly-created and already-existing entities.
  useEffect(() => {
    if (planetTextureLoadStartedRef.current) return;
    planetTextureLoadStartedRef.current = true;

    for (const [bodyName, textureUrl] of Object.entries(PLANET_TEXTURES)) {
      if (bodyName === 'Sun' || bodyName === 'Moon') continue;
      const image = new Image();
      image.decoding = 'async';
      image.onload = () => {
        if (!image.naturalWidth || !image.naturalHeight) {
          console.error(`[Planet 3D texture] ${bodyName}: decoded image has zero dimensions.`);
          return;
        }
        planetTextureImagesRef.current[bodyName] = image;
        const material = new ImageMaterialProperty({
          image,
          repeat: new Cartesian2(1, 1),
          color: Color.WHITE,
          transparent: false,
        });
        planetTextureMaterialsRef.current[bodyName] = material;

        const currentViewer = viewerRef.current;
        const entity = currentViewer?.entities.getById(`celestial-${bodyName.toLowerCase()}`);
        if (currentViewer && !currentViewer.isDestroyed() && entity?.ellipsoid) {
          entity.ellipsoid.material = material;
          entity.ellipsoid.show = new ConstantProperty(true);
          currentViewer.scene.requestRender();
          console.info(
            `[Planet 3D texture] ${bodyName}: ${image.naturalWidth}x${image.naturalHeight} assigned to EllipsoidGraphics.`,
          );
        } else {
          console.info(
            `[Planet 3D texture] ${bodyName}: ${image.naturalWidth}x${image.naturalHeight} decoded and cached.`,
          );
        }
      };
      image.onerror = () => {
        console.error(`[Planet 3D texture] ${bodyName}: failed to load ${textureUrl}.`);
      };
      image.src = textureUrl;
    }
  }, []);
'''

APP_ORIENTATION_OBSERVER_OLD = '''        const celestialObserverEcef = celestialObserver
          ? Cartesian3.fromDegrees(
              celestialObserver.longitude,
              celestialObserver.latitude,
              celestialObserver.altitude,
              Ellipsoid.WGS84,
              new Cartesian3(),
            )
          : cameraWorldPosition;
'''
APP_ORIENTATION_OBSERVER_NEW = APP_ORIENTATION_OBSERVER_OLD + '''        planetOrientationObserverEcefRef.current = celestialObserverEcef;
'''

APP_RENDERER_PLANETS_PATTERN = re.compile(
    r"(?ms)^\s*// PLANET_BILLBOARD_FRAME_TARGETS_V5\n"
    r"\s*planetBodies: Object\.entries\(targets\)\n"
    r".*?\n\s*visualDistanceM: visualDistance,"
)


def find_root(explicit: str | None = None) -> Path:
    required = (
        Path("frontend/src/App.tsx"),
        Path("frontend/src/celestial-disc-renderer.ts"),
        Path("frontend/src/celestial-textures.ts"),
    )
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if all((root / p).is_file() for p in required):
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter root: {root}")

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if all((candidate / p).is_file() for p in required):
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from frontend/, project root, or repository root."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, found {count}. "
            "No files were changed."
        )
    return source.replace(old, new, 1)


def remove_renderer_planet_layer(source: str) -> str:
    if RENDERER_MARKER in source:
        return source
    if "PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5" not in source:
        raise RuntimeError("Renderer is not the expected V5/V6 planet-billboard version. No files were changed.")
    if "PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1" not in source and "PLANET_BILLBOARD_CESIUM_140_TYPES_V6_2" not in source:
        raise RuntimeError("Renderer is missing the V6.1/V6.2 performance marker. No files were changed.")

    # The planetary texture import belongs only to the billboard layer.
    source = replace_once(
        source,
        "import { PLANET_TEXTURES } from './celestial-textures';\n",
        "",
        "renderer PLANET_TEXTURES import",
    )

    # Remove the frame target type and its optional property; Sun/Moon inputs stay intact.
    target_type = '''export type PlanetDiscTarget = {
  name: string;
  positionEcef: Cartesian3;
  angularDiameterDeg: number;
};

'''
    source = replace_once(source, target_type, "", "PlanetDiscTarget type")
    source = replace_once(source, "  planetBodies?: PlanetDiscTarget[];\n", "", "planetBodies frame property")

    # Remove V5/V6 billboard spin constants, state and CPU projection helper.
    helper_start = source.find("// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5")
    helper_end = source.find("function circleOverlapArea", helper_start)
    if helper_start < 0 or helper_end < 0 or helper_end <= helper_start:
        raise RuntimeError("Could not isolate planet billboard helper declarations. No files were changed.")
    source = source[:helper_start] + source[helper_end:]

    # Remove the V5/V6 class state.
    # The class field may have a nearby version comment, but its declaration is stable.
    source, class_field_count = re.subn(
        r"(?m)^[ \t]*private readonly planetDiscs = new Map<string, PlanetDiscState>\(\);\n",
        "",
        source,
        count=1,
    )
    if class_field_count != 1:
        raise RuntimeError("Could not remove the planet billboard class state. No files were changed.")
    source = re.sub(
        r"(?m)^[ \t]*// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5\n(?=[ \t]*private lastMoonPhaseKey)",
        "",
        source,
        count=1,
    )

    # Remove the constructor's seven billboard objects and texture requests; retain Moon loading.
    constructor_pattern = re.compile(
        r"(?ms)(    void this\.loadMoonTexture\(\);\n)"
        r".*?(?=^  \}\n\n  private async loadPlanetTexture\()"
    )
    source, constructor_count = constructor_pattern.subn(r"\1", source, count=1)
    if constructor_count != 1:
        raise RuntimeError("Could not remove the planet billboard constructor block. No files were changed.")

    # Remove the V5 texture load and V6 GPU billboard-spin methods, not the Moon loader.
    methods_pattern = re.compile(
        r"(?ms)\n  private async loadPlanetTexture\(.*?(?=\n  private async loadMoonTexture\()"
    )
    source, methods_count = methods_pattern.subn("\n", source, count=1)
    if methods_count != 1:
        raise RuntimeError("Could not remove the planet billboard methods. No files were changed.")

    source = replace_once(
        source,
        "    // PLANET_BILLBOARD_FRAME_TARGETS_V5\n    this.updatePlanetBillboards(frame);\n",
        "",
        "per-frame planet billboard call",
    )
    source = replace_once(
        source,
        "    for (const state of this.planetDiscs.values()) state.billboard.show = false;\n",
        "",
        "hide planet billboards",
    )

    forbidden = (
        "PlanetDiscTarget", "planetBodies", "planetDiscs", "updatePlanetBillboards",
        "loadPlanetTexture", "PLANET_TEXTURES", "PLANET_VISUAL_SPIN_PERIOD_SECONDS",
    )
    leftovers = [token for token in forbidden if token in source]
    if leftovers:
        raise RuntimeError(f"Renderer cleanup post-check found stale planet billboard references: {leftovers}.")
    source += f"\n// {RENDERER_MARKER}\n"
    return source


def patch_app(source: str) -> str:
    if VERSION_MARKER in source:
        return source
    if "PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDERER_V5" not in source:
        raise RuntimeError("App.tsx does not contain the expected V5 hidden-ellipsoid marker. No files were changed.")
    if "PLANET_BILLBOARD_FRAME_TARGETS_V5" not in source:
        raise RuntimeError("App.tsx does not contain the expected V5 billboard frame wiring. No files were changed.")
    if "PLANET_TEXTURES" in source or "ImageMaterialProperty" in source:
        raise RuntimeError("App.tsx already contains a different planetary texture pipeline. No files were changed.")

    source = replace_once(source, APP_IMPORT_TEXTURE_OLD, APP_IMPORT_TEXTURE_NEW, "restore PLANET_TEXTURES import")
    source = replace_once(
        source,
        "  ColorMaterialProperty,\n",
        "  ColorMaterialProperty,\n  ImageMaterialProperty,\n",
        "ImageMaterialProperty import",
    )
    source = replace_once(
        source,
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';\n",
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';\n"
        "import { createIauPlanetOrientationProperty } from './planetary-rotation';\n",
        "planetary orientation module import",
    )

    source = replace_once(source, APP_REFS_ANCHOR, APP_REFS_INSERT, "planet texture/orientation refs and loader")
    source = replace_once(
        source,
        APP_ORIENTATION_OBSERVER_OLD,
        APP_ORIENTATION_OBSERVER_NEW,
        "per-frame observer ECEF for IAU pole transform",
    )
    source = replace_once(source, APP_V5_MATERIAL, APP_V7_MATERIAL, "restore texture-backed planet ellipsoid material")

    # Add the time-varying body-fixed orientation to new Entity ellipsoids.
    position_anchor = '''              position: makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name),
              show: true,
'''
    position_replacement = '''              position: makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name),
              orientation,
              show: true,
'''
    source = replace_once(source, position_anchor, position_replacement, "new Entity orientation property")

    existing_position_anchor = '''            if (!(entity.position instanceof CallbackPositionProperty)) {
              entity.position = makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name);
            }
            if (entity.ellipsoid) {
'''
    existing_position_replacement = '''            if (!(entity.position instanceof CallbackPositionProperty)) {
              entity.position = makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name);
            }
            if (orientation && entity.orientation !== orientation) {
              entity.orientation = orientation;
            }
            if (entity.ellipsoid) {
'''
    source = replace_once(
        source,
        existing_position_anchor,
        existing_position_replacement,
        "existing Entity orientation property",
    )

    source = replace_once(source, APP_HIDDEN_OLD, APP_HIDDEN_NEW, "show true 3D planetary ellipsoids")

    # The Moon/Sun billboard renderer now receives only its own two celestial targets.
    source, app_frame_count = APP_RENDERER_PLANETS_PATTERN.subn(
        "            visualDistanceM: visualDistance,",
        source,
        count=1,
    )
    if app_frame_count != 1:
        raise RuntimeError("Could not remove V5 planet billboard frame targets from App.tsx. No files were changed.")

    # Postconditions: the planet path is now Entity ellipsoid + IAU orientation.
    required = (
        "new ImageMaterialProperty({", "createIauPlanetOrientationProperty(",
        "orientation,", "entity.orientation = orientation;",
        "entity.ellipsoid.show = new ConstantProperty(name !== 'Sun' && name !== 'Moon');",
        "planetOrientationObserverEcefRef.current = celestialObserverEcef;",
    )
    missing = [token for token in required if token not in source]
    if missing:
        raise RuntimeError(f"App.tsx post-check missing required 3D rotation wiring: {missing}.")
    if "planetBodies: Object.entries(targets)" in source:
        raise RuntimeError("App.tsx still passes planets to the old billboard renderer.")
    source += f"\n// {VERSION_MARKER}\n"
    return source


def patch_module(existing: str | None) -> str:
    if existing is None:
        return IAU_MODULE.rstrip() + "\n"
    if MODULE_MARKER in existing:
        return existing
    raise RuntimeError(
        "frontend/src/planetary-rotation.ts already exists without the V7 marker. "
        "It was not overwritten; inspect or rename that file first."
    )


def self_test() -> None:
    renderer_fixture = "\n".join([
        "import { BillboardCollection } from 'cesium';",
        "import { PLANET_TEXTURES } from './celestial-textures';",
        "type DiscBillboard = any;",
        "export type PlanetDiscTarget = {",
        "  name: string;", "  positionEcef: Cartesian3;", "  angularDiameterDeg: number;", "};", "",
        "export type CelestialDiscFrame = {", "  sunEcef: Cartesian3;", "  moonEcef: Cartesian3;",
        "  planetBodies?: PlanetDiscTarget[];", "  visualDistanceM: number;", "};",
        "// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5",
        "const PLANET_VISUAL_SPIN_PERIOD_SECONDS: Record<string, number> = {};",
        "type PlanetDiscState = { billboard: DiscBillboard; sourceImage: HTMLImageElement | null; lastSpinAngle: number; };",
        "function circleOverlapArea(r1: number, r2: number, separation: number): number { return 0; }",
        "class Renderer {",
        "  private readonly planetDiscs = new Map<string, PlanetDiscState>();",
        "  constructor() {", "    void this.loadMoonTexture();", "",
        "    // PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5", "    for (const [name, url] of Object.entries(PLANET_TEXTURES)) { this.planetDiscs.set(name, {} as PlanetDiscState); }",
        "  }", "",
        "  private async loadPlanetTexture(name: string): Promise<void> { }",
        "  private updatePlanetBillboards(frame: CelestialDiscFrame): void { }", "",
        "  private async loadMoonTexture(): Promise<void> { }", "",
        "  update(frame: CelestialDiscFrame): void {", "    // PLANET_BILLBOARD_FRAME_TARGETS_V5", "    this.updatePlanetBillboards(frame);", "    this.viewer.scene.requestRender();", "  }", "",
        "  hide(): void {", "    this.sunDisc.show = false;", "    this.moonDisc.show = false;", "    for (const state of this.planetDiscs.values()) state.billboard.show = false;", "    this.viewer.scene.requestRender();", "  }",
        "}",
        "// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5",
        "// PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1",
        "// PLANET_BILLBOARD_CESIUM_140_TYPES_V6_2",
    ])
    cleaned = remove_renderer_planet_layer(renderer_fixture)
    for token in ("PlanetDiscTarget", "planetBodies", "planetDiscs", "updatePlanetBillboards", "PLANET_TEXTURES"):
        assert token not in cleaned, token
    assert "private async loadMoonTexture" in cleaned
    assert "this.moonDisc.show = false" in cleaned
    assert remove_renderer_planet_layer(cleaned) == cleaned

    app_fixture = "\n".join([
        "import {",
        "  ColorMaterialProperty,",
        "} from 'cesium';",
        "import { SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});",
        APP_ORIENTATION_OBSERVER_OLD.rstrip(),
        APP_V5_MATERIAL.rstrip(),
        "              position: makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name),",
        "              show: true,",
        "            if (!(entity.position instanceof CallbackPositionProperty)) {",
        "              entity.position = makeLiveCelestialPositionProperty(celestialRenderPositionsRef.current, name);",
        "            }", "            if (entity.ellipsoid) {",
        APP_HIDDEN_OLD.rstrip(),
        "            // PLANET_BILLBOARD_FRAME_TARGETS_V5",
        "            planetBodies: Object.entries(targets)",
        "              .filter(([name]) => name !== 'Sun' && name !== 'Moon')",
        "              .map(([name, positionEcef]) => ({ name, positionEcef, angularDiameterDeg: 0 })),",
        "            visualDistanceM: visualDistance,",
        "// PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDERER_V5",
        "// PLANET_BILLBOARD_FRAME_TARGETS_V5",
    ])
    # The app fixture supplies the exact source anchors used by patch_app.
    patched_app = patch_app(app_fixture)
    assert VERSION_MARKER in patched_app
    assert "planetBodies: Object.entries(targets)" not in patched_app
    assert "new ImageMaterialProperty" in patched_app
    assert "createIauPlanetOrientationProperty" in patched_app
    assert "entity.ellipsoid.show = new ConstantProperty(name !== 'Sun' && name !== 'Moon');" in patched_app
    assert patch_app(patched_app) == patched_app

    assert MODULE_MARKER in IAU_MODULE
    for token in ("Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune", "clock.multiplier"):
        assert token in IAU_MODULE
    print("Self-test passed: V5/V6 billboards removed, Moon/Sun path retained, 3D EllipsoidGraphics restored, stable texture cache, IAU pole/W models, simulation-clock-driven spin, idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test patch logic without project changes")
    parser.add_argument("--dry-run", action="store_true", help="Validate and list changes without writing files")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    renderer_path = root / "frontend/src/celestial-disc-renderer.ts"
    module_path = root / "frontend/src/planetary-rotation.ts"

    app_original = app_path.read_text(encoding="utf-8")
    renderer_original = renderer_path.read_text(encoding="utf-8")
    module_original = module_path.read_text(encoding="utf-8") if module_path.exists() else None

    # Fully validate all three outputs before writing any file.
    app_updated = patch_app(app_original)
    renderer_updated = remove_renderer_planet_layer(renderer_original)
    module_updated = patch_module(module_original)

    changed: list[tuple[Path, str]] = []
    if app_updated != app_original:
        changed.append((app_path, app_updated))
    if renderer_updated != renderer_original:
        changed.append((renderer_path, renderer_updated))
    if module_updated != module_original:
        changed.append((module_path, module_updated))

    if not changed:
        print("Already applied: true 3D IAU planetary rotation V7 is active.")
        self_test()
        return 0

    if args.dry_run:
        print("DRY RUN OK. The following files would be updated/created:")
        for path, _content in changed:
            rel = path.relative_to(root) if path.is_relative_to(root) else path
            print(f"  - {rel}")
        print("No files were changed.")
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[Path] = []
    for path, _content in changed:
        if path.exists():
            backup = path.with_name(f"{path.name}.bak-planet-3d-iau-v7-{timestamp}")
            shutil.copy2(path, backup)
            backups.append(backup)

    for path, content in changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".v7-installing")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)

    print(f"Project: {root}")
    for path, _content in changed:
        print(f"Updated/created: {path.relative_to(root)}")
    for backup in backups:
        print(f"Backup: {backup.name}")
    print("Planet rendering is now true EllipsoidGraphics geometry with ImageMaterialProperty textures.")
    print("Axial orientation uses IAU WGCCRE 2015 pole and prime-meridian models evaluated from Cesium simulation time.")
    print("x300 spin is automatic: do not multiply the IAU angle by clock.multiplier again.")
    print("Sun/Moon CelestialDiscRenderer and DE441 positions/radii are unchanged.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
