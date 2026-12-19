#!/usr/bin/env python3
"""Install independent solar shadow cones, terrain projections and appearance controls.

Run from eclipse-web-starter/frontend:
    python3 install_solar_shadow_projections.py

The installer backs up every file before changing it and is idempotent.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parent
APP_PATH = ROOT / "src" / "App.tsx"
CONE_PATH = ROOT / "src" / "solar-eclipse-cones.ts"
SETTINGS_CSS_PATH = ROOT / "src" / "simulator-settings.css"
MARKER = "SOLAR_SHADOW_GROUND_PROJECTIONS_AND_STYLE_V1"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def backup(path: Path, backup_dir: Path, stamp: str) -> Path:
    relative = path.relative_to(ROOT)
    target = backup_dir / relative.parent / f"{relative.name}.{stamp}.bak"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)
    return target


MODULE_SOURCE = r'''import {
  ArcType,
  BoundingSphere,
  Cartesian3,
  Cartographic,
  ClassificationType,
  Color,
  ColorGeometryInstanceAttribute,
  ComponentDatatype,
  Ellipsoid,
  Geometry,
  GeometryAttribute,
  GeometryInstance,
  GroundPrimitive,
  Math as CesiumMath,
  PerInstanceColorAppearance,
  PolygonGeometry,
  PolygonHierarchy,
  Primitive,
  PrimitiveType,
  type Viewer,
} from 'cesium';

/**
 * SOLAR_SHADOW_GROUND_PROJECTIONS_AND_STYLE_V1
 * Physical solar-eclipse volumes and independent terrain-clamped ground footprints.
 *
 * Inputs are physical, global ECEF positions from the frontend DE440 interpolation.
 * The 3D volumes are ordinary Cesium primitives; the 2D footprints are
 * GroundPrimitives classified against TERRAIN only, so they drape over the
 * terrain surface without colouring building roofs or other 3D Tiles.
 */

type ConeMeshData = {
  positions: Float64Array;
  normals: Float32Array;
  indices: Uint16Array;
};

type ConeDefinition = {
  start: Cartesian3;
  end: Cartesian3;
  startRadiusM: number;
  endRadiusM: number;
  segments: number;
  clipToEarth: boolean;
  color: Color;
};

export type SolarShadowAppearance = {
  umbraColor: string;
  umbraOpacity: number;
  penumbraColor: string;
  penumbraOpacity: number;
};

const WGS84_A_M = 6_378_137.0;
const WGS84_B_M = 6_356_752.314245;
const UNREAL_EARTH_CLIP_INSET_M = 10_500.0;
const ANTUMBRA_EXTRA_BEYOND_EARTH_M = 5_000_000.0;
const PENUMBRA_FAR_LENGTH_M = 400_000_000.0;
const CONE_REBUILD_EPSILON_M = 12.0;
const CONE_REBUILD_INTERVAL_MS = 120.0;
const GROUND_REBUILD_EPSILON_M = 100.0;
const GROUND_REBUILD_INTERVAL_MS = 700.0;
const GROUND_PROJECTION_SEGMENTS = 72;
const GROUND_PROJECTION_RADIAL_STEPS = 12;
const GROUND_PROJECTION_GRANULARITY = CesiumMath.toRadians(0.25);

const DEFAULT_UMBRA_CSS = '#080D19';
const DEFAULT_PENUMBRA_CSS = '#33291B';

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(maximum, Math.max(minimum, value));
}

function finiteCartesian(value: Cartesian3 | undefined): value is Cartesian3 {
  return Boolean(value) && Number.isFinite(value!.x) && Number.isFinite(value!.y) && Number.isFinite(value!.z);
}

function parseAppearanceColor(css: string, opacity: number, fallbackCss: string): Color {
  const parsed = Color.fromCssColorString(css) ?? Color.fromCssColorString(fallbackCss) ?? Color.WHITE;
  return new Color(parsed.red, parsed.green, parsed.blue, clamp(opacity, 0, 1));
}

function withScaledAlpha(color: Color, factor: number): Color {
  return new Color(color.red, color.green, color.blue, clamp(color.alpha * factor, 0, 1));
}

function addConeGeometry(definition: ConeDefinition): ConeMeshData | null {
  const axis = Cartesian3.subtract(definition.end, definition.start, new Cartesian3());
  const length = Cartesian3.magnitude(axis);
  if (!Number.isFinite(length) || length < 1 || definition.segments < 8) return null;
  Cartesian3.normalize(axis, axis);

  let up = Cartesian3.UNIT_Z;
  if (Math.abs(Cartesian3.dot(axis, up)) > 0.999) up = Cartesian3.UNIT_X;
  const right = Cartesian3.normalize(Cartesian3.cross(axis, up, new Cartesian3()), new Cartesian3());
  up = Cartesian3.normalize(Cartesian3.cross(right, axis, new Cartesian3()), new Cartesian3());

  const positions: number[] = [];
  const normals: number[] = [];
  const indices: number[] = [];
  const step = (Math.PI * 2) / definition.segments;

  for (let i = 0; i <= definition.segments; i += 1) {
    const angle = i * step;
    const radial = new Cartesian3(
      right.x * Math.cos(angle) + up.x * Math.sin(angle),
      right.y * Math.cos(angle) + up.y * Math.sin(angle),
      right.z * Math.cos(angle) + up.z * Math.sin(angle),
    );
    const rayStart = new Cartesian3(
      definition.start.x + radial.x * definition.startRadiusM,
      definition.start.y + radial.y * definition.startRadiusM,
      definition.start.z + radial.z * definition.startRadiusM,
    );
    const theoreticalEnd = new Cartesian3(
      definition.end.x + radial.x * definition.endRadiusM,
      definition.end.y + radial.y * definition.endRadiusM,
      definition.end.z + radial.z * definition.endRadiusM,
    );
    const ray = Cartesian3.subtract(theoreticalEnd, rayStart, new Cartesian3());
    const theoreticalDistance = Cartesian3.magnitude(ray);
    if (!Number.isFinite(theoreticalDistance) || theoreticalDistance < 1e-6) return null;
    Cartesian3.divideByScalar(ray, theoreticalDistance, ray);

    let finalDistance = theoreticalDistance;
    if (definition.clipToEarth) {
      const earthHit = rayEllipsoidIntersectionDistance(rayStart, ray, UNREAL_EARTH_CLIP_INSET_M);
      if (earthHit !== null && earthHit > 0 && earthHit < theoreticalDistance) finalDistance = earthHit;
    }

    const actualEnd = new Cartesian3(
      rayStart.x + ray.x * finalDistance,
      rayStart.y + ray.y * finalDistance,
      rayStart.z + ray.z * finalDistance,
    );
    positions.push(rayStart.x, rayStart.y, rayStart.z);
    normals.push(radial.x, radial.y, radial.z);
    positions.push(actualEnd.x, actualEnd.y, actualEnd.z);
    normals.push(radial.x, radial.y, radial.z);
  }

  const centerStartIndex = (definition.segments + 1) * 2;
  positions.push(definition.start.x, definition.start.y, definition.start.z);
  normals.push(-axis.x, -axis.y, -axis.z);
  for (let i = 0; i < definition.segments; i += 1) {
    const base = i * 2;
    indices.push(
      base, base + 2, base + 1,
      base + 1, base + 2, base + 3,
      centerStartIndex, base + 2, base,
    );
  }

  return {
    positions: new Float64Array(positions),
    normals: new Float32Array(normals),
    indices: new Uint16Array(indices),
  };
}

/** Return the first positive ray distance to the WGS84 ellipsoid. */
function rayEllipsoidIntersectionDistance(
  origin: Cartesian3,
  direction: Cartesian3,
  insetM = 0,
): number | null {
  const a = WGS84_A_M - insetM;
  const b = WGS84_B_M - insetM;
  if (a <= 0 || b <= 0) return null;
  const ox = origin.x / a;
  const oy = origin.y / a;
  const oz = origin.z / b;
  const dx = direction.x / a;
  const dy = direction.y / a;
  const dz = direction.z / b;
  const qa = dx * dx + dy * dy + dz * dz;
  const qb = 2 * (ox * dx + oy * dy + oz * dz);
  const qc = ox * ox + oy * oy + oz * oz - 1;
  const discriminant = qb * qb - 4 * qa * qc;
  if (!(qa > 0) || discriminant < 0) return null;
  const root = Math.sqrt(Math.max(0, discriminant));
  const t0 = (-qb - root) / (2 * qa);
  const t1 = (-qb + root) / (2 * qa);
  if (t0 > 0) return t0;
  if (t1 > 0) return t1;
  return null;
}

/**
 * Sample rays throughout the physical shadow cross-section and intersect them
 * with WGS84. A local azimuthal-equidistant chart + convex hull turns the hit
 * cloud into a closed terrain polygon. Unlike connecting only the outer tangent
 * rays, this also handles partial footprints clipped by the Earth's limb.
 */
function createGroundFootprint(
  moonEcef: Cartesian3,
  sunToMoonDirection: Cartesian3,
  sunMoonDistanceM: number,
  sunRadiusM: number,
  moonRadiusM: number,
  kind: 'umbra' | 'penumbra',
): Cartesian3[] | null {
  const slopeNumerator = kind === 'umbra'
    ? sunRadiusM - moonRadiusM
    : sunRadiusM + moonRadiusM;
  const slope = slopeNumerator / sunMoonDistanceM;
  if (!Number.isFinite(slope) || slope <= 0) return null;

  let up = Cartesian3.UNIT_Z;
  if (Math.abs(Cartesian3.dot(sunToMoonDirection, up)) > 0.999) up = Cartesian3.UNIT_X;
  const right = Cartesian3.normalize(
    Cartesian3.cross(sunToMoonDirection, up, new Cartesian3()),
    new Cartesian3(),
  );
  up = Cartesian3.normalize(Cartesian3.cross(right, sunToMoonDirection, new Cartesian3()), new Cartesian3());

  const intersections: Cartesian3[] = [];
  for (let radialStep = 1; radialStep <= GROUND_PROJECTION_RADIAL_STEPS; radialStep += 1) {
    const fraction = radialStep / GROUND_PROJECTION_RADIAL_STEPS;
    for (let i = 0; i < GROUND_PROJECTION_SEGMENTS; i += 1) {
      const angle = (i / GROUND_PROJECTION_SEGMENTS) * Math.PI * 2;
      const radial = new Cartesian3(
        right.x * Math.cos(angle) + up.x * Math.sin(angle),
        right.y * Math.cos(angle) + up.y * Math.sin(angle),
        right.z * Math.cos(angle) + up.z * Math.sin(angle),
      );
      const rayStart = new Cartesian3(
        moonEcef.x + radial.x * moonRadiusM * fraction,
        moonEcef.y + radial.y * moonRadiusM * fraction,
        moonEcef.z + radial.z * moonRadiusM * fraction,
      );
      // Umbra rays converge toward the axis; penumbra rays diverge away from it.
      const signedSlope = (kind === 'umbra' ? -1 : 1) * slope * fraction;
      const rayDirection = new Cartesian3(
        sunToMoonDirection.x + radial.x * signedSlope,
        sunToMoonDirection.y + radial.y * signedSlope,
        sunToMoonDirection.z + radial.z * signedSlope,
      );
      Cartesian3.normalize(rayDirection, rayDirection);
      const hitDistance = rayEllipsoidIntersectionDistance(rayStart, rayDirection, 0);
      if (hitDistance === null || !Number.isFinite(hitDistance) || hitDistance <= 0) continue;
      const hit = new Cartesian3(
        rayStart.x + rayDirection.x * hitDistance,
        rayStart.y + rayDirection.y * hitDistance,
        rayStart.z + rayDirection.z * hitDistance,
      );
      if (finiteCartesian(hit)) intersections.push(hit);
    }
  }
  if (intersections.length < 24) return null;

  // Use the mean ECEF hit direction as the tangent-chart origin. The solar
  // shadow footprint is bounded to one visible Earth hemisphere, so the
  // azimuthal-equidistant projection remains well behaved for this purpose.
  const mean = new Cartesian3();
  for (const point of intersections) Cartesian3.add(mean, point, mean);
  Cartesian3.divideByScalar(mean, intersections.length, mean);
  const centre = Ellipsoid.WGS84.cartesianToCartographic(mean, new Cartographic());
  if (!centre || !Number.isFinite(centre.longitude) || !Number.isFinite(centre.latitude)) return null;

  type ProjectedPoint = { x: number; y: number; position: Cartesian3 };
  const earthMeanRadiusM = 6_371_008.8;
  const sinLat0 = Math.sin(centre.latitude);
  const cosLat0 = Math.cos(centre.latitude);
  const projected: ProjectedPoint[] = [];
  for (const position of intersections) {
    const cartographic = Ellipsoid.WGS84.cartesianToCartographic(position, new Cartographic());
    if (!cartographic) continue;
    const deltaLon = Math.atan2(
      Math.sin(cartographic.longitude - centre.longitude),
      Math.cos(cartographic.longitude - centre.longitude),
    );
    const sinLat = Math.sin(cartographic.latitude);
    const cosLat = Math.cos(cartographic.latitude);
    const cosCentral = clamp(
      sinLat0 * sinLat + cosLat0 * cosLat * Math.cos(deltaLon),
      -1,
      1,
    );
    const centralAngle = Math.acos(cosCentral);
    const sinCentral = Math.sin(centralAngle);
    const scale = centralAngle < 1e-8 ? 1 :
      sinCentral > 1e-8 ? centralAngle / sinCentral : centralAngle / 1e-8;
    const x = earthMeanRadiusM * scale * cosLat * Math.sin(deltaLon);
    const y = earthMeanRadiusM * scale * (
      cosLat0 * sinLat - sinLat0 * cosLat * Math.cos(deltaLon)
    );
    if (Number.isFinite(x) && Number.isFinite(y)) projected.push({ x, y, position });
  }
  if (projected.length < 12) return null;

  projected.sort((a, b) => a.x - b.x || a.y - b.y);
  const cross = (o: ProjectedPoint, a: ProjectedPoint, b: ProjectedPoint) =>
    (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
  const lower: ProjectedPoint[] = [];
  for (const point of projected) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], point) <= 0) lower.pop();
    lower.push(point);
  }
  const upper: ProjectedPoint[] = [];
  for (let i = projected.length - 1; i >= 0; i -= 1) {
    const point = projected[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], point) <= 0) upper.pop();
    upper.push(point);
  }
  lower.pop();
  upper.pop();
  const hull = [...lower, ...upper];
  if (hull.length < 3) return null;
  return hull.map((point) => point.position);
}

export class SolarEclipseShadowCones {
  private readonly viewer: Viewer;
  private conePrimitives: Primitive[] = [];
  private groundPrimitives: GroundPrimitive[] = [];
  private pendingGroundPrimitives: GroundPrimitive[] = [];
  private pendingGroundReadyHandler: (() => void) | null = null;
  private pendingGroundGeneration = 0;

  private showUmbraCone = false;
  private showPenumbraCone = false;
  private showUmbraGroundProjection = false;
  private showPenumbraGroundProjection = false;

  private latestSun: Cartesian3 | null = null;
  private latestMoon: Cartesian3 | null = null;
  private latestSunRadiusKm = 0;
  private latestMoonRadiusKm = 0;

  private lastConeSun: Cartesian3 | null = null;
  private lastConeMoon: Cartesian3 | null = null;
  private lastConeSunRadiusKm = 0;
  private lastConeMoonRadiusKm = 0;
  private lastConeBuildAt = 0;

  private lastGroundSun: Cartesian3 | null = null;
  private lastGroundMoon: Cartesian3 | null = null;
  private lastGroundSunRadiusKm = 0;
  private lastGroundMoonRadiusKm = 0;
  private lastGroundBuildAt = 0;

  private umbraColor = parseAppearanceColor(DEFAULT_UMBRA_CSS, 0.54, DEFAULT_UMBRA_CSS);
  private penumbraColor = parseAppearanceColor(DEFAULT_PENUMBRA_CSS, 0.17, DEFAULT_PENUMBRA_CSS);

  constructor(viewer: Viewer) {
    this.viewer = viewer;
  }

  setVisibility(showUmbra: boolean, showPenumbra: boolean): void {
    if (this.showUmbraCone === showUmbra && this.showPenumbraCone === showPenumbra) return;
    this.showUmbraCone = showUmbra;
    this.showPenumbraCone = showPenumbra;
    this.rebuildCones();
  }

  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean): void {
    if (this.showUmbraGroundProjection === showUmbra && this.showPenumbraGroundProjection === showPenumbra) return;
    this.showUmbraGroundProjection = showUmbra;
    this.showPenumbraGroundProjection = showPenumbra;
    this.rebuildGroundProjections();
  }

  setAppearance(settings: SolarShadowAppearance): void {
    const nextUmbra = parseAppearanceColor(settings.umbraColor, settings.umbraOpacity, DEFAULT_UMBRA_CSS);
    const nextPenumbra = parseAppearanceColor(settings.penumbraColor, settings.penumbraOpacity, DEFAULT_PENUMBRA_CSS);
    const changed = !Color.equals(this.umbraColor, nextUmbra) || !Color.equals(this.penumbraColor, nextPenumbra);
    if (!changed) return;
    this.umbraColor = nextUmbra;
    this.penumbraColor = nextPenumbra;
    this.rebuildCones();
    this.rebuildGroundProjections();
  }

  update(
    sunEcef: Cartesian3 | undefined,
    moonEcef: Cartesian3 | undefined,
    sunRadiusKm: number,
    moonRadiusKm: number,
  ): void {
    if (this.viewer.isDestroyed()) return;
    const anyVisible = this.showUmbraCone || this.showPenumbraCone ||
      this.showUmbraGroundProjection || this.showPenumbraGroundProjection;
    if (!anyVisible) return;
    if (!finiteCartesian(sunEcef) || !finiteCartesian(moonEcef)) {
      this.latestSun = null;
      this.latestMoon = null;
      this.removeConePrimitives();
      this.clearGroundPrimitives();
      this.lastConeSun = null;
      this.lastGroundSun = null;
      return;
    }

    this.latestSun = Cartesian3.clone(sunEcef, new Cartesian3());
    this.latestMoon = Cartesian3.clone(moonEcef, new Cartesian3());
    this.latestSunRadiusKm = Number.isFinite(sunRadiusKm) && sunRadiusKm > 0 ? sunRadiusKm : 695_700;
    this.latestMoonRadiusKm = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;
    const now = performance.now();

    if (this.showUmbraCone || this.showPenumbraCone) {
      const coneMoved = !this.lastConeSun || !this.lastConeMoon ||
        Cartesian3.distance(this.lastConeSun, this.latestSun) >= CONE_REBUILD_EPSILON_M ||
        Cartesian3.distance(this.lastConeMoon, this.latestMoon) >= CONE_REBUILD_EPSILON_M ||
        this.lastConeSunRadiusKm !== this.latestSunRadiusKm || this.lastConeMoonRadiusKm !== this.latestMoonRadiusKm;
      if (coneMoved && (this.lastConeBuildAt === 0 || now - this.lastConeBuildAt >= CONE_REBUILD_INTERVAL_MS)) {
        this.rebuildCones(now);
      }
    } else if (this.conePrimitives.length > 0) {
      this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
    }

    if (this.showUmbraGroundProjection || this.showPenumbraGroundProjection) {
      const groundMoved = !this.lastGroundSun || !this.lastGroundMoon ||
        Cartesian3.distance(this.lastGroundSun, this.latestSun) >= GROUND_REBUILD_EPSILON_M ||
        Cartesian3.distance(this.lastGroundMoon, this.latestMoon) >= GROUND_REBUILD_EPSILON_M ||
        this.lastGroundSunRadiusKm !== this.latestSunRadiusKm || this.lastGroundMoonRadiusKm !== this.latestMoonRadiusKm;
      // Do not cancel an in-flight terrain classification: let the newest
      // footprint finish, then refresh it at a bounded cadence.
      if (groundMoved && this.pendingGroundPrimitives.length === 0 &&
          (this.lastGroundBuildAt === 0 || now - this.lastGroundBuildAt >= GROUND_REBUILD_INTERVAL_MS)) {
        this.rebuildGroundProjections(now);
      }
    } else if (this.groundPrimitives.length > 0 || this.pendingGroundPrimitives.length > 0) {
      this.clearGroundPrimitives();
      this.lastGroundSun = null;
      this.lastGroundMoon = null;
    }
  }

  clear(): void {
    this.removeConePrimitives();
    this.clearGroundPrimitives();
    this.latestSun = null;
    this.latestMoon = null;
    this.lastConeSun = null;
    this.lastConeMoon = null;
    this.lastGroundSun = null;
    this.lastGroundMoon = null;
    this.lastConeBuildAt = 0;
    this.lastGroundBuildAt = 0;
  }

  destroy(): void {
    this.clear();
  }

  private rebuildCones(now = performance.now()): void {
    this.removeConePrimitives();
    if (this.viewer.isDestroyed() || !this.latestSun || !this.latestMoon ||
        (!this.showUmbraCone && !this.showPenumbraCone)) {
      this.lastConeSun = null;
      this.lastConeMoon = null;
      return;
    }

    const sunToMoon = Cartesian3.subtract(this.latestMoon, this.latestSun, new Cartesian3());
    const sunMoonDistance = Cartesian3.magnitude(sunToMoon);
    if (!Number.isFinite(sunMoonDistance) || sunMoonDistance < 1) return;
    const direction = Cartesian3.normalize(sunToMoon, sunToMoon);
    const sunRadiusM = this.latestSunRadiusKm * 1000;
    const moonRadiusM = this.latestMoonRadiusKm * 1000;
    if (sunRadiusM <= moonRadiusM) return;

    const earthAxisHit = rayEllipsoidIntersectionDistance(this.latestMoon, direction, 0);
    const distanceToEarthCentrePlane = -(
      this.latestMoon.x * direction.x + this.latestMoon.y * direction.y + this.latestMoon.z * direction.z
    );

    const umbraLengthM = (moonRadiusM * sunMoonDistance) / (sunRadiusM - moonRadiusM);
    const umbraTip = new Cartesian3(
      this.latestMoon.x + direction.x * umbraLengthM,
      this.latestMoon.y + direction.y * umbraLengthM,
      this.latestMoon.z + direction.z * umbraLengthM,
    );

    if (this.showUmbraCone && this.umbraColor.alpha > 0) {
      this.addCone({
        start: this.latestMoon,
        end: umbraTip,
        startRadiusM: moonRadiusM,
        endRadiusM: 0,
        segments: 64,
        clipToEarth: true,
        color: this.umbraColor,
      });

      // Antumbra is the continuation of the central shadow beyond the umbral apex.
      if (earthAxisHit !== null && umbraLengthM < earthAxisHit) {
        const antumbraEndFromMoon = distanceToEarthCentrePlane + ANTUMBRA_EXTRA_BEYOND_EARTH_M;
        const antumbraLengthM = antumbraEndFromMoon - umbraLengthM;
        if (antumbraLengthM > 1) {
          const antumbraEnd = new Cartesian3(
            this.latestMoon.x + direction.x * antumbraEndFromMoon,
            this.latestMoon.y + direction.y * antumbraEndFromMoon,
            this.latestMoon.z + direction.z * antumbraEndFromMoon,
          );
          const antumbraEndRadiusM = antumbraLengthM * (moonRadiusM / umbraLengthM);
          this.addCone({
            start: umbraTip,
            end: antumbraEnd,
            startRadiusM: 0,
            endRadiusM: antumbraEndRadiusM,
            segments: 64,
            clipToEarth: true,
            color: withScaledAlpha(this.umbraColor, 0.76),
          });
        }
      }
    }

    if (this.showPenumbraCone && this.penumbraColor.alpha > 0) {
      const penumbraVirtualLengthM = (moonRadiusM * sunMoonDistance) / (sunRadiusM + moonRadiusM);
      let penumbraLengthM: number;
      if (distanceToEarthCentrePlane > 0) {
        penumbraLengthM = distanceToEarthCentrePlane + (earthAxisHit !== null ? WGS84_A_M * 0.5 : WGS84_A_M);
      } else {
        penumbraLengthM = PENUMBRA_FAR_LENGTH_M;
      }
      penumbraLengthM = Math.max(1, penumbraLengthM);
      const penumbraEndRadiusM = moonRadiusM *
        ((penumbraVirtualLengthM + penumbraLengthM) / penumbraVirtualLengthM);
      const penumbraEnd = new Cartesian3(
        this.latestMoon.x + direction.x * penumbraLengthM,
        this.latestMoon.y + direction.y * penumbraLengthM,
        this.latestMoon.z + direction.z * penumbraLengthM,
      );
      this.addCone({
        start: this.latestMoon,
        end: penumbraEnd,
        startRadiusM: moonRadiusM,
        endRadiusM: penumbraEndRadiusM,
        segments: 64,
        // Stop the volume at the Earth rather than drawing it through the globe.
        clipToEarth: true,
        color: this.penumbraColor,
      });
    }

    this.lastConeSun = Cartesian3.clone(this.latestSun, new Cartesian3());
    this.lastConeMoon = Cartesian3.clone(this.latestMoon, new Cartesian3());
    this.lastConeSunRadiusKm = this.latestSunRadiusKm;
    this.lastConeMoonRadiusKm = this.latestMoonRadiusKm;
    this.lastConeBuildAt = now;
    this.viewer.scene.requestRender();
  }

  private rebuildGroundProjections(now = performance.now()): void {
    if (this.viewer.isDestroyed()) return;
    if (!this.latestSun || !this.latestMoon ||
        (!this.showUmbraGroundProjection && !this.showPenumbraGroundProjection)) {
      this.clearGroundPrimitives();
      this.lastGroundSun = null;
      this.lastGroundMoon = null;
      return;
    }

    const sunToMoon = Cartesian3.subtract(this.latestMoon, this.latestSun, new Cartesian3());
    const sunMoonDistance = Cartesian3.magnitude(sunToMoon);
    if (!Number.isFinite(sunMoonDistance) || sunMoonDistance < 1) {
      this.clearGroundPrimitives();
      this.lastGroundSun = null;
      this.lastGroundMoon = null;
      return;
    }
    const direction = Cartesian3.normalize(sunToMoon, sunToMoon);
    const sunRadiusM = this.latestSunRadiusKm * 1000;
    const moonRadiusM = this.latestMoonRadiusKm * 1000;
    if (sunRadiusM <= moonRadiusM) {
      this.clearGroundPrimitives();
      this.lastGroundSun = null;
      this.lastGroundMoon = null;
      return;
    }

    const next: GroundPrimitive[] = [];
    if (this.showUmbraGroundProjection && this.umbraColor.alpha > 0) {
      const footprint = createGroundFootprint(
        this.latestMoon, direction, sunMoonDistance, sunRadiusM, moonRadiusM, 'umbra',
      );
      if (footprint) {
        const primitive = this.createGroundPrimitive(footprint, this.umbraColor);
        if (primitive) next.push(primitive);
      }
    }
    if (this.showPenumbraGroundProjection && this.penumbraColor.alpha > 0) {
      const footprint = createGroundFootprint(
        this.latestMoon, direction, sunMoonDistance, sunRadiusM, moonRadiusM, 'penumbra',
      );
      if (footprint) {
        const primitive = this.createGroundPrimitive(footprint, this.penumbraColor);
        if (primitive) next.push(primitive);
      }
    }

    this.replaceGroundPrimitives(next);
    this.lastGroundSun = Cartesian3.clone(this.latestSun, new Cartesian3());
    this.lastGroundMoon = Cartesian3.clone(this.latestMoon, new Cartesian3());
    this.lastGroundSunRadiusKm = this.latestSunRadiusKm;
    this.lastGroundMoonRadiusKm = this.latestMoonRadiusKm;
    this.lastGroundBuildAt = now;
    this.viewer.scene.requestRender();
  }

  private createGroundPrimitive(positions: Cartesian3[], color: Color): GroundPrimitive | null {
    if (positions.length < 32 || this.viewer.isDestroyed()) return null;
    try {
      const geometry = new PolygonGeometry({
        polygonHierarchy: new PolygonHierarchy(positions),
        ellipsoid: Ellipsoid.WGS84,
        vertexFormat: PerInstanceColorAppearance.FLAT_VERTEX_FORMAT,
        granularity: GROUND_PROJECTION_GRANULARITY,
        arcType: ArcType.GEODESIC,
      });
      const instance = new GeometryInstance({
        geometry,
        attributes: { color: ColorGeometryInstanceAttribute.fromColor(color) },
      });
      const primitive = new GroundPrimitive({
        geometryInstances: instance,
        appearance: new PerInstanceColorAppearance({ flat: true, translucent: true }),
        classificationType: ClassificationType.TERRAIN,
        asynchronous: true,
        allowPicking: false,
        releaseGeometryInstances: true,
      });
      this.viewer.scene.primitives.add(primitive);
      return primitive;
    } catch (error) {
      console.warn('[Solar shadows] Could not create terrain ground projection:', error);
      return null;
    }
  }

  private replaceGroundPrimitives(next: GroundPrimitive[]): void {
    this.cancelPendingGroundPrimitives();
    if (next.length === 0) {
      this.removeGroundPrimitiveList(this.groundPrimitives);
      this.groundPrimitives = [];
      return;
    }

    const generation = this.pendingGroundGeneration;
    this.pendingGroundPrimitives = next;
    const checkReady = () => {
      if (this.viewer.isDestroyed() || generation !== this.pendingGroundGeneration) return;
      if (!next.every((primitive) => primitive.ready)) return;
      this.removeGroundPrimitiveList(this.groundPrimitives);
      this.groundPrimitives = next;
      this.pendingGroundPrimitives = [];
      this.viewer.scene.postRender.removeEventListener(checkReady);
      if (this.pendingGroundReadyHandler === checkReady) this.pendingGroundReadyHandler = null;
      this.viewer.scene.requestRender();
    };
    this.pendingGroundReadyHandler = checkReady;
    this.viewer.scene.postRender.addEventListener(checkReady);
  }

  private cancelPendingGroundPrimitives(): void {
    this.pendingGroundGeneration += 1;
    if (this.pendingGroundReadyHandler && !this.viewer.isDestroyed()) {
      this.viewer.scene.postRender.removeEventListener(this.pendingGroundReadyHandler);
    }
    this.pendingGroundReadyHandler = null;
    this.removeGroundPrimitiveList(this.pendingGroundPrimitives);
    this.pendingGroundPrimitives = [];
  }

  private clearGroundPrimitives(): void {
    this.cancelPendingGroundPrimitives();
    this.removeGroundPrimitiveList(this.groundPrimitives);
    this.groundPrimitives = [];
  }

  private removeGroundPrimitiveList(primitives: GroundPrimitive[]): void {
    if (this.viewer.isDestroyed()) return;
    for (const primitive of primitives) {
      if (!primitive.isDestroyed()) this.viewer.scene.primitives.remove(primitive);
    }
  }

  private addCone(definition: ConeDefinition): void {
    const mesh = addConeGeometry(definition);
    if (!mesh || this.viewer.isDestroyed()) return;
    const vertexCount = mesh.positions.length / 3;
    const stValues = new Float32Array(vertexCount * 2);
    const tangentValues = new Float32Array(vertexCount * 3);
    const bitangentValues = new Float32Array(vertexCount * 3);
    const colorValues = new Float32Array(vertexCount * 4);
    for (let i = 0; i < vertexCount; i += 1) {
      tangentValues[i * 3] = 1;
      bitangentValues[i * 3 + 1] = 1;
      colorValues[i * 4] = 1;
      colorValues[i * 4 + 1] = 1;
      colorValues[i * 4 + 2] = 1;
      colorValues[i * 4 + 3] = 1;
    }

    const geometry = new Geometry({
      attributes: {
        position: new GeometryAttribute({ componentDatatype: ComponentDatatype.DOUBLE, componentsPerAttribute: 3, values: mesh.positions }),
        normal: new GeometryAttribute({ componentDatatype: ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: mesh.normals }),
        st: new GeometryAttribute({ componentDatatype: ComponentDatatype.FLOAT, componentsPerAttribute: 2, values: stValues }),
        bitangent: new GeometryAttribute({ componentDatatype: ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: bitangentValues }),
        tangent: new GeometryAttribute({ componentDatatype: ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: tangentValues }),
        color: new GeometryAttribute({ componentDatatype: ComponentDatatype.FLOAT, componentsPerAttribute: 4, values: colorValues }),
      },
      indices: mesh.indices,
      primitiveType: PrimitiveType.TRIANGLES,
      boundingSphere: BoundingSphere.fromVertices(mesh.positions),
    });

    const instance = new GeometryInstance({
      geometry,
      attributes: { color: ColorGeometryInstanceAttribute.fromColor(definition.color) },
    });
    const primitive = new Primitive({
      geometryInstances: instance,
      appearance: new PerInstanceColorAppearance({
        flat: true,
        translucent: true,
        closed: false,
        renderState: { depthTest: { enabled: true }, depthMask: false },
      }),
      asynchronous: false,
      allowPicking: false,
      cull: false,
      releaseGeometryInstances: true,
    });
    this.viewer.scene.primitives.add(primitive);
    this.conePrimitives.push(primitive);
  }

  private removeConePrimitives(): void {
    if (this.viewer.isDestroyed()) {
      this.conePrimitives = [];
      return;
    }
    for (const primitive of this.conePrimitives) {
      if (!primitive.isDestroyed()) this.viewer.scene.primitives.remove(primitive);
    }
    this.conePrimitives = [];
  }
}
'''


def patch_app(source: str) -> str:
    if MARKER in source:
        return source

    # Settings schema and defaults. These four values are stored alongside the
    # simulator's existing browser preferences and migrate automatically.
    source = replace_once(
        source,
        "  startAltitudeOffset: number;\n};",
        "  startAltitudeOffset: number;\n  umbraShadowColor: string;\n  umbraShadowOpacity: number;\n  penumbraShadowColor: string;\n  penumbraShadowOpacity: number;\n};",
        "Add shadow style fields to SimulatorSettings",
    )
    source = replace_once(
        source,
        "  startAltitudeOffset: DRONE_START_REFERENCE_OFFSET_M,\n};",
        "  startAltitudeOffset: DRONE_START_REFERENCE_OFFSET_M,\n  umbraShadowColor: '#080D19',\n  umbraShadowOpacity: 0.54,\n  penumbraShadowColor: '#33291B',\n  penumbraShadowOpacity: 0.17,\n};",
        "Add default shadow colours and opacity",
    )
    source = replace_once(
        source,
        "function normalizeSimulatorSettings(input: Partial<SimulatorSettings> | null | undefined): SimulatorSettings {",
        "function normalizeHexColor(raw: unknown, fallback: string): string {\n  return typeof raw === 'string' && /^#[0-9a-f]{6}$/i.test(raw) ? raw.toUpperCase() : fallback;\n}\n\nfunction normalizeSimulatorSettings(input: Partial<SimulatorSettings> | null | undefined): SimulatorSettings {",
        "Add hex colour validator",
    )
    source = replace_once(
        source,
        "    startAltitudeOffset: clampNumber(value.startAltitudeOffset, DEFAULT_SIMULATOR_SETTINGS.startAltitudeOffset, 0.6, 12000),\n  };",
        "    startAltitudeOffset: clampNumber(value.startAltitudeOffset, DEFAULT_SIMULATOR_SETTINGS.startAltitudeOffset, 0.6, 12000),\n    umbraShadowColor: normalizeHexColor(value.umbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.umbraShadowColor),\n    umbraShadowOpacity: clampNumber(value.umbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.umbraShadowOpacity, 0, 1),\n    penumbraShadowColor: normalizeHexColor(value.penumbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.penumbraShadowColor),\n    penumbraShadowOpacity: clampNumber(value.penumbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.penumbraShadowOpacity, 0, 1),\n  };",
        "Normalize shadow colour and opacity settings",
    )

    # Independent visibility state for the 2D terrain projections.
    source = replace_once(
        source,
        "  const showUmbraConeRef = useRef(false);\n  const showPenumbraConeRef = useRef(false);",
        "  const showUmbraConeRef = useRef(false);\n  const showPenumbraConeRef = useRef(false);\n  const showUmbraGroundProjectionRef = useRef(false);\n  const showPenumbraGroundProjectionRef = useRef(false);",
        "Add ground projection refs",
    )
    source = replace_once(
        source,
        "  const [showUmbraCone, setShowUmbraCone] = useState(false);\n  const [showPenumbraCone, setShowPenumbraCone] = useState(false);",
        "  const [showUmbraCone, setShowUmbraCone] = useState(false);\n  const [showPenumbraCone, setShowPenumbraCone] = useState(false);\n  const [showUmbraGroundProjection, setShowUmbraGroundProjection] = useState(false);\n  const [showPenumbraGroundProjection, setShowPenumbraGroundProjection] = useState(false);",
        "Add ground projection React state",
    )

    source = replace_once(
        source,
        "      solarEclipseShadowRef.current = new SolarEclipseShadowCones(viewer);\n      solarEclipseShadowRef.current.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current);",
        "      solarEclipseShadowRef.current = new SolarEclipseShadowCones(viewer);\n      solarEclipseShadowRef.current.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current);\n      solarEclipseShadowRef.current.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, showPenumbraGroundProjectionRef.current);\n      solarEclipseShadowRef.current.setAppearance({\n        umbraColor: startupSettings.umbraShadowColor,\n        umbraOpacity: startupSettings.umbraShadowOpacity,\n        penumbraColor: startupSettings.penumbraShadowColor,\n        penumbraOpacity: startupSettings.penumbraShadowOpacity,\n      });",
        "Initialize cone and ground projection renderer",
    )

    source = replace_once(
        source,
        "    simulatorSettingsRef.current = next;\n    mouseSensitivityRef.current = next.mouseSensitivity;\n    setSimulatorSettings(next);\n    setSettingsDraft(next);",
        "    simulatorSettingsRef.current = next;\n    mouseSensitivityRef.current = next.mouseSensitivity;\n    setSimulatorSettings(next);\n    setSettingsDraft(next);\n    solarEclipseShadowRef.current?.setAppearance({\n      umbraColor: next.umbraShadowColor,\n      umbraOpacity: next.umbraShadowOpacity,\n      penumbraColor: next.penumbraShadowColor,\n      penumbraOpacity: next.penumbraShadowOpacity,\n    });",
        "Apply shadow visual settings to the live renderer",
    )

    # Replace the old placeholder in Settings with working colour and opacity controls.
    old_settings_placeholder = '''              <section id="help-anchor-shadows" data-help-section="shadows" className="simulator-settings-section simulator-settings-unavailable">
                <div className="simulator-settings-section-title"><span>05</span><h3>UMBRA / PENUMBRA &amp; GROUND PROJECTION</h3></div>
                <p>The current browser frontend does not yet create the Unreal umbra/penumbra cone meshes or the 2D ground-projection geometry. Therefore this panel does not expose colour or visibility sliders that would only change saved values without changing the 3D scene. Those controls can be enabled after the shadow renderer itself is ported to Cesium.</p>
              </section>'''
    new_settings = '''              <section id="help-anchor-shadows" data-help-section="shadows" className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>05</span><h3>UMBRA / PENUMBRA &amp; GROUND PROJECTION</h3></div>
                <p className="simulator-settings-hint">These appearance settings apply to both the 3D shadow volumes and their independent terrain-clamped 2D footprints. Changes take effect when you press APPLY SETTINGS.</p>
                <div className="shadow-style-settings">
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>UMBRA / ANTUMBRA</strong><small>Central shadow · 3D volume + ground footprint</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-umbra-shadow-color">COLOUR</label><input id="settings-umbra-shadow-color" type="color" value={settingsDraft.umbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, umbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.umbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-umbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.umbraShadowOpacity * 100)}%</strong></label><input id="settings-umbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.umbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, umbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>PENUMBRA</strong><small>Outer shadow · 3D volume + ground footprint</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-penumbra-shadow-color">COLOUR</label><input id="settings-penumbra-shadow-color" type="color" value={settingsDraft.penumbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, penumbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.penumbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-penumbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.penumbraShadowOpacity * 100)}%</strong></label><input id="settings-penumbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.penumbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, penumbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                </div>
                <p className="simulator-settings-hint">Ground footprints are classified on Cesium World Terrain only. If the complete cone boundary does not intersect the WGS84 ellipsoid, no closed ground footprint is drawn for that shadow.</p>
              </section>'''
    source = replace_once(source, old_settings_placeholder, new_settings, "Replace unavailable shadow settings placeholder")

    # Add independent ground projection switches after the 3D cone switches.
    old_overlay_note = '''          <div className="solar-shadow-note">
            Physical ECEF positions · DE440 radii · WGS84 ray/ellipsoid clipping.
            The volumes follow the simulation clock and are independent of the camera-relative Sun/Moon models.
          </div>'''
    new_overlay_controls = '''          <div className="solar-shadow-section-title">GROUND PROJECTIONS · INDEPENDENT TERRAIN LAYERS</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Umbra / Antumbra on Ground (2D)</strong>
              <small>Central shadow footprint, draped over World Terrain; independent of the 3D umbra cone.</small>
            </span>
            <input type="checkbox" checked={showUmbraGroundProjection} onChange={(event) => {
              const enabled = event.target.checked;
              showUmbraGroundProjectionRef.current = enabled;
              setShowUmbraGroundProjection(enabled);
              solarEclipseShadowRef.current?.setGroundProjectionVisibility(enabled, showPenumbraGroundProjectionRef.current);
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
              solarEclipseShadowRef.current?.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, enabled);
            }}/>
          </label>
          <div className="solar-shadow-note">
            3D volumes and 2D ground footprints have independent visibility. Ground footprints use the physical tangent rays from the DE440 Sun/Moon positions, intersect WGS84, then classify only terrain so the colours follow slopes and valleys rather than floating above the ground.
          </div>'''
    source = replace_once(source, old_overlay_note, new_overlay_controls, "Add independent ground projection toggles")

    source = source.replace(
        "// SOLAR_ECLIPSE_SHADOW_CONES_V1",
        "// SOLAR_ECLIPSE_SHADOW_CONES_V1\n// " + MARKER,
        1,
    )
    return source


def patch_settings_css(source: str) -> str:
    if MARKER in source:
        return source
    source += '''\n\n/* ''' + MARKER + ''' · appearance controls for physical shadow volumes and terrain footprints. */
.shadow-style-settings { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.shadow-style-card { min-width: 0; padding: 11px; border: 1px solid rgba(177,191,215,.18); border-radius: 5px; background: rgba(5,13,25,.26); }
.shadow-style-card-title { display: flex; flex-direction: column; gap: 3px; margin-bottom: 8px; }
.shadow-style-card-title strong { color: #edf5fc; font-size: 10px; font-weight: 900; letter-spacing: .06em; }
.shadow-style-card-title small { color: #aeb8c9; font-size: 9px; line-height: 1.35; }
.shadow-style-color-row { display: grid; grid-template-columns: 1fr 42px auto; align-items: center; gap: 8px; min-height: 36px; border-bottom: 1px solid rgba(177,191,215,.10); }
.shadow-style-color-row label { color: #dce5f0; font-size: 9px; font-weight: 800; letter-spacing: .07em; }
.shadow-style-color-row input[type="color"] { width: 40px; height: 27px; padding: 2px; border: 1px solid rgba(177,191,215,.3); border-radius: 4px; background: #394457; cursor: pointer; }
.shadow-style-color-row output { color: #a9bad0; font: 9px ui-monospace,monospace; }
.shadow-style-card .simulator-settings-slider-row { padding-top: 9px; border-bottom: 0; }
.shadow-style-card .simulator-settings-slider-row > label { font-size: 10px; }
.shadow-style-card .simulator-settings-slider-row strong { color: #9ee3a8; }
@media (max-width: 560px) { .shadow-style-settings { grid-template-columns: 1fr; } }
'''
    return source


def main() -> int:
    for path in (APP_PATH, CONE_PATH, SETTINGS_CSS_PATH):
        if not path.is_file():
            print(f"INSTALL FAILED: Required file not found: {path}")
            return 2

    app_source = APP_PATH.read_text(encoding="utf-8")
    cone_source = CONE_PATH.read_text(encoding="utf-8")
    css_source = SETTINGS_CSS_PATH.read_text(encoding="utf-8")

    if MARKER in app_source and MARKER in cone_source and MARKER in css_source:
        print("Solar shadow ground projections and style controls are already installed.")
        print("No files were changed.")
        return 0

    try:
        new_app = patch_app(app_source)
        new_css = patch_settings_css(css_source)
    except Exception as error:
        print(f"INSTALL FAILED: {error}")
        print("No project files were changed. The source layout may differ from the supported Git version.")
        return 3

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = ROOT / ".solar-shadow-projection-backups" / stamp
    backups = [backup(APP_PATH, backup_dir, stamp), backup(CONE_PATH, backup_dir, stamp), backup(SETTINGS_CSS_PATH, backup_dir, stamp)]

    try:
        # Write complete files only after all anchor checks and backups succeeded.
        CONE_PATH.write_text(MODULE_SOURCE, encoding="utf-8")
        APP_PATH.write_text(new_app, encoding="utf-8")
        SETTINGS_CSS_PATH.write_text(new_css, encoding="utf-8")
    except Exception as error:
        print(f"INSTALL FAILED WHILE WRITING: {error}")
        print("Restoring backups…")
        for original, saved in zip((APP_PATH, CONE_PATH, SETTINGS_CSS_PATH), backups):
            if saved.exists():
                shutil.copy2(saved, original)
        return 4

    print("Solar shadow renderer installed successfully.")
    print("Added:")
    print("  - Independent Umbra / Antumbra and Penumbra 3D cone controls")
    print("  - Independent Umbra / Antumbra and Penumbra terrain-ground projection controls")
    print("  - WGS84 tangent-ray footprint intersection, draped on Cesium World Terrain")
    print("  - Terrain-only classification (does not paint building roofs)")
    print("  - Umbra and penumbra colour + opacity controls in Settings")
    print("  - Persisted settings through the existing simulator preferences")
    print("  - Bounded geometry rebuild cadence and asynchronous ground replacement")
    print("Backups:")
    for saved in backups:
        print(f"  {saved.relative_to(ROOT)}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
