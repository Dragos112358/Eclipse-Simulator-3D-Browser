#!/usr/bin/env python3
"""Use the already-positioned Cesium Moon billboard as a full black eclipse silhouette.

This deliberately does NOT patch or search for the normal lunar phase gate.
During an eclipse the existing 3D/screen-projected Moon billboard is switched to
its circular black PNG (transparent outside the disc). Outside an eclipse the
existing branch restores the normal phase texture. The obsolete DOM canvas
overlay is cleared and no longer used for the eclipse itself.

Run from frontend/:
    python3 repair_eclipse_moon_black_billboard_v2.py
    npm run build
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
MARKER = "ECLIPSE_USES_POSITIONED_BLACK_MOON_BILLBOARD_V2"
START = "  private drawTexturedEclipseMoon("
END = "  private clearTexturedEclipseMoon(): void {"

METHOD = r'''  // Do not paint the phase-lit Moon texture into a separate DOM canvas.
  // The Moon billboard already has the DE440 camera-ray position and angular
  // diameter computed in update(). Reusing it keeps the silhouette registered
  // to the Sun at every zoom and camera angle, with no CSS/drawing-buffer offset.
  // blackMoonImageUrl is a circular canvas: opaque black inside, transparent outside.
  private drawTexturedEclipseMoon(
    _sunScreen: { x: number; y: number },
    _moonScreen: { x: number; y: number },
    _sunDiameter: number,
    _moonDiameter: number,
  ): void {
    // ECLIPSE_USES_POSITIONED_BLACK_MOON_BILLBOARD_V2
    // Remove any legacy screen-space overlay left by previous renderer versions.
    this.clearTexturedEclipseMoon();
    if (this.moonDisc.image !== this.blackMoonImageUrl) {
      this.moonDisc.image = this.blackMoonImageUrl;
    }
    // The full lunar disc is black for the entire solar-eclipse phase, not a crescent.
    // The billboard's position/width/height were set from the same camera and DE440
    // vectors as the Sun immediately before this method is called.
    this.moonDisc.show = true;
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


def replace_method(source: str) -> tuple[str, bool]:
    if "CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1" not in source:
        fail("Nu gasesc markerul de vizibilitate V3.1; nu modific un renderer necunoscut.")
    if source.count("if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen)") != 1:
        fail("Gate-ul de vizibilitate V3.1 nu este cel asteptat. Nu modific codul la intamplare.")
    required_fields = [
        "private readonly moonDisc:",
        "private readonly blackMoonImageUrl",
        "private moonImageUrl",
        "private clearTexturedEclipseMoon(): void {",
        "this.moonDisc.position = pointOnRay(",
        "this.moonDisc.width = moonPixels;",
    ]
    missing = [item for item in required_fields if item not in source]
    if missing:
        fail("Rendererul nu contine campurile/pozitionarea asteptata: " + ", ".join(missing))
    if source.count(START) != 1 or source.count(END) != 1:
        fail("Asteptam exact o metoda drawTexturedEclipseMoon() si un delimitator clearTexturedEclipseMoon().")

    start = source.index(START)
    end = source.index(END, start + len(START))
    if end <= start:
        fail("Metodele din CelestialDiscRenderer sunt intr-o ordine invalida.")
    current = source[start:end]

    if MARKER in current:
        checks = [
            "this.moonDisc.image = this.blackMoonImageUrl;",
            "this.moonDisc.show = true;",
            "this.clearTexturedEclipseMoon();",
        ]
        missing_checks = [item for item in checks if item not in current]
        if missing_checks or "this.moonCanvas" in current or "context.drawImage" in current:
            fail("Markerul V2 exista, dar metoda pare incompleta sau a fost modificata partial.")
        return source, False

    updated = source[:start] + METHOD + source[end:]

    # Verify: eclipse branch uses black billboard; non-eclipse branch still restores
    # the normal phase image and updates moonDisc.show from viewport visibility.
    required_after = [
        "this.moonDisc.image = this.blackMoonImageUrl;",
        "this.moonDisc.show = true;",
        "this.clearTexturedEclipseMoon();",
        "if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;",
        "this.moonDisc.show = moonOnScreen;",
        "if (!eclipsing && moonOnScreen && moonScreen && this.moonImage)",
    ]
    missing_after = [item for item in required_after if item not in updated]
    # The phase-refresh condition is intentionally not required: V3.1 supports
    # more than one spelling of that optional refresh condition. We only require
    # the actual non-eclipse branch that restores the lit image.
    essential = required_after[:5]
    missing_essential = [item for item in essential if item not in updated]
    if missing_essential:
        fail("Verificarea post-patch a esuat: " + ", ".join(missing_essential))
    if "context.drawImage(\n      this.moonCanvas" in updated[start:start + len(METHOD) + 100]:
        fail("Textura fazata a Lunii inca este desenata in metoda eclipsei.")
    if updated[start:start + len(METHOD)].count(MARKER) != 1:
        fail("Markerul final din metoda eclipsei nu este unic.")
    return updated, True


def main() -> None:
    frontend = locate_frontend()
    target = frontend / "src" / "celestial-disc-renderer.ts"
    try:
        original = target.read_text(encoding="utf-8")
    except OSError as exc:
        fail(f"Nu pot citi {target}: {exc}")

    updated, changed = replace_method(original)
    if not changed:
        print("OK: black Moon billboard V2 este deja instalat; nu am modificat nimic.")
        print(f"Fisier verificat: {target}")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-black-moon-billboard-v2-{stamp}")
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
    method_start = check.find(START)
    method_end = check.find(END, method_start + len(START))
    method = check[method_start:method_end] if method_start >= 0 and method_end > method_start else ""
    if (
        MARKER not in method
        or "this.moonDisc.image = this.blackMoonImageUrl;" not in method
        or "this.moonDisc.show = true;" not in method
        or "this.clearTexturedEclipseMoon();" not in method
        or "this.moonCanvas" in method
        or "context.drawImage" in method
    ):
        shutil.copy2(backup, target)
        fail("Verificarea finala a metodei a esuat; am restaurat backup-ul.")

    print("Corectie instalata: in eclipsa se foloseste billboard-ul lunar negru, complet, fara textura fazata si fara overlay DOM.")
    print(f"Fisier modificat: {target}")
    print(f"Backup: {backup}")
    print("Aliniere: aceeasi pozitie si dimensiune Cesium/DE440 calculate in update(); fara coordonate CSS separate.")
    print("In afara eclipsei, ramura normala continua sa restaureze textura si faza Lunii.")
    print("Ruleaza acum: npm run build; daca reuseste, npm run dev.")


if __name__ == "__main__":
    main()
