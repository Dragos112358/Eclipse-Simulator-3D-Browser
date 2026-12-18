#!/usr/bin/env python3
"""Extend the star glow control to 1..500,000 and speed top-view map drag 3x.

Run from any directory; the script patches src/App.tsx and src/star-field.ts
next to this installer. It creates timestamped backups and is idempotent.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

APP_MARKER = "STAR_GLOW_RANGE_1_TO_500K_AND_MAP_DRAG_3X_V1"
STAR_MARKER = "STAR_GLOW_RANGE_1_TO_500K_V1"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def patch_app(source: str) -> str:
    if APP_MARKER in source:
        return source

    # The current UI control is Star Glow Multiplier. Use a logarithmic slider
    # so both the low end and the 500k high end remain practically adjustable.
    old_slider = '''<div className="star-glow-control">\n  <div className="star-glow-control-heading"><strong>Star Glow Multiplier</strong><output>{starGlowMultiplier.toLocaleString()}</output></div>\n  <input className="star-glow-range" type="range" min={10} max={10000} step={10} value={starGlowMultiplier} onChange={(event) => {\n    const value = Number(event.target.value);\n    starGlowMultiplierRef.current = value;\n    setStarGlowMultiplier(value);\n    starFieldOverlayRef.current?.setStarGlowMultiplier(value);\n  }} />\n  <small>Linear 2.512<sup>−Mag</sup> brightness · emissive tone mapping</small>\n</div>'''
    new_slider = '''<div className="star-glow-control">\n  <div className="star-glow-control-heading"><strong>Star Glow Multiplier</strong><output>{starGlowMultiplier.toLocaleString()}</output></div>\n  <input\n    className="star-glow-range"\n    type="range"\n    min={0}\n    max={1000}\n    step={1}\n    value={Math.round((Math.log(Math.max(1, starGlowMultiplier)) / Math.log(500_000)) * 1000)}\n    aria-label="Star Glow Multiplier, 1 to 500,000, logarithmic scale"\n    onChange={(event) => {\n      const normalized = Number(event.target.value) / 1000;\n      const value = Math.max(1, Math.round(Math.pow(500_000, normalized)));\n      starGlowMultiplierRef.current = value;\n      setStarGlowMultiplier(value);\n      starFieldOverlayRef.current?.setStarGlowMultiplier(value);\n    }}\n  />\n  <small>Logarithmic range 1–500,000 · 2.512<sup>−Mag</sup> photometric brightness · emissive tone mapping</small>\n</div>'''
    source = replace_once(source, old_slider, new_slider, "Star glow slider")

    old_drag = '''          // At million-kilometre zoom, raw metres/pixel is astronomical and a\n          // tiny mouse drag can sweep the observer around the whole Earth.\n          const metresPerPixel = Math.min(rawMetresPerPixel, OVERHEAD_MAP_MAX_METRES_PER_PIXEL);'''
    new_drag = '''          // Keep the existing zoom-dependent, capped and smooth mapping, but\n          // increase map-pan travel by 3x. The cap is applied before the factor,\n          // so the high-zoom safety limit is preserved proportionally.\n          const metresPerPixel = Math.min(rawMetresPerPixel, OVERHEAD_MAP_MAX_METRES_PER_PIXEL) * 3;'''
    source = replace_once(source, old_drag, new_drag, "Top-view map drag sensitivity")

    # Insert marker near the modified star control's state for easy diagnosis.
    state_anchor = "  const [starGlowMultiplier, setStarGlowMultiplier] = useState(1000);"
    source = replace_once(
        source,
        state_anchor,
        f"  // {APP_MARKER}\n" + state_anchor,
        "App patch marker insertion",
    )

    if "min={0}" not in source or "Math.pow(500_000, normalized)" not in source:
        raise RuntimeError("Star glow slider validation failed after patching.")
    if "OVERHEAD_MAP_MAX_METRES_PER_PIXEL) * 3" not in source:
        raise RuntimeError("Map drag speed validation failed after patching.")
    return source


def patch_star_field(source: str) -> str:
    if STAR_MARKER in source:
        return source

    old_setter = '''  setStarGlowMultiplier(value: number): void {\n    if (!Number.isFinite(value)) return;\n    this.starGlowMultiplier = clamp(value, 10, 10_000);\n    this.requestRender();\n  }'''
    new_setter = f'''  // {STAR_MARKER}\n  setStarGlowMultiplier(value: number): void {{\n    if (!Number.isFinite(value)) return;\n    this.starGlowMultiplier = clamp(value, 1, 500_000);\n    this.requestRender();\n  }}'''
    source = replace_once(source, old_setter, new_setter, "Star-field glow multiplier clamp")

    old_comment = '''      // Keep the catalogue's linear 2.512^-magnitude ratio. Only the final\n      // display conversion is tone-mapped, like an emissive HDR material.\n      // 1,000 on the slider is the normal reference exposure; 10..10,000\n      // spans subdued to deliberately exaggerated Unreal-style star glow.'''
    new_comment = '''      // Keep the catalogue's linear 2.512^-magnitude ratio. Only the final\n      // display conversion is tone-mapped, like an emissive HDR material.\n      // The UI exposes a logarithmic 1..500,000 range; 1,000 remains the\n      // reference exposure and larger values deliberately exaggerate the glow.'''
    source = replace_once(source, old_comment, new_comment, "Star-field glow range documentation")

    if "clamp(value, 1, 500_000)" not in source:
        raise RuntimeError("Star-field range validation failed after patching.")
    return source


def main() -> int:
    root = Path(__file__).resolve().parent
    app_path = root / "src" / "App.tsx"
    star_path = root / "src" / "star-field.ts"

    if not app_path.is_file() or not star_path.is_file():
        print("PATCH FAILED: run this script from inside eclipse-web-starter/frontend (or keep it there).")
        print(f"Expected: {app_path}")
        print(f"Expected: {star_path}")
        return 2

    app_original = app_path.read_text(encoding="utf-8")
    star_original = star_path.read_text(encoding="utf-8")

    if APP_MARKER in app_original and STAR_MARKER in star_original:
        print("Star glow 1..500,000 and 3x map drag are already installed. No files changed.")
        return 0

    try:
        app_updated = patch_app(app_original)
        star_updated = patch_star_field(star_original)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No source files were changed.")
        return 1

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    for path in (app_path, star_path):
        backup = path.with_name(f"{path.name}.backup-star-range-drag-{stamp}")
        shutil.copy2(path, backup)
        backups.append((path, backup))

    try:
        app_tmp = app_path.with_suffix(app_path.suffix + ".tmp")
        star_tmp = star_path.with_suffix(star_path.suffix + ".tmp")
        app_tmp.write_text(app_updated, encoding="utf-8", newline="\n")
        star_tmp.write_text(star_updated, encoding="utf-8", newline="\n")
        app_tmp.replace(app_path)
        star_tmp.replace(star_path)
    except Exception as exc:
        # Restore both original sources if either write fails.
        for path, backup in backups:
            shutil.copy2(backup, path)
        for tmp in (app_path.with_suffix(app_path.suffix + ".tmp"), star_path.with_suffix(star_path.suffix + ".tmp")):
            if tmp.exists():
                tmp.unlink()
        print(f"PATCH FAILED while writing files: {exc}")
        print("Original source files were restored from the timestamped backups.")
        return 1

    print("Star/map adjustments installed successfully.")
    print("  Star Glow Multiplier: 1 .. 500,000 (logarithmic slider)")
    print("  Top-view map drag: 3x faster; existing smooth geodesic pan retained")
    for path, backup in backups:
        print(f"  Updated: {path}")
        print(f"  Backup:  {backup}")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    sys.exit(main())
