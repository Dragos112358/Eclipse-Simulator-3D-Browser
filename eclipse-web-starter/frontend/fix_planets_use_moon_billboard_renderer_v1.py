
#!/usr/bin/env python3
# Render the planets through the proven CelestialDiscRenderer billboard path,
# the same rendering path already used successfully by the Moon.

from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

RENDERER_MARKERS = (
    "PLANET_BILLBOARD_TEXTURE_PIPELINE_V1",
    "PLANET_BILLBOARD_PHASE_SHADING_V1",
    "PLANET_BILLBOARD_FRAME_TARGETS_V1",
)
APP_MARKERS = (
    "PLANET_ENTITY_SPHERES_HIDDEN_FOR_BILLBOARD_RENDER_V1",
    "PLANET_BILLBOARD_FRAME_TARGETS_V1",
    "PLANET_APP_OLD_IMAGE_LOADER_REMOVED_V1",
)

IMPORT_ANCHOR = "} from 'cesium';\n\n// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4"
IMPORT_REPLACEMENT = "} from 'cesium';\nimport { PLANET_TEXTURES } from './celestial-textures';\n\n// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4"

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

PROJECTION_OLD = '''function projectEquirectangularToDisc(source: HTMLImageElement): HTMLCanvasElement {
  const size = DISC_SIZE;
  const sourceCanvas = document.createElement('canvas');
  sourceCanvas.width = source.naturalWidth || source.width;
  sourceCanvas.height = source.naturalHeight || source.height;
  const sourceContext = sourceCanvas.getContext('2d', { willReadFrequently: true });
  if (!sourceContext) throw new Error('Could not read the lunar texture.');
  sourceContext.drawImage(source, 0, 0, sourceCanvas.width, sourceCanvas.height);
'''
PROJECTION_NEW = '''function projectEquirectangularToDisc(
  source: HTMLImageElement,
  maxSourceWidth = 4096,
  outputSize = DISC_SIZE,
): HTMLCanvasElement {
  const size = outputSize;
  const sourceCanvas = document.createElement('canvas');
  const originalWidth = source.naturalWidth || source.width;
  const originalHeight = source.naturalHeight || source.height;
  const sourceScale = Math.min(1, maxSourceWidth / Math.max(1, originalWidth));
  sourceCanvas.width = Math.max(1, Math.round(originalWidth * sourceScale));
  sourceCanvas.height = Math.max(1, Math.round(originalHeight * sourceScale));
  const sourceContext = sourceCanvas.getContext('2d', { willReadFrequently: true });
  if (!sourceContext) throw new Error('Could not read the celestial texture.');
  sourceContext.drawImage(source, 0, 0, sourceCanvas.width, sourceCanvas.height);
'''

PLANET_PHASE_FUNCTION = r'''// PLANET_BILLBOARD_PHASE_SHADING_V1
// Keep the full planetary silhouette visible, but shade the night hemisphere.
// This mirrors the Moon's proven canvas lighting path without Cesium entity
// ellipsoid materials.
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
  const invRadius = 1 / centre;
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
      if (nx * nx + ny * ny > 1) continue;
      const nz = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny));
      const diffuse = Math.max(0, nx * lx + ny * ly + nz * lz);
      const illumination = 0.035 + 0.965 * Math.pow(diffuse, 0.76);
      const index = (py * size + px) * 4;
      pixels[index] = Math.round(pixels[index] * illumination);
      pixels[index + 1] = Math.round(pixels[index + 1] * illumination);
      pixels[index + 2] = Math.round(pixels[index + 2] * illumination);
    }
  }
  context.putImageData(image, 0, 0);
  return canvas;
}

type PlanetDiscState = {
  billboard: DiscBillboard;
  baseCanvas: HTMLCanvasElement | null;
  phaseKey: string;
  lastPhaseUpdateAt: number;
};

'''

