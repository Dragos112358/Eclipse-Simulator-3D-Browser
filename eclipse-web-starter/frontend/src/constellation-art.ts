// CONSTELLATION_ART_OVERLAY_V1
// Stellarium Western constellation illustrations on an Earth-centred celestial sphere.
import {
  BillboardCollection,
  Cartesian3,
  Cartographic,
  Color,
  Ellipsoid,
  JulianDate,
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
  baseWidthM: number;
  baseHeightM: number;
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

function solarAltitudeDegrees(date: Date, latitude: number, longitude: number): number {
  const radians = (degrees: number) => degrees * DEG;
  const normalize = (degrees: number) => ((degrees % 360.0) + 360.0) % 360.0;
  const jd = date.getTime() / 86_400_000 + 2_440_587.5;
  const t = (jd - 2_451_545.0) / 36_525.0;
  const meanLongitude = normalize(280.46646 + t * (36_000.76983 + t * 0.0003032));
  const meanAnomaly = radians(normalize(357.52911 + t * (35_999.05029 - 0.0001537 * t)));
  const eccentricity = 0.016708634 - t * (0.000042037 + 0.0000001267 * t);
  const centre = Math.sin(meanAnomaly) * (1.914602 - t * (0.004817 + 0.000014 * t))
    + Math.sin(2 * meanAnomaly) * (0.019993 - 0.000101 * t)
    + Math.sin(3 * meanAnomaly) * 0.000289;
  const omega = radians(125.04 - 1934.136 * t);
  const apparentLongitude = radians(meanLongitude + centre - 0.00569 - 0.00478 * Math.sin(omega));
  const meanObliquitySeconds = 21.448 - t * (46.8150 + t * (0.00059 - t * 0.001813));
  const meanObliquity = 23 + (26 + meanObliquitySeconds / 60) / 60;
  const obliquity = radians(meanObliquity + 0.00256 * Math.cos(omega));
  const declination = Math.asin(Math.sin(obliquity) * Math.sin(apparentLongitude));
  const y = Math.tan(obliquity / 2) ** 2;
  const meanLongitudeRad = radians(meanLongitude);
  const equationOfTime = 4 * (180 / Math.PI) * (
    y * Math.sin(2 * meanLongitudeRad) - 2 * eccentricity * Math.sin(meanAnomaly)
    + 4 * eccentricity * y * Math.sin(meanAnomaly) * Math.cos(2 * meanLongitudeRad)
    - 0.5 * y * y * Math.sin(4 * meanLongitudeRad)
    - 1.25 * eccentricity * eccentricity * Math.sin(2 * meanAnomaly)
  );
  const utcMinutes = date.getUTCHours() * 60 + date.getUTCMinutes() + date.getUTCSeconds() / 60;
  const solarMinutes = ((utcMinutes + equationOfTime + 4 * longitude) % 1440 + 1440) % 1440;
  const hourAngle = radians(solarMinutes / 4 - 180);
  const lat = radians(latitude);
  const cosZenith = Math.sin(lat) * Math.sin(declination)
    + Math.cos(lat) * Math.cos(declination) * Math.cos(hourAngle);
  return Math.asin(clamp(cosZenith, -1, 1)) / DEG;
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

// Stellarium art is silver/white on black. Convert black pixels to alpha so the
// artwork floats over stars instead of covering them with opaque rectangles.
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
    const alpha = clamp((luminance - 7) / 248, 0, 1) * originalAlpha;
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
  private nightFactor = 1.0;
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
          const angle = clamp(entry.widthDegrees, 4, 28) * DEG;
          const baseWidthM = 2 * STAR_FIELD_SHELL_RADIUS_M * Math.tan(angle / 2);
          const aspect = (image.naturalWidth || image.width) / Math.max(1, image.naturalHeight || image.height);
          const baseHeightM = baseWidthM / Math.max(0.25, aspect);
          const billboard = this.collection.add({
            position: new Cartesian3(),
            image: rendered,
            width: baseWidthM * this.scale,
            height: baseHeightM * this.scale,
            sizeInMeters: true,
            rotation: (entry.rollDegrees ?? 0) * DEG,
            color: Color.WHITE.withAlpha(this.opacity),
            disableDepthTestDistance: 0.0,
            show: this.visible,
          });
          return { entry, billboard, position: new Cartesian3(), baseWidthM, baseHeightM };
        } catch (error) {
          failures.push(`${entry.iau}: ${error instanceof Error ? error.message : String(error)}`);
          return null;
        }
      }));
      for (const result of results) if (result) loaded.push(result);
    }

    if (this.destroyed || this.viewer.isDestroyed()) return 0;
    this.handles.push(...loaded);
    this.applyVisibility();
    this.viewer.scene.requestRender();
    if (failures.length) console.warn('[Constellation Art] Some images did not load:', failures);
    return loaded.length;
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.applyVisibility();
    this.requestRender();
  }

  setOpacity(opacity: number): void {
    this.opacity = clamp(opacity, 0.1, 1.0);
    for (const handle of this.handles) {
      handle.billboard.color = Color.WHITE.withAlpha(this.opacity * this.nightFactor);
    }
    this.requestRender();
  }

  setScale(scale: number): void {
    this.scale = clamp(scale, 0.5, 2.0);
    for (const handle of this.handles) {
      handle.billboard.width = handle.baseWidthM * this.scale;
      handle.billboard.height = handle.baseHeightM * this.scale;
    }
    this.requestRender();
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
  }

  private applyVisibility(): void {
    for (const handle of this.handles) {
      handle.billboard.show = this.visible && this.nightFactor > 0.015;
      handle.billboard.color = Color.WHITE.withAlpha(this.opacity * this.nightFactor);
    }
  }

  private requestRender(): void {
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  private update(time: JulianDate): void {
    if (this.destroyed || !this.visible || this.viewer.isDestroyed()) return;
    const cameraPosition = this.viewer.camera.positionWC;
    const cartographic = Cartographic.fromCartesian(cameraPosition, Ellipsoid.WGS84);
    const date = JulianDate.toDate(time);
    const inSpaceCamera = Boolean(cartographic && cartographic.height > 100_000);
    const sunAltitude = inSpaceCamera || !cartographic
      ? -90
      : solarAltitudeDegrees(date, cartographic.latitude / DEG, cartographic.longitude / DEG);
    const nextNightFactor = inSpaceCamera ? 1 : clamp((-sunAltitude - 3.0) / 12.0, 0, 1);
    if (Math.abs(nextNightFactor - this.nightFactor) > 0.015) {
      this.nightFactor = nextNightFactor;
      this.applyVisibility();
    }

    const gst = greenwichApparentSiderealRadians(time);
    const precession = precessionAngles(time);
    const radius = STAR_FIELD_SHELL_RADIUS_M;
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
      position.x = radius * cosDec * Math.cos(hourAngle);
      position.y = radius * cosDec * Math.sin(hourAngle);
      position.z = radius * Math.sin(apparentDec);
      handle.billboard.position = position;
    }
  }
}
