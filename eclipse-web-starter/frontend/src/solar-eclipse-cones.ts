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
  /** Scale the cross-section to the projected WGS84 silhouette ellipse. */
  wgs84SilhouetteScale?: boolean;
  /** Earth-shadow shells have no flat start cap. */
  closeStartCap?: boolean;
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
const EARTH_SHADOW_CONE_LENGTH_M = 2_000_000_000.0;
// Keep the shadow sidewall outside WGS84 so an interior camera sees one continuous shell.
const EARTH_SHADOW_START_OFFSET_M = 250_000.0;
const EARTH_SHADOW_REBUILD_INTERVAL_MS = 250.0;
const EARTH_SHADOW_DIRECTION_EPSILON_RAD = 0.00002;
// SOLAR_SHADOW_TEMPORAL_SMOOTHING_V2
// Rebuild the fast 3D shells at 25 Hz. Terrain classification is much
// heavier, so target 12.5 Hz while retaining the previous footprint
// until the next terrain primitive is fully ready.
// SOLAR_SHADOW_ROBUST_MESH_CLIPPING_V1
// Rebuild at every rendered frame on typical 30-60 FPS settings; this keeps
// high-rate simulated motion from jumping between widely spaced cone meshes.
const CONE_REBUILD_EPSILON_M = 0.25;
const CONE_REBUILD_INTERVAL_MS = 16.0;
// Only the outer tangent ring defines the footprint boundary. Interior
// radial samples were discarded by the convex hull but cost 11x more rays.

const DEFAULT_UMBRA_CSS = '#080D19';
const DEFAULT_PENUMBRA_CSS = '#33291B';
const DEFAULT_ANTUMBRA_CSS = '#49306A';

