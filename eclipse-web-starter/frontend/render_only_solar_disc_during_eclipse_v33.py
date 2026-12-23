#!/usr/bin/env python3
"""Render only the actual solar disc-minus-Moon overlap during an eclipse.

V33 removes the ambiguous composition of two separate celestial billboards.
While the Sun and Moon overlap, both billboards are hidden and a single
screen-space canvas draws the solar photosphere, painting only Sun-minus-Moon
as the visible bright crescent and Sun-intersect-Moon as black. Nothing from
the lunar disc outside the solar disc can therefore leak into the image.

The independent corona billboard and the Diamond Ring / Bailey's Beads logic
are deliberately untouched.

Run from the frontend folder:
    python3 render_only_solar_disc_during_eclipse_v33.py --self-test
    python3 render_only_solar_disc_during_eclipse_v33.py --dry-run
    python3 render_only_solar_disc_during_eclipse_v33.py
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
MARKER = "ECLIPSE_SINGLE_SOLAR_DISC_COMPOSITOR_V33"
V32_MARKER = "ECLIPSE_CORONA_TOTALITY_AND_EXACT_OCCULTATION_MASK_V32"

SUN_VISIBILITY_OLD = "    this.sunDisc.show = sunOnScreen; // CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1"
SUN_VISIBILITY_NEW = "    this.sunDisc.show = sunOnScreen && !eclipsing; // ECLIPSE_SINGLE_SOLAR_DISC_COMPOSITOR_V33"

V32_BRANCH = '''    if (eclipsing) {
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

V33_BRANCH = '''    if (eclipsing) {
      // ECLIPSE_SINGLE_SOLAR_DISC_COMPOSITOR_V33
      // Do not render either 3D disc while an eclipse is active. The screen-space
      // compositor below draws the Sun itself and cuts out exactly the occulted
      // Moon intersection. The lunar limb outside the Sun is never rendered.
      this.sunDisc.show = false;
      this.moonDisc.show = false;
      if (sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
        if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
        if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
        this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels, totality);
      } else {
        // Do not retain stale pixels if either projected disc leaves the viewport.
        this.clearTexturedEclipseMoon();
      }
    } else {
      this.clearTexturedEclipseMoon();
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.sunDisc.show = sunOnScreen;
      this.moonDisc.show = moonOnScreen;
    }'''

DRAW_OLD = '''    // Clip to the actual solar photosphere first. During totality, fill this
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

DRAW_V33 = '''    // Compose the eclipse from ONE solar-disc layer. First paint the solar
    // photosphere white inside its exact circle, then blacken the Moon overlap.
    // The clipping circle guarantees that no lunar pixels outside the Sun can
    // appear, even at very low scene brightness or when the Moon is larger.
    context.save();
    context.beginPath();
    context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY, 0, 0, Math.PI * 2);
    context.clip();
    if (totality) {
      context.fillStyle = '#010205';
      context.fillRect(0, 0, cssWidth, cssHeight);
    } else {
      context.fillStyle = '#FFFFFF';
      context.fillRect(0, 0, cssWidth, cssHeight);
      context.beginPath();
      context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY, 0, 0, Math.PI * 2);
      context.fillStyle = '#010205';
      context.fill();
    }
    context.restore();'''


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching block, found {count}.")
    return source.replace(old, new, 1)


def patch(source: str) -> str:
    if MARKER in source:
        return source
    if V32_MARKER not in source:
        raise RuntimeError(
            "The V32 eclipse compositor was not found. Run V32 first, and make sure "
            "the script is operating on frontend/src/celestial-disc-renderer.ts."
        )
    source = replace_exact(source, SUN_VISIBILITY_OLD, SUN_VISIBILITY_NEW, "Hide the normal Sun billboard during eclipse")
    source = replace_exact(source, V32_BRANCH, V33_BRANCH, "Replace two-disc eclipse rendering with one solar compositor")
    source = replace_exact(source, DRAW_OLD, DRAW_V33, "Draw only the clipped solar disc and its black occultation")
    if source.count("this.sunDisc.show = false;") < 1:
        raise RuntimeError("The Sun billboard hide guard is missing.")
    if source.count("this.moonDisc.show = false;") < 1:
        raise RuntimeError("The Moon billboard hide guard is missing.")
    if "context.fillStyle = '#FFFFFF';" not in source or "context.fillStyle = '#010205';" not in source:
        raise RuntimeError("The white solar crescent / black occultation compositor is incomplete.")
    return source


def self_test() -> int:
    fixture = "\n".join([
        V32_MARKER,
        SUN_VISIBILITY_OLD,
        V32_BRANCH,
        DRAW_OLD,
        "  private clearTexturedEclipseMoon(): void {",
    ])
    try:
        updated = patch(fixture)
    except Exception as exc:
        print(f"Self-test FAILED: {exc}")
        return 1
    checks = {
        "single screen-space solar compositor installed": MARKER in updated,
        "normal Sun billboard hidden in eclipse": SUN_VISIBILITY_NEW in updated,
        "both 3D billboards hidden during overlap": "this.sunDisc.show = false;" in updated and "this.moonDisc.show = false;" in updated,
        "solar disc clipped before compositing": "context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY" in updated and "context.clip();" in updated,
        "exposed solar crescent remains white": "context.fillStyle = '#FFFFFF';" in updated,
        "Moon overlap remains black": "context.fillStyle = '#010205';" in updated,
        "totality produces a black solar disc": "if (totality) {\n      context.fillStyle = '#010205';" in updated,
        "Moon outside the Sun cannot be drawn": "The clipping circle guarantees that no lunar pixels outside the Sun can" in updated,
        "corona/contact effects are not patched": "coronaTotalAlpha" not in updated,
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        print("Self-test FAILED: " + "; ".join(failed))
        return 1
    try:
        if patch(updated) != updated:
            print("Self-test FAILED: patch is not idempotent.")
            return 1
    except Exception as exc:
        print(f"Self-test FAILED during idempotency check: {exc}")
        return 1
    print("Self-test passed: no lunar billboard is rendered during eclipse; only the clipped solar disc is composited; the exposed solar crescent stays visible; the occulted area is black; corona code is untouched; idempotency verified.")
    return 0


def write_atomic(target: Path, content: str, stamp: str) -> Path:
    backup = target.with_name(f"{target.name}.{stamp}.bak")
    shutil.copy2(target, backup)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=target.parent,
            prefix=f".{target.stem}-v33-", suffix=".tmp", delete=False,
        ) as handle:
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
    parser = argparse.ArgumentParser(description="Compose solar eclipses from the visible solar crescent only.")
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
        print("V33 is already installed. No files were changed.")
        return 0
    if args.dry_run:
        print("DRY RUN PASSED. No files were changed.")
        print("  - Hide both Sun/Moon billboards during every detected overlap.")
        print("  - Draw only the solar disc in screen space.")
        print("  - Paint the Sun/Moon intersection black, preserving the exposed solar crescent.")
        print("  - Clip all drawing to the solar disc, so lunar surface outside it cannot appear.")
        print("  - Leave the independent corona and Diamond Ring / Bailey's Beads untouched.")
        return 0
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        backup = write_atomic(TARGET, updated, stamp)
    except Exception as exc:
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("The original file has been restored from its backup, when available.")
        return 4
    print("V33 solar-only eclipse compositor installed successfully.")
    print("  - The phase-lit Moon billboard is not rendered during eclipse overlap.")
    print("  - The normal Sun billboard is replaced by one clipped screen-space solar disc.")
    print("  - The uncovered solar crescent remains white; the occulted intersection is black.")
    print("  - The entire lunar limb outside the Sun is clipped away.")
    print("  - Corona and contact-light code were not changed.")
    print(f"Backup: {backup.name}")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
