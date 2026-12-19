#!/usr/bin/env python3
"""Install a textured lunar disc during solar eclipses.

Requires the repaired/stabilized celestial-disc-renderer.ts (STABLE_SOLAR_LUNAR_BILLBOARDS_V2).
The Moon's existing phase-texture canvas is drawn in a screen-space overlay. Only the
intersection of the Moon and Sun discs is painted black, so the part outside the
photosphere retains its real lunar texture and its 1-5% crescent.

Run from frontend/ or place this script directly in frontend/.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
import sys
from pathlib import Path

MARKER = "// TEXTURED_ECLIPSE_MOON_V1"
V2_MARKER = "// STABLE_SOLAR_LUNAR_BILLBOARDS_V2"
FIELD_ANCHOR = "  private readonly blackMoonImageUrl = canvasToDataUrl(this.blackMoonCanvas);\n"
UPDATE_ANCHOR = "    if (eclipsing && moonScreen) {"
PHASE_COMMENT = "    // The Moon's photographic phase is only used outside a solar eclipse."
HIDE_ANCHOR = "  hide(): void {\n"

FIELDS = """  // Live screen-space layer; no per-frame dataURL decoding.
  private eclipseMoonOverlayCanvas: HTMLCanvasElement | null = null;
  private eclipseMoonOverlayContext: CanvasRenderingContext2D | null = null;
  private eclipseMoonOverlayParent: HTMLElement | null = null;
"""

METHODS = r'''  // Draw the existing, phase-lit lunar texture above the solar photosphere.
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

    // First pass: the actual mapped Moon texture, including its correctly lit crescent.
    context.drawImage(
      this.moonCanvas,
      moonScreen.x - moonRadius,
      moonScreen.y - moonRadius,
      moonDiameter,
      moonDiameter,
    );

    // Second pass: paint black only where the lunar disc intersects the solar disc.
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

  private clearTexturedEclipseMoon(): void {
    if (this.eclipseMoonOverlayContext && this.eclipseMoonOverlayCanvas) {
      this.eclipseMoonOverlayContext.setTransform(1, 0, 0, 1, 0, 0);
      this.eclipseMoonOverlayContext.clearRect(
        0,
        0,
        this.eclipseMoonOverlayCanvas.width,
        this.eclipseMoonOverlayCanvas.height,
      );
    }
    if (this.eclipseMoonOverlayCanvas) {
      this.eclipseMoonOverlayCanvas.style.display = 'none';
    }
  }

'''


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def find_frontend() -> Path:
    here = Path(__file__).resolve().parent
    roots = [here, *here.parents, Path.cwd().resolve(), *Path.cwd().resolve().parents]
    seen: set[Path] = set()
    for root in roots:
        for candidate in (root, root / "frontend", root / "eclipse-web-starter" / "frontend"):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if (candidate / "src" / "celestial-disc-renderer.ts").is_file():
                return candidate
    fail("Nu gasesc src/celestial-disc-renderer.ts. Pune scriptul in frontend/ si ruleaza-l de acolo.")


def validate(source: str) -> None:
    required = (
        V2_MARKER,
        MARKER,
        "this.moonCanvas",
        "private drawTexturedEclipseMoon(",
        "private clearTexturedEclipseMoon(): void",
        "context.drawImage(\n      this.moonCanvas",
        "context.arc(sunScreen.x, sunScreen.y, sunRadius",
        "context.arc(moonScreen.x, moonScreen.y, moonRadius",
        "this.moonDisc.show = false;",
        "this.drawTexturedEclipseMoon(sunScreen, moonScreen, sunPixels, moonPixels);",
        "this.clearTexturedEclipseMoon();",
    )
    missing = [token for token in required if token not in source]
    if missing:
        fail("Validarea texturii Lunii a esuat; lipsesc: " + "; ".join(missing))

    # The black-only billboard must no longer be selected during eclipse rendering.
    eclipse_start = source.find("    if (eclipsing && moonScreen")
    eclipse_end = source.find(PHASE_COMMENT, eclipse_start)
    if eclipse_start < 0 or eclipse_end < 0:
        fail("Nu pot valida blocul eclipsei din update().")
    eclipse_block = source[eclipse_start:eclipse_end]
    if "blackMoonImageUrl" in eclipse_block:
        fail("Blocul eclipsei inca forteaza discul negru; nu am scris fisierul.")

    if source.count(MARKER) != 1:
        fail("Markerul instalarii nu este unic.")


def patch(source: str) -> tuple[str, bool]:
    if MARKER in source:
        validate(source)
        return source, False

    if V2_MARKER not in source:
        fail(
            "Nu gasesc markerul Stabilization V2. Ruleaza mai intai "
            "repair_stabilize_sun_moon_discs_v2_build.py si verifica npm run build."
        )

    helper_names = (
        "projectEquirectangularToDisc",
        "projectLitMoonDisc",
        "circleOverlapArea",
        "focalLengthPixels",
        "angularDiameterPixels",
        "pointOnRay",
        "projectDirectionToScreen",
    )
    missing_helpers = [name for name in helper_names if f"function {name}(" not in source]
    if missing_helpers:
        fail(
            "Lipsesc functii auxiliare din repair-ul anterior: "
            + ", ".join(missing_helpers)
            + ". Ruleaza repair_stabilize_sun_moon_discs_v2_build.py, apoi npm run build."
        )

    for token in (
        FIELD_ANCHOR,
        UPDATE_ANCHOR,
        PHASE_COMMENT,
        HIDE_ANCHOR,
        "this.moonCanvas",
        "private moonImageUrl = canvasToDataUrl(this.moonCanvas);",
    ):
        if token not in source:
            fail(f"Versiune necunoscuta a rendererului; lipseste ancora: {token[:100]!r}.")

    if not re.search(r"\bconst sunScreen\b|\blet sunScreen\b", source):
        fail("Nu gasesc proiectia sunScreen necesara pentru masca spatiala.")
    if not re.search(r"\bconst sunPixels\b|\blet sunPixels\b", source):
        fail("Nu gasesc diametrul proiectat al Soarelui (sunPixels).")
    if not re.search(r"\bconst moonPixels\b|\blet moonPixels\b", source):
        fail("Nu gasesc diametrul proiectat al Lunii (moonPixels).")

    # Add lazy overlay state immediately after the already existing V2 image fields.
    if "eclipseMoonOverlayCanvas" not in source:
        source = source.replace(FIELD_ANCHOR, FIELD_ANCHOR + FIELDS, 1)

    # Replace only the known V2 eclipse decision block. Keep the existing phase texture
    # generation and all DE440 position/size calculations untouched.
    start = source.find(UPDATE_ANCHOR)
    end = source.find(PHASE_COMMENT, start)
    if start < 0 or end < 0:
        fail("Nu gasesc limitele blocului eclipsei; niciun fisier nu a fost scris.")
    old_block = source[start:end]
    if "this.moonDisc.image !== this.blackMoonImageUrl" not in old_block:
        fail("Blocul gasit nu este blocul Stabilization V2 asteptat.")

    new_block = """    if (eclipsing && moonScreen && sunScreen) {
      // The Moon texture is drawn in screen space; only its solar overlap is black.
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      this.moonDisc.show = false;
      this.drawTexturedEclipseMoon(sunScreen, moonScreen, sunPixels, moonPixels);
    } else {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.moonDisc.show = Boolean(moonScreen);
    }

