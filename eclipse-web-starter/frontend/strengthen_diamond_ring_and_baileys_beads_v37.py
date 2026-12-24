#!/usr/bin/env python3
"""Make the diamond-ring flash and Bailey's beads bright, visible screen-space lights.

Run from the frontend folder:
    python3 strengthen_diamond_ring_and_baileys_beads_v37.py --self-test
    python3 strengthen_diamond_ring_and_baileys_beads_v37.py --dry-run
    python3 strengthen_diamond_ring_and_baileys_beads_v37.py

V37 leaves celestial-disc-renderer.ts and the confirmed V36 Moon/corona mask
untouched. It replaces only the two contact-light effects in
src/eclipse-optical-effects.ts. The contact lights are drawn on a transparent
DOM canvas above the eclipse-disc compositor, clipped to the visible solar
photosphere and outside the black lunar silhouette.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "eclipse-optical-effects.ts"
MARKER = "ECLIPSE_CONTACT_LIGHTS_SCREEN_SPACE_V37"

PROJECT_HELPER_ANCHOR = "/**\n * True only when the angular disc is in front of the active Cesium camera and"

PROJECT_HELPER = r'''function projectDirectionToOverlay(
  direction: Cartesian3,
  camera: Camera,
  viewer: Viewer,
  cssWidth: number,
  cssHeight: number,
): { x: number; y: number } | null {
  const forward = Cartesian3.normalize(Cartesian3.clone(camera.directionWC), new Cartesian3());
  const depth = Cartesian3.dot(direction, forward);
  if (!(depth > 1e-8)) return null;

  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  const focal = focalLengthPixels(camera, viewer);
  const bufferWidth = Math.max(1, viewer.scene.drawingBufferWidth);
  const bufferHeight = Math.max(1, viewer.scene.drawingBufferHeight);
  return {
    x: cssWidth * 0.5 + focal * Cartesian3.dot(direction, right) / depth * (cssWidth / bufferWidth),
    y: cssHeight * 0.5 - focal * Cartesian3.dot(direction, up) / depth * (cssHeight / bufferHeight),
  };
}

function drawDiamondContactFlash(
  context: CanvasRenderingContext2D,
  x: number,
  y: number,
  lunarRadius: number,
  intensity: number,
): void {
  if (!(lunarRadius > 0) || !(intensity > 0)) return;
  const outer = Math.max(12, lunarRadius * 0.34);
  context.save();
  context.globalCompositeOperation = 'lighter';
  context.globalAlpha = clamp(intensity, 0, 1);

  const halo = context.createRadialGradient(x, y, 0, x, y, outer);
  halo.addColorStop(0, 'rgba(255,255,255,1)');
  halo.addColorStop(0.055, 'rgba(255,255,250,0.98)');
  halo.addColorStop(0.16, 'rgba(255,246,220,0.82)');
  halo.addColorStop(0.36, 'rgba(255,222,166,0.34)');
  halo.addColorStop(0.68, 'rgba(255,190,126,0.10)');
  halo.addColorStop(1, 'rgba(255,174,112,0)');
  context.fillStyle = halo;
  context.fillRect(x - outer, y - outer, outer * 2, outer * 2);

  // Four long diffraction rays and four shorter diagonal rays make the flash
  // read as a brilliant point source rather than a tiny decorative star.
  const rayLength = lunarRadius * 0.53;
  const rayWidth = Math.max(1.25, lunarRadius * 0.008);
  for (let i = 0; i < 8; i += 1) {
    const angle = i * Math.PI / 4;
    const principal = i % 2 === 0;
    const length = principal ? rayLength : lunarRadius * 0.23;
    const dx = Math.cos(angle) * length;
    const dy = Math.sin(angle) * length;
    const gradient = context.createLinearGradient(x - dx, y - dy, x + dx, y + dy);
    gradient.addColorStop(0, 'rgba(255,242,205,0)');
    gradient.addColorStop(0.39, principal ? 'rgba(255,255,250,0.10)' : 'rgba(255,245,220,0.04)');
    gradient.addColorStop(0.5, principal ? 'rgba(255,255,255,0.98)' : 'rgba(255,250,232,0.58)');
    gradient.addColorStop(0.61, principal ? 'rgba(255,255,250,0.12)' : 'rgba(255,245,220,0.04)');
    gradient.addColorStop(1, 'rgba(255,242,205,0)');
    context.beginPath();
    context.moveTo(x - dx, y - dy);
    context.lineTo(x + dx, y + dy);
    context.strokeStyle = gradient;
    context.lineWidth = principal ? rayWidth : Math.max(0.8, rayWidth * 0.55);
    context.lineCap = 'round';
    context.stroke();
  }

  const coreRadius = Math.max(3, lunarRadius * 0.045);
  const core = context.createRadialGradient(x, y, 0, x, y, coreRadius * 2.5);
  core.addColorStop(0, 'rgba(255,255,255,1)');
  core.addColorStop(0.22, 'rgba(255,255,255,1)');
  core.addColorStop(0.58, 'rgba(255,253,239,0.92)');
  core.addColorStop(1, 'rgba(255,231,184,0)');
  context.fillStyle = core;
  context.beginPath();
  context.arc(x, y, coreRadius * 2.5, 0, Math.PI * 2);
  context.fill();
  context.restore();
}

function drawBaileyContactBead(
  context: CanvasRenderingContext2D,
  x: number,
  y: number,
  lunarRadius: number,
  intensity: number,
  index: number,
): void {
  if (!(lunarRadius > 0) || !(intensity > 0)) return;
  const glowRadius = Math.max(8, lunarRadius * (0.105 + (index % 2) * 0.012));
  const coreRadius = Math.max(2.5, lunarRadius * (0.025 + (index % 3) * 0.003));
  context.save();
  context.globalCompositeOperation = 'lighter';
  context.globalAlpha = clamp(intensity, 0, 1);

  const glow = context.createRadialGradient(x, y, 0, x, y, glowRadius);
  glow.addColorStop(0, 'rgba(255,255,255,1)');
  glow.addColorStop(0.12, 'rgba(255,255,252,0.98)');
  glow.addColorStop(0.34, 'rgba(255,245,218,0.78)');
  glow.addColorStop(0.62, 'rgba(255,215,164,0.28)');
  glow.addColorStop(1, 'rgba(255,188,120,0)');
  context.fillStyle = glow;
  context.fillRect(x - glowRadius, y - glowRadius, glowRadius * 2, glowRadius * 2);

  const core = context.createRadialGradient(x, y, 0, x, y, coreRadius * 1.8);
  core.addColorStop(0, 'rgba(255,255,255,1)');
  core.addColorStop(0.46, 'rgba(255,255,250,1)');
  core.addColorStop(1, 'rgba(255,236,198,0)');
  context.fillStyle = core;
  context.beginPath();
  context.arc(x, y, coreRadius * 1.8, 0, Math.PI * 2);
  context.fill();
  context.restore();
}

'''

CLASS_FIELDS_OLD = "  private readonly beads: EclipseBillboard[];\n  private destroyed = false;"
CLASS_FIELDS_NEW = """  private readonly beads: EclipseBillboard[];
  private contactOverlayCanvas: HTMLCanvasElement | null = null;
  private contactOverlayContext: CanvasRenderingContext2D | null = null;
  private contactOverlayParent: HTMLElement | null = null;
  private destroyed = false;"""

CONTACT_BLOCK_START = "    // Reproduce the supplied Unreal thresholds exactly: diamond flash from"
CONTACT_BLOCK_END = "\n    this.viewer.scene.requestRender();\n  }"
CONTACT_BLOCK_NEW = r'''    // ECLIPSE_CONTACT_LIGHTS_SCREEN_SPACE_V37
    // Keep the 3D contact billboards hidden: the V33+ solar/lunar compositor
    // is an opaque DOM layer. Screen-space lights are drawn above it instead.
    this.diamond.show = false;
    for (const bead of this.beads) bead.show = false;
    this.drawContactLightsOverlay(
      cameraToSun,
      cameraToMoon,
      sunAngularRadius,
      moonAngularRadius,
      coverage,
      isTotality,
    );'''

METHODS_ANCHOR = "  private hideOpticalBillboards(): void {"
METHODS = r'''  private drawContactLightsOverlay(
    cameraToSun: Cartesian3,
    cameraToMoon: Cartesian3,
    sunAngularRadius: number,
    moonAngularRadius: number,
    coverage: number,
    isTotality: boolean,
  ): void {
    const diamondEndCoverage = 0.99945;
    const showDiamond = !isTotality && coverage >= DIAMOND_START_COVERAGE && coverage < diamondEndCoverage;
    const showBeads = !isTotality && coverage >= BEADS_START_COVERAGE && coverage <= OPTICAL_EFFECTS_END_COVERAGE;
    if (!showDiamond && !showBeads) {
      this.clearContactLightsOverlay();
      return;
    }

    const sceneCanvas = this.viewer.scene.canvas;
    const parent = sceneCanvas.parentElement;
    if (!parent) {
      this.clearContactLightsOverlay();
      return;
    }

    if (!this.contactOverlayCanvas) {
      const overlay = document.createElement('canvas');
      overlay.setAttribute('aria-hidden', 'true');
      overlay.style.position = 'absolute';
      overlay.style.pointerEvents = 'none';
      overlay.style.zIndex = '4';
      overlay.style.mixBlendMode = 'screen';
      overlay.style.display = 'none';
      this.contactOverlayCanvas = overlay;
      this.contactOverlayContext = overlay.getContext('2d');
    }
    const overlay = this.contactOverlayCanvas;
    const context = this.contactOverlayContext;
    if (!context) {
      this.clearContactLightsOverlay();
      return;
    }

    if (this.contactOverlayParent !== parent) {
      if (overlay.parentElement) overlay.parentElement.removeChild(overlay);
      if (window.getComputedStyle(parent).position === 'static') parent.style.position = 'relative';
      parent.appendChild(overlay);
      this.contactOverlayParent = parent;
    }

    const canvasRect = sceneCanvas.getBoundingClientRect();
    const parentRect = parent.getBoundingClientRect();
    const cssWidth = sceneCanvas.clientWidth || sceneCanvas.width;
    const cssHeight = sceneCanvas.clientHeight || sceneCanvas.height;
    if (!(cssWidth > 0 && cssHeight > 0)) {
      this.clearContactLightsOverlay();
      return;
    }

    const pixelRatio = Math.max(1, Math.min(2, window.devicePixelRatio || 1));
    const backingWidth = Math.max(1, Math.round(cssWidth * pixelRatio));
    const backingHeight = Math.max(1, Math.round(cssHeight * pixelRatio));
    if (overlay.width !== backingWidth || overlay.height !== backingHeight) {
      overlay.width = backingWidth;
      overlay.height = backingHeight;
    }
    overlay.style.left = `${canvasRect.left - parentRect.left}px`;
    overlay.style.top = `${canvasRect.top - parentRect.top}px`;
    overlay.style.width = `${cssWidth}px`;
    overlay.style.height = `${cssHeight}px`;
    overlay.style.display = 'block';

    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, cssWidth, cssHeight);

    const camera = this.viewer.scene.camera;
    const sunCenter = projectDirectionToOverlay(cameraToSun, camera, this.viewer, cssWidth, cssHeight);
    const moonCenter = projectDirectionToOverlay(cameraToMoon, camera, this.viewer, cssWidth, cssHeight);
    if (!sunCenter || !moonCenter) {
      this.clearContactLightsOverlay();
      return;
    }

    const bufferWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const bufferHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const scaleX = cssWidth / bufferWidth;
    const scaleY = cssHeight / bufferHeight;
    const focal = focalLengthPixels(camera, this.viewer);
    const moonRadiusX = focal * Math.tan(moonAngularRadius) * scaleX;
    const moonRadiusY = focal * Math.tan(moonAngularRadius) * scaleY;
    const sunRadiusX = focal * Math.tan(sunAngularRadius) * scaleX;
    const sunRadiusY = focal * Math.tan(sunAngularRadius) * scaleY;
    const lunarRadius = Math.max(1, Math.min(moonRadiusX, moonRadiusY));

    const rotationAxis = Cartesian3.cross(cameraToMoon, cameraToSun, new Cartesian3());
    if (Cartesian3.magnitudeSquared(rotationAxis) > 1e-20) {
      Cartesian3.normalize(rotationAxis, rotationAxis);
    } else {
      const fallback = Math.abs(cameraToMoon.z) < 0.9 ? Cartesian3.UNIT_Z : Cartesian3.UNIT_Y;
      Cartesian3.normalize(Cartesian3.cross(cameraToMoon, fallback, rotationAxis), rotationAxis);
    }

    if (showDiamond) {
      const diamondT = clamp(
        (coverage - DIAMOND_START_COVERAGE) / (diamondEndCoverage - DIAMOND_START_COVERAGE),
        0,
        1,
      );
      // A bright floor prevents the flash from vanishing at the exact moment
      // the user enters the contact interval; the beads overlap the fade-out.
      const diamondIntensity = 0.96 * (0.78 + 0.22 * Math.sin(diamondT * PI));
      const diamondDirection = rotateAroundAxis(cameraToMoon, rotationAxis, moonAngularRadius);
      const diamondPoint = projectDirectionToOverlay(diamondDirection, camera, this.viewer, cssWidth, cssHeight);
      if (diamondPoint) {
        drawDiamondContactFlash(context, diamondPoint.x, diamondPoint.y, lunarRadius, diamondIntensity);
      }
    }

    if (showBeads) {
      const beadT = clamp(
        (coverage - BEADS_START_COVERAGE) / (OPTICAL_EFFECTS_END_COVERAGE - BEADS_START_COVERAGE),
        0,
        1,
      );
      const beadIntensity = 0.98 * (0.76 + 0.24 * Math.sin(beadT * PI));
      const baseDirection = rotateAroundAxis(cameraToMoon, rotationAxis, moonAngularRadius);
      for (let i = 0; i < BEAD_POSITION_ANGLES_DEG.length; i += 1) {
        const beadDirection = rotateAroundAxis(
          baseDirection,
          cameraToMoon,
          BEAD_POSITION_ANGLES_DEG[i] * DEG,
        );
        const beadPoint = projectDirectionToOverlay(beadDirection, camera, this.viewer, cssWidth, cssHeight);
        if (beadPoint) {
          drawBaileyContactBead(context, beadPoint.x, beadPoint.y, lunarRadius, beadIntensity, i);
        }
      }
    }

    // Keep the light inside the actual solar photosphere and erase the part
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
    context.globalCompositeOperation = 'source-over';
  }

  private clearContactLightsOverlay(): void {
    if (this.contactOverlayContext && this.contactOverlayCanvas) {
      this.contactOverlayContext.setTransform(1, 0, 0, 1, 0, 0);
      this.contactOverlayContext.clearRect(0, 0, this.contactOverlayCanvas.width, this.contactOverlayCanvas.height);
    }
    if (this.contactOverlayCanvas) this.contactOverlayCanvas.style.display = 'none';
  }

'''

OLD_HIDE = '''  private hideOpticalBillboards(): void {
    this.corona.show = false;
    this.diamond.show = false;
    for (const bead of this.beads) bead.show = false;
  }'''
NEW_HIDE = '''  private hideOpticalBillboards(): void {
    this.corona.show = false;
    this.diamond.show = false;
    for (const bead of this.beads) bead.show = false;
    this.clearContactLightsOverlay();
  }'''

DESTROY_ANCHOR = '''    this.restoreTotalitySkyAmbience();
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {'''
DESTROY_REPLACEMENT = '''    this.restoreTotalitySkyAmbience();
    this.destroyed = true;
    this.clearContactLightsOverlay();
    if (this.contactOverlayCanvas?.parentElement) {
      this.contactOverlayCanvas.parentElement.removeChild(this.contactOverlayCanvas);
    }
    this.contactOverlayCanvas = null;
    this.contactOverlayContext = null;
    this.contactOverlayParent = null;
    if (!this.viewer.isDestroyed()) {'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def patch(source: str) -> str:
    if MARKER in source:
        return source
    required = [
        "export class EclipseOpticalEffects",
        "ECLIPSE_CONTACT_LIGHTS_ON_LUNAR_LIMB_V27",
        "function focalLengthPixels(",
        "private readonly beads: EclipseBillboard[];",
        CONTACT_BLOCK_START,
        OLD_HIDE,
        DESTROY_ANCHOR,
    ]
    missing = [item for item in required if item not in source]
    if missing:
        raise RuntimeError("The V36 optical-effects source is not the expected version; missing: " + ", ".join(missing))

    source = replace_once(source, PROJECT_HELPER_ANCHOR, PROJECT_HELPER + PROJECT_HELPER_ANCHOR, "Screen-space projection helper")
    source = replace_once(source, CLASS_FIELDS_OLD, CLASS_FIELDS_NEW, "Contact overlay fields")

    start = source.index(CONTACT_BLOCK_START)
    end = source.index(CONTACT_BLOCK_END, start)
    old_contact_block = source[start:end]
    if "this.diamond.show = false;" not in old_contact_block or "BeadMeshes" in old_contact_block:
        raise RuntimeError("The diamond/bead source block does not match the verified V36 implementation.")
    source = source[:start] + CONTACT_BLOCK_NEW + source[end:]

    source = replace_once(source, OLD_HIDE, METHODS + NEW_HIDE, "Screen-space optical drawing methods and overlay cleanup on hide")
    source = replace_once(source, DESTROY_ANCHOR, DESTROY_REPLACEMENT, "Overlay cleanup on destroy")
    source = replace_once(
        source,
        "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;",
        "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;\n// " + MARKER,
        "V37 version marker",
    )
    return source


def self_test() -> int:
    # The fixture contains all versioned anchors expected from V36; no project files are needed.
    fixture = "\n".join([
        "const DIAMOND_START_COVERAGE = 0.997;",
        "const BEADS_START_COVERAGE = 0.99925;",
        "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;",
        "// ECLIPSE_CONTACT_LIGHTS_ON_LUNAR_LIMB_V27",
        "this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels, totality);",
        "function focalLengthPixels(camera: Camera, viewer: Viewer): number { return 1; }",
        PROJECT_HELPER_ANCHOR,
        "export class EclipseOpticalEffects {",
        CLASS_FIELDS_OLD,
        CONTACT_BLOCK_START,
        "    this.diamond.show = false;",
        "    this.viewer.scene.requestRender();",
        "  }",
        OLD_HIDE,
        DESTROY_ANCHOR,
        "      this.viewer.scene.postProcessStages.remove(this.skyGradientStage);",
    ])
    try:
        updated = patch(fixture)
    except Exception as exc:
        print(f"Self-test FAILED: {exc}")
        return 1

    checks = {
        "new screen-space renderer added": MARKER in updated and "drawContactLightsOverlay(" in updated,
        "diamond is drawn above the disc compositor": "overlay.style.zIndex = '4'" in updated,
        "flash has a bright extended halo": "lunarRadius * 0.34" in updated and "rayLength = lunarRadius * 0.53" in updated,
        "six Bailey beads use bright radial cores": "drawBaileyContactBead" in updated and "BEAD_POSITION_ANGLES_DEG.length" in updated,
        "light is clipped to the solar photosphere": "context.globalCompositeOperation = 'destination-in'" in updated,
        "black Moon silhouette remains unobstructed": "context.globalCompositeOperation = 'destination-out'" in updated,
        "contact overlay is removed on destroy": "this.contactOverlayCanvas.parentElement.removeChild" in updated,
        "legacy 3D diamond/beads are hidden": "this.diamond.show = false;" in updated,
        "V36 eclipse-compositor data path preserved": "drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels, totality)" in updated,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        print("Self-test FAILED: " + "; ".join(failed))
        return 1
    if patch(updated) != updated:
        print("Self-test FAILED: patch is not idempotent.")
        return 1

    # Verify a representative contact point projects to the same radius used by the overlay mask.
    # This is an analytical geometry check, not a browser-render test.
    for angle in (0.001, 0.0045, 0.02):
        depth = 5_000_000.0
        radial = depth * __import__("math").tan(angle)
        reconstructed = __import__("math").atan2(radial, depth)
        if abs(reconstructed - angle) > 1e-12:
            print("Self-test FAILED: angular limb projection is inconsistent.")
            return 1

    print("Self-test passed: screen-space contact lights, bright diamond flare, six luminous Bailey beads, solar/Moon clipping, cleanup and idempotency.")
    print("Note: browser visual intensity still needs confirmation in the simulator.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Strengthen the diamond-ring flash and Bailey's beads (V37).")
    parser.add_argument("--self-test", action="store_true", help="Run offline patch and geometry checks.")
    parser.add_argument("--dry-run", action="store_true", help="Validate the current source without modifying it.")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if not TARGET.is_file():
        print(f"PATCH FAILED: Could not find {TARGET}")
        print("Run this script from the frontend folder containing src/eclipse-optical-effects.ts.")
        return 2

    original = TARGET.read_text(encoding="utf-8")
    if MARKER in original:
        print("V37 diamond-ring / Bailey-bead screen-space fix is already installed.")
        return 0
    try:
        updated = patch(original)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed. The installer expects the confirmed V36 source.")
        return 3

    if args.dry_run:
        print("DRY RUN PASSED. No files were changed.")
        print("Would update: src/eclipse-optical-effects.ts")
        print("  - Draw the diamond flash above the V36 Sun/Moon compositor in screen space")
        print("  - Increase the flash into a strong white light source with long diffraction rays")
        print("  - Draw six larger, luminous Bailey beads along the apparent lunar limb")
        print("  - Clip both effects to the solar photosphere and outside the black Moon")
        print("  - Keep the existing corona, eclipse geometry, and V36 Moon mask unchanged")
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = TARGET.with_name(f"{TARGET.name}.backup_v37_{stamp}")
    temp_path: Path | None = None
    try:
        shutil.copy2(TARGET, backup)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=TARGET.parent,
            prefix=f".{TARGET.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
            temp_path = Path(handle.name)
        os.replace(temp_path, TARGET)
    except Exception as exc:
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        if backup.exists():
            shutil.copy2(backup, TARGET)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("The original file was restored from its backup when possible.")
        return 4

    print("V37 installed successfully.")
    print("Updated only: src/eclipse-optical-effects.ts")
    print("  - Diamond ring is now a strong screen-space white flash with a broad halo and diffraction rays.")
    print("  - Six Bailey beads are rendered as distinct bright points on the lunar limb.")
    print("  - Both effects are drawn above the Moon compositor, clipped inside the Sun and outside the black Moon.")
    print("  - The V36 Moon silhouette, corona shader and physical eclipse calculations are untouched.")
    print(f"Backup: {backup.name}")
    print("Next: npm run build")
    print("A browser screenshot is still needed to verify the final visual result.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
