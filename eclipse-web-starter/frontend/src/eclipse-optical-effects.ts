import {
  BillboardCollection,
  Cartesian3,
  Color,
  HorizontalOrigin,
  PostProcessStage,
  VerticalOrigin,
  type Camera,
  type Viewer,
} from 'cesium';

/**
 * REAL_SUN_MOON_TEXTURES_AND_ECLIPSE_OPTICS_V1
 * REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4
 * TOTALITY_OPTICS_REFINED_V2
 * TOTALITY_SKY_CONTRAST_V3
 * TOTALITY_CORONA_REFERENCE_PHOTO_V4
 * Camera-proxy depth keeps the physical Sun behind the Moon during an eclipse.
 * The proxy's radius is scaled by the same factor, so its angular diameter is
 * unchanged. This is only a rendering offset; DE440 positions remain physical.
 */
// REALISTIC_SUN_MOON_ANGULAR_DISCS_V3
export const SOLAR_PROXY_DEPTH_OFFSET_M = 250_000;

const PI = Math.PI;
const DEG = PI / 180;
const BEAD_POSITION_ANGLES_DEG = [10, -5, 22, -23, 32, -31] as const;
const DIAMOND_START_COVERAGE = 0.997;   // 99.7%, matching the supplied Unreal logic.
const BEADS_START_COVERAGE = 0.99925;   // 99.925%, matching the supplied Unreal logic.
const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;
// ECLIPSE_CONTACT_LIGHTS_SCREEN_SPACE_V37
// ECLIPSE_CONTACT_LIGHTS_UNMASKED_V38
// ECLIPSE_CONTACT_LIGHTS_ON_LUNAR_LIMB_V27
// The outer coronal streamers extend to 1.85 apparent solar radii.
const CORONA_TEXTURE_URL = "/textures/eclipse-corona-unreal-mask-v3.png"; // CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1
const CORONA_BILLBOARD_RADIUS_IN_MOON_RADII = 1.80; // bright corona edge maps to ~1.30 lunar radii; faint streamers fade beyond.
const CORONA_BILLBOARD_HORIZONTAL_EXPANSION = 1.8; // CORONA_HORIZONTAL_SPREAD_V3