CLASS_PROPERTY_OLD = '''  private moonImage: HTMLImageElement | null = null;
  private lastMoonPhaseKey = '';
'''
CLASS_PROPERTY_NEW = '''  private moonImage: HTMLImageElement | null = null;
  // PLANET_BILLBOARD_TEXTURE_PIPELINE_V1
  private readonly planetDiscs = new Map<string, PlanetDiscState>();
  private lastMoonPhaseKey = '';
'''

CONSTRUCTOR_OLD = '''    void this.loadMoonTexture();
  }

  private async loadMoonTexture(): Promise<void> {
'''
CONSTRUCTOR_NEW = '''    void this.loadMoonTexture();

    // PLANET_BILLBOARD_TEXTURE_PIPELINE_V1
    // Use the same BillboardCollection as the Moon, not Cesium EllipsoidGraphics.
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
        show: false,
      });
      const state: PlanetDiscState = {
        billboard,
        baseCanvas: null,
        phaseKey: '',
        lastPhaseUpdateAt: 0,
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
      // 8K maps are reduced to a 2K working image before the 1024px disc projection.
      state.baseCanvas = projectEquirectangularToDisc(image, 2048, 1024);
      state.billboard.image = canvasToDataUrl(state.baseCanvas);
      this.viewer.scene.requestRender();
      console.info(`[Planet billboard] ${name}: texture projected into a 1024px celestial disc.`);
    } catch (error) {
      console.error(`[Planet billboard] ${name}: could not load/project ${textureUrl}.`, error);
    }
  }

  private updatePlanetBillboards(frame: CelestialDiscFrame): void {
    const visibleNames = new Set<string>();
    for (const target of frame.planetBodies ?? []) {
      const state = this.planetDiscs.get(target.name);
      if (!state?.baseCanvas) continue;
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
      const diameterPixels = angularDiameterPixels(frame.camera, this.viewer, angularDiameter);
      state.billboard.width = diameterPixels;
      state.billboard.height = diameterPixels;
      state.billboard.show = true;
      visibleNames.add(target.name);

      const planetToSun = Cartesian3.subtract(
        frame.sunEcef,
        target.positionEcef,
        new Cartesian3(),
      );
      const phaseKey = [
        Cartesian3.dot(planetToSun, frame.camera.rightWC),
        Cartesian3.dot(planetToSun, frame.camera.upWC),
        Cartesian3.dot(planetToSun, Cartesian3.negate(frame.camera.directionWC, new Cartesian3())),
      ].map((value) => Math.round(value * 24)).join(':');
      const now = performance.now();
      if (phaseKey !== state.phaseKey && now - state.lastPhaseUpdateAt >= 750) {
        state.phaseKey = phaseKey;
        state.lastPhaseUpdateAt = now;
        const litCanvas = projectLitPlanetDisc(state.baseCanvas, frame.camera, planetToSun);
        state.billboard.image = canvasToDataUrl(litCanvas);
      }
    }

    for (const [name, state] of this.planetDiscs) {
      if (!visibleNames.has(name)) state.billboard.show = false;
    }
  }

  private async loadMoonTexture(): Promise<void> {
'''

