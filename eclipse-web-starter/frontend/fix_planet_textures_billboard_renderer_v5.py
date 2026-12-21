#!/usr/bin/env python3
'''
Render planetary texture maps through the same proven Cesium BillboardCollection
canvas path used by the Moon. The current EllipsoidGraphics spheres stay hidden;
planet positions and apparent diameters still come from DE441.

The canvas renderer projects each equirectangular map onto a shaded circular
disc and advances its longitude offset for visible axial spin.

Run from repository root, eclipse-web-starter/, or frontend/:
  python3 fix_planet_textures_billboard_renderer_v5.py --self-test
  python3 fix_planet_textures_billboard_renderer_v5.py --dry-run
  python3 fix_planet_textures_billboard_renderer_v5.py

A timestamped backup is made before any file is changed.
'''
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

RENDERER_MARKER = "PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5"
APP_MARKER = "PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDERER_V5"
FRAME_MARKER = "PLANET_BILLBOARD_FRAME_TARGETS_V5"

IMPORT_OLD = "} from 'cesium';\n\n// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4"
IMPORT_NEW = "} from 'cesium';\nimport { PLANET_TEXTURES } from './celestial-textures';\n\n// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4"

FRAME_OLD = '''export type CelestialDiscFrame = {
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
'''
FRAME_NEW = '''export type PlanetDiscTarget = {
  name: string;
  positionEcef: Cartesian3;
  angularDiameterDeg: number;
};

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
  planetBodies?: PlanetDiscTarget[];
  visualDistanceM: number;
};
'''

PROJECTION_HEAD_OLD = '''function projectEquirectangularToDisc(source: HTMLImageElement): HTMLCanvasElement {
  const size = DISC_SIZE;
  const sourceCanvas = document.createElement('canvas');
  sourceCanvas.width = source.naturalWidth || source.width;
  sourceCanvas.height = source.naturalHeight || source.height;
'''
PROJECTION_HEAD_NEW = '''function projectEquirectangularToDisc(
  source: HTMLImageElement,
  maxSourceWidth = Number.POSITIVE_INFINITY,
  longitudeRotationRad = 0,
): HTMLCanvasElement {
  const size = DISC_SIZE;
  const originalWidth = source.naturalWidth || source.width;
  const originalHeight = source.naturalHeight || source.height;
  const scale = Math.min(1, maxSourceWidth / Math.max(1, originalWidth));
  const sourceCanvas = document.createElement('canvas');
  sourceCanvas.width = Math.max(1, Math.round(originalWidth * scale));
  sourceCanvas.height = Math.max(1, Math.round(originalHeight * scale));
'''
LONGITUDE_OLD = "      const longitude = Math.atan2(nx, nz);"
LONGITUDE_NEW = "      const longitude = Math.atan2(nx, nz) + longitudeRotationRad;"
U_OLD = "      const u = ((longitude / TWO_PI + 0.5) * sw) % sw;"
U_NEW = "      const u = (((longitude / TWO_PI + 0.5) % 1 + 1) % 1) * sw;"

PLANET_RENDERER_HELPERS = r'''// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5
// Use the same BillboardCollection/canvas route already proven by the Moon.
// Longitude offset changes the visible surface map over time (axial spin).
const PLANET_VISUAL_SPIN_PERIOD_SECONDS: Record<string, number> = {
  Mercury: 58,
  Venus: -92,
  Mars: 48,
  Jupiter: 22,
  Saturn: 24,
  Uranus: -30,
  Neptune: 29,
};

type PlanetDiscState = {
  billboard: DiscBillboard;
  sourceImage: HTMLImageElement | null;
  lastCanvasUpdateAt: number;
  lastSpinAngle: number;
};

function projectLitPlanetDisc(
  source: HTMLCanvasElement,
  camera: Camera,
  planetToSun: Cartesian3,
): HTMLCanvasElement {
  const size = source.width;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) return source;
  context.drawImage(source, 0, 0);

  const image = context.getImageData(0, 0, size, size);
  const pixels = image.data;
  const centre = (size - 1) * 0.5;
  const invRadius = 1 / Math.max(1, centre);
  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  const towardCamera = Cartesian3.normalize(
    Cartesian3.negate(camera.directionWC, new Cartesian3()),
    new Cartesian3(),
  );
  const light = Cartesian3.normalize(Cartesian3.clone(planetToSun), new Cartesian3());
  const lx = Cartesian3.dot(right, light);
  const ly = Cartesian3.dot(up, light);
  const lz = Cartesian3.dot(towardCamera, light);

  for (let py = 0; py < size; py += 1) {
    const ny = (centre - py) * invRadius;
    for (let px = 0; px < size; px += 1) {
      const nx = (px - centre) * invRadius;
      const r2 = nx * nx + ny * ny;
      if (r2 > 1) continue;
      const nz = Math.sqrt(Math.max(0, 1 - r2));
      const diffuse = Math.max(0, nx * lx + ny * ly + nz * lz);
      const illumination = 0.045 + 0.955 * Math.pow(diffuse, 0.78);
      const index = (py * size + px) * 4;
      pixels[index] = Math.round(pixels[index] * illumination);
      pixels[index + 1] = Math.round(pixels[index + 1] * illumination);
      pixels[index + 2] = Math.round(pixels[index + 2] * illumination);
    }
  }
  context.putImageData(image, 0, 0);
  return canvas;
}

'''

