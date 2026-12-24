#!/usr/bin/env python3
"""Fix invisible diamond-ring flash and Bailey beads (V38).

Run from the frontend folder:
    python3 fix_contact_lights_unmask_and_scale_v38.py --self-test
    python3 fix_contact_lights_unmask_and_scale_v38.py --dry-run
    python3 fix_contact_lights_unmask_and_scale_v38.py

Requires the V37 screen-space contact-light implementation. This patch removes
its destructive solar/lunar compositing mask, which erased the lights at C2/C3,
and strengthens the screen-space light sizing. It does not modify the V36
Moon/corona compositor, celestial-disc-renderer.ts, eclipse thresholds, or camera FOV.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "eclipse-optical-effects.ts"
MARKER = "ECLIPSE_CONTACT_LIGHTS_UNMASKED_V38"

MASK_BLOCK = r'''    // Keep the light inside the actual solar photosphere and erase the part
    // covered by the black Moon. This leaves bright pearls attached to the
    // visible contact edge without painting over the lunar silhouette or sky.
    context.globalCompositeOperation = 'destination-in';
    context.beginPath();
    context.ellipse(sunCenter.x, sunCenter.y, sunRadiusX, sunRadiusY, 0, 0, PI * 2);
    context.fillStyle = '#FFFFFF';
    context.fill();

    context.globalCompositeOperation = 'destination-out';
    context.beginPath();
    context.ellipse(moonCenter.x, moonCenter.y, moonRadiusX, moonRadiusY, 0, 0, PI * 2);
    context.fillStyle = '#000000';
    context.fill();
    context.globalCompositeOperation = 'source-over';'''

MASK_REPLACEMENT = r'''    // Do NOT clip these lights to the thin remaining solar crescent.
    // At C2/C3 that crescent can be only a few pixels wide; destination-in
    // followed by destination-out would erase almost the entire flash/beads.
    // The light sources are deliberately allowed to bloom a little over the
    // black lunar limb, matching the optical flare in real eclipse photographs.
    context.globalCompositeOperation = 'source-over';'''

PROJECTED_CENTRES_OLD = r'''    const camera = this.viewer.scene.camera;
    const sunCenter = projectDirectionToOverlay(cameraToSun, camera, this.viewer, cssWidth, cssHeight);
    const moonCenter = projectDirectionToOverlay(cameraToMoon, camera, this.viewer, cssWidth, cssHeight);
    if (!sunCenter || !moonCenter) {
      this.clearContactLightsOverlay();
      return;
    }

    const bufferWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);'''
PROJECTED_CENTRES_NEW = r'''    const camera = this.viewer.scene.camera;
    const bufferWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);'''

SUN_RADIUS_OLD = r'''    const sunRadiusX = focal * Math.tan(sunAngularRadius) * scaleX;
    const sunRadiusY = focal * Math.tan(sunAngularRadius) * scaleY;
    const lunarRadius = Math.max(1, Math.min(moonRadiusX, moonRadiusY));'''
SUN_RADIUS_NEW = r'''    const lunarRadius = Math.max(1, Math.min(moonRadiusX, moonRadiusY));'''

DIAMOND_OLD = r'''  const outer = Math.max(12, lunarRadius * 0.34);
  context.save();'''
DIAMOND_NEW = r'''  const size = Math.max(lunarRadius, 100);
  const outer = size * 0.4;
  context.save();'''
RAY_LENGTH_OLD = "  const rayLength = lunarRadius * 0.53;\n  const rayWidth = Math.max(1.25, lunarRadius * 0.008);"
RAY_LENGTH_NEW = "  const rayLength = size * 0.7;\n  const rayWidth = Math.max(1.5, size * 0.012);"
RAY_SECONDARY_OLD = "    const length = principal ? rayLength : lunarRadius * 0.23;"
RAY_SECONDARY_NEW = "    const length = principal ? rayLength : size * 0.3;"
DIAMOND_CORE_OLD = "  const coreRadius = Math.max(3, lunarRadius * 0.045);"
DIAMOND_CORE_NEW = "  const coreRadius = Math.max(3, size * 0.035);"

BEAD_OLD = r'''  const glowRadius = Math.max(8, lunarRadius * (0.105 + (index % 2) * 0.012));
  const coreRadius = Math.max(2.5, lunarRadius * (0.025 + (index % 3) * 0.003));'''
BEAD_NEW = r'''  const size = Math.max(lunarRadius, 100);
  // Keep the six beads individually readable rather than merging into one glow.
  const glowRadius = size * (0.075 + (index % 2) * 0.008);
  const coreRadius = Math.max(2.5, size * (0.022 + (index % 3) * 0.002));'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching block, found {count}.")
    return source.replace(old, new, 1)


def patch(source: str) -> str:
    if MARKER in source:
        return source
    required = [
        "ECLIPSE_CONTACT_LIGHTS_SCREEN_SPACE_V37",
        "private drawContactLightsOverlay(",
        "function drawDiamondContactFlash(",
        "function drawBaileyContactBead(",
        "const DIAMOND_START_COVERAGE = 0.997;",
        "const BEADS_START_COVERAGE = 0.99925;",
        MASK_BLOCK,
        PROJECTED_CENTRES_OLD,
        SUN_RADIUS_OLD,
        DIAMOND_OLD,
        RAY_LENGTH_OLD,
        RAY_SECONDARY_OLD,
        DIAMOND_CORE_OLD,
        BEAD_OLD,
    ]
    missing = [item[:90].replace("\n", " ") for item in required if item not in source]
    if missing:
        raise RuntimeError(
            "The source is not the expected V37 optical-effects file. Missing: " + "; ".join(missing)
        )

    source = replace_once(source, MASK_BLOCK, MASK_REPLACEMENT, "Destructive solar/lunar light mask")
    source = replace_once(source, PROJECTED_CENTRES_OLD, PROJECTED_CENTRES_NEW, "Unused centre projections")
    source = replace_once(source, SUN_RADIUS_OLD, SUN_RADIUS_NEW, "Unused solar radius projections")
    source = replace_once(source, DIAMOND_OLD, DIAMOND_NEW, "Diamond halo sizing")
    source = replace_once(source, RAY_LENGTH_OLD, RAY_LENGTH_NEW, "Diamond diffraction rays")
    source = replace_once(source, RAY_SECONDARY_OLD, RAY_SECONDARY_NEW, "Diamond secondary rays")
    source = replace_once(source, DIAMOND_CORE_OLD, DIAMOND_CORE_NEW, "Diamond core sizing")
    source = replace_once(source, BEAD_OLD, BEAD_NEW, "Bailey bead sizing")

    source = replace_once(
        source,
        "// ECLIPSE_CONTACT_LIGHTS_SCREEN_SPACE_V37\n// ECLIPSE_CONTACT_LIGHTS_ON_LUNAR_LIMB_V27",
        "// ECLIPSE_CONTACT_LIGHTS_SCREEN_SPACE_V37\n// " + MARKER + "\n// ECLIPSE_CONTACT_LIGHTS_ON_LUNAR_LIMB_V27",
        "V38 version marker",
    )

    # Guard against the exact V37 failure mode returning in the patched method.
    method_start = source.index("  private drawContactLightsOverlay(")
    method_end = source.index("  private clearContactLightsOverlay(", method_start)
    method = source[method_start:method_end]
    if "globalCompositeOperation = 'destination-in'" in method or "globalCompositeOperation = 'destination-out'" in method:
        raise RuntimeError("Contact-light overlay still contains a destructive compositing mask.")
    if "sunCenter" in method or "moonCenter" in method or "sunRadiusX" in method or "sunRadiusY" in method:
        raise RuntimeError("Unused solar/moon mask variables remain in the contact-light method.")
    return source


def self_test() -> int:
    fixture = "\n".join([
        "const DIAMOND_START_COVERAGE = 0.997;",
        "const BEADS_START_COVERAGE = 0.99925;",
        "// ECLIPSE_CONTACT_LIGHTS_SCREEN_SPACE_V37",
        "// ECLIPSE_CONTACT_LIGHTS_ON_LUNAR_LIMB_V27",
        "function drawDiamondContactFlash( {",
        "  const outer = Math.max(12, lunarRadius * 0.34);\n  context.save();",
        "  const rayLength = lunarRadius * 0.53;\n  const rayWidth = Math.max(1.25, lunarRadius * 0.008);",
        "    const length = principal ? rayLength : lunarRadius * 0.23;",
        "  const coreRadius = Math.max(3, lunarRadius * 0.045);",
        "function drawBaileyContactBead( {",
        "  const glowRadius = Math.max(8, lunarRadius * (0.105 + (index % 2) * 0.012));\n  const coreRadius = Math.max(2.5, lunarRadius * (0.025 + (index % 3) * 0.003));",
        "  private drawContactLightsOverlay(\n",
        PROJECTED_CENTRES_OLD,
        SUN_RADIUS_OLD,
        MASK_BLOCK,
        "  private clearContactLightsOverlay(\n",
    ])
    # The self-test's structural fixture includes all exact replacement anchors.
    try:
        result = patch(fixture)
    except Exception as exc:
        print(f"SELF-TEST FAILED: {exc}", file=sys.stderr)
        return 1
    checks = {
        "V38 marker": MARKER in result,
        "destructive mask removed": "globalCompositeOperation = 'destination-in'" not in result and "globalCompositeOperation = 'destination-out'" not in result,
        "unused mask projections removed": "sunCenter" not in result and "moonCenter" not in result,
        "diamond minimum size": "const size = Math.max(lunarRadius, 100);" in result,
        "Bailey beads minimum size": "const glowRadius = size * (0.075 + (index % 2) * 0.008);" in result,
        "physical activation thresholds preserved": "DIAMOND_START_COVERAGE = 0.997" in result and "BEADS_START_COVERAGE = 0.99925" in result,
    }
    failed = [name for name, ok in checks.items() if not ok]
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}: {name}")
    if failed:
        print("SELF-TEST FAILED: " + ", ".join(failed), file=sys.stderr)
        return 1
    print("SELF-TEST PASSED")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix the diamond-ring flash and Bailey beads (V38).")
    parser.add_argument("--self-test", action="store_true", help="Run offline structural tests.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview without changing project files.")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    if not TARGET.exists():
        print(f"ERROR: Nu găsesc fișierul: {TARGET}", file=sys.stderr)
        print("Rulează scriptul din folderul frontend în care există src/eclipse-optical-effects.ts.", file=sys.stderr)
        return 2

    original = TARGET.read_text(encoding="utf-8-sig")
    try:
        updated = patch(original)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Nu am modificat niciun fișier. Verifică dacă V37 este instalat.", file=sys.stderr)
        return 2

    if updated == original:
        print("V38 este deja aplicat. Nu este necesară nicio modificare.")
        return 0

    print("V38 va modifica un singur fișier:")
    print(f"  {TARGET}")
    print("Schimbări:")
    print("  - elimină masca destination-in / destination-out care ștergea flash-ul și mărgelele;")
    print("  - elimină coordonatele Soare/Lună devenite nefolosite;")
    print("  - mărește raza minimă a diamantului și definește mai clar cele 6 mărgele;")
    print("  - păstrează pragurile de 99.7% și 99.925%, V36, corona și FOV-ul camerei.")

    if args.dry_run:
        print("DRY-RUN: validare reușită; nu s-a scris nimic și nu s-a creat backup.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"{TARGET.name}.bak-v38-{stamp}")
    shutil.copy2(TARGET, backup)
    temp = TARGET.with_suffix(TARGET.suffix + ".v38.tmp")
    temp.write_text(updated, encoding="utf-8")
    temp.replace(TARGET)
    print(f"BACKUP: {backup}")
    print("SUCCESS: V38 instalat. Rulează acum: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
