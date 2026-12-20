#!/usr/bin/env python3
"""Remove the grey lunar-limb ring caused by a 50% alpha at zero illumination.

Run from the frontend directory:
    python3 repair_lunar_terminator_transparency_v1.py

Only the lunar terminator alpha ramp in src/celestial-disc-renderer.ts is changed.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

TARGET = Path(__file__).resolve().parent / "src" / "celestial-disc-renderer.ts"
OLD = "const terminatorAlpha = clamp((diffuse + 0.008) / 0.016, 0, 1);"
NEW = "const terminatorAlpha = clamp(diffuse / 0.008, 0, 1); // LUNAR_TERMINATOR_ALPHA_NO_GREY_RIM_V1"
MARKER = "LUNAR_TERMINATOR_ALPHA_NO_GREY_RIM_V1"
PHASE_MARKER = "LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2"


def patch(source: str) -> str:
    if MARKER in source:
        return source
    if PHASE_MARKER not in source:
        raise ValueError(
            "Nu recunosc functia actuala de faza lunara (markerul LUNAR_PHASE_ALPHA_AND_SCREEN_COORDS_V2 lipseste)."
        )
    count = source.count(OLD)
    if count != 1:
        raise ValueError(
            f"Nu gasesc unic formula alpha asteptata (aparitii: {count}); nu modific fisierul."
        )
    return source.replace(OLD, NEW, 1)


def main() -> int:
    if not TARGET.is_file():
        print(f"EROARE: Nu gasesc fisierul: {TARGET}")
        return 2
    try:
        original = TARGET.read_text(encoding="utf-8")
        updated = patch(original)
        if updated == original:
            print("Corectia V1 este deja instalata; nu am modificat fisierul.")
            return 0
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = TARGET.with_name(f"{TARGET.name}.backup-lunar-terminator-v1-{stamp}")
        backup.write_text(original, encoding="utf-8", newline="\n")
        TARGET.write_text(updated, encoding="utf-8", newline="\n")
        print("Corectia transparentei terminatorului lunar a fost instalata.")
        print("- Alpha este zero cand iluminarea difuza este zero sau negativa.")
        print("- Partea neluminata nu mai produce un inel gri la Luna Noua.")
        print("- Faza, textura, DE440, masca de suprapunere si coroana nu sunt modificate.")
        print(f"Backup: {backup.name}")
        return 0
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"EROARE: {exc}")
        print("Nu am scris modificari in fisierul sursa.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
