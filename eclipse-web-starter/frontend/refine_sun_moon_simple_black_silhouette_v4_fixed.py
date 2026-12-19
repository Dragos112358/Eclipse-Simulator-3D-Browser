#!/usr/bin/env python3
"""Refine the V3 celestial discs into a clean bright Sun and a black eclipse silhouette. (Installer anchor fix.)

Run from eclipse-web-starter/frontend:
    python3 refine_sun_moon_simple_black_silhouette_v4.py
    npm run build

V4 deliberately drops the photographic Sun texture and the solar corona. It draws
one procedural, luminous solar disc and composites the physically-sized lunar
silhouette into that same disc during an eclipse. This avoids parallax / mask
mismatch between two separate transparent billboards.
"""
from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path

MARKER = "REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4"

DISC_MODULE = r'''import {
  BillboardCollection,
  Cartesian3,
  HorizontalOrigin,
  VerticalOrigin,
  type Camera,
  type Viewer,
} from 'cesium';

// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4
const MOON_TEXTURE_URL = '/textures/planets/Moon.jpg';
const DISC_SIZE = 512;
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

function canvasToDataUrl(canvas: HTMLCanvasElement): string {
  return canvas.toDataURL('image/png');
}

function createSunBallCanvas(): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create the solar-disc canvas.');
  const centre = DISC_SIZE * 0.5;
  const radius = centre - 1;

  // A clean luminous photosphere, not a photographic/textured orange sphere.
  // The slight limb falloff gives it a spherical, bright-ball appearance while
  // retaining the exact DE440 angular diameter at the billboard boundary.
  const gradient = context.createRadialGradient(
    centre * 0.46, centre * 0.43, radius * 0.015,
    centre, centre, radius,
  );
  gradient.addColorStop(0.00, '#fffefa');
  gradient.addColorStop(0.48, '#fffdf1');
  gradient.addColorStop(0.78, '#fff7d9');
  gradient.addColorStop(0.93, '#ffefbd');
  gradient.addColorStop(0.985, '#ffe49a');
  gradient.addColorStop(1.00, '#ffd36e');
  context.fillStyle = gradient;
  context.beginPath();
  context.arc(centre, centre, radius, 0, TWO_PI);
  context.fill();

  // Subtle bright rim, without a corona or oversized lens flare.
  context.strokeStyle = 'rgba(255, 247, 215, 0.82)';
  context.lineWidth = 1.25;
  context.beginPath();
  context.arc(centre, centre, radius - 0.7, 0, TWO_PI);
  context.stroke();
  return canvas;
}

function createFallbackMoonCanvas(): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d');
  if (!context) return canvas;
  const centre = DISC_SIZE * 0.5;
  const radius = centre - 1;
  const gradient = context.createRadialGradient(
    centre * 0.42, centre * 0.38, radius * 0.04,
    centre, centre, radius,
  );
  gradient.addColorStop(0, '#e6e5df');
  gradient.addColorStop(0.68, '#a9a9a5');
  gradient.addColorStop(0.94, '#686a6b');
  gradient.addColorStop(1, '#3c3e42');
  context.fillStyle = gradient;
  context.beginPath();
  context.arc(centre, centre, radius, 0, TWO_PI);
  context.fill();
  return canvas;
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.decoding = 'async';
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error(`Could not load lunar texture: ${url}`));
    image.src = url;
  });
}

/** Project an equirectangular lunar texture onto a camera-facing disc. */
function projectEquirectangularToDisc(source: HTMLImageElement): HTMLCanvasElement {
  const size = DISC_SIZE;
  const sourceCanvas = document.createElement('canvas');
  sourceCanvas.width = source.naturalWidth || source.width;
  sourceCanvas.height = source.naturalHeight || source.height;
  const sourceContext = sourceCanvas.getContext('2d', { willReadFrequently: true });
  if (!sourceContext) throw new Error('Could not read the lunar texture.');
  sourceContext.drawImage(source, 0, 0, sourceCanvas.width, sourceCanvas.height);
  const sourcePixels = sourceContext.getImageData(0, 0, sourceCanvas.width, sourceCanvas.height);
  const sw = sourcePixels.width;
  const sh = sourcePixels.height;
  const src = sourcePixels.data;

  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create the lunar-disc canvas.');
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

/** Apply a simple physical phase mask to the normal, non-eclipsing Moon. */
function projectLitMoonDisc(
  source: HTMLCanvasElement,
  camera: Camera,
  moonToSun: Cartesian3,
): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) return source;
  context.drawImage(source, 0, 0);
  const image = context.getImageData(0, 0, DISC_SIZE, DISC_SIZE);
  const pixels = image.data;
  const centre = (DISC_SIZE - 1) * 0.5;
  const invRadius = 1 / centre;
  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  const towardCamera = Cartesian3.normalize(Cartesian3.negate(camera.directionWC, new Cartesian3()), new Cartesian3());
  const light = Cartesian3.normalize(Cartesian3.clone(moonToSun), new Cartesian3());
  const lx = Cartesian3.dot(right, light);
  const ly = Cartesian3.dot(up, light);
  const lz = Cartesian3.dot(towardCamera, light);

  for (let py = 0; py < DISC_SIZE; py += 1) {
    const ny = (centre - py) * invRadius;
    for (let px = 0; px < DISC_SIZE; px += 1) {
      const nx = (px - centre) * invRadius;
      if (nx * nx + ny * ny > 1) continue;
      const nz = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny));
      const diffuse = Math.max(0, nx * lx + ny * ly + nz * lz);
      const illumination = 0.055 + 0.945 * Math.pow(diffuse, 0.82);
      const index = (py * DISC_SIZE + px) * 4;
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
  const height = Math.max(1, viewer.scene.drawingBufferHeight);
  const aspect = frustum.aspectRatio ?? (viewer.scene.drawingBufferWidth / height);
  const fov = frustum.fov;
  if (typeof fov !== 'number' || !Number.isFinite(fov) || fov <= 0 || fov >= PI) {
    return height / (2 * Math.tan((45 * PI / 180) * 0.5));
  }
  const verticalFov = aspect <= 1 ? fov : 2 * Math.atan(Math.tan(fov * 0.5) / aspect);
  return height / (2 * Math.tan(verticalFov * 0.5));
}

function angularDiameterPixels(camera: Camera, viewer: Viewer, angularDiameterDeg: number): number {
  const angularRadius = angularDiameterDeg * PI / 360;
  return Math.max(1, 2 * focalLengthPixels(camera, viewer) * Math.tan(angularRadius));
}

function pointOnRay(origin: Cartesian3, direction: Cartesian3, distance: number): Cartesian3 {
  return Cartesian3.add(
    origin,
    Cartesian3.multiplyByScalar(direction, distance, new Cartesian3()),
    new Cartesian3(),
  );
}

type ScreenPoint = { x: number; y: number; depth: number };

function projectDirectionToScreen(direction: Cartesian3, camera: Camera, focalPixels: number): ScreenPoint | null {
  const forward = Cartesian3.normalize(Cartesian3.negate(camera.directionWC, new Cartesian3()), new Cartesian3());
  const depth = Cartesian3.dot(direction, forward);
  if (!(depth > 1e-8)) return null;
  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  return {
    x: focalPixels * Cartesian3.dot(direction, right) / depth,
    y: focalPixels * Cartesian3.dot(direction, up) / depth,
    depth,
  };
}

/**
 * Draw only the lunar silhouette that intersects the photosphere, clipped to
 * the solar limb. One composite image guarantees the mask and bright solar disc
 * share exactly the same screen-space projection.
 */
function drawSolarWithLunarSilhouette(
  context: CanvasRenderingContext2D,
  sunCanvas: HTMLCanvasElement,
  deltaMoonXpx: number,
  deltaMoonYpx: number,
  sunRadiusPixels: number,
  moonRadiusPixels: number,
): void {
  const centre = DISC_SIZE * 0.5;
  const sunCanvasRadius = centre - 1;
  const pixelsToCanvas = sunCanvasRadius / Math.max(1e-6, sunRadiusPixels);
  context.clearRect(0, 0, DISC_SIZE, DISC_SIZE);
  context.drawImage(sunCanvas, 0, 0);
  context.save();
  context.beginPath();
  context.arc(centre, centre, sunCanvasRadius, 0, TWO_PI);
  context.clip();
  context.beginPath();
  context.arc(
    centre + deltaMoonXpx * pixelsToCanvas,
    centre - deltaMoonYpx * pixelsToCanvas,
    moonRadiusPixels * pixelsToCanvas,
    0,
    TWO_PI,
  );
  context.fillStyle = '#010205';
  context.fill();
  context.restore();
}

export class CelestialDiscRenderer {
  private readonly viewer: Viewer;
  private readonly collection: BillboardCollection;
  private readonly sunDisc: DiscBillboard;
  private readonly moonDisc: DiscBillboard;
  private readonly sunCanvas = createSunBallCanvas();
  private readonly sunImageUrl = canvasToDataUrl(this.sunCanvas);
  private moonBaseCanvas = createFallbackMoonCanvas();
  private moonCanvas = this.moonBaseCanvas;
  private moonImageUrl = canvasToDataUrl(this.moonCanvas);
  private readonly solarCompositeCanvas: HTMLCanvasElement;
  private readonly solarCompositeContext: CanvasRenderingContext2D;
  private solarCompositeImageUrl = this.sunImageUrl;
  private moonImage: HTMLImageElement | null = null;
  private lastSolarCompositeKey = '';
  private lastMoonPhaseKey = '';
  private lastMoonPhaseUpdateAt = 0;
  private lastSolarCompositeUpdateAt = 0;
  private destroyed = false;

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.solarCompositeCanvas = document.createElement('canvas');
    this.solarCompositeCanvas.width = DISC_SIZE;
    this.solarCompositeCanvas.height = DISC_SIZE;
    const context = this.solarCompositeCanvas.getContext('2d');
    if (!context) throw new Error('Could not create the Sun/Moon composite canvas.');
    this.solarCompositeContext = context;

    this.collection = viewer.scene.primitives.add(new BillboardCollection());
    this.sunDisc = this.collection.add({
      image: this.sunImageUrl,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: false,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
    this.moonDisc = this.collection.add({
      image: this.moonImageUrl,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: false,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
    void this.loadMoonTexture();
  }

  private async loadMoonTexture(): Promise<void> {
    try {
      const image = await loadImage(MOON_TEXTURE_URL);
      if (this.destroyed || this.viewer.isDestroyed()) return;
      this.moonImage = image;
      this.moonBaseCanvas = projectEquirectangularToDisc(image);
      this.moonCanvas = this.moonBaseCanvas;
      this.moonImageUrl = canvasToDataUrl(this.moonCanvas);
      this.moonDisc.image = this.moonImageUrl;
      this.viewer.scene.requestRender();
    } catch (error) {
      console.warn('[Celestial discs] Lunar texture unavailable; using a clean procedural Moon.', error);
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
    if (!(sunDistance > 0 && moonDistance > 0) || !Number.isFinite(sunDistance) || !Number.isFinite(moonDistance)) {
      this.hide();
      return;
    }
    Cartesian3.divideByScalar(observerToSun, sunDistance, observerToSun);
    Cartesian3.divideByScalar(observerToMoon, moonDistance, observerToMoon);

    const sunAngularRadius = frame.sunAngularDiameterDeg * PI / 360;
    const moonAngularRadius = frame.moonAngularDiameterDeg * PI / 360;
    const dot = clamp(Cartesian3.dot(observerToSun, observerToMoon), -1, 1);
    const cross = Cartesian3.cross(observerToSun, observerToMoon, new Cartesian3());
    const separation = Math.atan2(Cartesian3.magnitude(cross), dot);
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    const coverage = clamp(overlap / (PI * sunAngularRadius * sunAngularRadius), 0, 1);
    const eclipsing = moonDistance < sunDistance && coverage > 1e-8;

    const sunPixels = angularDiameterPixels(frame.camera, this.viewer, frame.sunAngularDiameterDeg);
    const moonPixels = angularDiameterPixels(frame.camera, this.viewer, frame.moonAngularDiameterDeg);
    const sunRadiusPixels = sunPixels * 0.5;
    const moonRadiusPixels = moonPixels * 0.5;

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
    this.sunDisc.width = sunPixels;
    this.sunDisc.height = sunPixels;
    this.moonDisc.width = moonPixels;
    this.moonDisc.height = moonPixels;

    const focalPixels = focalLengthPixels(frame.camera, this.viewer);
    const sunScreen = projectDirectionToScreen(observerToSun, frame.camera, focalPixels);
    const moonScreen = projectDirectionToScreen(observerToMoon, frame.camera, focalPixels);
    if (!sunScreen) {
      this.sunDisc.show = false;
      this.moonDisc.show = false;
      return;
    }

    this.sunDisc.show = true;
    if (eclipsing && moonScreen) {
      this.moonDisc.show = false;
      const deltaX = moonScreen.x - sunScreen.x;
      const deltaY = moonScreen.y - sunScreen.y;
      const key = [deltaX, deltaY, moonRadiusPixels, sunRadiusPixels]
        .map((value) => Math.round(value * 8) / 8).join(':');
      const now = performance.now();
      if (key !== this.lastSolarCompositeKey && now - this.lastSolarCompositeUpdateAt >= 16) {
        drawSolarWithLunarSilhouette(
          this.solarCompositeContext,
          this.sunCanvas,
          deltaX,
          deltaY,
          sunRadiusPixels,
          moonRadiusPixels,
        );
        this.solarCompositeImageUrl = canvasToDataUrl(this.solarCompositeCanvas);
        this.sunDisc.image = this.solarCompositeImageUrl;
        this.lastSolarCompositeKey = key;
        this.lastSolarCompositeUpdateAt = now;
      }
    } else {
      this.moonDisc.show = Boolean(moonScreen);
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      this.lastSolarCompositeKey = '';
    }

    if (!eclipsing && moonScreen && this.moonImage) {
      const moonToSun = Cartesian3.subtract(frame.sunEcef, frame.moonEcef, new Cartesian3());
      Cartesian3.normalize(moonToSun, moonToSun);
      const camera = frame.camera;
      const phaseKey = [
        Cartesian3.dot(moonToSun, camera.rightWC),
        Cartesian3.dot(moonToSun, camera.upWC),
        Cartesian3.dot(moonToSun, Cartesian3.negate(camera.directionWC, new Cartesian3())),
      ].map((value) => Math.round(value * 100)).join(':');
      const now = performance.now();
      if (phaseKey !== this.lastMoonPhaseKey && now - this.lastMoonPhaseUpdateAt >= 140) {
        this.lastMoonPhaseKey = phaseKey;
        this.lastMoonPhaseUpdateAt = now;
        this.moonCanvas = projectLitMoonDisc(this.moonBaseCanvas, camera, moonToSun);
        this.moonImageUrl = canvasToDataUrl(this.moonCanvas);
        this.moonDisc.image = this.moonImageUrl;
      }
    }

    this.viewer.scene.requestRender();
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
    target = path.with_name(f"{path.name}.backup-simple-sun-moon-v4-{stamp}")
    shutil.copy2(path, target)
    return target


def patch_optical_effects(source: str) -> str:
    if MARKER in source:
        return source
    old = """    const coronaTotalAlpha = isTotality
      ? 0.96 * clamp((coverage - CORONA_START_COVERAGE) / (1.0 - CORONA_START_COVERAGE), 0, 1)
      : 0;
"""
    new = """    // REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4: solar corona intentionally disabled.
    // Keep Bailey's Beads and the Diamond Ring, but do not draw a corona at totality.
    const coronaTotalAlpha = 0;
"""
    source = replace_once(source, old, new, "Disable the totality corona while preserving Bailey beads and Diamond Ring")
    # The V3 installer writes the version marker inside a JSDoc header, not as
    # a // line. Accept both layouts so this updater works with the actual V3
    # file as well as an earlier flattened variant.
    marker_anchors = (
        (" * REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1\n", " * REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1\n * " + MARKER + "\n"),
        ("// REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1\n", "// REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1\n// " + MARKER + "\n"),
    )
    matches = [(old_anchor, new_anchor) for old_anchor, new_anchor in marker_anchors if source.count(old_anchor) == 1]
    if len(matches) != 1:
        counts = [source.count(old_anchor) for old_anchor, _ in marker_anchors]
        raise RuntimeError(
            "Mark the no-corona optical-effects configuration: expected one V3 marker "
            f"in either supported comment layout, found counts {counts}."
        )
    old_anchor, new_anchor = matches[0]
    source = source.replace(old_anchor, new_anchor, 1)
    # The corona threshold is no longer needed. Remove it to keep noUnusedLocals clean.
    source = source.replace("const CORONA_START_COVERAGE = 0.998;\n", "")
    return source


def patch_app_labels(source: str) -> str:
    # Keep labels for planets, but remove the floating Sun/Moon name tags that
    # otherwise remain at the physical ECEF entities behind the screen-space discs.
    old_add = """              label: {
                text: name,
                font: 'bold 14px sans-serif',
"""
    new_add = """              label: {
                text: name,
                show: name !== 'Sun' && name !== 'Moon',
                font: 'bold 14px sans-serif',
"""
    source = replace_once(source, old_add, new_add, "Hide floating Sun/Moon entity labels")

    old_restored = "            restoredLabel.show = new ConstantProperty(true);\n"
    new_restored = "            restoredLabel.show = new ConstantProperty(name !== 'Sun' && name !== 'Moon');\n"
    source = replace_once(source, old_restored, new_restored, "Keep restored Sun/Moon labels hidden")

    old_existing = """          if ((name === 'Sun' || name === 'Moon') && entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }

          // Restore a missing label once. Do not recreate its Property objects
"""
    new_existing = """          if ((name === 'Sun' || name === 'Moon') && entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }
          if ((name === 'Sun' || name === 'Moon') && entity.label) {
            entity.label.show = new ConstantProperty(false);
          }

          // Restore a missing label once. Do not recreate its Property objects
"""
    source = replace_once(source, old_existing, new_existing, "Hide existing Sun/Moon labels")
    source = replace_once(
        source,
        "import { CelestialDiscRenderer } from './celestial-disc-renderer';\n",
        "import { CelestialDiscRenderer } from './celestial-disc-renderer';\n// " + MARKER + "\n",
        "Mark the simplified solar/lunar appearance installation",
    )
    return source


def main() -> None:
    root = Path(__file__).resolve().parent
    src = root / "src"
    app_path = src / "App.tsx"
    renderer_path = src / "celestial-disc-renderer.ts"
    optics_path = src / "eclipse-optical-effects.ts"

    for path in (app_path, renderer_path, optics_path):
        if not path.is_file():
            raise RuntimeError(f"Missing {path.relative_to(root)}. Install Sun/Moon V3 first.")

    app_original = app_path.read_text(encoding="utf-8")
    renderer_original = renderer_path.read_text(encoding="utf-8")
    optics_original = optics_path.read_text(encoding="utf-8")

    if MARKER in renderer_original and MARKER in optics_original and MARKER in app_original:
        print("Simple bright Sun / black eclipse Moon V4 is already installed.")
        return

    required = [
        "import { CelestialDiscRenderer } from './celestial-disc-renderer';",
        "const celestialDiscRendererRef = useRef<CelestialDiscRenderer | null>(null);",
        "new CelestialDiscRenderer(viewer)",
        "celestialDiscRendererRef.current?.update({",
        "sunAngularDiameterDeg: celestialPositionsRef.current.Sun?.angular_diameter_deg",
        "entity.ellipsoid.show = new ConstantProperty(false);",
    ]
    missing = [needle for needle in required if needle not in app_original]
    if missing:
        raise RuntimeError("App.tsx is not the expected V3-integrated version. Missing: " + ", ".join(missing))
    if "REALISTIC_SUN_MOON_ANGULAR_DISCS_V3" not in renderer_original:
        raise RuntimeError("celestial-disc-renderer.ts is not the expected V3 renderer; no files were changed.")
    if "const coronaTotalAlpha = isTotality" not in optics_original and MARKER not in optics_original:
        raise RuntimeError("eclipse-optical-effects.ts does not contain the expected V3 corona block; no files were changed.")

    app_updated = patch_app_labels(app_original)
    optics_updated = patch_optical_effects(optics_original) if MARKER not in optics_original else optics_original
    renderer_updated = DISC_MODULE

    # Preflight all output before touching the checkout.
    required_renderer = [
        MARKER,
        "function createSunBallCanvas(): HTMLCanvasElement",
        "function drawSolarWithLunarSilhouette(",
        "this.moonDisc.show = false;",
        "angularDiameterPixels(frame.camera, this.viewer, frame.sunAngularDiameterDeg)",
        "image: this.sunImageUrl,",
        "canvasToDataUrl(this.solarCompositeCanvas)",
        "MOON_TEXTURE_URL",
    ]
    missing_renderer = [needle for needle in required_renderer if needle not in renderer_updated]
    if missing_renderer:
        raise RuntimeError("V4 renderer preflight failed: " + ", ".join(missing_renderer))
    if "const coronaTotalAlpha = 0;" not in optics_updated or MARKER not in optics_updated:
        raise RuntimeError("V4 corona-disable preflight failed.")
    if "show: name !== 'Sun' && name !== 'Moon'" not in app_updated:
        raise RuntimeError("Sun/Moon label visibility preflight failed.")

    changed = [
        (app_path, app_original, app_updated),
        (renderer_path, renderer_original, renderer_updated),
        (optics_path, optics_original, optics_updated),
    ]
    changed = [(p, old, new) for p, old, new in changed if old != new]

    # Make all backups first; then write the validated files.
    backups: list[Path] = []
    for path, _, _ in changed:
        backups.append(backup(path))
    for path, _, new in changed:
        path.write_text(new, encoding="utf-8")

    print("Simple bright Sun / black eclipse Moon V4 installed successfully.")
    print("Changes:")
    print("  - Replaced the orange photographic Sun texture with a clean, luminous white-gold solar ball.")
    print("  - Uses the DE440 apparent angular diameters directly; no arbitrary size multiplier or viewport cap.")
    print("  - Composites the Moon's opaque black silhouette into the solar disc in one screen-space image.")
    print("  - Clips the silhouette to the solar limb: only the lunar part crossing the photosphere is visible.")
    print("  - Keeps the normal textured/phase-lit Moon outside solar eclipses.")
    print("  - Disables the solar corona completely; Bailey's Beads and Diamond Ring remain enabled.")
    print("  - Hides floating Sun/Moon name tags while keeping other planet labels.")
    print("  - Preserves DE440 positions, eclipse coverage and existing camera/observer logic.")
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
