// PLANETARY_GPU_SPHERE_RENDERER_V8
// Textured, genuinely 3D planetary spheres. Each planet is a GPU Primitive built
// from EllipsoidGeometry + MaterialAppearance(Image). Its world modelMatrix carries
// the DE441 visual-proxy position, apparent radius, and IAU body-fixed orientation.
// Rotation is evaluated only from Cesium JulianDate: pause freezes, x300 runs 300x,
// reverse runs backwards. The animation has no wall-clock dependency.

import {
  BoundingSphere,
  Cartesian2,
  Cartesian3,
  ComponentDatatype,
  EllipsoidGeometry,
  Geometry,
  GeometryAttribute,
  GeometryInstance,
  JulianDate,
  Material,
  MaterialAppearance,
  Matrix4,
  Primitive,
  PrimitiveType,
  Quaternion,
  ShadowMode,
  type Viewer,
} from 'cesium';
import { computeIauPlanetOrientationEcef } from './planetary-rotation';
import { SATURN_RINGS_TEXTURE } from './celestial-textures';

export type PlanetaryMeshTarget = {
  name: string;
  positionEcef: Cartesian3 | undefined;
  radiusM: number;
  /** Physical body radius used to scale Saturn's ring plane from the apparent globe. */
  physicalRadiusKm?: number;
  /** DE441/backend equatorial outer radius of Saturn's rings. */
  ringOuterRadiusKm?: number;
};

export type PlanetaryMeshFrame = {
  time: JulianDate;
  observerPositionEcef: Cartesian3;
  planets: PlanetaryMeshTarget[];
};

type PlanetMeshState = {
  primitive: Primitive | null;
  modelMatrix: Matrix4;
  orientation: Quaternion;
  scale: Cartesian3;
};

const SPHERE_STACK_PARTITIONS = 48;
const SPHERE_SLICE_PARTITIONS = 64;

// SATURN_IAU_ORIENTED_3D_RING_MESH_AND_CRISP_LABELS_V8
// SATURN_RING_GEOMETRY_REQUIRED_ATTRIBUTES_V9
// The texture is a face-on annulus. Geometry is an actual thin 3D annular
// surface in Saturn's body-fixed XY plane; the body quaternion supplies tilt.
const SATURN_MEAN_RADIUS_KM = 58_232.0;
const SATURN_RING_OUTER_RADIUS_KM = 136_780.0;
const SATURN_RING_INNER_RADIUS_RATIO = 0.49;
const SATURN_TEXTURE_INNER_RADIUS = 0.60;
const SATURN_TEXTURE_OUTER_RADIUS = 0.94;
const SATURN_RING_SEGMENTS = 192;

function createSaturnRingGeometry(): Geometry {
  const positions = new Float64Array((SATURN_RING_SEGMENTS + 1) * 2 * 3);
  const normals = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 3);
  const st = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 2);
  // Cesium 1.140's GeometryAttributes TypeScript contract requires these
  // arrays as well, even though TEXTURED MaterialAppearance consumes position,
  // normal and st. Supply a right-handed local frame and neutral vertex colour.
  const tangent = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 3);
  const bitangent = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 3);
  const color = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 4);
  const indices = new Uint16Array(SATURN_RING_SEGMENTS * 6);
  const innerRadius = SATURN_RING_INNER_RADIUS_RATIO;
  const radialSpan = 1 - innerRadius;

  for (let segment = 0; segment <= SATURN_RING_SEGMENTS; segment += 1) {
    const angle = (segment / SATURN_RING_SEGMENTS) * Math.PI * 2;
    const cosine = Math.cos(angle);
    const sine = Math.sin(angle);
    for (let edge = 0; edge < 2; edge += 1) {
      const physicalRadius = edge === 0 ? innerRadius : 1;
      const vertex = segment * 2 + edge;
      const positionOffset = vertex * 3;
      positions[positionOffset] = physicalRadius * cosine;
      positions[positionOffset + 1] = physicalRadius * sine;
      positions[positionOffset + 2] = 0;
      normals[positionOffset] = 0;
      normals[positionOffset + 1] = 0;
      normals[positionOffset + 2] = 1;

      // Stretch the image's painted annulus onto the real Saturn ring radii,
      // instead of preserving the oversized transparent centre in the PNG.
      const physicalT = (physicalRadius - innerRadius) / radialSpan;
      const textureRadius = SATURN_TEXTURE_INNER_RADIUS +
        physicalT * (SATURN_TEXTURE_OUTER_RADIUS - SATURN_TEXTURE_INNER_RADIUS);
      const stOffset = vertex * 2;
      st[stOffset] = 0.5 + 0.5 * textureRadius * cosine;
      st[stOffset + 1] = 0.5 + 0.5 * textureRadius * sine;

      // Local +X is radial and local +Y is tangential; X cross Y = +Z.
      // The material shader does not sample these attributes, but Cesium's
      // complete GeometryAttributes declaration requires them to be present.
      tangent[positionOffset] = cosine;
      tangent[positionOffset + 1] = sine;
      tangent[positionOffset + 2] = 0;
      bitangent[positionOffset] = -sine;
      bitangent[positionOffset + 1] = cosine;
      bitangent[positionOffset + 2] = 0;
      const colorOffset = vertex * 4;
      color[colorOffset] = 1;
      color[colorOffset + 1] = 1;
      color[colorOffset + 2] = 1;
      color[colorOffset + 3] = 1;
    }
  }

  for (let segment = 0; segment < SATURN_RING_SEGMENTS; segment += 1) {
    const base = segment * 2;
    const next = base + 2;
    const offset = segment * 6;
    // Counter-clockwise winding when viewed from Saturn's north pole (+Z).
    indices[offset] = base;
    indices[offset + 1] = base + 1;
    indices[offset + 2] = next + 1;
    indices[offset + 3] = base;
    indices[offset + 4] = next + 1;
    indices[offset + 5] = next;
  }

  return new Geometry({
    attributes: {
      position: new GeometryAttribute({
        componentDatatype: ComponentDatatype.DOUBLE,
        componentsPerAttribute: 3,
        values: positions,
      }),
      normal: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 3,
        values: normals,
      }),
      st: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 2,
        values: st,
      }),
      tangent: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 3,
        values: tangent,
      }),
      bitangent: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 3,
        values: bitangent,
      }),
      color: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 4,
        values: color,
      }),
    },
    indices,
    primitiveType: PrimitiveType.TRIANGLES,
    boundingSphere: BoundingSphere.fromVertices(positions),
  });
}