CLASS_OLD = '''  private moonImage: HTMLImageElement | null = null;
  private lastMoonPhaseKey = '';
'''
CLASS_NEW = '''  private moonImage: HTMLImageElement | null = null;
  // PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5
  private readonly planetDiscs = new Map<string, PlanetDiscState>();
  private lastMoonPhaseKey = '';
'''

CONSTRUCTOR_OLD = '''    void this.loadMoonTexture();
  }

  private async loadMoonTexture(): Promise<void> {
'''
CONSTRUCTOR_NEW = '''    void this.loadMoonTexture();

    // PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5
    // Planet image materials on Entity ellipsoids currently decode but render white.
    // These camera-facing textured discs use the same path as the working Moon.
    for (const [name, textureUrl] of Object.entries(PLANET_TEXTURES)) {
      if (name === 'Sun' || name === 'Moon') continue;
      const billboard = this.collection.add({
        image: this.sunImageUrl,
        position: Cartesian3.ZERO,
        width: 1,
        height: 1,
        sizeInMeters: false,
        horizontalOrigin: HorizontalOrigin.CENTER,
        verticalOrigin: VerticalOrigin.CENTER,
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
        show: false,
      });
      const state: PlanetDiscState = {
        billboard,
        sourceImage: null,
        lastCanvasUpdateAt: 0,
        lastSpinAngle: Number.NaN,
      };
      this.planetDiscs.set(name, state);
      void this.loadPlanetTexture(name, textureUrl, state);
    }
  }

  private async loadPlanetTexture(
    name: string,
    textureUrl: string,
    state: PlanetDiscState,
  ): Promise<void> {
    try {
      const image = await loadImage(textureUrl);
      if (this.destroyed || this.viewer.isDestroyed()) return;
      state.sourceImage = image;
      const initialCanvas = projectEquirectangularToDisc(image, 2048, 0);
      state.billboard.image = canvasToDataUrl(initialCanvas);
      this.viewer.scene.requestRender();
      console.info(
        `[Planet billboard] ${name}: texture decoded ${image.naturalWidth}x${image.naturalHeight} and projected to ${DISC_SIZE}px canvas.`,
      );
    } catch (error) {
      console.error(`[Planet billboard] ${name}: failed to load/project ${textureUrl}.`, error);
    }
  }

  private updatePlanetBillboards(frame: CelestialDiscFrame): void {
    const visibleNames = new Set<string>();
    const now = performance.now();

    for (const target of frame.planetBodies ?? []) {
      const state = this.planetDiscs.get(target.name);
      if (!state?.sourceImage) continue;

      const angularDiameter = target.angularDiameterDeg;
      if (!Number.isFinite(angularDiameter) || angularDiameter <= 0) {
        state.billboard.show = false;
        continue;
      }

      const cameraToPlanet = Cartesian3.subtract(
        target.positionEcef,
        frame.cameraPositionEcef,
        new Cartesian3(),
      );
      const cameraDistance = Cartesian3.magnitude(cameraToPlanet);
      if (!Number.isFinite(cameraDistance) || cameraDistance <= 0) {
        state.billboard.show = false;
        continue;
      }
      Cartesian3.divideByScalar(cameraToPlanet, cameraDistance, cameraToPlanet);
      state.billboard.position = pointOnRay(
        frame.cameraPositionEcef,
        cameraToPlanet,
        frame.visualDistanceM,
      );

      // Keep extreme optical zoom from creating an unbounded billboard.
      const requestedDiameter = angularDiameterPixels(frame.camera, this.viewer, angularDiameter);
      const viewportLimit = Math.max(
        32,
        Math.min(this.viewer.canvas.clientWidth || 1, this.viewer.canvas.clientHeight || 1) * 0.82,
      );
      const diameterPixels = Math.max(1, Math.min(
        Number.isFinite(requestedDiameter) ? requestedDiameter : 1,
        viewportLimit,
      ));
      state.billboard.width = diameterPixels;
      state.billboard.height = diameterPixels;
      state.billboard.show = true;
      visibleNames.add(target.name);

      const planetToSun = Cartesian3.subtract(
        frame.sunEcef,
        target.positionEcef,
        new Cartesian3(),
      );
      const periodSeconds = PLANET_VISUAL_SPIN_PERIOD_SECONDS[target.name] ?? 60;
      const spinAngle = ((now / 1000) * TWO_PI / periodSeconds) % TWO_PI;
      const spinChanged = !Number.isFinite(state.lastSpinAngle) ||
        Math.abs(spinAngle - state.lastSpinAngle) > 0.045;

      // Reproject at a modest cadence. Longitude moves continuously without
      // rebuilding texture images every render frame or changing DE441 positions.
      if (spinChanged && now - state.lastCanvasUpdateAt >= 180) {
        state.lastSpinAngle = spinAngle;
        state.lastCanvasUpdateAt = now;
        const rotatedMap = projectEquirectangularToDisc(
          state.sourceImage,
          2048,
          spinAngle,
        );
        const litCanvas = projectLitPlanetDisc(rotatedMap, frame.camera, planetToSun);
        state.billboard.image = canvasToDataUrl(litCanvas);
      }
    }

    for (const [name, state] of this.planetDiscs) {
      if (!visibleNames.has(name)) state.billboard.show = false;
    }
  }

  private async loadMoonTexture(): Promise<void> {
'''