UPDATE_END_OLD = '''    }

    this.viewer.scene.requestRender();
  }

  // The Moon billboard retains its real illumination phase.
'''
UPDATE_END_NEW = '''    }

    // PLANET_BILLBOARD_FRAME_TARGETS_V1
    this.updatePlanetBillboards(frame);
    this.viewer.scene.requestRender();
  }

  // The Moon billboard retains its real illumination phase.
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

APP_UPDATE_OLD = '''            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
            visualDistanceM: visualDistance,
          });
          eclipseOpticalEffectsRef.current?.update({
'''
APP_UPDATE_NEW = '''            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
            // PLANET_BILLBOARD_FRAME_TARGETS_V1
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

APP_ELLIPSOID_OLD = '''          if ((name === 'Sun' || name === 'Moon') && entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }
'''
APP_ELLIPSOID_NEW = '''          // PLANET_ENTITY_SPHERES_HIDDEN_FOR_BILLBOARD_RENDER_V1
          // All celestial bodies are drawn by CelestialDiscRenderer's textured
          // billboards; keep only the labels here and hide the white ellipsoid proxies.
          if (entity.ellipsoid) {
            entity.ellipsoid.show = new ConstantProperty(false);
          }
'''


APP_IMPORT_LINE_OLD = "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';"
APP_IMPORT_LINE_NEW = "import { SATURN_RINGS_TEXTURE } from './celestial-textures';"
APP_IMAGE_IMPORT_OLD = '  ImageMaterialProperty,\n'
APP_TEXTURE_REFS_OLD = '  // PLANET_TEXTURE_HTMLIMAGE_BINDING_V1\n  // Retain decoded image elements and stable Cesium materials for each planet.\n  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});\n  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});\n  const planetTextureDiagnosticsStartedRef = useRef(false);\n'
APP_TEXTURE_EFFECT_OLD = "  // PLANET_TEXTURE_HTMLIMAGE_LOADER_V1\n  // Use one decoded HTMLImageElement both for diagnostics and for Cesium's\n  // ImageMaterialProperty; do not make Cesium perform a separate URL load.\n  useEffect(() => {\n    if (planetTextureDiagnosticsStartedRef.current) return;\n    planetTextureDiagnosticsStartedRef.current = true;\n\n    for (const [bodyName, textureUrl] of Object.entries(PLANET_TEXTURES)) {\n      const image = new Image();\n      image.decoding = 'async';\n      image.crossOrigin = 'anonymous';\n      image.onload = () => {\n        if (!image.naturalWidth || !image.naturalHeight) {\n          console.error(`[Planet textures] ${bodyName}: decoded image has zero dimensions.`);\n          return;\n        }\n\n        planetTextureImagesRef.current[bodyName] = image;\n        const material = new ImageMaterialProperty({\n          image,\n          repeat: new Cartesian2(1, 1),\n          color: Color.WHITE,\n          transparent: false,\n        });\n        planetTextureMaterialsRef.current[bodyName] = material;\n\n        const currentViewer = viewerRef.current;\n        const entity = currentViewer?.entities.getById(`celestial-${bodyName.toLowerCase()}`);\n        if (currentViewer && !currentViewer.isDestroyed() && entity?.ellipsoid) {\n          // PLANET_TEXTURE_HTMLIMAGE_ASSIGN_V1\n          entity.ellipsoid.material = material;\n          currentViewer.scene.requestRender();\n          console.info(\n            `[Planet textures] ${bodyName}: decoded ${image.naturalWidth}x${image.naturalHeight}; Cesium ImageMaterialProperty assigned to existing entity.`,\n          );\n        } else {\n          console.info(\n            `[Planet textures] ${bodyName}: decoded ${image.naturalWidth}x${image.naturalHeight}; cached for entity creation.`,\n          );\n        }\n      };\n      image.onerror = () => {\n        console.error(\n          `[Planet textures] ${bodyName}: FAILED to decode ${textureUrl}. Check the image file and public path.`,\n        );\n      };\n      image.src = textureUrl;\n    }\n  }, []);\n"
APP_MATERIAL_OLD = "          const textureUrl = PLANET_TEXTURES[name];\n          const fallbackColor = name === 'Sun' ? '#ffd16a'\n            : name === 'Moon' ? '#b9bdc2'\n              : name === 'Saturn' ? '#d2bd8e'\n                : '#c6ccd4';\n          const loadedPlanetImage = planetTextureImagesRef.current[name];\n          const material = textureUrl && loadedPlanetImage\n            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({\n                image: loadedPlanetImage,\n                repeat: new Cartesian2(1, 1),\n                color: Color.WHITE,\n                transparent: false,\n              }))\n            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);\n"
APP_MATERIAL_NEW = "          const fallbackColor = name === 'Sun' ? '#ffd16a'\n            : name === 'Moon' ? '#b9bdc2'\n              : name === 'Saturn' ? '#d2bd8e'\n                : '#c6ccd4';\n          // Planet imagery is now rendered by CelestialDiscRenderer's billboard canvas path.\n          const material = new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);\n"

def find_root(explicit: str | None = None) -> Path:
    required = (
        Path("frontend/src/App.tsx"),
        Path("frontend/src/celestial-disc-renderer.ts"),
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


def replace_one(source: str, old: str, new: str, label: str, marker: str | None = None) -> str:
    if marker and marker in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, found {count}. "
            "No files were changed."
        )
    return source.replace(old, new, 1)


def remove_once(source: str, old: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, found {count}. "
            "No files were changed."
        )
    return source.replace(old, "", 1)


def patch_renderer(source: str) -> str:
    if all(marker in source for marker in RENDERER_MARKERS):
        return source

    source = replace_one(
        source, IMPORT_ANCHOR, IMPORT_REPLACEMENT,
        "planet texture import", "PLANET_TEXTURES from './celestial-textures'"
    )
    source = replace_one(source, FRAME_OLD, FRAME_NEW, "disc frame type", "PlanetDiscTarget")
    source = replace_one(source, PROJECTION_OLD, PROJECTION_NEW, "equirectangular texture downsampling", "outputSize = DISC_SIZE")
    source = replace_one(
        source,
        "function circleOverlapArea(r1: number, r2: number, separation: number): number {",
        PLANET_PHASE_FUNCTION + "function circleOverlapArea(r1: number, r2: number, separation: number): number {",
        "planet phase shader", "PLANET_BILLBOARD_PHASE_SHADING_V1"
    )
    source = replace_one(source, CLASS_PROPERTY_OLD, CLASS_PROPERTY_NEW, "planet billboard state", "PLANET_BILLBOARD_TEXTURE_PIPELINE_V1")
    source = replace_one(source, CONSTRUCTOR_OLD, CONSTRUCTOR_NEW, "planet billboard creation and loader", "this.updatePlanetBillboards(frame)")
    source = replace_one(source, UPDATE_END_OLD, UPDATE_END_NEW, "per-frame planet billboard update", "PLANET_BILLBOARD_FRAME_TARGETS_V1")
    source = replace_one(source, HIDE_OLD, HIDE_NEW, "hide planet billboards", "for (const state of this.planetDiscs.values()) state.billboard.show = false")
    return source


def patch_app(source: str) -> str:
    if all(marker in source for marker in APP_MARKERS):
        return source

    # PLANET_APP_OLD_IMAGE_LOADER_REMOVED_V1
    # The billboard renderer now loads each map once. Remove the earlier App-level
    # HTMLImageElement loader so the same 8K maps are not decoded and retained twice.
    source = source.replace(APP_IMPORT_LINE_OLD, APP_IMPORT_LINE_NEW, 1)
    source = source.replace(APP_IMAGE_IMPORT_OLD, "", 1)
    loader_pattern = r"(?ms)^  // PLANET_TEXTURE_HTMLIMAGE_LOADER_V1\n.*?^  \}, \[\]\);\n"
    source, loader_count = re.subn(loader_pattern, "", source, count=1)
    if loader_count != 1:
        raise RuntimeError(
            "Preflight failed for old App-level planetary image loader: "
            f"expected one marked useEffect block, found {loader_count}. No files were changed."
        )
    source = remove_once(source, APP_TEXTURE_REFS_OLD, "old App-level planetary image refs")
    source = remove_once(source, APP_MATERIAL_OLD, "old App-level planetary ImageMaterialProperty block")
    source = replace_one(
        source, APP_UPDATE_OLD, APP_UPDATE_NEW,
        "planet targets passed to celestial disc renderer",
        "PLANET_BILLBOARD_FRAME_TARGETS_V1"
    )
    source = replace_one(
        source, APP_ELLIPSOID_OLD, APP_ELLIPSOID_NEW,
        "hide old white planet ellipsoids",
        "PLANET_ENTITY_SPHERES_HIDDEN_FOR_BILLBOARD_RENDER_V1"
    )
    if "PLANET_APP_OLD_IMAGE_LOADER_REMOVED_V1" not in source:
        source += "\n// PLANET_APP_OLD_IMAGE_LOADER_REMOVED_V1\n"
    return source


def self_test() -> None:
    for old, new, expected in [
        (FRAME_OLD, FRAME_NEW, "PlanetDiscTarget"),
        (PROJECTION_OLD, PROJECTION_NEW, "outputSize = DISC_SIZE"),
        (CLASS_PROPERTY_OLD, CLASS_PROPERTY_NEW, "PLANET_BILLBOARD_TEXTURE_PIPELINE_V1"),
        (CONSTRUCTOR_OLD, CONSTRUCTOR_NEW, "loadPlanetTexture"),
        (UPDATE_END_OLD, UPDATE_END_NEW, "updatePlanetBillboards(frame)"),
        (HIDE_OLD, HIDE_NEW, "state.billboard.show = false"),
    ]:
        out = replace_one(old, old, new, "fixture")
        if expected not in out:
            raise AssertionError(f"Missing patch output {expected}")
    fixture_effect = APP_TEXTURE_EFFECT_OLD.replace(
        "        if (currentViewer && !currentViewer.isDestroyed() && entity?.ellipsoid) {",
        "        // PLANET_TEXTURE_VIEWER_NULL_GUARD_V1\\n"
        "        if (currentViewer && !currentViewer.isDestroyed() && entity?.ellipsoid) {",
    )
    app_fixture = (
        APP_IMPORT_LINE_OLD + "\\n" + APP_IMAGE_IMPORT_OLD
        + APP_TEXTURE_REFS_OLD + fixture_effect + APP_MATERIAL_OLD
        + APP_UPDATE_OLD + APP_ELLIPSOID_OLD
    )
    app_result = patch_app(app_fixture)
    for marker in APP_MARKERS:
        if marker not in app_result:
            raise AssertionError(f"Missing App marker: {marker}")
    if "planetTextureImagesRef" in app_result or "PLANET_TEXTURES" in app_result:
        raise AssertionError("Obsolete App-level planetary loader was not removed.")
    if "ImageMaterialProperty" in app_result:
        raise AssertionError("Unused ImageMaterialProperty import was not removed.")
    if patch_app(app_result) != app_result:
        raise AssertionError("App patch is not idempotent.")
    print("Self-test passed: planet billboard setup, texture projection, phase shading, App cleanup/wiring, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Mercury to Neptune with the same canvas billboards as the working Moon.")
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Run tests without modifying the project")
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

    for marker in RENDERER_MARKERS:
        if marker not in renderer_updated:
            raise RuntimeError(f"Renderer post-check failed: {marker}. No files changed.")
    for marker in APP_MARKERS:
        if marker not in app_updated:
            raise RuntimeError(f"App post-check failed: {marker}. No files changed.")

    changed = []
    if renderer_updated != renderer_original:
        changed.append((renderer_path, renderer_updated))
    if app_updated != app_original:
        changed.append((app_path, app_updated))
    if not changed:
        print("Already applied: planetary billboards are active.")
        self_test()
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups = []
    for path, _ in changed:
        backup = path.with_name(f"{path.name}.bak-planet-billboard-{timestamp}")
        shutil.copy2(path, backup)
        backups.append(backup)
    for path, updated in changed:
        path.write_text(updated, encoding="utf-8")

    print(f"Project: {root}")
    for path, _ in changed:
        print(f"Updated: {path.relative_to(root)}")
    for backup in backups:
        print(f"Backup: {backup.name}")
    print("Planet textures now use the same BillboardCollection/canvas path as the working Moon.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
