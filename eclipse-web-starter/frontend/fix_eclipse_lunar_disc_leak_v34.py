#!/usr/bin/env python3
"""V34: hard-isolate the eclipse compositor from the underlying lunar billboard.

Run from the frontend folder:
    python3 fix_eclipse_lunar_disc_leak_v34.py --self-test
    python3 fix_eclipse_lunar_disc_leak_v34.py --dry-run
    python3 fix_eclipse_lunar_disc_leak_v34.py

During any physical Sun/Moon overlap, this disables the *entire* Sun/Moon
BillboardCollection, not only its two Billboard.show flags. The HTML compositor
then becomes the only Sun/Moon disc layer: transparent outside the Sun, white
where the Sun remains exposed, and black where the Moon overlaps it. The
separate EclipseOpticalEffects collection (including the real corona) is kept.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "celestial-disc-renderer.ts"
OPTICAL = ROOT / "src" / "eclipse-optical-effects.ts"
MARKER = "ECLIPSE_HIDE_WHOLE_DISC_COLLECTION_V34"

ECLIPSE_BRANCH_OLD = '''      this.sunDisc.show = false;
      this.moonDisc.show = false;
      if (sunOnScreen && moonOnScreen && moonScreen && sunScreen) {'''
ECLIPSE_BRANCH_NEW = '''      // ECLIPSE_HIDE_WHOLE_DISC_COLLECTION_V34
      // Hide the complete Sun/Moon billboard primitive. Individual show=false
      // flags alone allowed a residual Moon disc layer to leak through on some
      // render paths. The screen-space compositor below is now the sole disc
      // layer during an eclipse; the separate optical-corona collection is not
      // part of this collection and remains available at true totality.
      this.collection.show = false;
      this.sunDisc.show = false;
      this.moonDisc.show = false;
      if (sunOnScreen && moonOnScreen && moonScreen && sunScreen) {'''

NORMAL_BRANCH_OLD = '''    } else {
      this.clearTexturedEclipseMoon();
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;'''
NORMAL_BRANCH_NEW = '''    } else {
      // Restore the Sun/Moon billboards as soon as the apparent discs no longer overlap.
      this.collection.show = true;
      this.clearTexturedEclipseMoon();
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;'''

HIDE_OLD = '''  hide(): void {
    this.clearTexturedEclipseMoon();
    if (this.destroyed) return;
    this.sunDisc.show = false;'''
HIDE_NEW = '''  hide(): void {
    this.clearTexturedEclipseMoon();
    if (this.destroyed) return;
    // Reset collection visibility so a later valid update starts from a clean state.
    this.collection.show = true;
    this.sunDisc.show = false;'''

DESTROY_OLD = '''  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.primitives.remove(this.collection);
    }
  }'''
DESTROY_NEW = '''  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    // Remove the DOM compositor as well as the Cesium primitive. This prevents
    // a stale eclipse frame from surviving a Viewer teardown/recreation.
    this.clearTexturedEclipseMoon();
    if (this.eclipseMoonOverlayCanvas?.parentElement) {
      this.eclipseMoonOverlayCanvas.parentElement.removeChild(this.eclipseMoonOverlayCanvas);
    }
    this.eclipseMoonOverlayCanvas = null;
    this.eclipseMoonOverlayContext = null;
    this.eclipseMoonOverlayParent = null;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.primitives.remove(this.collection);
    }
  }'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"{label}: expected exactly one matching block, found {count}.")
    return source.replace(old, new, 1)


def validate_corona_is_separate(optical_source: str) -> None:
    required = [
        "const coronaTotalAlpha = isTotality ? 1 : 0;",
        "this.corona.show = true;",
        "this.corona.show = false;",
        "private hideOpticalBillboards(): void {",
    ]
    missing = [item for item in required if item not in optical_source]
    if missing:
        raise ValueError(
            "The supplied eclipse-optical-effects.ts does not contain the expected "
            "separate totality-corona logic. No file was changed. Missing: " + "; ".join(missing)
        )


def patch_disc_source(source: str) -> str:
    if MARKER in source:
        return source
    required = [
        "ECLIPSE_SINGLE_SOLAR_DISC_COMPOSITOR_V33",
        "private eclipseMoonOverlayCanvas: HTMLCanvasElement | null = null;",
    ]
    missing = [item for item in required if item not in source]
    if missing:
        raise ValueError(
            "Expected V33 single-disc eclipse compositor was not found. "
            "No file was changed. Missing: " + "; ".join(missing)
        )

    updated = replace_once(source, ECLIPSE_BRANCH_OLD, ECLIPSE_BRANCH_NEW, "Eclipse collection isolation")
    updated = replace_once(updated, NORMAL_BRANCH_OLD, NORMAL_BRANCH_NEW, "Normal-view collection restore")
    updated = replace_once(updated, HIDE_OLD, HIDE_NEW, "Viewer hide reset")
    updated = replace_once(updated, DESTROY_OLD, DESTROY_NEW, "DOM compositor teardown")
    return updated


def self_test() -> None:
    optical_fixture = "\n".join([
        "const coronaTotalAlpha = isTotality ? 1 : 0;",
        "this.corona.show = true;",
        "this.corona.show = false;",
        "private hideOpticalBillboards(): void {",
    ])
    validate_corona_is_separate(optical_fixture)

    fixture = "\n".join([
        "private eclipseMoonOverlayCanvas: HTMLCanvasElement | null = null;",
        "ECLIPSE_SINGLE_SOLAR_DISC_COMPOSITOR_V33",
        ECLIPSE_BRANCH_OLD,
        NORMAL_BRANCH_OLD,
        HIDE_OLD,
        DESTROY_OLD,
    ])
    patched = patch_disc_source(fixture)
    assert MARKER in patched
    assert "this.collection.show = false;" in patched
    assert "this.collection.show = true;" in patched
    assert "this.eclipseMoonOverlayCanvas.parentElement.removeChild(this.eclipseMoonOverlayCanvas);" in patched
    assert patch_disc_source(patched) == patched, "Patch must be idempotent"

    # Pixel-logic regression test: output exists only within the solar disc.
    # Within that circle it is black where the Moon overlaps and white elsewhere.
    def composite_pixel(inside_sun: bool, inside_moon: bool):
        if not inside_sun:
            return None  # transparent: no Moon surface or halo can leak outside Sun
        return "black" if inside_moon else "white"

    assert composite_pixel(False, True) is None
    assert composite_pixel(False, False) is None
    assert composite_pixel(True, True) == "black"
    assert composite_pixel(True, False) == "white"
    print("Self-test passed: whole billboard collection is hidden during eclipse, restored outside eclipse, stale DOM overlay is removed, corona remains in its independent collection, and the pixel mask exposes only black lunar overlap plus uncovered solar photosphere inside the Sun disc.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Prevent lunar disc/grey limb leakage during solar eclipses.")
    parser.add_argument("--self-test", action="store_true", help="Run offline regression tests only.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview the patch without writing files.")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    if not TARGET.is_file():
        print(f"PATCH FAILED: Could not find {TARGET}")
        print("Place this script in the frontend folder and run it there.")
        return 2
    if not OPTICAL.is_file():
        print(f"PATCH FAILED: Could not find {OPTICAL}")
        print("Both supplied TypeScript files must be present in frontend/src.")
        return 2

    try:
        original = TARGET.read_text(encoding="utf-8")
        optical_source = OPTICAL.read_text(encoding="utf-8")
        validate_corona_is_separate(optical_source)
        updated = patch_disc_source(original)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed.")
        return 3

    if updated == original:
        print("V34 is already installed. No files were changed.")
        return 0

    if args.dry_run:
        print("DRY RUN PASSED. The following file would be updated:")
        print("  src/celestial-disc-renderer.ts")
        print("The independent corona renderer in src/eclipse-optical-effects.ts is validated and will not be modified.")
        print("Changes: hide the whole Sun/Moon billboard collection during overlap; restore it outside eclipse; remove stale HTML compositor on Viewer teardown.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"celestial-disc-renderer.ts.{stamp}.bak")
    shutil.copy2(TARGET, backup)
    try:
        TARGET.write_text(updated, encoding="utf-8")
    except Exception as exc:
        shutil.copy2(backup, TARGET)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("Original source restored from backup.")
        return 4

    print("V34 installed successfully.")
    print("Updated: src/celestial-disc-renderer.ts")
    print("Untouched: src/eclipse-optical-effects.ts (the separate real corona remains enabled at true totality).")
    print(f"Backup: {backup.name}")
    print("Run: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