UPDATE_END_OLD = '''    this.viewer.scene.requestRender();
  }

  // The Moon billboard retains its real illumination phase. This overlay
'''
UPDATE_END_NEW = '''    // PLANET_BILLBOARD_FRAME_TARGETS_V5
    this.updatePlanetBillboards(frame);
    this.viewer.scene.requestRender();
  }

  // The Moon billboard retains its real illumination phase. This overlay
'''

HIDE_OLD = '''    this.sunDisc.show = false;
    this.moonDisc.show = false;
    this.viewer.scene.requestRender();
'''
HIDE_NEW = '''    this.sunDisc.show = false;
    this.moonDisc.show = false;
    for (const state of this.planetDiscs.values()) state.billboard.show = false;
    this.viewer.scene.requestRender();
'''

APP_MATERIAL_NEW = '''          // Planet visual proxies are rendered by CelestialDiscRenderer's
          // texture-backed canvas billboards. Keep a harmless fallback material
          // on the hidden Entity ellipsoid used for labels/picking only.
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          const material = new ColorMaterialProperty(
            Color.fromCssColorString(fallbackColor) ?? Color.WHITE,
          );
          const entityId = `celestial-${name.toLowerCase()}`;
'''

APP_UPDATE_OLD = '''            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
            visualDistanceM: visualDistance,
          });
          eclipseOpticalEffectsRef.current?.update({
'''
APP_UPDATE_NEW = '''            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
            // PLANET_BILLBOARD_FRAME_TARGETS_V5
            planetBodies: Object.entries(targets)
              .filter(([name]) => name !== 'Sun' && name !== 'Moon')
              .map(([name, positionEcef]) => ({
                name,
                positionEcef,
                angularDiameterDeg: celestialPositionsRef.current[name]?.angular_diameter_deg ?? 0,
              })),
            visualDistanceM: visualDistance,
          });
          eclipseOpticalEffectsRef.current?.update({
'''

APP_HIDDEN_OLD = '''          if ((name === 'Sun' || name === 'Moon') && entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }
'''
APP_HIDDEN_NEW = '''          // PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5
          // Hide all untextured white proxy spheres. Planet maps are rendered
          // by the same BillboardCollection path already used successfully by the Moon.
          if (entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }
'''

def find_root(explicit: str | None = None) -> Path:
    required = (
        Path("frontend/src/App.tsx"),
        Path("frontend/src/celestial-disc-renderer.ts"),
        Path("frontend/src/celestial-textures.ts"),
    )
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if all((root / p).is_file() for p in required):
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter root: {root}")

    cwd = Path.cwd().resolve()
    candidates = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if all((candidate / p).is_file() for p in required):
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from project root, "
        "repository root, or frontend/."
    )

def replace_exact(source: str, old: str, new: str, label: str, marker: str | None = None) -> str:
    if marker and marker in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, "
            f"found {count}. No files were changed."
        )
    return source.replace(old, new, 1)