export class PlanetaryMeshRenderer {
  private readonly viewer: Viewer;
  private readonly states = new Map<string, PlanetMeshState>();
  private saturnRingPrimitive: Primitive | null = null;
  private readonly saturnRingModelMatrix = Matrix4.clone(Matrix4.IDENTITY);
  private readonly saturnRingScale = new Cartesian3(1, 1, 1);
  private destroyed = false;

  constructor(viewer: Viewer, textureUrls: Record<string, string>) {
    this.viewer = viewer;
    for (const [name, textureUrl] of Object.entries(textureUrls)) {
      if (name === 'Sun' || name === 'Moon') continue;
      const state: PlanetMeshState = {
        primitive: null,
        modelMatrix: Matrix4.clone(Matrix4.IDENTITY),
        orientation: new Quaternion(),
        scale: new Cartesian3(1, 1, 1),
      };
      this.states.set(name, state);
      void this.loadPlanetMesh(name, textureUrl, state);
    }
    void this.loadSaturnRingMesh();
  }

  private async loadPlanetMesh(
    name: string,
    textureUrl: string,
    state: PlanetMeshState,
  ): Promise<void> {
    // PLANETARY_ASYNC_MATERIAL_DISPOSE_V6
    // The image material can finish loading after the owning Viewer was destroyed.
    // Keep ownership explicit so that late completions cannot retain old-session
    // texture resources or hand them to a different WebGL context.
    let material: Material | null = null;
    let materialTransferredToPrimitive = false;
    try {
      // Cesium loads the source image into a GPU texture once. The image is not
      // drawn into a canvas and is never re-encoded during animation.
      material = await Material.fromTypeAsync('Image', {
        image: textureUrl,
        repeat: new Cartesian2(1, 1),
      });
      if (this.destroyed || this.viewer.isDestroyed()) {
        if (!material.isDestroyed()) material.destroy();
        return;
      }

      const appearance = new MaterialAppearance({
        material,
        materialSupport: MaterialAppearance.MaterialSupport.TEXTURED,
        flat: false,
        faceForward: false,
        closed: true,
        translucent: false,
      });
      const geometry = new EllipsoidGeometry({
        radii: new Cartesian3(1, 1, 1),
        vertexFormat: appearance.vertexFormat,
        stackPartitions: SPHERE_STACK_PARTITIONS,
        slicePartitions: SPHERE_SLICE_PARTITIONS,
      });
      const instance = new GeometryInstance({
        geometry,
        modelMatrix: Matrix4.IDENTITY,
        id: `planet-gpu-${name.toLowerCase()}`,
      });
      const primitive = new Primitive({
        geometryInstances: instance,
        appearance,
        modelMatrix: state.modelMatrix,
        show: false,
        asynchronous: true,
        compressVertices: true,
        allowPicking: false,
        releaseGeometryInstances: true,
        shadows: ShadowMode.DISABLED,
      });
      state.primitive = this.viewer.scene.primitives.add(primitive);
      materialTransferredToPrimitive = true;
      this.viewer.scene.requestRender();
      console.info(`[Planet GPU sphere] ${name}: Image material + EllipsoidGeometry created from ${textureUrl}.`);
    } catch (error) {
      if (material && !materialTransferredToPrimitive && !material.isDestroyed()) {
        material.destroy();
      }
      console.error(`[Planet GPU sphere] ${name}: texture/mesh creation failed for ${textureUrl}.`, error);
    }
  }

