#!/usr/bin/env python3
"""Refine installed Cesium sky grids: lighter lines and exact polar convergence.

Place beside the frontend package.json and run:
    python refine_sky_grid_lines.py

Updates only src/sky-grid.ts and creates a timestamped backup first.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

MODULE_MARKER = "SKY_COORDINATE_GRIDS_MODULE_V1"
REFINEMENT_MARKER = "SKY_COORDINATE_GRIDS_REFINEMENT_V2"


def replace_once(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{description}: expected exactly one matching source block, found {count}. "
            "No file has been changed."
        )
    return source.replace(old, new, 1)


def main() -> int:
    frontend = Path(__file__).resolve().parent
    module_path = frontend / "src" / "sky-grid.ts"
    if not module_path.is_file():
        print(
            "ERROR: src/sky-grid.ts not found. Run the original fix_sky_coordinate_grids.py "
            "installer first, then place this refinement script in the frontend folder.",
            file=sys.stderr,
        )
        return 2

    source = module_path.read_text(encoding="utf-8")
    if MODULE_MARKER not in source:
        print("ERROR: src/sky-grid.ts is not the expected sky-grid module. Nothing changed.", file=sys.stderr)
        return 3
    if REFINEMENT_MARKER in source:
        print("Sky-grid visual refinement is already installed. No files changed.")
        return 0

    updated = source

    # Subtler strokes: reduce contrast/opacity first, and keep major references only slightly stronger.
    updated = replace_once(
        updated,
        "    const ringColor = Color.fromCssColorString('#8be8f2').withAlpha(0.34);\n"
        "    const meridianColor = Color.fromCssColorString('#65ddeb').withAlpha(0.56);\n"
        "    const horizonColor = Color.fromCssColorString('#c4f6fb').withAlpha(0.78);",
        "    // REFINED_STROKE_WEIGHT_V2: lower opacity keeps the grid readable without dominating terrain/sky.\n"
        "    const ringColor = Color.fromCssColorString('#8be8f2').withAlpha(0.20);\n"
        "    const meridianColor = Color.fromCssColorString('#65ddeb').withAlpha(0.32);\n"
        "    const horizonColor = Color.fromCssColorString('#c4f6fb').withAlpha(0.48);",
        "Refine azimuthal line opacity",
    )

    updated = replace_once(
        updated,
        "      this.addLine('azimuthal', points, color, altitude === 0 ? 1.8 : 1.0);",
        "      this.addLine('azimuthal', points, color, altitude === 0 ? 1.15 : 0.85);",
        "Refine azimuthal parallel width",
    )
    updated = replace_once(
        updated,
        "      this.addLine('azimuthal', points, meridianColor, azimuth % 90 === 0 ? 1.5 : 1.0);",
        "      this.addLine('azimuthal', points, meridianColor, azimuth % 90 === 0 ? 1.05 : 0.85);",
        "Refine azimuthal meridian width",
    )

    # The RA arcs previously stopped at +/-85 degrees. That left a visible gap at
    # the celestial poles. Extend them to +/-90 and snap the endpoint math so
    # every RA curve shares the exact same north/south pole position.
    updated = replace_once(
        updated,
        "    const parallelColor = Color.fromCssColorString('#ffd99b').withAlpha(0.37);\n"
        "    const meridianColor = Color.fromCssColorString('#ffc979').withAlpha(0.56);\n"
        "    const equatorColor = Color.fromCssColorString('#fff0c7').withAlpha(0.78);",
        "    // Softer warm equatorial reference lines, visually distinct from the horizontal grid.\n"
        "    const parallelColor = Color.fromCssColorString('#ffd99b').withAlpha(0.19);\n"
        "    const meridianColor = Color.fromCssColorString('#ffc979').withAlpha(0.31);\n"
        "    const equatorColor = Color.fromCssColorString('#fff0c7').withAlpha(0.48);",
        "Refine equatorial line opacity",
    )
    updated = replace_once(
        updated,
        "      this.addLine('equatorial', points, color, declination === 0 ? 1.8 : 1.0);",
        "      this.addLine('equatorial', points, color, declination === 0 ? 1.1 : 0.85);",
        "Refine equatorial parallel width",
    )
    updated = replace_once(
        updated,
        "      const points = sampleRange(-85, 85, 2.5).map((declination) => equatorial(ra, declination));\n"
        "      this.addLine('equatorial', points, meridianColor, ra % 6 === 0 ? 1.5 : 1.0);",
        "      // Reach both celestial poles. All RA meridians now meet precisely at Dec +/-90°.\n"
        "      const points = sampleRange(-90, 90, 2.5).map((declination) => equatorial(ra, declination));\n"
        "      this.addLine('equatorial', points, meridianColor, ra % 6 === 0 ? 1.05 : 0.85);",
        "Extend RA meridians to the celestial poles",
    )

    # Put an explicit label at the horizontal zenith, and state in the geometry
    # conversion that azimuth is undefined there: every meridian gets one exact
    # shared endpoint instead of near-identical floating-point coordinates.
    updated = replace_once(
        updated,
        "    const labelColor = Color.fromCssColorString('#c7f7ff');\n"
        "    for (const [text, azimuth] of directions) {",
        "    const labelColor = Color.fromCssColorString('#c7f7ff');\n"
        "    this.addLabel('azimuthal', 'ZENITH · 90°', horizontal(0, 90), labelColor);\n"
        "    for (const [text, azimuth] of directions) {",
        "Add explicit zenith label",
    )

    updated = replace_once(
        updated,
        "  private toLocalDirection(coordinate: GridCoordinate): [number, number, number] {\n"
        "    if (coordinate.system === 'horizontal') {\n"
        "      const cosAltitude = Math.cos(coordinate.altitudeRad);",
        "  private toLocalDirection(coordinate: GridCoordinate): [number, number, number] {\n"
        "    if (coordinate.system === 'horizontal') {\n"
        "      // Azimuth is undefined at zenith. Snap every azimuthal meridian to\n"
        "      // exactly the same unit vector so the lines visibly join, not nearly join.\n"
        "      if (Math.abs(coordinate.altitudeRad - Math.PI / 2) < 1e-10) return [0, 0, 1];\n"
        "      const cosAltitude = Math.cos(coordinate.altitudeRad);",
        "Snap azimuthal meridians to one zenith vertex",
    )

    updated = replace_once(
        updated,
        "    // Equatorial -> local ENU using hour angle H = local apparent sidereal time - RA.\n"
        "    const hourAngle = this.localSiderealRadians - coordinate.rightAscensionRad;",
        "    // Equatorial -> local ENU using hour angle H = local apparent sidereal time - RA.\n"
        "    // At Dec +/-90°, RA is undefined: snap every meridian to the same exact\n"
        "    // celestial-pole direction to close the polar intersections cleanly.\n"
        "    if (Math.abs(Math.abs(coordinate.declinationRad) - Math.PI / 2) < 1e-10) {\n"
        "      const poleSign = coordinate.declinationRad >= 0 ? 1 : -1;\n"
        "      return [0, poleSign * Math.cos(this.latitudeRadians), poleSign * Math.sin(this.latitudeRadians)];\n"
        "    }\n"
        "    const hourAngle = this.localSiderealRadians - coordinate.rightAscensionRad;",
        "Snap RA meridians to exact celestial poles",
    )

    # Marker is inserted near the module header, only after every replacement succeeded.
    updated = replace_once(
        updated,
        "// SKY_COORDINATE_GRIDS_MODULE_V1\n",
        "// SKY_COORDINATE_GRIDS_MODULE_V1\n// SKY_COORDINATE_GRIDS_REFINEMENT_V2 · lighter strokes and exact zenith/celestial-pole joins.\n",
        "Mark refined module version",
    )

    # Structural checks before touching disk.
    required = {
        "refinement marker": REFINEMENT_MARKER in updated,
        "reduced horizontal opacity": "withAlpha(0.20)" in updated,
        "reduced equatorial opacity": "withAlpha(0.19)" in updated,
        "zenith snap": "return [0, 0, 1]" in updated,
        "equatorial pole snap": "poleSign * Math.cos(this.latitudeRadians)" in updated,
        "RA meridians reach poles": "sampleRange(-90, 90, 2.5)" in updated,
        "zenith label": "ZENITH · 90°" in updated,
    }
    failed = [name for name, passed in required.items() if not passed]
    if failed:
        print("ERROR: internal validation failed: " + ", ".join(failed), file=sys.stderr)
        return 4

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = module_path.with_name(f"sky-grid.ts.backup-refinement-{timestamp}")
    shutil.copy2(module_path, backup_path)
    module_path.write_text(updated, encoding="utf-8", newline="\n")

    print("Sky-grid visual refinement installed successfully.")
    print(f"Updated: {module_path}")
    print(f"Backup: {backup_path}")
    print("Visual changes: thinner/lower-opacity strokes; exact zenith convergence; RA lines meet at both celestial poles.")
    print("The 50 km camera-centred shell and both independent Overlays switches are unchanged.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