// SOLAR_SHADOW_ANGULAR_COVERAGE_PRECISION_V4
const GROUND_SHADOW_FRAGMENT_SHADER = String.raw`
uniform sampler2D colorTexture;
// SOLAR_GROUND_DEPTH_PUBLIC_SAMPLER_V11
// PostProcessStage supplies the scene depth via its documented depthTexture input.
uniform sampler2D depthTexture;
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
    float globeDepth = czm_unpackDepth(texture(depthTexture, depthUv));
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

    // SOLAR_SHADOW_SOLID_PENUMBRA_FOOTPRINT_V2
    // The ground penumbra is a clearly bounded footprint, not a heat-map of
    // fractional solar coverage. Keep the interior at full selected opacity;
    // use derivatives only to anti-alias the one-pixel outer/core boundaries.
    // If a central layer is enabled, reserve its core for that layer's colour.
    float penumbraMask = outerContactMask;
    if (u_showUmbra > 0.5) penumbraMask *= (1.0 - umbraMask);
    if (u_showAntumbra > 0.5) penumbraMask *= (1.0 - antumbraMask);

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

// EARTH_SHADOW_INTERIOR_RENDER_FIX_V25
// The orthographic silhouette of an oblate WGS84 ellipsoid is an ellipse in
// the plane normal to the shadow axis. Return its radial scale relative to A.
function wgs84ShadowSilhouetteScale(radial: Cartesian3): number {
  const projectedRadiusSquared =
    WGS84_A_M * WGS84_A_M * (radial.x * radial.x + radial.y * radial.y) +
    WGS84_B_M * WGS84_B_M * radial.z * radial.z;
  return Math.sqrt(Math.max(0, projectedRadiusSquared)) / WGS84_A_M;
}

function parseAppearanceColor(css: string, opacity: number, fallbackCss: string): Color {
  const parsed = Color.fromCssColorString(css) ?? Color.fromCssColorString(fallbackCss) ?? Color.WHITE;
  return new Color(parsed.red, parsed.green, parsed.blue, clamp(opacity, 0, 1));
}

type ConeMeshVertex = {
  position: Cartesian3;
  normal: Cartesian3;
};

/** Normalized WGS84 ellipsoid equation; points on the surface evaluate to 1. */
function ellipsoidRadiusSquared(position: Cartesian3, insetM = 0): number {
  const a = WGS84_A_M - insetM;
  const b = WGS84_B_M - insetM;
  const x = position.x / a;
  const y = position.y / a;
  const z = position.z / b;
  return x * x + y * y + z * z;
}

function interpolateConeVertex(a: ConeMeshVertex, b: ConeMeshVertex, t: number): ConeMeshVertex {
  const position = new Cartesian3(
    a.position.x + (b.position.x - a.position.x) * t,
    a.position.y + (b.position.y - a.position.y) * t,
    a.position.z + (b.position.z - a.position.z) * t,
  );
  const normal = new Cartesian3(
    a.normal.x + (b.normal.x - a.normal.x) * t,
    a.normal.y + (b.normal.y - a.normal.y) * t,
    a.normal.z + (b.normal.z - a.normal.z) * t,
  );
  if (Cartesian3.magnitudeSquared(normal) > 1e-18) Cartesian3.normalize(normal, normal);
  else Cartesian3.clone(Cartesian3.UNIT_X, normal);
  return { position, normal };
}

/**
 * Find the ellipsoid crossing on an edge whose endpoints lie on opposite sides.
 * Bisection is stable at grazing angles where the quadratic discriminant is tiny.
 */
function coneEllipsoidEdgeIntersection(
  a: ConeMeshVertex,
  b: ConeMeshVertex,
  insetM: number,
): ConeMeshVertex {
  const aOutside = ellipsoidRadiusSquared(a.position, insetM) >= 1;
  let lo = 0;
  let hi = 1;
  for (let iteration = 0; iteration < 36; iteration += 1) {
    const mid = (lo + hi) * 0.5;
    const candidate = interpolateConeVertex(a, b, mid);
    const midOutside = ellipsoidRadiusSquared(candidate.position, insetM) >= 1;
    if (midOutside === aOutside) lo = mid;
    else hi = mid;
  }
  return interpolateConeVertex(a, b, (lo + hi) * 0.5);
}

/**
 * Minimum normalized ellipsoid radius squared over a triangle. This detects a
 * triangle that spans the Earth even when all three of its vertices lie outside.
 * Coordinates are scaled by the WGS84 axes, then the closest point to the origin
 * on the triangle is found using the standard Voronoi-region test.
 */
function triangleMinimumEllipsoidRadiusSquared(
  a: Cartesian3,
  b: Cartesian3,
  c: Cartesian3,
  insetM: number,
): number {
  const axisA = WGS84_A_M - insetM;
  const axisB = WGS84_B_M - insetM;
  const pa = new Cartesian3(a.x / axisA, a.y / axisA, a.z / axisB);
  const pb = new Cartesian3(b.x / axisA, b.y / axisA, b.z / axisB);
  const pc = new Cartesian3(c.x / axisA, c.y / axisA, c.z / axisB);
  const ab = Cartesian3.subtract(pb, pa, new Cartesian3());
  const ac = Cartesian3.subtract(pc, pa, new Cartesian3());
  const ap = new Cartesian3(-pa.x, -pa.y, -pa.z);
  const d1 = Cartesian3.dot(ab, ap);
  const d2 = Cartesian3.dot(ac, ap);

  const squared = (point: Cartesian3) => Cartesian3.magnitudeSquared(point);
  if (d1 <= 0 && d2 <= 0) return squared(pa);

  const bp = new Cartesian3(-pb.x, -pb.y, -pb.z);
  const d3 = Cartesian3.dot(ab, bp);
  const d4 = Cartesian3.dot(ac, bp);
  if (d3 >= 0 && d4 <= d3) return squared(pb);

  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) {
    const v = d1 / Math.max(1e-30, d1 - d3);
    const closest = new Cartesian3(pa.x + ab.x * v, pa.y + ab.y * v, pa.z + ab.z * v);
    return squared(closest);
  }

  const cp = new Cartesian3(-pc.x, -pc.y, -pc.z);
  const d5 = Cartesian3.dot(ab, cp);
  const d6 = Cartesian3.dot(ac, cp);
  if (d6 >= 0 && d5 <= d6) return squared(pc);

  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) {
    const w = d2 / Math.max(1e-30, d2 - d6);
    const closest = new Cartesian3(pa.x + ac.x * w, pa.y + ac.y * w, pa.z + ac.z * w);
    return squared(closest);
  }

  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0) {
    const edge = Cartesian3.subtract(pc, pb, new Cartesian3());
    const numerator = d4 - d3;
    const denominator = Math.max(1e-30, numerator + (d5 - d6));
    const w = numerator / denominator;
    const closest = new Cartesian3(pb.x + edge.x * w, pb.y + edge.y * w, pb.z + edge.z * w);
    return squared(closest);
  }

  const denominator = va + vb + vc;
  if (Math.abs(denominator) < 1e-24) return Math.min(squared(pa), squared(pb), squared(pc));
  const inverse = 1 / denominator;
  const v = vb * inverse;
  const w = vc * inverse;
  const closest = new Cartesian3(
    pa.x + ab.x * v + ac.x * w,
    pa.y + ab.y * v + ac.y * w,
    pa.z + ab.z * v + ac.z * w,
  );
  return squared(closest);
}

/** Clip a triangle to the exterior of the WGS84 ellipsoid (Sutherland-Hodgman). */
function clipConeTriangleToEarth(
  triangle: readonly ConeMeshVertex[],
  insetM: number,
): ConeMeshVertex[] {
  const output: ConeMeshVertex[] = [];
  let previous = triangle[triangle.length - 1];
  let previousOutside = ellipsoidRadiusSquared(previous.position, insetM) >= 1;

  for (const current of triangle) {
    const currentOutside = ellipsoidRadiusSquared(current.position, insetM) >= 1;
    if (currentOutside) {
      if (!previousOutside) output.push(coneEllipsoidEdgeIntersection(previous, current, insetM));
      output.push(current);
    } else if (previousOutside) {
      output.push(coneEllipsoidEdgeIntersection(previous, current, insetM));
    }
    previous = current;
    previousOutside = currentOutside;
  }
  return output;
}

function addConeGeometry(definition: ConeDefinition): ConeMeshData | null {
  const axisVector = Cartesian3.subtract(definition.end, definition.start, new Cartesian3());
  const length = Cartesian3.magnitude(axisVector);
  if (!Number.isFinite(length) || length < 1 || definition.segments < 8) return null;
  const axis = Cartesian3.divideByScalar(axisVector, length, axisVector);

  let up = Cartesian3.UNIT_Z;
  if (Math.abs(Cartesian3.dot(axis, up)) > 0.999) up = Cartesian3.UNIT_X;
  const right = Cartesian3.normalize(Cartesian3.cross(axis, up, new Cartesian3()), new Cartesian3());
  up = Cartesian3.normalize(Cartesian3.cross(right, axis, new Cartesian3()), new Cartesian3());

  // 128 angular samples remove visible polygon facets. Axial subdivisions let
  // the mesh/ellipsoid intersection follow the curved WGS84 limb rather than
  // connecting one hit ray to a neighbouring ray that misses the Earth.
  const angularSegments = Math.max(128, definition.segments);
  const axialSegments = 20;
  const positions: number[] = [];
  const normals: number[] = [];
  const indices: number[] = [];
  const slope = (definition.endRadiusM - definition.startRadiusM) / length;
  const sideRings: ConeMeshVertex[][] = [];

  // SOLAR_SHADOW_FIRST_IMPACT_CLIPPING_V2
  // Trace each cone generator independently and stop it at its FIRST WGS84
  // ellipsoid intersection. The previous triangle-only exterior clipping
  // retained both the near-side and far-side exterior pieces of a generator,
  // making the translucent cone appear to pass through the Earth and emerge
  // on the opposite hemisphere.
  const generatorStarts: Cartesian3[] = [];
  const generatorEnds: Cartesian3[] = [];
  const generatorRadials: Cartesian3[] = [];

  for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
    const angle = (angularIndex / angularSegments) * Math.PI * 2;
    const radial = new Cartesian3(
      right.x * Math.cos(angle) + up.x * Math.sin(angle),
      right.y * Math.cos(angle) + up.y * Math.sin(angle),
      right.z * Math.cos(angle) + up.z * Math.sin(angle),
    );
    const silhouetteScale = definition.wgs84SilhouetteScale
      ? wgs84ShadowSilhouetteScale(radial)
      : 1.0;
    const localStartRadiusM = definition.startRadiusM * silhouetteScale;
    const localEndRadiusM = definition.endRadiusM * silhouetteScale;
    const rayStart = new Cartesian3(
      definition.start.x + radial.x * localStartRadiusM,
      definition.start.y + radial.y * localStartRadiusM,
      definition.start.z + radial.z * localStartRadiusM,
    );
    const theoreticalEnd = new Cartesian3(
      definition.end.x + radial.x * localEndRadiusM,
      definition.end.y + radial.y * localEndRadiusM,
      definition.end.z + radial.z * localEndRadiusM,
    );

    let clippedEnd = Cartesian3.clone(theoreticalEnd, new Cartesian3());
    if (definition.clipToEarth) {
      const ray = Cartesian3.subtract(theoreticalEnd, rayStart, new Cartesian3());
      const rayLength = Cartesian3.magnitude(ray);
      if (Number.isFinite(rayLength) && rayLength > 1e-6) {
        Cartesian3.divideByScalar(ray, rayLength, ray);
        const firstEarthHit = rayEllipsoidIntersectionDistance(
          rayStart,
          ray,
          UNREAL_EARTH_CLIP_INSET_M,
        );
        if (firstEarthHit !== null && firstEarthHit > 0 && firstEarthHit < rayLength) {
          // Stay a metre outside the inset ellipsoid to avoid numerical
          // ambiguity at the clipping boundary. The inset itself is inside
          // WGS84, so the globe depth test covers this tiny safety margin.
          const stopDistance = Math.max(0, firstEarthHit - 1.0);
          clippedEnd = new Cartesian3(
            rayStart.x + ray.x * stopDistance,
            rayStart.y + ray.y * stopDistance,
            rayStart.z + ray.z * stopDistance,
          );
        }
      }
    }

    generatorStarts.push(rayStart);
    generatorEnds.push(clippedEnd);
    generatorRadials.push(radial);
  }

  // Build axial rings between each generator's Moon-side start and its own
  // first-impact endpoint. A generator that misses the Earth remains intact;
  // one that intersects can never continue beyond the near-side entry point.
  for (let axialIndex = 0; axialIndex <= axialSegments; axialIndex += 1) {
    const t = axialIndex / axialSegments;
    const ring: ConeMeshVertex[] = [];
    for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
      const rayStart = generatorStarts[angularIndex];
      const rayEnd = generatorEnds[angularIndex];
      const radial = generatorRadials[angularIndex];
      const localSlope = slope * (definition.wgs84SilhouetteScale
        ? wgs84ShadowSilhouetteScale(radial)
        : 1.0);
      const normal = new Cartesian3(
        radial.x - axis.x * localSlope,
        radial.y - axis.y * localSlope,
        radial.z - axis.z * localSlope,
      );
      Cartesian3.normalize(normal, normal);
      ring.push({
        position: new Cartesian3(
          rayStart.x + (rayEnd.x - rayStart.x) * t,
          rayStart.y + (rayEnd.y - rayStart.y) * t,
          rayStart.z + (rayEnd.z - rayStart.z) * t,
        ),
        normal,
      });
    }
    sideRings.push(ring);
  }

  const appendTriangle = (a: ConeMeshVertex, b: ConeMeshVertex, c: ConeMeshVertex) => {
    const ab = Cartesian3.subtract(b.position, a.position, new Cartesian3());
    const ac = Cartesian3.subtract(c.position, a.position, new Cartesian3());
    const areaVector = Cartesian3.cross(ab, ac, new Cartesian3());
    if (Cartesian3.magnitudeSquared(areaVector) < 1e-8) return;

    const baseIndex = positions.length / 3;
    for (const vertex of [a, b, c]) {
      positions.push(vertex.position.x, vertex.position.y, vertex.position.z);
      normals.push(vertex.normal.x, vertex.normal.y, vertex.normal.z);
    }
    indices.push(baseIndex, baseIndex + 1, baseIndex + 2);
  };

  const appendClippedTriangle = (
    a: ConeMeshVertex,
    b: ConeMeshVertex,
    c: ConeMeshVertex,
    subdivisionDepth = 0,
  ): void => {
    if (!definition.clipToEarth) {
      appendTriangle(a, b, c);
      return;
    }

    const inset = UNREAL_EARTH_CLIP_INSET_M;
    const aOutside = ellipsoidRadiusSquared(a.position, inset) >= 1;
    const bOutside = ellipsoidRadiusSquared(b.position, inset) >= 1;
    const cOutside = ellipsoidRadiusSquared(c.position, inset) >= 1;

    // A small triangle can cross the convex ellipsoid even when all three
    // corners are outside it. Subdivide only those grazing triangles until
    // the crossing is represented by actual inside/outside edges.
    if (aOutside && bOutside && cOutside && subdivisionDepth < 8 &&
        triangleMinimumEllipsoidRadiusSquared(a.position, b.position, c.position, inset) < 1.0) {
      const ab = interpolateConeVertex(a, b, 0.5);
      const bc = interpolateConeVertex(b, c, 0.5);
      const ca = interpolateConeVertex(c, a, 0.5);
      appendClippedTriangle(a, ab, ca, subdivisionDepth + 1);
      appendClippedTriangle(ab, b, bc, subdivisionDepth + 1);
      appendClippedTriangle(ca, bc, c, subdivisionDepth + 1);
      appendClippedTriangle(ab, bc, ca, subdivisionDepth + 1);
      return;
    }

    const polygon = clipConeTriangleToEarth([a, b, c], inset);
    if (polygon.length < 3) return;
    for (let index = 1; index < polygon.length - 1; index += 1) {
      appendTriangle(polygon[0], polygon[index], polygon[index + 1]);
    }
  };

  // Tessellate and clip every surface triangle individually. No un-clipped
  // far vertex can be connected across the globe to a clipped near vertex.
  for (let axialIndex = 0; axialIndex < axialSegments; axialIndex += 1) {
    const nearRing = sideRings[axialIndex];
    const farRing = sideRings[axialIndex + 1];
    for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
      const next = (angularIndex + 1) % angularSegments;
      const a = nearRing[angularIndex];
      const b = nearRing[next];
      const c = farRing[angularIndex];
      const d = farRing[next];
      appendClippedTriangle(a, b, c);
      appendClippedTriangle(b, d, c);
    }
  }

  if (definition.closeStartCap !== false) {
    // Close the Moon-facing/apex end for the existing solar-eclipse cones.
    // Earth-shadow shells intentionally omit this disk: the camera may be
    // inside the volume, and a clipped start cap creates radial wedge artifacts.
    const capNormal = new Cartesian3(-axis.x, -axis.y, -axis.z);
    const capCenter: ConeMeshVertex = {
      position: Cartesian3.clone(definition.start, new Cartesian3()),
      normal: capNormal,
    };
    const startRing = sideRings[0];
    for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
      const next = (angularIndex + 1) % angularSegments;
      const a: ConeMeshVertex = { position: startRing[angularIndex].position, normal: capNormal };
      const b: ConeMeshVertex = { position: startRing[next].position, normal: capNormal };
      appendClippedTriangle(capCenter, a, b);
    }
  }

  // Uint16 is sufficient for the fixed 128x20 tessellation after triangle
  // clipping; retain Cesium's broad compatibility with older WebGL contexts.
  if (positions.length === 0 || positions.length / 3 > 65_535) return null;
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
// SOLAR_GROUND_DEPTH_PUBLIC_SAMPLER_V11
export class SolarEclipseShadowCones {
  private readonly viewer: Viewer;
  private conePrimitives: Primitive[] = [];
  // SHADOW_POSTPROCESS_STAGE_RETURN_TYPE_FIX_V1: infer PostProcessStage | PostProcessStageComposite from Cesium's add() API.
  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;
  // TOP_VIEW_ONLY_SOLAR_SHADOWS_V12: preserve user toggles, gate actual rendering by camera mode.
  private topViewEnabled = false;

  private showUmbraCone = false;
  private showPenumbraCone = false;
  private showAntumbraCone = false;
  // EARTH_UMBRA_PENUMBRA_GEOMETRY_V24 · independent from Moon-cast solar cones.
  private showEarthUmbraCone = false;
  private showEarthPenumbraCone = false;
  private earthShadowPrimitives: Primitive[] = [];
  private lastEarthShadowDirection: Cartesian3 | null = null;
  private lastEarthShadowBuildAt = 0;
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

  // TOP_VIEW_ONLY_SOLAR_SHADOWS_V12
  // Umbra/penumbra/antumbra ground projections and all 3D shadow cones are
  // visible only in the dedicated overhead (top-down) camera mode. User checkbox
  // selections are retained while other camera modes are active.
  setTopViewEnabled(enabled: boolean): void {
    const next = Boolean(enabled);
    if (this.topViewEnabled === next) return;
    this.topViewEnabled = next;
    if (!next) {
      this.removeConePrimitives();
      this.removeEarthShadowPrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      this.lastConeBuildAt = 0;
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
    }
    this.updateGroundProjectionStage();
    if (next && this.latestSun && this.latestMoon &&
        (this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone)) {
      this.rebuildCones();
    }
    if (next && this.latestSun && (this.showEarthUmbraCone || this.showEarthPenumbraCone)) {
      this.rebuildEarthShadowCones();
    }
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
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

  // Earth-centred shadow volumes are separate controls from the Moon-cast
  // solar-eclipse cones. Their state is remembered outside Top View.
  setEarthShadowConeVisibility(showUmbra: boolean, showPenumbra: boolean): void {
    const nextUmbra = Boolean(showUmbra);
    const nextPenumbra = Boolean(showPenumbra);
    if (this.showEarthUmbraCone === nextUmbra && this.showEarthPenumbraCone === nextPenumbra) return;
    this.showEarthUmbraCone = nextUmbra;
    this.showEarthPenumbraCone = nextPenumbra;
    if (!this.topViewEnabled || !this.latestSun || (!nextUmbra && !nextPenumbra)) {
      this.removeEarthShadowPrimitives();
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
    } else {
      this.rebuildEarthShadowCones();
    }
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
    if (this.topViewEnabled && this.latestSun && (this.showEarthUmbraCone || this.showEarthPenumbraCone)) {
      this.rebuildEarthShadowCones();
    }
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  update(
    sunEcef: Cartesian3 | undefined,
    moonEcef: Cartesian3 | undefined,
    sunRadiusKm: number,
    moonRadiusKm: number,
  ): void {
    if (this.viewer.isDestroyed()) return;
    const anyVisible = this.topViewEnabled && (
      this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone ||
      this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection ||
      this.showEarthUmbraCone || this.showEarthPenumbraCone
    );

    if (!finiteCartesian(sunEcef) || !finiteCartesian(moonEcef)) {
      this.latestSun = null;
      this.latestMoon = null;
      this.updateGroundProjectionStage();
      this.removeConePrimitives();
      this.removeEarthShadowPrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      this.lastConeBuildAt = 0;
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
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
    const now = performance.now();
    this.updateEarthShadowConeMeshes(now);

    if (!anyVisible) return;
    if (!this.showUmbraCone && !this.showPenumbraCone && !this.showAntumbraCone) {
      if (this.conePrimitives.length > 0) this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      return;
    }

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
      this.topViewEnabled && this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );
  }

  clear(): void {
    this.removeConePrimitives();
    this.removeEarthShadowPrimitives();
    this.lastEarthShadowDirection = null;
    this.lastEarthShadowBuildAt = 0;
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

  private updateEarthShadowConeMeshes(now: number): void {
    const sunEcef = this.latestSun;
    if (!this.topViewEnabled || !sunEcef ||
        (!this.showEarthUmbraCone && !this.showEarthPenumbraCone)) {
      if (this.earthShadowPrimitives.length > 0) this.removeEarthShadowPrimitives();
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
      return;
    }

    const direction = Cartesian3.normalize(sunEcef, new Cartesian3());
    const angleChanged = !this.lastEarthShadowDirection ||
      Math.acos(clamp(Cartesian3.dot(this.lastEarthShadowDirection, direction), -1, 1)) >= EARTH_SHADOW_DIRECTION_EPSILON_RAD;
    if (this.earthShadowPrimitives.length === 0 ||
        (angleChanged && now - this.lastEarthShadowBuildAt >= EARTH_SHADOW_REBUILD_INTERVAL_MS)) {
      this.rebuildEarthShadowCones(now);
    }
  }

  private rebuildEarthShadowCones(now = performance.now()): void {
    this.removeEarthShadowPrimitives();
    if (this.viewer.isDestroyed() || !this.topViewEnabled || !this.latestSun ||
        (!this.showEarthUmbraCone && !this.showEarthPenumbraCone)) {
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
      return;
    }

    const sunEcef = this.latestSun;
    if (!sunEcef) return;
    const sunDistanceM = Cartesian3.magnitude(sunEcef);
    const sunRadiusM = this.latestSunRadiusKm * 1000;
    if (!Number.isFinite(sunDistanceM) || sunDistanceM <= 1 ||
        !Number.isFinite(sunRadiusM) || sunRadiusM <= WGS84_A_M) {
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
      return;
    }

    // DE441 Earth-to-Sun vector points toward the Sun. Earth's shadow extends
    // along the exact opposite ECEF direction from the geocentre.
    const awayFromSun = Cartesian3.negate(
      Cartesian3.normalize(sunEcef, new Cartesian3()),
      new Cartesian3(),
    );

    // Build the outer penumbra first so the denser umbra is composited above it.
    if (this.showEarthPenumbraCone && this.penumbraColor.alpha > 0) {
      const endDistanceM = EARTH_SHADOW_CONE_LENGTH_M;
      const penumbraSlope = (sunRadiusM + WGS84_A_M) / sunDistanceM;
      const startDistanceM = EARTH_SHADOW_START_OFFSET_M;
      const startRadiusM = WGS84_A_M + startDistanceM * penumbraSlope;
      const endRadiusM = WGS84_A_M + endDistanceM * penumbraSlope;
      const start = Cartesian3.multiplyByScalar(awayFromSun, startDistanceM, new Cartesian3());
      const end = Cartesian3.multiplyByScalar(awayFromSun, endDistanceM, new Cartesian3());
      this.addCone({
        start,
        end,
        startRadiusM,
        endRadiusM,
        segments: 128,
        // This shell starts outside the globe's projected silhouette; do not
        // feed Earth-origin generators through the Moon-cone first-hit clipper.
        clipToEarth: false,
        color: this.penumbraColor,
        wgs84SilhouetteScale: true,
        closeStartCap: false,
      }, this.earthShadowPrimitives);
    }

    if (this.showEarthUmbraCone && this.umbraColor.alpha > 0) {
      // Similar triangles: the umbra narrows to a real apex behind Earth.
      const umbraLengthM = (WGS84_A_M * sunDistanceM) / (sunRadiusM - WGS84_A_M);
      if (Number.isFinite(umbraLengthM) && umbraLengthM > EARTH_SHADOW_START_OFFSET_M) {
        const startDistanceM = EARTH_SHADOW_START_OFFSET_M;
        const umbraSlope = (sunRadiusM - WGS84_A_M) / sunDistanceM;
        const startRadiusM = WGS84_A_M - startDistanceM * umbraSlope;
        const start = Cartesian3.multiplyByScalar(awayFromSun, startDistanceM, new Cartesian3());
        const end = Cartesian3.multiplyByScalar(awayFromSun, umbraLengthM, new Cartesian3());
        this.addCone({
          start,
          end,
          startRadiusM,
          endRadiusM: 0,
          segments: 128,
          clipToEarth: false,
          color: this.umbraColor,
          wgs84SilhouetteScale: true,
          closeStartCap: false,
        }, this.earthShadowPrimitives);
      }
    }

    this.lastEarthShadowDirection = Cartesian3.normalize(sunEcef, new Cartesian3());
    this.lastEarthShadowBuildAt = now;
    this.viewer.scene.requestRender();
  }

  private removeEarthShadowPrimitives(): void {
    if (this.viewer.isDestroyed()) {
      this.earthShadowPrimitives = [];
      return;
    }
    for (const primitive of this.earthShadowPrimitives) {
      if (!primitive.isDestroyed()) this.viewer.scene.primitives.remove(primitive);
    }
    this.earthShadowPrimitives = [];
  }

  private rebuildCones(now = performance.now()): void {
    this.removeConePrimitives();
    if (this.viewer.isDestroyed() || !this.topViewEnabled || !this.latestSun || !this.latestMoon ||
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
        segments: 128,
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
          segments: 128,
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
        segments: 128,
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

  private addCone(definition: ConeDefinition, target: Primitive[] = this.conePrimitives): void {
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
    target.push(primitive);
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
