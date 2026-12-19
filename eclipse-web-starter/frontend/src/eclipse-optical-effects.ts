import {
  BillboardCollection,
  Cartesian3,
  Color,
  HorizontalOrigin,
  VerticalOrigin,
  type Viewer,
} from 'cesium';

/**
 * REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1
 * REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4
 * Camera-proxy depth keeps the physical Sun behind the Moon during an eclipse.
 * The proxy's radius is scaled by the same factor, so its angular diameter is
 * unchanged. This is only a rendering offset; DE440 positions remain physical.
 */
// REALISTIC_SUN_MOON_ANGULAR_DISCS_V3
export const SOLAR_PROXY_DEPTH_OFFSET_M = 250_000;

const PI = Math.PI;
const DEG = PI / 180;
const BEAD_POSITION_ANGLES_DEG = [10, -5, 22, -23, 32, -31] as const;
const DIAMOND_EDGE_OFFSET_DEG = 0.3; // Exact angular offset used by the Unreal implementation.
const BAILEY_EDGE_OFFSET_DEG = 0.28; // Exact angular offset used by the Unreal implementation.
const DIAMOND_START_COVERAGE = 0.997;   // 99.7%, matching the supplied Unreal logic.
const BEADS_START_COVERAGE = 0.99925;   // 99.925%, matching the supplied Unreal logic.
const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;

type EclipseOpticalUpdate = {
  cameraPositionEcef: Cartesian3;
  observerPositionEcef: Cartesian3;
  sunEcef: Cartesian3;
  moonEcef: Cartesian3;
  sunRadiusKm: number;
  moonRadiusKm: number;
  visualDistanceM: number;
  enabled: boolean;
};

type EclipseBillboard = ReturnType<BillboardCollection['add']>;

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(maximum, Math.max(minimum, value));
}

function createCanvas(size: number, draw: (ctx: CanvasRenderingContext2D, size: number) => void): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Canvas 2D context is unavailable for solar-eclipse optical effects.');
  draw(context, size);
  return canvas;
}

function createDiamondCanvas(): HTMLCanvasElement {
  return createCanvas(192, (ctx, size) => {
    const c = size / 2;
    const glow = ctx.createRadialGradient(c, c, 0, c, c, c * 0.98);
    glow.addColorStop(0, 'rgba(255,255,255,1)');
    glow.addColorStop(0.055, 'rgba(255,255,246,0.98)');
    glow.addColorStop(0.16, 'rgba(255,238,190,0.74)');
    glow.addColorStop(0.36, 'rgba(255,218,140,0.2)');
    glow.addColorStop(1, 'rgba(255,210,120,0)');
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, size, size);
    ctx.save();
    ctx.translate(c, c);
    ctx.globalCompositeOperation = 'lighter';
    for (let i = 0; i < 12; i += 1) {
      const angle = (i / 12) * Math.PI * 2;
      const longRay = i % 3 === 0;
      const length = longRay ? c * 0.9 : c * 0.47;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(Math.cos(angle) * length, Math.sin(angle) * length);
      ctx.strokeStyle = longRay ? 'rgba(255,255,245,0.62)' : 'rgba(255,239,205,0.24)';
      ctx.lineWidth = longRay ? 2.0 : 1.1;
      ctx.stroke();
    }
    const core = ctx.createRadialGradient(0, 0, 0, 0, 0, c * 0.16);
    core.addColorStop(0, 'rgba(255,255,255,1)');
    core.addColorStop(0.45, 'rgba(255,252,226,0.96)');
    core.addColorStop(1, 'rgba(255,226,160,0)');
    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(0, 0, c * 0.16, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  });
}

function createBeadCanvas(): HTMLCanvasElement {
  return createCanvas(96, (ctx, size) => {
    const c = size / 2;
    const glow = ctx.createRadialGradient(c, c, 0, c, c, c);
    glow.addColorStop(0, 'rgba(255,255,255,1)');
    glow.addColorStop(0.12, 'rgba(255,255,246,0.98)');
    glow.addColorStop(0.28, 'rgba(255,239,194,0.82)');
    glow.addColorStop(0.55, 'rgba(255,205,122,0.24)');
    glow.addColorStop(1, 'rgba(255,190,100,0)');
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, size, size);
  });
}

