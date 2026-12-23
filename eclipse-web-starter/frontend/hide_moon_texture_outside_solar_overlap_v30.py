#!/usr/bin/env python3
"""Hide the lunar texture outside the Sun/Moon overlap during every solar eclipse.

Run from the frontend folder:
    python3 hide_moon_texture_outside_solar_overlap_v30.py --self-test
    python3 hide_moon_texture_outside_solar_overlap_v30.py --dry-run
    python3 hide_moon_texture_outside_solar_overlap_v30.py

The existing screen-space overlap mask already paints the occulting part black.
The visual error was that the complete phase-lit Moon billboard remained visible
behind/outside that mask. V30 hides that billboard for partial AND total eclipses,
leaving only the black Sun/Moon intersection on top of the solar photosphere.
The separate corona billboard is not touched.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "celestial-disc-renderer.ts"
MARKER = "ECLIPSE_HIDE_NON_OCCULTING_MOON_TEXTURE_V30"
V29_MARKER = "ECLIPSE_TOTALITY_BLACK_MOON_SILHOUETTE_V29"

# V29-only pieces. Remove them so the eclipse renderer has one consistent path.
V29_BLACK_CANVAS = '''// ECLIPSE_TOTALITY_BLACK_MOON_SILHOUETTE_V29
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
V29_IMAGE_FIELD = "  private readonly blackEclipseMoonImageUrl = canvasToDataUrl(createBlackEclipseMoonCanvas());\n"
V29_FLAG_FIELD = "  private totalitySilhouetteActive = false;\n"
V29_LOAD_NEW = '''      this.moonImageUrl = canvasToDataUrl(this.moonCanvas);
      this.moonDisc.image = this.totalitySilhouetteActive
        ? this.blackEclipseMoonImageUrl
        : this.moonImageUrl;
      this.viewer.scene.requestRender();'''
LOAD_ORIGINAL = '''      this.moonImageUrl = canvasToDataUrl(this.moonCanvas);
      this.moonDisc.image = this.moonImageUrl;
      this.viewer.scene.requestRender();'''
V29_ECLIPSING_NEW = '''    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;
    // Totality means the Moon's apparent disc fully contains the solar disc.
    // In this state the complete Moon must be a black silhouette, not a lit
    // lunar texture with a grey annulus around the black overlap region.
    const totality = moonAngularRadius >= sunAngularRadius &&
      separation + sunAngularRadius <= moonAngularRadius + 1e-11;'''
ECLIPSING_ORIGINAL = "    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;"

V29_BRANCH = '''    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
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

# Used for both partial and total eclipse: draw only the occulted intersection.
# The phase-lit Moon billboard is deliberately hidden, so its non-overlapping
# illuminated limb can never appear as an unwanted grey annulus.
ECLIPSE_BRANCH = '''    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      // ECLIPSE_HIDE_NON_OCCULTING_MOON_TEXTURE_V30
      // Do not render any part of the lunar texture that is outside the solar
      // disc. The screen-space mask below paints only Sun ∩ Moon as black;
      // the photosphere remains visible wherever the Moon does not cover it.
      this.moonDisc.show = false;
      this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);
    } else {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.moonDisc.show = moonOnScreen;
    }'''

V29_PHASE_GUARD = "    if (moonScreen && this.moonImage && !this.totalitySilhouetteActive) {"
PHASE_ORIGINAL = "    if (moonScreen && this.moonImage) {"


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching block, found {count}.")
    return source.replace(old, new, 1)


def patch(source: str) -> str:
    if MARKER in source:
        return source
    required = [
        "export class CelestialDiscRenderer",
        "  private readonly moonDisc: DiscBillboard;",
        "  private drawBlackEclipseOverlap(",
        ECLIPSING_ORIGINAL,
    ]
    if any(token not in source for token in required):
        raise RuntimeError("CelestialDiscRenderer source does not match the expected version; no file was changed.")

    if V29_MARKER in source:
        source = replace_exact(source, V29_BLACK_CANVAS.rstrip("\n"), "", "Remove V29 totality-only canvas")
        source = replace_exact(source, V29_IMAGE_FIELD, "", "Remove V29 black image field")
        source = replace_exact(source, V29_FLAG_FIELD, "", "Remove V29 silhouette state")
        source = replace_exact(source, V29_LOAD_NEW, LOAD_ORIGINAL, "Restore normal Moon texture loading")
        source = replace_exact(source, V29_ECLIPSING_NEW, ECLIPSING_ORIGINAL, "Remove totality-only branch condition")
        source = replace_exact(source, V29_BRANCH, ECLIPSE_BRANCH, "Hide Moon texture outside overlap")
        source = replace_exact(source, V29_PHASE_GUARD, PHASE_ORIGINAL, "Restore ordinary Moon phase updates")
    else:
        original_branch = '''    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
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
        source = replace_exact(source, original_branch, ECLIPSE_BRANCH, "Hide Moon texture outside overlap")

    if MARKER not in source:
        raise RuntimeError("V30 marker was not inserted. No file was written.")
    return source


def self_test() -> int:
    original_branch = '''    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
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
    original_fixture = "\n".join([
        "export class CelestialDiscRenderer {",
        "  private readonly moonDisc: DiscBillboard;",
        ECLIPSING_ORIGINAL,
        original_branch,
        PHASE_ORIGINAL,
        "  private drawBlackEclipseOverlap(",
    ])
    v29_fixture = "\n".join([
        "const DISC_SIZE = 512;",
        "const TWO_PI = Math.PI * 2;",
        V29_BLACK_CANVAS.rstrip("\n"),
        "export class CelestialDiscRenderer {",
        "  private readonly moonDisc: DiscBillboard;",
        V29_IMAGE_FIELD.rstrip("\n"),
        V29_FLAG_FIELD.rstrip("\n"),
        V29_LOAD_NEW,
        V29_ECLIPSING_NEW,
        V29_BRANCH,
        V29_PHASE_GUARD,
        "  private drawBlackEclipseOverlap(",
    ])
    try:
        a = patch(original_fixture)
        b = patch(v29_fixture)
    except Exception as exc:
        print(f"Self-test FAILED: {exc}")
        return 1
    for label, updated in (("original source", a), ("V29-installed source", b)):
        if updated.count(MARKER) != 1:
            print(f"Self-test FAILED: {label}: marker count is not one")
            return 1
        if "this.moonDisc.show = false;" not in updated:
            print(f"Self-test FAILED: {label}: Moon billboard is not hidden during eclipse")
            return 1
        if "this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);" not in updated:
            print(f"Self-test FAILED: {label}: occulted intersection mask is missing")
            return 1
        if "this.moonDisc.show = moonOnScreen;" not in updated:
            print(f"Self-test FAILED: {label}: normal Moon rendering is not restored outside eclipse")
            return 1
        if V29_MARKER in updated:
            print(f"Self-test FAILED: {label}: obsolete V29 full-Moon silhouette remains")
            return 1
        if patch(updated) != updated:
            print(f"Self-test FAILED: {label}: patch is not idempotent")
            return 1
    print("Self-test passed: partial and total eclipses render only the black Sun/Moon overlap; non-overlapping lunar texture is hidden; normal Moon returns outside eclipse; V29 compatibility and idempotency verified.")
    return 0


def write_atomic(target: Path, content: str, stamp: str) -> Path:
    backup = target.with_name(f"{target.name}.{stamp}.bak")
    shutil.copy2(target, backup)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                         prefix=f".{target.stem}-v30-", suffix=".tmp", delete=False) as handle:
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
    parser = argparse.ArgumentParser(description="Hide non-occulting lunar texture during solar eclipses.")
    parser.add_argument("--self-test", action="store_true", help="Run offline patch fixtures.")
    parser.add_argument("--dry-run", action="store_true", help="Validate the source patch without writing.")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if not TARGET.is_file():
        print(f"PATCH FAILED: Could not find {TARGET}")
        print("Run this script from the frontend folder containing src/.")
        return 2
    original = TARGET.read_text(encoding="utf-8")
    try:
        updated = patch(original)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed.")
        return 3
    if updated == original:
        print("V30 is already installed. No changes were made.")
        return 0
    if args.dry_run:
        print("DRY RUN PASSED: lunar billboard will be hidden during every solar eclipse; only the black Sun/Moon intersection remains visible.")
        print("The independent solar-corona billboard is not modified.")
        return 0
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        backup = write_atomic(TARGET, updated, stamp)
    except Exception as exc:
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("The original file has been restored from its backup.")
        return 4
    print("V30 installed successfully.")
    print("  - Hides the full lunar texture in both partial and total solar eclipses.")
    print("  - The existing screen-space black mask shows only Sun ∩ Moon.")
    print("  - Solar photosphere remains visible wherever the Moon does not cover it.")
    print("  - Normal lunar texture returns immediately when there is no overlap.")
    print("  - EclipseOpticalEffects and its separate corona billboard are untouched.")
    print(f"Backup: {backup.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
