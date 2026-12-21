#!/usr/bin/env python3
"""Stabilize Cesium planet image materials and add visible axial rotation.

This patch keeps the existing 3D EllipsoidGraphics planets, the existing
Moon/Sun billboard renderer, and the DE441 orbital positions. It deliberately
removes the duplicate HTMLImageElement -> ImageMaterialProperty loader and uses
one URL-backed ImageMaterialProperty per planet for the entire viewer lifetime.
That avoids replacing/restarting a planet's material on each DE441 refresh.

It also adds visual axial spin and validates the angular diameter used for the
small celestial proxy against the independently reported arcseconds value.

Run from repository root, eclipse-web-starter/, or frontend/:
  python3 fix_planet_textures_and_axial_rotation_v4.py --self-test
  python3 fix_planet_textures_and_axial_rotation_v4.py --dry-run
  python3 fix_planet_textures_and_axial_rotation_v4.py

A timestamped App.tsx backup is made before any modification.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

MARKER = "PLANET_TEXTURE_STABLE_URL_MATERIAL_AND_AXIAL_SPIN_V4"
MATERIAL_MARKER = "PLANET_STABLE_URL_MATERIAL_CACHE_V3"
ROTATION_REFS_MARKER = "PLANET_AXIAL_ROTATION_PROPERTIES_V2"
ROTATION_ASSIGN_MARKER = "PLANET_AXIAL_ROTATION_ASSIGNMENT_V2"
DIAGNOSTIC_MARKER = "PLANET_TEXTURE_URL_DIAGNOSTICS_V3"
ANGULAR_MARKER = "PLANET_ANGULAR_DIAMETER_ARCSEC_VALIDATION_V3"

ROTATION_CONFIG = '''// PLANET_AXIAL_ROTATION_CALLBACK_V2
// Visible demo spin periods in real seconds per revolution; negative = retrograde.
// This affects only each planet's visual orientation, never its DE441 position.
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

STABLE_MATERIAL_BLOCK = '''          const textureUrl = PLANET_TEXTURES[name];
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          // PLANET_STABLE_URL_MATERIAL_CACHE_V3
          // Keep the exact same URL-backed Cesium material for the lifetime of
          // the viewer. Recreating ImageMaterialProperty on every DE441 sample
          // can continually restart image loading before the texture is ready.
          const material = textureUrl
            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({
                image: textureUrl,
                repeat: new Cartesian2(1, 1),
                color: Color.WHITE,
                transparent: false,
              }))
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
          const entityId = `celestial-${name.toLowerCase()}`;
'''

ROTATION_ASSIGNMENT = '''
          // PLANET_AXIAL_ROTATION_ASSIGNMENT_V2
          // Animate the 3D ellipsoid's orientation only; the ECEF position buffer
          // remains exclusively controlled by the DE441 celestial-frame updater.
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

DIAGNOSTIC_EFFECT = '''  // PLANET_TEXTURE_URL_DIAGNOSTICS_V3
  // Probe each public texture URL once and report the decoded dimensions in
  // DevTools. The actual Cesium material uses the stable URL-backed property
  // below; this probe is diagnostic only and never mutates an entity.
  useEffect(() => {
    let active = true;
    for (const [bodyName, textureUrl] of Object.entries(PLANET_TEXTURES)) {
      if (bodyName === 'Sun' || bodyName === 'Moon') continue;
      const probe = new Image();
      probe.decoding = 'async';
      probe.onload = () => {
        if (active) {
          console.info(
            `[Planet texture check] ${bodyName}: OK ${probe.naturalWidth}x${probe.naturalHeight} (${textureUrl})`,
          );
        }
      };
      probe.onerror = () => {
        if (active) {
          console.error(
            `[Planet texture check] ${bodyName}: FAILED to load ${textureUrl}. Check the HTTP path and file.`,
          );
        }
      };
      probe.src = textureUrl;
    }
    return () => { active = false; };
  }, []);

'''

ANGULAR_OLD = '''            const angularRadius = CesiumMath.toRadians(
              clamp(bodyData.angular_diameter_deg * 0.5, 0, 89.9),
            );
            const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * bodyVisualDistance);
'''
ANGULAR_NEW = '''            // PLANET_ANGULAR_DIAMETER_ARCSEC_VALIDATION_V3
            // Prefer degrees when they agree with the independent arcseconds field.
            // If the backend ever sends inconsistent units, recover degrees from arcsec.
            const reportedDiameterDeg = bodyData.angular_diameter_deg;
            const reportedDiameterArcsec = bodyData.angular_diameter_arcsec;
            const arcsecDiameterDeg = Number.isFinite(reportedDiameterArcsec) && reportedDiameterArcsec > 0
              ? reportedDiameterArcsec / 3600
              : Number.NaN;
            const diameterFieldsDisagree = Number.isFinite(arcsecDiameterDeg) &&
              (!Number.isFinite(reportedDiameterDeg) || reportedDiameterDeg <= 0 ||
                Math.abs(reportedDiameterDeg - arcsecDiameterDeg) > Math.max(1e-7, arcsecDiameterDeg * 0.02));
            const safeDiameterDeg = diameterFieldsDisagree
              ? arcsecDiameterDeg
              : (Number.isFinite(reportedDiameterDeg) && reportedDiameterDeg > 0 ? reportedDiameterDeg : 0);
            const angularRadius = CesiumMath.toRadians(
              clamp(safeDiameterDeg * 0.5, 0, 89.9),
            );
            const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * bodyVisualDistance);
'''


def replace_one(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, found {count}. "
            "No files were changed."
        )
    return source.replace(old, new, 1)


def remove_marked_loader(source: str) -> str:
    # The previous versions loaded a second HTMLImageElement and assigned it
    # opportunistically. Remove that entire duplicate loader; keep one stable
    # ImageMaterialProperty cache for the actual Cesium material.
    pattern = r"(?ms)^  // PLANET_TEXTURE_HTMLIMAGE_LOADER_V1\n.*?^  \}, \[\]\);\n"
    updated, count = re.subn(pattern, "", source, count=1)
    if count != 1:
        raise RuntimeError(
            "Preflight failed for duplicate HTMLImageElement texture loader: "
            f"expected one marked useEffect block, found {count}. No files were changed."
        )
    return updated


def patch_app(source: str) -> str:
    if MARKER in source:
        return source

    required = (
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "  CallbackProperty,\n",
        "  Cartesian3,\n",
        "  Math as CesiumMath,\n",
        "  ImageMaterialProperty,\n",
        "  Quaternion,\n",
        "  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});",
        "  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});",
        "  const planetTextureDiagnosticsStartedRef = useRef(false);",
        "          const textureUrl = PLANET_TEXTURES[name];",
        "          const entityId = `celestial-${name.toLowerCase()}`;",
        ANGULAR_OLD,
        "const ASTRONOMICAL_RADII_KM: Record<string, number> = {",
    )
    missing = [token for token in required if token not in source]
    if missing:
        raise RuntimeError(
            "Preflight failed: App.tsx does not match the known planet renderer. "
            f"Missing {len(missing)} required anchors; no files were changed. "
            f"First missing anchor: {missing[0]!r}"
        )

    updated = source

    # Remove the old image element cache and diagnostics flag. Keep the
    # ImageMaterialProperty cache and turn it into the one authoritative cache.
    updated = replace_one(
        updated,
        "  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});\n",
        "",
        "old decoded HTMLImageElement ref",
    )
    updated = replace_one(
        updated,
        "  const planetTextureDiagnosticsStartedRef = useRef(false);\n",
        "",
        "old texture-loader started flag",
    )
    updated = remove_marked_loader(updated)

    # Insert spin configuration and stable rotation-property ref if this is the
    # older repository state. These checks also allow the earlier v2 patch.
    if "const PLANET_VISUAL_SPIN:" not in updated:
        updated = replace_one(
            updated,
            "const ASTRONOMICAL_RADII_KM: Record<string, number> = {",
            ROTATION_CONFIG + "\nconst ASTRONOMICAL_RADII_KM: Record<string, number> = {",
            "planet spin configuration anchor",
        )
    if ROTATION_REFS_MARKER not in updated:
        updated = replace_one(
            updated,
            "  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});\n",
            "  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});\n" + ROTATION_REFS,
            "planet rotation refs anchor",
        )

    # Replace either the original URL-per-refresh block or the earlier v2
    # decoded-image/fallback block. Locate the bounded material section safely.
    start_pattern = r"(?ms)^          const textureUrl = PLANET_TEXTURES\[name\];\n.*?^          const entityId = `celestial-\$\{name\.toLowerCase\(\)\}`;\n"
    matches = list(re.finditer(start_pattern, updated))
    if len(matches) != 1:
        raise RuntimeError(
            "Preflight failed for planetary material block: expected exactly one bounded block, "
            f"found {len(matches)}. No files were changed."
        )
    m = matches[0]
    updated = updated[:m.start()] + STABLE_MATERIAL_BLOCK + updated[m.end():]

    # Attach a one-time browser image probe for actionable diagnostics.
    if DIAGNOSTIC_MARKER not in updated:
        anchor = "  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});\n"
        updated = replace_one(updated, anchor, anchor + DIAGNOSTIC_EFFECT, "one-time texture URL diagnostics anchor")

    # Insert spin before the closing brace of the per-body loop. Do not bind
    # this to the exact wording/spacing of the Saturn ring comment: that text
    # has changed between local working copies and commits. Locate the Saturn
    # update statement, then find the outer 8-space closing brace of the loop
    # opened by `for (const [name, body] of Object.entries(sample.bodies))`.
    if ROTATION_ASSIGN_MARKER not in updated:
        loop_header = "for (const [name, body] of Object.entries(sample.bodies)) {"
        saturn_statement = "const saturn = sample.bodies.Saturn;"
        loop_starts = [m.start() for m in re.finditer(re.escape(loop_header), updated)]
        saturn_positions = [m.start() for m in re.finditer(re.escape(saturn_statement), updated)]
        if len(loop_starts) != 1 or len(saturn_positions) != 1:
            raise RuntimeError(
                "Preflight failed for planet-loop rotation insertion: expected one body loop "
                f"and one Saturn update statement, found {len(loop_starts)} and "
                f"{len(saturn_positions)}. No files were changed."
            )
        loop_start = loop_starts[0]
        saturn_at = saturn_positions[0]
        if loop_start >= saturn_at:
            raise RuntimeError(
                "Preflight failed: Saturn update appears before the planet body loop. "
                "No files were changed."
            )
        segment = updated[loop_start:saturn_at]
        # Outer body-loop closure is indented eight spaces. Nested if-block
        # closures have deeper indentation, so the last such line before the
        # separate Saturn ring update is the loop boundary.
        closing_braces = list(re.finditer(r"(?m)^        }[ \t]*$", segment))
        if not closing_braces:
            raise RuntimeError(
                "Preflight failed: could not locate the end of the planet body loop. "
                "No files were changed."
            )
        loop_close = closing_braces[-1]
        loop_body_before_close = segment[:loop_close.start()]
        if "entity.label = restoredLabel;" not in loop_body_before_close:
            raise RuntimeError(
                "Preflight failed: the located planet loop does not contain the expected "
                "entity/label restoration code. No files were changed."
            )
        insertion_at = loop_start + loop_close.start()
        updated = updated[:insertion_at] + ROTATION_ASSIGNMENT + updated[insertion_at:]

    # Guard apparent size against inconsistent deg/arcsec backend fields.
    updated = replace_one(updated, ANGULAR_OLD, ANGULAR_NEW, "angular diameter validation")

    if "image: textureUrl" not in updated or MATERIAL_MARKER not in updated:
        raise RuntimeError("Post-check failed: stable URL-backed planet material is missing.")
    if "probe.onerror" not in updated or DIAGNOSTIC_MARKER not in updated:
        raise RuntimeError("Post-check failed: texture URL diagnostics are missing.")
    if "entity.orientation = rotationProperty;" not in updated:
        raise RuntimeError("Post-check failed: planet axial rotation assignment is missing.")
    if ANGULAR_MARKER not in updated:
        raise RuntimeError("Post-check failed: angular-diameter validation is missing.")

    updated += f"\n// {MARKER}\n"
    return updated


def self_test() -> None:
    # Build small but structurally faithful App.tsx fixtures for both the
    # repository state and the earlier v2 patch, then run the full patcher.
    original_material = """          const textureUrl = PLANET_TEXTURES[name];
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          const material = textureUrl
            ? new ImageMaterialProperty({ image: textureUrl, repeat: new Cartesian2(1, 1) })
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
          const entityId = `celestial-${name.toLowerCase()}`;
