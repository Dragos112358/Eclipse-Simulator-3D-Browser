#!/usr/bin/env python3
"""Restore the screen-space lunar eclipse overlay method removed from the local renderer.

Place this script in frontend/ and run:
    python3 repair_missing_textured_eclipse_moon_method_v1.py
    npm run build

This repair only restores CelestialDiscRenderer.drawTexturedEclipseMoon().
It preserves the V3.1 camera visibility gate, lunar phase calculations, DE440
positions, twilight post-process, and the separate Cesium optical effects.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
MARKER = "CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1"

METHOD = r'''  // Draw the existing, phase-lit lunar texture above the solar photosphere.
  // The lunar area that overlaps the Sun is then masked to a true black silhouette.
  // The remaining part of the Moon (outside the Sun) keeps the real texture/crescent.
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

    // Keep the overlay in the same CSS-pixel coordinate system as the renderer's
    // projected screen points; use DPR only for backing-store sharpness.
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

    const moonRadius = moonDiameter * 0.5;
    const sunRadius = sunDiameter * 0.5;

    // First pass: render the real lunar texture and illumination phase.
    context.drawImage(
      this.moonCanvas,
      moonScreen.x - moonRadius,
      moonScreen.y - moonRadius,
      moonDiameter,
      moonDiameter,
    );

    // Second pass: turn only the Moon/Sun intersection into a black silhouette.
    context.save();
    context.beginPath();
    context.arc(sunScreen.x, sunScreen.y, sunRadius, 0, Math.PI * 2);
    context.clip();
    context.beginPath();
    context.arc(moonScreen.x, moonScreen.y, moonRadius, 0, Math.PI * 2);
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
    call_count = source.count("this.drawTexturedEclipseMoon(")
    declaration_count = len(re.findall(r"(?m)^\s*private\s+drawTexturedEclipseMoon\s*\(", source))

    if declaration_count == 1:
        return source, False
    if declaration_count > 1:
        fail("Metoda drawTexturedEclipseMoon exista de mai multe ori; nu modific fisierul.")
    if call_count != 1:
        fail(f"Asteptam un singur apel drawTexturedEclipseMoon, am gasit {call_count}. Fisierul pare din alta versiune.")
    if MARKER not in source:
        fail("Nu gasesc markerul V3.1 de vizibilitate. Nu restaurez metoda pe o versiune necunoscuta.")

    required_fields = [
        "private readonly moonDisc:",
        "private readonly blackMoonImageUrl",
        "private moonCanvas",
        "private eclipseMoonOverlayCanvas:",
        "private eclipseMoonOverlayContext:",
        "private eclipseMoonOverlayParent:",
    ]
    missing = [field for field in required_fields if field not in source]
    if missing:
        fail("Rendererul nu mai contine toate campurile necesare overlay-ului: " + ", ".join(missing))

    anchor = "  private clearTexturedEclipseMoon(): void {"
    if source.count(anchor) != 1:
        fail("Nu gasesc unic metoda clearTexturedEclipseMoon() langa locul de restaurare.")
    if source.count("  hide(): void {") != 1:
        fail("Nu gasesc unic metoda hide() pentru a verifica structura clasei.")

    updated = source.replace(anchor, METHOD + anchor, 1)
    if updated.count("private drawTexturedEclipseMoon(") != 1:
        fail("Verificarea metodei restaurate a esuat.")
    if updated.count("this.drawTexturedEclipseMoon(") != 1:
        fail("Apelul metodei s-a schimbat neasteptat.")
    if "this.clearTexturedEclipseMoon();" not in updated:
        fail("Metoda restaurata nu poate curata overlay-ul.")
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
        print("OK: drawTexturedEclipseMoon() exista deja; nu este necesara nicio modificare.")
        print(f"Fisier verificat: {target}")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-restore-eclipse-overlay-{stamp}")
    temp = target.with_name(target.name + ".restore-overlay-v1.tmp")
    try:
        shutil.copy2(target, backup)
        temp.write_text(updated, encoding="utf-8", newline="")
        os.replace(temp, target)
    except OSError as exc:
        try:
            if temp.exists():
                temp.unlink()
            if backup.exists():
                shutil.copy2(backup, target)
        except OSError:
            pass
        fail(f"Nu am putut salva reparatia: {exc}")

    check = target.read_text(encoding="utf-8")
    if check.count("private drawTexturedEclipseMoon(") != 1 or check.count("this.drawTexturedEclipseMoon(") != 1:
        shutil.copy2(backup, target)
        fail("Verificarea finala a esuat; am restaurat backup-ul.")

    print("Metoda drawTexturedEclipseMoon() restaurata cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("Pastrate: gate-ul V3.1, fazele Lunii, overlay-ul de eclipsa, pozitiile DE440 si efectele optice.")
    print("Acum ruleaza: npm run build")


if __name__ == "__main__":
    main()