def remove_marked_effect(source: str, markers: tuple[str, ...]) -> str:
    for marker in markers:
        pattern = rf"(?ms)^  // {re.escape(marker)}\n.*?^  \}}, \[\]\);\n"
        source, count = re.subn(pattern, "", source, count=1)
        if count > 1:
            raise RuntimeError(f"Preflight failed: duplicate {marker} effects found. No files were changed.")
    return source

def patch_renderer(source: str) -> str:
    if RENDERER_MARKER in source:
        return source
    source = replace_exact(source, IMPORT_OLD, IMPORT_NEW, "planet texture import")
    source = replace_exact(source, FRAME_OLD, FRAME_NEW, "celestial disc frame type")
    source = replace_exact(source, PROJECTION_HEAD_OLD, PROJECTION_HEAD_NEW, "equirectangular projection head")
    source = replace_exact(source, LONGITUDE_OLD, LONGITUDE_NEW, "axial longitude offset")
    source = replace_exact(source, U_OLD, U_NEW, "wrapped texture longitude sample")
    source = replace_exact(
        source,
        "function circleOverlapArea(r1: number, r2: number, separation: number): number {",
        PLANET_RENDERER_HELPERS + "function circleOverlapArea(r1: number, r2: number, separation: number): number {",
        "planet canvas projection and shading helpers",
    )
    source = replace_exact(source, CLASS_OLD, CLASS_NEW, "planet billboard state")
    source = replace_exact(source, CONSTRUCTOR_OLD, CONSTRUCTOR_NEW, "planet billboards and texture loader")
    source = replace_exact(source, UPDATE_END_OLD, UPDATE_END_NEW, "per-frame planet billboard update")
    source = replace_exact(source, HIDE_OLD, HIDE_NEW, "hide planet billboards")
    if "this.updatePlanetBillboards(frame)" not in source:
        raise RuntimeError("Renderer post-check failed: planet frame updater was not installed.")
    source += f"\n// {RENDERER_MARKER}\n"
    return source

def remove_app_texture_loaders(source: str) -> str:
    source = remove_marked_effect(
        source,
        ("PLANET_TEXTURE_HTMLIMAGE_LOADER_V1", "PLANET_TEXTURE_URL_DIAGNOSTICS_V3"),
    )
    patterns = (
        r"(?m)^[ \t]*// PLANET_TEXTURE_HTMLIMAGE_BINDING_V1[^\n]*\n",
        r"(?m)^[ \t]*// Retain decoded image elements and stable Cesium materials for each planet\.\n",
        r"(?m)^[ \t]*const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>\(\{\}\);\n",
        r"(?m)^[ \t]*const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>\(\{\}\);\n",
        r"(?m)^[ \t]*const planetTextureDiagnosticsStartedRef = useRef\(false\);\n",
    )
    for pattern in patterns:
        source = re.sub(pattern, "", source, count=1)
    return source

def patch_app(source: str) -> str:
    if APP_MARKER in source:
        return source

    source = source.replace(
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "import { SATURN_RINGS_TEXTURE } from './celestial-textures';",
        1,
    )
    source = source.replace("  ImageMaterialProperty,\n", "", 1)
    source = remove_app_texture_loaders(source)

    material_pattern = (
        r"(?ms)^          const textureUrl = PLANET_TEXTURES\[name\];\n"
        r".*?^          const entityId = `celestial-\$\{name\.toLowerCase\(\)\}`;\n"
    )
    source, material_count = re.subn(material_pattern, APP_MATERIAL_NEW, source, count=1)
    if material_count != 1:
        raise RuntimeError(
            "Preflight failed for planetary Entity material block: expected one bounded "
            f"texture/material block, found {material_count}. No files were changed."
        )

    if FRAME_MARKER not in source:
        source = replace_exact(
            source,
            APP_UPDATE_OLD,
            APP_UPDATE_NEW,
            "planet targets passed into CelestialDiscRenderer",
        )

    if "PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDER_V5" not in source:
        source = replace_exact(
            source,
            APP_HIDDEN_OLD,
            APP_HIDDEN_NEW,
            "hide white Entity ellipsoids",
        )

    if "PLANET_TEXTURES" in source:
        raise RuntimeError("App post-check failed: stale PLANET_TEXTURES reference remains.")
    if "ImageMaterialProperty" in source:
        raise RuntimeError("App post-check failed: stale ImageMaterialProperty reference remains.")
    if "planetBodies: Object.entries(targets)" not in source:
        raise RuntimeError("App post-check failed: planet frame targets missing.")
    source += f"\n// {APP_MARKER}\n"
    return source

