#!/usr/bin/env python3
"""Install the crisp V7 eclipse corona and remove the artificial solar-disc outline.

Place this script AND eclipse-corona-crisp-v7.png in frontend/, then run:
    python3 install_crisp_corona_and_remove_sun_outline_v7.py

The installer only changes:
  - src/eclipse-optical-effects.ts: the corona texture URL.
  - src/celestial-disc-renderer.ts: removes the artificial canvas limb stroke.
  - public/textures/eclipse-corona-crisp-v7.png: installs the new high-resolution texture.
It leaves sky grading, transition smoothing, Moon phases, DE440 positions, and
Diamond Ring / Bailey Beads thresholds untouched.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SCRIPT_NAME = Path(__file__).name
TEXTURE_NAME = "eclipse-corona-crisp-v7.png"
TEXTURE_RELATIVE_URL = f"/textures/{TEXTURE_NAME}"


def fail(message: str, code: int = 1) -> None:
    print(f"EROARE: {message}", file=sys.stderr)
    raise SystemExit(code)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_frontend() -> Path:
    candidates = [
        SCRIPT_DIR,
        Path.cwd(),
        Path.cwd() / "frontend",
        SCRIPT_DIR / "frontend",
        SCRIPT_DIR.parent / "frontend",
    ]
    seen: set[Path] = set()
    for candidate in candidates:
        try:
            candidate = candidate.resolve()
        except OSError:
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        if (
            (candidate / "src" / "eclipse-optical-effects.ts").is_file()
            and (candidate / "src" / "celestial-disc-renderer.ts").is_file()
        ):
            return candidate
    fail(
        "Nu gasesc frontend/ cu ambele fisiere src/eclipse-optical-effects.ts "
        "si src/celestial-disc-renderer.ts. Pune installerul in frontend/ si ruleaza-l de acolo."
    )
    raise AssertionError("unreachable")


def patch_effects(source: str) -> tuple[str, bool]:
    required = [
        "class EclipseOpticalEffects",
        "TOTALITY_SKY_FRAGMENT_SHADER",
        "CORONA_TEXTURE_URL",
        "CORONA_TEXTURE_OUTER_RADIUS_IN_MOON_RADII",
        "DIAMOND_START_COVERAGE",
        "BEADS_START_COVERAGE",
        "eclipse-totality-dusk-sky-v6",
    ]
    missing = [marker for marker in required if marker not in source]
    if missing:
        fail(
            "eclipse-optical-effects.ts nu pare versiunea V6 asteptata; lipsesc: "
            + ", ".join(missing)
            + ". Nu am modificat niciun fisier."
        )

    pattern = re.compile(
        r"(?m)^([ \t]*const\s+CORONA_TEXTURE_URL\s*=\s*)(['\"])([^'\"]+)"
        r"(\2[ \t]*;[ \t]*(?://[^\r\n]*)?)[ \t]*$"
    )
    matches = list(pattern.finditer(source))
    if len(matches) != 1:
        fail(
            f"Nu pot identifica in siguranta CORONA_TEXTURE_URL (aparitii gasite: {len(matches)}). "
            "Nu am modificat niciun fisier."
        )
    match = matches[0]
    current_url = match.group(3)
    if current_url == TEXTURE_RELATIVE_URL:
        return source, False
    if not re.fullmatch(r"/textures/eclipse-corona-reference-v\d+\.png", current_url):
        fail(
            f"URL-ul actual al coroanei este neasteptat: {current_url!r}. "
            "Nu il suprascriu automat."
        )

    replacement = f"{match.group(1)}'{TEXTURE_RELATIVE_URL}'; // CRISP_CORONA_STREAMERS_V7"
    patched = source[:match.start()] + replacement + source[match.end():]

    # Guardrails: do not touch the previous sky grade or optical thresholds.
    for marker in [
        "const DIAMOND_START_COVERAGE = 0.997",
        "const BEADS_START_COVERAGE = 0.99925",
        "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999",
        "CORONA_TEXTURE_OUTER_RADIUS_IN_MOON_RADII = 1.30",
    ]:
        if marker not in patched:
            fail(f"Verificarea de siguranta a esuat: {marker}")
    return patched, True


def patch_solar_renderer(source: str) -> tuple[str, bool]:
    start = source.find("function createSunBallCanvas(): HTMLCanvasElement {")
    if start < 0:
        fail("Nu gasesc createSunBallCanvas() in celestial-disc-renderer.ts.")
    end = source.find("\nfunction createBlackMoonCanvas()", start)
    if end < 0:
        fail("Nu pot delimita createSunBallCanvas() in siguranta.")
    function_text = source[start:end]

    if "SOLAR_DISC_NO_OUTLINE_V7" in function_text:
        return source, False

    stroke_pattern = re.compile(
        r"\s*//\s*A restrained neutral limb defines the photosphere without making it glow\.\s*\r?\n"
        r"\s*context\.strokeStyle\s*=\s*['\"]rgba\(125,\s*137,\s*158,\s*0\.48\)['\"]\s*;\s*\r?\n"
        r"\s*context\.lineWidth\s*=\s*1\.8\s*;\s*\r?\n"
        r"\s*context\.stroke\(\)\s*;"
    )
    strokes = list(stroke_pattern.finditer(function_text))
    if len(strokes) != 1:
        # Allow a different already-removed outline, but only when the disc function
        # truly contains no stroke operation.
        if "context.stroke(" not in function_text and "context.strokeStyle" not in function_text:
            return source, False
        fail(
            "Conturul solar din createSunBallCanvas() nu corespunde blocului cunoscut. "
            "Nu il elimin automat pentru a evita atingerea altui desen."
        )

    replacement = "\n  // SOLAR_DISC_NO_OUTLINE_V7: the transparent canvas edge defines the solar limb."
    patched_function = function_text[:strokes[0].start()] + replacement + function_text[strokes[0].end():]
    patched = source[:start] + patched_function + source[end:]
    return patched, True


def atomic_write(path: Path, data: bytes) -> None:
    temp = path.with_name(path.name + ".v7-tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def main() -> None:
    frontend = find_frontend()
    effects_path = frontend / "src" / "eclipse-optical-effects.ts"
    renderer_path = frontend / "src" / "celestial-disc-renderer.ts"
    texture_source = SCRIPT_DIR / TEXTURE_NAME
    texture_dest = frontend / "public" / "textures" / TEXTURE_NAME

    if not texture_source.is_file():
        fail(
            f"Nu gasesc textura {TEXTURE_NAME} langa installer. "
            "Descarca si pune PNG-ul in acelasi folder cu scriptul."
        )
    texture_bytes = texture_source.read_bytes()
    if len(texture_bytes) < 100_000 or not texture_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        fail("Textura V7 nu pare un PNG valid sau este incompleta.")

    try:
        effects_original = effects_path.read_text(encoding="utf-8")
        renderer_original = renderer_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        fail(f"Nu pot citi fisierele TypeScript: {exc}")

    effects_patched, effects_changed = patch_effects(effects_original)
    renderer_patched, renderer_changed = patch_solar_renderer(renderer_original)

    texture_dest.parent.mkdir(parents=True, exist_ok=True)
    texture_changed = not texture_dest.is_file() or texture_dest.read_bytes() != texture_bytes

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    targets_to_backup: list[Path] = []
    if effects_changed:
        targets_to_backup.append(effects_path)
    if renderer_changed:
        targets_to_backup.append(renderer_path)
    if texture_changed and texture_dest.exists():
        targets_to_backup.append(texture_dest)

    for target in targets_to_backup:
        backup = target.with_name(target.name + f".backup-crisp-corona-v7-{timestamp}")
        try:
            shutil.copy2(target, backup)
            backups.append((target, backup))
        except OSError as exc:
            fail(f"Nu pot crea backup pentru {target}: {exc}")

    written: list[Path] = []
    try:
        if effects_changed:
            atomic_write(effects_path, effects_patched.encode("utf-8"))
            written.append(effects_path)
        if renderer_changed:
            atomic_write(renderer_path, renderer_patched.encode("utf-8"))
            written.append(renderer_path)
        if texture_changed:
            atomic_write(texture_dest, texture_bytes)
            written.append(texture_dest)
    except OSError as exc:
        for target, backup in reversed(backups):
            try:
                shutil.copy2(backup, target)
            except OSError:
                pass
        fail(f"Scrierea a esuat; am incercat rollback din backup. Detalii: {exc}")

    print("\nCrisp Corona V7 + Solar Disc No-Outline instalat cu succes.")
    print(f"Frontend: {frontend}")
    print(f"Texture:  {texture_dest}")
    print(f"Texture SHA-256: {sha256(texture_bytes)}")
    print("Corona: textura RGBA 2048x2048, rim ingust si streamere radiale clare.")
    print("Corona size: pastreaza 1.30x diametrul Lunii (nu modifica extinderea stabilita).")
    print("Soare: conturul gri artificial a fost eliminat din canvas.")
    print("Neschimbate: gradientul V6, tranzitia graduala, fazele Lunii, DE440,")
    print("             Diamond Ring, Bailey Beads si pragurile lor.")
    if backups:
        print("Backup-uri:")
        for _, backup in backups:
            print(f"  {backup}")
    else:
        print("Backup-uri: nu au fost necesare (modificarile erau deja aplicate).")
    print("\nAcum ruleaza: npm run build")
    print("Apoi, daca build-ul reuseste: npm run dev")


if __name__ == "__main__":
    main()