function createCoronaCanvas(): HTMLCanvasElement {
  return createCanvas(512, (ctx, size) => {
    const c = size / 2;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    // Soft, structured ring. The dark centre is deliberately transparent so
    // the foreground Moon proxy supplies the real lunar silhouette.
    const ring = ctx.createRadialGradient(c, c, c * 0.28, c, c, c * 0.56);
    ring.addColorStop(0, 'rgba(255,255,255,0)');
    ring.addColorStop(0.20, 'rgba(255,255,255,0)');
    ring.addColorStop(0.37, 'rgba(255,246,222,0.10)');
    ring.addColorStop(0.46, 'rgba(255,250,238,0.92)');
    ring.addColorStop(0.53, 'rgba(211,224,255,0.24)');
    ring.addColorStop(0.72, 'rgba(255,234,201,0.05)');
    ring.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = ring;
    ctx.fillRect(0, 0, size, size);

    // Fine, uneven coronal streamers, intentionally subtle rather than a solid halo.
    for (let i = 0; i < 88; i += 1) {
      const angle = (i / 88) * Math.PI * 2;
      const jitter = 0.04 * Math.sin(i * 2.173) + 0.025 * Math.cos(i * 1.317);
      const inner = c * (0.405 + jitter * 0.2);
      const outer = c * (0.52 + 0.13 * (0.5 + 0.5 * Math.sin(i * 1.91)));
      ctx.beginPath();
      ctx.moveTo(c + Math.cos(angle) * inner, c + Math.sin(angle) * inner);
      ctx.lineTo(c + Math.cos(angle) * outer, c + Math.sin(angle) * outer);
      ctx.strokeStyle = `rgba(255,246,224,${0.06 + 0.16 * (0.5 + 0.5 * Math.sin(i * 1.71))})`;
      ctx.lineWidth = 0.8 + (i % 4) * 0.45;
      ctx.stroke();
    }

    const centreGlow = ctx.createRadialGradient(c, c, c * 0.28, c, c, c * 0.47);
    centreGlow.addColorStop(0, 'rgba(255,255,255,0)');
    centreGlow.addColorStop(0.76, 'rgba(255,249,238,0.02)');
    centreGlow.addColorStop(0.93, 'rgba(255,250,240,0.45)');
    centreGlow.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = centreGlow;
    ctx.fillRect(0, 0, size, size);
    ctx.restore();
  });
}

function circleOverlapArea(r1: number, r2: number, separation: number): number {
  if (separation >= r1 + r2) return 0;
  if (separation <= Math.abs(r1 - r2)) {
    const contained = Math.min(r1, r2);
    return PI * contained * contained;
  }
  const d = Math.max(separation, 1e-12);
  const r12 = r1 * r1;
  const r22 = r2 * r2;
  const x1 = (d * d + r12 - r22) / (2 * d);
  const x2 = d - x1;
  const h = Math.sqrt(Math.max(0, r12 - x1 * x1));
  return Math.max(0, r12 * Math.atan2(h, x1) + r22 * Math.atan2(h, x2) - d * h);
}

function rotateAroundAxis(vector: Cartesian3, axis: Cartesian3, angle: number): Cartesian3 {
  const cosine = Math.cos(angle);
  const sine = Math.sin(angle);
  const first = Cartesian3.multiplyByScalar(vector, cosine, new Cartesian3());
  const cross = Cartesian3.cross(axis, vector, new Cartesian3());
  Cartesian3.multiplyByScalar(cross, sine, cross);
  const third = Cartesian3.multiplyByScalar(
    axis,
    Cartesian3.dot(axis, vector) * (1 - cosine),
    new Cartesian3(),
  );
  Cartesian3.add(first, cross, first);
  Cartesian3.add(first, third, first);
  return Cartesian3.normalize(first, first);
}

function pointOnProxySphere(camera: Cartesian3, direction: Cartesian3, distance: number): Cartesian3 {
  return Cartesian3.add(
    camera,
    Cartesian3.multiplyByScalar(direction, distance, new Cartesian3()),
    new Cartesian3(),
  );
}

/**
 * Adds screen-faithful, metre-sized optical details to the same DE440 camera
 * proxies as the Sun and Moon. It never changes physical ephemeris positions.
 */
