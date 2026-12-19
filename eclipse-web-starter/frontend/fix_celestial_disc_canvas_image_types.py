#!/usr/bin/env python3
"""Fix Cesium Billboard.image TypeScript assignments in the Sun/Moon V3 renderer.

Run from eclipse-web-starter/frontend:
    python3 fix_celestial_disc_canvas_image_types.py
    npm run build

Cesium's BillboardCollection.add options accept canvas image sources, but the
Billboard.image setter in the installed Cesium typings is declared as string.
This patch converts canvas sources to cached PNG data URLs at setter boundaries.
"""
from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path

MARKER = "CELESTIAL_DISC_BILLBOARD_IMAGE_URL_FIX_V1"


def replace_exact(source: str, old: str, new: str, expected: int, label: str) -> str:
    count = source.count(old)
    if count != expected:
        raise RuntimeError(f"{label}: expected {expected} matching block(s), found {count}.")
    return source.replace(old, new)


def main() -> None:
    root = Path(__file__).resolve().parent
    renderer_path = root / "src" / "celestial-disc-renderer.ts"
    if not renderer_path.is_file():
        raise RuntimeError("Missing src/celestial-disc-renderer.ts. Run the Sun/Moon V3 installer first.")

    original = renderer_path.read_text(encoding="utf-8")
    if MARKER in original:
        print("Celestial disc canvas image type fix is already installed.")
        return
    if "REALISTIC_SUN_MOON_ANGULAR_DISCS_V3" not in original:
        raise RuntimeError("The renderer is not the expected Sun/Moon V3 module; no files were changed.")

    source = original

    helper_anchor = "function loadImage(url: string): Promise<HTMLImageElement> {\n"
    helper = '''// Cesium's Billboard.image setter is typed as a URL string. Cache each\n// canvas encoding so a frame update never re-encodes an unchanged image.\nconst canvasDataUrlCache = new WeakMap<HTMLCanvasElement, string>();\n\nfunction canvasToDataUrl(canvas: HTMLCanvasElement): string {\n  const cached = canvasDataUrlCache.get(canvas);\n  if (cached) return cached;\n  const dataUrl = canvas.toDataURL('image/png');\n  canvasDataUrlCache.set(canvas, dataUrl);\n  return dataUrl;\n}\n\n'''
    source = replace_exact(source, helper_anchor, helper + helper_anchor, 1, "Insert cached canvas-to-data-URL helper")

    # Constructor options also use URL strings for consistency, although the
    # add() options accept a wider image-source type than the Billboard setter.
    source = replace_exact(source, "      image: this.sunCanvas,\n", "      image: canvasToDataUrl(this.sunCanvas),\n", 1, "Initialize Sun billboard image")
    source = replace_exact(source, "      image: this.moonCanvas,\n", "      image: canvasToDataUrl(this.moonCanvas),\n", 1, "Initialize Moon billboard image")

    assignments = [
        ("      this.sunDisc.image = this.sunCanvas;\n", "      this.sunDisc.image = canvasToDataUrl(this.sunCanvas);\n", 1, "Set loaded Sun disc image"),
        ("      if (!this.moonIsSilhouette) this.moonDisc.image = this.moonCanvas;\n", "      if (!this.moonIsSilhouette) this.moonDisc.image = canvasToDataUrl(this.moonCanvas);\n", 1, "Restore loaded Moon disc image"),
        ("      if (!eclipsingMoon) this.moonDisc.image = this.moonCanvas;\n", "      if (!eclipsingMoon) this.moonDisc.image = canvasToDataUrl(this.moonCanvas);\n", 1, "Restore textured Moon after eclipse"),
        ("        this.moonDisc.image = this.moonOverlapCanvas;\n", "        this.moonDisc.image = canvasToDataUrl(this.moonOverlapCanvas);\n", 1, "Set Moon/Sun overlap silhouette mask"),
        ("        this.moonDisc.image = this.moonCanvas;\n", "        this.moonDisc.image = canvasToDataUrl(this.moonCanvas);\n", 1, "Update phase-lit Moon texture"),
    ]
    for old, new, expected, label in assignments:
        source = replace_exact(source, old, new, expected, label)

    source = source.replace(
        "// REALISTIC_SUN_MOON_ANGULAR_DISCS_V3\n",
        "// REALISTIC_SUN_MOON_ANGULAR_DISCS_V3\n// " + MARKER + "\n",
        1,
    )

    required = [
        MARKER,
        "const canvasDataUrlCache = new WeakMap<HTMLCanvasElement, string>();",
        "function canvasToDataUrl(canvas: HTMLCanvasElement): string",
        "this.sunDisc.image = canvasToDataUrl(this.sunCanvas);",
        "this.moonDisc.image = canvasToDataUrl(this.moonOverlapCanvas);",
    ]
    missing = [needle for needle in required if needle not in source]
    if missing:
        raise RuntimeError("Preflight validation failed: " + ", ".join(missing))

    # Ensure no HTMLCanvasElement assignment remains at a Billboard.image setter.
    forbidden = [
        "this.sunDisc.image = this.sunCanvas;",
        "this.moonDisc.image = this.moonCanvas;",
        "this.moonDisc.image = this.moonOverlapCanvas;",
    ]
    remaining = [needle for needle in forbidden if needle in source]
    if remaining:
        raise RuntimeError("Unconverted Billboard.image assignment(s): " + ", ".join(remaining))

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = renderer_path.with_name(f"{renderer_path.name}.backup-image-types-{stamp}")
    shutil.copy2(renderer_path, backup_path)
    renderer_path.write_text(source, encoding="utf-8")

    print("Celestial disc Billboard.image type fix installed successfully.")
    print("Changes:")
    print("  - Converts canvas frames to Cesium-compatible PNG data URLs.")
    print("  - Caches each conversion using a WeakMap to avoid repeated encoding.")
    print("  - Fixes Sun, Moon, eclipse-overlap and lunar-phase image assignments.")
    print("  - Preserves DE440 sizing, eclipse silhouette, corona and optical thresholds.")
    print("Backup:", backup_path.name)
    print("Next: npm run build && npm run dev")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"PATCH FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
