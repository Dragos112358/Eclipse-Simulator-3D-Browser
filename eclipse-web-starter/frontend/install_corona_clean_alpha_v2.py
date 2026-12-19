#!/usr/bin/env python3
"""Install the cleaned Unreal-style eclipse corona in the Cesium frontend.

Place this script and eclipse-corona-unreal-clean-v2.png in frontend/, then run:
    python3 install_corona_clean_alpha_v2.py

This version deliberately uses the PNG URL directly as a Cesium billboard image.
It removes the previous Canvas -> dataURL processing path that could expose a
square alpha fringe, and installs a PNG whose weak rectangular haze has been
removed while preserving the circular corona and radial streamers.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
TEXTURE_NAME = "eclipse-corona-unreal-clean-v2.png"
TEXTURE_URL = f"/textures/{TEXTURE_NAME}"
MARKER = "UNREAL_CORONA_CLEAN_ALPHA_V2"
OLD_MARKER = "UNREAL_M_CORONAMAGIC_EQUIVALENT_V1"


def fail(message: str, code: int = 1) -> None:
    print(f"EROARE: {message}", file=sys.stderr)
    raise SystemExit(code)


def find_frontend() -> Path:
    candidates = [SCRIPT_DIR, Path.cwd(), Path.cwd() / "frontend", SCRIPT_DIR / "frontend", SCRIPT_DIR.parent / "frontend"]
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
    fail("Nu gasesc frontend/src/eclipse-optical-effects.ts. Pune installerul in frontend/ si ruleaza-l de acolo.")
    raise AssertionError("unreachable")


def validate_png(data: bytes) -> tuple[int, int, int]:
    if len(data) < 100_000 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        fail(f"{TEXTURE_NAME} nu este un PNG valid sau este incomplet.")
    width, height = struct.unpack(">II", data[16:24])
    bit_depth, color_type = data[24], data[25]
    if width < 1024 or height < 1024:
        fail(f"Textura are rezolutie prea mica: {width}x{height}.")
    if color_type != 6:
        fail(f"Textura trebuie sa fie RGBA cu alpha real (PNG color type 6); gasit {color_type}.")
    if bit_depth != 8:
        fail(f"Bit depth nesuportat: {bit_depth}.")
    return width, height, color_type


def patch_source(source: str) -> tuple[str, bool]:
    if MARKER in source:
        expected = [
            f'const CORONA_TEXTURE_URL = "{TEXTURE_URL}";',
            "CORONA_TEXTURE_OUTER_RADIUS_IN_MOON_RADII = 1.30",
            "this.corona = this.collection.add({",
        ]
        missing = [item for item in expected if item not in source]
        if missing or "loadUnrealCoronaTexture" in source or "createUnrealCoronaCanvas" in source:
            fail("Instalarea V2 pare incompleta; nu modific automat fisierul.")
        return source, False

    if "class EclipseOpticalEffects" not in source:
        fail("Fisierul nu contine EclipseOpticalEffects.")
    if OLD_MARKER not in source or "private async loadUnrealCoronaTexture()" not in source:
        fail("Nu gasesc instalarea Unreal Corona V1 asteptata. Nu suprascriu o versiune necunoscuta.")
    if "this.corona.image = processedCanvas.toDataURL('image/png');" not in source:
        fail("Nu gasesc versiunea V1 reparata pentru Cesium Billboard.image. Ruleaza mai intai repair-ul de tip V1.")

    # Replace the texture URL; the billboard constructor will load the RGBA PNG directly.
    url_pattern = re.compile(
        r"(?m)^(?P<prefix>[ \t]*const\s+CORONA_TEXTURE_URL\s*=\s*)"
        r"(?P<quote>['\"])(?P<url>[^'\"]+)(?P=quote)\s*;[^\r\n]*$"
    )
    urls = list(url_pattern.finditer(source))
    if len(urls) != 1:
        fail(f"CORONA_TEXTURE_URL trebuie sa apara exact o data; gasit {len(urls)}.")
    old_url = urls[0].group("url")
    if old_url not in ("/textures/eclipse-corona-crisp-v7.png", "/textures/eclipse-corona-reference-v5.png", TEXTURE_URL):
        fail(f"URL de coroana necunoscut ({old_url!r}); nu il suprascriu.")
    url_line = f'{urls[0].group("prefix")}"{TEXTURE_URL}"; // {MARKER}'
    source = source[:urls[0].start()] + url_line + source[urls[0].end():]

    # Remove the CPU canvas processor + image loader. The transparent PNG is already
    # alpha-cleaned; direct URL loading preserves native RGBA and avoids square fringes.
    helper_start_token = "/**\n * Loads the supplied RGBA corona and mirrors the Unreal M_CoronaMagic graph."
    helper_end_token = "function createDiamondCanvas(): HTMLCanvasElement {"
    if source.count(helper_start_token) != 1 or source.count(helper_end_token) != 1:
        fail("Nu pot localiza unic helperul canvas V1; nu am modificat fisierul.")
    hs = source.index(helper_start_token)
    he = source.index(helper_end_token, hs)
    source = source[:hs] + source[he:]

    call = "    void this.loadUnrealCoronaTexture();\n"
    if source.count(call) != 1:
        fail(f"Apelul loaderului V1 trebuie sa apara o data; gasit {source.count(call)}.")
    source = source.replace(call, "", 1)

    method_start_token = "  private async loadUnrealCoronaTexture(): Promise<void> {"
    method_end_token = "  private updateSkyMoonMask("
    if source.count(method_start_token) != 1 or source.count(method_end_token) != 1:
        fail("Nu pot localiza unic metoda loader V1.")
    ms = source.index(method_start_token)
    me = source.index(method_end_token, ms)
    source = source[:ms] + source[me:]

    # The cleaned PNG already carries the alpha mask; keep the material fully visible.
    colour_pattern = re.compile(
        r"(?m)^(?P<indent>[ \t]*)this\.corona\.color = new Color\(1, 1, 1, [^\r\n]*\);[^\r\n]*$"
    )
    colours = list(colour_pattern.finditer(source))
    if len(colours) != 1:
        fail(f"Atribuirea alpha pentru coroana trebuie sa apara o data; gasit {len(colours)}.")
    cm = colours[0]
    new_colour = cm.group("indent") + "this.corona.color = new Color(1, 1, 1, coronaTotalAlpha); // alpha is baked into the clean RGBA PNG."
    source = source[:cm.start()] + new_colour + source[cm.end():]

    # Keep the existing intended angular size: outer corona 1.30 x lunar diameter.
    if "CORONA_TEXTURE_OUTER_RADIUS_IN_MOON_RADII = 1.30" not in source:
        fail("Dimensiunea coroanei nu mai este 1.30; nu schimb o geometrie necunoscuta.")

    for forbidden in ("loadUnrealCoronaTexture", "createUnrealCoronaCanvas", "loadCoronaImage", "processedCanvas"):
        if forbidden in source:
            fail(f"A ramas cod V1 de canvas ({forbidden}); nu salvez patch-ul incomplet.")
    if source.count(f'const CORONA_TEXTURE_URL = "{TEXTURE_URL}";') != 1:
        fail("Verificarea URL-ului nou a esuat.")
    return source, True


def atomic_write(path: Path, data: bytes, suffix: str) -> None:
    temp = path.with_name(path.name + suffix)
    temp.write_bytes(data)
    os.replace(temp, path)


def main() -> None:
    frontend = find_frontend()
    ts_path = frontend / "src" / "eclipse-optical-effects.ts"
    texture_src = SCRIPT_DIR / TEXTURE_NAME
    if not texture_src.is_file():
        candidate = frontend / "public" / "textures" / TEXTURE_NAME
        if candidate.is_file():
            texture_src = candidate
    if not texture_src.is_file():
        fail(f"Nu gasesc {TEXTURE_NAME}. Pune PNG-ul langa installer in frontend/.")

    texture_bytes = texture_src.read_bytes()
    width, height, color_type = validate_png(texture_bytes)
    original = ts_path.read_text(encoding="utf-8")
    patched, source_changed = patch_source(original)

    texture_dest = frontend / "public" / "textures" / TEXTURE_NAME
    texture_dest.parent.mkdir(parents=True, exist_ok=True)
    texture_changed = not texture_dest.is_file() or texture_dest.read_bytes() != texture_bytes
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    if source_changed:
        backup = ts_path.with_name(ts_path.name + f".backup-corona-clean-v2-{stamp}")
        shutil.copy2(ts_path, backup)
        backups.append((ts_path, backup))
    if texture_changed and texture_dest.exists():
        backup = texture_dest.with_name(texture_dest.name + f".backup-corona-clean-v2-{stamp}")
        shutil.copy2(texture_dest, backup)
        backups.append((texture_dest, backup))

    written: list[Path] = []
    try:
        if source_changed:
            atomic_write(ts_path, patched.encode("utf-8"), ".corona-clean-v2-tmp")
            written.append(ts_path)
        if texture_changed:
            atomic_write(texture_dest, texture_bytes, ".corona-clean-v2-tmp")
            written.append(texture_dest)
    except OSError as exc:
        for path in written:
            backup_pair = next(((p, b) for p, b in backups if p == path), None)
            if backup_pair:
                shutil.copy2(backup_pair[1], path)
        fail(f"Scrierea a esuat; rollback incercat. Detalii: {exc}")

    # Verify both files after writing.
    if source_changed and ts_path.read_text(encoding="utf-8") != patched:
        fail("Verificarea read-after-write TypeScript a esuat.")
    if texture_dest.read_bytes() != texture_bytes:
        fail("Verificarea read-after-write PNG a esuat.")

    print("\nCorona Clean Alpha V2 instalata cu succes.")
    print(f"Frontend: {frontend}")
    print(f"Textura:  {texture_dest}")
    print(f"Dimensiune PNG: {width} x {height}; RGBA alpha activ; color type {color_type}; SHA-256 {hashlib.sha256(texture_bytes).hexdigest()}")
    print("Canvas/dataURL intermediar V1: eliminat; Cesium incarca direct PNG-ul RGBA.")
    print("Fundalul slab din textura: alpha curatat + fade circular; patratul de fundal nu mai este inclus.")
    print("Scara pastrata: 1.30 x diametrul Lunii (aprox. 15% din diametru in exterior pe fiecare parte).")
    print("Luna ramane in fata coroanei; gradientul V6, tranzitia, fazele si pragurile Diamond/Bailey sunt pastrate.")
    if backups:
        print("Backup-uri:")
        for _, backup in backups:
            print(f"  {backup}")
    else:
        print("Backup: nu a fost necesar; fisierele erau deja la versiunea V2.")
    print("\nRuleaza: npm run build")
    print("Apoi, daca build-ul reuseste: npm run dev")


if __name__ == "__main__":
    main()
