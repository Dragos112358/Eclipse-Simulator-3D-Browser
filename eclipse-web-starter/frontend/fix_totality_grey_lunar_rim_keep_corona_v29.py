#!/usr/bin/env python3
"""Remove the grey lunar-texture rim at totality while keeping the solar corona.

Run from the frontend folder:
    python3 fix_totality_grey_lunar_rim_keep_corona_v29.py --self-test
    python3 fix_totality_grey_lunar_rim_keep_corona_v29.py --dry-run
    python3 fix_totality_grey_lunar_rim_keep_corona_v29.py

V28 hid EclipseOpticalEffects' separate corona billboard, which was the wrong
layer. The grey rim is the illuminated Moon texture left visible outside the
black Sun/Moon-overlap overlay. V29 restores the corona and switches the entire
Moon billboard to a clean black silhouette only when the Moon fully covers the
Sun. Partial-eclipse rendering remains unchanged.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
OPTICAL_TARGET = ROOT / "src" / "eclipse-optical-effects.ts"
DISC_TARGET = ROOT / "src" / "celestial-disc-renderer.ts"
MARKER = "ECLIPSE_TOTALITY_BLACK_MOON_SILHOUETTE_V29"
V28_MARKER = "TOTALITY_GREY_ANNULUS_DISABLED_V28"

V28_BLOCK = '''    // TOTALITY_GREY_ANNULUS_DISABLED_V28: suppress the detached grey corona ring.
    // Keep the sky-twilight stage and the separately rendered contact lights.
    const coronaTotalAlpha = 0;'''
RESTORED_CORONA = '''    // Restore the separate photographed corona billboard at true totality.
    const coronaTotalAlpha = isTotality ? 1 : 0;'''
ORIGINAL_CORONA_LINE = "    const coronaTotalAlpha = isTotality ? 1 : 0;"

BLACK_CANVAS_ANCHOR = "function createFallbackMoonCanvas(): HTMLCanvasElement {"
BLACK_CANVAS_FUNCTION = '''// ECLIPSE_TOTALITY_BLACK_MOON_SILHOUETTE_V29
// During totality, the entire lunar disc is a foreground silhouette. Do not
// leave the illuminated lunar texture visible as a grey ring around the Sun.
function createBlackEclipseMoonCanvas(): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create the black total-eclipse Moon canvas.');
  const centre = DISC_SIZE * 0.5;
  const radius = centre - 1;
  context.clearRect(0, 0, DISC_SIZE, DISC_SIZE);
  context.fillStyle = '#010205';
  context.beginPath();
  context.arc(centre, centre, radius, 0, TWO_PI);
  context.fill();
  return canvas;
}

'''

CLASS_IMAGE_ANCHOR = "  private readonly sunImageUrl = canvasToDataUrl(this.sunCanvas);\n"
CLASS_IMAGE_INSERT = CLASS_IMAGE_ANCHOR + "  private readonly blackEclipseMoonImageUrl = canvasToDataUrl(createBlackEclipseMoonCanvas());\n"
CLASS_FLAG_ANCHOR = "  private destroyed = false;\n"
CLASS_FLAG_INSERT = "  private totalitySilhouetteActive = false;\n" + CLASS_FLAG_ANCHOR

LOAD_MOON_IMAGE_OLD = '''      this.moonImageUrl = canvasToDataUrl(this.moonCanvas);
      this.moonDisc.image = this.moonImageUrl;
      this.viewer.scene.requestRender();'''
LOAD_MOON_IMAGE_NEW = '''      this.moonImageUrl = canvasToDataUrl(this.moonCanvas);
      this.moonDisc.image = this.totalitySilhouetteActive
        ? this.blackEclipseMoonImageUrl
        : this.moonImageUrl;
      this.viewer.scene.requestRender();'''

ECLIPSING_OLD = "    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;"
ECLIPSING_NEW = '''    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;
    // Totality means the Moon's apparent disc fully contains the solar disc.
    // In this state the complete Moon must be a black silhouette, not a lit
    // lunar texture with a grey annulus around the black overlap region.
    const totality = moonAngularRadius >= sunAngularRadius &&
      separation + sunAngularRadius <= moonAngularRadius + 1e-11;'''

ECLIPSE_BRANCH_OLD = '''    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
      // Keep the physically phase-lit Moon texture. A separate transparent
      // screen-space layer paints black only where Moon and Sun actually overlap.
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.moonDisc.show = true;
      this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);
    } else {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.moonDisc.show = moonOnScreen;
    }'''
ECLIPSE_BRANCH_NEW = '''    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      this.totalitySilhouetteActive = totality;
      const eclipseMoonImage = totality ? this.blackEclipseMoonImageUrl : this.moonImageUrl;
      if (this.moonDisc.image !== eclipseMoonImage) this.moonDisc.image = eclipseMoonImage;
      this.moonDisc.show = true;
      if (totality) {
        // Clear any partial-phase overlap overlay; the whole Moon billboard is
        // now the black silhouette. The independent corona remains visible.
        this.clearTexturedEclipseMoon();
      } else {
        // In partial phases, retain the textured Moon and blacken only the
        // exact Sun/Moon intersection, as before.
        this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);
      }
    } else {
      this.totalitySilhouetteActive = false;
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.moonDisc.show = moonOnScreen;
    }'''

PHASE_UPDATE_OLD = "    if (moonScreen && this.moonImage) {"
PHASE_UPDATE_NEW = "    if (moonScreen && this.moonImage && !this.totalitySilhouetteActive) {"


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching block, found {count}.")
    return source.replace(old, new, 1)


def patch_optical(source: str) -> str:
    if MARKER in source:
        return source
    if "export class EclipseOpticalEffects" not in source or "this.corona.show = true;" not in source:
        raise RuntimeError("EclipseOpticalEffects source not recognized; no file was changed.")
    if V28_MARKER in source:
        source = replace_exact(source, V28_BLOCK, RESTORED_CORONA, "Restore the totality corona billboard")
    elif ORIGINAL_CORONA_LINE not in source:
        raise RuntimeError("Could not find the original or V28-disabled corona condition.")
    # Use the shared V29 marker in this file too, so both files can be checked together.
    anchor = ORIGINAL_CORONA_LINE if ORIGINAL_CORONA_LINE in source else RESTORED_CORONA.splitlines()[-1]
    source = replace_exact(source, anchor, anchor + f" // {MARKER}", "Mark restored corona condition")
    return source


def patch_disc(source: str) -> str:
    if MARKER in source:
        return source
    required = ["export class CelestialDiscRenderer", "drawBlackEclipseOverlap(", "const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;"]
    if any(token not in source for token in required):
        raise RuntimeError("CelestialDiscRenderer source does not match the expected renderer; no file was changed.")
    source = replace_exact(source, BLACK_CANVAS_ANCHOR, BLACK_CANVAS_FUNCTION + BLACK_CANVAS_ANCHOR, "Insert the black totality Moon canvas")
    source = replace_exact(source, CLASS_IMAGE_ANCHOR, CLASS_IMAGE_INSERT, "Add the black Moon billboard image")
    source = replace_exact(source, CLASS_FLAG_ANCHOR, CLASS_FLAG_INSERT, "Add totality silhouette state")
    source = replace_exact(source, LOAD_MOON_IMAGE_OLD, LOAD_MOON_IMAGE_NEW, "Preserve black silhouette if Moon texture loads during totality")
    source = replace_exact(source, ECLIPSING_OLD, ECLIPSING_NEW, "Calculate true totality")
    source = replace_exact(source, ECLIPSE_BRANCH_OLD, ECLIPSE_BRANCH_NEW, "Use a full black Moon silhouette only during totality")
    source = replace_exact(source, PHASE_UPDATE_OLD, PHASE_UPDATE_NEW, "Prevent lunar phase refresh from overwriting the totality silhouette")
    return source


def self_test() -> int:
    optical_fixture = "\n".join([
        "const CORONA_TEXTURE_URL = '/textures/eclipse-corona-unreal-mask-v3.png';",
        "export class EclipseOpticalEffects {",
        V28_BLOCK,
        "      this.corona.show = true;",
        "    }",
    ])
    disc_fixture = "\n".join([
        "const DISC_SIZE = 512;",
        "const TWO_PI = Math.PI * 2;",
        BLACK_CANVAS_ANCHOR,
        CLASS_IMAGE_ANCHOR.rstrip("\n"),
        CLASS_FLAG_ANCHOR.rstrip("\n"),
        "export class CelestialDiscRenderer {",
        "      this.moonImageUrl = canvasToDataUrl(this.moonCanvas);\n      this.moonDisc.image = this.moonImageUrl;\n      this.viewer.scene.requestRender();",
        ECLIPSING_OLD,
        ECLIPSE_BRANCH_OLD,
        PHASE_UPDATE_OLD,
        "  private drawBlackEclipseOverlap(",
    ])
    try:
        optical_updated = patch_optical(optical_fixture)
        disc_updated = patch_disc(disc_fixture)
    except Exception as exc:
        print(f"Self-test FAILED: fixture rejected: {exc}")
        return 1

    checks = {
        "V28 corona suppression is reversed": "const coronaTotalAlpha = isTotality ? 1 : 0;" in optical_updated,
        "corona billboard remains enabled at totality": "this.corona.show = true;" in optical_updated,
        "whole-Moon black silhouette canvas exists": "context.fillStyle = '#010205';" in disc_updated,
        "true totality uses Moon containment geometry": "separation + sunAngularRadius <= moonAngularRadius + 1e-11" in disc_updated,
        "totality image replaces lit Moon texture": "totality ? this.blackEclipseMoonImageUrl : this.moonImageUrl" in disc_updated,
        "partial eclipses retain overlap rendering": "this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);" in disc_updated,
        "totality clears old screen overlay": "if (totality) {\n        // Clear any partial-phase overlap overlay;" in disc_updated,
        "phase refresh cannot overwrite totality silhouette": PHASE_UPDATE_NEW in disc_updated,
        "late Moon texture load preserves silhouette": "this.totalitySilhouetteActive\n        ? this.blackEclipseMoonImageUrl" in disc_updated,
        "V29 marker inserted": MARKER in optical_updated and MARKER in disc_updated,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        print("Self-test FAILED: " + "; ".join(failed))
        return 1

    # Verify a total eclipse and a partial eclipse are classified distinctly.
    total_cases = [(0.0048, 0.0045, 0.0001), (0.0045, 0.0045, 0.0)]
    partial_cases = [(0.0044, 0.0045, 0.0), (0.0048, 0.0045, 0.0004)]
    is_totality = lambda moon, sun, sep: moon >= sun and sep + sun <= moon + 1e-11
    if not all(is_totality(*case) for case in total_cases):
        print("Self-test FAILED: a valid total eclipse was not identified.")
        return 1
    if any(is_totality(*case) for case in partial_cases):
        print("Self-test FAILED: a partial eclipse was incorrectly classified as totality.")
        return 1

    if patch_optical(optical_updated) != optical_updated or patch_disc(disc_updated) != disc_updated:
        print("Self-test FAILED: patch is not idempotent.")
        return 1
    print("Self-test passed: V28 corona restored, full black lunar silhouette only at true totality, partial eclipse preserved, and patch idempotency verified.")
    return 0


def write_atomic(target: Path, content: str, stamp: str) -> Path:
    backup = target.with_name(f"{target.name}.{stamp}.bak")
    shutil.copy2(target, backup)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                         prefix=f".{target.stem}-v29-", suffix=".tmp", delete=False) as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
            temp_path = Path(handle.name)
        os.replace(temp_path, target)
    except Exception:
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        shutil.copy2(backup, target)
        raise
    return backup


def main() -> int:
    parser = argparse.ArgumentParser(description="Remove grey lunar rim at totality while restoring the solar corona.")
    parser.add_argument("--self-test", action="store_true", help="Run offline patch and geometry checks.")
    parser.add_argument("--dry-run", action="store_true", help="Validate both source patches without writing files.")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    missing = [str(path) for path in (OPTICAL_TARGET, DISC_TARGET) if not path.is_file()]
    if missing:
        print("PATCH FAILED: Required source file(s) not found:")
        for path in missing:
            print(f"  {path}")
        print("Run this script from the frontend folder containing src/.")
        return 2

    optical_original = OPTICAL_TARGET.read_text(encoding="utf-8")
    disc_original = DISC_TARGET.read_text(encoding="utf-8")
    try:
        optical_updated = patch_optical(optical_original)
        disc_updated = patch_disc(disc_original)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed. The V28 corona patch and current CelestialDiscRenderer must be present.")
        return 3

    changes = []
    if optical_updated != optical_original:
        changes.append((OPTICAL_TARGET, optical_updated))
    if disc_updated != disc_original:
        changes.append((DISC_TARGET, disc_updated))
    if not changes:
        print("V29 is already installed. No files were changed.")
        return 0

    if args.dry_run:
        print("DRY RUN PASSED. No files were changed.")
        for target, _ in changes:
            print(f"Would update: {target.relative_to(ROOT)}")
        print("  - Restore the separate corona billboard at true totality")
        print("  - Replace the grey lit-Moon rim with a complete black lunar silhouette")
        print("  - Keep the corona as a separate layer outside the Moon")
        print("  - Preserve partial-eclipse texture and overlap rendering")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    try:
        for target, content in changes:
            backup = write_atomic(target, content, stamp)
            backups.append((target, backup))
    except Exception as exc:
        for target, backup in reversed(backups):
            shutil.copy2(backup, target)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("Any file already changed by this run has been restored from its backup.")
        return 4

    print("V29 installed successfully.")
    print("Changes:")
    print("  - Restored the independent solar corona billboard (reverses the incorrect V28 change)")
    print("  - During true totality, the entire apparent Moon disc is rendered as a clean black silhouette")
    print("  - The grey annulus from the illuminated lunar texture is removed")
    print("  - Partial-eclipse Moon texture and black overlap rendering remain unchanged")
    for target, backup in backups:
        print(f"Backup: {backup.name}")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
