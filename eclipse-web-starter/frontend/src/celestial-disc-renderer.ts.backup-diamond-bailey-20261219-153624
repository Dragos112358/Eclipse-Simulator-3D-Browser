import {
  BillboardCollection,
  Cartesian3,
  HorizontalOrigin,
  PostProcessStage,
  VerticalOrigin,
  type Camera,
  type Viewer,
} from 'cesium';

// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4
// PURE_WHITE_SOLAR_DISC_AND_RELIABLE_EYE_ADAPTATION_V3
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
  sunRadiusKm?: number;
  moonRadiusKm?: number;
  visualDistanceM: number;
};

type DiscBillboard = ReturnType<BillboardCollection['add']>;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function canvasToDataUrl(canvas: HTMLCanvasElement): string {
  return canvas.toDataURL('image/png');
}

// SOLAR_RADIANCE_HALO_V1
// Independent screen-space aureole. It is not part of the solar photosphere
// and therefore cannot change the measured solar limb or the lunar mask.
function createSolarRadianceCanvas(): HTMLCanvasElement {
  const size = DISC_SIZE * 2;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Could not create the solar-radiance canvas.');
  const c = size * 0.5;
  const r = DISC_SIZE * 0.5;
  const gradient = ctx.createRadialGradient(c, c, r * 0.82, c, c, r * 1.94);
  // Extremely bright inner aureole, fading smoothly to transparent.
  gradient.addColorStop(0.00, 'rgba(255,255,255,1.00)');
  gradient.addColorStop(0.13, 'rgba(255,255,255,0.92)');
  gradient.addColorStop(0.31, 'rgba(255,255,248,0.62)');
  gradient.addColorStop(0.56, 'rgba(255,246,225,0.28)');
  gradient.addColorStop(0.78, 'rgba(255,235,200,0.10)');
  gradient.addColorStop(1.00, 'rgba(255,220,170,0.00)');
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, size, size);
  return canvas;
}

function createSunBallCanvas(): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create the solar-disc canvas.');
  const centre = DISC_SIZE * 0.5;
  const radius = centre - 1;

  // Deliberately a featureless, pure-white photosphere: no texture, radial
  // gradient, shaded limb, outline, glow or corona. The transparent canvas
  // boundary is the exact apparent solar limb; billboard size comes from DE440.
  context.clearRect(0, 0, DISC_SIZE, DISC_SIZE);
  context.fillStyle = '#FFFFFF';
  context.beginPath();
  context.arc(centre, centre, radius, 0, TWO_PI);
  context.fill();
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

// CELESTIAL_EYE_ADAPTATION_V1
// A scene-wide exposure compensation stage. It dims the rendered scene only
// when the solar disc occupies a substantial fraction of the camera viewport.
const EYE_ADAPTATION_FRAGMENT_SHADER = `
  uniform sampler2D colorTexture;
  in vec2 v_textureCoordinates;
  uniform float u_exposure;

  void main() {
    vec4 sceneColor = texture(colorTexture, v_textureCoordinates);
    vec3 adaptedColor = sceneColor.rgb * clamp(u_exposure, 0.08, 1.0);
    out_FragColor = vec4(adaptedColor, sceneColor.a);
  }
`;