"""
    v2_material = """          const textureUrl = PLANET_TEXTURES[name];
          const fallbackColor = name === 'Sun' ? '#ffd16a'
            : name === 'Moon' ? '#b9bdc2'
              : name === 'Saturn' ? '#d2bd8e'
                : '#c6ccd4';
          // PLANET_DECODED_TEXTURE_MATERIAL_REUSE_V2
          const decodedPlanetImage = planetTextureImagesRef.current[name];
          const material = textureUrl && decodedPlanetImage
            ? (planetTextureMaterialsRef.current[name] ??= new ImageMaterialProperty({ image: decodedPlanetImage }))
            : new ColorMaterialProperty(Color.fromCssColorString(fallbackColor) ?? Color.WHITE);
          const entityId = `celestial-${name.toLowerCase()}`;
"""
    loader = """  // PLANET_TEXTURE_HTMLIMAGE_LOADER_V1
  useEffect(() => {
    // fixture loader
  }, []);
"""
    common = "\n".join([
        "import { PLANET_TEXTURES, SATURN_RINGS_TEXTURE } from './celestial-textures';",
        "import {",
        "  CallbackProperty,",
        "  Cartesian3,",
        "  Math as CesiumMath,",
        "  ImageMaterialProperty,",
        "  JulianDate,",
        "  Quaternion,",
        "} from 'cesium';",
        "function Fixture() {",
        "  const planetTextureImagesRef = useRef<Record<string, HTMLImageElement>>({});",
        "  const planetTextureMaterialsRef = useRef<Record<string, ImageMaterialProperty>>({});",
        "  const planetTextureDiagnosticsStartedRef = useRef(false);",
        loader.rstrip("\n"),
        "const ASTRONOMICAL_RADII_KM: Record<string, number> = {",
        "  Mercury: 2439.7,",
        "};",
        "  for (const [name, body] of Object.entries(sample.bodies)) {",
    ])
    tail = """          if (!entity.label) {
            const restoredLabel = new LabelGraphics();
            entity.label = restoredLabel;
          }
        }

        // Saturn's ring billboard has real metre dimensions and the projected