export class EclipseOpticalEffects {
  private readonly viewer: Viewer;
  private readonly collection: BillboardCollection;
  private readonly corona: EclipseBillboard;
  private readonly diamond: EclipseBillboard;
  private readonly beads: EclipseBillboard[];
  private destroyed = false;

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.collection = viewer.scene.primitives.add(new BillboardCollection());
    this.corona = this.collection.add({
      image: createCoronaCanvas(),
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: true,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
    this.diamond = this.collection.add({
      image: createDiamondCanvas(),
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: true,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
    const beadImage = createBeadCanvas();
    this.beads = BEAD_POSITION_ANGLES_DEG.map(() => this.collection.add({
      image: beadImage,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: true,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    }));
  }

  update(input: EclipseOpticalUpdate): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    if (!input.enabled || !(input.visualDistanceM > 0)) {
      this.hide();
      return;
    }

    const observerToSun = Cartesian3.subtract(input.sunEcef, input.observerPositionEcef, new Cartesian3());
    const observerToMoon = Cartesian3.subtract(input.moonEcef, input.observerPositionEcef, new Cartesian3());
    const sunDistance = Cartesian3.magnitude(observerToSun);
    const moonDistance = Cartesian3.magnitude(observerToMoon);
    const sunRadiusM = input.sunRadiusKm * 1000;
    const moonRadiusM = input.moonRadiusKm * 1000;
    if (!(sunDistance > sunRadiusM && moonDistance > moonRadiusM && moonDistance < sunDistance)) {
      this.hide();
      return;
    }

    Cartesian3.divideByScalar(observerToSun, sunDistance, observerToSun);
    Cartesian3.divideByScalar(observerToMoon, moonDistance, observerToMoon);
    const separation = Math.atan2(
      Cartesian3.magnitude(Cartesian3.cross(observerToSun, observerToMoon, new Cartesian3())),
      clamp(Cartesian3.dot(observerToSun, observerToMoon), -1, 1),
    );
    const sunAngularRadius = Math.asin(clamp(sunRadiusM / sunDistance, 0, 0.999999999));
    const moonAngularRadius = Math.asin(clamp(moonRadiusM / moonDistance, 0, 0.999999999));
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    const coverage = clamp(overlap / (PI * sunAngularRadius * sunAngularRadius), 0, 1);
    const totalityCapable = moonAngularRadius >= sunAngularRadius;
    const isTotality = totalityCapable && separation + sunAngularRadius <= moonAngularRadius + 1e-11;

    if (coverage < DIAMOND_START_COVERAGE || !totalityCapable) {
      this.hide();
      return;
    }

    // Reuse the same observer-based DE440 directions as the Sun/Moon discs.
    // Camera-relative vectors would create a parallax mismatch between the photosphere,
    // lunar silhouette, Bailey beads and diamond-ring flash.
    const cameraToSun = Cartesian3.clone(observerToSun, new Cartesian3());
    const cameraToMoon = Cartesian3.clone(observerToMoon, new Cartesian3());

    const sunProxyDistance = input.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M;
    const sunProxyRadius = Math.tan(sunAngularRadius) * sunProxyDistance;
    const moonProxyRadius = Math.tan(moonAngularRadius) * input.visualDistanceM;
    const moonProxyCenter = pointOnProxySphere(input.cameraPositionEcef, cameraToMoon, input.visualDistanceM);

    // The totality corona sits behind the Moon so the lunar disc naturally masks
    // its centre through Cesium's depth buffer.
    // REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4: solar corona intentionally disabled.
    // Keep Bailey's Beads and the Diamond Ring, but do not draw a corona at totality.
    const coronaTotalAlpha = 0;
    if (coronaTotalAlpha > 0) {
      this.corona.show = true;
      // Place the corona just behind the lunar silhouette but still in front of
      // the solar photosphere proxy, so the Moon masks the centre and the corona remains visible outside its limb.
      const coronaDepth = input.visualDistanceM + Math.min(SOLAR_PROXY_DEPTH_OFFSET_M * 0.5, moonProxyRadius * 0.35);
      this.corona.position = pointOnProxySphere(input.cameraPositionEcef, cameraToMoon, coronaDepth);
      this.corona.width = Math.max(1, 2 * moonProxyRadius * 2.6);
      this.corona.height = this.corona.width;
      this.corona.color = new Color(1, 1, 1, coronaTotalAlpha);
    } else {
      this.corona.show = false;
    }

    // Reproduce the supplied Unreal thresholds exactly: diamond flash from
    // 99.700% to 99.925%; six Bailey beads from 99.925% to 99.999%.
    const showDiamond = coverage >= DIAMOND_START_COVERAGE && coverage < BEADS_START_COVERAGE && !isTotality;
    if (showDiamond) {
      const alphaT = clamp((coverage - DIAMOND_START_COVERAGE) /
        (BEADS_START_COVERAGE - DIAMOND_START_COVERAGE), 0, 1);
      const pulse = Math.sin(alphaT * PI);
      const rotationAxis = Cartesian3.cross(cameraToMoon, cameraToSun, new Cartesian3());
      if (Cartesian3.magnitudeSquared(rotationAxis) > 1e-20) Cartesian3.normalize(rotationAxis, rotationAxis);
      else {
        const fallback = Math.abs(cameraToMoon.z) < 0.9 ? Cartesian3.UNIT_Z : Cartesian3.UNIT_Y;
        Cartesian3.normalize(Cartesian3.cross(cameraToMoon, fallback, rotationAxis), rotationAxis);
      }
      const diamondDirection = rotateAroundAxis(cameraToMoon, rotationAxis, DIAMOND_EDGE_OFFSET_DEG * DEG);
      this.diamond.show = pulse > 0.001;
      this.diamond.position = pointOnProxySphere(input.cameraPositionEcef, diamondDirection, input.visualDistanceM + 2_500);
      // Larger than the photosphere so the star-shaped flash extends beyond the limb.
      this.diamond.width = Math.max(1, 2 * sunProxyRadius * 1.75);
      this.diamond.height = this.diamond.width;
      this.diamond.color = new Color(1, 0.98, 0.88, clamp(pulse, 0, 1));
      this.diamond.scale = 0.72 + pulse * 0.55;
    } else {
      this.diamond.show = false;
    }

    const showBeads = coverage >= BEADS_START_COVERAGE && coverage <= OPTICAL_EFFECTS_END_COVERAGE && !isTotality;
    if (showBeads) {
      const beadT = clamp((coverage - BEADS_START_COVERAGE) /
        (OPTICAL_EFFECTS_END_COVERAGE - BEADS_START_COVERAGE), 0, 1);
      const beadCurve = Math.sin(beadT * PI);
      const rotationAxis = Cartesian3.cross(cameraToMoon, cameraToSun, new Cartesian3());
      if (Cartesian3.magnitudeSquared(rotationAxis) > 1e-20) Cartesian3.normalize(rotationAxis, rotationAxis);
      else {
        const fallback = Math.abs(cameraToMoon.z) < 0.9 ? Cartesian3.UNIT_Z : Cartesian3.UNIT_Y;
        Cartesian3.normalize(Cartesian3.cross(cameraToMoon, fallback, rotationAxis), rotationAxis);
      }
      const baseDirection = rotateAroundAxis(cameraToMoon, rotationAxis, BAILEY_EDGE_OFFSET_DEG * DEG);
      const timeSeconds = performance.now() / 1000;
      const beadWidth = Math.max(1, 2 * sunProxyRadius * 0.12);
      for (let i = 0; i < this.beads.length; i += 1) {
        const beadDirection = rotateAroundAxis(baseDirection, cameraToMoon, BEAD_POSITION_ANGLES_DEG[i] * DEG);
        const flicker = 0.8 + 0.2 * Math.abs(Math.sin(timeSeconds * (10 + i * 2)));
        const alpha = clamp(beadCurve * flicker, 0, 1);
        const bead = this.beads[i];
        bead.show = alpha > 0.001;
        bead.position = pointOnProxySphere(input.cameraPositionEcef, beadDirection, input.visualDistanceM + 2_500);
        bead.width = beadWidth;
        bead.height = beadWidth;
        bead.color = new Color(1, 0.96, 0.82, alpha);
      }
    } else {
      for (const bead of this.beads) bead.show = false;
    }

    this.viewer.scene.requestRender();
  }

  hide(): void {
    if (this.destroyed) return;
    this.corona.show = false;
    this.diamond.show = false;
    for (const bead of this.beads) bead.show = false;
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) this.viewer.scene.primitives.remove(this.collection);
  }
}
