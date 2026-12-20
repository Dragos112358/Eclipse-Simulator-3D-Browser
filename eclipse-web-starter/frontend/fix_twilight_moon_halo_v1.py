#!/usr/bin/env python3
"""Narrow the Moon-protection feather in the eclipse twilight shader.

Run from the frontend directory:
    python3 fix_twilight_moon_halo_v1.py
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

TARGET = Path(__file__).resolve().parent / "src" / "eclipse-optical-effects.ts"
OLD = (
    b"moonMask = 1.0 - smoothstep(moonRadius * 0.985, "
    b"moonRadius * 1.04, moonDistance);"
)
NEW = (
    b"moonMask = 1.0 - smoothstep(moonRadius * 0.998, "
    b"moonRadius * 1.002, moonDistance); // MOON_MASK_FEATHER_TIGHT_V1"
)
MARKER = b"MOON_MASK_FEATHER_TIGHT_V1"


def fail(message: str) -> int:
    print(f"EROARE: {message}", file=sys.stderr)
    return 1


def main() -> int:
    if not TARGET.is_file():
        return fail(f"Nu gasesc fisierul: {TARGET}")

    original = TARGET.read_bytes()
    if MARKER in original:
        print("Patch-ul MOON_MASK_FEATHER_TIGHT_V1 este deja instalat. Nicio modificare.")
        return 0

    count = original.count(OLD)
    if count != 1:
        return fail(
            "Nu gasesc exact o singura masca moonMask cu pragurile 0.985 si 1.04. "
            f"Potriviri gasite: {count}. Fisierul nu a fost modificat."
        )

    # Keep a byte-for-byte backup, preserving the original newline format.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"{TARGET.name}.backup-moon-halo-{stamp}")
    try:
        backup.write_bytes(original)
        updated = original.replace(OLD, NEW, 1)
        TARGET.write_bytes(updated)
    except OSError as exc:
        return fail(f"Nu am putut scrie fisierul sau backup-ul: {exc}")

    # Verify the exact postcondition after writing.
    written = TARGET.read_bytes()
    if written.count(MARKER) != 1 or OLD in written:
        try:
            TARGET.write_bytes(original)
        except OSError:
            pass
        return fail("Verificarea dupa scriere a esuat; am incercat restaurarea fisierului original.")

    print("Corectie instalata cu succes.")
    print("Masca anterioara: smoothstep(0.985 * raza, 1.04 * raza, distanta)")
    print("Masca noua:      smoothstep(0.998 * raza, 1.002 * raza, distanta)")
    print(f"Backup: {backup.name}")
    print("Au fost modificati doar cei doi praguri ai mastii shaderului de amurg.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
