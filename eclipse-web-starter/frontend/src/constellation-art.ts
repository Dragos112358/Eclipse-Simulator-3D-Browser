// CONSTELLATION_ART_OVERLAY_V2
// Stellarium Western illustrations on the same Earth-centred celestial sphere as the star catalogue.
// Billboards use screen-space dimensions derived from angular width. Cesium's
// packed size-in-metres billboard attributes are not suitable for 10^10 m quads.
import {
  BillboardCollection,
  Cartesian3,
  Color,
  JulianDate,
  Math as CesiumMath,
  type Billboard,
  type Viewer,
} from 'cesium';
import { STAR_FIELD_SHELL_RADIUS_M } from './star-field';

const DEG = Math.PI / 180;
const HOUR = Math.PI / 12;
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

export type ConstellationArtEntry = {
  iau: string;
  name: string;
  raHours: number;
  decDegrees: number;
  image: string;
  widthDegrees: number;
  rollDegrees?: number;
  removeBlackBackground?: boolean;
};

type ArtHandle = {
  entry: ConstellationArtEntry;
  billboard: Billboard;
  position: Cartesian3;
  aspectRatio: number;
};

function precessionAngles(time: JulianDate): { zeta: number; z: number; theta: number } {
  const date = JulianDate.toDate(time);
  const jd = date.getTime() / 86_400_000 + 2_440_587.5;
  const t = (jd - 2_451_545.0) / 36_525.0;
  const arcsec = DEG / 3600.0;
  return {
    zeta: (2306.2181 * t + 0.30188 * t * t + 0.017998 * t * t * t) * arcsec,
    z: (2306.2181 * t + 1.09468 * t * t + 0.018203 * t * t * t) * arcsec,
    theta: (2004.3109 * t - 0.42665 * t * t - 0.041833 * t * t * t) * arcsec,
  };
}

function greenwichApparentSiderealRadians(time: JulianDate): number {
  const date = JulianDate.toDate(time);
  const jd = date.getTime() / 86_400_000 + 2_440_587.5;
  const days = jd - 2_451_545.0;
  const centuries = days / 36_525.0;
  const gmstDegrees = 280.46061837 + 360.98564736629 * days
    + 0.000387933 * centuries * centuries - (centuries * centuries * centuries) / 38_710_000.0;
  const radians = (degrees: number) => degrees * DEG;
  const meanSunLongitude = radians(280.4665 + 36_000.7698 * centuries);
  const meanMoonLongitude = radians(218.3165 + 481_267.8813 * centuries);
  const node = radians(125.04452 - 1_934.136261 * centuries);
  const deltaPsi = -17.20 * Math.sin(node) - 1.32 * Math.sin(2 * meanSunLongitude)
    - 0.23 * Math.sin(2 * meanMoonLongitude) + 0.21 * Math.sin(2 * node);
  const meanObliquity = 23.0 + (26.0 + (21.448 - 46.8150 * centuries
    - 0.00059 * centuries * centuries + 0.001813 * centuries * centuries * centuries) / 60.0) / 60.0;
  const apparentDegrees = gmstDegrees + (deltaPsi / 3600.0) * Math.cos(radians(meanObliquity));
  return (((apparentDegrees % 360.0) + 360.0) % 360.0) * DEG;
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.decoding = 'async';
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error(`Could not load constellation art: ${url}`));
    image.src = url;
  });
}

// Stellarium illustrations are silver/white on black. Convert black pixels to
// alpha while preserving faint etched strokes and their antialiased edges.
function removeBlackBackground(source: HTMLImageElement): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = source.naturalWidth || source.width;
  canvas.height = source.naturalHeight || source.height;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) throw new Error('Canvas 2D context is unavailable for constellation art.');
  context.drawImage(source, 0, 0, canvas.width, canvas.height);
  const frame = context.getImageData(0, 0, canvas.width, canvas.height);
  const pixels = frame.data;
  for (let i = 0; i < pixels.length; i += 4) {
    const originalAlpha = pixels[i + 3] / 255;
    const luminance = Math.max(pixels[i], pixels[i + 1], pixels[i + 2]);
    const alpha = clamp((luminance - 5) / 245, 0, 1) * originalAlpha;
    pixels[i] = 220;
    pixels[i + 1] = 232;
    pixels[i + 2] = 247;
    pixels[i + 3] = Math.round(alpha * 255);
  }
  context.putImageData(frame, 0, 0);
  return canvas;
}

