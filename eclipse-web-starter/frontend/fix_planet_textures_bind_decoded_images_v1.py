
#!/usr/bin/env python3
# Bind the browser-decoded planetary images directly to Cesium ImageMaterialProperty.

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

MARKERS = (
    "PLANET_TEXTURE_HTMLIMAGE_BINDING_V1",
    "PLANET_TEXTURE_HTMLIMAGE_LOADER_V1",
    "PLANET_TEXTURE_HTMLIMAGE_ASSIGN_V1",
)

OLD_REFS = '''  // PLANET_TEXTURE_MATERIAL_CACHE_V1
  // Keep each ImageMaterialProperty stable across ephemeris refreshes.
  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});
  const planetTextureDiagnosticsStartedRef = useRef(false);
'''
NEW_REFS = '''  // PLANET_TEXTURE_HTMLIMAGE_BINDING_V1
  // Retain decoded image elements and stable Cesium materials for each planet.
  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});
  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});
  const planetTextureDiagnosticsStartedRef = useRef(false);
'''

OLD_EFFECT = '''  // PLANET_TEXTURE_LOAD_DIAGNOSTICS_V1
  useEffect(() => {
    if (planetTextureDiagnosticsStartedRef.current) return;
    planetTextureDiagnosticsStartedRef.current = true;

    for (const [bodyName, textureUrl] of Object.entries(PLANET_TEXTURES)) {
      const probe = new Image();
      probe.onload = () => {
        console.info(
          `[Planet textures] ${bodyName}: loaded ${probe.naturalWidth}x${probe.naturalHeight} from ${textureUrl}`,
        );
      };
      probe.onerror = () => {
        console.error(
          `[Planet textures] ${bodyName}: FAILED to load ${textureUrl}. Check filename, extension, and public/textures/planets path.`,
        );
      };
      probe.src = textureUrl;
    }
  }, []);
'''

NEW_EFFECT = '''  // PLANET_TEXTURE_HTMLIMAGE_LOADER_V1
  // Use one decoded HTMLImageElement both for diagnostics and for Cesium's
  // ImageMaterialProperty; do not make Cesium perform a separate URL load.
  useEffect(() => {
    if (planetTextureDiagnosticsStartedRef.current) return;
    planetTextureDiagnosticsStartedRef.current = true;

    for (const [bodyName, textureUrl] of Object.entries(PLANET_TEXTURES)) {
      const image = new Image();
      image.decoding = 'async';
      image.crossOrigin = 'anonymous';
      image.onload = () => {
        if (!image.naturalWidth || !image.naturalHeight) {
          console.error(`[Planet textures] ${bodyName}: decoded image has zero dimensions.`);
          return;
        }

        planetTextureImagesRef.current[bodyName] = image;
        const material = new ImageMaterialProperty({
          image,
          repeat: new Cartesian2(1, 1),
          color: Color.WHITE,
          transparent: false,
        });
        planetTextureMaterialsRef.current[bodyName] = material;

        const currentViewer = viewerRef.current;
        const entity = currentViewer?.entities.getById(`celestial-${bodyName.toLowerCase()}`);
        if (entity?.ellipsoid) {
          // PLANET_TEXTURE_HTMLIMAGE_ASSIGN_V1
          entity.ellipsoid.material = material;
          currentViewer.scene.requestRender();
          console.info(
            `[Planet textures] ${bodyName}: decoded ${image.naturalWidth}x${image.naturalHeight}; Cesium ImageMaterialProperty assigned to existing entity.`,
          );
        } else {
          console.info(
            `[Planet textures] ${bodyName}: decoded ${image.naturalWidth}x${image.naturalHeight}; cached for entity creation.`,
          );
        }
      };
      image.onerror = () => {
        console.error(
          `[Planet textures] ${bodyName}: FAILED to decode ${textureUrl}. Check the image file and public path.`,
        );
      };
      image.src = textureUrl;
    }
  }, []);
'''