  private async loadSaturnRingMesh(): Promise<void> {
    let material: Material | null = null;
    let materialTransferredToPrimitive = false;
    try {
      material = await Material.fromTypeAsync('Image', {
        image: SATURN_RINGS_TEXTURE,
        repeat: new Cartesian2(1, 1),
      });
      if (this.destroyed || this.viewer.isDestroyed()) {
        if (!material.isDestroyed()) material.destroy();
        return;
      }

      const appearance = new MaterialAppearance({
        material,
        materialSupport: MaterialAppearance.MaterialSupport.TEXTURED,
        flat: true,
        faceForward: true,
        closed: false,
        translucent: true,
      });
      const geometry = createSaturnRingGeometry();
      const primitive = new Primitive({
        geometryInstances: new GeometryInstance({
          geometry,
          modelMatrix: Matrix4.IDENTITY,
          id: 'saturn-iau-oriented-ring-mesh',
        }),
        appearance,
        modelMatrix: this.saturnRingModelMatrix,
        show: false,
        asynchronous: false,
        compressVertices: true,
        allowPicking: false,
        releaseGeometryInstances: true,
        shadows: ShadowMode.DISABLED,
      });
      this.saturnRingPrimitive = this.viewer.scene.primitives.add(primitive);
      materialTransferredToPrimitive = true;
      this.viewer.scene.requestRender();
      console.info(`[Planet GPU sphere] Saturn: IAU-oriented transparent 3D ring mesh loaded from ${SATURN_RINGS_TEXTURE}.`);
    } catch (error) {
      if (material && !materialTransferredToPrimitive && !material.isDestroyed()) {
        material.destroy();
      }
      console.error('[Planet GPU sphere] Saturn ring mesh could not be created.', error);
    }
  }

  update(frame: PlanetaryMeshFrame): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;

    for (const target of frame.planets) {
      const state = this.states.get(target.name);
      const primitive = state?.primitive;
      if (!state || !primitive || primitive.isDestroyed()) continue;

      if (!target.positionEcef || !Number.isFinite(target.radiusM) || target.radiusM <= 0) {
        primitive.show = false;
        continue;
      }

      const orientation = computeIauPlanetOrientationEcef(
        target.name,
        frame.time,
        frame.observerPositionEcef,
        state.orientation,
      );
      if (!orientation) continue;

      // Scale a unit UV sphere to the apparent angular radius already computed
      // by the DE441 visual-proxy pipeline. Translation/rotation/scale are all
      // applied as one GPU primitive model matrix; vertex buffers stay unchanged.
      state.scale.x = target.radiusM;
      state.scale.y = target.radiusM;
      state.scale.z = target.radiusM;
      Matrix4.fromTranslationQuaternionRotationScale(
        target.positionEcef,
        state.orientation,
        state.scale,
        state.modelMatrix,
      );
      primitive.modelMatrix = state.modelMatrix;
      primitive.show = true;
    }

    // Render the rings as a transparent annular mesh, not a camera-facing sprite.
    // Reuse Saturn's exact IAU body orientation so the ring plane tilts with the globe.
    const ringPrimitive = this.saturnRingPrimitive;
    if (ringPrimitive && !ringPrimitive.isDestroyed()) {
      const saturn = frame.planets.find((target) => target.name === 'Saturn');
      const saturnState = this.states.get('Saturn');
      const physicalRadiusKm = saturn?.physicalRadiusKm ?? SATURN_MEAN_RADIUS_KM;
      const ringOuterRadiusKm = saturn?.ringOuterRadiusKm ?? SATURN_RING_OUTER_RADIUS_KM;
      if (
        !saturn?.positionEcef || !saturnState ||
        !Number.isFinite(saturn.radiusM) || saturn.radiusM <= 0 ||
        !Number.isFinite(physicalRadiusKm) || physicalRadiusKm <= 0 ||
        !Number.isFinite(ringOuterRadiusKm) || ringOuterRadiusKm <= physicalRadiusKm
      ) {
        ringPrimitive.show = false;
      } else {
        const outerRadiusM = saturn.radiusM * ringOuterRadiusKm / physicalRadiusKm;
        this.saturnRingScale.x = outerRadiusM;
        this.saturnRingScale.y = outerRadiusM;
        this.saturnRingScale.z = 1;
        Matrix4.fromTranslationQuaternionRotationScale(
          saturn.positionEcef,
          saturnState.orientation,
          this.saturnRingScale,
          this.saturnRingModelMatrix,
        );
        ringPrimitive.modelMatrix = this.saturnRingModelMatrix;
        ringPrimitive.show = true;
      }
    }
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      for (const state of this.states.values()) {
        if (state.primitive && !state.primitive.isDestroyed()) {
          this.viewer.scene.primitives.remove(state.primitive);
        }
        state.primitive = null;
      }
      if (this.saturnRingPrimitive && !this.saturnRingPrimitive.isDestroyed()) {
        this.viewer.scene.primitives.remove(this.saturnRingPrimitive);
      }
      this.saturnRingPrimitive = null;
    }
    this.states.clear();
  }
}
