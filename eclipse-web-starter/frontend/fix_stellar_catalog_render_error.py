#!/usr/bin/env python3
"""Repair the Cesium star-catalogue material ownership bug.

Run from eclipse-web-starter/frontend:
    python fix_stellar_catalog_render_error.py

The old renderer shared one Cesium Material across hundreds of polylines.
PolylineCollection destroys each polyline's material when rebuilding/removing
polylines, so a shared instance could be destroyed while other polylines still
referenced it. Each polyline now receives its own Color material instance.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

OLD = """    const lineMaterial = Material.fromType(Material.ColorType, {
      color: Color.fromCssColorString('#8ac9ff').withAlpha(0.52),
    });
    const groupMembers = new Map<string, Set<string>>();
    for (const segment of allSegments.values()) {
      const polyline = this.lineCollection.add({
        positions: [new Cartesian3(), new Cartesian3()],
        width: 1.05,
        material: lineMaterial,
        show: this.constellationLinesVisible,
      });"""

NEW = """    // STELLAR_LINE_MATERIAL_OWNERSHIP_FIX_V1
    // PolylineCollection destroys a polyline's Material when that polyline is
    // removed. Never share one Material instance across multiple polylines.
    const groupMembers = new Map<string, Set<string>>();
    for (const segment of allSegments.values()) {
      const polyline = this.lineCollection.add({
        positions: [new Cartesian3(), new Cartesian3()],
        width: 1.05,
        material: Material.fromType(Material.ColorType, {
          color: Color.fromCssColorString('#8ac9ff').withAlpha(0.52),
        }),
        show: this.constellationLinesVisible,
      });"""

MARKER = "STELLAR_LINE_MATERIAL_OWNERSHIP_FIX_V1"


def find_frontend() -> Path:
    here = Path(__file__).resolve().parent
    cwd = Path.cwd().resolve()
    candidates = [
        cwd,
        cwd / "frontend",
        cwd / "eclipse-web-starter" / "frontend",
        here,
        here / "frontend",
        here.parent / "frontend",
        here.parent / "eclipse-web-starter" / "frontend",
    ]
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "src" / "star-field.ts").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not find src/star-field.ts. Put this repair script in "
        "eclipse-web-starter/frontend/ or run it from that directory."
    )


def patch_file(path: Path, label: str) -> str:
    source = path.read_text(encoding="utf-8")
    if MARKER in source:
        return f"Already repaired: {label}"
    count = source.count(OLD)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one vulnerable material block, found {count}. "
            "No file was changed. Check whether this is the same catalogue version."
        )
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.backup-material-fix-{stamp}")
    shutil.copy2(path, backup)
    path.write_text(source.replace(OLD, NEW, 1), encoding="utf-8")
    return f"Repaired: {label}\nBackup: {backup}"


def main() -> None:
    frontend = find_frontend()
    ts_path = frontend / "src" / "star-field.ts"
    print(patch_file(ts_path, str(ts_path)))

    # Also update the installer sitting beside the frontend so it will not
    # reintroduce the old shared-material implementation on a future reinstall.
    installer_path = Path(__file__).resolve().with_name("install_stellar_catalog.py")
    if installer_path.is_file():
        print(patch_file(installer_path, str(installer_path)))
    else:
        print("Original installer not found beside repair script; runtime module is repaired.")

    print("\nDone. Restart the Vite dev server, then run npm run build.")
    print("The built-in star/constellation JSON and localStorage imports were not changed.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"REPAIR FAILED: {exc}", file=sys.stderr)
        raise