OLD_MATERIAL = '''          const material = textureUrl
            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({
                image: textureUrl,
                repeat: new Cartesian2(1, 1),
              }))
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
'''

NEW_MATERIAL = '''          const loadedPlanetImage = planetTextureImagesRef.current[name];
          const material = textureUrl && loadedPlanetImage
            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({
                image: loadedPlanetImage,
                repeat: new Cartesian2(1, 1),
                color: Color.WHITE,
                transparent: false,
              }))
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
'''


def find_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "frontend/src/App.tsx").is_file():
            return root
        raise FileNotFoundError(f"frontend/src/App.tsx not found under {root}")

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
        if (candidate / "frontend/src/App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from project root, "
        "repository root, or frontend/."
    )


def replace_one(source: str, old: str, new: str, label: str, marker: str) -> str:
    if marker in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, found {count}. "
            "No file was modified."
        )
    return source.replace(old, new, 1)


def patch_app(source: str) -> str:
    if all(marker in source for marker in MARKERS):
        return source
    if "PLANET_TEXTURE_LOAD_DIAGNOSTICS_V1" not in source:
        raise RuntimeError(
            "The previous planetary texture diagnostic patch was not found. "
            "This installer expects that patch to be installed first."
        )

    source = replace_one(
        source, OLD_REFS, NEW_REFS,
        "decoded-image/material refs", MARKERS[0]
    )
    source = replace_one(
        source, OLD_EFFECT, NEW_EFFECT,
        "planet image loader", MARKERS[1]
    )
    source = replace_one(
        source, OLD_MATERIAL, NEW_MATERIAL,
        "planet material creation", MARKERS[2]
    )
    return source


def self_test() -> None:
    fixture = '''  // PLANET_TEXTURE_MATERIAL_CACHE_V1
  // Keep each ImageMaterialProperty stable across ephemeris refreshes.
  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});
  const planetTextureDiagnosticsStartedRef = useRef(false);

  // PLANET_TEXTURE_LOAD_DIAGNOSTICS_V1
  useEffect(() => {
    if (planetTextureDiagnosticsStartedRef.current) return;
    planetTextureDiagnosticsStartedRef.current = true;

    for (const [bodyName, textureUrl] of Object.entries(PLANET_TEXTURES)) {
      const probe = new Image();
      probe.onload = () => {
        console.info(
          `[Planet textures] ${bodyName}: loaded ${probe.naturalWidth}x${probe.naturalHeight} from ${textureUrl}`,
        );
      };
      probe.onerror = () => {
        console.error(
          `[Planet textures] ${bodyName}: FAILED to load ${textureUrl}. Check filename, extension, and public/textures/planets path.`,
        );
      };
      probe.src = textureUrl;
    }
  }, []);

          const material = textureUrl
            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({
                image: textureUrl,
                repeat: new Cartesian2(1, 1),
              }))
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
'''
    patched = patch_app(fixture)
    for marker in MARKERS:
        if marker not in patched:
            raise AssertionError(f"Missing marker {marker}")
    if "image,\n          repeat: new Cartesian2(1, 1)" not in patched:
        raise AssertionError("Decoded HTMLImageElement is not passed into ImageMaterialProperty.")
    if "entity.ellipsoid.material = material" not in patched:
        raise AssertionError("Existing entities are not assigned the decoded image material.")
    if patch_app(patched) != patched:
        raise AssertionError("Installer is not idempotent.")
    print("Self-test passed: decoded image binding, entity assignment, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Bind decoded planet images directly to Cesium.")
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Run without editing project files")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    original = app_path.read_text(encoding="utf-8")
    updated = patch_app(original)

    if updated == original:
        print("Already applied: decoded HTMLImageElement textures are active.")
        self_test()
        return 0

    for marker in MARKERS:
        if marker not in updated:
            raise RuntimeError(f"Post-patch validation failed: {marker}. No file changed.")

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-planet-htmlimage-{timestamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")
    print(f"Updated: {app_path}")
    print(f"Backup: {backup.name}")
    print("Cesium now receives the same decoded images verified by the browser loader.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