def self_test() -> None:
    renderer_fixture = "\n".join([
        "} from 'cesium';",
        "",
        "// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4",
        FRAME_OLD.rstrip(),
        PROJECTION_HEAD_OLD.rstrip(),
        "  const sourceContext = sourceCanvas.getContext('2d', { willReadFrequently: true });",
        "  sourceContext.drawImage(source, 0, 0, sourceCanvas.width, sourceCanvas.height);",
        "  const sourcePixels = sourceContext.getImageData(0, 0, sourceCanvas.width, sourceCanvas.height);",
        "      const longitude = Math.atan2(nx, nz);",
        "      const u = ((longitude / TWO_PI + 0.5) * sw) % sw;",
        "  context.putImageData(output, 0, 0);",
        "  return canvas;",
        "}",
        "function circleOverlapArea(r1: number, r2: number, separation: number): number {",
        CLASS_OLD.rstrip(),
        CONSTRUCTOR_OLD.rstrip(),
        UPDATE_END_OLD.rstrip(),
        HIDE_OLD,
    ])
    patched_renderer = patch_renderer(renderer_fixture)
    assert "PLANET_VISUAL_SPIN_PERIOD_SECONDS" in patched_renderer
    assert "longitudeRotationRad" in patched_renderer
    assert "((longitude / TWO_PI + 0.5) % 1 + 1) % 1" in patched_renderer
    assert "this.updatePlanetBillboards(frame)" in patched_renderer
    assert patch_renderer(patched_renderer) == patched_renderer

    app_fixture = "\n".join([
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "  ImageMaterialProperty,",
        "  // PLANET_TEXTURE_HTMLIMAGE_BINDING_V1",
        "  // Retain decoded image elements and stable Cesium materials for each planet.",
        "  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});",
        "  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});",
        "  const planetTextureDiagnosticsStartedRef = useRef(false);",
        "  // PLANET_TEXTURE_URL_DIAGNOSTICS_V3",
        "  useEffect(() => {",
        "    const probe = new Image();",
        "  }, []);",
        "          const textureUrl = PLANET_TEXTURES[name];",
        "          const fallbackColor = name === 'Sun' ? '#ffd16a'",
        "            : name === 'Moon' ? '#b9bdc2'",
        "              : name === 'Saturn' ? '#d2bd8e'",
        "                : '#c6ccd4';",
        "          const material = textureUrl",
        "            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({ image: textureUrl }))",
        "            : new ColorMaterialProperty(Color.WHITE);",
        "          const entityId = `celestial-${name.toLowerCase()}`;",
        APP_UPDATE_OLD.rstrip(),
        APP_HIDDEN_OLD,
    ])
    patched_app = patch_app(app_fixture)
    assert "new ColorMaterialProperty" in patched_app
    assert "planetBodies: Object.entries(targets)" in patched_app
    assert "entity.ellipsoid.show = new ConstantProperty(false)" in patched_app
    assert "PLANET_TEXTURES" not in patched_app
    assert "ImageMaterialProperty" not in patched_app
    assert patch_app(patched_app) == patched_app
    print("Self-test passed: Moon renderer extension, URL-map projection, axial longitude spin, hidden white ellipsoids, V4 loader cleanup, frame wiring, and idempotency.")

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test patch logic without changing project files")
    parser.add_argument("--dry-run", action="store_true", help="Validate and show planned changes without writing files")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    renderer_path = root / "frontend/src/celestial-disc-renderer.ts"
    app_path = root / "frontend/src/App.tsx"
    renderer_original = renderer_path.read_text(encoding="utf-8")
    app_original = app_path.read_text(encoding="utf-8")
    renderer_updated = patch_renderer(renderer_original)
    app_updated = patch_app(app_original)

    changed: list[tuple[Path, str]] = []
    if renderer_updated != renderer_original:
        changed.append((renderer_path, renderer_updated))
    if app_updated != app_original:
        changed.append((app_path, app_updated))

    if not changed:
        print("Already applied: planet textures are rendered through the Moon billboard pipeline.")
        self_test()
        return 0

    if args.dry_run:
        print("DRY RUN OK. The following files would be updated:")
        for path, _ in changed:
            print(f"  - {path.relative_to(root)}")
        print("No files were changed.")
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups = []
    for path, _ in changed:
        backup = path.with_name(f"{path.name}.bak-planet-billboard-v5-{timestamp}")
        shutil.copy2(path, backup)
        backups.append(backup)
    for path, updated in changed:
        path.write_text(updated, encoding="utf-8")

    print(f"Project: {root}")
    for path, _ in changed:
        print(f"Updated: {path.relative_to(root)}")
    for backup in backups:
        print(f"Backup: {backup.name}")
    print("Planet maps now render through the existing Moon BillboardCollection path.")
    print("Texture projection changes map longitude for axial spin without changing DE441 positions.")
    self_test()
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
