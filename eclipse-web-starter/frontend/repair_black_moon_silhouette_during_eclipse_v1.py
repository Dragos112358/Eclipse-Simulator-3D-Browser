#!/usr/bin/env python3
"""Keep the Moon a full black silhouette inside the solar disc during an eclipse.

Place this script in frontend/ and run:
    python3 repair_black_moon_silhouette_during_eclipse_v1.py
    npm run build

The normal, non-eclipse lunar phase rendering is not changed. In the eclipse
screen-space overlay, the phase-lit Moon texture is no longer painted first;
only the black Moon/Sun intersection is drawn. This prevents a crescent from
leaking outside the solar disc during partial phases of the eclipse.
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
MARKER = "BLACK_MOON_SILHOUETTE_ONLY_DURING_SOLAR_OVERLAP_V1"
METHOD_START = "  private drawTexturedEclipseMoon("
METHOD_END = "  private clearTexturedEclipseMoon(): void {"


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
        method_start = source.find(METHOD_START)
        method_end = source.find(METHOD_END, method_start + len(METHOD_START))
        if method_start < 0 or method_end < 0:
            fail("Markerul exista, dar metoda eclipsei nu poate fi delimitata.")
        method = source[method_start:method_end]
        if "context.drawImage(" in method and "this.moonCanvas" in method:
            fail("Markerul V1 exista, dar textura fazata este inca desenata; fisierul pare modificat partial.")
        if "context.fillStyle = '#010205';" not in method or "context.clip();" not in method:
            fail("Markerul V1 exista, dar masca neagra de eclipsa lipseste.")
        return source, False

    if source.count(METHOD_START) != 1 or source.count(METHOD_END) != 1:
        fail("Nu gasesc unic drawTexturedEclipseMoon(); restaureaza metoda si coordonatele V2 inainte de acest patch.")
    if "CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1" not in source:
        fail("Nu gasesc markerul de vizibilitate V3.1. Nu modific o versiune necunoscuta.")
    if "MOON_OVERLAY_CENTERED_SCREEN_TO_CSS_COORDINATES_V2" not in source:
        fail("Nu gasesc corectia de coordonate V2. Nu modific un overlay cu coordonate necunoscute.")

    start = source.index(METHOD_START)
    end = source.index(METHOD_END, start + len(METHOD_START))
    if end <= start:
        fail("Ordinea metodelor din renderer este invalida.")
    method = source[start:end]

    # Remove only the first pass that paints the illuminated lunar texture.
    # The second pass below it clips the full lunar disc to the solar disc and
    # fills that intersection black; this is the desired eclipse silhouette.
    draw_pattern = re.compile(
        r"(?m)^\s*// First (?:draw the actual phase-lit Moon at its projected screen position\.|draw the actual mapped Moon texture, including its correctly lit crescent\.|draw the real lunar texture and illumination phase\.)\s*\n"
        r"\s*context\.drawImage\(\s*"
        r"this\.moonCanvas,\s*"
        r"[\s\S]*?"
        r"\);\s*\n",
    )
    matches = list(draw_pattern.finditer(method))
    if len(matches) != 1:
        # Be tolerant of comment wording, but never remove an arbitrary drawImage.
        generic = re.compile(r"context\.drawImage\(\s*this\.moonCanvas,\s*[\s\S]*?\);\s*")
        generic_matches = list(generic.finditer(method))
        if len(generic_matches) != 1:
            fail(
                "Nu gasesc exact primul pass context.drawImage(this.moonCanvas, ...). "
                f"Potriviri gasite: {len(generic_matches)}. Nu am modificat fisierul."
            )
        draw_match = generic_matches[0]
    else:
        draw_match = matches[0]

    method_without_texture = method[:draw_match.start()] + (
        "    // " + MARKER + ": do not draw the phase-lit lunar crescent during an eclipse.\n"
        "    // Draw only the full black lunar silhouette where it overlaps the solar disc.\n\n"
    ) + method[draw_match.end():]

    required = [
        "const sunCenterX = cssWidth * 0.5 + sunScreen.x * scaleX;",
        "const moonCenterX = cssWidth * 0.5 + moonScreen.x * scaleX;",
        "const moonCenterY = cssHeight * 0.5 - moonScreen.y * scaleY;",
        "context.clip();",
        "context.fillStyle = '#010205';",
    ]
    missing = [token for token in required if token not in method_without_texture]
    if missing:
        fail("Overlay-ul nu contine coordonatele/marca de silueta asteptate: " + ", ".join(missing))
    if "context.drawImage(" in method_without_texture and "this.moonCanvas" in method_without_texture:
        fail("Textura fazata a Lunii inca este desenata in ramura eclipsei.")

    updated_method = method_without_texture
    updated = source[:start] + updated_method + source[end:]

    # Verify the normal Moon phase path outside eclipses remains intact.
    if "if (!eclipsing && moonOnScreen && moonScreen && this.moonImage)" not in updated:
        if "if (!eclipsing && moonScreen && this.moonImage)" not in updated:
            fail("Gate-ul fazei normale a Lunii nu mai este recognoscibil; nu modific automat.")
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
        print("Silueta neagra completa in timpul eclipsei este deja instalata; nu am modificat nimic.")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-black-eclipse-silhouette-v1-{stamp}")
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

    check = target.read_text(encoding="utf-8")
    method_start = check.find(METHOD_START)
    method_end = check.find(METHOD_END, method_start + len(METHOD_START))
    if method_start < 0 or method_end < 0:
        shutil.copy2(backup, target)
        fail("Verificarea finala a metodei a esuat; am restaurat backup-ul.")
    method = check[method_start:method_end]
    if "this.moonCanvas" in method and "context.drawImage(" in method:
        shutil.copy2(backup, target)
        fail("Verificarea finala a detectat inca textura fazata in overlay; am restaurat backup-ul.")
    if "context.fillStyle = '#010205';" not in method or MARKER not in method:
        shutil.copy2(backup, target)
        fail("Verificarea finala a siluetei negre a esuat; am restaurat backup-ul.")

    print("Corectie instalata: Luna este silueta neagra completa pe portiunea care acopera Soarele.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("Faza normala in afara eclipsei ramane neschimbata.")
    print("Coordonatele V2 si vizibilitatea camerei V3.1 sunt pastrate.")
    print("Acum ruleaza: npm run build")


if __name__ == "__main__":
    main()
