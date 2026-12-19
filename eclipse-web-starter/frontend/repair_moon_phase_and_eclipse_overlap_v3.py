#!/usr/bin/env python3
"""Correct lunar phase transparency and limit eclipse black to Sun/Moon overlap.

Place this script in frontend/ and run:
    python3 repair_moon_phase_and_eclipse_overlap_v3.py
    npm run build

Changes are restricted to src/celestial-disc-renderer.ts:
- The unilluminated lunar hemisphere becomes transparent (alpha mask).
- The phase texture keeps updating during an eclipse.
- During an eclipse the phase-lit Moon is drawn in screen space, while black is
  painted only inside the geometric intersection of the lunar and solar discs.
- No fallback paints a full black Moon if the overlay cannot be created.
- Screen-centred drawing-buffer coordinates are converted to CSS canvas coords.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
MARKER = "MOON_PHASE_ALPHA_AND_ECLIPSE_OVERLAP_ONLY_V3"
PHASE_START = "function projectLitMoonDisc("
PHASE_END = "function circleOverlapArea("
METHOD_START = "  private drawTexturedEclipseMoon("
METHOD_END = "  private clearTexturedEclipseMoon(): void {"

PHASE_FUNCTION = r'''/** Apply the physical lunar phase and make the unilluminated hemisphere transparent. */
function projectLitMoonDisc(
  source: HTMLCanvasElement,
  camera: Camera,
  moonToSun: Cartesian3,
): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) return source;
  context.drawImage(source, 0, 0);
  const image = context.getImageData(0, 0, DISC_SIZE, DISC_SIZE);
  const pixels = image.data;
  const centre = (DISC_SIZE - 1) * 0.5;
  const invRadius = 1 / centre;
  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  const towardCamera = Cartesian3.normalize(Cartesian3.negate(camera.directionWC, new Cartesian3()), new Cartesian3());
  const light = Cartesian3.normalize(Cartesian3.clone(moonToSun), new Cartesian3());
  const lx = Cartesian3.dot(right, light);
  const ly = Cartesian3.dot(up, light);
  const lz = Cartesian3.dot(towardCamera, light);
  // A tiny smooth transition prevents a jagged terminator but does not leave
  // the night hemisphere visible as a black, opaque crescent.
  const terminatorSoftness = 0.008;

  for (let py = 0; py < DISC_SIZE; py += 1) {
    const ny = (centre - py) * invRadius;
    for (let px = 0; px < DISC_SIZE; px += 1) {
      const nx = (px - centre) * invRadius;
      if (nx * nx + ny * ny > 1) continue;
      const nz = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny));
      const normalDotSun = nx * lx + ny * ly + nz * lz;
      const index = (py * DISC_SIZE + px) * 4;
      const sourceAlpha = pixels[index + 3];
      const litAlpha = clamp(
        (normalDotSun + terminatorSoftness) / (2 * terminatorSoftness),
        0,
        1,
      );
      pixels[index + 3] = Math.round(sourceAlpha * litAlpha);
      if (litAlpha <= 0) continue;

      const diffuse = clamp(normalDotSun, 0, 1);
      const illumination = 0.08 + 0.92 * Math.pow(diffuse, 0.82);
      pixels[index] = Math.round(pixels[index] * illumination);
      pixels[index + 1] = Math.round(pixels[index + 1] * illumination);
      pixels[index + 2] = Math.round(pixels[index + 2] * illumination);
    }
  }
  context.putImageData(image, 0, 0);
  return canvas;
}

'''

ECLIPSE_METHOD = r'''  // MOON_PHASE_ALPHA_AND_ECLIPSE_OVERLAP_ONLY_V3
  // The lunar texture already has alpha=0 on the unilluminated hemisphere.
  // Draw that phase-lit texture at the real projected Moon position, then paint
  // black only in the intersection of the Moon disc and the solar photosphere.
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
      this.moonDisc.show = false;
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
      this.moonDisc.show = false;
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
      this.moonDisc.show = false;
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

    // projectDirectionToScreen() is centred and has +Y upwards; Canvas is
    // top-left based and has +Y downwards. Convert both discs identically.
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

    // Phase texture only: the unilluminated hemisphere is transparent.
    context.drawImage(
      this.moonCanvas,
      moonCenterX - moonWidthCss * 0.5,
      moonCenterY - moonHeightCss * 0.5,
      moonWidthCss,
      moonHeightCss,
    );

    // Opaque black is restricted to the exact Moon ∩ Sun area.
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


def replace_between(source: str, start_token: str, end_token: str, replacement: str, label: str) -> str:
    if source.count(start_token) != 1 or source.count(end_token) != 1:
        fail(f"Nu pot delimita unic {label}; fisierul nu pare din versiunea asteptata.")
    start = source.index(start_token)
    end = source.index(end_token, start + len(start_token))
    if end <= start:
        fail(f"Ordinea blocurilor pentru {label} este invalida.")
    return source[:start] + replacement + source[end:]


def patch(source: str) -> tuple[str, bool]:
    if MARKER in source:
        # Do not silently accept a partially-installed version.
        method_start = source.find(METHOD_START)
        method_end = source.find(METHOD_END, method_start + len(METHOD_START))
        if method_start < 0 or method_end < 0:
            fail("Markerul V3 exista, dar metoda eclipsei nu poate fi delimitata.")
        method = source[method_start:method_end]
        if "context.fillStyle = '#010205';" not in method or "context.drawImage(" not in method:
            fail("Markerul V3 exista, dar metoda de suprapunere pare incompleta.")
        if "const litAlpha = clamp(" not in source:
            fail("Markerul V3 exista, dar masca alpha a fazei lipseste.")
        if "if (moonOnScreen && moonScreen && this.moonImage)" not in source:
            fail("Markerul V3 exista, dar actualizarea fazei nu ruleaza in eclipse.")
        return source, False

    if "CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1" not in source:
        fail("Nu gasesc gate-ul de vizibilitate V3.1; nu modific automat un renderer necunoscut.")
    if "this.eclipseMoonOverlayCanvas" not in source or "private clearTexturedEclipseMoon(): void {" not in source:
        fail("Rendererul nu contine infrastructura overlay necesara pentru masca de intersectie.")
    if "this.viewer.scene.drawingBufferWidth" not in source:
        fail("Nu gasesc dimensiunile drawing-buffer necesare conversiei coordonatelor.")

    # 1. Replace the phase function: night-side pixels become transparent.
    updated = replace_between(source, PHASE_START, PHASE_END, PHASE_FUNCTION, "projectLitMoonDisc()")

    # 2. Replace any previous eclipse method (including the full-black V2 method)
    #    with the correctly aligned phase-texture + Moon/Sun intersection method.
    updated = replace_between(updated, METHOD_START, METHOD_END, ECLIPSE_METHOD, "drawTexturedEclipseMoon()")

    # 3. Do not freeze the phase texture during eclipses. It is also used by the
    #    visible lunar area outside the Sun in the eclipse overlay.
    old_gates = [
        "if (!eclipsing && moonOnScreen && moonScreen && this.moonImage) {",
        "if (!eclipsing && moonScreen && this.moonImage) {",
    ]
    matches = [gate for gate in old_gates if updated.count(gate) == 1]
    if len(matches) != 1:
        fail("Nu recunosc unic gate-ul actualizarii fazei; nu am modificat fisierul.")
    updated = updated.replace(matches[0], "if (moonOnScreen && moonScreen && this.moonImage) {", 1)

    # Refresh the misleading comments left by the older all-black approach.
    updated = updated.replace(
        "    // The Moon's photographic phase is only used outside a solar eclipse.\n"
        "    // During any overlap, the Moon remains an opaque black silhouette.\n",
        "    // Keep the physical lunar phase current at all times. During an eclipse,\n"
        "    // only the Moon/Sun intersection is painted as an opaque black silhouette.\n",
    )

    # Postconditions: a real alpha mask, phase refresh also during totality, and
    # a black fill clipped to both circular discs. No fallback may show full black.
    checks = [
        "const litAlpha = clamp(",
        "pixels[index + 3] = Math.round(sourceAlpha * litAlpha);",
        "if (moonOnScreen && moonScreen && this.moonImage)",
        "const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;",
        "const moonCenterY = cssHeight * 0.5 - moonScreen.y * scaleY;",
        "context.drawImage(\n      this.moonCanvas,",
        "context.fillStyle = '#010205';",
        "context.ellipse(",
        "this.moonDisc.show = false;",
    ]
    missing = [item for item in checks if item not in updated]
    if missing:
        fail("Verificarea post-patch a esuat: " + ", ".join(missing))

    method_start = updated.find(METHOD_START)
    method_end = updated.find(METHOD_END, method_start + len(METHOD_START))
    method = updated[method_start:method_end]
    if "this.blackMoonImageUrl" in method or "this.moonDisc.show = true;" in method:
        fail("Metoda eclipsei inca poate afisa un disc negru complet.")
    if updated.count(MARKER) != 1:
        fail("Markerul final nu este unic.")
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
        print("OK: corectia V3 este deja instalata; nu am modificat nimic.")
        print(f"Fisier verificat: {target}")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-moon-phase-overlap-v3-{stamp}")
    temp_path: Path | None = None
    try:
        shutil.copy2(target, backup)
        fd, temp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=target.parent)
        temp_path = Path(temp_name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, target)
    except Exception as exc:
        try:
            if temp_path and temp_path.exists():
                temp_path.unlink()
            if backup.exists():
                shutil.copy2(backup, target)
        except OSError:
            pass
        fail(f"Nu am putut salva patchul in siguranta: {exc}")

    # Re-open and validate the on-disk file; restore backup on any mismatch.
    check = target.read_text(encoding="utf-8")
    try:
        verified, changed_again = patch(check)
        if changed_again or verified != check:
            raise ValueError("idempotency validation failed")
    except Exception as exc:
        shutil.copy2(backup, target)
        fail(f"Verificarea finala a esuat; am restaurat backup-ul: {exc}")

    print("Corectie V3 instalata in celestial-disc-renderer.ts.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("Faza: partea neluminata a Lunii este transparenta, nu un disc/seceră neagra opaca.")
    print("Eclipsa: negru numai in intersectia geometrica Luna ∩ Soare; textura fazata ramane in afara intersectiei.")
    print("Actualizarea fazei continua si in timpul eclipsei; coordonatele overlay-ului sunt scalate drawing-buffer -> CSS.")
    print("Ruleaza acum: npm run build; daca build-ul reuseste, npm run dev.")


if __name__ == "__main__":
    main()
