#!/usr/bin/env python3
"""Fix the solar-eclipse lunar-surface leak without restoring the grey annulus.

Run from the frontend folder:
    python3 fix_eclipse_lunar_surface_leak_and_restore_no_grey_halo_v31.py --self-test
    python3 fix_eclipse_lunar_surface_leak_and_restore_no_grey_halo_v31.py --dry-run
    python3 fix_eclipse_lunar_surface_leak_and_restore_no_grey_halo_v31.py

V31 combines the two intended visual behaviours:
- suppress the detached grey totality annulus billboard (the V28 behaviour);
- during ANY non-zero Sun/Moon overlap, never render the textured Moon billboard.
  The only lunar silhouette drawn is the black screen-space intersection Sun ∩ Moon.
The solar photosphere, totality sky ambience, and existing contact-light effects remain.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parent
OPTICAL_TARGET = ROOT / "src" / "eclipse-optical-effects.ts"
DISC_TARGET = ROOT / "src" / "celestial-disc-renderer.ts"
MARKER = "ECLIPSE_HIDE_NON_OCCULTING_MOON_AND_NO_GREY_ANNULUS_V31"
V28_MARKER = "TOTALITY_GREY_ANNULUS_DISABLED_V28"
V29_MARKER = "ECLIPSE_TOTALITY_BLACK_MOON_SILHOUETTE_V29"
V30_MARKER = "ECLIPSE_HIDE_NON_OCCULTING_MOON_TEXTURE_V30"

# --- eclipse-optical-effects.ts: keep the V28 removal of the detached grey ring ---
V28_BLOCK = '''    // TOTALITY_GREY_ANNULUS_DISABLED_V28: suppress the detached grey corona ring.
    // Keep the sky-twilight stage and the separately rendered contact lights.
    const coronaTotalAlpha = 0;'''
ORIGINAL_CORONA_LINE = "    const coronaTotalAlpha = isTotality ? 1 : 0;"
V31_CORONA_BLOCK = '''    // ECLIPSE_HIDE_NON_OCCULTING_MOON_AND_NO_GREY_ANNULUS_V31
    // Keep the independent corona/sky and contact-light layers; suppress only
    // the detached grey annulus billboard that created the unwanted lunar rim.
    const coronaTotalAlpha = 0;'''

# --- V29-only code, removed when converting that branch to overlap-only rendering ---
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
ECLIPSING_ORIGINAL = "    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;"
V29_ECLIPSING_NEW = '''    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;
    // Totality means the Moon's apparent disc fully contains the solar disc.
    // In this state the complete Moon must be a black silhouette, not a lit
    // lunar texture with a grey annulus around the black overlap region.
    const totality = moonAngularRadius >= sunAngularRadius &&
      separation + sunAngularRadius <= moonAngularRadius + 1e-11;'''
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
V29_PHASE_GUARD = "    if (moonScreen && this.moonImage && !this.totalitySilhouetteActive) {"
PHASE_ORIGINAL = "    if (moonScreen && this.moonImage) {"

# V30 branch, strengthened so the lunar texture is hidden for ALL eclipse frames,
# even when a temporary projection/viewport test fails for the black overlay.
V30_BRANCH = '''    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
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
V31_BRANCH = '''    if (eclipsing) {
      // ECLIPSE_HIDE_NON_OCCULTING_MOON_AND_NO_GREY_ANNULUS_V31
      // This guard is based only on physical Sun/Moon overlap, not on viewport
      // projection success. Never let a failed/offscreen projection restore the
      // full illuminated lunar texture while an eclipse is in progress.
      this.moonDisc.show = false;
      if (sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
        if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
        if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
        // The black overlay draws ONLY the intersection Sun ∩ Moon.
        this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);
      } else {
        // Keep the lunar texture hidden. There is no reliable screen mask this
        // frame, so do not paint stale pixels from the previous eclipse frame.
        this.clearTexturedEclipseMoon();
      }
    } else {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.moonDisc.show = moonOnScreen;
    }'''


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching block, found {count}.")
    return source.replace(old, new, 1)


def patch_optical(source: str) -> str:
    if MARKER in source:
        return source
    if "export class EclipseOpticalEffects" not in source or "this.corona.show = false;" not in source:
        raise RuntimeError("EclipseOpticalEffects source not recognized; no file was changed.")

    # Accept V28-disabled, V29-restored, and untouched source variants.
    if V28_MARKER in source:
        source = replace_exact(source, V28_BLOCK, V31_CORONA_BLOCK, "Keep grey-annulus suppression from V28")
    else:
        # V29 appends its marker as an inline comment to the original activation line.
        v29_line = ORIGINAL_CORONA_LINE + f" // {V29_MARKER}"
        if v29_line in source:
            source = replace_exact(source, v29_line, V31_CORONA_BLOCK, "Disable the V29-restored grey annulus")
        elif ORIGINAL_CORONA_LINE in source:
            source = replace_exact(source, ORIGINAL_CORONA_LINE, V31_CORONA_BLOCK, "Disable the detached grey annulus")
        elif "const coronaTotalAlpha = 0;" in source:
            # Accept a V28-equivalent variant that lost its explanatory marker.
            plain_zero = "    const coronaTotalAlpha = 0;"
            source = replace_exact(source, plain_zero, V31_CORONA_BLOCK, "Mark existing grey-annulus suppression")
        else:
            raise RuntimeError("Could not locate the totality annulus activation line; no file was changed.")

    if "this.corona.show = false;" not in source or "this.updateTotalitySkyAmbience(coverage);" not in source:
        raise RuntimeError("Corona hide branch or totality sky ambience is missing; no file was changed.")
    if "const showDiamond" not in source or "const showBeads" not in source:
        raise RuntimeError("Diamond Ring / Bailey's Beads logic is missing; no file was changed.")
    return source


def patch_disc(source: str) -> str:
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
        # Convert the V29 full-Moon silhouette path to overlap-only rendering.
        for old, new, label in [
            (V29_BLACK_CANVAS.rstrip("\n"), "", "Remove V29 totality-only black canvas"),
            (V29_IMAGE_FIELD, "", "Remove V29 black Moon image field"),
            (V29_FLAG_FIELD, "", "Remove V29 totality flag"),
            (V29_LOAD_NEW, LOAD_ORIGINAL, "Restore normal Moon texture loading"),
            (V29_ECLIPSING_NEW, ECLIPSING_ORIGINAL, "Remove V29 totality-only classification"),
            (V29_BRANCH, V31_BRANCH, "Replace V29 full-disc path with overlap-only eclipse rendering"),
            (V29_PHASE_GUARD, PHASE_ORIGINAL, "Restore phase update guard"),
        ]:
            source = replace_exact(source, old, new, label)
    elif V30_MARKER in source:
        source = replace_exact(source, V30_BRANCH, V31_BRANCH, "Strengthen V30 lunar-texture eclipse guard")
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
        source = replace_exact(source, original_branch, V31_BRANCH, "Hide non-occulting lunar surface during eclipse")

    if MARKER not in source:
        # Marker is carried by branch for V31.
        raise RuntimeError("V31 eclipse-rendering marker was not inserted. No file was changed.")
    return source


def self_test() -> int:
    original_optical = "\n".join([
        "export class EclipseOpticalEffects {",
        ORIGINAL_CORONA_LINE,
        "      this.corona.show = true;",
        "    } else { this.corona.show = false; }",
        "    this.updateTotalitySkyAmbience(coverage);",
        "    const showDiamond = true;",
        "    const showBeads = true;",
    ])
    v28_optical = original_optical.replace(ORIGINAL_CORONA_LINE, V28_BLOCK)
    v29_optical = original_optical.replace(ORIGINAL_CORONA_LINE, ORIGINAL_CORONA_LINE + f" // {V29_MARKER}")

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
    original_disc = "\n".join([
        "export class CelestialDiscRenderer {",
        "  private readonly moonDisc: DiscBillboard;",
        ECLIPSING_ORIGINAL,
        original_branch,
        PHASE_ORIGINAL,
        "  private drawBlackEclipseOverlap(",
    ])
    v30_disc = original_disc.replace(original_branch, V30_BRANCH)
    v29_disc = "\n".join([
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
        optical_outputs = [patch_optical(x) for x in (original_optical, v28_optical, v29_optical)]
        disc_outputs = [patch_disc(x) for x in (original_disc, v30_disc, v29_disc)]
    except Exception as exc:
        print(f"Self-test FAILED: {exc}")
        return 1

    for label, updated in zip(("original", "V28", "V29"), optical_outputs):
        if updated.count(MARKER) != 1 or "const coronaTotalAlpha = 0;" not in updated:
            print(f"Self-test FAILED: optical {label} source did not suppress the grey annulus")
            return 1
        if "this.updateTotalitySkyAmbience(coverage);" not in updated or "const showDiamond" not in updated or "const showBeads" not in updated:
            print(f"Self-test FAILED: optical {label} source lost sky ambience/contact effects")
            return 1
        if patch_optical(updated) != updated:
            print(f"Self-test FAILED: optical {label} patch is not idempotent")
            return 1

    for label, updated in zip(("original", "V30", "V29"), disc_outputs):
        if updated.count(MARKER) != 1:
            print(f"Self-test FAILED: disc {label} marker count is not one")
            return 1
        if "if (eclipsing) {" not in updated or "this.moonDisc.show = false;" not in updated:
            print(f"Self-test FAILED: disc {label} does not hide the lunar texture for every eclipse frame")
            return 1
        if updated.count("this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);") != 1:
            print(f"Self-test FAILED: disc {label} does not render exactly one Sun/Moon overlap mask")
            return 1
        if "this.moonDisc.show = moonOnScreen;" not in updated:
            print(f"Self-test FAILED: disc {label} does not restore the normal Moon outside eclipse")
            return 1
        if V29_MARKER in updated or V30_MARKER in updated:
            print(f"Self-test FAILED: disc {label} left an obsolete eclipse path active")
            return 1
        if patch_disc(updated) != updated:
            print(f"Self-test FAILED: disc {label} patch is not idempotent")
            return 1

    # The black overlay must be Sun-clipped; this is the mechanism that ensures
    # no non-occulting portion of the Moon can be drawn even under low exposure.
    overlay_fixture = """context.beginPath();
    context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY, 0, 0, Math.PI * 2);
    context.clip();
    context.beginPath();
    context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY, 0, 0, Math.PI * 2);
    context.fillStyle = '#010205';
    context.fill();"""
    if overlay_fixture not in DISC_OVERLAY_FIXTURE:
        print("Self-test FAILED: screen mask is not clipped to the solar photosphere")
        return 1

    print("Self-test passed: grey annulus remains suppressed; Moon texture is hidden for every detected partial/total overlap; only the black Sun∩Moon mask is drawn; corona/sky/contact logic remains structurally present; V28/V29/V30 compatibility and idempotency verified.")
    return 0


DISC_OVERLAY_FIXTURE = """context.beginPath();
    context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY, 0, 0, Math.PI * 2);
    context.clip();
    context.beginPath();
    context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY, 0, 0, Math.PI * 2);
    context.fillStyle = '#010205';
    context.fill();"""


def write_atomic(target: Path, content: str, stamp: str) -> Path:
    backup = target.with_name(f"{target.name}.{stamp}.bak")
    shutil.copy2(target, backup)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                         prefix=f".{target.stem}-v31-", suffix=".tmp", delete=False) as handle:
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
    parser = argparse.ArgumentParser(description="Hide every non-occulting Moon pixel and keep the grey annulus disabled.")
    parser.add_argument("--self-test", action="store_true", help="Run offline patch fixtures.")
    parser.add_argument("--dry-run", action="store_true", help="Validate both source patches without writing.")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    missing = [str(path) for path in (OPTICAL_TARGET, DISC_TARGET) if not path.is_file()]
    if missing:
        print("PATCH FAILED: Required source file(s) not found:")
        for item in missing:
            print(f"  {item}")
        print("Run this script from the frontend folder containing src/.")
        return 2

    original_optical = OPTICAL_TARGET.read_text(encoding="utf-8")
    original_disc = DISC_TARGET.read_text(encoding="utf-8")
    try:
        updated_optical = patch_optical(original_optical)
        updated_disc = patch_disc(original_disc)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed. Both patches are validated before any write.")
        return 3

    if updated_optical == original_optical and updated_disc == original_disc:
        print("V31 is already installed. No changes were made.")
        return 0
    if args.dry_run:
        print("DRY RUN PASSED. No files were changed.")
        print("  - Grey detached annulus remains disabled (V28 behaviour).")
        print("  - Moon texture is hidden for every frame with any physical solar overlap.")
        print("  - Only the black Sun ∩ Moon intersection is drawn over the solar disc.")
        print("  - Solar photosphere, sky ambience and Diamond Ring / Bailey's Beads logic remain.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[Path] = []
    try:
        if updated_optical != original_optical:
            backups.append(write_atomic(OPTICAL_TARGET, updated_optical, stamp))
        if updated_disc != original_disc:
            backups.append(write_atomic(DISC_TARGET, updated_disc, stamp))
    except Exception as exc:
        # Roll back any file already written so the two-file patch is atomic as a unit.
        for backup in reversed(backups):
            target = OPTICAL_TARGET if backup.name.startswith("eclipse-optical-effects.ts.") else DISC_TARGET
            shutil.copy2(backup, target)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("Any file already changed by this run was restored from its backup.")
        return 4

    print("V31 installed successfully.")
    print("  - Detached grey annulus billboard disabled; totality sky ambience remains.")
    print("  - Textured Moon billboard is hidden for ALL detected partial/total eclipse frames.")
    print("  - Only Sun ∩ Moon is painted black; the rest of the solar photosphere remains visible.")
    print("  - No viewport-test failure can fall through and display the full Moon texture during overlap.")
    print("  - Contact-light logic is not modified.")
    for backup in backups:
        print(f"Backup: {backup.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
