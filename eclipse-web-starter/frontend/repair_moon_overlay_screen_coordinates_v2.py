#!/usr/bin/env python3
"""Repair the Moon eclipse overlay's centered-screen to CSS-canvas conversion.

Place this file in frontend/ and run:
    python3 repair_moon_overlay_screen_coordinates_v2.py
    npm run build

The patch is intentionally limited to CelestialDiscRenderer.drawTexturedEclipseMoon().
It preserves DE440 vectors, the V3.1 visibility gate, the Moon phase calculation,
optical effects, and the twilight stage.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
MARKER = "MOON_OVERLAY_CENTERED_SCREEN_TO_CSS_COORDINATES_V2"
START = "  private drawTexturedEclipseMoon("
END = "  private clearTexturedEclipseMoon(): void {"

METHOD = r'''  // MOON_OVERLAY_CENTERED_SCREEN_TO_CSS_COORDINATES_V2
  // projectDirectionToScreen() returns pixels relative to the viewport centre,
  // with +Y pointing up. Canvas uses a top-left origin and +Y pointing down.
  // Convert both axes and drawing-buffer pixels to CSS pixels before drawing.
  private drawTexturedEclipseMoon(
    sunScreen: { x: number; y: number },
    moonScreen: { x: number; y: number },
    sunDiameter: number,
    moonDiameter: number,
  ): void {
    const sceneCanvas = this.viewer.scene.canvas;
    const parent = sceneCanvas.parentElement;
    if (
      !parent ||
      !this.moonCanvas ||
      this.moonCanvas.width <= 0 ||
      this.moonCanvas.height <= 0 ||
      !Number.isFinite(sunDiameter) ||
      !Number.isFinite(moonDiameter) ||
      sunDiameter <= 0 ||
      moonDiameter <= 0
    ) {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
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
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
      return;
    }

    if (this.eclipseMoonOverlayParent !== parent) {
      if (this.eclipseMoonOverlayCanvas.parentElement) {
        this.eclipseMoonOverlayCanvas.parentElement.removeChild(this.eclipseMoonOverlayCanvas);
      }
      if (window.getComputedStyle(parent).position === 'static') parent.style.position = 'relative';
      parent.appendChild(overlay);
      this.eclipseMoonOverlayParent = parent;
    }

    const canvasRect = sceneCanvas.getBoundingClientRect();
    const parentRect = parent.getBoundingClientRect();
    const cssWidth = sceneCanvas.clientWidth || sceneCanvas.width;
    const cssHeight = sceneCanvas.clientHeight || sceneCanvas.height;
    const drawingWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const drawingHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    if (cssWidth <= 0 || cssHeight <= 0) {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.blackMoonImageUrl) this.moonDisc.image = this.blackMoonImageUrl;
      this.moonDisc.show = true;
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

    // Convert centered drawing-buffer coordinates to top-left CSS coordinates.
    // The projected Y axis is up, so invert it for Canvas.
    const scaleX = cssWidth / drawingWidth;
    const scaleY = cssHeight / drawingHeight;
    const sunCenterX = cssWidth * 0.5 + sunScreen.x * scaleX;
    const sunCenterY = cssHeight * 0.5 - sunScreen.y * scaleY;
    const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;
    const moonCenterY = cssHeight * 0.5 - moonScreen.y * scaleY;
    const sunWidthCss = sunDiameter * scaleX;
    const sunHeightCss = sunDiameter * scaleY;
    const moonWidthCss = moonDiameter * scaleX;
    const moonHeightCss = moonDiameter * scaleY;

    // First draw the actual phase-lit Moon at its projected screen position.
    context.drawImage(
      this.moonCanvas,
      moonCenterX - moonWidthCss * 0.5,
      moonCenterY - moonHeightCss * 0.5,
      moonWidthCss,
      moonHeightCss,
    );

    // Then blacken only the Moon/Sun intersection. Both ellipses use the exact
    // same coordinate conversion, preventing the overlay from drifting on zoom.
    context.save();
    context.beginPath();
    context.ellipse(
      sunCenterX, sunCenterY,
      sunWidthCss * 0.5, sunHeightCss * 0.5,
      0, 0, Math.PI * 2,
    );
    context.clip();
    context.beginPath();
    context.ellipse(
      moonCenterX, moonCenterY,
      moonWidthCss * 0.5, moonHeightCss * 0.5,
      0, 0, Math.PI * 2,
    );
    context.fillStyle = '#010205';
    context.fill();
    context.restore();
  }

'''


def fail(message: str) -> None:
    print(f"EROARE: {message}", file=sys.stderr)
    raise SystemExit(1)


def locate_frontend() -> Path:
    candidates = [SCRIPT_DIR, Path.cwd().resolve(), SCRIPT_DIR / "frontend", SCRIPT_DIR.parent / "frontend"]
    seen: set[Path] = set()
    for candidate in candidates:
        try:
            candidate = candidate.resolve()
        except OSError:
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "src" / "celestial-disc-renderer.ts").is_file():
            return candidate
    fail("Nu gasesc src/celestial-disc-renderer.ts. Pune scriptul in frontend/.")
    raise AssertionError("unreachable")


def patch(source: str) -> tuple[str, bool]:
    if MARKER in source:
        required = [
            "const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;",
            "const moonCenterY = cssHeight * 0.5 - moonScreen.y * scaleY;",
            "const sunCenterX = cssWidth * 0.5 + sunScreen.x * scaleX;",
            "context.ellipse(",
        ]
        missing = [item for item in required if item not in source]
        if missing:
            fail("Markerul V2 exista, dar patchul pare incomplet: " + ", ".join(missing))
        return source, False

    if source.count("this.drawTexturedEclipseMoon(") != 1:
        fail("Asteptam exact un apel drawTexturedEclipseMoon(); rendererul pare din alta versiune.")
    decl_count = len(re.findall(r"(?m)^\s*private\s+drawTexturedEclipseMoon\s*\(", source))
    if decl_count != 1:
        fail(f"Asteptam exact o metoda drawTexturedEclipseMoon(), am gasit {decl_count}. Ruleaza mai intai repararea metodei lipsa daca metoda nu exista.")
    if "CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1" not in source:
        fail("Nu gasesc markerul de vizibilitate V3.1; nu modific automat o versiune necunoscuta.")
    if source.count(START) != 1 or source.count(END) != 1:
        fail("Nu pot delimita unic metoda drawTexturedEclipseMoon().")
    start = source.index(START)
    end = source.index(END, start)
    if end <= start:
        fail("Ordinea metodelor din CelestialDiscRenderer este invalida.")
    updated = source[:start] + METHOD + source[end:]
    for item in [
        "const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;",
        "const moonCenterY = cssHeight * 0.5 - moonScreen.y * scaleY;",
        "const sunCenterX = cssWidth * 0.5 + sunScreen.x * scaleX;",
        "this.clearTexturedEclipseMoon();",
    ]:
        if item not in updated:
            fail("Verificarea patchului a esuat: " + item)
    if updated.count("private drawTexturedEclipseMoon(") != 1:
        fail("Verificarea metodei restaurate a esuat.")
    return updated, True


def main() -> None:
    frontend = locate_frontend()
    target = frontend / "src" / "celestial-disc-renderer.ts"
    try:
        original = target.read_text(encoding="utf-8")
    except OSError as exc:
        fail(f"Nu pot citi {target}: {exc}")
    updated, changed = patch(original)
    if not changed:
        print("Coordonatele V2 sunt deja instalate; nu este necesara nicio modificare.")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-moon-screen-coordinates-v2-{stamp}")
    try:
        shutil.copy2(target, backup)
        fd, temp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(updated)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
    except Exception as exc:
        try:
            if backup.exists():
                shutil.copy2(backup, target)
        except OSError:
            pass
        fail(f"Nu am putut salva patchul in siguranta: {exc}")

    print("Corectie Moon Overlay V2 instalata cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("Conversie: coordonate relative la centru -> CSS pixels, cu inversarea axei Y.")
    print("Sun si Moon folosesc aceeasi conversie si aceeasi masca de suprapunere.")
    print("Neschimbate: fazele Lunii, pozitiile DE440, V3.1 visibility gate, coroana, Bailey/Diamond si twilight.")
    print("Acum ruleaza: npm run build; daca reuseste, npm run dev.")


if __name__ == "__main__":
    main()