"""
    source = source[:start] + new_block + source[end:]

    # Insert helpers immediately before hide(), inside the class.
    if "private drawTexturedEclipseMoon(" not in source:
        source = source.replace(HIDE_ANCHOR, METHODS + HIDE_ANCHOR, 1)

    # Ensure no stale screen overlay remains if the renderer is hidden between updates.
    hide_pos = source.find(HIDE_ANCHOR)
    if hide_pos < 0:
        fail("Nu gasesc metoda hide() pentru a ascunde overlay-ul la oprirea rendererului.")
    hide_body_start = hide_pos + len(HIDE_ANCHOR)
    if "this.clearTexturedEclipseMoon();" not in source[hide_body_start:hide_body_start + 180]:
        source = source[:hide_body_start] + "    this.clearTexturedEclipseMoon();\n" + source[hide_body_start:]

    source = source.replace(
        "  update(frame: CelestialDiscFrame): void {",
        f"  {MARKER}\n  update(frame: CelestialDiscFrame): void {{",
        1,
    )
    validate(source)
    return source, True


def main() -> None:
    frontend = find_frontend()
    target = frontend / "src" / "celestial-disc-renderer.ts"
    original = target.read_text(encoding="utf-8")
    updated, changed = patch(original)

    if not changed:
        print("Textured Eclipse Moon V1 este deja instalat; nu am modificat nimic.")
        print(f"Fisier: {target}")
        return

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-textured-eclipse-moon-v1-{stamp}")
    temp = target.with_name(target.name + ".tmp-textured-eclipse-moon-v1")
    shutil.copy2(target, backup)
    try:
        temp.write_text(updated, encoding="utf-8", newline="\n")
        temp.replace(target)
        validate(target.read_text(encoding="utf-8"))
    except Exception as exc:
        if temp.exists():
            temp.unlink()
        shutil.copy2(backup, target)
        fail(f"Instalarea a esuat; fisierul a fost restaurat din backup. Detalii: {exc}")

    print("Textured Eclipse Moon V1 instalat cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup:           {backup}")
    print("Eclipsa: negru aplicat numai pe intersectia Luna–Soare.")
    print("Textura: foloseste canvasul real proiectat al Lunii, inclusiv faza de 1–5%.")
    print("Stabilizare V2 si eliminarea eye adaptation sunt pastrate.")
    print("Acum ruleaza: npm run build")


if __name__ == "__main__":
    main()
