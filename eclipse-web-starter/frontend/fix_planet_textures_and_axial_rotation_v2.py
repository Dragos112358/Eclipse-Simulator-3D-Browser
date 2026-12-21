#!/usr/bin/env python3
"""Repair planetary texture persistence and add visible axial spin in the Cesium frontend.

This patch deliberately keeps the existing 3D EllipsoidGraphics planets. It does
NOT replace them with billboards and does NOT touch the Moon/Sun billboard renderer.

What it fixes:
- Reuses the decoded HTMLImageElement/ImageMaterialProperty for each planet.
- Prevents each DE441 refresh from replacing a decoded texture with a fresh URL
  material (the likely cause of the white planetary spheres).
- Adds a stable Cesium CallbackProperty orientation to each planet so its 3D
  ellipsoid rotates continuously around its visual local spin axis.
- Keeps the astronomical orbital positions and DE441 calculations unchanged.

The rotation periods below are visual demo periods in real seconds, not the
physical sidereal periods. This makes rotation visible even while the simulator
clock is paused. Negative periods indicate retrograde visual rotation.

Run from the repository root, eclipse-web-starter/, or frontend/:
    python3 fix_planet_textures_and_axial_rotation_v2.py --self-test
    python3 fix_planet_textures_and_axial_rotation_v2.py

A timestamped App.tsx backup is created before modification.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

MARKER = "PLANET_TEXTURE_PERSISTENT_MATERIAL_AND_AXIAL_SPIN_V2"
REF_MARKER = "PLANET_AXIAL_ROTATION_PROPERTIES_V2"
ROTATION_BLOCK_MARKER = "PLANET_AXIAL_ROTATION_ASSIGNMENT_V2"
MATERIAL_BLOCK_MARKER = "PLANET_DECODED_TEXTURE_MATERIAL_REUSE_V2"

# One visible 360-degree spin per this many real-time seconds. Venus and Uranus
# are negative to make their visual spin retrograde. Adjust these values freely.
ROTATION_CONFIG = '''// PLANET_AXIAL_ROTATION_CALLBACK_V2
// Visual spin periods (wall-clock seconds per revolution); negative = retrograde.
// Axial tilts are approximate visual values. This animation does not alter DE441 positions.
const PLANET_VISUAL_SPIN: Record<string, { periodSeconds: number; axialTiltDeg: number }> = {
  Mercury: { periodSeconds: 58, axialTiltDeg: 0.03 },
  Venus: { periodSeconds: -92, axialTiltDeg: 177.36 },
  Mars: { periodSeconds: 48, axialTiltDeg: 25.19 },
  Jupiter: { periodSeconds: 22, axialTiltDeg: 3.13 },
  Saturn: { periodSeconds: 24, axialTiltDeg: 26.73 },
  Uranus: { periodSeconds: -30, axialTiltDeg: 97.77 },
  Neptune: { periodSeconds: 29, axialTiltDeg: 28.32 },
};
'''

ROTATION_REFS = '''  // PLANET_AXIAL_ROTATION_PROPERTIES_V2
  // Keep the CallbackProperty objects stable across DE441 refreshes.
  const planetRotationPropertiesRef = useRef<Record<string, CallbackProperty>>({});
'''

MATERIAL_BLOCK = '''          const textureUrl = PLANET_TEXTURES[name];
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          // PLANET_DECODED_TEXTURE_MATERIAL_REUSE_V2
          // Use the already-decoded image and a stable material instance. Do not
          // replace it with a new URL-backed material on every ephemeris refresh.
          const decodedPlanetImage = planetTextureImagesRef.current[name];
          const material = textureUrl && decodedPlanetImage
            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({
                image: decodedPlanetImage,
                repeat: new Cartesian2(1, 1),
                color: Color.WHITE,
                transparent: false,
              }))
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
'''

ROTATION_ASSIGNMENT = '''
          // PLANET_AXIAL_ROTATION_ASSIGNMENT_V2
          // A separate orientation animates the textured 3D sphere; its DE441
          // position remains controlled exclusively by celestialRenderPositionsRef.
          const spinConfig = PLANET_VISUAL_SPIN[name];
          if (spinConfig && Number.isFinite(spinConfig.periodSeconds) && spinConfig.periodSeconds !== 0) {
            let rotationProperty = planetRotationPropertiesRef.current[name];
            if (!rotationProperty) {
              rotationProperty = new CallbackProperty(() => {
                const angle = ((performance.now() / 1000) / spinConfig.periodSeconds) * Math.PI * 2;
                const axialTilt = Quaternion.fromAxisAngle(
                  Cartesian3.UNIT_X,
                  CesiumMath.toRadians(spinConfig.axialTiltDeg),
                );
                const spin = Quaternion.fromAxisAngle(Cartesian3.UNIT_Z, angle);
                return Quaternion.multiply(axialTilt, spin, new Quaternion());
              }, false);
              planetRotationPropertiesRef.current[name] = rotationProperty;
            }
            if (entity.orientation !== rotationProperty) {
              entity.orientation = rotationProperty;
            }
          }
'''


def find_root(explicit: str | None = None) -> Path:
    required = Path("frontend/src/App.tsx")
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / required).is_file():
            return root
        raise FileNotFoundError(f"frontend/src/App.tsx not found under {root}")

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
        if (candidate / required).is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from repository root, "
        "eclipse-web-starter/, or frontend/."
    )


def replace_exactly_one(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {description}: expected exactly one matching block, "
            f"found {count}. No files were changed."
        )
    return source.replace(old, new, 1)


def patch_app(source: str) -> str:
    if MARKER in source:
        return source

    # Verify the expected existing implementation before touching any source.
    required_tokens = (
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "  CallbackProperty,\n",
        "  Cartesian3,\n",
        "  Math as CesiumMath,\n",
        "  ImageMaterialProperty,\n",
        "  JulianDate,\n",
        "  Quaternion,\n",
        "  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});",
        "  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});",
        "  const planetTextureDiagnosticsStartedRef = useRef(false);",
        "          const textureUrl = PLANET_TEXTURES[name];",
        "          const material = textureUrl\n            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })\n            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);",
        "          const entityId = `celestial-${name.toLowerCase()}`;",
        "          // Restore a missing label once. Do not recreate its Property objects\n",
    )
    missing = [token for token in required_tokens if token not in source]
    if missing:
        raise RuntimeError(
            "Preflight failed: App.tsx does not match the expected planetary renderer. "
            f"Missing {len(missing)} required anchors; no files were changed. "
            f"First missing anchor: {missing[0]!r}"
        )

    updated = source

    # Insert spin configuration near the other astronomical display constants.
    if "PLANET_VISUAL_SPIN_PERIOD_SECONDS" not in updated:
        anchor = "const ASTRONOMICAL_RADII_KM: Record<string, number> = {"
        updated = replace_exactly_one(updated, anchor, ROTATION_CONFIG + "\n" + anchor,
                                      "planet spin configuration anchor")

    # Retain a stable map of CallbackProperty objects beside the existing texture refs.
    if REF_MARKER not in updated:
        anchor = "  const planetTextureDiagnosticsStartedRef = useRef(false);\n"
        updated = replace_exactly_one(updated, anchor, anchor + ROTATION_REFS,
                                      "planet texture refs anchor")

    # Replace the URL-backed material creation with decoded-image reuse.
    if MATERIAL_BLOCK_MARKER not in updated:
        old = (
            "          const textureUrl = PLANET_TEXTURES[name];\n"
            "          const fallbackColor = name === 'Sun' ? '#ffd16a'\n"
            "            : name === 'Moon' ? '#b9bdc2'\n"
            "              : name === 'Saturn' ? '#d2bd8e'\n"
            "                : '#c6ccd4';\n"
            "          const material = textureUrl\n"
            "            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })\n"
            "            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);\n"
        )
        updated = replace_exactly_one(updated, old, MATERIAL_BLOCK,
                                      "URL-backed planetary material block")

    # Attach the visual spin property once per planet after entity/label restoration.
    if ROTATION_BLOCK_MARKER not in updated:
        anchor = (
            "          if (!entity.label) {\n"
            "            const restoredLabel = new LabelGraphics();\n"
        )
        # Put rotation after the whole label-restoration block, before the Saturn-ring code.
        end_anchor = (
            "            entity.label = restoredLabel;\n"
            "          }\n"
            "        }\n\n"
            "        // Saturn's ring billboard has real metre dimensions and the projected\n"
        )
        if updated.count(end_anchor) != 1:
            raise RuntimeError(
                "Preflight failed for planetary orientation insertion: expected exactly "
                f"one post-label anchor, found {updated.count(end_anchor)}. No files were changed."
            )
        updated = updated.replace(
            end_anchor,
            "            entity.label = restoredLabel;\n"
            "          }\n"
            + ROTATION_ASSIGNMENT
            + "        }\n\n"
            "        // Saturn's ring billboard has real metre dimensions and the projected\n",
            1,
        )

    if "entity.orientation = rotationProperty;" not in updated:
        raise RuntimeError("Post-check failed: planetary orientation assignment is missing.")
    if "image: decodedPlanetImage" not in updated:
        raise RuntimeError("Post-check failed: decoded texture reuse is missing.")

    # Add a completion marker so repeated runs are safely idempotent.
    updated += f"\n// {MARKER}\n"
    return updated


def self_test() -> None:
    fixture = "\n".join([
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "import {",
        "  CallbackProperty,",
        "  Cartesian3,",
        "  Math as CesiumMath,",
        "  ImageMaterialProperty,",
        "  JulianDate,",
        "  Quaternion,",
        "} from 'cesium';",
        "const ASTRONOMICAL_RADII_KM: Record<string, number> = {",
        "  Sun: 696340,",
        "};",
        "function Fixture() {",
        "  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});",
        "  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});",
        "  const planetTextureDiagnosticsStartedRef = useRef(false);",
        "  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});",
        "  for (const [name, body] of Object.entries(sample.bodies)) {",
        "          const textureUrl = PLANET_TEXTURES[name];",
        "          const fallbackColor = name === 'Sun' ? '#ffd16a'",
        "            : name === 'Moon' ? '#b9bdc2'",
        "              : name === 'Saturn' ? '#d2bd8e'",
        "                : '#c6ccd4';",
        "          const material = textureUrl",
        "            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })",
        "            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);",
        "          const entityId = `celestial-${name.toLowerCase()}`;",
        "          // Restore a missing label once. Do not recreate its Property objects",
        "          if (!entity.label) {",
        "            const restoredLabel = new LabelGraphics();",
        "            entity.label = restoredLabel;",
        "          }",
        "        }",
        "",
        "        // Saturn's ring billboard has real metre dimensions and the projected",
        "        const saturn = sample.bodies.Saturn;",
        "}",
    ])
    first = patch_app(fixture)
    assert MATERIAL_BLOCK_MARKER in first
    assert ROTATION_BLOCK_MARKER in first
    assert "image: decodedPlanetImage" in first
    assert "Quaternion.fromAxisAngle(Cartesian3.UNIT_Z, angle)" in first
    assert "Quaternion.multiply(axialTilt, spin, new Quaternion())" in first
    assert patch_app(first) == first
    print("Self-test passed: decoded texture reuse, stable materials, axial spin, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test without changing project files")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview without changing project files")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    texture_dir = root / "frontend/public/textures/planets"
    required_textures = (
        "Mercury.jpg", "Venus.jpg", "Mars.jpg", "Jupiter.jpg",
        "Saturn.jpg", "Uranus.jpg", "Neptune.jpg",
    )
    missing_textures = [name for name in required_textures if not (texture_dir / name).is_file()]
    if missing_textures:
        raise FileNotFoundError(
            "Planet texture files are missing from frontend/public/textures/planets: "
            + ", ".join(missing_textures)
            + ". No source files were changed."
        )
    original = app_path.read_text(encoding="utf-8")
    updated = patch_app(original)

    if updated == original:
        print("Already applied: persistent planet textures and axial spin are active.")
        self_test()
        return 0

    if args.dry_run:
        print(f"DRY RUN OK: would update {app_path}")
        print(f"Original size: {len(original)} chars; patched size: {len(updated)} chars")
        self_test()
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-planet-textures-rotation-{timestamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")

    print(f"Project: {root}")
    print(f"Updated: {app_path.relative_to(root)}")
    print(f"Backup: {backup.name}")
    print("Planet textures now reuse decoded image materials instead of replacing them on each DE441 refresh.")
    print("3D planetary ellipsoids now rotate continuously around their visual axial axis.")
    print("The Moon/Sun billboard renderer and DE441 orbital positions were not changed.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
