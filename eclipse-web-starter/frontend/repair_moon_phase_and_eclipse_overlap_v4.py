#!/usr/bin/env python3
"""Repair lunar phase rendering and solar-eclipse overlap masking (V4).

Run from the frontend directory:
    python3 repair_moon_phase_and_eclipse_overlap_v4.py

This patch is based on the exact celestial-disc-renderer.ts uploaded on
2026-12-19. It keeps the phase-lit Moon billboard visible and paints black only
inside the geometric intersection of the Moon and Sun screen-space discs.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

TARGET = Path(__file__).resolve().parent / "src" / "celestial-disc-renderer.ts"
MARKER = "MOON_PHASE_CONTINUOUS_WITH_BLACK_ONLY_IN_SOLAR_OVERLAP_V4"


class PatchError(Exception):
    pass


def require_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise PatchError(f"Nu pot identifica unic zona '{label}' (aparitii: {count}).")
    return source.replace(old, new, 1)


def replace_between(source: str, start: str, end: str, replacement: str, label: str) -> str:
    start_count = source.count(start)
    end_count = source.count(end)
    if start_count != 1 or end_count != 1:
        raise PatchError(
            f"Nu pot delimita metoda '{label}' (inceput: {start_count}, sfarsit: {end_count})."
        )
    start_at = source.index(start)
    end_at = source.index(end, start_at)
    if end_at <= start_at:
        raise PatchError(f"Ordine invalida pentru metoda '{label}'.")
    return source[:start_at] + replacement + source[end_at:]


def build_patch(source: str) -> str:
    if MARKER in source:
        return source

    required = [
        "LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2",
        "CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1",
        "private drawBlackEclipseOverlap(",
        "private drawTexturedEclipseMoon(",
        "private clearTexturedEclipseMoon(): void",
        "const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;",
    ]
    missing = [item for item in required if item not in source]
    if missing:
        raise PatchError(
            "Fisierul nu corespunde versiunii incarcate. Lipsesc reperele: "
            + "; ".join(missing)
        )

    # Remove the arbitrary +/-3 hour new-Moon suppression window.
    source = replace_between(
        source,
        "// ECLIPSE_NEW_MOON_PHASE_RENDERING_V4\n",
        "export type CelestialDiscFrame = {",
        "",
        "fereastra arbitrara de faza noua",
    )
    source = require_once(
        source,
        "    // At a solar eclipse the Moon is at new phase. Suppress the tiny\n"
        "    // phase crescent for an approximately +/-3 hour conjunction window.\n"
        "    const nearNewMoonEclipseWindow = separation <= ECLIPSE_NEW_MOON_WINDOW_RAD;\n",
        "",
        "calculul ferestrei arbitrare de faza noua",
    )

    # The normal phase-texture must remain on the Moon billboard during overlap.
    branch_start = "    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {\n"
    branch_end = "    // The Moon's photographic phase is only used outside a solar eclipse.\n"
    new_branch = """    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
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
    }

