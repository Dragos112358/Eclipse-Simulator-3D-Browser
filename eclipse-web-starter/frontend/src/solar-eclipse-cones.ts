import {
  BoundingSphere,
  Cartesian3,
  Color,
  ColorGeometryInstanceAttribute,
  ComponentDatatype,
  Geometry,
  GeometryAttribute,
  GeometryInstance,
  PerInstanceColorAppearance,
  PostProcessStage,
  Primitive,
  PrimitiveType,
  type Viewer,
} from 'cesium';

/**
 * SOLAR_SHADOW_GROUND_PROJECTIONS_AND_STYLE_V1
 * SOLAR_SHADOW_FRAME_INTERPOLATION_V3
 * Physical 3D eclipse volumes and frame-interpolated screen-space ground shadows.
 *
 * Inputs are physical ECEF positions interpolated from the frontend's DE440
 * sample window. The 2D projection is evaluated on every Cesium render using
 * the visible globe-depth buffer; the 3D cones retain their independent meshes.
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

// SOLAR_SHADOW_DISTINCT_UMBRA_PENUMBRA_ANTUMBRA_V1
export type SolarShadowAppearance = {
  umbraColor: string;
  umbraOpacity: number;
  penumbraColor: string;
  penumbraOpacity: number;
  antumbraColor: string;
  antumbraOpacity: number;
};

const WGS84_A_M = 6_378_137.0;
const WGS84_B_M = 6_356_752.314245;
const UNREAL_EARTH_CLIP_INSET_M = 10_500.0;
const ANTUMBRA_EXTRA_BEYOND_EARTH_M = 5_000_000.0;
const PENUMBRA_FAR_LENGTH_M = 400_000_000.0;
// SOLAR_SHADOW_TEMPORAL_SMOOTHING_V2
// Rebuild the fast 3D shells at 25 Hz. Terrain classification is much
// heavier, so target 12.5 Hz while retaining the previous footprint
// until the next terrain primitive is fully ready.
const CONE_REBUILD_EPSILON_M = 1.5;
const CONE_REBUILD_INTERVAL_MS = 40.0;
// Only the outer tangent ring defines the footprint boundary. Interior
// radial samples were discarded by the convex hull but cost 11x more rays.

const DEFAULT_UMBRA_CSS = '#080D19';
const DEFAULT_PENUMBRA_CSS = '#33291B';
const DEFAULT_ANTUMBRA_CSS = '#49306A';

// SOLAR_SHADOW_ANGULAR_COVERAGE_PRECISION_V4
const GROUND_SHADOW_FRAGMENT_SHADER = String.raw`
uniform sampler2D colorTexture;
in vec2 v_textureCoordinates;

uniform vec3 u_sunEcef;
uniform vec3 u_moonEcef;
uniform float u_sunRadiusM;
uniform float u_moonRadiusM;
uniform vec4 u_umbraColor;
uniform vec4 u_penumbraColor;
uniform vec4 u_antumbraColor;
uniform float u_showUmbra;
uniform float u_showPenumbra;
uniform float u_showAntumbra;

const float SHADOW_PI = 3.14159265358979323846;
const float SHADOW_WGS84_A = 6378137.0;
const float SHADOW_WGS84_B = 6356752.314245;

// Stable circle-lens area. The atan(h, x) form avoids acos values close
// to +/-1 at the contact/tangency boundaries, where float precision is poor.
float circleOverlapArea(float r1, float r2, float separation)
{
    if (separation >= r1 + r2) return 0.0;
    if (separation <= abs(r1 - r2)) {
        float containedRadius = min(r1, r2);
        return SHADOW_PI * containedRadius * containedRadius;
    }

    float d = max(separation, 1.0e-12);
    float r12 = r1 * r1;
    float r22 = r2 * r2;
    float x1 = (d * d + r12 - r22) / (2.0 * d);
    float x2 = d - x1;
    float h = sqrt(max(0.0, r12 - x1 * x1));
    float angle1 = atan(h, x1);
    float angle2 = atan(h, x2);
    return max(0.0, r12 * angle1 + r22 * angle2 - d * h);
}

void main(void)
{
    vec4 sceneColor = texture(colorTexture, v_textureCoordinates);

    // Cesium's globe-depth buffer contains the visible globe surface depth.
    // It lets the shader reconstruct the exact terrain/surface point for this
    // pixel, so the shadow is evaluated at the current rendered location.
    vec2 depthUv = (gl_FragCoord.xy - czm_viewport.xy) / czm_viewport.zw;
    float globeDepth = czm_unpackDepth(texture(czm_globeDepthTexture, depthUv));
    if (globeDepth <= 0.0) {
        out_FragColor = sceneColor;
        return;
    }

    vec4 positionEC = czm_windowToEyeCoordinates(gl_FragCoord.xy, globeDepth);
    vec4 positionWC4 = czm_inverseView * positionEC;
    if (abs(positionWC4.w) < 1.0e-12) {
        out_FragColor = sceneColor;
        return;
    }
    vec3 surfaceEcef = positionWC4.xyz / positionWC4.w;

    vec3 sunVector = u_sunEcef - surfaceEcef;
    vec3 moonVector = u_moonEcef - surfaceEcef;
    float sunDistance = length(sunVector);
    float moonDistance = length(moonVector);
    if (sunDistance <= u_sunRadiusM || moonDistance <= u_moonRadiusM || moonDistance >= sunDistance) {
        out_FragColor = sceneColor;
        return;
    }

    vec3 sunDirection = sunVector / sunDistance;
    vec3 moonDirection = moonVector / moonDistance;

    // Only shade illuminated surface points. The geodetic ellipsoid normal is
    // stable on terrain and avoids shadows appearing on the night hemisphere.
    vec3 geodeticNormal = normalize(vec3(
        surfaceEcef.x / (SHADOW_WGS84_A * SHADOW_WGS84_A),
        surfaceEcef.y / (SHADOW_WGS84_A * SHADOW_WGS84_A),
        surfaceEcef.z / (SHADOW_WGS84_B * SHADOW_WGS84_B)
    ));
    if (dot(geodeticNormal, sunDirection) <= 0.0) {
        out_FragColor = sceneColor;
        return;
    }

    float sunAngularRadius = asin(clamp(u_sunRadiusM / sunDistance, 0.0, 0.999999));
    float moonAngularRadius = asin(clamp(u_moonRadiusM / moonDistance, 0.0, 0.999999));
    // acos(dot) loses angular precision when the Sun and Moon directions
    // are nearly parallel (the exact regime of an eclipse). atan(|cross|, dot)
    // remains well-conditioned for these very small angular separations.
    float directionDot = clamp(dot(sunDirection, moonDirection), -1.0, 1.0);
    float directionCross = length(cross(sunDirection, moonDirection));
    float separation = atan(directionCross, directionDot);
    if (separation >= sunAngularRadius + moonAngularRadius) {
        out_FragColor = sceneColor;
        return;
    }

    float overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    float coverage = clamp(overlap / (SHADOW_PI * sunAngularRadius * sunAngularRadius), 0.0, 1.0);

    // Preserve the real overlap fraction throughout the penumbra. Do NOT use
    // smoothstep(0, fwidth(coverage), coverage): that turns almost every
    // non-zero partial eclipse into a full-strength flat patch.
    float outerContactMargin = sunAngularRadius + moonAngularRadius - separation;
    float outerContactAA = max(fwidth(outerContactMargin), 2.0e-7);
    float outerContactMask = smoothstep(-outerContactAA, outerContactAA, outerContactMargin);
    float smoothCoverage = coverage * outerContactMask;

    // Total umbra: the Moon fully contains the apparent solar disc.
    float umbraContainmentMargin = moonAngularRadius - separation - sunAngularRadius;
    float umbraContainmentAA = max(fwidth(umbraContainmentMargin), 2.0e-7);
    float umbraMask = smoothstep(-umbraContainmentAA, umbraContainmentAA, umbraContainmentMargin);

    // Antumbra: the apparent solar disc fully contains the Moon. It is a
    // different physical region from total umbra and receives its own colour.
    float antumbraContainmentMargin = sunAngularRadius - separation - moonAngularRadius;
    float antumbraContainmentAA = max(fwidth(antumbraContainmentMargin), 2.0e-7);
    float antumbraMask = smoothstep(-antumbraContainmentAA, antumbraContainmentAA, antumbraContainmentMargin);

    // The penumbra channel owns only the partial-overlap annulus outside the
    // umbra/antumbra cores, regardless of which individual layers are visible.
    float penumbraMask = smoothCoverage * (1.0 - umbraMask) * (1.0 - antumbraMask);

    vec3 shaded = sceneColor.rgb;
    if (u_showPenumbra > 0.5 && u_penumbraColor.a > 0.0) {
        float alpha = clamp(u_penumbraColor.a * penumbraMask, 0.0, 1.0);
        shaded = mix(shaded, czm_gammaCorrect(u_penumbraColor.rgb), alpha);
    }
    if (u_showUmbra > 0.5 && u_umbraColor.a > 0.0) {
        float alpha = clamp(u_umbraColor.a * umbraMask, 0.0, 1.0);
        shaded = mix(shaded, czm_gammaCorrect(u_umbraColor.rgb), alpha);
    }
    if (u_showAntumbra > 0.5 && u_antumbraColor.a > 0.0) {
        float alpha = clamp(u_antumbraColor.a * smoothCoverage * antumbraMask, 0.0, 1.0);
        shaded = mix(shaded, czm_gammaCorrect(u_antumbraColor.rgb), alpha);
    }

    out_FragColor = vec4(shaded, sceneColor.a);
}
`;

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
 * Physical 3D eclipse volumes plus continuous screen-space terrain projection.
 * Ground-shadow coverage is evaluated from the interpolated DE440 ECEF positions
 * on every Cesium render, using the visible globe-depth buffer for surface points.
 */
