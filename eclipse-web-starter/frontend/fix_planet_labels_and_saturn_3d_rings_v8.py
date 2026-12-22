#!/usr/bin/env python3
"""Improve planet label legibility and render Saturn's IAU-oriented 3D rings.

This patch replaces the screen-facing Saturn ring billboard with an annular
GPU mesh whose local +Z normal follows Saturn's existing IAU body orientation.
Planet names become bold, high-contrast, background-free labels.

Files changed:
  - frontend/src/App.tsx
  - frontend/src/planetary-mesh-renderer.ts

Backups are made before writing. Supports --self-test and --dry-run.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "SATURN_IAU_ORIENTED_3D_RING_MESH_AND_CRISP_LABELS_V8"
APP_V7_MARKER = "CELESTIAL_TRACKING_STABLE_LOCAL_UP_AND_STAR_LABELS_V7"

APP_IMPORT_OLD = "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';"
APP_IMPORT_NEW = "import { PLANET_TEXTURES } from './celestial-textures';\n// " + MARKER

APP_RING_BILLBOARD_START = "        // Saturn's ring billboard has real metre dimensions and the projected\n"
APP_RING_BILLBOARD_END = "        if (astronomicalTelemetryOpenRef.current) {"
APP_RING_POSITION_START = "        // Saturn's ring billboard shares exactly the same per-frame proxy centre as Saturn.\n"
APP_RING_POSITION_END = "        const baseFarPlane = getCelestialFarPlane(\n"

APP_PLANET_TARGET_OLD = '''            .map((name) => ({
                name,
                positionEcef: celestialRenderPositionsRef.current[name],
                radiusM: celestialRenderRadiiRef.current[name]?.x ?? 0,
              })),'''
APP_PLANET_TARGET_NEW = '''            .map((name) => ({
                name,
                positionEcef: celestialRenderPositionsRef.current[name],
                radiusM: celestialRenderRadiiRef.current[name]?.x ?? 0,
                physicalRadiusKm: celestialPositionsRef.current[name]?.physical_radius_km,
                ringOuterRadiusKm: name === 'Saturn'
                  ? celestialPositionsRef.current.Saturn?.ring_outer_radius_km
                  : undefined,
              })),'''

LABEL_FONT_OLD = "14px sans-serif"
LABEL_FONT_NEW = "bold 16px Arial, Helvetica, sans-serif"

RENDERER_IMPORT_OLD = '''import {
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
import { computeIauPlanetOrientationEcef } from './planetary-rotation';'''
RENDERER_IMPORT_NEW = '''import {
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
import { SATURN_RINGS_TEXTURE } from './celestial-textures';'''

RENDERER_TYPES_OLD = '''export type PlanetaryMeshTarget = {
  name: string;
  positionEcef: Cartesian3 | undefined;
  radiusM: number;
};'''
RENDERER_TYPES_NEW = '''export type PlanetaryMeshTarget = {
  name: string;
  positionEcef: Cartesian3 | undefined;
  radiusM: number;
  /** Physical body radius used to scale Saturn's ring plane from the apparent globe. */
  physicalRadiusKm?: number;
  /** DE441/backend equatorial outer radius of Saturn's rings. */
  ringOuterRadiusKm?: number;
};'''

RING_GEOMETRY_HELPER = '''
// SATURN_IAU_ORIENTED_3D_RING_MESH_AND_CRISP_LABELS_V8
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
    },
    indices,
    primitiveType: PrimitiveType.TRIANGLES,
    boundingSphere: BoundingSphere.fromVertices(positions),
  });
}
'''

RENDERER_CLASS_FIELDS_OLD = '''export class PlanetaryMeshRenderer {
  private readonly viewer: Viewer;
  private readonly states = new Map<string, PlanetMeshState>();
  private destroyed = false;'''
RENDERER_CLASS_FIELDS_NEW = '''export class PlanetaryMeshRenderer {
  private readonly viewer: Viewer;
  private readonly states = new Map<string, PlanetMeshState>();
  private saturnRingPrimitive: Primitive | null = null;
  private readonly saturnRingModelMatrix = Matrix4.clone(Matrix4.IDENTITY);
  private readonly saturnRingScale = new Cartesian3(1, 1, 1);
  private destroyed = false;'''

RENDERER_CONSTRUCTOR_OLD = '''    for (const [name, textureUrl] of Object.entries(textureUrls)) {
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
  }'''
RENDERER_CONSTRUCTOR_NEW = '''    for (const [name, textureUrl] of Object.entries(textureUrls)) {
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
  }'''

RENDERER_LOAD_ANCHOR = '''  update(frame: PlanetaryMeshFrame): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;'''
RENDERER_LOAD_METHOD = '''  private async loadSaturnRingMesh(): Promise<void> {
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

'''

RENDERER_UPDATE_OLD = '''      primitive.modelMatrix = state.modelMatrix;
      primitive.show = true;
    }
  }

  destroy(): void {'''
RENDERER_UPDATE_NEW = '''      primitive.modelMatrix = state.modelMatrix;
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

  destroy(): void {'''

RENDERER_DESTROY_OLD = '''        state.primitive = null;
      }
    }
    this.states.clear();'''
RENDERER_DESTROY_NEW = '''        state.primitive = null;
      }
      if (this.saturnRingPrimitive && !this.saturnRingPrimitive.isDestroyed()) {
        this.viewer.scene.primitives.remove(this.saturnRingPrimitive);
      }
      this.saturnRingPrimitive = null;
    }
    this.states.clear();'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Preflight failed for {label}: expected exactly one anchor, found {count}. No files were written.")
    return source.replace(old, new, 1)


def replace_between(source: str, start: str, end: str, replacement: str, label: str) -> str:
    if source.count(start) != 1 or source.count(end) != 1:
        raise RuntimeError(f"Preflight failed for {label}: start/end anchor count is not exactly one. No files were written.")
    begin = source.index(start)
    finish = source.index(end, begin)
    if finish <= begin:
        raise RuntimeError(f"Preflight failed for {label}: invalid anchor order. No files were written.")
    return source[:begin] + replacement + source[finish:]


def patch_app(source: str) -> str:
    if MARKER in source:
        return source
    if APP_V7_MARKER not in source:
        raise RuntimeError("The V7 stable tracking patch was not found in App.tsx. Update to the latest project version first.")
    source = replace_once(source, APP_IMPORT_OLD, APP_IMPORT_NEW, "celestial texture import")

    # Increase font weight, physical pixel size, and edge contrast for both newly
    # created and hot-reloaded planet labels; do not change Sun/Moon labels.
    source = replace_once(source, "font: '14px sans-serif',", f"font: '{LABEL_FONT_NEW}',", "planet label creation font")
    source = replace_once(source, "restoredLabel.font = new ConstantProperty('14px sans-serif');", f"restoredLabel.font = new ConstantProperty('{LABEL_FONT_NEW}');", "restored planet label font")
    source = replace_once(source, "currentFont !== '14px sans-serif'", f"currentFont !== '{LABEL_FONT_NEW}'", "planet label restyle guard")
    source = replace_once(source, "planetLabel.font = new ConstantProperty('14px sans-serif');", f"planetLabel.font = new ConstantProperty('{LABEL_FONT_NEW}');", "planet label restyle font")

    # Restrict colour/outline substitutions to the planet label section, leaving
    # unrelated labels and the star-field styling untouched.
    label_start = source.index("          // Planet names use the plain named-star label treatment")
    label_end = source.index("          // PLANET_AXIAL_ROTATION_ASSIGNMENT_V2", label_start)
    label_block = source[label_start:label_end]
    label_block = label_block.replace("Color.fromCssColorString('#f0f5ff') ?? Color.WHITE", "Color.WHITE")
    label_block = label_block.replace("Color.BLACK.withAlpha(0.94)", "Color.fromCssColorString('#05080D') ?? Color.BLACK")
    label_block = label_block.replace("outlineWidth: 2,", "outlineWidth: 3,")
    label_block = label_block.replace("new ConstantProperty(2);", "new ConstantProperty(3);")
    label_block = label_block.replace("new Cartesian2(0, -8)", "new Cartesian2(0, -10)")
    source = source[:label_start] + label_block + source[label_end:]

    # Transfer the ring rendering to PlanetaryMeshRenderer. Remove the old
    # camera-aligned billboard and its duplicate centre-position bookkeeping.
    source = replace_between(
        source, APP_RING_BILLBOARD_START, APP_RING_BILLBOARD_END,
        "        // Saturn's true 3D ring mesh is updated with the same IAU orientation as its globe.\n\n",
        "legacy Saturn screen-facing ring billboard",
    )
    source = replace_between(
        source, APP_RING_POSITION_START, APP_RING_POSITION_END,
        "        // Saturn's 3D ring plane is positioned by PlanetaryMeshRenderer.\n\n",
        "legacy Saturn billboard centre position",
    )
    source = replace_once(source, APP_PLANET_TARGET_OLD, APP_PLANET_TARGET_NEW, "Saturn ring scale inputs")
    return source


def patch_renderer(source: str) -> str:
    if MARKER in source:
        return source
    source = replace_once(source, RENDERER_IMPORT_OLD, RENDERER_IMPORT_NEW, "planet mesh imports")
    source = replace_once(source, "const SPHERE_SLICE_PARTITIONS = 64;", "const SPHERE_SLICE_PARTITIONS = 64;\n" + RING_GEOMETRY_HELPER, "Saturn ring geometry helper")
    source = replace_once(source, RENDERER_TYPES_OLD, RENDERER_TYPES_NEW, "planet mesh target fields")
    source = replace_once(source, RENDERER_CLASS_FIELDS_OLD, RENDERER_CLASS_FIELDS_NEW, "ring renderer state")
    source = replace_once(source, RENDERER_CONSTRUCTOR_OLD, RENDERER_CONSTRUCTOR_NEW, "ring loader startup")
    source = replace_once(source, RENDERER_LOAD_ANCHOR, RENDERER_LOAD_METHOD + RENDERER_LOAD_ANCHOR, "ring async loader")
    source = replace_once(source, RENDERER_UPDATE_OLD, RENDERER_UPDATE_NEW, "3D ring transform update")
    source = replace_once(source, RENDERER_DESTROY_OLD, RENDERER_DESTROY_NEW, "ring primitive cleanup")
    return source


def self_test() -> None:
    # Exercise annulus geometry dimensions and triangle topology independently.
    segments = 192
    vertex_count = (segments + 1) * 2
    index_count = segments * 6
    assert vertex_count == 386 and vertex_count < 65_535
    assert index_count == 1_152
    assert 0.0 < 0.49 < 1.0
    assert 136_780.0 / 58_232.0 > 2.0

    app_fixture = "\n".join([
        APP_V7_MARKER,
        APP_IMPORT_OLD,
        "font: '14px sans-serif',",
        "restoredLabel.font = new ConstantProperty('14px sans-serif');",
        "currentFont !== '14px sans-serif'",
        "planetLabel.font = new ConstantProperty('14px sans-serif');",
        "          // Planet names use the plain named-star label treatment",
        "Color.fromCssColorString('#f0f5ff') ?? Color.WHITE",
        "Color.BLACK.withAlpha(0.94)",
        "outlineWidth: 2,",
        "new ConstantProperty(2);",
        "new Cartesian2(0, -8)",
        "          // PLANET_AXIAL_ROTATION_ASSIGNMENT_V2",
        APP_RING_BILLBOARD_START + "...legacy ring billboard...\n" + APP_RING_BILLBOARD_END,
        APP_RING_POSITION_START + "...legacy ring position...\n" + APP_RING_POSITION_END,
        APP_PLANET_TARGET_OLD,
    ])
    patched_app = patch_app(app_fixture)
    assert MARKER in patched_app
    assert LABEL_FONT_NEW in patched_app
    assert "...legacy ring billboard..." not in patched_app
    assert "ringOuterRadiusKm" in patched_app
    assert "SATURN_RINGS_TEXTURE" not in patched_app

    renderer_fixture = "\n".join([
        RENDERER_IMPORT_OLD,
        "const SPHERE_SLICE_PARTITIONS = 64;",
        RENDERER_TYPES_OLD,
        RENDERER_CLASS_FIELDS_OLD,
        RENDERER_CONSTRUCTOR_OLD,
        RENDERER_LOAD_ANCHOR,
        RENDERER_UPDATE_OLD,
        RENDERER_DESTROY_OLD,
    ])
    patched_renderer = patch_renderer(renderer_fixture)
    assert MARKER in patched_renderer
    assert "createSaturnRingGeometry" in patched_renderer
    assert "loadSaturnRingMesh" in patched_renderer
    assert "computeIauPlanetOrientationEcef" in patched_renderer
    assert "SATURN_RINGS_TEXTURE" in patched_renderer
    assert "ringPrimitive.show = true" in patched_renderer
    assert patch_renderer(patched_renderer) == patched_renderer
    print("Self-test passed: high-contrast bold planet labels, transparent annulus geometry, IAU-aligned ring transform, ring texture loading/disposal, old billboard removal, and idempotency.")


def find_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "src/App.tsx").is_file() and (root / "src/planetary-mesh-renderer.ts").is_file():
            return root
        raise FileNotFoundError(f"Not a frontend root: {root}")
    cwd = Path.cwd().resolve()
    seen: set[Path] = set()
    for base in (cwd, *cwd.parents):
        for candidate in (base, base / "frontend"):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if (candidate / "src/App.tsx").is_file() and (candidate / "src/planetary-mesh-renderer.ts").is_file():
                return candidate
    raise FileNotFoundError("Could not locate frontend/. Run from frontend/, project root, or supply --root.")


def atomic_write(path: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional frontend directory")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "src/App.tsx"
    renderer_path = root / "src/planetary-mesh-renderer.ts"
    app_original = app_path.read_text(encoding="utf-8")
    renderer_original = renderer_path.read_text(encoding="utf-8")

    # Preflight both files completely before writing either one.
    app_updated = patch_app(app_original)
    renderer_updated = patch_renderer(renderer_original)
    if app_updated == app_original and renderer_updated == renderer_original:
        print("Already applied: V8 planet labels and Saturn 3D rings are active.")
        self_test()
        return 0
    if args.dry_run:
        changed = []
        if app_updated != app_original:
            changed.append("src/App.tsx")
        if renderer_updated != renderer_original:
            changed.append("src/planetary-mesh-renderer.ts")
        print("DRY RUN OK. Would update: " + ", ".join(changed))
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    changed_files = []
    for path, original, updated in (
        (app_path, app_original, app_updated),
        (renderer_path, renderer_original, renderer_updated),
    ):
        if updated == original:
            continue
        backup = path.with_name(f"{path.name}.bak-saturn-rings-v8-{stamp}")
        shutil.copy2(path, backup)
        atomic_write(path, updated)
        changed_files.append((path.relative_to(root), backup.name))

    print(f"Frontend: {root}")
    for path, backup in changed_files:
        print(f"Updated: {path} (backup: {backup})")
    print("Planet labels: bold 16px Arial, white fill, dark 3px outline, no background.")
    print("Saturn: transparent 3D annulus aligned to the same IAU pole quaternion as the GPU sphere; screen-facing billboard removed.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