// A depth-masked dusk gradient sampled from the user's eclipse reference.
// It affects only sky pixels; the lunar silhouette, terrain and bright corona are preserved.
const TOTALITY_SKY_FRAGMENT_SHADER = `
uniform sampler2D colorTexture;
uniform sampler2D depthTexture;
uniform float eclipseBlend;
in vec2 v_textureCoordinates;

void main() {
    vec4 sourceColor = texture(colorTexture, v_textureCoordinates);
    float sceneDepth = czm_readDepth(depthTexture, v_textureCoordinates);
    float skyMask = smoothstep(0.99992, 0.999995, sceneDepth);

    float y = clamp(v_textureCoordinates.y, 0.0, 1.0);
    vec3 duskColor;
    if (y < 0.18) {
        duskColor = mix(
            vec3(0.258183, 0.057805, 0.027321),
            vec3(0.168269, 0.045186, 0.025187),
            smoothstep(0.0, 0.18, y)
        );
    } else if (y < 0.40) {
        duskColor = mix(
            vec3(0.168269, 0.045186, 0.025187),
            vec3(0.102242, 0.031896, 0.027321),
            smoothstep(0.18, 0.40, y)
        );
    } else if (y < 0.68) {
        duskColor = mix(
            vec3(0.102242, 0.031896, 0.027321),
            vec3(0.056128, 0.019382, 0.020289),
            smoothstep(0.40, 0.68, y)
        );
    } else {
        duskColor = mix(
            vec3(0.056128, 0.019382, 0.020289),
            vec3(0.015209, 0.008568, 0.013702),
            smoothstep(0.68, 1.0, y)
        );
    }

    // No lunar mask here: the Moon outside the Sun must be graded exactly like
    // the surrounding sky, otherwise its whole disc shows up as a lighter circle.
    // The black silhouette is drawn by the 2D overlay, above this stage.
    // Preserve bright stars, the corona and the remaining solar optical highlights.
    float luminance = dot(sourceColor.rgb, vec3(0.2126, 0.7152, 0.0722));
    float preserveHighlights = smoothstep(0.42, 0.84, luminance);
    float skyBlend = clamp(eclipseBlend * 0.96, 0.0, 0.96);
    float amount = skyMask * skyBlend * (1.0 - 0.78 * preserveHighlights);

    out_FragColor = vec4(mix(sourceColor.rgb, duskColor, amount), sourceColor.a);
}
`;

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
  return createCanvas(256, (ctx, size) => {
    const c = size / 2;

    // Compact C2/C3 flash: a sharp white bead with restrained, directional rays.
    const glow = ctx.createRadialGradient(c, c, 0, c, c, c * 0.62);
    glow.addColorStop(0, 'rgba(255,255,255,0.94)');
    glow.addColorStop(0.07, 'rgba(255,255,248,0.72)');
    glow.addColorStop(0.20, 'rgba(255,239,205,0.22)');
    glow.addColorStop(0.48, 'rgba(255,224,175,0.055)');
    glow.addColorStop(1, 'rgba(255,220,160,0)');
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, size, size);

    ctx.save();
    ctx.translate(c, c);
    // Two principal rays and four shorter secondary rays form a restrained diamond.
    for (let i = 0; i < 8; i += 1) {
      const angle = (i / 8) * Math.PI * 2;
      const principal = i % 2 === 0;
      const length = principal ? c * 0.82 : c * 0.34;
      ctx.beginPath();
      ctx.moveTo(-Math.cos(angle) * c * 0.045, -Math.sin(angle) * c * 0.045);
      ctx.lineTo(Math.cos(angle) * length, Math.sin(angle) * length);
      ctx.strokeStyle = principal
        ? 'rgba(255,255,250,0.58)'
        : 'rgba(255,239,208,0.25)';
      ctx.lineWidth = principal ? 1.7 : 0.9;
      ctx.stroke();
    }

    const core = ctx.createRadialGradient(0, 0, 0, 0, 0, c * 0.105);
    core.addColorStop(0, 'rgba(255,255,255,1)');
    core.addColorStop(0.42, 'rgba(255,253,237,0.95)');
    core.addColorStop(1, 'rgba(255,230,180,0)');
    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(0, 0, c * 0.105, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  });
}

