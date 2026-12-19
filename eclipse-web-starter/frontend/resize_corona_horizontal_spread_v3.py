#!/usr/bin/env python3
"""Widen the corona billboard while preserving its 2.50 base size and vertical size.

Run from frontend/: python3 resize_corona_horizontal_spread_v3.py
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

MARKER = "CORONA_HORIZONTAL_SPREAD_V3"
BASE_FACTOR = "2.50"
HORIZONTAL_FACTOR = "1.35"
FACTOR_NAME = "CORONA_BILLBOARD_RADIUS_IN_MOON_RADII"
EXPANSION_NAME = "CORONA_BILLBOARD_HORIZONTAL_EXPANSION"
OLD_VERTICAL_NAME = "CORONA_TEXTURE_VERTICAL_FIT"


def fail(message: str) -> int:
    print(f"EROARE: {message}", file=sys.stderr)
    return 1


def atomic_write(path: Path, data: bytes) -> None:
    temp = path.with_name(path.name + ".tmp-corona-horizontal")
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
            f"const {FACTOR_NAME} = {BASE_FACTOR};",
            f"const {EXPANSION_NAME} = {HORIZONTAL_FACTOR}; // {MARKER}",
            "this.corona.width = coronaBaseDiameter * CORONA_BILLBOARD_HORIZONTAL_EXPANSION;",
            "this.corona.height = coronaBaseDiameter;",
        ]
        if not all(item in source for item in expected):
            raise ValueError("Markerul V3 exista, dar formulele nu corespund; nu modific automat.")
        return source, False

    nl = "\r\n" if "\r\n" in source else "\n"

    factor_re = re.compile(
        rf"(?m)^(?P<indent>[ \t]*)const\s+{FACTOR_NAME}\s*=\s*{re.escape(BASE_FACTOR)}\s*;[^\r\n]*(?=\r?$)"
    )
    factors = list(factor_re.finditer(source))
    if len(factors) != 1:
        raise ValueError(f"Asteptam o singura constanta {FACTOR_NAME} = {BASE_FACTOR}; am gasit {len(factors)}.")

    # This file version must use the V3 PNG path that the supplied source showed.
    if "eclipse-corona-unreal-mask-v3.png" not in source:
        raise ValueError("Textura curenta nu este eclipse-corona-unreal-mask-v3.png; nu modific alta varianta automat.")

    # Remove the previous small vertical-fit variable, if V2 installed it.
    old_vertical_re = re.compile(
        rf"(?m)^[ \t]*const\s+{OLD_VERTICAL_NAME}\s*=\s*0\.923\s*;[^\r\n]*(?:\r?\n)?"
    )
    source = old_vertical_re.sub("", source)

    # Replace the complete width/height sizing block, preserving its indentation.
    block_re = re.compile(
        rf"(?ms)^(?P<indent>[ \t]*)this\.corona\.width\s*=\s*Math\.max\(\s*"
        rf"1\s*,\s*2\s*\*\s*moonProxyRadius\s*\*\s*{FACTOR_NAME}\s*,?\s*\)\s*;\s*"
        rf"this\.corona\.height\s*=\s*this\.corona\.width(?:\s*\*\s*[A-Za-z_$][\w$]*)?\s*;"
    )
    blocks = list(block_re.finditer(source))
    if len(blocks) != 1:
        raise ValueError(f"Asteptam un singur bloc width/height al coroanei; am gasit {len(blocks)}.")

    block = blocks[0]
    indent = block.group("indent")
    inner = indent + "  "
    replacement = nl.join([
        f"{indent}const coronaBaseDiameter = Math.max(",
        f"{inner}1,",
        f"{inner}2 * moonProxyRadius * {FACTOR_NAME},",
        f"{indent});",
        f"{indent}this.corona.width = coronaBaseDiameter * {EXPANSION_NAME};",
        f"{indent}this.corona.height = coronaBaseDiameter;",
    ])
    updated = source[:block.start()] + replacement + source[block.end():]

    # Insert the horizontal expansion immediately after the retained 2.50 factor.
    factor_matches = list(factor_re.finditer(updated))
    if len(factor_matches) != 1:
        raise ValueError("Nu mai pot localiza unic factorul 2.50 dupa rescriere.")
    factor = factor_matches[0]
    line_end = factor.end()
    new_constant = f"{nl}{factor.group('indent')}const {EXPANSION_NAME} = {HORIZONTAL_FACTOR}; // {MARKER}"
    updated = updated[:line_end] + new_constant + updated[line_end:]

    # Guardrails: factor remains 2.50; only corona billboard sizing changes.
    if updated.count(f"const {FACTOR_NAME} = {BASE_FACTOR};") != 1:
        raise ValueError("Factorul de baza 2.50 nu a fost pastrat exact.")
    if updated.count(f"const {EXPANSION_NAME} = {HORIZONTAL_FACTOR}; // {MARKER}") != 1:
        raise ValueError("Factorul de extindere orizontala nu a fost instalat unic.")
    if updated.count("this.corona.width = coronaBaseDiameter * CORONA_BILLBOARD_HORIZONTAL_EXPANSION;") != 1:
        raise ValueError("Noua formula a latimii nu a fost instalata unic.")
    if updated.count("this.corona.height = coronaBaseDiameter;") != 1:
        raise ValueError("Noua formula a inaltimii nu a fost instalata unic.")
    if OLD_VERTICAL_NAME in updated:
        raise ValueError("Vechea compensare verticala a ramas in fisier.")
    return updated, True


def main() -> int:
    try:
        frontend = locate_frontend()
    except FileNotFoundError as exc:
        return fail(str(exc))

    target = frontend / "src" / "eclipse-optical-effects.ts"
    try:
        original = target.read_bytes()
        source = original.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        return fail(f"Nu pot citi {target}: {exc}")

    try:
        updated, changed = patch(source)
    except ValueError as exc:
        return fail(str(exc))

    if not changed:
        print("Corectia V3 este deja instalata. Nicio modificare.")
        print("Factor baza 2.50; latime x1.35 fata de inaltime; inaltimea bazei este pastrata.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.backup-corona-horizontal-v3-{stamp}")
    try:
        backup.write_bytes(original)
        atomic_write(target, updated.encode("utf-8"))
        verified = target.read_text(encoding="utf-8")
    except OSError as exc:
        try:
            atomic_write(target, original)
        except OSError:
            pass
        return fail(f"Nu am putut salva/verifica fisierul: {exc}")

    if not all(token in verified for token in (
        f"const {FACTOR_NAME} = {BASE_FACTOR};",
        f"const {EXPANSION_NAME} = {HORIZONTAL_FACTOR}; // {MARKER}",
        "this.corona.width = coronaBaseDiameter * CORONA_BILLBOARD_HORIZONTAL_EXPANSION;",
        "this.corona.height = coronaBaseDiameter;",
    )):
        try:
            atomic_write(target, original)
        except OSError:
            pass
        return fail("Verificarea post-scriere a esuat; am restaurat sursa originala.")

    print("Corectie V3 instalata.")
    print("Factorul radial de baza ramane 2.50.")
    print("Latimea coroanei este extinsa cu 35%; inaltimea ramane la valoarea de baza.")
    print("Textura, alpha, pozitia, DE440, discul Lunii/Soarelui si pragurile efectelor nu au fost modificate.")
    print(f"Fisier: {target}")
    print(f"Backup: {backup.name}")
    print("Ruleaza npm run build; apoi npm run dev daca build-ul reuseste.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
