import {
  BillboardCollection,
  Cartesian3,
  HorizontalOrigin,
  VerticalOrigin,
  type Camera,
  type Viewer,
} from 'cesium';

// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4
// PURE_WHITE_SOLAR_DISC_WITHOUT_ADAPTIVE_EXPOSURE_V4
const MOON_TEXTURE_URL = '/textures/planets/Moon.jpg';
const DISC_SIZE = 512;
const SOLAR_PROXY_DEPTH_OFFSET_M = 250_000;
const PI = Math.PI;
const TWO_PI = PI * 2;

// ECLIPSE_NEW_MOON_PHASE_RENDERING_V4
// Mean apparent relative Sun-Moon motion is about 0.5 deg/hour.
// 1.55 deg is an approximate +/-3 hour window around new Moon.
const ECLIPSE_NEW_MOON_WINDOW_RAD = 1.55 * PI / 180;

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
  // SOLAR_DISC_NO_OUTLINE_V7: the transparent canvas edge defines the solar limb.
  return canvas;
}

function createBlackMoonCanvas(): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create the black lunar-silhouette canvas.');
  const centre = DISC_SIZE * 0.5;
  const radius = centre - 1;
  context.clearRect(0, 0, DISC_SIZE, DISC_SIZE);
  context.fillStyle = '#010205';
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
      // LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2
      // The unlit hemisphere is transparent in normal sky view, not painted black.
      const diffuse = nx * lx + ny * ly + nz * lz;
      const index = (py * DISC_SIZE + px) * 4;
      const terminatorAlpha = clamp((diffuse + 0.008) / 0.016, 0, 1);
      if (terminatorAlpha <= 0) {
        pixels[index + 3] = 0;
        continue;
      }
      const litDiffuse = Math.max(0, diffuse);
      const illumination = 0.055 + 0.945 * Math.pow(litDiffuse, 0.82);
      pixels[index] = Math.round(pixels[index] * illumination);
      pixels[index + 1] = Math.round(pixels[index + 1] * illumination);
      pixels[index + 2] = Math.round(pixels[index + 2] * illumination);
      pixels[index + 3] = Math.round(pixels[index + 3] * terminatorAlpha);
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
  private readonly blackMoonCanvas = createBlackMoonCanvas();
  private readonly blackMoonImageUrl = canvasToDataUrl(this.blackMoonCanvas);
  // Live screen-space layer; no per-frame dataURL decoding.
  private eclipseMoonOverlayCanvas: HTMLCanvasElement | null = null;
  private eclipseMoonOverlayContext: CanvasRenderingContext2D | null = null;
  private eclipseMoonOverlayParent: HTMLElement | null = null;
  private moonImage: HTMLImageElement | null = null;
  private lastMoonPhaseKey = '';
  private lastMoonPhaseUpdateAt = 0;
  private destroyed = false;

  constructor(viewer: Viewer) {
    this.viewer = viewer;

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
      if (this.moonDisc.image !== this.blackMoonImageUrl) {
        this.moonDisc.image = this.moonImageUrl;
      }
      this.viewer.scene.requestRender();
    } catch (error) {
      console.warn('[Celestial discs] Lunar texture unavailable; using a clean procedural Moon.', error);
    }
  }

  // PURE_WHITE_SOLAR_DISC_WITHOUT_ADAPTIVE_EXPOSURE_V4
  // STABLE_SOLAR_LUNAR_BILLBOARDS_V2
  // TEXTURED_ECLIPSE_MOON_V1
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
    // At a solar eclipse the Moon is at new phase. Suppress the tiny
    // phase crescent for an approximately +/-3 hour conjunction window.
    const nearNewMoonEclipseWindow = separation <= ECLIPSE_NEW_MOON_WINDOW_RAD;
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
    this.moonDisc.width = moonPixels;
    this.moonDisc.height = moonPixels;

    const focalPixels = focalLengthPixels(frame.camera, this.viewer);
    const sunScreen = projectDirectionToScreen(cameraToSun, frame.camera, focalPixels);
    const moonScreen = projectDirectionToScreen(cameraToMoon, frame.camera, focalPixels);
    const viewportWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const viewportHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    // CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1:
    // A projected direction is not enough: its disc must intersect the viewport.
    const sunOnScreen = Boolean(sunScreen) &&
      Math.abs(sunScreen!.x) <= viewportWidth * 0.5 + sunRadiusPixels &&
      Math.abs(sunScreen!.y) <= viewportHeight * 0.5 + sunRadiusPixels;
    const moonOnScreen = Boolean(moonScreen) &&
      Math.abs(moonScreen!.x) <= viewportWidth * 0.5 + moonRadiusPixels &&
      Math.abs(moonScreen!.y) <= viewportHeight * 0.5 + moonRadiusPixels;

    this.sunDisc.show = sunOnScreen; // CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1
    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
      // The Moon texture is drawn in screen space only while both bodies are visible.
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      this.moonDisc.show = false;
      this.drawTexturedEclipseMoon(sunScreen, moonScreen, sunPixels, moonPixels);
    } else {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      // A black eclipse overlay is never left behind after the Sun leaves the frame.
      this.moonDisc.show = moonOnScreen;
    }

    // The Moon's photographic phase is only used outside a solar eclipse.
    // During any overlap, the Moon remains an opaque black silhouette.
    if (!eclipsing && !nearNewMoonEclipseWindow && moonScreen && this.moonImage) {
      const moonToSun = Cartesian3.subtract(frame.sunEcef, frame.moonEcef, new Cartesian3());
      Cartesian3.normalize(moonToSun, moonToSun);
      const camera = frame.camera;
      const phaseKey = [
        Cartesian3.dot(moonToSun, camera.rightWC),
        Cartesian3.dot(moonToSun, camera.upWC),
        Cartesian3.dot(moonToSun, Cartesian3.negate(camera.directionWC, new Cartesian3())),
      ].map((value) => Math.round(value * 40)).join(':');
      const now = performance.now();
      if (phaseKey !== this.lastMoonPhaseKey && now - this.lastMoonPhaseUpdateAt >= 500) {
        this.lastMoonPhaseKey = phaseKey;
        this.lastMoonPhaseUpdateAt = now;
        this.moonCanvas = projectLitMoonDisc(this.moonBaseCanvas, camera, moonToSun);
        this.moonImageUrl = canvasToDataUrl(this.moonCanvas);
        this.moonDisc.image = this.moonImageUrl;
      }
    }

    this.viewer.scene.requestRender();
  }

  // Draw only the full black lunar silhouette clipped to the solar photosphere.
  // The phase-lit crescent is suppressed around new Moon, outside this overlap.
  // The remaining part of the Moon (outside the Sun) keeps the real texture/crescent.
  private drawBlackEclipseOverlap(
    sunScreen: { x: number; y: number },
    moonScreen: { x: number; y: number },
    sunDiameter: number,
    moonDiameter: number,
  ): void {
    const sceneCanvas = this.viewer.scene.canvas;
    const parent = sceneCanvas.parentElement;
    if (
      !parent ||
      !this.moonCanvas ||
      this.moonCanvas.width <= 0 ||
      this.moonCanvas.height <= 0 ||
      !Number.isFinite(sunDiameter) ||
      !Number.isFinite(moonDiameter) ||
      sunDiameter <= 0 ||
      moonDiameter <= 0
    ) {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
      return;
    }

    if (!this.eclipseMoonOverlayCanvas) {
      this.eclipseMoonOverlayCanvas = document.createElement('canvas');
      this.eclipseMoonOverlayCanvas.setAttribute('aria-hidden', 'true');
      this.eclipseMoonOverlayCanvas.style.position = 'absolute';
      this.eclipseMoonOverlayCanvas.style.pointerEvents = 'none';
      this.eclipseMoonOverlayCanvas.style.zIndex = '3';
      this.eclipseMoonOverlayCanvas.style.display = 'none';
      this.eclipseMoonOverlayContext = this.eclipseMoonOverlayCanvas.getContext('2d');
    }

    const overlay = this.eclipseMoonOverlayCanvas;
    const context = this.eclipseMoonOverlayContext;
    if (!context) {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
      return;
    }

    // Keep the overlay in the same CSS-pixel coordinate system as the renderer's
    // projected screen points; use DPR only for backing-store sharpness.
    if (this.eclipseMoonOverlayParent !== parent) {
      if (this.eclipseMoonOverlayCanvas.parentElement) {
        this.eclipseMoonOverlayCanvas.parentElement.removeChild(this.eclipseMoonOverlayCanvas);
      }
      if (window.getComputedStyle(parent).position === 'static') parent.style.position = 'relative';
      parent.appendChild(overlay);
      this.eclipseMoonOverlayParent = parent;
    }

    const canvasRect = sceneCanvas.getBoundingClientRect();
    const parentRect = parent.getBoundingClientRect();
    const cssWidth = sceneCanvas.clientWidth || sceneCanvas.width;
    const cssHeight = sceneCanvas.clientHeight || sceneCanvas.height;
    if (cssWidth <= 0 || cssHeight <= 0) {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
      return;
    }

    const pixelRatio = Math.max(1, Math.min(2, window.devicePixelRatio || 1));
    const backingWidth = Math.max(1, Math.round(cssWidth * pixelRatio));
    const backingHeight = Math.max(1, Math.round(cssHeight * pixelRatio));
    if (overlay.width !== backingWidth || overlay.height !== backingHeight) {
      overlay.width = backingWidth;
      overlay.height = backingHeight;
    }
    overlay.style.left = `${canvasRect.left - parentRect.left}px`;
    overlay.style.top = `${canvasRect.top - parentRect.top}px`;
    overlay.style.width = `${cssWidth}px`;
    overlay.style.height = `${cssHeight}px`;
    overlay.style.display = 'block';

    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, cssWidth, cssHeight);
    context.imageSmoothingEnabled = true;
    context.imageSmoothingQuality = 'high';

    // projectDirectionToScreen returns centre-relative drawing-buffer pixels,
    // with +Y upwards. Convert to canvas-local CSS pixels (+Y downwards).
    // This is essential on HiDPI/Windows display scaling and while zooming.
    const bufferWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const bufferHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const scaleX = cssWidth / bufferWidth;
    const scaleY = cssHeight / bufferHeight;

    const sunCenterX = cssWidth * 0.5 + sunScreen.x * scaleX;
    const sunCenterY = cssHeight * 0.5 - sunScreen.y * scaleY;
    const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;
    const moonCenterY = cssHeight * 0.5 - moonScreen.y * scaleY;

    const sunRadiusX = sunDiameter * scaleX * 0.5;
    const sunRadiusY = sunDiameter * scaleY * 0.5;
    const moonRadiusX = moonDiameter * scaleX * 0.5;
    const moonRadiusY = moonDiameter * scaleY * 0.5;

    // During the near-new-Moon window, do not draw the phase-lit texture
    // outside the solar disc. The only visible Moon is the black overlap.
    // Second pass: paint a complete black lunar silhouette only inside the
    // part of the Moon that overlaps the solar photosphere. This pass is
    // independent of lunar phase, so even a 1-5% crescent cannot punch holes
    // into the black silhouette covering the Sun.
    context.save();
    context.beginPath();
    context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY, 0, 0, Math.PI * 2);
    context.clip();
    context.beginPath();
    context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY, 0, 0, Math.PI * 2);
    context.fillStyle = '#010205';
    context.fill();
    context.restore();
  }

  // Draw the existing, phase-lit lunar texture above the solar photosphere.
  // The lunar area that overlaps the Sun is then masked to a true black silhouette.
  // The remaining part of the Moon (outside the Sun) keeps the real texture/crescent.
  // MOON_OVERLAY_CENTERED_SCREEN_TO_CSS_COORDINATES_V2
  // projectDirectionToScreen() returns pixels relative to the viewport centre,
  // with +Y pointing up. Canvas uses a top-left origin and +Y pointing down.
  // Convert both axes and drawing-buffer pixels to CSS pixels before drawing.
  private drawTexturedEclipseMoon(
    sunScreen: { x: number; y: number },
    moonScreen: { x: number; y: number },
    sunDiameter: number,
    moonDiameter: number,
  ): void {
    const sceneCanvas = this.viewer.scene.canvas;
    const parent = sceneCanvas.parentElement;
    if (
      !parent ||
      !this.moonCanvas ||
      this.moonCanvas.width <= 0 ||
      this.moonCanvas.height <= 0 ||
      !Number.isFinite(sunDiameter) ||
      !Number.isFinite(moonDiameter) ||
      sunDiameter <= 0 ||
      moonDiameter <= 0
    ) {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
      return;
    }

    if (!this.eclipseMoonOverlayCanvas) {
      this.eclipseMoonOverlayCanvas = document.createElement('canvas');
      this.eclipseMoonOverlayCanvas.setAttribute('aria-hidden', 'true');
      this.eclipseMoonOverlayCanvas.style.position = 'absolute';
      this.eclipseMoonOverlayCanvas.style.pointerEvents = 'none';
      this.eclipseMoonOverlayCanvas.style.zIndex = '3';
      this.eclipseMoonOverlayCanvas.style.display = 'none';
      this.eclipseMoonOverlayContext = this.eclipseMoonOverlayCanvas.getContext('2d');
    }

    const overlay = this.eclipseMoonOverlayCanvas;
    const context = this.eclipseMoonOverlayContext;
    if (!context) {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
      return;
    }

    if (this.eclipseMoonOverlayParent !== parent) {
      if (this.eclipseMoonOverlayCanvas.parentElement) {
        this.eclipseMoonOverlayCanvas.parentElement.removeChild(this.eclipseMoonOverlayCanvas);
      }
      if (window.getComputedStyle(parent).position === 'static') parent.style.position = 'relative';
      parent.appendChild(overlay);
      this.eclipseMoonOverlayParent = parent;
    }

    const canvasRect = sceneCanvas.getBoundingClientRect();
    const parentRect = parent.getBoundingClientRect();
    const cssWidth = sceneCanvas.clientWidth || sceneCanvas.width;
    const cssHeight = sceneCanvas.clientHeight || sceneCanvas.height;
    const drawingWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const drawingHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    if (cssWidth <= 0 || cssHeight <= 0) {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
      return;
    }

    const pixelRatio = Math.max(1, Math.min(2, window.devicePixelRatio || 1));
    const backingWidth = Math.max(1, Math.round(cssWidth * pixelRatio));
    const backingHeight = Math.max(1, Math.round(cssHeight * pixelRatio));
    if (overlay.width !== backingWidth || overlay.height !== backingHeight) {
      overlay.width = backingWidth;
      overlay.height = backingHeight;
    }
    overlay.style.left = `${canvasRect.left - parentRect.left}px`;
    overlay.style.top = `${canvasRect.top - parentRect.top}px`;
    overlay.style.width = `${cssWidth}px`;
    overlay.style.height = `${cssHeight}px`;
    overlay.style.display = 'block';

    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, cssWidth, cssHeight);
    context.imageSmoothingEnabled = true;
    context.imageSmoothingQuality = 'high';

    // Convert centered drawing-buffer coordinates to top-left CSS coordinates.
    // The projected Y axis is up, so invert it for Canvas.
    const scaleX = cssWidth / drawingWidth;
    const scaleY = cssHeight / drawingHeight;
    const sunCenterX = cssWidth * 0.5 + sunScreen.x * scaleX;
    const sunCenterY = cssHeight * 0.5 - sunScreen.y * scaleY;
    const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;
    const moonCenterY = cssHeight * 0.5 - moonScreen.y * scaleY;
    const sunWidthCss = sunDiameter * scaleX;
    const sunHeightCss = sunDiameter * scaleY;
    const moonWidthCss = moonDiameter * scaleX;
    const moonHeightCss = moonDiameter * scaleY;

    // First draw the actual phase-lit Moon at its projected screen position.
    context.drawImage(
      this.moonCanvas,
      moonCenterX - moonWidthCss * 0.5,
      moonCenterY - moonHeightCss * 0.5,
      moonWidthCss,
      moonHeightCss,
    );

    // Then blacken only the Moon/Sun intersection. Both ellipses use the exact
    // same coordinate conversion, preventing the overlay from drifting on zoom.
    context.save();
    context.beginPath();
    context.ellipse(
      sunCenterX, sunCenterY,
      sunWidthCss * 0.5, sunHeightCss * 0.5,
      0, 0, Math.PI * 2,
    );
    context.clip();
    context.beginPath();
    context.ellipse(
      moonCenterX, moonCenterY,
      moonWidthCss * 0.5, moonHeightCss * 0.5,
      0, 0, Math.PI * 2,
    );
    context.fillStyle = '#010205';
    context.fill();
    context.restore();
  }

  private clearTexturedEclipseMoon(): void {
    if (this.eclipseMoonOverlayContext && this.eclipseMoonOverlayCanvas) {
      this.eclipseMoonOverlayContext.setTransform(1, 0, 0, 1, 0, 0);
      this.eclipseMoonOverlayContext.clearRect(
        0,
        0,
        this.eclipseMoonOverlayCanvas.width,
        this.eclipseMoonOverlayCanvas.height,
      );
    }
    if (this.eclipseMoonOverlayCanvas) {
      this.eclipseMoonOverlayCanvas.style.display = 'none';
    }
  }

  hide(): void {
    this.clearTexturedEclipseMoon();
    if (this.destroyed) return;
    this.sunDisc.show = false;
    this.moonDisc.show = false;
    this.viewer.scene.requestRender();
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.primitives.remove(this.collection);
    }
  }
}
