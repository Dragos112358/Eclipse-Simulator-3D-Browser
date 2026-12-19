#!/usr/bin/env python3
"""Fix normal lunar crescent transparency and eclipse overlay screen coordinates.

Install this script in frontend/ and run: python3 fix_moon_phase_and_eclipse_alignment_v2.py
The script edits only src/celestial-disc-renderer.ts and creates a timestamped backup.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

MARKER = "// LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2"
PHASE_OLD = """      const diffuse = Math.max(0, nx * lx + ny * ly + nz * lz);
      const illumination = 0.055 + 0.945 * Math.pow(diffuse, 0.82);
      const index = (py * DISC_SIZE + px) * 4;
      pixels[index] = Math.round(pixels[index] * illumination);
      pixels[index + 1] = Math.round(pixels[index + 1] * illumination);
      pixels[index + 2] = Math.round(pixels[index + 2] * illumination);
"""
PHASE_NEW = """      // LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2
      // The unlit hemisphere is transparent in normal sky view, not painted black.
      const diffuse = nx * lx + ny * ly + nz * lz;
      const index = (py * DISC_SIZE + px) * 4;
      const terminatorAlpha = clamp((diffuse + 0.008) / 0.016, 0, 1);
      if (terminatorAlpha <= 0) {
        pixels[index + 3] = 0;
        continue;
      }
      const litDiffuse = Math.max(0, diffuse);
      const illumination = 0.055 + 0.945 * Math.pow(litDiffuse, 0.82);
      pixels[index] = Math.round(pixels[index] * illumination);
      pixels[index + 1] = Math.round(pixels[index + 1] * illumination);
      pixels[index + 2] = Math.round(pixels[index + 2] * illumination);
      pixels[index + 3] = Math.round(pixels[index + 3] * terminatorAlpha);
"""

DRAW_OLD = """    const moonRadius = moonDiameter * 0.5;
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
"""
DRAW_NEW = """    // projectDirectionToScreen returns centre-relative drawing-buffer pixels,
    // with +Y upwards. Convert to canvas-local CSS pixels (+Y downwards).
    // This is essential on HiDPI/Windows display scaling and while zooming.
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

    // First pass: draw the actual lunar texture. Its unlit hemisphere is
    // transparent, so the blue daytime sky remains visible through it.
    context.drawImage(
      this.moonCanvas,
      moonCenterX - moonRadiusX,
      moonCenterY - moonRadiusY,
      moonRadiusX * 2,
      moonRadiusY * 2,
    );

    // Second pass: paint a complete black lunar silhouette only inside the
    // part of the Moon that overlaps the solar photosphere. This pass is
    // independent of lunar phase, so even a 1-5% crescent cannot punch holes
    // into the black silhouette covering the Sun.
    context.save();
    context.beginPath();
    context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY, 0, 0, Math.PI * 2);
    context.clip();
    context.beginPath();
    context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY, 0, 0, Math.PI * 2);
    context.fillStyle = '#010205';
    context.fill();
    context.restore();
"""


def fail(message: str) -> "NoReturn":
    print(f"EROARE: {message}", file=sys.stderr)
    raise SystemExit(1)


def find_frontend() -> Path:
    here = Path(__file__).resolve().parent
    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for root in (here, *here.parents, cwd, *cwd.parents):
        candidates.extend((root, root / "frontend", root / "eclipse-web-starter" / "frontend"))
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "src" / "celestial-disc-renderer.ts").is_file():
            return candidate
    fail("Nu gasesc src/celestial-disc-renderer.ts. Pune scriptul in frontend/ si ruleaza-l de acolo.")


def validate(source: str) -> None:
    needed = (
        MARKER,
        "const terminatorAlpha = clamp((diffuse + 0.008) / 0.016, 0, 1);",
        "pixels[index + 3] = Math.round(pixels[index + 3] * terminatorAlpha);",
        "const sunCenterX = cssWidth * 0.5 + sunScreen.x * scaleX;",
        "const sunCenterY = cssHeight * 0.5 - sunScreen.y * scaleY;",
        "const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;",
        "context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY",
        "context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY",
        "this.drawTexturedEclipseMoon(sunScreen, moonScreen, sunPixels, moonPixels);",
    )
    missing = [item for item in needed if item not in source]
    if missing:
        fail("Verificarea modificarilor a esuat: " + "; ".join(missing))
    if source.count(MARKER) != 1:
        fail("Markerul patch-ului nu este unic.")
    if "moonScreen.x - moonRadius" in source or "context.arc(sunScreen.x, sunScreen.y" in source:
        fail("A ramas codul vechi de coordonate; nu consider instalarea sigura.")


def patch(source: str) -> tuple[str, bool]:
    if MARKER in source:
        validate(source)
        return source, False

    if "// STABLE_SOLAR_LUNAR_BILLBOARDS_V2" not in source:
        fail("Nu gasesc rendererul stabilizat V2. Nu aplic modificarea peste o versiune necunoscuta.")
    if "// TEXTURED_ECLIPSE_MOON_V1" not in source:
        fail("Nu gasesc instalarea TEXTURED_ECLIPSE_MOON_V1. Trimite versiunea actuala a fisierului.")

    if source.count(PHASE_OLD) != 1:
        fail("Nu am gasit exact blocul vechi de iluminare a Lunii. Fisierul pare diferit; nu am modificat nimic.")
    if source.count(DRAW_OLD) != 1:
        fail("Nu am gasit exact blocul vechi de coordonate al overlay-ului. Fisierul pare diferit; nu am modificat nimic.")

    source = source.replace(PHASE_OLD, PHASE_NEW, 1)
    source = source.replace(DRAW_OLD, DRAW_NEW, 1)
    validate(source)
    return source, True


def main() -> None:
    frontend = find_frontend()
    target = frontend / "src" / "celestial-disc-renderer.ts"
    original = target.read_text(encoding="utf-8")
    updated, changed = patch(original)

    if not changed:
        print("Patch-ul V2 este deja instalat; fisierul nu a fost rescris.")
        print(f"Fisier verificat: {target}")
        return

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-lunar-phase-overlay-v2-{stamp}")
    backup.write_text(original, encoding="utf-8")
    try:
        target.write_text(updated, encoding="utf-8")
        validate(target.read_text(encoding="utf-8"))
    except Exception:
        target.write_text(original, encoding="utf-8")
        raise

    print("Fix V2 instalat cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("Luna normala: partea neiluminata este transparenta; se vede secera pe cerul albastru.")
    print("Eclipsa: silueta neagra completa acopera numai intersectia Lunii cu Soarele.")
    print("Zoom/DPR: coordonatele overlay-ului sunt convertite din centrul drawing-buffer in CSS pixels.")
    print("Eye adaptation nu este modificat/reactivat.")
    print("Urmatorul pas: npm run build")


if __name__ == "__main__":
    main()