export class ConstellationArtOverlay {
  private readonly viewer: Viewer;
  private readonly collection: BillboardCollection;
  private readonly handles: ArtHandle[] = [];
  private destroyed = false;
  private visible = false;
  private opacity = 0.72;
  private scale = 1.0;
  private loadedCount = 0;
  private readonly onPreUpdate = (_scene: unknown, time: JulianDate) => this.update(time);

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.collection = viewer.scene.primitives.add(new BillboardCollection()) as BillboardCollection;
    this.viewer.scene.preUpdate.addEventListener(this.onPreUpdate);
  }

  async load(manifestUrl: string): Promise<number> {
    const response = await fetch(manifestUrl);
    if (!response.ok) throw new Error(`Constellation art manifest failed (HTTP ${response.status}).`);
    const data = await response.json() as { constellations?: ConstellationArtEntry[] };
    const entries = Array.isArray(data.constellations) ? data.constellations : [];
    const baseUrl = manifestUrl.slice(0, manifestUrl.lastIndexOf('/') + 1);
    const loaded: ArtHandle[] = [];
    const failures: string[] = [];

    for (let offset = 0; offset < entries.length; offset += 8) {
      const batch = entries.slice(offset, offset + 8);
      const results = await Promise.all(batch.map(async (entry) => {
        try {
          const image = await loadImage(`${baseUrl}${entry.image}`);
          const rendered = entry.removeBlackBackground ? removeBlackBackground(image) : image;
          const aspectRatio = (image.naturalWidth || image.width) / Math.max(1, image.naturalHeight || image.height);
          // Pixel-sized billboards avoid precision/attribute-packing failures
          // caused by 10-billion-metre-wide quads at the celestial sphere radius.
          const billboard = this.collection.add({
            position: new Cartesian3(),
            image: rendered,
            width: 1,
            height: 1,
            sizeInMeters: false,
            rotation: (entry.rollDegrees ?? 0) * DEG,
            color: Color.WHITE.withAlpha(this.opacity),
            disableDepthTestDistance: 0.0,
            show: false,
          });
          return { entry, billboard, position: new Cartesian3(), aspectRatio };
        } catch (error) {
          failures.push(`${entry.iau}: ${error instanceof Error ? error.message : String(error)}`);
          return null;
        }
      }));
      for (const result of results) if (result) loaded.push(result);
    }

    if (this.destroyed || this.viewer.isDestroyed()) return 0;
    this.handles.push(...loaded);
    this.loadedCount = loaded.length;
    this.applyVisibility();
    this.requestRender();
    if (failures.length) console.warn('[Constellation Art] Some images did not load:', failures);
    console.info(`[Constellation Art] ${loaded.length}/${entries.length} images loaded from ${manifestUrl}.`);
    return loaded.length;
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.applyVisibility();
    this.requestRender();
  }

  setOpacity(opacity: number): void {
    this.opacity = clamp(opacity, 0.1, 1.0);
    for (const handle of this.handles) handle.billboard.color = Color.WHITE.withAlpha(this.opacity);
    this.requestRender();
  }

  setScale(scale: number): void {
    this.scale = clamp(scale, 0.5, 2.0);
    this.requestRender();
  }

  getLoadedCount(): number {
    return this.loadedCount;
  }

  isVisible(): boolean {
    return this.visible && this.handles.length > 0;
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.preUpdate.removeEventListener(this.onPreUpdate);
      this.viewer.scene.primitives.remove(this.collection);
    }
    this.handles.length = 0;
    this.loadedCount = 0;
  }

  private applyVisibility(): void {
    for (const handle of this.handles) {
      handle.billboard.show = this.visible;
      handle.billboard.color = Color.WHITE.withAlpha(this.opacity);
    }
  }

  private requestRender(): void {
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  private update(time: JulianDate): void {
    if (this.destroyed || !this.visible || this.viewer.isDestroyed() || this.handles.length === 0) return;

    const canvas = this.viewer.scene.canvas;
    const viewportWidth = Math.max(1, canvas.clientWidth);
    const viewportHeight = Math.max(1, canvas.clientHeight);
    const aspect = viewportWidth / viewportHeight;
    const frustum = this.viewer.camera.frustum;
    const rawFov = 'fov' in frustum && typeof frustum.fov === 'number'
      ? frustum.fov
      : CesiumMath.toRadians(60);
    const verticalFov = aspect >= 1
      ? 2 * Math.atan(Math.tan(rawFov / 2) / aspect)
      : rawFov;
    const focalPixels = viewportHeight / (2 * Math.tan(verticalFov / 2));
    const cameraPosition = this.viewer.camera.positionWC;

    const gst = greenwichApparentSiderealRadians(time);
    const precession = precessionAngles(time);

    for (const handle of this.handles) {
      const ra = handle.entry.raHours * HOUR;
      const dec = handle.entry.decDegrees * DEG;
      const alpha = ra + precession.zeta;
      const a = Math.cos(dec) * Math.sin(alpha);
      const b = Math.cos(precession.theta) * Math.cos(dec) * Math.cos(alpha)
        - Math.sin(precession.theta) * Math.sin(dec);
      const c = Math.sin(precession.theta) * Math.cos(dec) * Math.cos(alpha)
        + Math.cos(precession.theta) * Math.sin(dec);
      const apparentRa = Math.atan2(a, b) + precession.z;
      const apparentDec = Math.asin(clamp(c, -1, 1));
      const hourAngle = apparentRa - gst;
      const cosDec = Math.cos(apparentDec);
      const position = handle.position;
      position.x = STAR_FIELD_SHELL_RADIUS_M * cosDec * Math.cos(hourAngle);
      position.y = STAR_FIELD_SHELL_RADIUS_M * cosDec * Math.sin(hourAngle);
      position.z = STAR_FIELD_SHELL_RADIUS_M * Math.sin(apparentDec);
      handle.billboard.position = position;

      const distance = Math.max(1, Cartesian3.distance(cameraPosition, position));
      const halfAngularWidth = clamp(handle.entry.widthDegrees, 4, 28) * this.scale * DEG / 2;
      const widthPixels = 2 * focalPixels * Math.tan(halfAngularWidth)
        * (STAR_FIELD_SHELL_RADIUS_M / distance);
      const safeWidth = clamp(widthPixels, 8, viewportWidth * 1.5);
      handle.billboard.width = safeWidth;
      handle.billboard.height = safeWidth / Math.max(0.25, handle.aspectRatio);
    }
  }
}