function projectDirectionToScreen(direction: Cartesian3, camera: Camera, focalPixels: number): ScreenPoint | null {
  const forward = Cartesian3.normalize(Cartesian3.clone(camera.directionWC, new Cartesian3()), new Cartesian3());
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
  private readonly sunRadiance: DiscBillboard;
  private readonly solarRadianceCanvas = createSolarRadianceCanvas();
  private readonly solarRadianceImageUrl = canvasToDataUrl(this.solarRadianceCanvas);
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
  private readonly eyeAdaptationStage: ReturnType<Viewer['scene']['postProcessStages']['add']>;
  private eyeExposure = 1.0;
  private lastEyeAdaptationAt = 0;

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    const eyeStage = viewer.scene.postProcessStages.add(new PostProcessStage({
      name: 'eclipse-simulator-solar-eye-adaptation',
      fragmentShader: EYE_ADAPTATION_FRAGMENT_SHADER,
      uniforms: {
        u_exposure: () => this.eyeExposure,
      },
    }));
    eyeStage.enabled = true;
    this.eyeAdaptationStage = eyeStage;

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
    // Independent halo: add it before the opaque Sun/Moon discs, so the
    // exact white photosphere and the black lunar silhouette stay in front.
    this.sunRadiance = this.collection.add({
      image: this.solarRadianceImageUrl,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: false,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
      disableDepthTestDistance: Number.POSITIVE_INFINITY,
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

  // PURE_WHITE_SOLAR_DISC_AND_RELIABLE_EYE_ADAPTATION_V3
  update(frame: CelestialDiscFrame): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    if (!(frame.visualDistanceM > 0) ||
        !(frame.sunAngularDiameterDeg > 0) || !(frame.moonAngularDiameterDeg > 0)) {
      this.hide();
      return;
    }

    // Use the real Cesium camera origin for both apparent directions and
    // occultation. The drone observer and camera can be at different places;
    // mixing those origins shifts the lunar silhouette away from the Sun.
    const cameraToSun = Cartesian3.subtract(frame.sunEcef, frame.cameraPositionEcef, new Cartesian3());
    const cameraToMoon = Cartesian3.subtract(frame.moonEcef, frame.cameraPositionEcef, new Cartesian3());
    const cameraSunDistance = Cartesian3.magnitude(cameraToSun);
    const cameraMoonDistance = Cartesian3.magnitude(cameraToMoon);
    if (!(cameraSunDistance > 0 && cameraMoonDistance > 0) ||
        !Number.isFinite(cameraSunDistance) || !Number.isFinite(cameraMoonDistance)) {
      this.hide();
      return;
    }
    Cartesian3.divideByScalar(cameraToSun, cameraSunDistance, cameraToSun);
    Cartesian3.divideByScalar(cameraToMoon, cameraMoonDistance, cameraToMoon);

    // Prefer physical DE440 radii and camera distances; the supplied angular
    // diameters are a fallback for older callers without radii in the frame.
    const sunRadiusM = Math.max(1, (frame.sunRadiusKm ?? 695_700) * 1000);
    const moonRadiusM = Math.max(1, (frame.moonRadiusKm ?? 1_737.4) * 1000);
    const sunAngularRadius = frame.sunRadiusKm
      ? Math.asin(clamp(sunRadiusM / cameraSunDistance, 0, 0.999999999))
      : frame.sunAngularDiameterDeg * PI / 360;
    const moonAngularRadius = frame.moonRadiusKm
      ? Math.asin(clamp(moonRadiusM / cameraMoonDistance, 0, 0.999999999))
      : frame.moonAngularDiameterDeg * PI / 360;
    const separation = Math.atan2(
      Cartesian3.magnitude(Cartesian3.cross(cameraToSun, cameraToMoon, new Cartesian3())),
      clamp(Cartesian3.dot(cameraToSun, cameraToMoon), -1, 1),
    );
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    const coverage = clamp(overlap / (PI * sunAngularRadius * sunAngularRadius), 0, 1);
    // The Moon is a foreground silhouette only when it is actually closer to
    // the camera and its apparent disc intersects the apparent solar disc.
    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;
    const sunAngularDiameterDeg = sunAngularRadius * 360 / PI;
    const moonAngularDiameterDeg = moonAngularRadius * 360 / PI;

    const sunPixels = angularDiameterPixels(frame.camera, this.viewer, sunAngularDiameterDeg);
    const moonPixels = angularDiameterPixels(frame.camera, this.viewer, moonAngularDiameterDeg);
    const sunRadiusPixels = sunPixels * 0.5;
    const moonRadiusPixels = moonPixels * 0.5;

    this.sunDisc.position = pointOnRay(
      frame.cameraPositionEcef,
      cameraToSun,
      frame.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M,
    );
    this.moonDisc.position = pointOnRay(
      frame.cameraPositionEcef,
      cameraToMoon,
      frame.visualDistanceM,
    );
    this.sunDisc.width = sunPixels;
    this.sunDisc.height = sunPixels;
    // About 3.85x solar diameter: dramatic bloom without enlarging the Sun.
    this.sunRadiance.position = this.sunDisc.position;
    this.sunRadiance.width = sunPixels * 3.85;
    this.sunRadiance.height = sunPixels * 3.85;
    this.sunRadiance.show = true;
    this.moonDisc.width = moonPixels;
    this.moonDisc.height = moonPixels;

    const focalPixels = focalLengthPixels(frame.camera, this.viewer);
    const sunScreen = projectDirectionToScreen(cameraToSun, frame.camera, focalPixels);
    const moonScreen = projectDirectionToScreen(cameraToMoon, frame.camera, focalPixels);
    if (!sunScreen) {
      this.updateEyeAdaptation(0, false, 0, 0);
      this.sunDisc.show = false;
      this.sunRadiance.show = false;
      this.moonDisc.show = false;
      return;
    }

    const viewportWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const viewportHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const sunOnScreen =
      Math.abs(sunScreen.x) <= viewportWidth * 0.5 + sunRadiusPixels &&
      Math.abs(sunScreen.y) <= viewportHeight * 0.5 + sunRadiusPixels;
    this.updateEyeAdaptation(sunPixels, sunOnScreen, sunScreen.x, sunScreen.y);

    this.sunDisc.show = true;
    if (eclipsing && moonScreen) {
      // Never show a separately lit Moon over an eclipse. Composite a fully
      // opaque black lunar circle into the white solar disc and clip it to the
      // exact solar limb. Force the first composite immediately on entry.
      this.moonDisc.show = false;
      const deltaX = moonScreen.x - sunScreen.x;
      const deltaY = moonScreen.y - sunScreen.y;
      const key = [deltaX, deltaY, moonRadiusPixels, sunRadiusPixels]
        .map((value) => Math.round(value * 8) / 8).join(':');
      const now = performance.now();
      const enteringEclipse = this.lastSolarCompositeKey.length === 0 || this.sunDisc.image === this.sunImageUrl;
      if (key !== this.lastSolarCompositeKey &&
          (enteringEclipse || now - this.lastSolarCompositeUpdateAt >= 1000 / 30)) {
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
      } else if (this.sunDisc.image !== this.solarCompositeImageUrl) {
        this.sunDisc.image = this.solarCompositeImageUrl;
      }
    } else {
      this.moonDisc.show = Boolean(moonScreen);
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      this.lastSolarCompositeKey = '';
    }

    // The Moon's photographic phase is only used outside a solar eclipse.
    // During any overlap, the Moon remains an opaque black silhouette.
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

  private updateEyeAdaptation(
    sunDiameterPixels: number,
    sunVisible: boolean,
    sunScreenX: number,
    sunScreenY: number,
  ): void {
    const now = performance.now();
    const dt = this.lastEyeAdaptationAt > 0
      ? clamp((now - this.lastEyeAdaptationAt) / 1000, 0, 0.15)
      : 1 / 60;
    this.lastEyeAdaptationAt = now;

    const width = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const height = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const viewportMin = Math.max(1, Math.min(width, height));
    const halfDiagonal = Math.max(1, Math.hypot(width * 0.5, height * 0.5));
    const centreOffset = sunVisible ? Math.hypot(sunScreenX, sunScreenY) / halfDiagonal : 1;

    // Strong, visible adaptation whenever the camera looks toward the Sun.
    // Apparent size adds more exposure reduction during a tight close-up.
    const gaze = 1 - clamp((centreOffset - 0.04) / 0.78, 0, 1);
    const smoothGaze = gaze * gaze * (3 - 2 * gaze);
    const solarFraction = sunVisible ? sunDiameterPixels / viewportMin : 0;
    const size = clamp((solarFraction - 0.002) / 0.045, 0, 1);
    const smoothSize = size * size * (3 - 2 * size);
    const stimulus = sunVisible ? clamp(smoothGaze * (0.78 + 0.22 * smoothSize), 0, 1) : 0;
    const targetExposure = 1.0 - 0.78 * stimulus;

    // Adapt quickly to bright direct sunlight and recover more slowly after
    // looking away, like a simple camera/eye exposure response.
    const timeConstant = targetExposure < this.eyeExposure ? 0.12 : 1.05;
    const blend = 1 - Math.exp(-dt / timeConstant);
    this.eyeExposure += (targetExposure - this.eyeExposure) * blend;
    if (Math.abs(targetExposure - this.eyeExposure) < 0.001) this.eyeExposure = targetExposure;

    // Keep the post-process stage enabled at all times. At exposure 1.0 it is
    // a no-op; this avoids pipeline toggling and makes adaptation immediately
    // visible on the next render.
    this.eyeAdaptationStage.enabled = true;
  }

  hide(): void {
    if (this.destroyed) return;
    this.updateEyeAdaptation(0, false, 0, 0);
    this.sunDisc.show = false;
    this.sunRadiance.show = false;
    this.moonDisc.show = false;
    this.viewer.scene.requestRender();
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.primitives.remove(this.collection);
      this.viewer.scene.postProcessStages.remove(this.eyeAdaptationStage);
    }
  }
}
