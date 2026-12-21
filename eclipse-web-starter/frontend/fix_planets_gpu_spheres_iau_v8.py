#!/usr/bin/env python3
"""Replace the rotating 2D planet billboards with textured GPU sphere meshes.

Targets the known-good V6.2 local state (textured planets visible, Sun/Moon intact).
Creates one Cesium EllipsoidGeometry + Image MaterialAppearance Primitive per planet.
The primitive modelMatrix is updated from IAU orientation using Cesium's simulation
JulianDate, so pause freezes rotation and clock.multiplier naturally scales it.
No canvas reprojection, per-frame pixel processing, data URLs, or wall-clock spin.

Run from frontend/:
  python3 fix_planets_gpu_spheres_iau_v8.py --self-test
  python3 fix_planets_gpu_spheres_iau_v8.py --dry-run
  python3 fix_planets_gpu_spheres_iau_v8.py
  npm run build

Creates timestamped backups before writing any existing file. All patches are
preflighted and staged before the first project file is changed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

APP_MARKER = "PLANETARY_GPU_SPHERES_APP_V8"
RENDERER_MARKER = "PLANET_BILLBOARD_LAYER_REMOVED_FOR_GPU_SPHERES_V8"
MODULE_MARKER = "PLANETARY_GPU_SPHERE_RENDERER_V8"
IAU_MARKER = "IAU_WGCCRE_2015_PLANET_ORIENTATION_V1"

APP_RENDERER_PLANETS_PATTERN = re.compile(
    r"(?ms)^\s*// PLANET_BILLBOARD_FRAME_TARGETS_V5\n"
    r"\s*planetBodies: Object\.entries\(targets\)\n"
    r".*?\n\s*visualDistanceM: visualDistance,"
)

PLANETARY_MESH_RENDERER_TS = r'''// PLANETARY_GPU_SPHERE_RENDERER_V8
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
    try {
      // Cesium loads the source image into a GPU texture once. The image is not
      // drawn into a canvas and is never re-encoded during animation.
      const material = await Material.fromTypeAsync('Image', {
        image: textureUrl,
        repeat: new Cartesian2(1, 1),
      });
      if (this.destroyed || this.viewer.isDestroyed()) return;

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
      this.viewer.scene.requestRender();
      console.info(`[Planet GPU sphere] ${name}: Image material + EllipsoidGeometry created from ${textureUrl}.`);
    } catch (error) {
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
'''


def find_root(explicit: str | None = None) -> Path:
    required = (
        Path("frontend/src/App.tsx"),
        Path("frontend/src/celestial-disc-renderer.ts"),
        Path("frontend/src/celestial-textures.ts"),
        Path("frontend/src/planetary-rotation.ts"),
    )
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if all((root / p).is_file() for p in required):
            return root
        raise FileNotFoundError(f"Not an expected V6.2 project root: {root}")

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if all((candidate / p).is_file() for p in required):
            return candidate
    raise FileNotFoundError(
        "Could not locate the expected eclipse-web-starter project. Run from frontend/, "
        "project root, or repository root."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, found {count}. "
            "No files were changed."
        )
    return source.replace(old, new, 1)


def remove_renderer_planet_layer(source: str) -> str:
    if RENDERER_MARKER in source:
        return source
    if "PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5" not in source:
        raise RuntimeError("Renderer is not the expected V5/V6 planet-billboard version. No files were changed.")
    if "PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1" not in source and "PLANET_BILLBOARD_CESIUM_140_TYPES_V6_2" not in source:
        raise RuntimeError("Renderer is missing its V6 performance/type marker. No files were changed.")

    source = replace_once(
        source,
        "import { PLANET_TEXTURES } from './celestial-textures';\n",
        "",
        "remove billboard-only texture import",
    )
    target_type = '''export type PlanetDiscTarget = {
  name: string;
  positionEcef: Cartesian3;
  angularDiameterDeg: number;
};

'''
    source = replace_once(source, target_type, "", "remove old billboard frame target type")
    source = replace_once(source, "  planetBodies?: PlanetDiscTarget[];\n", "", "remove old billboard frame property")

    helper_start = source.find("// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5")
    helper_end = source.find("function circleOverlapArea", helper_start)
    if helper_start < 0 or helper_end < 0 or helper_end <= helper_start:
        raise RuntimeError("Could not isolate old planet billboard helper declarations. No files were changed.")
    source = source[:helper_start] + source[helper_end:]

    source, class_field_count = re.subn(
        r"(?m)^[ \t]*private readonly planetDiscs = new Map<string, PlanetDiscState>\(\);\n",
        "",
        source,
        count=1,
    )
    if class_field_count != 1:
        raise RuntimeError("Could not remove the old planet billboard class state. No files were changed.")
    source = re.sub(
        r"(?m)^[ \t]*// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5\n(?=[ \t]*private lastMoonPhaseKey)",
        "",
        source,
        count=1,
    )

    constructor_pattern = re.compile(
        r"(?ms)(    void this\.loadMoonTexture\(\);\n)"
        r".*?(?=^  \}\n\n  private async loadPlanetTexture\()"
    )
    source, constructor_count = constructor_pattern.subn(r"\1", source, count=1)
    if constructor_count != 1:
        raise RuntimeError("Could not remove the old planet billboard constructor block. No files were changed.")

    methods_pattern = re.compile(
        r"(?ms)\n  private async loadPlanetTexture\(.*?(?=\n  private async loadMoonTexture\()"
    )
    source, methods_count = methods_pattern.subn("\n", source, count=1)
    if methods_count != 1:
        raise RuntimeError("Could not remove the old planet billboard methods. No files were changed.")

    source = replace_once(
        source,
        "    // PLANET_BILLBOARD_FRAME_TARGETS_V5\n    this.updatePlanetBillboards(frame);\n",
        "",
        "remove per-frame 2D billboard updater",
    )
    source = replace_once(
        source,
        "    for (const state of this.planetDiscs.values()) state.billboard.show = false;\n",
        "",
        "remove 2D planet billboards from hide()",
    )

    forbidden = (
        "PlanetDiscTarget", "planetBodies", "planetDiscs", "updatePlanetBillboards",
        "loadPlanetTexture", "PLANET_TEXTURES", "PLANET_VISUAL_SPIN_PERIOD_SECONDS",
    )
    leftovers = [token for token in forbidden if token in source]
    if leftovers:
        raise RuntimeError(f"Renderer cleanup left old billboard references: {leftovers}. No files were changed.")
    source += f"\n// {RENDERER_MARKER}\n"
    return source


def patch_app(source: str) -> str:
    if APP_MARKER in source:
        return source
    if "PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5" not in source:
        raise RuntimeError("App.tsx is not the known V5/V6.2 hidden-proxy state. Run the V6.2 restore first.")
    if "PLANET_BILLBOARD_FRAME_TARGETS_V5" not in source:
        raise RuntimeError("App.tsx is missing the V5 planet frame block. No files were changed.")
    if "PlanetaryMeshRenderer" in source or "planetaryMeshRendererRef" in source:
        raise RuntimeError("App.tsx already contains a different planetary mesh renderer integration. No files were changed.")

    source = replace_once(
        source,
        "import { SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';\n"
        "import { PlanetaryMeshRenderer } from './planetary-mesh-renderer';",
        "planet texture and GPU mesh imports",
    )

    ref_anchor = "  const celestialDiscRendererRef = useRef<CelestialDiscRenderer | null>(null);\n"
    ref_replacement = ref_anchor + "  const planetaryMeshRendererRef = useRef<PlanetaryMeshRenderer | null>(null);\n"
    source = replace_once(source, ref_anchor, ref_replacement, "planet mesh renderer ref")

    init_anchor = "      celestialDiscRendererRef.current = new CelestialDiscRenderer(viewer);\n"
    init_replacement = init_anchor + "      planetaryMeshRendererRef.current = new PlanetaryMeshRenderer(viewer, PLANET_TEXTURES);\n"
    source = replace_once(source, init_anchor, init_replacement, "create GPU planet meshes")

    cleanup_anchor = "      celestialDiscRendererRef.current = null;\n"
    cleanup_replacement = cleanup_anchor + "      planetaryMeshRendererRef.current?.destroy();\n      planetaryMeshRendererRef.current = null;\n"
    source = replace_once(source, cleanup_anchor, cleanup_replacement, "destroy GPU planet meshes")

    # Remove the old planet billboard targets from the Sun/Moon renderer call.
    source, frame_count = APP_RENDERER_PLANETS_PATTERN.subn(
        "            visualDistanceM: visualDistance,",
        source,
        count=1,
    )
    if frame_count != 1:
        raise RuntimeError("Could not isolate the old planet billboard frame input. No files were changed.")

    sun_moon_update = '''            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
            visualDistanceM: visualDistance,
          });
'''
    planet_mesh_update = sun_moon_update + '''          // PLANETARY_GPU_SPHERES_CLOCK_DRIVEN_V8
          // Use the exact same DE441 camera-relative proxy centres/radii as the
          // former discs, but render them as textured 3D sphere meshes.
          planetaryMeshRendererRef.current?.update({
            time: current.clock.currentTime,
            observerPositionEcef: observerEcef,
            planets: Object.keys(PLANET_TEXTURES)
              .filter((name) => name !== 'Sun' && name !== 'Moon')
              .map((name) => ({
                name,
                positionEcef: celestialRenderPositionsRef.current[name],
                radiusM: celestialRenderRadiiRef.current[name]?.x ?? 0,
              })),
          });
'''
    source = replace_once(source, sun_moon_update, planet_mesh_update, "insert simulation-clock GPU sphere update")

    required = (
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "import { PlanetaryMeshRenderer } from './planetary-mesh-renderer';",
        "const planetaryMeshRendererRef = useRef<PlanetaryMeshRenderer | null>(null);",
        "new PlanetaryMeshRenderer(viewer, PLANET_TEXTURES)",
        "planetaryMeshRendererRef.current?.update({",
        "time: current.clock.currentTime",
        "planetaryMeshRendererRef.current?.destroy();",
        "PLANETARY_GPU_SPHERES_CLOCK_DRIVEN_V8",
    )
    missing = [token for token in required if token not in source]
    if missing:
        raise RuntimeError(f"App.tsx post-check missing GPU sphere wiring: {missing}. No files were changed.")
    if "planetBodies: Object.entries(targets)" in source:
        raise RuntimeError("Old planet billboard frame input remains in App.tsx. No files were changed.")
    source += f"\n// {APP_MARKER}\n"
    return source


def validate_iau_module(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(
            "frontend/src/planetary-rotation.ts is missing. V8 requires the IAU model created by V7.1; "
            "restore the V6.2 files using the earlier rollback script, but keep planetary-rotation.ts."
        )
    content = path.read_text(encoding="utf-8")
    required = (
        IAU_MARKER,
        "export function computeIauPlanetOrientationEcef(",
        "Transforms.computeIcrfToFixedMatrix(time, cachedIcrfToFixed)",
        "Quaternion.fromRotationMatrix(bodyToFixed, result)",
    )
    missing = [token for token in required if token not in content]
    if missing:
        raise RuntimeError(f"planetary-rotation.ts is not the expected V7 IAU module; missing {missing}.")
    return content


def self_test() -> None:
    renderer_fixture = "\n".join([
        "import { BillboardCollection } from 'cesium';",
        "import { PLANET_TEXTURES } from './celestial-textures';",
        "type DiscBillboard = any;",
        "export type PlanetDiscTarget = {", "  name: string;", "  positionEcef: Cartesian3;",
        "  angularDiameterDeg: number;", "};", "",
        "export type CelestialDiscFrame = {", "  sunEcef: Cartesian3;", "  moonEcef: Cartesian3;",
        "  planetBodies?: PlanetDiscTarget[];", "  visualDistanceM: number;", "};",
        "// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5",
        "const PLANET_VISUAL_SPIN_PERIOD_SECONDS: Record<string, number> = {};",
        "type PlanetDiscState = { billboard: DiscBillboard; sourceImage: HTMLImageElement | null; lastSpinAngle: number; };",
        "function circleOverlapArea(r1: number, r2: number, separation: number): number { return 0; }",
        "class Renderer {", "  private readonly planetDiscs = new Map<string, PlanetDiscState>();",
        "  constructor() {", "    void this.loadMoonTexture();", "",
        "    // PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5", "    for (const [name, url] of Object.entries(PLANET_TEXTURES)) { this.planetDiscs.set(name, {} as PlanetDiscState); }",
        "  }", "", "  private async loadPlanetTexture(name: string): Promise<void> { }",
        "  private updatePlanetBillboards(frame: CelestialDiscFrame): void { }", "",
        "  private async loadMoonTexture(): Promise<void> { }", "",
        "  update(frame: CelestialDiscFrame): void {", "    // PLANET_BILLBOARD_FRAME_TARGETS_V5",
        "    this.updatePlanetBillboards(frame);", "    this.viewer.scene.requestRender();", "  }", "",
        "  hide(): void {", "    this.sunDisc.show = false;", "    this.moonDisc.show = false;",
        "    for (const state of this.planetDiscs.values()) state.billboard.show = false;",
        "    this.viewer.scene.requestRender();", "  }", "}",
        "// PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1",
        "// PLANET_BILLBOARD_CESIUM_140_TYPES_V6_2",
    ])
    cleaned = remove_renderer_planet_layer(renderer_fixture)
    for token in ("PlanetDiscTarget", "planetBodies", "planetDiscs", "updatePlanetBillboards", "PLANET_TEXTURES", "PLANET_VISUAL_SPIN_PERIOD_SECONDS"):
        assert token not in cleaned, token
    assert "private async loadMoonTexture" in cleaned
    assert "this.moonDisc.show = false" in cleaned
    assert remove_renderer_planet_layer(cleaned) == cleaned

    app_fixture = "\n".join([
        "import { SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "  const celestialDiscRendererRef = useRef<CelestialDiscRenderer | null>(null);",
        "      celestialDiscRendererRef.current = new CelestialDiscRenderer(viewer);",
        "      celestialDiscRendererRef.current = null;",
        "          celestialDiscRendererRef.current?.update({",
        "            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,",
        "            // PLANET_BILLBOARD_FRAME_TARGETS_V5",
        "            planetBodies: Object.entries(targets)",
        "              .filter(([name]) => name !== 'Sun' && name !== 'Moon')",
        "              .map(([name, positionEcef]) => ({ name, positionEcef, angularDiameterDeg: 0 })),",
        "            visualDistanceM: visualDistance,", "          });",
        "          eclipseOpticalEffectsRef.current?.update({", "          });",
        "          // PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5",
        "          if (entity.ellipsoid) { entity.ellipsoid.show = new ConstantProperty(false); }",
    ])
    patched_app = patch_app(app_fixture)
    assert APP_MARKER in patched_app
    assert "planetBodies: Object.entries(targets)" not in patched_app
    assert "time: current.clock.currentTime" in patched_app
    assert "new PlanetaryMeshRenderer(viewer, PLANET_TEXTURES)" in patched_app
    assert "planetaryMeshRendererRef.current?.destroy();" in patched_app
    assert patch_app(patched_app) == patched_app

    for token in (
        "EllipsoidGeometry", "MaterialAppearance", "Material.fromTypeAsync('Image'",
        "computeIauPlanetOrientationEcef", "Matrix4.fromTranslationQuaternionRotationScale(",
        "time: JulianDate", "primitive.modelMatrix = state.modelMatrix", "performance.now", "Date.now",
    ):
        if token in ("performance.now", "Date.now"):
            assert token not in PLANETARY_MESH_RENDERER_TS
        else:
            assert token in PLANETARY_MESH_RENDERER_TS, token
    assert "scene.primitives.add(primitive)" in PLANETARY_MESH_RENDERER_TS
    print("Self-test passed: V6.2 billboard layer removal, true GPU EllipsoidGeometry meshes, Image material loading, IAU orientation, simulation-clock spin, Moon/Sun preservation, cleanup, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test patching without touching project files")
    parser.add_argument("--dry-run", action="store_true", help="Validate and show planned changes without writing files")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    renderer_path = root / "frontend/src/celestial-disc-renderer.ts"
    mesh_path = root / "frontend/src/planetary-mesh-renderer.ts"
    rotation_path = root / "frontend/src/planetary-rotation.ts"

    app_original = app_path.read_text(encoding="utf-8")
    renderer_original = renderer_path.read_text(encoding="utf-8")
    rotation_original = validate_iau_module(rotation_path)
    mesh_original = mesh_path.read_text(encoding="utf-8") if mesh_path.exists() else None

    # Build every output in memory and validate all preconditions before touching files.
    app_updated = patch_app(app_original)
    renderer_updated = remove_renderer_planet_layer(renderer_original)
    if mesh_original is None:
        mesh_updated = PLANETARY_MESH_RENDERER_TS.rstrip() + "\n"
    elif MODULE_MARKER in mesh_original:
        mesh_updated = mesh_original
    else:
        raise RuntimeError(
            "frontend/src/planetary-mesh-renderer.ts already exists without the V8 marker. "
            "Inspect/rename it before retrying; no files were changed."
        )

    changed: list[tuple[Path, str]] = []
    for path, old, updated in (
        (app_path, app_original, app_updated),
        (renderer_path, renderer_original, renderer_updated),
        (mesh_path, mesh_original, mesh_updated),
    ):
        if old != updated:
            changed.append((path, updated))

    if not changed:
        print("Already applied: GPU 3D planetary sphere renderer V8 is active.")
        self_test()
        return 0

    if args.dry_run:
        print("DRY RUN OK. The following files would be updated/created:")
        for path, _content in changed:
            print(f"  - {path.relative_to(root)}")
        print("No files were changed.")
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[Path] = []
    for path, _content in changed:
        if path.exists():
            backup = path.with_name(f"{path.name}.bak-planet-gpu-spheres-v8-{timestamp}")
            shutil.copy2(path, backup)
            backups.append(backup)

    staged: list[tuple[Path, Path]] = []
    try:
        for path, content in changed:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + ".v8-installing")
            temporary.write_text(content, encoding="utf-8")
            staged.append((temporary, path))
        for temporary, path in staged:
            temporary.replace(path)
    except Exception:
        for temporary, _path in staged:
            temporary.unlink(missing_ok=True)
        raise

    print(f"Project: {root}")
    for path, _content in changed:
        print(f"Updated/created: {path.relative_to(root)}")
    for backup in backups:
        print(f"Backup: {backup.name}")
    print("Planets now render as actual GPU EllipsoidGeometry spheres with Cesium Image materials.")
    print("IAU orientation uses the existing WGCCRE module and Cesium simulation JulianDate.")
    print("Pause freezes rotation; x300 advances it 300x; reverse changes rotation direction automatically.")
    print("No billboard texture reprojection or per-frame canvas/pixel processing remains for planets.")
    print("Sun/Moon renderer, Saturn ring billboard, DE441 positions, proxy radii, and labels are preserved.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
