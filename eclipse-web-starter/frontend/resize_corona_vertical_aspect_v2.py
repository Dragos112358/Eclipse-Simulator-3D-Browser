#!/usr/bin/env python3
"""Correct only the corona billboard's vertical aspect while preserving its 2.50 size factor.

Run from frontend/: python3 resize_corona_vertical_aspect_v2.py
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

MARKER = "CORONA_TEXTURE_VERTICAL_FIT_V1"
SCALE_NAME = "CORONA_TEXTURE_VERTICAL_FIT"
SCALE_VALUE = "0.923"
BILLBOARD_FACTOR = "2.50"
WIDTH_EXPR = "2 * moonProxyRadius * CORONA_BILLBOARD_RADIUS_IN_MOON_RADII"


def fail(message: str) -> int:
    print(f"EROARE: {message}", file=sys.stderr)
    return 1


def atomic_write(path: Path, data: bytes) -> None:
    temp = path.with_name(path.name + ".tmp-corona-aspect")
    try:
        with temp.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        try:
            if temp.exists():
                temp.unlink()
        except OSError:
            pass


def locate_frontend() -> Path:
    here = Path(__file__).resolve().parent
    candidates = (here, Path.cwd().resolve(), here / "frontend", here.parent / "frontend")
    seen: set[Path] = set()
    for candidate in candidates:
        try:
            candidate = candidate.resolve()
        except OSError:
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "src" / "eclipse-optical-effects.ts").is_file():
            return candidate
    raise FileNotFoundError("Nu gasesc src/eclipse-optical-effects.ts. Pune scriptul direct in frontend/.")


def patch(source: str) -> tuple[str, bool]:
    if MARKER in source:
        expected = [
            f"const {SCALE_NAME} = {SCALE_VALUE}; // {MARKER}",
            f"this.corona.height = this.corona.width * {SCALE_NAME};",
            f"const CORONA_BILLBOARD_RADIUS_IN_MOON_RADII = {BILLBOARD_FACTOR};",
        ]
        missing = [item for item in expected if item not in source]
        if missing:
            raise ValueError("Markerul corectiei exista, dar implementarea nu corespunde; nu modific automat.")
        return source, False

    factor_pattern = re.compile(
        r"(?m)^(?P<indent>[ \t]*)const\s+CORONA_BILLBOARD_RADIUS_IN_MOON_RADII\s*=\s*2\.50\s*;(?P<tail>[^\r\n]*)(?=\r?$)"
    )
    factors = list(factor_pattern.finditer(source))
    if len(factors) != 1:
        raise ValueError(
            "Nu gasesc exact factorul CORONA_BILLBOARD_RADIUS_IN_MOON_RADII = 2.50. "
            "Nu ating o valoare diferita sau o alta varianta de cod."
        )

    if source.count(WIDTH_EXPR) != 1:
        raise ValueError("Formula latimii coroanei nu este cea asteptata; nu modific automat.")

    height_pattern = re.compile(r"(?m)^(?P<indent>[ \t]*)this\.corona\.height\s*=\s*this\.corona\.width\s*;[ \t]*(?=\r?$)")
    heights = list(height_pattern.finditer(source))
    if len(heights) != 1:
        raise ValueError(
            f"Asteptam o singura atribuire this.corona.height = this.corona.width; "
            f"dar am gasit {len(heights)}. Nu am modificat fisierul."
        )

    # Add an independently measured Y-fit compensation next to the existing
    # 2.50 radius factor. This deliberately does not reduce the overall corona size.
    factor = factors[0]
    insert_at = factor.end()
    newline = "\r\n" if "\r\n" in source else "\n"
    indent = factor.group("indent")
    scale_decl = f"{newline}{indent}const {SCALE_NAME} = {SCALE_VALUE}; // {MARKER}"
    updated = source[:insert_at] + scale_decl + source[insert_at:]

    # The height assignment comes after the declaration, so re-find it after insertion.
    heights = list(height_pattern.finditer(updated))
    if len(heights) != 1:
        raise ValueError("Atribuirea inaltimii s-a schimbat in timpul patch-ului; nimic nu a fost scris.")
    h = heights[0]
    replacement = f"{h.group('indent')}this.corona.height = this.corona.width * {SCALE_NAME};"
    updated = updated[:h.start()] + replacement + updated[h.end():]

    # Safety invariants: retain original large-size factor and every unrelated character.
    if updated.count(f"const CORONA_BILLBOARD_RADIUS_IN_MOON_RADII = {BILLBOARD_FACTOR};") != 1:
        raise ValueError("Factorul 2.50 nu a fost pastrat exact.")
    if updated.count(f"this.corona.width = Math.max(") != 1 or updated.count(WIDTH_EXPR) != 1:
        raise ValueError("Formula latimii a fost schimbata neasteptat.")
    if updated.count(f"this.corona.height = this.corona.width * {SCALE_NAME};") != 1:
        raise ValueError("Noua formula a inaltimii nu a fost instalata unic.")
    return updated, True


def main() -> int:
    try:
        frontend = locate_frontend()
    except FileNotFoundError as exc:
        return fail(str(exc))

    target = frontend / "src" / "eclipse-optical-effects.ts"
    try:
        original_bytes = target.read_bytes()
        source = original_bytes.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        return fail(f"Nu pot citi {target}: {exc}")

    try:
        updated, changed = patch(source)
    except ValueError as exc:
        return fail(str(exc))

    if not changed:
        print("Corectia aspectului vertical este deja instalata. Nicio modificare.")
        print("Factorul general al coroanei ramane 2.50; height = width * 0.923.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.backup-corona-aspect-{stamp}")
    try:
        backup.write_bytes(original_bytes)
        atomic_write(target, updated.encode("utf-8"))
        check = target.read_text(encoding="utf-8")
    except OSError as exc:
        try:
            atomic_write(target, original_bytes)
        except OSError:
            pass
        return fail(f"Nu am putut salva/verifica modificarea: {exc}")

    required = [
        f"const CORONA_BILLBOARD_RADIUS_IN_MOON_RADII = {BILLBOARD_FACTOR};",
        f"const {SCALE_NAME} = {SCALE_VALUE}; // {MARKER}",
        f"this.corona.height = this.corona.width * {SCALE_NAME};",
        WIDTH_EXPR,
    ]
    if not all(item in check for item in required):
        try:
            atomic_write(target, original_bytes)
        except OSError:
            pass
        return fail("Verificarea dupa scriere a esuat; am restaurat sursa originala.")

    print("Corectie verticala a coroanei instalata cu succes.")
    print("Factor general pastrat: 2.50 (coroana NU este micsorata lateral).")
    print("Inaltime billboard: 92.3% din latime, pentru compensarea mastii PNG inalte.")
    print("Textura, alpha, pozitia, DE440, Luna, Soarele si restul efectelor nu au fost modificate.")
    print(f"Fisier: {target}")
    print(f"Backup: {backup.name}")
    print("Acum ruleaza: npm run build; daca reuseste, npm run dev.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