function createBeadCanvas(): HTMLCanvasElement {
  return createCanvas(96, (ctx, size) => {
    const c = size / 2;
    const glow = ctx.createRadialGradient(c, c, 0, c, c, c * 0.82);
    glow.addColorStop(0, 'rgba(255,255,255,1)');
    glow.addColorStop(0.095, 'rgba(255,255,250,0.96)');
    glow.addColorStop(0.22, 'rgba(255,244,212,0.58)');
    glow.addColorStop(0.42, 'rgba(255,218,158,0.16)');
    glow.addColorStop(0.72, 'rgba(255,196,125,0.035)');
    glow.addColorStop(1, 'rgba(255,190,110,0)');
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, size, size);

    ctx.fillStyle = 'rgba(255,255,255,0.88)';
    ctx.beginPath();
    ctx.arc(c, c, c * 0.075, 0, Math.PI * 2);
    ctx.fill();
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

function projectDirectionToOverlay(
  direction: Cartesian3,
  camera: Camera,
  viewer: Viewer,
  cssWidth: number,
  cssHeight: number,
): { x: number; y: number } | null {
  const forward = Cartesian3.normalize(Cartesian3.clone(camera.directionWC), new Cartesian3());
  const depth = Cartesian3.dot(direction, forward);
  if (!(depth > 1e-8)) return null;

  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  const focal = focalLengthPixels(camera, viewer);
  const bufferWidth = Math.max(1, viewer.scene.drawingBufferWidth);
  const bufferHeight = Math.max(1, viewer.scene.drawingBufferHeight);
  return {
    x: cssWidth * 0.5 + focal * Cartesian3.dot(direction, right) / depth * (cssWidth / bufferWidth),
    y: cssHeight * 0.5 - focal * Cartesian3.dot(direction, up) / depth * (cssHeight / bufferHeight),
  };
}

function drawDiamondContactFlash(
  context: CanvasRenderingContext2D,
  x: number,
  y: number,
  lunarRadius: number,
  intensity: number,
): void {
  if (!(lunarRadius > 0) || !(intensity > 0)) return;
  const size = Math.max(lunarRadius, 100);
  const outer = size * 0.4;
  context.save();
  context.globalCompositeOperation = 'lighter';
  context.globalAlpha = clamp(intensity, 0, 1);

  const halo = context.createRadialGradient(x, y, 0, x, y, outer);
  halo.addColorStop(0, 'rgba(255,255,255,1)');
  halo.addColorStop(0.055, 'rgba(255,255,250,0.98)');
  halo.addColorStop(0.16, 'rgba(255,246,220,0.82)');
  halo.addColorStop(0.36, 'rgba(255,222,166,0.34)');
  halo.addColorStop(0.68, 'rgba(255,190,126,0.10)');
  halo.addColorStop(1, 'rgba(255,174,112,0)');
  context.fillStyle = halo;
  context.fillRect(x - outer, y - outer, outer * 2, outer * 2);

  // Four long diffraction rays and four shorter diagonal rays make the flash
  // read as a brilliant point source rather than a tiny decorative star.
  const rayLength = size * 0.7;
  const rayWidth = Math.max(1.5, size * 0.012);
  for (let i = 0; i < 8; i += 1) {
    const angle = i * Math.PI / 4;
    const principal = i % 2 === 0;
    const length = principal ? rayLength : size * 0.3;
    const dx = Math.cos(angle) * length;
    const dy = Math.sin(angle) * length;
    const gradient = context.createLinearGradient(x - dx, y - dy, x + dx, y + dy);
    gradient.addColorStop(0, 'rgba(255,242,205,0)');
    gradient.addColorStop(0.39, principal ? 'rgba(255,255,250,0.10)' : 'rgba(255,245,220,0.04)');
    gradient.addColorStop(0.5, principal ? 'rgba(255,255,255,0.98)' : 'rgba(255,250,232,0.58)');
    gradient.addColorStop(0.61, principal ? 'rgba(255,255,250,0.12)' : 'rgba(255,245,220,0.04)');
    gradient.addColorStop(1, 'rgba(255,242,205,0)');
    context.beginPath();
    context.moveTo(x - dx, y - dy);
    context.lineTo(x + dx, y + dy);
    context.strokeStyle = gradient;
    context.lineWidth = principal ? rayWidth : Math.max(0.8, rayWidth * 0.55);
    context.lineCap = 'round';
    context.stroke();
  }

  const coreRadius = Math.max(3, size * 0.035);
  const core = context.createRadialGradient(x, y, 0, x, y, coreRadius * 2.5);
  core.addColorStop(0, 'rgba(255,255,255,1)');
  core.addColorStop(0.22, 'rgba(255,255,255,1)');
  core.addColorStop(0.58, 'rgba(255,253,239,0.92)');
  core.addColorStop(1, 'rgba(255,231,184,0)');
  context.fillStyle = core;
  context.beginPath();
  context.arc(x, y, coreRadius * 2.5, 0, Math.PI * 2);
  context.fill();
  context.restore();
}

function drawBaileyContactBead(
  context: CanvasRenderingContext2D,
  x: number,
  y: number,
  lunarRadius: number,
  intensity: number,
  index: number,
): void {
  if (!(lunarRadius > 0) || !(intensity > 0)) return;
  const size = Math.max(lunarRadius, 100);
  // Keep the six beads individually readable rather than merging into one glow.
  const glowRadius = size * (0.075 + (index % 2) * 0.008);
  const coreRadius = Math.max(2.5, size * (0.022 + (index % 3) * 0.002));
  context.save();
  context.globalCompositeOperation = 'lighter';
  context.globalAlpha = clamp(intensity, 0, 1);

  const glow = context.createRadialGradient(x, y, 0, x, y, glowRadius);
  glow.addColorStop(0, 'rgba(255,255,255,1)');
  glow.addColorStop(0.12, 'rgba(255,255,252,0.98)');
  glow.addColorStop(0.34, 'rgba(255,245,218,0.78)');
  glow.addColorStop(0.62, 'rgba(255,215,164,0.28)');
  glow.addColorStop(1, 'rgba(255,188,120,0)');
  context.fillStyle = glow;
  context.fillRect(x - glowRadius, y - glowRadius, glowRadius * 2, glowRadius * 2);

  const core = context.createRadialGradient(x, y, 0, x, y, coreRadius * 1.8);
  core.addColorStop(0, 'rgba(255,255,255,1)');
  core.addColorStop(0.46, 'rgba(255,255,250,1)');
  core.addColorStop(1, 'rgba(255,236,198,0)');
  context.fillStyle = core;
  context.beginPath();
  context.arc(x, y, coreRadius * 1.8, 0, Math.PI * 2);
  context.fill();
  context.restore();
}

/**
 * True only when the angular disc is in front of the active Cesium camera and
 * at least part of it intersects the actual drawing buffer. This prevents a
 * camera-facing corona billboard from appearing as a floating black hole while
 * the user is looking down at the terrain or away from the Sun.
 */
function angularDiscIntersectsViewport(
  direction: Cartesian3,
  angularRadius: number,
  camera: Camera,
  viewer: Viewer,
): boolean {
  const forward = Cartesian3.normalize(Cartesian3.clone(camera.directionWC), new Cartesian3());
  const depth = Cartesian3.dot(direction, forward);
  if (!(depth > 1e-8)) return false;

  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  const focal = focalLengthPixels(camera, viewer);
  const width = Math.max(1, viewer.scene.drawingBufferWidth);
  const height = Math.max(1, viewer.scene.drawingBufferHeight);
  const centreX = width * 0.5 + focal * Cartesian3.dot(direction, right) / depth;
  const centreY = height * 0.5 - focal * Cartesian3.dot(direction, up) / depth;
  const radiusPixels = focal * Math.tan(Math.max(0, angularRadius));

  return centreX + radiusPixels >= 0 && centreX - radiusPixels <= width &&
    centreY + radiusPixels >= 0 && centreY - radiusPixels <= height;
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
  private contactOverlayCanvas: HTMLCanvasElement | null = null;
  private contactOverlayContext: CanvasRenderingContext2D | null = null;
  private contactOverlayParent: HTMLElement | null = null;
  private destroyed = false;
  private readonly originalSkyAtmosphere: { brightnessShift: number; hueShift: number; saturationShift: number } | null;
  private readonly originalAtmosphere: { brightnessShift: number; hueShift: number; saturationShift: number } | null;
  private readonly skyGradientStage: PostProcessStage;
  private skyAmbienceBlend = 0;
  private lastSkyAmbienceUpdateMs = 0;

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.lastSkyAmbienceUpdateMs = performance.now();
    const skyGradientStage = new PostProcessStage({
      name: 'eclipse-totality-dusk-sky-v6',
      fragmentShader: TOTALITY_SKY_FRAGMENT_SHADER,
      uniforms: {
        eclipseBlend: () => this.skyAmbienceBlend,
      },
    });
    this.skyGradientStage = skyGradientStage;
    viewer.scene.postProcessStages.add(skyGradientStage);
    this.skyGradientStage.enabled = false;
    const sky = viewer.scene.skyAtmosphere;
    this.originalSkyAtmosphere = sky ? {
      brightnessShift: sky.brightnessShift,
      hueShift: sky.hueShift,
      saturationShift: sky.saturationShift,
    } : null;
    const atmosphere = viewer.scene.atmosphere;
    this.originalAtmosphere = atmosphere ? {
      brightnessShift: atmosphere.brightnessShift,
      hueShift: atmosphere.hueShift,
      saturationShift: atmosphere.saturationShift,
    } : null;
    this.collection = viewer.scene.primitives.add(new BillboardCollection());
    this.corona = this.collection.add({
      image: CORONA_TEXTURE_URL,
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

  // Smoothly transition the daylight ambience through the eclipse and back.
  // Hue and saturation are deliberately kept at their original values to avoid
  // the green/olive colour cast seen around the solar disc in the previous build.
  private updateTotalitySkyAmbience(coverage: number): void {
    if (this.viewer.isDestroyed()) return;
    const scene = this.viewer.scene;

    // Start the ambient dimming during deep partiality and reach the eclipse
    // twilight gradually near totality. The same curve is used on the way out.
    const t = clamp((coverage - 0.80) / (0.9995 - 0.80), 0, 1);
    const easedTarget = t * t * (3 - 2 * t);

    // Time-based low-pass smoothing prevents brightness jumps if simulation time
    // or eclipse coverage changes abruptly. At 30 FPS the response is about 0.55 s.
    const now = performance.now();
    const elapsed = clamp((now - this.lastSkyAmbienceUpdateMs) / 1000, 0, 0.12);
    this.lastSkyAmbienceUpdateMs = now;
    const response = 1 - Math.exp(-elapsed / 0.55);
    this.skyAmbienceBlend += (easedTarget - this.skyAmbienceBlend) * response;
    if (Math.abs(easedTarget - this.skyAmbienceBlend) < 0.0005) {
      this.skyAmbienceBlend = easedTarget;
    }
    const blend = clamp(this.skyAmbienceBlend, 0, 1);

    if (scene.skyAtmosphere && this.originalSkyAtmosphere) {
      scene.skyAtmosphere.brightnessShift = this.originalSkyAtmosphere.brightnessShift + (-0.38 - this.originalSkyAtmosphere.brightnessShift) * blend;
      scene.skyAtmosphere.hueShift = this.originalSkyAtmosphere.hueShift;
      scene.skyAtmosphere.saturationShift = this.originalSkyAtmosphere.saturationShift;
    }

    if (scene.atmosphere && this.originalAtmosphere) {
      scene.atmosphere.brightnessShift = this.originalAtmosphere.brightnessShift + (-0.12 - this.originalAtmosphere.brightnessShift) * blend;
      scene.atmosphere.hueShift = this.originalAtmosphere.hueShift;
      scene.atmosphere.saturationShift = this.originalAtmosphere.saturationShift;
    }

    // A depth-masked screen-space gradient replaces the previous flat grey-blue
    // clear-colour tint. The stage affects only sky pixels and preserves the Moon.
    this.skyGradientStage.enabled = blend > 0.001;
    scene.requestRender();
  }

  private restoreTotalitySkyAmbience(): void {
    if (this.viewer.isDestroyed()) return;
    this.skyAmbienceBlend = 0;
    this.lastSkyAmbienceUpdateMs = performance.now();
    const scene = this.viewer.scene;
    if (scene.skyAtmosphere && this.originalSkyAtmosphere) {
      scene.skyAtmosphere.brightnessShift = this.originalSkyAtmosphere.brightnessShift;
      scene.skyAtmosphere.hueShift = this.originalSkyAtmosphere.hueShift;
      scene.skyAtmosphere.saturationShift = this.originalSkyAtmosphere.saturationShift;
    }
    if (scene.atmosphere && this.originalAtmosphere) {
      scene.atmosphere.brightnessShift = this.originalAtmosphere.brightnessShift;
      scene.atmosphere.hueShift = this.originalAtmosphere.hueShift;
      scene.atmosphere.saturationShift = this.originalAtmosphere.saturationShift;
    }
    this.skyGradientStage.enabled = false;
  }

  update(input: EclipseOpticalUpdate): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    if (!input.enabled || !(input.visualDistanceM > 0)) {
      this.hide();
      return;
    }

    // Use the actual camera origin for angular geometry and screen-space placement.
    // This is the same origin used by CelestialDiscRenderer; using the drone observer
    // here introduces parallax when the camera and observer positions differ.
    const cameraToSun = Cartesian3.subtract(input.sunEcef, input.cameraPositionEcef, new Cartesian3());
    const cameraToMoon = Cartesian3.subtract(input.moonEcef, input.cameraPositionEcef, new Cartesian3());
    const sunDistance = Cartesian3.magnitude(cameraToSun);
    const moonDistance = Cartesian3.magnitude(cameraToMoon);
    const sunRadiusM = input.sunRadiusKm * 1000;
    const moonRadiusM = input.moonRadiusKm * 1000;
    if (!(sunDistance > sunRadiusM && moonDistance > moonRadiusM && moonDistance < sunDistance)) {
      this.hide();
      return;
    }

    Cartesian3.divideByScalar(cameraToSun, sunDistance, cameraToSun);
    Cartesian3.divideByScalar(cameraToMoon, moonDistance, cameraToMoon);
    const separation = Math.atan2(
      Cartesian3.magnitude(Cartesian3.cross(cameraToSun, cameraToMoon, new Cartesian3())),
      clamp(Cartesian3.dot(cameraToSun, cameraToMoon), -1, 1),
    );
    const sunAngularRadius = Math.asin(clamp(sunRadiusM / sunDistance, 0, 0.999999999));
    const moonAngularRadius = Math.asin(clamp(moonRadiusM / moonDistance, 0, 0.999999999));
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    const coverage = clamp(overlap / (PI * sunAngularRadius * sunAngularRadius), 0, 1);
    const totalityCapable = moonAngularRadius >= sunAngularRadius;
    const isTotality = totalityCapable && separation + sunAngularRadius <= moonAngularRadius + 1e-11;

    // Update sky ambience for every valid ephemeris frame, not only near C2/C3.
    // This is essential: the outgoing fade must continue after optical effects hide.
    this.updateTotalitySkyAmbience(coverage);

    // CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1: do not render eclipse billboards when the camera does not see the Sun/Moon.
    const activeCamera = this.viewer.scene.camera;
    const sunVisible = angularDiscIntersectsViewport(cameraToSun, sunAngularRadius, activeCamera, this.viewer);
    const moonVisible = angularDiscIntersectsViewport(cameraToMoon, moonAngularRadius, activeCamera, this.viewer);
    if (!sunVisible || !moonVisible) {
      this.hideOpticalBillboards();
      this.viewer.scene.requestRender();
      return;
    }

    if (coverage < DIAMOND_START_COVERAGE || !totalityCapable) {
      this.hideOpticalBillboards();
      this.viewer.scene.requestRender();
      return;
    }

    // cameraToSun/cameraToMoon are the normalized vectors used by the solar-disc
    // renderer too, so the diamond flash and Bailey beads stay locked to the lunar limb.

    // Put contact-light centres on the exact projected lunar limb. Keep a tiny
    // depth bias behind the Moon so its foreground disc naturally masks the
    // inward half of each light source instead of letting it paint over the Moon.
    const contactLightPlaneDistanceM = input.visualDistanceM + 2_500;
    const moonProxyRadius = Math.tan(moonAngularRadius) * contactLightPlaneDistanceM;
    const lunarLimbAngularRadius = moonAngularRadius;

    // TOTALITY_CORONA_REFERENCE_PHOTO_V4
    // Use the user's photographed corona as a transparent annulus. Its outer
    // edge is 1.40 lunar radii: only 20% of the Moon's diameter extends beyond
    // each limb. The centre is transparent so the foreground Moon stays black.
    // Restore the separate photographed corona billboard at true totality.
    // ECLIPSE_CORONA_TOTALITY_AND_EXACT_OCCULTATION_MASK_V32
    // The true corona is visible only while the Moon fully covers the solar
    // photosphere. The grey solar crescent remains naturally visible in partiality.
    const coronaTotalAlpha = isTotality ? 1 : 0;
    //const coronaTotalAlpha = 0;
    if (coronaTotalAlpha > 0) {
      this.corona.show = true;
      const coronaDepth = input.visualDistanceM + Math.min(
        SOLAR_PROXY_DEPTH_OFFSET_M * 0.5,
        moonProxyRadius * 0.35,
      );
      this.corona.position = pointOnProxySphere(input.cameraPositionEcef, cameraToMoon, coronaDepth);
      const coronaBaseDiameter = Math.max(
        1,
        2 * moonProxyRadius * CORONA_BILLBOARD_RADIUS_IN_MOON_RADII,
      );
      this.corona.width = coronaBaseDiameter * CORONA_BILLBOARD_HORIZONTAL_EXPANSION;
      this.corona.height = coronaBaseDiameter;
      // The reference texture already contains its photographed luminance/alpha.
      this.corona.color = new Color(1, 1, 1, coronaTotalAlpha); // alpha is baked into the clean RGBA PNG.
    } else {
      this.corona.show = false;
    }

    // ECLIPSE_CONTACT_LIGHTS_SCREEN_SPACE_V37
    // Keep the 3D contact billboards hidden: the V33+ solar/lunar compositor
    // is an opaque DOM layer. Screen-space lights are drawn above it instead.
    this.diamond.show = false;
    for (const bead of this.beads) bead.show = false;
    this.drawContactLightsOverlay(
      cameraToSun,
      cameraToMoon,
      sunAngularRadius,
      moonAngularRadius,
      coverage,
      isTotality,
    );
    this.viewer.scene.requestRender();
  }

  private drawContactLightsOverlay(
    cameraToSun: Cartesian3,
    cameraToMoon: Cartesian3,
    sunAngularRadius: number,
    moonAngularRadius: number,
    coverage: number,
    isTotality: boolean,
  ): void {
    // ECLIPSE_CONTACT_EFFECTS_MUTUALLY_EXCLUSIVE_V59
    // V59: Baily's Beads and the Diamond Ring are separate optical phases.
    // Beads own the final 0.99925..0.99999 coverage window; the diamond flash
    // ends exactly where the bead phase begins. This also separates them on
    // the outgoing transition after totality.
    const showBeads = !isTotality && coverage >= BEADS_START_COVERAGE && coverage <= OPTICAL_EFFECTS_END_COVERAGE;
    const showDiamond = !isTotality && !showBeads &&
      coverage >= DIAMOND_START_COVERAGE && coverage < BEADS_START_COVERAGE;
    if (!showDiamond && !showBeads) {
      this.clearContactLightsOverlay();
      return;
    }

    const sceneCanvas = this.viewer.scene.canvas;
    const parent = sceneCanvas.parentElement;
    if (!parent) {
      this.clearContactLightsOverlay();
      return;
    }

    if (!this.contactOverlayCanvas) {
      const overlay = document.createElement('canvas');
      overlay.setAttribute('aria-hidden', 'true');
      overlay.style.position = 'absolute';
      overlay.style.pointerEvents = 'none';
      overlay.style.zIndex = '4';
      overlay.style.mixBlendMode = 'screen';
      overlay.style.display = 'none';
      this.contactOverlayCanvas = overlay;
      this.contactOverlayContext = overlay.getContext('2d');
    }
    const overlay = this.contactOverlayCanvas;
    const context = this.contactOverlayContext;
    if (!context) {
      this.clearContactLightsOverlay();
      return;
    }

    if (this.contactOverlayParent !== parent) {
      if (overlay.parentElement) overlay.parentElement.removeChild(overlay);
      if (window.getComputedStyle(parent).position === 'static') parent.style.position = 'relative';
      parent.appendChild(overlay);
      this.contactOverlayParent = parent;
    }

    const canvasRect = sceneCanvas.getBoundingClientRect();
    const parentRect = parent.getBoundingClientRect();
    const cssWidth = sceneCanvas.clientWidth || sceneCanvas.width;
    const cssHeight = sceneCanvas.clientHeight || sceneCanvas.height;
    if (!(cssWidth > 0 && cssHeight > 0)) {
      this.clearContactLightsOverlay();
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

    const camera = this.viewer.scene.camera;
    const bufferWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const bufferHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const scaleX = cssWidth / bufferWidth;
    const scaleY = cssHeight / bufferHeight;
    const focal = focalLengthPixels(camera, this.viewer);
    const moonRadiusX = focal * Math.tan(moonAngularRadius) * scaleX;
    const moonRadiusY = focal * Math.tan(moonAngularRadius) * scaleY;
    const lunarRadius = Math.max(1, Math.min(moonRadiusX, moonRadiusY));

    const rotationAxis = Cartesian3.cross(cameraToMoon, cameraToSun, new Cartesian3());
    if (Cartesian3.magnitudeSquared(rotationAxis) > 1e-20) {
      Cartesian3.normalize(rotationAxis, rotationAxis);
    } else {
      const fallback = Math.abs(cameraToMoon.z) < 0.9 ? Cartesian3.UNIT_Z : Cartesian3.UNIT_Y;
      Cartesian3.normalize(Cartesian3.cross(cameraToMoon, fallback, rotationAxis), rotationAxis);
    }

    if (showDiamond) {
      const diamondT = clamp(
        (coverage - DIAMOND_START_COVERAGE) / (BEADS_START_COVERAGE - DIAMOND_START_COVERAGE),
        0,
        1,
      );
      // A bright floor prevents the flash from vanishing at the exact moment
      // the user enters the contact interval; the beads overlap the fade-out.
      const diamondIntensity = 0.96 * (0.78 + 0.22 * Math.sin(diamondT * PI));
      const diamondDirection = rotateAroundAxis(cameraToMoon, rotationAxis, moonAngularRadius);
      const diamondPoint = projectDirectionToOverlay(diamondDirection, camera, this.viewer, cssWidth, cssHeight);
      if (diamondPoint) {
        drawDiamondContactFlash(context, diamondPoint.x, diamondPoint.y, lunarRadius, diamondIntensity);
      }
    }

    if (showBeads) {
      const beadT = clamp(
        (coverage - BEADS_START_COVERAGE) / (OPTICAL_EFFECTS_END_COVERAGE - BEADS_START_COVERAGE),
        0,
        1,
      );
      const beadIntensity = 0.98 * (0.76 + 0.24 * Math.sin(beadT * PI));
      const baseDirection = rotateAroundAxis(cameraToMoon, rotationAxis, moonAngularRadius);
      for (let i = 0; i < BEAD_POSITION_ANGLES_DEG.length; i += 1) {
        const beadDirection = rotateAroundAxis(
          baseDirection,
          cameraToMoon,
          BEAD_POSITION_ANGLES_DEG[i] * DEG,
        );
        const beadPoint = projectDirectionToOverlay(beadDirection, camera, this.viewer, cssWidth, cssHeight);
        if (beadPoint) {
          drawBaileyContactBead(context, beadPoint.x, beadPoint.y, lunarRadius, beadIntensity, i);
        }
      }
    }

    // Do NOT clip these lights to the thin remaining solar crescent.
    // At C2/C3 that crescent can be only a few pixels wide; destination-in
    // followed by destination-out would erase almost the entire flash/beads.
    // The light sources are deliberately allowed to bloom a little over the
    // black lunar limb, matching the optical flare in real eclipse photographs.
    context.globalCompositeOperation = 'source-over';
  }

  private clearContactLightsOverlay(): void {
    if (this.contactOverlayContext && this.contactOverlayCanvas) {
      this.contactOverlayContext.setTransform(1, 0, 0, 1, 0, 0);
      this.contactOverlayContext.clearRect(0, 0, this.contactOverlayCanvas.width, this.contactOverlayCanvas.height);
    }
    if (this.contactOverlayCanvas) this.contactOverlayCanvas.style.display = 'none';
  }

  private hideOpticalBillboards(): void {
    this.corona.show = false;
    this.diamond.show = false;
    for (const bead of this.beads) bead.show = false;
    this.clearContactLightsOverlay();
  }

  hide(): void {
    if (this.destroyed) return;
    // Fade back to the original daylight ambience instead of restoring it in one frame.
    this.updateTotalitySkyAmbience(0);
    this.hideOpticalBillboards();
    this.viewer.scene.requestRender();
  }

  destroy(): void {
    if (this.destroyed) return;
    this.restoreTotalitySkyAmbience();
    this.destroyed = true;
    this.clearContactLightsOverlay();
    if (this.contactOverlayCanvas?.parentElement) {
      this.contactOverlayCanvas.parentElement.removeChild(this.contactOverlayCanvas);
    }
    this.contactOverlayCanvas = null;
    this.contactOverlayContext = null;
    this.contactOverlayParent = null;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.postProcessStages.remove(this.skyGradientStage);
      this.viewer.scene.primitives.remove(this.collection);
    }
  }
}
