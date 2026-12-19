#!/usr/bin/env python3
"""Replace oversized Sun/Moon ellipsoid proxies with correctly-sized textured sky discs.

Run from eclipse-web-starter/frontend:
    python3 refine_sun_moon_realistic_discs_v3.py

Keeps DE440 physical positions and the existing eclipse-optics effects. The Sun/Moon
are rendered as texture-mapped, screen-space angular discs so their apparent sizes
come directly from the ephemeris and cannot be distorted by the camera-anchor proxy.
During any solar-disc overlap, the Moon becomes a fully opaque black silhouette.
"""
from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path

MARKER = "REALISTIC_SUN_MOON_ANGULAR_DISCS_V3"

DISC_MODULE = r'''import {
  BillboardCollection,
  Cartesian3,
  HorizontalOrigin,
  VerticalOrigin,
  type Camera,
  type Viewer,
} from 'cesium';

// REALISTIC_SUN_MOON_ANGULAR_DISCS_V3
const SUN_TEXTURE_URL = '/textures/planets/Sun.jpg';
const MOON_TEXTURE_URL = '/textures/planets/Moon.jpg';
const DISC_TEXTURE_SIZE = 512;
const SOLAR_PROXY_DEPTH_OFFSET_M = 250_000;
const PI = Math.PI;
const TWO_PI = PI * 2;

export type CelestialDiscFrame = {
  camera: Camera;
  cameraPositionEcef: Cartesian3;
  observerPositionEcef: Cartesian3;
  sunEcef: Cartesian3;
  moonEcef: Cartesian3;
  sunAngularDiameterDeg: number;
  moonAngularDiameterDeg: number;
  visualDistanceM: number;
};

type DiscBillboard = ReturnType<BillboardCollection['add']>;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function makeFallbackDisc(base: string, highlight: string): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_TEXTURE_SIZE;
  canvas.height = DISC_TEXTURE_SIZE;
  const ctx = canvas.getContext('2d');
  if (!ctx) return canvas;
  const c = DISC_TEXTURE_SIZE / 2;
  const gradient = ctx.createRadialGradient(c * 0.42, c * 0.38, c * 0.03, c, c, c);
  gradient.addColorStop(0, highlight);
  gradient.addColorStop(0.82, base);
  gradient.addColorStop(1, base);
  ctx.fillStyle = gradient;
  ctx.beginPath();
  ctx.arc(c, c, c - 1, 0, TWO_PI);
  ctx.fill();
  return canvas;
}

/** Draw only the portion of the black lunar silhouette that overlaps the solar photosphere.
 * The non-overlapping part of the Moon is transparent, so the image reads as a clean
 * solar bite/crescent rather than a second grey or black sphere on the sky.
 */
function makeMoonSolarOverlapMask(
  relativeSunX: number,
  relativeSunY: number,
  sunRadiusPixels: number,
  moonRadiusPixels: number,
): HTMLCanvasElement {
  const size = DISC_TEXTURE_SIZE;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext('2d');
  if (!context) return canvas;
  const output = context.createImageData(size, size);
  const pixels = output.data;
  const centre = (size - 1) * 0.5;
  const inverseRadius = 1 / centre;
  const aa = Math.max(0.75, moonRadiusPixels / centre);

  for (let py = 0; py < size; py += 1) {
    const ny = (centre - py) * inverseRadius;
    for (let px = 0; px < size; px += 1) {
      const nx = (px - centre) * inverseRadius;
      const r2 = nx * nx + ny * ny;
      if (r2 > 1.02) continue;
      const localX = nx * moonRadiusPixels;
      const localY = ny * moonRadiusPixels;
      const distanceFromSunCentre = Math.hypot(relativeSunX - localX, relativeSunY - localY);
      const sunEdgeAlpha = clamp((sunRadiusPixels + 0.5 - distanceFromSunCentre) / aa, 0, 1);
      const moonEdgeAlpha = clamp((moonRadiusPixels + 0.5 - Math.sqrt(r2) * moonRadiusPixels) / aa, 0, 1);
      const alpha = Math.round(255 * sunEdgeAlpha * moonEdgeAlpha);
      if (alpha <= 0) continue;
      const index = (py * size + px) * 4;
      pixels[index] = 1;
      pixels[index + 1] = 2;
      pixels[index + 2] = 5;
      pixels[index + 3] = alpha;
    }
  }
  context.putImageData(output, 0, 0);
  return canvas;
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.decoding = 'async';
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error(`Could not load celestial texture: ${url}`));
    image.src = url;
  });
}

/** Project an equirectangular map onto the visible hemisphere of a circular sky disc. */
function projectEquirectangularToDisc(source: HTMLImageElement): HTMLCanvasElement {
  const size = DISC_TEXTURE_SIZE;
  const sourceCanvas = document.createElement('canvas');
  sourceCanvas.width = source.naturalWidth || source.width;
  sourceCanvas.height = source.naturalHeight || source.height;
  const sourceContext = sourceCanvas.getContext('2d', { willReadFrequently: true });
  if (!sourceContext) throw new Error('Could not create source texture canvas.');
  sourceContext.drawImage(source, 0, 0, sourceCanvas.width, sourceCanvas.height);
  const sourcePixels = sourceContext.getImageData(0, 0, sourceCanvas.width, sourceCanvas.height);
  const sw = sourcePixels.width;
  const sh = sourcePixels.height;
  const src = sourcePixels.data;

  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create projected texture canvas.');
  const output = context.createImageData(size, size);
  const dst = output.data;
  const centre = (size - 1) * 0.5;
  const invRadius = 1 / centre;

  for (let py = 0; py < size; py += 1) {
    const ny = (centre - py) * invRadius;
    for (let px = 0; px < size; px += 1) {
      const nx = (px - centre) * invRadius;
      const r2 = nx * nx + ny * ny;
      if (r2 > 1) continue;
      const nz = Math.sqrt(Math.max(0, 1 - r2));
      const longitude = Math.atan2(nx, nz);
      const latitude = Math.asin(clamp(ny, -1, 1));
      const u = ((longitude / TWO_PI + 0.5) * sw) % sw;
      const v = clamp((0.5 - latitude / PI) * (sh - 1), 0, sh - 1);
      const x0 = Math.floor(u) % sw;
      const x1 = (x0 + 1) % sw;
      const y0 = Math.floor(v);
      const y1 = Math.min(sh - 1, y0 + 1);
      const tx = u - Math.floor(u);
      const ty = v - y0;
      const i00 = (y0 * sw + x0) * 4;
      const i10 = (y0 * sw + x1) * 4;
      const i01 = (y1 * sw + x0) * 4;
      const i11 = (y1 * sw + x1) * 4;
      const out = (py * size + px) * 4;
      for (let channel = 0; channel < 3; channel += 1) {
        const top = src[i00 + channel] * (1 - tx) + src[i10 + channel] * tx;
        const bottom = src[i01 + channel] * (1 - tx) + src[i11 + channel] * tx;
        dst[out + channel] = Math.round(top * (1 - ty) + bottom * ty);
      }
      dst[out + 3] = 255;
    }
  }
  context.putImageData(output, 0, 0);
  return canvas;
}

/** Build a phase-correct lunar texture in the current camera-facing disc plane. */
function projectLitMoonDisc(
  source: HTMLImageElement,
  camera: Camera,
  moonToSun: Cartesian3,
): HTMLCanvasElement {
  const canvas = projectEquirectangularToDisc(source);
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) return canvas;
  const image = context.getImageData(0, 0, canvas.width, canvas.height);
  const pixels = image.data;
  const size = canvas.width;
  const centre = (size - 1) * 0.5;
  const invRadius = 1 / centre;
  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  const towardCamera = Cartesian3.negate(camera.directionWC, new Cartesian3());
  Cartesian3.normalize(towardCamera, towardCamera);
  const light = Cartesian3.normalize(Cartesian3.clone(moonToSun), new Cartesian3());
  const lx = Cartesian3.dot(right, light);
  const ly = Cartesian3.dot(up, light);
  const lz = Cartesian3.dot(towardCamera, light);

  for (let py = 0; py < size; py += 1) {
    const ny = (centre - py) * invRadius;
    for (let px = 0; px < size; px += 1) {
      const nx = (px - centre) * invRadius;
      const r2 = nx * nx + ny * ny;
      if (r2 > 1) continue;
      const nz = Math.sqrt(Math.max(0, 1 - r2));
      const normalDotLight = nx * lx + ny * ly + nz * lz;
      const diffuse = Math.max(0, normalDotLight);
      // A restrained earthshine floor keeps the dark side visible outside eclipses.
      const illumination = 0.035 + 0.965 * Math.pow(diffuse, 0.78);
      const index = (py * size + px) * 4;
      pixels[index] = Math.round(pixels[index] * illumination);
      pixels[index + 1] = Math.round(pixels[index + 1] * illumination);
      pixels[index + 2] = Math.round(pixels[index + 2] * illumination);
    }
  }
  context.putImageData(image, 0, 0);
  return canvas;
}

function circleOverlapArea(r1: number, r2: number, separation: number): number {
  if (separation >= r1 + r2) return 0;
  if (separation <= Math.abs(r1 - r2)) {
    const radius = Math.min(r1, r2);
    return PI * radius * radius;
  }
  const d = Math.max(separation, 1e-12);
  const x1 = (d * d + r1 * r1 - r2 * r2) / (2 * d);
  const x2 = d - x1;
  const h = Math.sqrt(Math.max(0, r1 * r1 - x1 * x1));
  return Math.max(0, r1 * r1 * Math.atan2(h, x1) + r2 * r2 * Math.atan2(h, x2) - d * h);
}

function focalLengthPixels(camera: Camera, viewer: Viewer): number {
  const frustum = camera.frustum as unknown as { fov?: number; aspectRatio?: number };
  const aspect = frustum.aspectRatio ?? (viewer.scene.drawingBufferWidth / Math.max(1, viewer.scene.drawingBufferHeight));
  const fov = frustum.fov;
  const viewportHeight = Math.max(1, viewer.scene.drawingBufferHeight);
  if (typeof fov !== 'number' || !Number.isFinite(fov) || fov <= 0) {
    return viewportHeight / (2 * Math.tan((45 * PI / 180) * 0.5));
  }
  const verticalFov = aspect <= 1 ? fov : 2 * Math.atan(Math.tan(fov * 0.5) / aspect);
  return viewportHeight / (2 * Math.tan(verticalFov * 0.5));
}

function angularDiameterPixels(camera: Camera, viewer: Viewer, angularDiameterDeg: number): number {
  const viewportHeight = Math.max(1, viewer.scene.drawingBufferHeight);
  const focalPixels = focalLengthPixels(camera, viewer);
  const angularRadius = angularDiameterDeg * PI / 360;
  return clamp(2 * focalPixels * Math.tan(angularRadius), 1, viewportHeight * 0.35);
}

function pointOnRay(origin: Cartesian3, direction: Cartesian3, distance: number): Cartesian3 {
  return Cartesian3.add(origin, Cartesian3.multiplyByScalar(direction, distance, new Cartesian3()), new Cartesian3());
}

export class CelestialDiscRenderer {
  private readonly viewer: Viewer;
  private readonly collection: BillboardCollection;
  private readonly sunDisc: DiscBillboard;
  private readonly moonDisc: DiscBillboard;
  private sunCanvas = makeFallbackDisc('#f5a12b', '#fff2bb');
  private moonCanvas = makeFallbackDisc('#7d858f', '#dce0e5');
  private moonOverlapCanvas: HTMLCanvasElement | null = null;
  private moonImage: HTMLImageElement | null = null;
  private moonIsSilhouette = false;
  private lastMoonPhaseKey = '';
  private lastMoonPhaseUpdateAt = 0;
  private lastMoonOverlapKey = '';
  private lastMoonOverlapUpdateAt = 0;
  private destroyed = false;

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.collection = viewer.scene.primitives.add(new BillboardCollection());
    this.sunDisc = this.collection.add({
      image: this.sunCanvas,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: false,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
    this.moonDisc = this.collection.add({
      image: this.moonCanvas,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: false,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
    void this.loadTextures();
  }

  private async loadTextures(): Promise<void> {
    try {
      const [sunImage, moonImage] = await Promise.all([
        loadImage(SUN_TEXTURE_URL),
        loadImage(MOON_TEXTURE_URL),
      ]);
      if (this.destroyed || this.viewer.isDestroyed()) return;
      this.sunCanvas = projectEquirectangularToDisc(sunImage);
      this.moonImage = moonImage;
      this.moonCanvas = projectEquirectangularToDisc(moonImage);
      this.sunDisc.image = this.sunCanvas;
      if (!this.moonIsSilhouette) this.moonDisc.image = this.moonCanvas;
      console.info('[Celestial discs] Loaded 2K Sun and Moon textures successfully.');
      this.viewer.scene.requestRender();
    } catch (error) {
      console.error('[Celestial discs] Texture loading failed; using procedural fallback discs.', error);
    }
  }

  update(frame: CelestialDiscFrame): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    if (!(frame.visualDistanceM > 0) || !(frame.sunAngularDiameterDeg > 0) || !(frame.moonAngularDiameterDeg > 0)) {
      this.hide();
      return;
    }

    const observerToSun = Cartesian3.subtract(frame.sunEcef, frame.observerPositionEcef, new Cartesian3());
    const observerToMoon = Cartesian3.subtract(frame.moonEcef, frame.observerPositionEcef, new Cartesian3());
    const sunDistance = Cartesian3.magnitude(observerToSun);
    const moonDistance = Cartesian3.magnitude(observerToMoon);
    if (!(sunDistance > 0 && moonDistance > 0)) {
      this.hide();
      return;
    }
    Cartesian3.divideByScalar(observerToSun, sunDistance, observerToSun);
    Cartesian3.divideByScalar(observerToMoon, moonDistance, observerToMoon);

    const dot = clamp(Cartesian3.dot(observerToSun, observerToMoon), -1, 1);
    const cross = Cartesian3.cross(observerToSun, observerToMoon, new Cartesian3());
    const separation = Math.atan2(Cartesian3.magnitude(cross), dot);
    const sunAngularRadius = frame.sunAngularDiameterDeg * PI / 360;
    const moonAngularRadius = frame.moonAngularDiameterDeg * PI / 360;
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    const solarCoverage = clamp(overlap / (PI * sunAngularRadius * sunAngularRadius), 0, 1);
    const moonInFront = moonDistance < sunDistance;
    const eclipsingMoon = moonInFront && solarCoverage > 0.00001;

    // Positions use topocentric DE440 directions from one common observer origin.
    // Only the visual camera origin is shifted; the angular separation is never recomputed from a proxy camera.
    this.sunDisc.position = pointOnRay(
      frame.cameraPositionEcef,
      observerToSun,
      frame.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M,
    );
    this.moonDisc.position = pointOnRay(
      frame.cameraPositionEcef,
      observerToMoon,
      frame.visualDistanceM,
    );

    const sunPixels = angularDiameterPixels(this.viewer.camera, this.viewer, frame.sunAngularDiameterDeg);
    const moonPixels = angularDiameterPixels(this.viewer.camera, this.viewer, frame.moonAngularDiameterDeg);
    this.sunDisc.width = sunPixels;
    this.sunDisc.height = sunPixels;
    this.moonDisc.width = moonPixels;
    this.moonDisc.height = moonPixels;
    this.sunDisc.show = true;
    this.moonDisc.show = true;

    if (eclipsingMoon !== this.moonIsSilhouette) {
      this.moonIsSilhouette = eclipsingMoon;
      this.lastMoonOverlapKey = '';
      if (!eclipsingMoon) this.moonDisc.image = this.moonCanvas;
    }

    if (eclipsingMoon) {
      const camera = frame.camera;
      const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
      const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
      const towardCamera = Cartesian3.negate(camera.directionWC, new Cartesian3());
      Cartesian3.normalize(towardCamera, towardCamera);
      const sunForward = Math.max(1e-6, Cartesian3.dot(observerToSun, towardCamera));
      const moonForward = Math.max(1e-6, Cartesian3.dot(observerToMoon, towardCamera));
      const focalPixels = focalLengthPixels(camera, this.viewer);
      const sunCentreX = focalPixels * Cartesian3.dot(observerToSun, right) / sunForward;
      const sunCentreY = focalPixels * Cartesian3.dot(observerToSun, up) / sunForward;
      const moonCentreX = focalPixels * Cartesian3.dot(observerToMoon, right) / moonForward;
      const moonCentreY = focalPixels * Cartesian3.dot(observerToMoon, up) / moonForward;
      const relativeSunX = sunCentreX - moonCentreX;
      const relativeSunY = sunCentreY - moonCentreY;
      const sunRadiusPixels = focalPixels * Math.tan(sunAngularRadius);
      const moonRadiusPixels = focalPixels * Math.tan(moonAngularRadius);
      const overlapKey = [relativeSunX, relativeSunY, sunRadiusPixels, moonRadiusPixels]
        .map((value) => Math.round(value * 2) / 2).join(':');
      const now = performance.now();
      if (overlapKey !== this.lastMoonOverlapKey && now - this.lastMoonOverlapUpdateAt >= 80) {
        this.lastMoonOverlapKey = overlapKey;
        this.lastMoonOverlapUpdateAt = now;
        this.moonOverlapCanvas = makeMoonSolarOverlapMask(
          relativeSunX, relativeSunY, sunRadiusPixels, moonRadiusPixels,
        );
        this.moonDisc.image = this.moonOverlapCanvas;
      }
    }

    if (!eclipsingMoon && this.moonImage) {
      // Re-render phase only after meaningful change; this avoids per-frame canvas uploads.
      const moonToSun = Cartesian3.subtract(frame.sunEcef, frame.moonEcef, new Cartesian3());
      Cartesian3.normalize(moonToSun, moonToSun);
      const camera = this.viewer.camera;
      const phaseKey = [
        Math.round(Cartesian3.dot(moonToSun, camera.rightWC) * 100),
        Math.round(Cartesian3.dot(moonToSun, camera.upWC) * 100),
        Math.round(Cartesian3.dot(moonToSun, Cartesian3.negate(camera.directionWC, new Cartesian3())) * 100),
      ].join(':');
      const now = performance.now();
      if (phaseKey !== this.lastMoonPhaseKey && now - this.lastMoonPhaseUpdateAt >= 180) {
        this.lastMoonPhaseKey = phaseKey;
        this.lastMoonPhaseUpdateAt = now;
        this.moonCanvas = projectLitMoonDisc(this.moonImage, camera, moonToSun);
        this.moonDisc.image = this.moonCanvas;
      }
    }
  }

  hide(): void {
    if (this.destroyed) return;
    this.sunDisc.show = false;
    this.moonDisc.show = false;
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) this.viewer.scene.primitives.remove(this.collection);
  }
}
'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def backup(path: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.backup-celestial-discs-{stamp}")
    shutil.copy2(path, target)
    return target


def patch_app(source: str) -> str:
    if MARKER in source:
        return source

    source = replace_once(
        source,
        "import { EclipseOpticalEffects, SOLAR_PROXY_DEPTH_OFFSET_M } from './eclipse-optical-effects';\n",
        "import { EclipseOpticalEffects, SOLAR_PROXY_DEPTH_OFFSET_M } from './eclipse-optical-effects';\n"
        "import { CelestialDiscRenderer } from './celestial-disc-renderer';\n",
        "Import screen-space celestial disc renderer",
    )
    source = replace_once(
        source,
        "  const eclipseOpticalEffectsRef = useRef<EclipseOpticalEffects | null>(null);\n",
        "  const eclipseOpticalEffectsRef = useRef<EclipseOpticalEffects | null>(null);\n"
        "  const celestialDiscRendererRef = useRef<CelestialDiscRenderer | null>(null);\n",
        "Add celestial disc renderer ref",
    )
    source = replace_once(
        source,
        "      eclipseOpticalEffectsRef.current = new EclipseOpticalEffects(viewer);\n",
        "      eclipseOpticalEffectsRef.current = new EclipseOpticalEffects(viewer);\n"
        "      celestialDiscRendererRef.current = new CelestialDiscRenderer(viewer);\n",
        "Create the textured Sun/Moon discs",
    )

    old_proxy = """        const visualDistance = getCelestialVisualDistance(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );

        for (const [bodyName, targetEcef] of Object.entries(targets)) {
          const cameraToBody = Cartesian3.subtract(
            targetEcef,
            cameraWorldPosition,
            new Cartesian3(),
          );
          const cameraDistance = Cartesian3.magnitude(cameraToBody);
          if (!Number.isFinite(cameraDistance) || cameraDistance <= 1) continue;
          Cartesian3.divideByScalar(cameraToBody, cameraDistance, cameraToBody);
"""
    new_proxy = """        const visualDistance = getCelestialVisualDistance(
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
"""
    source = replace_once(source, old_proxy, new_proxy, "Use a single observer origin for celestial directions")

    old_radius = """          if (bodyData) {
            const physicalRadiusM = bodyData.physical_radius_km * 1000;
            const angularRadius = Math.asin(clamp(physicalRadiusM / cameraDistance, 0, 0.999999999));
            const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * bodyVisualDistance);
            const radiiBuffer = celestialRenderRadiiRef.current[bodyName] ??
              (celestialRenderRadiiRef.current[bodyName] = new Cartesian3());
            radiiBuffer.x = visualRadiusM;
            radiiBuffer.y = visualRadiusM;
            radiiBuffer.z = visualRadiusM;
          }
"""
    new_radius = """          if (bodyData) {
            // DE440 already supplies the apparent angular diameter for this observer.
            // Use it directly so the apparent disc cannot grow with camera-anchor errors.
            const angularRadius = CesiumMath.toRadians(
              clamp(bodyData.angular_diameter_deg * 0.5, 0, 89.9),
            );
            const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * bodyVisualDistance);
            const radiiBuffer = celestialRenderRadiiRef.current[bodyName] ??
              (celestialRenderRadiiRef.current[bodyName] = new Cartesian3());
            radiiBuffer.x = visualRadiusM;
            radiiBuffer.y = visualRadiusM;
            radiiBuffer.z = visualRadiusM;
          }
"""
    source = replace_once(source, old_radius, new_radius, "Use DE440 angular diameter for visual body size")

    source = replace_once(
        source,
        """              ellipsoid: {
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
              },
""",
        """              ellipsoid: {
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
                show: name !== 'Sun' && name !== 'Moon',
              },
""",
        "Hide oversized Sun/Moon ellipsoid entities while preserving their labels",
    )

    # Existing Entity instances may survive a hot reload or a partial install.
    source = replace_once(
        source,
        """            entity.show = true;
          }

          // Restore a missing label once. Do not recreate its Property objects
""",
        """            entity.show = true;
          }
          if ((name === 'Sun' || name === 'Moon') && entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }

          // Restore a missing label once. Do not recreate its Property objects
""",
        "Hide existing Sun/Moon ellipsoids while preserving their labels",
    )

    source = replace_once(
        source,
        """        // Update the eclipse optical details from the same frame's physical
        // DE440 targets and actual observer position. The effects are placed
        // on the camera proxy sphere, while coverage is computed at the observer.
        const liveObserver = droneStateRef.current;
        if (targets.Sun && targets.Moon && liveObserver) {
          const observerEcef = Cartesian3.fromDegrees(
            liveObserver.longitude, liveObserver.latitude, liveObserver.altitude,
            Ellipsoid.WGS84, new Cartesian3(),
          );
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
          eclipseOpticalEffectsRef.current?.hide();
        }

        // Saturn's ring billboard shares exactly the same per-frame proxy centre as Saturn.
""",
        """        // Textured Sun/Moon discs use DE440 topocentric angular diameters in screen pixels.
        // Their positions use the same physical ECEF snapshot as the shadow and eclipse calculations.
        const liveObserver = droneStateRef.current;
        if (targets.Sun && targets.Moon && liveObserver) {
          const observerEcef = Cartesian3.fromDegrees(
            liveObserver.longitude, liveObserver.latitude, liveObserver.altitude,
            Ellipsoid.WGS84, new Cartesian3(),
          );
          celestialDiscRendererRef.current?.update({
            camera: current.camera,
            cameraPositionEcef: cameraWorldPosition,
            observerPositionEcef: observerEcef,
            sunEcef: targets.Sun,
            moonEcef: targets.Moon,
            sunAngularDiameterDeg: celestialPositionsRef.current.Sun?.angular_diameter_deg ?? 0.533,
            moonAngularDiameterDeg: celestialPositionsRef.current.Moon?.angular_diameter_deg ?? 0.52,
            visualDistanceM: visualDistance,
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

        // Saturn's ring billboard shares exactly the same per-frame proxy centre as Saturn.
""",
        "Update screen-space discs and eclipse optics from one DE440 frame",
    )

    source = replace_once(
        source,
        "      eclipseOpticalEffectsRef.current?.destroy();\n      eclipseOpticalEffectsRef.current = null;\n",
        "      celestialDiscRendererRef.current?.destroy();\n      celestialDiscRendererRef.current = null;\n"
        "      eclipseOpticalEffectsRef.current?.destroy();\n      eclipseOpticalEffectsRef.current = null;\n",
        "Destroy the screen-space discs",
    )

    header = "// SOLAR_ECLIPSE_SHADOW_CONES_V1\n// SOLAR_SHADOW_GROUND_PROJECTIONS_AND_STYLE_V1\n"
    source = replace_once(source, header, header + "// " + MARKER + "\n", "Mark realistic celestial discs installation")
    return source


def patch_optics(source: str) -> str:
    if MARKER in source:
        return source

    old_proxy_vectors = """    const cameraToSun = Cartesian3.subtract(input.sunEcef, input.cameraPositionEcef, new Cartesian3());
    const cameraToMoon = Cartesian3.subtract(input.moonEcef, input.cameraPositionEcef, new Cartesian3());
    const cameraSunDistance = Cartesian3.magnitude(cameraToSun);
    const cameraMoonDistance = Cartesian3.magnitude(cameraToMoon);
    if (!(cameraSunDistance > sunRadiusM && cameraMoonDistance > moonRadiusM)) {
      this.hide();
      return;
    }
    Cartesian3.divideByScalar(cameraToSun, cameraSunDistance, cameraToSun);
    Cartesian3.divideByScalar(cameraToMoon, cameraMoonDistance, cameraToMoon);

    const sunProxyDistance = input.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M;
    const sunProxyRadius = Math.tan(Math.asin(clamp(sunRadiusM / cameraSunDistance, 0, 0.999999999))) * sunProxyDistance;
    const moonProxyRadius = Math.tan(Math.asin(clamp(moonRadiusM / cameraMoonDistance, 0, 0.999999999))) * input.visualDistanceM;
"""
    new_proxy_vectors = """    // Reuse the same observer-based DE440 directions as the Sun/Moon discs.
    // Camera-relative vectors would create a parallax mismatch between the photosphere,
    // lunar silhouette, Bailey beads and diamond-ring flash.
    const cameraToSun = Cartesian3.clone(observerToSun, new Cartesian3());
    const cameraToMoon = Cartesian3.clone(observerToMoon, new Cartesian3());

    const sunProxyDistance = input.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M;
    const sunProxyRadius = Math.tan(sunAngularRadius) * sunProxyDistance;
    const moonProxyRadius = Math.tan(moonAngularRadius) * input.visualDistanceM;
"""
    source = replace_once(source, old_proxy_vectors, new_proxy_vectors, "Align eclipse optics with observer-based celestial discs")

    old_corona = """      this.corona.position = pointOnProxySphere(input.cameraPositionEcef, cameraToMoon, sunProxyDistance + moonProxyRadius * 2.1);
      this.corona.width = Math.max(1, 2 * moonProxyRadius * 1.85);
"""
    new_corona = """      // Place the corona just behind the lunar silhouette but still in front of
      // the solar photosphere proxy, so the Moon masks the centre and the corona remains visible outside its limb.
      const coronaDepth = input.visualDistanceM + Math.min(SOLAR_PROXY_DEPTH_OFFSET_M * 0.5, moonProxyRadius * 0.35);
      this.corona.position = pointOnProxySphere(input.cameraPositionEcef, cameraToMoon, coronaDepth);
      this.corona.width = Math.max(1, 2 * moonProxyRadius * 2.6);
"""
    source = replace_once(source, old_corona, new_corona, "Place the corona between Moon and Sun and extend it beyond the lunar limb")

    # Mark module idempotently without rewriting its optical canvas assets.
    old_proxy_depth = "export const SOLAR_PROXY_DEPTH_OFFSET_M = 250_000;\n"
    source = replace_once(
        source,
        old_proxy_depth,
        "// " + MARKER + "\n" + old_proxy_depth,
        "Mark aligned eclipse optical effects",
    )
    return source


def main() -> None:
    root = Path(__file__).resolve().parent
    src = root / "src"
    app_path = src / "App.tsx"
    optics_path = src / "eclipse-optical-effects.ts"
    disc_path = src / "celestial-disc-renderer.ts"
    textures_path = src / "celestial-textures.ts"
    for path in (app_path, optics_path, textures_path):
        if not path.exists():
            print(f"INSTALL FAILED: Missing {path.relative_to(root)}. Run from frontend/ after the Sun/Moon V2 installer.", file=sys.stderr)
            raise SystemExit(1)

    app_original = app_path.read_text(encoding="utf-8")
    optics_original = optics_path.read_text(encoding="utf-8")
    textures_original = textures_path.read_text(encoding="utf-8")
    disc_original = disc_path.read_text(encoding="utf-8") if disc_path.exists() else None

    if MARKER in app_original and disc_original and MARKER in disc_original and MARKER in optics_original:
        print("Realistic Sun/Moon angular discs V3 are already installed.")
        print("Sun/Moon textures:", root / "public/textures/planets/Sun.jpg", root / "public/textures/planets/Moon.jpg")
        return

    # Confirm that the actual image assets are present before touching source files.
    assets = [root / "public/textures/planets/Sun.jpg", root / "public/textures/planets/Moon.jpg"]
    missing = [str(p.relative_to(root)) for p in assets if not p.exists() or p.stat().st_size < 100_000]
    if missing:
        print("INSTALL FAILED: Missing or incomplete texture assets: " + ", ".join(missing), file=sys.stderr)
        print("Run install_realistic_sun_moon_and_eclipse_optics_v2.py first.", file=sys.stderr)
        raise SystemExit(1)

    # Guarantee the texture registry has both URLs for other consumers too.
    textures = textures_original
    if "Sun: '/textures/planets/Sun.jpg'" not in textures or "Moon: '/textures/planets/Moon.jpg'" not in textures:
        anchor = "export const PLANET_TEXTURES: Record<string, string> = {\n"
        if textures.count(anchor) != 1:
            raise RuntimeError("Sun/Moon texture registry: expected one unique PLANET_TEXTURES declaration.")
        entries = "export const PLANET_TEXTURES: Record<string, string> = {\n"
        if "Sun: '/textures/planets/Sun.jpg'" not in textures:
            entries += "  Sun: '/textures/planets/Sun.jpg',\n"
        if "Moon: '/textures/planets/Moon.jpg'" not in textures:
            entries += "  Moon: '/textures/planets/Moon.jpg',\n"
        textures = textures.replace(anchor, entries, 1)

    app = patch_app(app_original)
    optics = patch_optics(optics_original)
    disc = DISC_MODULE
    if disc_original and MARKER in disc_original:
        disc = disc_original

    # Preflight: make sure all source hooks landed before writing any file.
    required_app = [
        "import { CelestialDiscRenderer } from './celestial-disc-renderer';",
        "const celestialDiscRendererRef = useRef<CelestialDiscRenderer | null>(null);",
        "new CelestialDiscRenderer(viewer)",
        "celestialDiscRendererRef.current?.update({",
        "entity.ellipsoid.show = new ConstantProperty(false);",
        "bodyData.angular_diameter_deg * 0.5",
        "celestialDiscRendererRef.current?.destroy();",
        MARKER,
    ]
    missing_app = [needle for needle in required_app if needle not in app]
    if missing_app:
        raise RuntimeError("App.tsx validation failed: " + ", ".join(missing_app))
    if MARKER not in optics or "const coronaDepth = input.visualDistanceM" not in optics:
        raise RuntimeError("Eclipse optics validation failed.")
    if MARKER not in disc or "angularDiameterPixels" not in disc or "makeMoonSolarOverlapMask" not in disc:
        raise RuntimeError("Celestial disc module validation failed.")

    changed = [
        (app_path, app_original, app),
        (optics_path, optics_original, optics),
        (textures_path, textures_original, textures),
        (disc_path, disc_original, disc),
    ]
    changed = [(p, old, new) for p, old, new in changed if old != new]
    backups: list[Path] = []
    for path, old, new in changed:
        if path.exists():
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            backup_path = path.with_name(f"{path.name}.backup-celestial-discs-{stamp}")
            shutil.copy2(path, backup_path)
            backups.append(backup_path)
    for path, old, new in changed:
        path.write_text(new, encoding="utf-8")

    print("Realistic Sun/Moon discs V3 installed successfully.")
    print("Changes:")
    print("  - Replaced the oversized Sun/Moon ellipsoids with texture-projected screen-space discs.")
    print("  - Uses DE440 angular diameters directly; the disc size now matches the real apparent angle and current FOV.")
    print("  - Uses one observer-based ECEF direction for Sun, Moon, Moon silhouette, Bailey beads and diamond ring.")
    print("  - Solar photosphere and lunar surface are projected from the downloaded equirectangular texture maps.")
    print("  - During any solar eclipse overlap, the Moon becomes an opaque black silhouette; the Sun crescent remains visible around it.")
    print("  - Outside solar eclipses, the Moon uses its texture with a phase-dependent lighting mask.")
    print("  - Keeps the existing DE440 ephemeris, planet ellipsoids, labels, and optical-effect thresholds.")
    print("  - Moves the corona between the lunar silhouette and solar photosphere so it is visible around the limb at totality.")
    if backups:
        print("Backups:")
        for path in backups:
            print("  -", path.name)
    print("Next: npm run build && npm run dev")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"INSTALL FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
