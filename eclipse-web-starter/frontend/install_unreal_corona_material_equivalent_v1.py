#!/usr/bin/env python3
"""Install the Unreal M_CoronaMagic-style corona renderer in the Cesium web app.

Place this script AND eclipse-corona-crisp-v7.png in frontend/, then run:
    python3 install_unreal_corona_material_equivalent_v1.py

The installer:
  * copies the supplied RGBA corona image to public/textures/
  * loads it in EclipseOpticalEffects and builds a Canvas texture that mirrors
    the supplied Unreal material graph:
       RGB * 10 -> emissive (LDR-clamped to white)
       (luminance - 0.01), clamped, multiplied by source alpha -> opacity
  * keeps the centre/outside transparent so the real Cesium Moon proxy remains
    visible; places the corona billboard behind the Moon as before.

No exposure adaptation is introduced. In the web renderer the equivalent of
EyeAdaptationInverse is a fixed emissive gain because this path does not use UE
exposure adaptation in the first place.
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
SCRIPT_NAME = Path(__file__).name
TEXTURE_NAME = "eclipse-corona-crisp-v7.png"
TEXTURE_URL = f"/textures/{TEXTURE_NAME}"
MARKER = "UNREAL_M_CORONAMAGIC_EQUIVALENT_V1"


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
        if (candidate / "src" / "eclipse-optical-effects.ts").is_file():
            return candidate
    fail(
        "Nu gasesc frontend/src/eclipse-optical-effects.ts. "
        "Pune installerul in folderul frontend/ si ruleaza-l de acolo."
    )
    raise AssertionError("unreachable")


def validate_png(data: bytes) -> tuple[int, int, int]:
    if len(data) < 100_000 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        fail(f"{TEXTURE_NAME} nu pare un PNG valid sau este incomplet.")
    if len(data) < 29:
        fail("Header PNG incomplet.")
    width, height = struct.unpack(">II", data[16:24])
    bit_depth = data[24]
    color_type = data[25]
    if width < 512 or height < 512:
        fail(f"Textura are rezolutie prea mica: {width}x{height}.")
    if color_type not in (4, 6):
        fail(
            f"Textura trebuie sa aiba canal alpha (PNG grayscale+alpha/RGBA); "
            f"color type detectat: {color_type}."
        )
    if bit_depth not in (8, 16):
        fail(f"Bit depth PNG nesuportat: {bit_depth}.")
    return width, height, color_type


def patch_source(source: str) -> tuple[str, bool]:
    required = [
        "class EclipseOpticalEffects",
        "CORONA_TEXTURE_URL",
        "CORONA_TEXTURE_OUTER_RADIUS_IN_MOON_RADII",
        "DIAMOND_START_COVERAGE",
        "BEADS_START_COVERAGE",
        "this.corona = this.collection.add({",
        "this.diamond = this.collection.add({",
        "private updateSkyMoonMask(",
        "private updateTotalitySkyAmbience(",
    ]
    missing = [marker for marker in required if marker not in source]
    if missing:
        fail(
            "src/eclipse-optical-effects.ts nu pare versiunea V6/V7 asteptata; "
            "lipsesc: " + ", ".join(missing) + ". Nu am modificat nimic."
        )

    if MARKER in source:
        # Verify the already-installed version is complete and idempotent.
        for marker in [
            "private async loadUnrealCoronaTexture()",
            "createUnrealCoronaCanvas",
            "void this.loadUnrealCoronaTexture();",
            "this.corona.color = new Color(1, 1, 1, coronaTotalAlpha)",
        ]:
            if marker not in source:
                fail(f"Instalarea existenta pare incompleta: lipseste {marker!r}.")
        return source, False

    # 1. Point to the exact V7 texture name. Accept the known V5 / V7 URL only.
    url_pattern = re.compile(
        r"(?m)^(?P<prefix>[ \t]*const\s+CORONA_TEXTURE_URL\s*=\s*)"
        r"(?P<quote>['\"])(?P<url>[^'\"]+)(?P=quote)(?P<tail>\s*;[^\r\n]*)$"
    )
    urls = list(url_pattern.finditer(source))
    if len(urls) != 1:
        fail(f"Nu pot identifica unic CORONA_TEXTURE_URL (aparitii: {len(urls)}).")
    current_url = urls[0].group("url")
    if current_url != TEXTURE_URL and not re.fullmatch(
        r"/textures/(?:eclipse-corona-reference-v\d+|eclipse-corona-crisp-v7)\.png",
        current_url,
    ):
        fail(f"URL de coroana necunoscut: {current_url!r}; nu il suprascriu.")
    url_replacement = (
        f"{urls[0].group('prefix')}\"{TEXTURE_URL}\"; "
        f"// {MARKER}: user texture, Unreal material equivalent"
    )
    source = source[:urls[0].start()] + url_replacement + source[urls[0].end():]

    # 2. Add the CPU-side texture processor once, before the diamond canvas helper.
    helper_anchor = "function createDiamondCanvas(): HTMLCanvasElement {"
    if source.count(helper_anchor) != 1:
        fail("Nu gasesc unic createDiamondCanvas() pentru inserarea procesorului de textura.")
    helper = r'''/**
 * Loads the supplied RGBA corona and mirrors the Unreal M_CoronaMagic graph.
 * Unreal: RGB * 10 -> EyeAdaptationInverse -> Emissive Color.
 * Web: fixed linear-light gain 10, clipped to display white (no auto-exposure
 * is used by this renderer). The opacity branch mirrors Subtract(0.01)->Clamp;
 * the source PNG alpha is also applied so fully transparent RGB padding stays
 * transparent (the source art stores a pale RGB value in transparent texels).
 */
function createUnrealCoronaCanvas(source: HTMLImageElement): HTMLCanvasElement {
  const width = source.naturalWidth || source.width;
  const height = source.naturalHeight || source.height;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) throw new Error('Nu pot crea canvas-ul pentru textura coroanei.');
  context.drawImage(source, 0, 0, width, height);
  const image = context.getImageData(0, 0, width, height);
  const pixels = image.data;

  const srgbToLinear = (value: number): number =>
    value <= 0.04045 ? value / 12.92 : Math.pow((value + 0.055) / 1.055, 2.4);
  const linearToSrgb = (value: number): number =>
    value <= 0.0031308 ? value * 12.92 : 1.055 * Math.pow(value, 1 / 2.4) - 0.055;

  for (let index = 0; index < pixels.length; index += 4) {
    const sourceAlpha = pixels[index + 3] / 255;
    if (sourceAlpha <= 0) {
      pixels[index + 3] = 0;
      continue;
    }

    const r = pixels[index] / 255;
    const g = pixels[index + 1] / 255;
    const b = pixels[index + 2] / 255;
    const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;

    // Material Opacity Override: clamp(TextureRGB - 0.01, 0, 1).
    // The alpha from the supplied RGBA PNG is additionally required because
    // its transparent padding intentionally retains near-white RGB values.
    const materialOpacity = clamp(luminance - 0.01, 0, 1);
    pixels[index + 3] = Math.round(255 * sourceAlpha * materialOpacity);

    // Material Emissive: TextureRGB * 10, in linear light, clipped to LDR.
    // The browser's Cesium billboard is LDR, so values above 1 become white.
    for (let channel = 0; channel < 3; channel += 1) {
      const sourceSrgb = pixels[index + channel] / 255;
      const boostedLinear = clamp(srgbToLinear(sourceSrgb) * 10, 0, 1);
      pixels[index + channel] = Math.round(clamp(linearToSrgb(boostedLinear), 0, 1) * 255);
    }
  }

  context.putImageData(image, 0, 0);
  return canvas;
}

function loadCoronaImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.decoding = 'async';
    image.crossOrigin = 'anonymous';
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error(`Nu pot incarca textura coroanei: ${url}`));
    image.src = url;
  });
}

'''
    source = source.replace(helper_anchor, helper + helper_anchor, 1)

    # 3. Add the asynchronous loader immediately after the corona billboard is created.
    constructor_start = source.index("    this.corona = this.collection.add({")
    diamond_start = source.index("    this.diamond = this.collection.add({", constructor_start)
    between = source[constructor_start:diamond_start]
    if "void this.loadUnrealCoronaTexture();" not in between:
        source = source[:diamond_start] + "    void this.loadUnrealCoronaTexture();\n" + source[diamond_start:]

    method_anchor = "  private updateSkyMoonMask(moonDirection: Cartesian3, moonAngularRadius: number): void {"
    if source.count(method_anchor) != 1:
        fail("Nu gasesc unic updateSkyMoonMask() pentru inserarea loaderului.")
    method = r'''  private async loadUnrealCoronaTexture(): Promise<void> {
    try {
      const source = await loadCoronaImage(CORONA_TEXTURE_URL);
      if (this.destroyed || this.viewer.isDestroyed()) return;
      const processedCanvas = createUnrealCoronaCanvas(source);
      if (this.destroyed || this.viewer.isDestroyed()) return;
      // BillboardCollection accepts an HTMLCanvasElement as its image source.
      this.corona.image = processedCanvas;
      this.viewer.scene.requestRender();
    } catch (error) {
      console.error('[Eclipse corona] Nu s-a putut pregati textura Unreal:', error);
      this.corona.show = false;
    }
  }

'''
    source = source.replace(method_anchor, method + method_anchor, 1)

    # 4. Remove the old global opacity multiplier: the texture now carries the
    # exact opacity mask created from the Unreal graph.
    old_color = "this.corona.color = new Color(1, 1, 1, 0.84 * coronaTotalAlpha);"
    new_color = "this.corona.color = new Color(1, 1, 1, coronaTotalAlpha); // Unreal opacity mask is baked into the canvas."
    if source.count(old_color) == 1:
        source = source.replace(old_color, new_color, 1)
    elif new_color not in source:
        fail("Nu gasesc multiplicatorul de alpha al coroanei din V6; nu il schimb automat.")

    # 5. Confirm that the unrelated eclipse controls remain unchanged.
    for marker in [
        "const DIAMOND_START_COVERAGE = 0.997",
        "const BEADS_START_COVERAGE = 0.99925",
        "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999",
        "CORONA_TEXTURE_OUTER_RADIUS_IN_MOON_RADII = 1.30",
        "this.updateTotalitySkyAmbience(coverage)",
    ]:
        if marker not in source:
            fail(f"Verificare de siguranta esuata dupa patch: {marker}")

    # Avoid accidental duplicate helpers/methods after patching.
    if source.count("function createUnrealCoronaCanvas(") != 1:
        fail("Verificare esuata: helperul de textura nu este unic.")
    if source.count("private async loadUnrealCoronaTexture()") != 1:
        fail("Verificare esuata: loaderul coroanei nu este unic.")
    return source, True


def atomic_write(path: Path, data: bytes) -> None:
    temp = path.with_name(path.name + ".unreal-corona-v1-tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def main() -> None:
    frontend = find_frontend()
    effects_path = frontend / "src" / "eclipse-optical-effects.ts"
    texture_source = SCRIPT_DIR / TEXTURE_NAME
    if not texture_source.is_file():
        # Also accept an image the user has already copied into the app.
        candidates = [
            frontend / "public" / "textures" / TEXTURE_NAME,
            frontend / "public" / TEXTURE_NAME,
        ]
        texture_source = next((p for p in candidates if p.is_file()), texture_source)
    if not texture_source.is_file():
        fail(
            f"Nu gasesc {TEXTURE_NAME}. Pune PNG-ul langa installer sau deja in "
            "frontend/public/textures/."
        )

    texture_bytes = texture_source.read_bytes()
    width, height, color_type = validate_png(texture_bytes)
    try:
        original = effects_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        fail(f"Nu pot citi {effects_path}: {exc}")

    patched, changed = patch_source(original)
    texture_dest = frontend / "public" / "textures" / TEXTURE_NAME
    texture_dest.parent.mkdir(parents=True, exist_ok=True)
    texture_changed = not texture_dest.is_file() or texture_dest.read_bytes() != texture_bytes

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    if changed:
        backup = effects_path.with_name(effects_path.name + f".backup-unreal-corona-v1-{timestamp}")
        try:
            shutil.copy2(effects_path, backup)
            backups.append((effects_path, backup))
        except OSError as exc:
            fail(f"Nu pot crea backup pentru TypeScript: {exc}")
    if texture_changed and texture_dest.exists():
        backup = texture_dest.with_name(texture_dest.name + f".backup-unreal-corona-v1-{timestamp}")
        try:
            shutil.copy2(texture_dest, backup)
            backups.append((texture_dest, backup))
        except OSError as exc:
            fail(f"Nu pot crea backup pentru textura existenta: {exc}")

    written: list[Path] = []
    try:
        if changed:
            atomic_write(effects_path, patched.encode("utf-8"))
            written.append(effects_path)
        if texture_changed:
            atomic_write(texture_dest, texture_bytes)
            written.append(texture_dest)
    except OSError as exc:
        for target, backup in reversed(backups):
            try:
                shutil.copy2(backup, target)
            except OSError:
                pass
        fail(f"Scrierea a esuat; rollback din backup incercat. Detalii: {exc}")

    print("\nUnreal M_CoronaMagic equivalent V1 instalat cu succes.")
    print(f"Frontend: {frontend}")
    print(f"Textura:  {texture_dest}")
    print(f"Dimensiune PNG: {width} x {height}; color type: {color_type}; SHA-256: {sha256(texture_bytes)}")
    print("Material replicat:")
    print("  Emissive: RGB * 10 (linear light, limitat la alb in rendererul LDR).")
    print("  Opacity: clamp(luminance - 0.01, 0, 1) * alpha PNG.")
    print("  Centrul si exteriorul transparente raman transparente; Luna Cesium ramane vizibila.")
    print("  Fara EyeAdaptation / auto-exposure; foloseste emissive gain fix.")
    print("Neschimbate: dimensiunea coroanei 1.30x diametrul Lunii, gradientul V6,")
    print("tranzitia cerului, fazele Lunii, pozitiile DE440 si pragurile Diamond/Bailey.")
    if backups:
        print("Backup-uri:")
        for _, backup in backups:
            print(f"  {backup}")
    else:
        print("Backup: nu a fost necesar; codul si textura erau deja instalate.")
    print("\nAcum ruleaza: npm run build")
    print("Apoi, daca build-ul reuseste: npm run dev")


if __name__ == "__main__":
    main()