"""
    for name, material in (("original", original_material), ("v2", v2_material)):
        fixture = common + "\n" + material + tail + "        const saturn = sample.bodies.Saturn;\n" + ANGULAR_OLD
        patched = patch_app(fixture)
        assert MARKER in patched, f"{name} fixture marker missing"
        assert MATERIAL_MARKER in patched and "image: textureUrl" in patched
        assert DIAGNOSTIC_MARKER in patched and "probe.onerror" in patched
        assert ROTATION_ASSIGN_MARKER in patched and "entity.orientation = rotationProperty;" in patched
        assert ANGULAR_MARKER in patched
        assert "planetTextureImagesRef" not in patched
        assert "planetTextureDiagnosticsStartedRef" not in patched
        assert patch_app(patched) == patched, f"{name} fixture is not idempotent"

    # The V3 failure came from coupling insertion to one exact Saturn comment.
    # Exercise multiple valid comment variants and optional blank-line spacing.
    comment_variants = (
        "        // Saturn's ring billboard has real metre dimensions and the projected\n",
        "        // Saturn's ring billboard was refactored in this local checkout.\n",
        "        // Update Saturn rings independently.\n\n",
    )
    for comment in comment_variants:
        fixture = common + "\n" + original_material + tail.replace(
            "        // Saturn's ring billboard has real metre dimensions and the projected\n", comment
        ) + "        const saturn = sample.bodies.Saturn;\n" + ANGULAR_OLD
        patched = patch_app(fixture)
        assert ROTATION_ASSIGN_MARKER in patched
        assert patched.index(ROTATION_ASSIGN_MARKER) < patched.index("const saturn = sample.bodies.Saturn;")
    print("Self-test passed: original/v2 fixtures, stable URL materials, duplicate-loader removal, diagnostics, angular-size guard, rotation insertion resilient to Saturn-comment changes, idempotency.")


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test without modifying project files")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    original = app_path.read_text(encoding="utf-8")
    updated = patch_app(original)

    if updated == original:
        print("Already applied: stable URL-backed planet materials and axial rotation are active.")
        self_test()
        return 0

    if args.dry_run:
        print(f"DRY RUN OK: {app_path}")
        print("Planned changes: stable URL-backed material cache; remove duplicate loader; texture URL diagnostics; visible axial spin; angular-size consistency guard.")
        self_test()
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-planet-textures-spin-v4-{timestamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")

    print(f"Updated: {app_path}")
    print(f"Backup: {backup.name}")
    print("Installed stable Cesium URL materials for planets; removed the duplicate image-loader race.")
    print("Added browser texture-load diagnostics, visual axial rotation, and angular-diameter consistency validation.")
    print("Rotation insertion used the planet-loop boundary, not the wording of the Saturn ring comment.")
    self_test()
    print("Next: npm run build, then inspect browser DevTools for '[Planet texture check]' messages.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
