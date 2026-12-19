#!/usr/bin/env python3
"""Correct lunar phase visibility and hide the near-new-Moon crescent around eclipses.

Run from frontend/:
    python3 install_eclipse_phase_rendering_v4.py

Requires the LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2 renderer patch. Keeps the
Moon's physical angular diameter fixed; phase changes only the illuminated,
visible portion. During a +/-3 h near-new-Moon window, only the black part of
the Moon that overlaps the solar disc is drawn.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

MARKER = "// ECLIPSE_NEW_MOON_PHASE_RENDERING_V4"
PHASE_MARKER = "// LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2"
WINDOW_RAD = "const ECLIPSE_NEW_MOON_WINDOW_RAD = 1.55 * PI / 180;"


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


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(f"Nu pot aplica sigur '{label}': am gasit {count} aparitii. Fisierul nu a fost modificat.")
    return source.replace(old, new, 1)


def validate(source: str) -> None:
    required = [
        MARKER,
        WINDOW_RAD,
        "const nearNewMoonEclipseWindow = separation <= ECLIPSE_NEW_MOON_WINDOW_RAD;",
        "this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);",
        "if (!eclipsing && !nearNewMoonEclipseWindow && moonScreen && this.moonImage)",
        "private drawBlackEclipseOverlap(",
        "context.ellipse(sunCenterX, sunCenterY, sunRadiusX, sunRadiusY",
        "context.ellipse(moonCenterX, moonCenterY, moonRadiusX, moonRadiusY",
        "// LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2",
    ]
    missing = [item for item in required if item not in source]
    if missing:
        fail("Verificarea finala a esuat: " + "; ".join(missing))
    if source.count(MARKER) != 1:
        fail("Markerul V4 nu este unic.")
    if "this.drawTexturedEclipseMoon(" in source or "private drawTexturedEclipseMoon(" in source:
        fail("A ramas apelul vechi pentru overlay-ul texturat.")
    if "context.drawImage(\n      this.moonCanvas," in source:
        fail("Textura fazata este inca desenata in overlay-ul eclipsei.")
    if "this.moonDisc.width = moonPixels;" not in source:
        fail("Dimensiunea fizica aparenta a discului lunar nu mai este setata explicit.")


def patch(source: str) -> str:
    if MARKER in source:
        validate(source)
        print("Corectia V4 este deja instalata; nu rescriu fisierul.")
        return source

    if PHASE_MARKER not in source:
        fail(
            "Nu gasesc patch-ul LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2. "
            "Ruleaza mai intai fix_moon_phase_and_eclipse_alignment_v2.py si verifica npm run build."
        )

    updated = source

    # Add a geometric near-new-Moon window. 1.55 degrees / 0.5167 deg per hour
    # approximates three hours on either side of conjunction.
    updated = replace_once(
        updated,
        "const TWO_PI = PI * 2;",
        "const TWO_PI = PI * 2;\n\n"
        f"{MARKER}\n"
        "// Mean apparent relative Sun-Moon motion is about 0.5 deg/hour.\n"
        "// 1.55 deg is an approximate +/-3 hour window around new Moon.\n"
        f"{WINDOW_RAD}",
        "near-new-Moon window constant",
    )

    updated = replace_once(
        updated,
        "    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;",
        "    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;\n"
        "    // At a solar eclipse the Moon is at new phase. Suppress the tiny\n"
        "    // phase crescent for an approximately +/-3 hour conjunction window.\n"
        "    const nearNewMoonEclipseWindow = separation <= ECLIPSE_NEW_MOON_WINDOW_RAD;",
        "near-new-Moon window detection",
    )

    updated = replace_once(
        updated,
        "      this.drawTexturedEclipseMoon(sunScreen, moonScreen, sunPixels, moonPixels);",
        "      this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);",
        "black eclipse overlap call",
    )

    old_else = (
        "    } else {\n"
        "      this.clearTexturedEclipseMoon();\n"
        "      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;\n"
        "      this.moonDisc.show = Boolean(moonScreen);\n"
        "    }"
    )
    new_else = (
        "    } else {\n"
        "      this.clearTexturedEclipseMoon();\n"
        "      if (nearNewMoonEclipseWindow) {\n"
        "        // Near new Moon, do not show a detached artificial crescent.\n"
        "        this.moonDisc.show = false;\n"
        "      } else {\n"
        "        if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;\n"
        "        this.moonDisc.show = Boolean(moonScreen);\n"
        "      }\n"
        "    }"
    )
    updated = replace_once(updated, old_else, new_else, "hide the near-new-Moon disc outside solar overlap")

    updated = replace_once(
        updated,
        "    if (!eclipsing && moonScreen && this.moonImage) {",
        "    if (!eclipsing && !nearNewMoonEclipseWindow && moonScreen && this.moonImage) {",
        "skip crescent refresh during conjunction window",
    )

    updated = replace_once(
        updated,
        "  private drawTexturedEclipseMoon(\n",
        "  private drawBlackEclipseOverlap(\n",
        "rename eclipse overlay method",
    )

    # The V2 patch changed this method to CSS-pixel ellipses. Remove only the
    # texture draw, keeping the corrected coordinate conversion and the clipped
    # black silhouette. Also accept the pre-V2 draw block for safe compatibility.
    v2_texture_draw = (
        "    // First pass: draw the actual lunar texture. Its unlit hemisphere is\n"
        "    // transparent, so the blue daytime sky remains visible through it.\n"
        "    context.drawImage(\n"
        "      this.moonCanvas,\n"
        "      moonCenterX - moonRadiusX,\n"
        "      moonCenterY - moonRadiusY,\n"
        "      moonRadiusX * 2,\n"
        "      moonRadiusY * 2,\n"
        "    );\n\n"
        "    // Second pass: paint a complete black lunar silhouette only inside the\n"
    )
    v2_black_comment = (
        "    // During the near-new-Moon window, do not draw the phase-lit texture\n"
        "    // outside the solar disc. The only visible Moon is the black overlap.\n"
        "    // Second pass: paint a complete black lunar silhouette only inside the\n"
    )
    if updated.count(v2_texture_draw) == 1:
        updated = updated.replace(v2_texture_draw, v2_black_comment, 1)
    else:
        # Legacy fallback. A V2 installation is expected, but handle the original
        # canvas-arc implementation too without changing its coordinate system.
        legacy_texture_draw = (
            "    // First pass: the actual mapped Moon texture, including its correctly lit crescent.\n"
            "    context.drawImage(\n"
            "      this.moonCanvas,\n"
            "      moonScreen.x - moonRadius,\n"
            "      moonScreen.y - moonRadius,\n"
            "      moonDiameter,\n"
            "      moonDiameter,\n"
            "    );\n\n"
            "    // Second pass: paint black only where the lunar disc intersects the solar disc.\n"
        )
        legacy_black_comment = (
            "    // During the near-new-Moon window, draw no phase texture outside the Sun.\n"
            "    // Only the black overlap silhouette is composited below.\n"
            "    // Second pass: paint black only where the lunar disc intersects the solar disc.\n"
        )
        if updated.count(legacy_texture_draw) == 1:
            updated = updated.replace(legacy_texture_draw, legacy_black_comment, 1)
        else:
            fail(
                "Nu recunosc blocul de desenare a texturii din overlay (V2 sau varianta veche). "
                "Nu am modificat fisierul. Trimite-mi celestial-disc-renderer.ts actual."
            )

    # Update the method's explanatory comment without depending on older wording.
    updated = updated.replace(
        "  // Draw the existing, phase-lit lunar texture above the solar photosphere.\n"
        "  // The lunar area that overlaps the Sun is then masked to a true black silhouette.",
        "  // Draw only the full black lunar silhouette clipped to the solar photosphere.\n"
        "  // The phase-lit crescent is suppressed around new Moon, outside this overlap.",
        1,
    )

    validate(updated)
    return updated


def main() -> int:
    frontend = find_frontend()
    target = frontend / "src" / "celestial-disc-renderer.ts"
    original = target.read_text(encoding="utf-8")
    updated = patch(original)
    if updated == original:
        print(f"Fisier verificat: {target}")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.backup-eclipse-phase-v4-{stamp}")
    backup.write_text(original, encoding="utf-8")
    temp = target.with_name(target.name + ".tmp-eclipse-v4")
    try:
        temp.write_text(updated, encoding="utf-8")
        os.replace(temp, target)
        validate(target.read_text(encoding="utf-8"))
    except Exception:
        if temp.exists():
            temp.unlink()
        target.write_text(original, encoding="utf-8")
        raise

    print("Corectia V4 a fost instalata cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("- Discul Lunii pastreaza diametrul sau aparent real; nu se micsoreaza dupa faza.")
    print("- Faza controleaza zona iluminata: secera creste progresiv pana la discul complet la Luna plina.")
    print("- In fereastra de aproximativ +/-3 ore din jurul Lunii noi, secera nu mai este desenata in afara Soarelui.")
    print("- In timpul partialitatii, silueta neagra ramane limitata la intersectia Lunii cu discul solar.")
    print("- Pastreaza coordonatele V2, stabilizarea si dezactivarea eye adaptation.")
    print("Urmatorul pas: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        raise SystemExit(1)
