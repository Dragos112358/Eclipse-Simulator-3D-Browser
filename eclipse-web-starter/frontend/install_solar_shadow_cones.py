#!/usr/bin/env python3
"""Install physical solar-eclipse umbra/antumbra/penumbra cones in the web frontend.

Copy this file into eclipse-web-starter/frontend/ and run:
    python install_solar_shadow_cones.py

The installer modifies only:
    src/App.tsx
    src/simulator-menus.css
and creates:
    src/solar-eclipse-cones.ts
Timestamped backups are made before any file is written. All source anchors are
validated before the first project file is changed.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

APP_MARKER = "SOLAR_ECLIPSE_SHADOW_CONES_V1"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one matching source block, found {count}. "
            "No project files were modified. The repository may have changed; "
            "inspect App.tsx before adapting this installer."
        )
    return source.replace(old, new, 1)


def locate_frontend() -> Path:
    here = Path(__file__).resolve().parent
    candidates = [
        here,
        Path.cwd(),
        here.parent / "frontend",
        Path.cwd() / "frontend",
    ]
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "src/App.tsx").is_file() and (candidate / "src/simulator-menus.css").is_file():
            return candidate
    raise FileNotFoundError(
        "Nu gasesc src/App.tsx si src/simulator-menus.css. Pune installerul in "
        "eclipse-web-starter/frontend/ si ruleaza python install_solar_shadow_cones.py."
    )


SOLAR_CONE_TS = "import {\n  BoundingSphere,\n  Cartesian3,\n  Color,\n  ColorGeometryInstanceAttribute,\n  ComponentDatatype,\n  Geometry,\n  GeometryAttribute,\n  GeometryInstance,\n  PerInstanceColorAppearance,\n  Primitive,\n  PrimitiveType,\n  type Viewer,\n} from 'cesium';\n\n/**\n * Procedural solar-eclipse shadow volumes, ported from OrbitalManager.cpp:\n *   - GenerateDynamicCone()\n *   - DrawEclipseShadowCones()\n *   - DrawAntumbraCone3D()\n *   - DrawPenumbraCone3D()\n *\n * Inputs are the physical, global ECEF positions produced by the frontend's\n * DE440 interpolation. They are NOT the camera-relative celestial billboards.\n * All geometry is generated in ECEF metres and is rebuilt in scene.preUpdate,\n * after the app has interpolated the current simulation-time positions.\n *\n * Differences from the legacy Unreal implementation:\n *   - Earth clipping uses the WGS84 oblate ellipsoid instead of a sphere.\n *   - The Unreal 10.5 km inward clipping margin is retained to avoid z-fighting\n *     between the translucent cone surface and the globe.\n *   - Sun/Moon radii come from the backend DE440 body records.\n */\n\ntype ConeMeshData = {\n  positions: Float64Array;\n  normals: Float32Array;\n  indices: Uint16Array;\n};\n\ntype ConeDefinition = {\n  start: Cartesian3;\n  end: Cartesian3;\n  startRadiusM: number;\n  endRadiusM: number;\n  segments: number;\n  clipToEarth: boolean;\n  color: Color;\n};\n\nconst WGS84_A_M = 6_378_137.0;\nconst WGS84_B_M = 6_356_752.314245;\nconst UNREAL_EARTH_CLIP_INSET_M = 10_500.0;\nconst ANTUMBRA_EXTRA_BEYOND_EARTH_M = 5_000_000.0;\nconst PENUMBRA_FAR_LENGTH_M = 400_000_000.0;\nconst POSITION_REBUILD_EPSILON_M = 0.25;\n\nconst UMBRA_COLOR = new Color(0.018, 0.025, 0.050, 0.54);\nconst ANTUMBRA_COLOR = new Color(0.035, 0.045, 0.080, 0.40);\nconst PENUMBRA_COLOR = new Color(0.20, 0.16, 0.105, 0.17);\n\nfunction finiteCartesian(value: Cartesian3 | undefined): value is Cartesian3 {\n  return Boolean(value) && Number.isFinite(value!.x) && Number.isFinite(value!.y) && Number.isFinite(value!.z);\n}\n\nfunction addConeGeometry(\n  definition: ConeDefinition,\n): ConeMeshData | null {\n  const axis = Cartesian3.subtract(definition.end, definition.start, new Cartesian3());\n  const length = Cartesian3.magnitude(axis);\n  if (!Number.isFinite(length) || length < 1 || definition.segments < 8) return null;\n  Cartesian3.normalize(axis, axis);\n\n  // Same stable basis construction as OrbitalManager::GenerateDynamicCone.\n  let up = Cartesian3.UNIT_Z;\n  if (Math.abs(Cartesian3.dot(axis, up)) > 0.999) up = Cartesian3.UNIT_X;\n  const right = Cartesian3.normalize(Cartesian3.cross(axis, up, new Cartesian3()), new Cartesian3());\n  up = Cartesian3.normalize(Cartesian3.cross(right, axis, new Cartesian3()), new Cartesian3());\n\n  const positions: number[] = [];\n  const normals: number[] = [];\n  const indices: number[] = [];\n  const segments = definition.segments;\n  const step = (Math.PI * 2) / segments;\n\n  for (let i = 0; i <= segments; i += 1) {\n    const angle = i * step;\n    const radial = new Cartesian3(\n      right.x * Math.cos(angle) + up.x * Math.sin(angle),\n      right.y * Math.cos(angle) + up.y * Math.sin(angle),\n      right.z * Math.cos(angle) + up.z * Math.sin(angle),\n    );\n\n    const rayStart = new Cartesian3(\n      definition.start.x + radial.x * definition.startRadiusM,\n      definition.start.y + radial.y * definition.startRadiusM,\n      definition.start.z + radial.z * definition.startRadiusM,\n    );\n    const theoreticalEnd = new Cartesian3(\n      definition.end.x + radial.x * definition.endRadiusM,\n      definition.end.y + radial.y * definition.endRadiusM,\n      definition.end.z + radial.z * definition.endRadiusM,\n    );\n    const ray = Cartesian3.subtract(theoreticalEnd, rayStart, new Cartesian3());\n    const theoreticalDistance = Cartesian3.magnitude(ray);\n    if (!Number.isFinite(theoreticalDistance) || theoreticalDistance < 1e-6) return null;\n    Cartesian3.divideByScalar(ray, theoreticalDistance, ray);\n\n    let finalDistance = theoreticalDistance;\n    if (definition.clipToEarth) {\n      const earthHit = rayEllipsoidIntersectionDistance(rayStart, ray, UNREAL_EARTH_CLIP_INSET_M);\n      if (earthHit !== null && earthHit > 0 && earthHit < theoreticalDistance) {\n        finalDistance = earthHit;\n      }\n    }\n\n    const actualEnd = new Cartesian3(\n      rayStart.x + ray.x * finalDistance,\n      rayStart.y + ray.y * finalDistance,\n      rayStart.z + ray.z * finalDistance,\n    );\n\n    // Match the source mesh's radial normals and paired start/end vertices.\n    positions.push(rayStart.x, rayStart.y, rayStart.z);\n    normals.push(radial.x, radial.y, radial.z);\n    positions.push(actualEnd.x, actualEnd.y, actualEnd.z);\n    normals.push(radial.x, radial.y, radial.z);\n  }\n\n  const centerStartIndex = (segments + 1) * 2;\n  positions.push(definition.start.x, definition.start.y, definition.start.z);\n  normals.push(-axis.x, -axis.y, -axis.z);\n\n  // Same triangle topology as GenerateDynamicCone(): two side triangles and\n  // one start-cap triangle per segment. There is deliberately no far-end cap.\n  for (let i = 0; i < segments; i += 1) {\n    const base = i * 2;\n    indices.push(\n      base, base + 2, base + 1,\n      base + 1, base + 2, base + 3,\n      centerStartIndex, base + 2, base,\n    );\n  }\n\n  return {\n    positions: new Float64Array(positions),\n    normals: new Float32Array(normals),\n    indices: new Uint16Array(indices),\n  };\n}\n\n/** Return the first positive ray distance to the inset WGS84 ellipsoid. */\nfunction rayEllipsoidIntersectionDistance(\n  origin: Cartesian3,\n  direction: Cartesian3,\n  insetM = 0,\n): number | null {\n  const a = WGS84_A_M - insetM;\n  const b = WGS84_B_M - insetM;\n  if (a <= 0 || b <= 0) return null;\n\n  // Scale x/y by the equatorial radius and z by the polar radius. Solving\n  // |O + tD|^2 = 1 in scaled space yields t in metres because D is unit ECEF.\n  const ox = origin.x / a;\n  const oy = origin.y / a;\n  const oz = origin.z / b;\n  const dx = direction.x / a;\n  const dy = direction.y / a;\n  const dz = direction.z / b;\n\n  const qa = dx * dx + dy * dy + dz * dz;\n  const qb = 2 * (ox * dx + oy * dy + oz * dz);\n  const qc = ox * ox + oy * oy + oz * oz - 1;\n  const discriminant = qb * qb - 4 * qa * qc;\n  if (!(qa > 0) || discriminant < 0) return null;\n\n  const root = Math.sqrt(Math.max(0, discriminant));\n  const t0 = (-qb - root) / (2 * qa);\n  const t1 = (-qb + root) / (2 * qa);\n  if (t0 > 0) return t0;\n  if (t1 > 0) return t1;\n  return null;\n}\n\nexport class SolarEclipseShadowCones {\n  private readonly viewer: Viewer;\n  private primitives: Primitive[] = [];\n  private showUmbra = false;\n  private showPenumbra = false;\n  private lastSun: Cartesian3 | null = null;\n  private lastMoon: Cartesian3 | null = null;\n  private lastSunRadiusKm = 0;\n  private lastMoonRadiusKm = 0;\n\n  constructor(viewer: Viewer) {\n    this.viewer = viewer;\n  }\n\n  setVisibility(showUmbra: boolean, showPenumbra: boolean): void {\n    const changed = this.showUmbra !== showUmbra || this.showPenumbra !== showPenumbra;\n    this.showUmbra = showUmbra;\n    this.showPenumbra = showPenumbra;\n    if (changed) {\n      this.lastSun = null;\n      this.lastMoon = null;\n    }\n    if (!showUmbra && !showPenumbra) this.removePrimitives();\n  }\n\n  update(\n    sunEcef: Cartesian3 | undefined,\n    moonEcef: Cartesian3 | undefined,\n    sunRadiusKm: number,\n    moonRadiusKm: number,\n  ): void {\n    if (this.viewer.isDestroyed()) return;\n    if (!this.showUmbra && !this.showPenumbra) return;\n    if (!finiteCartesian(sunEcef) || !finiteCartesian(moonEcef)) {\n      this.removePrimitives();\n      this.lastSun = null;\n      this.lastMoon = null;\n      return;\n    }\n\n    const safeSunRadius = Number.isFinite(sunRadiusKm) && sunRadiusKm > 0 ? sunRadiusKm : 695_700;\n    const safeMoonRadius = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;\n    const unchanged = this.lastSun && this.lastMoon &&\n      Cartesian3.distance(this.lastSun, sunEcef) < POSITION_REBUILD_EPSILON_M &&\n      Cartesian3.distance(this.lastMoon, moonEcef) < POSITION_REBUILD_EPSILON_M &&\n      this.lastSunRadiusKm === safeSunRadius && this.lastMoonRadiusKm === safeMoonRadius;\n    if (unchanged) return;\n\n    this.removePrimitives();\n    this.lastSun = Cartesian3.clone(sunEcef, new Cartesian3());\n    this.lastMoon = Cartesian3.clone(moonEcef, new Cartesian3());\n    this.lastSunRadiusKm = safeSunRadius;\n    this.lastMoonRadiusKm = safeMoonRadius;\n\n    const sunToMoon = Cartesian3.subtract(moonEcef, sunEcef, new Cartesian3());\n    const sunMoonDistance = Cartesian3.magnitude(sunToMoon);\n    if (!Number.isFinite(sunMoonDistance) || sunMoonDistance < 1) return;\n    const direction = Cartesian3.normalize(sunToMoon, sunToMoon);\n    const sunRadiusM = safeSunRadius * 1000;\n    const moonRadiusM = safeMoonRadius * 1000;\n    if (sunRadiusM <= moonRadiusM) return;\n\n    const earthAxisHit = rayEllipsoidIntersectionDistance(moonEcef, direction, 0);\n    const distanceToEarthCentrePlane = -(\n      moonEcef.x * direction.x + moonEcef.y * direction.y + moonEcef.z * direction.z\n    );\n\n    // UMBRA: convergent cone, terminating at its physical apex. The side rays\n    // are individually clipped against the WGS84 ellipsoid just like the\n    // legacy GenerateDynamicCone() clipped each generated edge ray.\n    const umbraLengthM = (moonRadiusM * sunMoonDistance) / (sunRadiusM - moonRadiusM);\n    const umbraTip = new Cartesian3(\n      moonEcef.x + direction.x * umbraLengthM,\n      moonEcef.y + direction.y * umbraLengthM,\n      moonEcef.z + direction.z * umbraLengthM,\n    );\n\n    if (this.showUmbra) {\n      this.addCone({\n        start: moonEcef,\n        end: umbraTip,\n        startRadiusM: moonRadiusM,\n        endRadiusM: 0,\n        segments: 64,\n        clipToEarth: true,\n        color: UMBRA_COLOR,\n      });\n\n      // ANTUMBRA: only exists beyond the umbral apex when that apex lies\n      // between the Moon and the Earth surface. This is essential for annular\n      // and hybrid eclipses and mirrors DrawAntumbraCone3D().\n      if (earthAxisHit !== null && umbraLengthM < earthAxisHit) {\n        const antumbraEndFromMoon = distanceToEarthCentrePlane + ANTUMBRA_EXTRA_BEYOND_EARTH_M;\n        const antumbraLengthM = antumbraEndFromMoon - umbraLengthM;\n        if (antumbraLengthM > 1) {\n          const antumbraEnd = new Cartesian3(\n            moonEcef.x + direction.x * antumbraEndFromMoon,\n            moonEcef.y + direction.y * antumbraEndFromMoon,\n            moonEcef.z + direction.z * antumbraEndFromMoon,\n          );\n          const antumbraEndRadiusM = antumbraLengthM * (moonRadiusM / umbraLengthM);\n          this.addCone({\n            start: umbraTip,\n            end: antumbraEnd,\n            startRadiusM: 0,\n            endRadiusM: antumbraEndRadiusM,\n            segments: 64,\n            clipToEarth: true,\n            color: ANTUMBRA_COLOR,\n          });\n        }\n      }\n    }\n\n    // PENUMBRA: divergent cone with its virtual apex between Sun and Moon.\n    // Preserve the Unreal endpoint rule: stop around the Earth when its axis\n    // points toward Earth, otherwise draw 400,000 km into space.\n    if (this.showPenumbra) {\n      const penumbraVirtualLengthM =\n        (moonRadiusM * sunMoonDistance) / (sunRadiusM + moonRadiusM);\n      const centralAxisHitsEarth = earthAxisHit !== null;\n      let penumbraLengthM: number;\n      if (distanceToEarthCentrePlane > 0) {\n        penumbraLengthM = distanceToEarthCentrePlane +\n          (centralAxisHitsEarth ? WGS84_A_M * 0.5 : WGS84_A_M);\n      } else {\n        penumbraLengthM = PENUMBRA_FAR_LENGTH_M;\n      }\n      penumbraLengthM = Math.max(1, penumbraLengthM);\n      const penumbraEndRadiusM = moonRadiusM *\n        ((penumbraVirtualLengthM + penumbraLengthM) / penumbraVirtualLengthM);\n      const penumbraEnd = new Cartesian3(\n        moonEcef.x + direction.x * penumbraLengthM,\n        moonEcef.y + direction.y * penumbraLengthM,\n        moonEcef.z + direction.z * penumbraLengthM,\n      );\n      this.addCone({\n        start: moonEcef,\n        end: penumbraEnd,\n        startRadiusM: moonRadiusM,\n        endRadiusM: penumbraEndRadiusM,\n        segments: 36,\n        clipToEarth: false,\n        color: PENUMBRA_COLOR,\n      });\n    }\n  }\n\n  clear(): void {\n    this.removePrimitives();\n    this.lastSun = null;\n    this.lastMoon = null;\n  }\n\n  destroy(): void {\n    this.clear();\n  }\n\n  private addCone(definition: ConeDefinition): void {\n    const mesh = addConeGeometry(definition);\n    if (!mesh || this.viewer.isDestroyed()) return;\n\n    // Cesium 1.140's GeometryAttributes TypeScript declaration requires the\n    // full attribute shape, even though PerInstanceColorAppearance only reads\n    // position + normal. Keep every attribute at the same vertex count.\n    const vertexCount = mesh.positions.length / 3;\n    const stValues = new Float32Array(vertexCount * 2);\n    const tangentValues = new Float32Array(vertexCount * 3);\n    const bitangentValues = new Float32Array(vertexCount * 3);\n    const colorValues = new Float32Array(vertexCount * 4);\n    for (let i = 0; i < vertexCount; i += 1) {\n      tangentValues[i * 3] = 1;\n      bitangentValues[i * 3 + 1] = 1;\n      colorValues[i * 4] = 1;\n      colorValues[i * 4 + 1] = 1;\n      colorValues[i * 4 + 2] = 1;\n      colorValues[i * 4 + 3] = 1;\n    }\n\n    const geometry = new Geometry({\n      attributes: {\n        position: new GeometryAttribute({\n          componentDatatype: ComponentDatatype.DOUBLE,\n          componentsPerAttribute: 3,\n          values: mesh.positions,\n        }),\n        normal: new GeometryAttribute({\n          componentDatatype: ComponentDatatype.FLOAT,\n          componentsPerAttribute: 3,\n          values: mesh.normals,\n        }),\n        st: new GeometryAttribute({\n          componentDatatype: ComponentDatatype.FLOAT,\n          componentsPerAttribute: 2,\n          values: stValues,\n        }),\n        bitangent: new GeometryAttribute({\n          componentDatatype: ComponentDatatype.FLOAT,\n          componentsPerAttribute: 3,\n          values: bitangentValues,\n        }),\n        tangent: new GeometryAttribute({\n          componentDatatype: ComponentDatatype.FLOAT,\n          componentsPerAttribute: 3,\n          values: tangentValues,\n        }),\n        color: new GeometryAttribute({\n          componentDatatype: ComponentDatatype.FLOAT,\n          componentsPerAttribute: 4,\n          values: colorValues,\n        }),\n      },\n      indices: mesh.indices,\n      primitiveType: PrimitiveType.TRIANGLES,\n      boundingSphere: BoundingSphere.fromVertices(mesh.positions),\n    });\n\n    const instance = new GeometryInstance({\n      geometry,\n      attributes: {\n        color: ColorGeometryInstanceAttribute.fromColor(definition.color),\n      },\n    });\n\n    const primitive = new Primitive({\n      geometryInstances: instance,\n      appearance: new PerInstanceColorAppearance({\n        flat: true,\n        translucent: true,\n        closed: false,\n        renderState: {\n          depthTest: { enabled: true },\n          depthMask: false,\n        },\n      }),\n      asynchronous: false,\n      allowPicking: false,\n      cull: false,\n      releaseGeometryInstances: true,\n    });\n\n    // This is invoked from scene.preUpdate, before Cesium updates its primitive\n    // collection for the frame. The newly generated mesh is therefore ready for\n    // the same frame rather than being added from preRender (too late to draw).\n    this.viewer.scene.primitives.add(primitive);\n    this.primitives.push(primitive);\n  }\n\n  private removePrimitives(): void {\n    if (this.viewer.isDestroyed()) {\n      this.primitives = [];\n      return;\n    }\n    for (const primitive of this.primitives) {\n      if (!primitive.isDestroyed()) this.viewer.scene.primitives.remove(primitive);\n    }\n    this.primitives = [];\n  }\n}\n"


PANEL_JSX = r'''      {overlaysPanelOpen && (
        <aside className="astronomical-telemetry-panel solar-shadow-panel" role="dialog" aria-label="Overlays and telemetry">
          <header className="astronomical-telemetry-header">
            <div>
              <span className="astronomical-telemetry-kicker">GLOBAL ECLIPSE GEOMETRY · JPL DE440</span>
              <h2>OVERLAYS &amp; VISUALS</h2>
            </div>
            <button type="button" className="astronomical-telemetry-close" onClick={() => setOverlaysPanelOpen(false)} aria-label="Close overlays">×</button>
          </header>
          <div className="astronomical-telemetry-rule" />
          <div className="solar-shadow-section-title">SOLAR ECLIPSE SHADOW VOLUMES</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Full Umbra Cone (3D)</strong>
              <small>Umbra; antumbra appears automatically for annular/hybrid cases</small>
            </span>
            <input
              type="checkbox"
              checked={showUmbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showUmbraConeRef.current = enabled;
                setShowUmbraCone(enabled);
                solarEclipseShadowRef.current?.setVisibility(enabled, showPenumbraConeRef.current);
              }}
            />
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Full Penumbra Cone (3D)</strong>
              <small>Outer divergent cone from the physical Sun–Moon geometry</small>
            </span>
            <input
              type="checkbox"
              checked={showPenumbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showPenumbraConeRef.current = enabled;
                setShowPenumbraCone(enabled);
                solarEclipseShadowRef.current?.setVisibility(showUmbraConeRef.current, enabled);
              }}
            />
          </label>
          <div className="solar-shadow-note">
            Physical ECEF positions · DE440 radii · WGS84 ray/ellipsoid clipping.
            The volumes follow the simulation clock and are independent of the camera-relative Sun/Moon models.
          </div>
        </aside>
      )}

'''

CSS_APPEND = r'''

/* SOLAR_ECLIPSE_SHADOW_CONES_V1 */
.solar-shadow-panel {
  top: 50%;
  left: 50%;
  right: auto;
  bottom: auto;
  width: min(430px, calc(100vw - 28px));
  max-height: min(70dvh, 620px);
  transform: translate(-50%, -50%);
  overflow: auto;
  z-index: 12000;
}
.solar-shadow-section-title {
  padding: 11px 2px 8px;
  color: #a9bacb;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: .12em;
}
.solar-shadow-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 14px 3px;
  border-bottom: 1px solid rgba(255,255,255,.12);
  color: #e8edf5;
  cursor: pointer;
}
.solar-shadow-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.solar-shadow-copy strong {
  font-size: 13px;
  font-weight: 650;
}
.solar-shadow-copy small {
  color: rgba(224,235,247,.62);
  font-size: 10px;
  line-height: 1.4;
}
.solar-shadow-toggle input {
  flex: 0 0 auto;
  width: 17px;
  height: 17px;
  accent-color: #34df77;
  cursor: pointer;
}
.solar-shadow-note {
  margin-top: 12px;
  padding: 10px 11px;
  border-left: 2px solid rgba(64,196,226,.8);
  background: rgba(8,18,34,.34);
  color: rgba(224,235,247,.68);
  font-size: 10px;
  line-height: 1.55;
}
@media (max-width: 640px) {
  .solar-shadow-panel {
    top: auto;
    right: 10px;
    bottom: 12px;
    left: 10px;
    width: auto;
    max-height: 68dvh;
    transform: none;
  }
}
'''


def main() -> int:
    frontend = locate_frontend()
    app_path = frontend / "src/App.tsx"
    css_path = frontend / "src/simulator-menus.css"
    module_path = frontend / "src/solar-eclipse-cones.ts"

    app = app_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")

    if APP_MARKER in app:
        print("Solar shadow cone integration already exists in App.tsx.")
        if not module_path.is_file():
            raise RuntimeError(
                "App.tsx has the install marker, but src/solar-eclipse-cones.ts is missing. "
                "Restore a backup or reinstall into a clean checkout."
            )
        current_module = module_path.read_text(encoding="utf-8")
        if current_module == SOLAR_CONE_TS:
            print("The Cesium geometry module is already up to date; no changes needed.")
            return 0
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = module_path.with_name(module_path.name + f".backup-solar-shadow-fix-{timestamp}")
        shutil.copy2(module_path, backup)
        module_path.write_text(SOLAR_CONE_TS, encoding="utf-8")
        print(f"Backup: {backup.name}")
        print("Updated: src/solar-eclipse-cones.ts (Cesium 1.140 GeometryAttributes compatibility)")
        print("Now run: npm run build")
        return 0

    # Build every updated file in memory first. If any anchor is missing, nothing
    # on disk is touched.
    updated_app = app
    updated_app = replace_once(
        updated_app,
        "import { calculateCelestialPositions, calculateLocal, calculatePath, type CelestialBodyPosition, type EclipseResult } from './api';",
        "import { calculateCelestialPositions, calculateLocal, calculatePath, type CelestialBodyPosition, type EclipseResult } from './api';\nimport { SolarEclipseShadowCones } from './solar-eclipse-cones';",
        "Import solar eclipse cone module",
    )

    updated_app = replace_once(
        updated_app,
        "  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});",
        "  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});\n"
        "  // SOLAR_ECLIPSE_SHADOW_CONES_V1\n"
        "  const solarEclipseShadowRef = useRef<SolarEclipseShadowCones | null>(null);\n"
        "  const showUmbraConeRef = useRef(false);\n"
        "  const showPenumbraConeRef = useRef(false);",
        "Add solar cone refs",
    )

    updated_app = replace_once(
        updated_app,
        "  const [astronomicalTelemetryStatus, setAstronomicalTelemetryStatus] = useState('CLICK A PLANET, THE SUN OR THE MOON');",
        "  const [astronomicalTelemetryStatus, setAstronomicalTelemetryStatus] = useState('CLICK A PLANET, THE SUN OR THE MOON');\n"
        "  const [overlaysPanelOpen, setOverlaysPanelOpen] = useState(false);\n"
        "  const [showUmbraCone, setShowUmbraCone] = useState(false);\n"
        "  const [showPenumbraCone, setShowPenumbraCone] = useState(false);",
        "Add Overlays panel state",
    )

    menu_anchor = """    setActiveMainMenuEntry(entry.id);
    setMainMenuOpen(false);
    // LOCATION_PLACEMENT_MENU_FIX_V1"""
    menu_replacement = """    setActiveMainMenuEntry(entry.id);
    setMainMenuOpen(false);
    if (entry.id === 'overlays') {
      setOverlaysPanelOpen(true);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setEclipsePathOpen(false);
      setSettingsOpen(false);
      setBookmarksOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      return;
    }
    setOverlaysPanelOpen(false);
    // LOCATION_PLACEMENT_MENU_FIX_V1"""
    updated_app = replace_once(updated_app, menu_anchor, menu_replacement, "Route Overlays menu entry")

    updated_app = replace_once(
        updated_app,
        "      viewerRef.current = viewer;",
        "      viewerRef.current = viewer;\n"
        "      // SOLAR_ECLIPSE_SHADOW_CONES_V1 · physical ECEF cone renderer.\n"
        "      solarEclipseShadowRef.current = new SolarEclipseShadowCones(viewer);\n"
        "      solarEclipseShadowRef.current.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current);",
        "Create cone renderer with Cesium Viewer",
    )

    updated_app = replace_once(
        updated_app,
        "          celestialFrameTargetsEcefRef.current = celestialTargetsEcef;",
        "          celestialFrameTargetsEcefRef.current = celestialTargetsEcef;\n"
        "          // Run after DE440 interpolation but before Cesium updates its primitive collection.\n"
        "          // Never use celestialRenderPositionsRef: those are camera-relative visual proxies.\n"
        "          solarEclipseShadowRef.current?.update(\n"
        "            celestialTargetsEcef.Sun,\n"
        "            celestialTargetsEcef.Moon,\n"
        "            celestialPositionsRef.current.Sun?.physical_radius_km ?? 695_700,\n"
        "            celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,\n"
        "          );",
        "Update cone geometry from global DE440 ECEF positions",
    )

    updated_app = replace_once(
        updated_app,
        "        const farPlane = getCelestialFarPlane(\n          cameraModeRef.current,\n          overheadCameraHeightRef.current,\n        );",
        "        const baseFarPlane = getCelestialFarPlane(\n          cameraModeRef.current,\n          overheadCameraHeightRef.current,\n        );\n"
        "        // The physical cones extend over the Earth-Moon distance. Expand\n"
        "        // the far clip only while they are enabled; restore the normal\n"
        "        // camera-specific far plane as soon as both overlays are disabled.\n"
        "        const farPlane = (showUmbraConeRef.current || showPenumbraConeRef.current)\n"
        "          ? Math.max(baseFarPlane, 450_000_000)\n"
        "          : baseFarPlane;",
        "Extend the camera far plane for the physical Earth-Moon shadow volumes",
    )

    updated_app = replace_once(
        updated_app,
        "      if (viewer && !viewer.isDestroyed()) viewer.destroy();",
        "      solarEclipseShadowRef.current?.destroy();\n"
        "      solarEclipseShadowRef.current = null;\n"
        "      if (viewer && !viewer.isDestroyed()) viewer.destroy();",
        "Destroy cone primitives before destroying Viewer",
    )

    updated_app = replace_once(
        updated_app,
        "      {opticsOpen && (",
        PANEL_JSX + "      {opticsOpen && (",
        "Insert Overlays panel JSX",
    )

    # Mark the integration after successful patching so rerunning is safe.
    updated_app = updated_app.replace(
        "export default function App() {",
        "// SOLAR_ECLIPSE_SHADOW_CONES_V1\nexport default function App() {",
        1,
    )

    updated_css = css
    if "SOLAR_ECLIPSE_SHADOW_CONES_V1" not in updated_css:
        updated_css += CSS_APPEND

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for path in (app_path, css_path):
        backup = path.with_name(path.name + f".backup-solar-shadow-{timestamp}")
        shutil.copy2(path, backup)
        print(f"Backup: {backup.name}")
    if module_path.exists():
        backup = module_path.with_name(module_path.name + f".backup-solar-shadow-{timestamp}")
        shutil.copy2(module_path, backup)
        print(f"Backup: {backup.name}")

    # Write only after all anchors and generated content have been validated.
    module_path.write_text(SOLAR_CONE_TS, encoding="utf-8")
    app_path.write_text(updated_app, encoding="utf-8")
    css_path.write_text(updated_css, encoding="utf-8")

    print("\nInstalare finalizata.")
    print("Creat:  src/solar-eclipse-cones.ts")
    print("Editat: src/App.tsx")
    print("Editat: src/simulator-menus.css")
    print("\nIntra in MENU > Overlays & Telemetry si activeaza:")
    print("  - Full Umbra Cone (3D)  [include antumbra pentru eclipse inelare/hibrid]")
    print("  - Full Penumbra Cone (3D)")
    print("\nVerificare TypeScript/Vite: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        raise SystemExit(1)
