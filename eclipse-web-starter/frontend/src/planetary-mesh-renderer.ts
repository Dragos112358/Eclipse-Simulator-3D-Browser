// PLANETARY_GPU_SPHERE_RENDERER_V8
// Textured, genuinely 3D planetary spheres. Each planet is a GPU Primitive built
// from EllipsoidGeometry + MaterialAppearance(Image). Its world modelMatrix carries
// the DE441 visual-proxy position, apparent radius, and IAU body-fixed orientation.
// Rotation is evaluated only from Cesium JulianDate: pause freezes, x300 runs 300x,
// reverse runs backwards. The animation has no wall-clock dependency.

import {
  Cartesian2,
  Cartesian3,
  EllipsoidGeometry,
  GeometryInstance,
  JulianDate,
  Material,
  MaterialAppearance,
  Matrix4,
  Primitive,
  Quaternion,
  ShadowMode,
  type Viewer,
} from 'cesium';
import { computeIauPlanetOrientationEcef } from './planetary-rotation';

export type PlanetaryMeshTarget = {
  name: string;
  positionEcef: Cartesian3 | undefined;
  radiusM: number;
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

export class PlanetaryMeshRenderer {
  private readonly viewer: Viewer;
  private readonly states = new Map<string, PlanetMeshState>();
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
    }
    this.states.clear();
  }
}