export class SolarEclipseShadowCones {
  private readonly viewer: Viewer;
  private conePrimitives: Primitive[] = [];
  // SHADOW_POSTPROCESS_STAGE_RETURN_TYPE_FIX_V1: infer PostProcessStage | PostProcessStageComposite from Cesium's add() API.
  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;

  private showUmbraCone = false;
  private showPenumbraCone = false;
  private showAntumbraCone = false;
  private showUmbraGroundProjection = false;
  private showPenumbraGroundProjection = false;
  private showAntumbraGroundProjection = false;

  private latestSun: Cartesian3 | null = null;
  private latestMoon: Cartesian3 | null = null;
  private latestSunRadiusKm = 0;
  private latestMoonRadiusKm = 0;

  private lastConeSun: Cartesian3 | null = null;
  private lastConeMoon: Cartesian3 | null = null;
  private lastConeSunRadiusKm = 0;
  private lastConeMoonRadiusKm = 0;
  private lastConeBuildAt = 0;

  private umbraColor = parseAppearanceColor(DEFAULT_UMBRA_CSS, 0.54, DEFAULT_UMBRA_CSS);
  private penumbraColor = parseAppearanceColor(DEFAULT_PENUMBRA_CSS, 0.17, DEFAULT_PENUMBRA_CSS);
  private antumbraColor = parseAppearanceColor(DEFAULT_ANTUMBRA_CSS, 0.46, DEFAULT_ANTUMBRA_CSS);

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    const groundStage = viewer.scene.postProcessStages.add(new PostProcessStage({
      name: 'solar-eclipse-ground-projection-live',
      fragmentShader: GROUND_SHADOW_FRAGMENT_SHADER,
      uniforms: {
        u_sunEcef: () => this.latestSun ?? Cartesian3.ZERO,
        u_moonEcef: () => this.latestMoon ?? Cartesian3.ZERO,
        u_sunRadiusM: () => this.latestSunRadiusKm * 1000,
        u_moonRadiusM: () => this.latestMoonRadiusKm * 1000,
        u_umbraColor: () => this.umbraColor,
        u_penumbraColor: () => this.penumbraColor,
        u_antumbraColor: () => this.antumbraColor,
        u_showUmbra: () => this.showUmbraGroundProjection ? 1.0 : 0.0,
        u_showPenumbra: () => this.showPenumbraGroundProjection ? 1.0 : 0.0,
        u_showAntumbra: () => this.showAntumbraGroundProjection ? 1.0 : 0.0,
      },
    }));
    groundStage.enabled = false;
    this.groundProjectionStage = groundStage;
  }

  setVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {
    if (this.showUmbraCone === showUmbra && this.showPenumbraCone === showPenumbra &&
        this.showAntumbraCone === showAntumbra) return;
    this.showUmbraCone = showUmbra;
    this.showPenumbraCone = showPenumbra;
    this.showAntumbraCone = showAntumbra;
    this.rebuildCones();
  }

  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {
    this.showUmbraGroundProjection = showUmbra;
    this.showPenumbraGroundProjection = showPenumbra;
    this.showAntumbraGroundProjection = showAntumbra;
    this.updateGroundProjectionStage();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  setAppearance(settings: SolarShadowAppearance): void {
    const nextUmbra = parseAppearanceColor(settings.umbraColor, settings.umbraOpacity, DEFAULT_UMBRA_CSS);
    const nextPenumbra = parseAppearanceColor(settings.penumbraColor, settings.penumbraOpacity, DEFAULT_PENUMBRA_CSS);
    const nextAntumbra = parseAppearanceColor(settings.antumbraColor, settings.antumbraOpacity, DEFAULT_ANTUMBRA_CSS);
    const changed = !Color.equals(this.umbraColor, nextUmbra) ||
      !Color.equals(this.penumbraColor, nextPenumbra) || !Color.equals(this.antumbraColor, nextAntumbra);
    if (!changed) return;
    this.umbraColor = nextUmbra;
    this.penumbraColor = nextPenumbra;
    this.antumbraColor = nextAntumbra;
    // Ground-stage uniforms read these colour objects every rendered frame.
    // Only the comparatively small 3D cone meshes need rebuilding here.
    this.rebuildCones();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  update(
    sunEcef: Cartesian3 | undefined,
    moonEcef: Cartesian3 | undefined,
    sunRadiusKm: number,
    moonRadiusKm: number,
  ): void {
    if (this.viewer.isDestroyed()) return;
    const anyVisible = this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone ||
      this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection;

    if (!finiteCartesian(sunEcef) || !finiteCartesian(moonEcef)) {
      this.latestSun = null;
      this.latestMoon = null;
      this.updateGroundProjectionStage();
      this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      return;
    }

    // App.tsx supplies Sun/Moon ECEF positions interpolated from the DE440
    // sample window on every simulation frame. Keep the newest frame snapshot;
    // the PostProcessStage reads it on every Cesium render, without quantising
    // the ground projection into asynchronous polygon rebuild steps.
    this.latestSun = Cartesian3.clone(sunEcef, new Cartesian3());
    this.latestMoon = Cartesian3.clone(moonEcef, new Cartesian3());
    this.latestSunRadiusKm = Number.isFinite(sunRadiusKm) && sunRadiusKm > 0 ? sunRadiusKm : 695_700;
    this.latestMoonRadiusKm = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;
    this.updateGroundProjectionStage();

    if (!anyVisible) return;
    if (!this.showUmbraCone && !this.showPenumbraCone && !this.showAntumbraCone) {
      if (this.conePrimitives.length > 0) this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      return;
    }

    const now = performance.now();
    const coneMoved = !this.lastConeSun || !this.lastConeMoon ||
      Cartesian3.distance(this.lastConeSun, this.latestSun) >= CONE_REBUILD_EPSILON_M ||
      Cartesian3.distance(this.lastConeMoon, this.latestMoon) >= CONE_REBUILD_EPSILON_M ||
      this.lastConeSunRadiusKm !== this.latestSunRadiusKm || this.lastConeMoonRadiusKm !== this.latestMoonRadiusKm;
    if (coneMoved && (this.lastConeBuildAt === 0 || now - this.lastConeBuildAt >= CONE_REBUILD_INTERVAL_MS)) {
      this.rebuildCones(now);
    }
  }

  private updateGroundProjectionStage(): void {
    const stage = this.groundProjectionStage;
    if (!stage || this.viewer.isDestroyed()) return;
    stage.enabled = Boolean(
      this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );
  }

  clear(): void {
    this.removeConePrimitives();
    this.latestSun = null;
    this.latestMoon = null;
    this.lastConeSun = null;
    this.lastConeMoon = null;
    this.lastConeBuildAt = 0;
    if (this.groundProjectionStage) this.groundProjectionStage.enabled = false;
  }

  destroy(): void {
    this.clear();
    const stage = this.groundProjectionStage;
    if (stage && !this.viewer.isDestroyed()) {
      this.viewer.scene.postProcessStages.remove(stage);
    }
    this.groundProjectionStage = null;
  }

  private rebuildCones(now = performance.now()): void {
    this.removeConePrimitives();
    if (this.viewer.isDestroyed() || !this.latestSun || !this.latestMoon ||
        (!this.showUmbraCone && !this.showPenumbraCone && !this.showAntumbraCone)) {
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
    }

    // Antumbra is a separate continuation beyond the umbral apex. It has its
    // own visibility and colour, rather than inheriting a dimmed umbra tint.
    if (this.showAntumbraCone && this.antumbraColor.alpha > 0 &&
        earthAxisHit !== null && umbraLengthM < earthAxisHit) {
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
          color: this.antumbraColor,
        });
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
