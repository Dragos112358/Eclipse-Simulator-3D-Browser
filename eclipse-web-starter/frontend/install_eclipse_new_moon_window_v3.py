#!/usr/bin/env python3
"""Hide the phase-lit lunar crescent around solar eclipses.

Run from the frontend directory:
    python3 install_eclipse_new_moon_window_v3.py

The renderer has no simulation timestamp in CelestialDiscFrame, so the +/-3 h
new-Moon window is estimated from apparent Sun-Moon elongation using the mean
relative angular rate (~0.5 degrees/hour). During actual overlap the existing
black occulting shape is retained, but the textured crescent outside the Sun
is no longer drawn.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

MARKER = "// ECLIPSE_NEW_MOON_WINDOW_V3"
TARGET_RELATIVE = Path("src") / "celestial-disc-renderer.ts"


def locate_frontend_dir() -> Path:
    here = Path(__file__).resolve().parent
    candidates = [
        here if (here / TARGET_RELATIVE).is_file() else None,
        Path.cwd() if (Path.cwd() / TARGET_RELATIVE).is_file() else None,
        here / "frontend" if (here / "frontend" / TARGET_RELATIVE).is_file() else None,
        Path.cwd() / "frontend" if (Path.cwd() / "frontend" / TARGET_RELATIVE).is_file() else None,
    ]
    for candidate in candidates:
        if candidate is not None:
            return candidate
    raise FileNotFoundError(
        "Nu gasesc src/celestial-disc-renderer.ts. Pune scriptul in frontend/ "
        "sau ruleaza-l din directorul frontend/."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Nu pot aplica sigur modificarea '{label}': am gasit {count} aparitii.")
    return source.replace(old, new, 1)


def main() -> int:
    frontend = locate_frontend_dir()
    target = frontend / TARGET_RELATIVE
    source = target.read_text(encoding="utf-8")

    if MARKER in source:
        print("Modificarea ECLIPSE_NEW_MOON_WINDOW_V3 este deja instalata; nu am schimbat fisierul.")
        return 0

    updated = source

    updated = replace_once(
        updated,
        "const TWO_PI = PI * 2;",
        "const TWO_PI = PI * 2;\n\n"
        f"{MARKER}\n"
        "// Mean apparent Sun-Moon relative motion is about 0.5 deg/hour;\n"
        "// 1.55 deg therefore approximates a +/-3 hour new-Moon window.\n"
        "const ECLIPSE_NEW_MOON_WINDOW_RAD = 1.55 * PI / 180;",
        "eclipse-window constant",
    )

    updated = replace_once(
        updated,
        "    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;",
        "    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;\n"
        "    // Near new Moon, the illuminated crescent is effectively invisible.\n"
        "    // Use apparent elongation as a simulation-time-independent +/-3 h proxy.\n"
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
        "        // Outside solar contact the near-new Moon is not rendered as a crescent.\n"
        "        this.moonDisc.show = false;\n"
        "      } else {\n"
        "        if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;\n"
        "        this.moonDisc.show = Boolean(moonScreen);\n"
        "      }\n"
        "    }"
    )
    updated = replace_once(updated, old_else, new_else, "hide Moon outside Sun during +/-3 h")

    updated = replace_once(
        updated,
        "    if (!eclipsing && moonScreen && this.moonImage) {",
        "    if (!eclipsing && !nearNewMoonEclipseWindow && moonScreen && this.moonImage) {",
        "skip crescent phase refresh during eclipse window",
    )

    updated = replace_once(
        updated,
        "  private drawTexturedEclipseMoon(\n",
        "  private drawBlackEclipseOverlap(\n",
        "rename eclipse overlay method",
    )

    texture_pass = (
        "    // First pass: the actual mapped Moon texture, including its correctly lit crescent.\n"
        "    context.drawImage(\n"
        "      this.moonCanvas,\n"
        "      moonScreen.x - moonRadius,\n"
        "      moonScreen.y - moonRadius,\n"
        "      moonDiameter,\n"
        "      moonDiameter,\n"
        "    );\n\n"
        "    // Second pass: paint black only where the lunar disc intersects the solar disc."
    )
    replacement_pass = (
        "    // Do not draw the phase-lit lunar texture here: near new Moon it would\n"
        "    // create an artificial crescent outside the photosphere. Draw only the\n"
        "    // black lunar silhouette clipped to the solar disc."
    )
    updated = replace_once(updated, texture_pass, replacement_pass, "remove crescent outside solar disc")

    # Keep method comments consistent with its new purpose.
    updated = updated.replace(
        "  // Draw the existing, phase-lit lunar texture above the solar photosphere.\n"
        "  // The lunar area that overlaps the Sun is then masked to a true black silhouette.",
        "  // Draw only the black part of the Moon that actually occults the solar photosphere.\n"
        "  // No phase-lit lunar crescent is visible during the +/-3 h eclipse window.",
        1,
    )

    # Sanity checks before touching the user's file.
    required = [
        MARKER,
        "const nearNewMoonEclipseWindow = separation <= ECLIPSE_NEW_MOON_WINDOW_RAD;",
        "this.drawBlackEclipseOverlap(sunScreen, moonScreen, sunPixels, moonPixels);",
        "if (!eclipsing && !nearNewMoonEclipseWindow && moonScreen && this.moonImage)",
        "private drawBlackEclipseOverlap(",
    ]
    missing = [item for item in required if item not in updated]
    if missing:
        raise RuntimeError("Validarea interna a esuat; fisierul original a ramas neatins: " + ", ".join(missing))
    if "context.drawImage(\n      this.moonCanvas," in updated:
        raise RuntimeError("A ramas desenarea texturii Lunii in overlay-ul eclipsei; fisierul original a ramas neatins.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.backup-eclipse-new-moon-v3-{stamp}")
    backup.write_text(source, encoding="utf-8")

    temp = target.with_name(target.name + ".tmp-eclipse-v3")
    try:
        temp.write_text(updated, encoding="utf-8")
        os.replace(temp, target)
    except Exception:
        if temp.exists():
            temp.unlink()
        raise

    print("Corectie instalata cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("Comportament:")
    print("- Aproximativ 3 ore inainte si dupa Luna Noua asociata eclipsei, Luna nu mai apare ca secera.")
    print("- In timpul partialitatii, este desenata doar silueta neagra din interiorul discului solar.")
    print("- In afara ferestrei, faza normala a Lunii ramane neschimbata.")
    print("- Nu modifica telemetria Disc Illumination si nu reactiveaza eye adaptation.")
    print("Urmatorul pas: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        raise SystemExit(1)
