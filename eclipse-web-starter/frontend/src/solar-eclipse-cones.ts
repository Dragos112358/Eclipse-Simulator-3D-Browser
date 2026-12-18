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
  Primitive,
  PrimitiveType,
  type Viewer,
} from 'cesium';

/**
 * Procedural solar-eclipse shadow volumes, ported from OrbitalManager.cpp:
 *   - GenerateDynamicCone()
 *   - DrawEclipseShadowCones()
 *   - DrawAntumbraCone3D()
 *   - DrawPenumbraCone3D()
 *
 * Inputs are the physical, global ECEF positions produced by the frontend's
 * DE440 interpolation. They are NOT the camera-relative celestial billboards.
 * All geometry is generated in ECEF metres and is rebuilt in scene.preUpdate,
 * after the app has interpolated the current simulation-time positions.
 *
 * Differences from the legacy Unreal implementation:
 *   - Earth clipping uses the WGS84 oblate ellipsoid instead of a sphere.
 *   - The Unreal 10.5 km inward clipping margin is retained to avoid z-fighting
 *     between the translucent cone surface and the globe.
 *   - Sun/Moon radii come from the backend DE440 body records.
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

const WGS84_A_M = 6_378_137.0;
const WGS84_B_M = 6_356_752.314245;
const UNREAL_EARTH_CLIP_INSET_M = 10_500.0;
const ANTUMBRA_EXTRA_BEYOND_EARTH_M = 5_000_000.0;
const PENUMBRA_FAR_LENGTH_M = 400_000_000.0;
const POSITION_REBUILD_EPSILON_M = 0.25;

const UMBRA_COLOR = new Color(0.018, 0.025, 0.050, 0.54);
const ANTUMBRA_COLOR = new Color(0.035, 0.045, 0.080, 0.40);
const PENUMBRA_COLOR = new Color(0.20, 0.16, 0.105, 0.17);

function finiteCartesian(value: Cartesian3 | undefined): value is Cartesian3 {
  return Boolean(value) && Number.isFinite(value!.x) && Number.isFinite(value!.y) && Number.isFinite(value!.z);
}

function addConeGeometry(
  definition: ConeDefinition,
): ConeMeshData | null {
  const axis = Cartesian3.subtract(definition.end, definition.start, new Cartesian3());
  const length = Cartesian3.magnitude(axis);
  if (!Number.isFinite(length) || length < 1 || definition.segments < 8) return null;
  Cartesian3.normalize(axis, axis);

  // Same stable basis construction as OrbitalManager::GenerateDynamicCone.
  let up = Cartesian3.UNIT_Z;
  if (Math.abs(Cartesian3.dot(axis, up)) > 0.999) up = Cartesian3.UNIT_X;
  const right = Cartesian3.normalize(Cartesian3.cross(axis, up, new Cartesian3()), new Cartesian3());
  up = Cartesian3.normalize(Cartesian3.cross(right, axis, new Cartesian3()), new Cartesian3());

  const positions: number[] = [];
  const normals: number[] = [];
  const indices: number[] = [];
  const segments = definition.segments;
  const step = (Math.PI * 2) / segments;

  for (let i = 0; i <= segments; i += 1) {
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
      if (earthHit !== null && earthHit > 0 && earthHit < theoreticalDistance) {
        finalDistance = earthHit;
      }
    }

    const actualEnd = new Cartesian3(
      rayStart.x + ray.x * finalDistance,
      rayStart.y + ray.y * finalDistance,
      rayStart.z + ray.z * finalDistance,
    );

    // Match the source mesh's radial normals and paired start/end vertices.
    positions.push(rayStart.x, rayStart.y, rayStart.z);
    normals.push(radial.x, radial.y, radial.z);
    positions.push(actualEnd.x, actualEnd.y, actualEnd.z);
    normals.push(radial.x, radial.y, radial.z);
  }

  const centerStartIndex = (segments + 1) * 2;
  positions.push(definition.start.x, definition.start.y, definition.start.z);
  normals.push(-axis.x, -axis.y, -axis.z);

  // Same triangle topology as GenerateDynamicCone(): two side triangles and
  // one start-cap triangle per segment. There is deliberately no far-end cap.
  for (let i = 0; i < segments; i += 1) {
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

/** Return the first positive ray distance to the inset WGS84 ellipsoid. */
function rayEllipsoidIntersectionDistance(
  origin: Cartesian3,
  direction: Cartesian3,
  insetM = 0,
): number | null {
  const a = WGS84_A_M - insetM;
  const b = WGS84_B_M - insetM;
  if (a <= 0 || b <= 0) return null;

  // Scale x/y by the equatorial radius and z by the polar radius. Solving
  // |O + tD|^2 = 1 in scaled space yields t in metres because D is unit ECEF.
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

export class SolarEclipseShadowCones {
  private readonly viewer: Viewer;
  private primitives: Primitive[] = [];
  private showUmbra = false;
  private showPenumbra = false;
  private lastSun: Cartesian3 | null = null;
  private lastMoon: Cartesian3 | null = null;
  private lastSunRadiusKm = 0;
  private lastMoonRadiusKm = 0;

  constructor(viewer: Viewer) {
    this.viewer = viewer;
  }

  setVisibility(showUmbra: boolean, showPenumbra: boolean): void {
    const changed = this.showUmbra !== showUmbra || this.showPenumbra !== showPenumbra;
    this.showUmbra = showUmbra;
    this.showPenumbra = showPenumbra;
    if (changed) {
      this.lastSun = null;
      this.lastMoon = null;
    }
    if (!showUmbra && !showPenumbra) this.removePrimitives();
  }

  update(
    sunEcef: Cartesian3 | undefined,
    moonEcef: Cartesian3 | undefined,
    sunRadiusKm: number,
    moonRadiusKm: number,
  ): void {
    if (this.viewer.isDestroyed()) return;
    if (!this.showUmbra && !this.showPenumbra) return;
    if (!finiteCartesian(sunEcef) || !finiteCartesian(moonEcef)) {
      this.removePrimitives();
      this.lastSun = null;
      this.lastMoon = null;
      return;
    }

    const safeSunRadius = Number.isFinite(sunRadiusKm) && sunRadiusKm > 0 ? sunRadiusKm : 695_700;
    const safeMoonRadius = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;
    const unchanged = this.lastSun && this.lastMoon &&
      Cartesian3.distance(this.lastSun, sunEcef) < POSITION_REBUILD_EPSILON_M &&
      Cartesian3.distance(this.lastMoon, moonEcef) < POSITION_REBUILD_EPSILON_M &&
      this.lastSunRadiusKm === safeSunRadius && this.lastMoonRadiusKm === safeMoonRadius;
    if (unchanged) return;

    this.removePrimitives();
    this.lastSun = Cartesian3.clone(sunEcef, new Cartesian3());
    this.lastMoon = Cartesian3.clone(moonEcef, new Cartesian3());
    this.lastSunRadiusKm = safeSunRadius;
    this.lastMoonRadiusKm = safeMoonRadius;

    const sunToMoon = Cartesian3.subtract(moonEcef, sunEcef, new Cartesian3());
    const sunMoonDistance = Cartesian3.magnitude(sunToMoon);
    if (!Number.isFinite(sunMoonDistance) || sunMoonDistance < 1) return;
    const direction = Cartesian3.normalize(sunToMoon, sunToMoon);
    const sunRadiusM = safeSunRadius * 1000;
    const moonRadiusM = safeMoonRadius * 1000;
    if (sunRadiusM <= moonRadiusM) return;

    const earthAxisHit = rayEllipsoidIntersectionDistance(moonEcef, direction, 0);
    const distanceToEarthCentrePlane = -(
      moonEcef.x * direction.x + moonEcef.y * direction.y + moonEcef.z * direction.z
    );

    // UMBRA: convergent cone, terminating at its physical apex. The side rays
    // are individually clipped against the WGS84 ellipsoid just like the
    // legacy GenerateDynamicCone() clipped each generated edge ray.
    const umbraLengthM = (moonRadiusM * sunMoonDistance) / (sunRadiusM - moonRadiusM);
    const umbraTip = new Cartesian3(
      moonEcef.x + direction.x * umbraLengthM,
      moonEcef.y + direction.y * umbraLengthM,
      moonEcef.z + direction.z * umbraLengthM,
    );

    if (this.showUmbra) {
      this.addCone({
        start: moonEcef,
        end: umbraTip,
        startRadiusM: moonRadiusM,
        endRadiusM: 0,
        segments: 64,
        clipToEarth: true,
        color: UMBRA_COLOR,
      });

      // ANTUMBRA: only exists beyond the umbral apex when that apex lies
      // between the Moon and the Earth surface. This is essential for annular
      // and hybrid eclipses and mirrors DrawAntumbraCone3D().
      if (earthAxisHit !== null && umbraLengthM < earthAxisHit) {
        const antumbraEndFromMoon = distanceToEarthCentrePlane + ANTUMBRA_EXTRA_BEYOND_EARTH_M;
        const antumbraLengthM = antumbraEndFromMoon - umbraLengthM;
        if (antumbraLengthM > 1) {
          const antumbraEnd = new Cartesian3(
            moonEcef.x + direction.x * antumbraEndFromMoon,
            moonEcef.y + direction.y * antumbraEndFromMoon,
            moonEcef.z + direction.z * antumbraEndFromMoon,
          );
          const antumbraEndRadiusM = antumbraLengthM * (moonRadiusM / umbraLengthM);
          this.addCone({
            start: umbraTip,
            end: antumbraEnd,
            startRadiusM: 0,
            endRadiusM: antumbraEndRadiusM,
            segments: 64,
            clipToEarth: true,
            color: ANTUMBRA_COLOR,
          });
        }
      }
    }

    // PENUMBRA: divergent cone with its virtual apex between Sun and Moon.
    // Preserve the Unreal endpoint rule: stop around the Earth when its axis
    // points toward Earth, otherwise draw 400,000 km into space.
    if (this.showPenumbra) {
      const penumbraVirtualLengthM =
        (moonRadiusM * sunMoonDistance) / (sunRadiusM + moonRadiusM);
      const centralAxisHitsEarth = earthAxisHit !== null;
      let penumbraLengthM: number;
      if (distanceToEarthCentrePlane > 0) {
        penumbraLengthM = distanceToEarthCentrePlane +
          (centralAxisHitsEarth ? WGS84_A_M * 0.5 : WGS84_A_M);
      } else {
        penumbraLengthM = PENUMBRA_FAR_LENGTH_M;
      }
      penumbraLengthM = Math.max(1, penumbraLengthM);
      const penumbraEndRadiusM = moonRadiusM *
        ((penumbraVirtualLengthM + penumbraLengthM) / penumbraVirtualLengthM);
      const penumbraEnd = new Cartesian3(
        moonEcef.x + direction.x * penumbraLengthM,
        moonEcef.y + direction.y * penumbraLengthM,
        moonEcef.z + direction.z * penumbraLengthM,
      );
      this.addCone({
        start: moonEcef,
        end: penumbraEnd,
        startRadiusM: moonRadiusM,
        endRadiusM: penumbraEndRadiusM,
        segments: 36,
        clipToEarth: false,
        color: PENUMBRA_COLOR,
      });
    }
  }

  clear(): void {
    this.removePrimitives();
    this.lastSun = null;
    this.lastMoon = null;
  }

  destroy(): void {
    this.clear();
  }

  private addCone(definition: ConeDefinition): void {
    const mesh = addConeGeometry(definition);
    if (!mesh || this.viewer.isDestroyed()) return;

    // Cesium 1.140's GeometryAttributes TypeScript declaration requires the
    // full attribute shape, even though PerInstanceColorAppearance only reads
    // position + normal. Keep every attribute at the same vertex count.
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
        position: new GeometryAttribute({
          componentDatatype: ComponentDatatype.DOUBLE,
          componentsPerAttribute: 3,
          values: mesh.positions,
        }),
        normal: new GeometryAttribute({
          componentDatatype: ComponentDatatype.FLOAT,
          componentsPerAttribute: 3,
          values: mesh.normals,
        }),
        st: new GeometryAttribute({
          componentDatatype: ComponentDatatype.FLOAT,
          componentsPerAttribute: 2,
          values: stValues,
        }),
        bitangent: new GeometryAttribute({
          componentDatatype: ComponentDatatype.FLOAT,
          componentsPerAttribute: 3,
          values: bitangentValues,
        }),
        tangent: new GeometryAttribute({
          componentDatatype: ComponentDatatype.FLOAT,
          componentsPerAttribute: 3,
          values: tangentValues,
        }),
        color: new GeometryAttribute({
          componentDatatype: ComponentDatatype.FLOAT,
          componentsPerAttribute: 4,
          values: colorValues,
        }),
      },
      indices: mesh.indices,
      primitiveType: PrimitiveType.TRIANGLES,
      boundingSphere: BoundingSphere.fromVertices(mesh.positions),
    });

    const instance = new GeometryInstance({
      geometry,
      attributes: {
        color: ColorGeometryInstanceAttribute.fromColor(definition.color),
      },
    });

    const primitive = new Primitive({
      geometryInstances: instance,
      appearance: new PerInstanceColorAppearance({
        flat: true,
        translucent: true,
        closed: false,
        renderState: {
          depthTest: { enabled: true },
          depthMask: false,
        },
      }),
      asynchronous: false,
      allowPicking: false,
      cull: false,
      releaseGeometryInstances: true,
    });

    // This is invoked from scene.preUpdate, before Cesium updates its primitive
    // collection for the frame. The newly generated mesh is therefore ready for
    // the same frame rather than being added from preRender (too late to draw).
    this.viewer.scene.primitives.add(primitive);
    this.primitives.push(primitive);
  }

  private removePrimitives(): void {
    if (this.viewer.isDestroyed()) {
      this.primitives = [];
      return;
    }
    for (const primitive of this.primitives) {
      if (!primitive.isDestroyed()) this.viewer.scene.primitives.remove(primitive);
    }
    this.primitives = [];
  }
}