"""
    source = replace_between(source, branch_start, branch_end, new_branch, "ramura de eclipsa")

    source = require_once(
        source,
        "    // The Moon's photographic phase is only used outside a solar eclipse.\n"
        "    // During any overlap, the Moon remains an opaque black silhouette.\n"
        "    if (!eclipsing && !nearNewMoonEclipseWindow && moonScreen && this.moonImage) {\n",
        "    // Recalculate the real lunar phase continuously, including during an eclipse.\n"
        "    // The unlit hemisphere stays transparent; overlap black is drawn separately.\n"
        "    if (moonScreen && this.moonImage) {\n",
        "poarta de actualizare a fazei Lunii",
    )

    # On texture load, always use the current phase texture rather than a black placeholder.
    source = require_once(
        source,
        "      if (this.moonDisc.image !== this.blackMoonImageUrl) {\n"
        "        this.moonDisc.image = this.moonImageUrl;\n"
        "      }\n",
        "      this.moonDisc.image = this.moonImageUrl;\n",
        "incarcarea texturii Lunii",
    )

    # Update the stale comments above the overlap painter.
    source = require_once(
        source,
        "  // Draw only the full black lunar silhouette clipped to the solar photosphere.\n"
        "  // The phase-lit crescent is suppressed around new Moon, outside this overlap.\n"
        "  // The remaining part of the Moon (outside the Sun) keeps the real texture/crescent.\n",
        "  // The Moon billboard retains its real illumination phase. This overlay\n"
        "  // paints opaque black exclusively where the lunar disc covers the Sun.\n",
        "comentariile vechi ale mastii de eclipsa",
    )

    # Replace the overlap painter with a strict intersection mask. Failure to
    # create the overlay clears it; it never falls back to a full black Moon.
    black_overlap_method = r'''  private drawBlackEclipseOverlap(
    sunScreen: { x: number; y: number },
    moonScreen: { x: number; y: number },
    sunDiameter: number,
    moonDiameter: number,
  ): void {
    const sceneCanvas = this.viewer.scene.canvas;
    const parent = sceneCanvas.parentElement;
    if (
      !parent ||
      !Number.isFinite(sunScreen.x) ||
      !Number.isFinite(sunScreen.y) ||
      !Number.isFinite(moonScreen.x) ||
      !Number.isFinite(moonScreen.y) ||
      !Number.isFinite(sunDiameter) ||
      !Number.isFinite(moonDiameter) ||
      sunDiameter <= 0 ||
      moonDiameter <= 0
    ) {
      this.clearTexturedEclipseMoon();
      return;
    }

    if (!this.eclipseMoonOverlayCanvas) {
      this.eclipseMoonOverlayCanvas = document.createElement('canvas');
      this.eclipseMoonOverlayCanvas.setAttribute('aria-hidden', 'true');
      this.eclipseMoonOverlayCanvas.style.position = 'absolute';
      this.eclipseMoonOverlayCanvas.style.pointerEvents = 'none';
      this.eclipseMoonOverlayCanvas.style.zIndex = '3';
      this.eclipseMoonOverlayCanvas.style.display = 'none';
      this.eclipseMoonOverlayContext = this.eclipseMoonOverlayCanvas.getContext('2d');
    }

    const overlay = this.eclipseMoonOverlayCanvas;
    const context = this.eclipseMoonOverlayContext;
    if (!context) {
      this.clearTexturedEclipseMoon();
      return;
    }

    if (this.eclipseMoonOverlayParent !== parent) {
      if (this.eclipseMoonOverlayCanvas.parentElement) {
        this.eclipseMoonOverlayCanvas.parentElement.removeChild(overlay);
      }
      if (window.getComputedStyle(parent).position === 'static') {
        parent.style.position = 'relative';
      }
      parent.appendChild(overlay);
      this.eclipseMoonOverlayParent = parent;
    }

    const canvasRect = sceneCanvas.getBoundingClientRect();
    const parentRect = parent.getBoundingClientRect();
    const cssWidth = sceneCanvas.clientWidth || sceneCanvas.width;
    const cssHeight = sceneCanvas.clientHeight || sceneCanvas.height;
    if (!(cssWidth > 0 && cssHeight > 0)) {
      this.clearTexturedEclipseMoon();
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
    context.imageSmoothingEnabled = true;
    context.imageSmoothingQuality = 'high';

    // Screen projection is centred on the drawing buffer and +Y points up.
    // Convert to canvas-local CSS pixels, where the origin is top-left.
    const bufferWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const bufferHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const scaleX = cssWidth / bufferWidth;
    const scaleY = cssHeight / bufferHeight;
    const sunCenterX = cssWidth * 0.5 + sunScreen.x * scaleX;
    const sunCenterY = cssHeight * 0.5 - sunScreen.y * scaleY;
    const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;
    const moonCenterY = cssHeight * 0.5 - moonScreen.y * scaleY;
    const sunRadiusX = sunDiameter * scaleX * 0.5;
    const sunRadiusY = sunDiameter * scaleY * 0.5;
    const moonRadiusX = moonDiameter * scaleX * 0.5;
    const moonRadiusY = moonDiameter * scaleY * 0.5;

    // Paint black only in (Sun disc) INTERSECTION (Moon disc).
    // All pixels outside this intersection remain fully transparent.
    context.save();
    context.beginPath();
    context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY, 0, 0, Math.PI * 2);
    context.clip();
    context.beginPath();
    context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY, 0, 0, Math.PI * 2);
    context.fillStyle = '#010205';
    context.fill();
    context.restore();
  }

'''
    source = replace_between(
        source,
        "  private drawBlackEclipseOverlap(\n",
        "  // Draw the existing, phase-lit lunar texture above the solar photosphere.\n",
        black_overlap_method,
        "masca neagra limitata la intersectie",
    )

    # Remove the obsolete method which replaced the entire Moon with a black disc.
    source = replace_between(
        source,
        "  // Draw the existing, phase-lit lunar texture above the solar photosphere.\n",
        "  private clearTexturedEclipseMoon(): void {",
        "",
        "comentariile si metoda cu discul lunar complet negru",
    )

    # Remove black-disc canvas assets that no longer have any valid use.
    source = replace_between(
        source,
        "function createBlackMoonCanvas(): HTMLCanvasElement {\n",
        "function createFallbackMoonCanvas(): HTMLCanvasElement {",
        "",
        "canvasul Lunii complet negre",
    )
    source = require_once(
        source,
        "  private readonly blackMoonCanvas = createBlackMoonCanvas();\n"
        "  private readonly blackMoonImageUrl = canvasToDataUrl(this.blackMoonCanvas);\n",
        "",
        "proprietatile pentru discul lunar complet negru",
    )

    # Stamp the update method so installation can be safely repeated.
    source = require_once(
        source,
        "  update(frame: CelestialDiscFrame): void {\n",
        "  update(frame: CelestialDiscFrame): void {\n"
        "    // " + MARKER + "\n",
        "marcajul de instalare",
    )

    forbidden = [
        "blackMoonImageUrl",
        "blackMoonCanvas",
        "createBlackMoonCanvas",
        "nearNewMoonEclipseWindow",
        "ECLIPSE_NEW_MOON_WINDOW_RAD",
        "drawTexturedEclipseMoon",
    ]
    leftovers = [item for item in forbidden if item in source]
    if leftovers:
        raise PatchError("Au ramas referinte la logica veche: " + ", ".join(leftovers))

    return source


def main() -> int:
    if not TARGET.is_file():
        print(f"EROARE: Nu gasesc fisierul: {TARGET}")
        return 2

    try:
        original = TARGET.read_text(encoding="utf-8")
        patched = build_patch(original)
        if patched == original:
            print("V4 este deja instalat. Nu am modificat fisierul.")
            return 0

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = TARGET.with_name(f"{TARGET.name}.backup-moon-overlap-v4-{timestamp}")
        backup.write_text(original, encoding="utf-8", newline="\n")
        TARGET.write_text(patched, encoding="utf-8", newline="\n")
        print("Corectie V4 instalata cu succes.")
        print("- Faza Lunii se actualizeaza continuu, inclusiv in timpul eclipsei.")
        print("- Partea neluminata ramane transparenta.")
        print("- Negrul este desenat numai in intersectia geometrica Luna-Soare.")
        print("- Eliminat discul lunar complet negru si fereastra arbitrara de +/-3 ore.")
        print(f"Backup: {backup.name}")
        return 0
    except (OSError, UnicodeError, PatchError) as exc:
        print(f"EROARE: {exc}")
        print("Nu am scris modificari in fisierul sursa.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
