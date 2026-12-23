#!/usr/bin/env python3
"""Restore the real corona at totality and make the eclipse mask geometrically exact.

V31 correctly stopped rendering the textured Moon during any solar overlap, but
it also forced the independent corona billboard OFF. The remaining grey ring in
a partial-eclipse frame is the uncovered solar photosphere, not lunar texture.
V32 restores the corona only during true totality and makes the black mask cover
the entire solar disc during totality (with no one-pixel rim), while retaining
only the genuinely exposed solar crescent during partial phases.

Run from the frontend folder:
    python3 fix_totality_corona_and_exact_partial_solar_crescent_v32.py --self-test
    python3 fix_totality_corona_and_exact_partial_solar_crescent_v32.py --dry-run
    python3 fix_totality_corona_and_exact_partial_solar_crescent_v32.py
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
MARKER = "ECLIPSE_CORONA_TOTALITY_AND_EXACT_OCCULTATION_MASK_V32"
V31_MARKER = "ECLIPSE_HIDE_NON_OCCULTING_MOON_AND_NO_GREY_ANNULUS_V31"
V31_CORONA_BLOCK = '''    // ECLIPSE_HIDE_NON_OCCULTING_MOON_AND_NO_GREY_ANNULUS_V31
    // Keep the independent corona/sky and contact-light layers; suppress only
    // the detached grey annulus billboard that created the unwanted lunar rim.
    const coronaTotalAlpha = 0;'''
RESTORED_CORONA_BLOCK = '''    // ECLIPSE_CORONA_TOTALITY_AND_EXACT_OCCULTATION_MASK_V32
    // The true corona is visible only while the Moon fully covers the solar
    // photosphere. The grey solar crescent remains naturally visible in partiality.
    const coronaTotalAlpha = isTotality ? 1 : 0;'''

ECLIPSING_LINE = "    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;"
TOTALITY_LINE = '''    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;
    // Use the same physical apparent radii and separation as the overlap mask.
    // A total eclipse means the complete solar disc is inside the lunar disc.
    const totality = eclipsing && moonAngularRadius >= sunAngularRadius &&
      separation + sunAngularRadius <= moonAngularRadius + 1e-10;'''

V31_ECLIPSE_BRANCH = '''    if (eclipsing) {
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

V32_ECLIPSE_BRANCH = '''    if (eclipsing) {
      // ECLIPSE_CORONA_TOTALITY_AND_EXACT_OCCULTATION_MASK_V32
      // Never render the textured Moon during partial or total eclipse: only
      // the black occulted region and the genuinely uncovered solar photosphere remain.
      this.moonDisc.show = false;
      if (sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
        if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
        if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
        // At totality cover the complete Sun; in partiality draw exact Sun ∩ Moon.
        this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels, totality);
      } else {
        // Keep the lunar texture hidden. Do not retain stale mask pixels.
        this.clearTexturedEclipseMoon();
      }
    } else {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.moonDisc.show = moonOnScreen;
    }'''

SIGNATURE_OLD = '''  private drawBlackEclipseOverlap(
    sunScreen: { x: number; y: number },
    moonScreen: { x: number; y: number },
    sunDiameter: number,
    moonDiameter: number,
  ): void {'''
SIGNATURE_NEW = '''  private drawBlackEclipseOverlap(
    sunScreen: { x: number; y: number },
    moonScreen: { x: number; y: number },
    sunDiameter: number,
    moonDiameter: number,
    totality = false,
  ): void {'''

DRAW_OLD = '''    // Paint black only in (Sun disc) INTERSECTION (Moon disc).
    // All pixels outside this intersection remain fully transparent.
    context.save();
    context.beginPath();
    context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY, 0, 0, Math.PI * 2);
    context.clip();
    context.beginPath();
    context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY, 0, 0, Math.PI * 2);
    context.fillStyle = '#010205';
    context.fill();
    context.restore();'''
DRAW_NEW = '''    // Clip to the actual solar photosphere first. During totality, fill this
    // complete solar disc to prevent a sub-pixel grey rim from leaking through.
    // During partiality, fill only Sun ∩ Moon so the visible Sun is a true crescent.
    context.save();
    context.beginPath();
    context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY, 0, 0, Math.PI * 2);
    context.clip();
    context.fillStyle = '#010205';
    if (totality) {
      context.fillRect(0, 0, cssWidth, cssHeight);
    } else {
      context.beginPath();
      context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY, 0, 0, Math.PI * 2);
      context.fill();
    }
    context.restore();'''


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching block, found {count}.")
    return source.replace(old, new, 1)


def patch_optical(source: str) -> str:
    if MARKER in source:
        return source
    if "export class EclipseOpticalEffects" not in source or "const showDiamond" not in source or "const showBeads" not in source:
        raise RuntimeError("Eclipse optical-effects source not recognized; no file was changed.")
    if V31_CORONA_BLOCK in source:
        source = replace_exact(source, V31_CORONA_BLOCK, RESTORED_CORONA_BLOCK, "Restore corona only during totality")
    else:
        # Also accept an unmodified source if the operator did not run V31.
        old = "    const coronaTotalAlpha = isTotality ? 1 : 0;"
        if old in source:
            source = replace_exact(source, old, RESTORED_CORONA_BLOCK, "Mark the original totality corona activation")
        elif "const coronaTotalAlpha = 0;" in source:
            # Accept a V28 variant that used a shorter explanatory comment.
            source = replace_exact(source, "    const coronaTotalAlpha = 0;", RESTORED_CORONA_BLOCK, "Restore totality corona")
        else:
            raise RuntimeError("Could not locate corona visibility logic; no file was changed.")
    if "const coronaTotalAlpha = isTotality ? 1 : 0;" not in source:
        raise RuntimeError("Totality-only corona activation was not restored.")
    if "this.updateTotalitySkyAmbience(coverage);" not in source:
        raise RuntimeError("Totality sky ambience must remain intact.")
    if "const showDiamond" not in source or "const showBeads" not in source:
        raise RuntimeError("Diamond Ring / Bailey's Beads logic is missing.")
    # Marker is already present in RESTORED_CORONA_BLOCK.
    return source


def patch_disc(source: str) -> str:
    if MARKER in source:
        return source
    if "export class CelestialDiscRenderer" not in source or "  private drawBlackEclipseOverlap(" not in source:
        raise RuntimeError("CelestialDiscRenderer source not recognized; no file was changed.")
    source = replace_exact(source, ECLIPSING_LINE, TOTALITY_LINE, "Add physical totality classification")
    if V31_ECLIPSE_BRANCH in source:
        source = replace_exact(source, V31_ECLIPSE_BRANCH, V32_ECLIPSE_BRANCH, "Upgrade the V31 eclipse mask")
    else:
        raise RuntimeError("V31 lunar-texture suppression branch was not found. Run V31 first; no file was changed.")
    source = replace_exact(source, SIGNATURE_OLD, SIGNATURE_NEW, "Add totality parameter to eclipse-mask renderer")
    source = replace_exact(source, DRAW_OLD, DRAW_NEW, "Fill the complete solar disc only during totality")
    if source.count("this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels, totality);") != 1:
        raise RuntimeError("The totality-aware eclipse mask call was not installed exactly once.")
    if "this.moonDisc.show = false;" not in source:
        raise RuntimeError("The textured Moon must remain hidden while any solar overlap exists.")
    return source


def self_test() -> int:
    optical = "\n".join([
        "export class EclipseOpticalEffects {",
        "    const coronaTotalAlpha = 0;",
        "    this.corona.show = true;",
        "    this.updateTotalitySkyAmbience(coverage);",
        "    const showDiamond = true;",
        "    const showBeads = true;",
    ])
    optical = optical.replace("    const coronaTotalAlpha = 0;", V31_CORONA_BLOCK)
    disc = "\n".join([
        "const DISC_SIZE = 512;",
        "export class CelestialDiscRenderer {",
        ECLIPSING_LINE,
        V31_ECLIPSE_BRANCH,
        SIGNATURE_OLD,
        DRAW_OLD,
        "  }",
    ])
    try:
        updated_optical = patch_optical(optical)
        updated_disc = patch_disc(disc)
    except Exception as exc:
        print(f"Self-test FAILED: {exc}")
        return 1
    checks = {
        "corona restored only at totality": "const coronaTotalAlpha = isTotality ? 1 : 0;" in updated_optical,
        "grey-annulus V31 forced-off code removed": "const coronaTotalAlpha = 0;" not in updated_optical,
        "sky ambience preserved": "this.updateTotalitySkyAmbience(coverage);" in updated_optical,
        "Diamond Ring preserved": "const showDiamond" in updated_optical,
        "Bailey's Beads preserved": "const showBeads" in updated_optical,
        "Moon texture hidden during overlap": "this.moonDisc.show = false;" in updated_disc,
        "true totality computed from physical radii": "separation + sunAngularRadius <= moonAngularRadius + 1e-10" in updated_disc,
        "complete Sun filled at totality": "if (totality) {\n      context.fillRect(0, 0, cssWidth, cssHeight);" in updated_disc,
        "partial phase retains exact Moon/Sun intersection": "context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY" in updated_disc,
        "totality flag reaches mask renderer": "moonPixels, totality);" in updated_disc,
    }
    failed = [label for label, ok in checks.items() if not ok]
    if failed:
        print("Self-test FAILED: " + "; ".join(failed))
        return 1
    try:
        if patch_optical(updated_optical) != updated_optical or patch_disc(updated_disc) != updated_disc:
            print("Self-test FAILED: patch is not idempotent.")
            return 1
    except Exception as exc:
        print(f"Self-test FAILED: idempotency check raised {exc}")
        return 1
    print("Self-test passed: totality-only corona restored; no lunar texture is drawn during overlap; totality fully blacks the solar photosphere; partiality keeps the exact exposed solar crescent; contact lights and sky ambience remain; idempotency verified.")
    return 0


def write_atomic(target: Path, content: str, stamp: str) -> Path:
    backup = target.with_name(f"{target.name}.{stamp}.bak")
    shutil.copy2(target, backup)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                         prefix=f".{target.stem}-v32-", suffix=".tmp", delete=False) as handle:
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
    parser = argparse.ArgumentParser(description="Restore totality corona and correct the solar-eclipse mask.")
    parser.add_argument("--self-test", action="store_true", help="Run offline patch fixtures.")
    parser.add_argument("--dry-run", action="store_true", help="Validate both source patches without writing.")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    missing = [str(p) for p in (OPTICAL_TARGET, DISC_TARGET) if not p.is_file()]
    if missing:
        print("PATCH FAILED: Required source file(s) not found:")
        print("\n".join(f"  {p}" for p in missing))
        print("Run this script from the frontend folder containing src/.")
        return 2
    original_optical = OPTICAL_TARGET.read_text(encoding="utf-8")
    original_disc = DISC_TARGET.read_text(encoding="utf-8")
    try:
        updated_optical = patch_optical(original_optical)
        updated_disc = patch_disc(original_disc)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed; both source patches are validated before writing.")
        return 3
    if updated_optical == original_optical and updated_disc == original_disc:
        print("V32 is already installed. No files were changed.")
        return 0
    if args.dry_run:
        print("DRY RUN PASSED. No files were changed.")
        print("  - Restore the true corona only during totality.")
        print("  - Keep the full lunar texture hidden during all eclipse overlap.")
        print("  - Blacken the complete solar disc at totality (no residual photosphere rim).")
        print("  - Keep only the real exposed solar crescent during partiality.")
        print("  - Preserve the totality sky ambience and Diamond Ring / Bailey's Beads.")
        return 0
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[Path] = []
    try:
        if updated_optical != original_optical:
            backups.append(write_atomic(OPTICAL_TARGET, updated_optical, stamp))
        if updated_disc != original_disc:
            backups.append(write_atomic(DISC_TARGET, updated_disc, stamp))
    except Exception as exc:
        for backup in reversed(backups):
            target = OPTICAL_TARGET if backup.name.startswith("eclipse-optical-effects.ts.") else DISC_TARGET
            shutil.copy2(backup, target)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("Any file already changed was restored from its backup.")
        return 4
    print("V32 installed successfully.")
    print("  - The actual corona texture is visible during true totality only.")
    print("  - Lunar texture remains hidden during all partial/total eclipse overlap.")
    print("  - Full totality blacks the entire solar photosphere without a thin rim.")
    print("  - Partial phases show the actual exposed solar crescent, not lunar texture.")
    for backup in backups:
        print(f"Backup: {backup.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
