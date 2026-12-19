#!/usr/bin/env python3
"""Install a strong but controlled solar aureole in Eclipse Simulator.

Targets eclipse-web-starter/frontend/src/celestial-disc-renderer.ts.
Keeps the DE440 solar-disc diameter, lunar eclipse mask and eye adaptation
logic unchanged. Safe to run repeatedly; creates a timestamped backup.
"""
from __future__ import annotations

import datetime as _dt
import re
import shutil
import sys
from pathlib import Path

TARGET_RELATIVE = Path("src") / "celestial-disc-renderer.ts"
CLASS_FIELD = "  private readonly sunDisc: DiscBillboard;\n"
CONSTRUCTOR_BLOCK = """    this.sunDisc = this.collection.add({
      image: this.sunImageUrl,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: false,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
    });
"""
SIZE_BLOCK = """    this.sunDisc.width = sunPixels;
    this.sunDisc.height = sunPixels;
"""
HIDE_BLOCK = """    this.sunDisc.show = false;
    this.moonDisc.show = false;
"""
BEHIND_CAMERA_BLOCK = """      this.sunDisc.show = false;
      this.moonDisc.show = false;
"""

GLOW_FUNCTION = r'''// SOLAR_RADIANCE_HALO_V1
// Independent screen-space aureole. It is not part of the solar photosphere
// and therefore cannot change the measured solar limb or the lunar mask.
function createSolarRadianceCanvas(): HTMLCanvasElement {
  const size = DISC_SIZE * 2;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Could not create the solar-radiance canvas.');
  const c = size * 0.5;
  const r = DISC_SIZE * 0.5;
  const gradient = ctx.createRadialGradient(c, c, r * 0.82, c, c, r * 1.94);
  // Extremely bright inner aureole, fading smoothly to transparent.
  gradient.addColorStop(0.00, 'rgba(255,255,255,1.00)');
  gradient.addColorStop(0.13, 'rgba(255,255,255,0.92)');
  gradient.addColorStop(0.31, 'rgba(255,255,248,0.62)');
  gradient.addColorStop(0.56, 'rgba(255,246,225,0.28)');
  gradient.addColorStop(0.78, 'rgba(255,235,200,0.10)');
  gradient.addColorStop(1.00, 'rgba(255,220,170,0.00)');
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, size, size);
  return canvas;
}

'''


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def main() -> None:
    here = Path(__file__).resolve().parent
    # Accept both the normal frontend/ placement and running from project root.
    candidates = [
        here / TARGET_RELATIVE,
        here / "frontend" / TARGET_RELATIVE,
        here / "eclipse-web-starter" / "frontend" / TARGET_RELATIVE,
    ]
    target = next((p for p in candidates if p.is_file()), None)
    if target is None:
        fail(
            "Nu gasesc src/celestial-disc-renderer.ts. Pune scriptul in "
            "eclipse-web-starter/frontend/ si ruleaza-l de acolo, sau din radacina proiectului."
        )

    text = target.read_text(encoding="utf-8")
    marker = "// SOLAR_RADIANCE_HALO_V1"
    if marker in text:
        print("Patch-ul Solar Radiance V1 este deja instalat. Nu am modificat nimic.")
        return

    required = {
        "campul sunDisc": CLASS_FIELD,
        "crearea billboard-ului solar": CONSTRUCTOR_BLOCK,
        "actualizarea dimensiunii DE440": SIZE_BLOCK,
        "blocul hide()": HIDE_BLOCK,
        "blocul pentru Soarele din spatele camerei": BEHIND_CAMERA_BLOCK,
    }
    for description, snippet in required.items():
        if snippet not in text:
            fail(
                f"Structura asteptata pentru {description} nu exista. "
                "N-am modificat fisierul; versiunea rendererului pare diferita."
            )

    if "function createSunBallCanvas(): HTMLCanvasElement" not in text:
        fail("Nu gasesc functia createSunBallCanvas(); versiune de renderer necunoscuta.")
    if "private updateEyeAdaptation(" not in text or "drawSolarWithLunarSilhouette(" not in text:
        fail("Nu gasesc eye adaptation sau compozitia siluetei Lunii; refuz patch-ul.")

    updated = text
    updated = updated.replace(
        "function createSunBallCanvas(): HTMLCanvasElement {",
        GLOW_FUNCTION + "function createSunBallCanvas(): HTMLCanvasElement {",
        1,
    )
    updated = updated.replace(
        CLASS_FIELD,
        CLASS_FIELD
        + "  private readonly sunRadiance: DiscBillboard;\n"
        + "  private readonly solarRadianceCanvas = createSolarRadianceCanvas();\n"
        + "  private readonly solarRadianceImageUrl = canvasToDataUrl(this.solarRadianceCanvas);\n",
        1,
    )
    updated = updated.replace(
        CONSTRUCTOR_BLOCK,
        CONSTRUCTOR_BLOCK
        + """    // Independent halo: add it before the opaque Sun/Moon discs, so the
    // exact white photosphere and the black lunar silhouette stay in front.
    this.sunRadiance = this.collection.add({
      image: this.solarRadianceImageUrl,
      position: Cartesian3.ZERO,
      width: 1,
      height: 1,
      sizeInMeters: false,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.CENTER,
      show: false,
      disableDepthTestDistance: Number.POSITIVE_INFINITY,
    });
""",
        1,
    )
    updated = updated.replace(
        SIZE_BLOCK,
        SIZE_BLOCK
        + """    // About 3.85x solar diameter: dramatic bloom without enlarging the Sun.
    this.sunRadiance.position = this.sunDisc.position;
    this.sunRadiance.width = sunPixels * 3.85;
    this.sunRadiance.height = sunPixels * 3.85;
    this.sunRadiance.show = true;
""",
        1,
    )
    updated = updated.replace(
        HIDE_BLOCK,
        "    this.sunDisc.show = false;\n    this.sunRadiance.show = false;\n    this.moonDisc.show = false;\n",
        1,
    )
    updated = updated.replace(
        BEHIND_CAMERA_BLOCK,
        "      this.sunDisc.show = false;\n      this.sunRadiance.show = false;\n      this.moonDisc.show = false;\n",
        1,
    )

    # Safety assertions: key behaviour and values are unchanged.
    for token in (
        "const targetExposure = 1.0 - 0.78 * stimulus;",
        "drawSolarWithLunarSilhouette(",
        "context.fillStyle = '#010205';",
        "this.sunDisc.width = sunPixels;",
        "this.sunDisc.height = sunPixels;",
        "this.moonDisc.show = false;",
    ):
        if token not in updated:
            fail(f"Verificare post-patch esuata: lipseste {token!r}.")
    if updated.count(marker) != 1:
        fail("Patch marker duplication detected.")

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-solar-radiance-{stamp}")
    shutil.copy2(target, backup)
    target.write_text(updated, encoding="utf-8", newline="\n")

    # Re-read to catch encoding/write issues before reporting success.
    check = target.read_text(encoding="utf-8")
    if marker not in check or "this.sunRadiance.width = sunPixels * 3.85;" not in check:
        shutil.copy2(backup, target)
        fail("Verificarea fisierului scris a esuat; am restaurat backup-ul.")

    print("Solar Radiance V1 instalat cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup:           {backup}")
    print("Neschimbate: dimensiunea Soarelui DE440, masca Lunii, eye adaptation.")
    print("Urmatorul pas: cd frontend && npm run build")


if __name__ == "__main__":
    main()
