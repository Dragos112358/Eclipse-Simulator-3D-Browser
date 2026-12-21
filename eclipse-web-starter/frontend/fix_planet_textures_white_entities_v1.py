#!/usr/bin/env python3
# Fix white planetary spheres when local texture files already exist.
# Adds stable material caching, refreshes the material on existing Cesium
# entities, and logs whether each configured local texture can be decoded.

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

MARKERS = (
    "PLANET_TEXTURE_MATERIAL_CACHE_V1",
    "PLANET_TEXTURE_EXISTING_ENTITY_MATERIAL_REFRESH_V1",
    "PLANET_TEXTURE_LOAD_DIAGNOSTICS_V1",
)


def find_root(explicit: str | None = None) -> Path:
    required = Path("frontend/src/App.tsx")
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / required).is_file():
            return root
        raise FileNotFoundError(f"Could not find frontend/src/App.tsx under {root}")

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
        if (candidate / required).is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from the project root, "
        "repository root, or frontend/ folder."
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

    old_refs = '''  const celestialRenderPositionsRef = useRef<Record<string, Cartesian3>>({});
  const celestialRenderRadiiRef = useRef<Record<string, Cartesian3>>({});
  // CELESTIAL_SINGLE_RENDER_WRITER_V5 · one frame snapshot for camera aim and body geometry.
'''
    new_refs = '''  const celestialRenderPositionsRef = useRef<Record<string, Cartesian3>>({});
  const celestialRenderRadiiRef = useRef<Record<string, Cartesian3>>({});
  // PLANET_TEXTURE_MATERIAL_CACHE_V1
  // Keep each ImageMaterialProperty stable across ephemeris refreshes.
  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});
  const planetTextureDiagnosticsStartedRef = useRef(false);
  // CELESTIAL_SINGLE_RENDER_WRITER_V5 · one frame snapshot for camera aim and body geometry.
'''
    source = replace_one(
        source, old_refs, new_refs,
        "planet material cache refs", "PLANET_TEXTURE_MATERIAL_CACHE_V1"
    )

    old_probe_anchor = '''  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});
  // SOLAR_ECLIPSE_SHADOW_CONES_V1
'''
    new_probe_anchor = '''  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});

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

  // SOLAR_ECLIPSE_SHADOW_CONES_V1
'''
    source = replace_one(
        source, old_probe_anchor, new_probe_anchor,
        "planet texture diagnostics effect", "PLANET_TEXTURE_LOAD_DIAGNOSTICS_V1"
    )

    old_material = '''          const material = textureUrl
            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
'''
    new_material = '''          const material = textureUrl
            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({
                image: textureUrl,
                repeat: new Cartesian2(1, 1),
              }))
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
'''
    source = replace_one(
        source, old_material, new_material,
        "cached planet ImageMaterialProperty", "PLANET_TEXTURE_MATERIAL_CACHE_V1"
    )

    old_existing = '''            if (entity.ellipsoid && !(entity.ellipsoid.radii instanceof CallbackProperty)) {
              entity.ellipsoid.radii = makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name);
            }
            entity.show = true;
'''
    new_existing = '''            if (entity.ellipsoid) {
              if (!(entity.ellipsoid.radii instanceof CallbackProperty)) {
                entity.ellipsoid.radii = makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name);
              }
              // PLANET_TEXTURE_EXISTING_ENTITY_MATERIAL_REFRESH_V1
              // The old code only set material on creation, leaving already-existing
              // white/color-only spheres unchanged after a texture install or HMR.
              if (entity.ellipsoid.material !== material) {
                entity.ellipsoid.material = material;
              }
            } else {
              // Restore the textured ellipsoid if an older hot-reloaded entity lost it.
              entity.ellipsoid = {
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
                show: name !== 'Sun' && name !== 'Moon',
              };
            }
            entity.show = true;
'''
    source = replace_one(
        source, old_existing, new_existing,
        "existing planetary entity material refresh",
        "PLANET_TEXTURE_EXISTING_ENTITY_MATERIAL_REFRESH_V1"
    )
    return source


def self_test() -> None:
    fixture = '''  const celestialRenderPositionsRef = useRef<Record<string, Cartesian3>>({});
  const celestialRenderRadiiRef = useRef<Record<string, Cartesian3>>({});
  // CELESTIAL_SINGLE_RENDER_WRITER_V5 · one frame snapshot for camera aim and body geometry.
  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});
  // SOLAR_ECLIPSE_SHADOW_CONES_V1
          const material = textureUrl
            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
            if (entity.ellipsoid && !(entity.ellipsoid.radii instanceof CallbackProperty)) {
              entity.ellipsoid.radii = makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name);
            }
            entity.show = true;
'''
    result = patch_app(fixture)
    for marker in MARKERS:
        if marker not in result:
            raise AssertionError(f"Missing patch marker: {marker}")
    if patch_app(result) != result:
        raise AssertionError("Installer is not idempotent.")
    if "entity.ellipsoid.material = material" not in result:
        raise AssertionError("Existing entities are not assigned the texture material.")
    print("Self-test passed: cache insertion, existing-entity material refresh, texture diagnostics, idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Repair Cesium's existing planetary texture materials.")
    parser.add_argument("--root", help="Optional eclipse-web-starter root")
    parser.add_argument("--self-test", action="store_true", help="Run tests without modifying the project")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    original = app_path.read_text(encoding="utf-8")
    updated = patch_app(original)

    for marker in MARKERS:
        if marker not in updated:
            raise RuntimeError(f"Post-patch check failed: {marker}. No file was modified.")

    if updated == original:
        print("Already applied: App.tsx already contains the planetary material fix.")
        self_test()
        return 0

    if updated.count("entity.ellipsoid.material = material") != 1:
        raise RuntimeError("Unexpected count for the material refresh assignment. No file was modified.")

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-planet-material-fix-{timestamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")

    print(f"Updated: {app_path}")
    print(f"Backup: {backup.name}")
    print("Added cached planet image materials, existing-entity refresh, and browser texture-load diagnostics.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
