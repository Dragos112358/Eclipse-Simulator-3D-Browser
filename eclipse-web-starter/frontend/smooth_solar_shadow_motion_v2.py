#!/usr/bin/env python3
"""Smooth solar shadow motion and stabilize translucent ground projections.

Run from eclipse-web-starter/frontend:
    python3 smooth_solar_shadow_motion_v2.py

This patch keeps the physical DE440 geometry and terrain-clamped GroundPrimitives,
while reducing update latency, avoiding overlapping old/new translucent layers,
and cutting footprint generation to boundary rays only.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
MODULE = ROOT / "src" / "solar-eclipse-cones.ts"
MARKER = "SOLAR_SHADOW_TEMPORAL_SMOOTHING_V2"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def patch_module(source: str) -> str:
    if MARKER in source:
        return source

    source = replace_once(
        source,
        "const CONE_REBUILD_EPSILON_M = 12.0;\nconst CONE_REBUILD_INTERVAL_MS = 120.0;\nconst GROUND_REBUILD_EPSILON_M = 100.0;\nconst GROUND_REBUILD_INTERVAL_MS = 700.0;\nconst GROUND_PROJECTION_SEGMENTS = 72;\nconst GROUND_PROJECTION_RADIAL_STEPS = 12;\nconst GROUND_PROJECTION_GRANULARITY = CesiumMath.toRadians(0.25);",
        "// " + MARKER + "\n"
        "// Rebuild the fast 3D shells at 25 Hz. Terrain classification is much\n"
        "// heavier, so target 12.5 Hz while retaining the previous footprint\n"
        "// until the next terrain primitive is fully ready.\n"
        "const CONE_REBUILD_EPSILON_M = 1.5;\n"
        "const CONE_REBUILD_INTERVAL_MS = 40.0;\n"
        "const GROUND_REBUILD_EPSILON_M = 8.0;\n"
        "const GROUND_REBUILD_INTERVAL_MS = 60.0;\n"
        "// Only the outer tangent ring defines the footprint boundary. Interior\n"
        "// radial samples were discarded by the convex hull but cost 11x more rays.\n"
        "const GROUND_PROJECTION_SEGMENTS = 128;\n"
        "const GROUND_PROJECTION_RADIAL_STEPS = 1;\n"
        "const GROUND_PROJECTION_GRANULARITY = CesiumMath.toRadians(0.25);",
        "Increase shadow update cadence and optimize ground boundary sampling",
    )

    source = replace_once(
        source,
        "  const next: GroundPrimitive[] = [];\n"
        "    if (this.showUmbraGroundProjection && this.umbraColor.alpha > 0) {\n"
        "      const footprint = createGroundFootprint(\n"
        "        this.latestMoon, direction, sunMoonDistance, sunRadiusM, moonRadiusM, 'umbra',\n"
        "      );\n"
        "      if (footprint) {\n"
        "        const primitive = this.createGroundPrimitive(footprint, this.umbraColor);\n"
        "        if (primitive) next.push(primitive);\n"
        "      }\n"
        "    }\n"
        "    if (this.showPenumbraGroundProjection && this.penumbraColor.alpha > 0) {\n"
        "      const footprint = createGroundFootprint(\n"
        "        this.latestMoon, direction, sunMoonDistance, sunRadiusM, moonRadiusM, 'penumbra',\n"
        "      );\n"
        "      if (footprint) {\n"
        "        const primitive = this.createGroundPrimitive(footprint, this.penumbraColor);\n"
        "        if (primitive) next.push(primitive);\n"
        "      }\n"
        "    }",
        "  const next: GroundPrimitive[] = [];\n"
        "    // Compute the central and outer footprints from the exact same DE440\n"
        "    // frame. If both layers are enabled, cut the umbra out of the\n"
        "    // penumbra polygon so the two translucent colours are not alpha-stacked.\n"
        "    const umbraFootprint = this.showUmbraGroundProjection && this.umbraColor.alpha > 0\n"
        "      ? createGroundFootprint(this.latestMoon, direction, sunMoonDistance, sunRadiusM, moonRadiusM, 'umbra')\n"
        "      : null;\n"
        "    const penumbraFootprint = this.showPenumbraGroundProjection && this.penumbraColor.alpha > 0\n"
        "      ? createGroundFootprint(this.latestMoon, direction, sunMoonDistance, sunRadiusM, moonRadiusM, 'penumbra')\n"
        "      : null;\n"
        "    if (umbraFootprint) {\n"
        "      const primitive = this.createGroundPrimitive(umbraFootprint, this.umbraColor);\n"
        "      if (primitive) next.push(primitive);\n"
        "    }\n"
        "    if (penumbraFootprint) {\n"
        "      const holes = umbraFootprint ? [umbraFootprint] : [];\n"
        "      const primitive = this.createGroundPrimitive(penumbraFootprint, this.penumbraColor, holes);\n"
        "      if (primitive) next.push(primitive);\n"
        "    }",
        "Build non-overlapping umbra and penumbra ground layers",
    )

    source = replace_once(
        source,
        "  private createGroundPrimitive(positions: Cartesian3[], color: Color): GroundPrimitive | null {\n"
        "    if (positions.length < 32 || this.viewer.isDestroyed()) return null;\n"
        "    try {\n"
        "      const geometry = new PolygonGeometry({\n"
        "        polygonHierarchy: new PolygonHierarchy(positions),",
        "  private createGroundPrimitive(\n"
        "    positions: Cartesian3[],\n"
        "    color: Color,\n"
        "    holes: Cartesian3[][] = [],\n"
        "  ): GroundPrimitive | null {\n"
        "    if (positions.length < 32 || this.viewer.isDestroyed()) return null;\n"
        "    try {\n"
        "      const geometry = new PolygonGeometry({\n"
        "        polygonHierarchy: new PolygonHierarchy(\n"
        "          positions,\n"
        "          holes.map((ring) => new PolygonHierarchy(ring)),\n"
        "        ),",
        "Support a penumbra ring with an umbra hole",
    )

    source = replace_once(
        source,
        "        releaseGeometryInstances: true,\n"
        "      });\n"
        "      this.viewer.scene.primitives.add(primitive);\n"
        "      return primitive;",
        "        releaseGeometryInstances: true,\n"
        "        // Keep the new terrain layer hidden until the asynchronous\n"
        "        // classification is ready; otherwise old + new alpha layers\n"
        "        // overlap briefly and the shadow appears to pulse darker.\n"
        "        show: false,\n"
        "      });\n"
        "      this.viewer.scene.primitives.add(primitive);\n"
        "      return primitive;",
        "Hide pending terrain primitives until atomic swap",
    )

    source = replace_once(
        source,
        "      if (!next.every((primitive) => primitive.ready)) return;\n"
        "      this.removeGroundPrimitiveList(this.groundPrimitives);\n"
        "      this.groundPrimitives = next;\n"
        "      this.pendingGroundPrimitives = [];",
        "      if (!next.every((primitive) => primitive.ready)) return;\n"
        "      // Atomic hand-off in one postRender callback: remove the previous\n"
        "      // layer before revealing the new one. There is never a frame where\n"
        "      // old and new translucent footprints are composited together.\n"
        "      this.removeGroundPrimitiveList(this.groundPrimitives);\n"
        "      this.groundPrimitives = next;\n"
        "      for (const primitive of next) primitive.show = true;\n"
        "      this.pendingGroundPrimitives = [];",
        "Swap ground footprints atomically when ready",
    )

    return source


def main() -> int:
    if not MODULE.is_file():
        print(f"PATCH FAILED: Required file not found: {MODULE}")
        return 2

    original = MODULE.read_text(encoding="utf-8")
    if MARKER in original:
        print("Solar shadow smoothing V2 is already installed. No files changed.")
        return 0

    try:
        updated = patch_module(original)
    except Exception as error:
        print(f"PATCH FAILED: {error}")
        print("No files were changed. This patch expects the terrain-projection module from the previous installer.")
        return 3

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = MODULE.with_name(f"solar-eclipse-cones.ts.{stamp}.bak")
    shutil.copy2(MODULE, backup_path)
    try:
        MODULE.write_text(updated, encoding="utf-8")
    except Exception as error:
        shutil.copy2(backup_path, MODULE)
        print(f"PATCH FAILED WHILE WRITING: {error}")
        print("The original module has been restored from its backup.")
        return 4

    print("Solar shadow smoothing V2 installed successfully.")
    print("Changes:")
    print("  - 3D cones refresh at up to 25 Hz instead of ~8 Hz")
    print("  - Ground footprints target up to 16.7 Hz instead of ~1.4 Hz")
    print("  - Footprint generation uses 128 outer tangent rays, not 864 interior + boundary rays")
    print("  - Pending terrain primitives stay hidden until fully classified")
    print("  - Old footprint is removed before the new footprint is revealed (no alpha double-stack)")
    print("  - Penumbra polygon has an umbra hole when both 2D layers are enabled")
    print(f"Backup: {backup_path.name}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
