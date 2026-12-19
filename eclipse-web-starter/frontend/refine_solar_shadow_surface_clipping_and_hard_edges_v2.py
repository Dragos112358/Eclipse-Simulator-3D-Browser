#!/usr/bin/env python3
"""Refine solar shadow cone first-impact clipping and ground penumbra edge.

Run from eclipse-web-starter/frontend:
    python3 refine_solar_shadow_surface_clipping_and_hard_edges_v2.py

This patch only edits src/solar-eclipse-cones.ts. It keeps the distinct
umbra/antumbra/penumbra colours and all existing Settings/UI bindings.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import shutil
import sys

TARGET = Path("src/solar-eclipse-cones.ts")
GEOMETRY_MARKER = "SOLAR_SHADOW_FIRST_IMPACT_CLIPPING_V2"
PENUMBRA_MARKER = "SOLAR_SHADOW_SOLID_PENUMBRA_FOOTPRINT_V2"

OLD_GEOMETRY = """  for (let axialIndex = 0; axialIndex <= axialSegments; axialIndex += 1) {
    const t = axialIndex / axialSegments;
    const center = new Cartesian3(
      definition.start.x + axis.x * length * t,
      definition.start.y + axis.y * length * t,
      definition.start.z + axis.z * length * t,
    );
    const radius = definition.startRadiusM + (definition.endRadiusM - definition.startRadiusM) * t;
    const ring: ConeMeshVertex[] = [];
    for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
      const angle = (angularIndex / angularSegments) * Math.PI * 2;
      const radial = new Cartesian3(
        right.x * Math.cos(angle) + up.x * Math.sin(angle),
        right.y * Math.cos(angle) + up.y * Math.sin(angle),
        right.z * Math.cos(angle) + up.z * Math.sin(angle),
      );
      const normal = new Cartesian3(
        radial.x - axis.x * slope,
        radial.y - axis.y * slope,
        radial.z - axis.z * slope,
      );
      Cartesian3.normalize(normal, normal);
      ring.push({
        position: new Cartesian3(
          center.x + radial.x * radius,
          center.y + radial.y * radius,
          center.z + radial.z * radius,
        ),
        normal,
      });
    }
    sideRings.push(ring);
  }
"""

NEW_GEOMETRY = """  // SOLAR_SHADOW_FIRST_IMPACT_CLIPPING_V2
  // Trace each cone generator independently and stop it at its FIRST WGS84
  // ellipsoid intersection. The previous triangle-only exterior clipping
  // retained both the near-side and far-side exterior pieces of a generator,
  // making the translucent cone appear to pass through the Earth and emerge
  // on the opposite hemisphere.
  const generatorStarts: Cartesian3[] = [];
  const generatorEnds: Cartesian3[] = [];
  const generatorRadials: Cartesian3[] = [];

  for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
    const angle = (angularIndex / angularSegments) * Math.PI * 2;
    const radial = new Cartesian3(
      right.x * Math.cos(angle) + up.x * Math.sin(angle),
      right.y * Math.cos(angle) + up.y * Math.sin(angle),
      right.z * Math.cos(angle) + up.z * Math.sin(angle),
    );
    const rayStart = new Cartesian3(
      definition.start.x + radial.x * definition.startRadiusM,
      definition.start.y + radial.y * definition.startRadiusM,
      definition.start.z + radial.z * definition.startRadiusM,
    );
    const theoreticalEnd = new Cartesian3(
      definition.end.x + radial.x * definition.endRadiusM,
      definition.end.y + radial.y * definition.endRadiusM,
      definition.end.z + radial.z * definition.endRadiusM,
    );

    let clippedEnd = Cartesian3.clone(theoreticalEnd, new Cartesian3());
    if (definition.clipToEarth) {
      const ray = Cartesian3.subtract(theoreticalEnd, rayStart, new Cartesian3());
      const rayLength = Cartesian3.magnitude(ray);
      if (Number.isFinite(rayLength) && rayLength > 1e-6) {
        Cartesian3.divideByScalar(ray, rayLength, ray);
        const firstEarthHit = rayEllipsoidIntersectionDistance(
          rayStart,
          ray,
          UNREAL_EARTH_CLIP_INSET_M,
        );
        if (firstEarthHit !== null && firstEarthHit > 0 && firstEarthHit < rayLength) {
          // Stay a metre outside the inset ellipsoid to avoid numerical
          // ambiguity at the clipping boundary. The inset itself is inside
          // WGS84, so the globe depth test covers this tiny safety margin.
          const stopDistance = Math.max(0, firstEarthHit - 1.0);
          clippedEnd = new Cartesian3(
            rayStart.x + ray.x * stopDistance,
            rayStart.y + ray.y * stopDistance,
            rayStart.z + ray.z * stopDistance,
          );
        }
      }
    }

    generatorStarts.push(rayStart);
    generatorEnds.push(clippedEnd);
    generatorRadials.push(radial);
  }

  // Build axial rings between each generator's Moon-side start and its own
  // first-impact endpoint. A generator that misses the Earth remains intact;
  // one that intersects can never continue beyond the near-side entry point.
  for (let axialIndex = 0; axialIndex <= axialSegments; axialIndex += 1) {
    const t = axialIndex / axialSegments;
    const ring: ConeMeshVertex[] = [];
    for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
      const rayStart = generatorStarts[angularIndex];
      const rayEnd = generatorEnds[angularIndex];
      const radial = generatorRadials[angularIndex];
      const normal = new Cartesian3(
        radial.x - axis.x * slope,
        radial.y - axis.y * slope,
        radial.z - axis.z * slope,
      );
      Cartesian3.normalize(normal, normal);
      ring.push({
        position: new Cartesian3(
          rayStart.x + (rayEnd.x - rayStart.x) * t,
          rayStart.y + (rayEnd.y - rayStart.y) * t,
          rayStart.z + (rayEnd.z - rayStart.z) * t,
        ),
        normal,
      });
    }
    sideRings.push(ring);
  }
"""

OLD_PENUMBRA = """    // The penumbra channel owns only the partial-overlap annulus outside the
    // umbra/antumbra cores, regardless of which individual layers are visible.
    float penumbraMask = smoothCoverage * (1.0 - umbraMask) * (1.0 - antumbraMask);
"""

NEW_PENUMBRA = """    // SOLAR_SHADOW_SOLID_PENUMBRA_FOOTPRINT_V2
    // The ground penumbra is a clearly bounded footprint, not a heat-map of
    // fractional solar coverage. Keep the interior at full selected opacity;
    // use derivatives only to anti-alias the one-pixel outer/core boundaries.
    // If a central layer is enabled, reserve its core for that layer's colour.
    float penumbraMask = outerContactMask;
    if (u_showUmbra > 0.5) penumbraMask *= (1.0 - umbraMask);
    if (u_showAntumbra > 0.5) penumbraMask *= (1.0 - antumbraMask);
"""


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def main() -> int:
    if not TARGET.is_file():
        print(f"PATCH FAILED: Cannot find {TARGET}. Run this script from eclipse-web-starter/frontend.")
        return 2

    original = TARGET.read_text(encoding="utf-8")
    if GEOMETRY_MARKER in original and PENUMBRA_MARKER in original:
        print("Solar shadow first-impact clipping and solid penumbra edges are already installed.")
        return 0
    if GEOMETRY_MARKER in original or PENUMBRA_MARKER in original:
        print("PATCH FAILED: Only one V2 marker is present. No files were changed; inspect src/solar-eclipse-cones.ts before proceeding.")
        return 3

    try:
        updated = replace_once(original, OLD_GEOMETRY, NEW_GEOMETRY, "First-impact cone clipping")
        updated = replace_once(updated, OLD_PENUMBRA, NEW_PENUMBRA, "Solid ground penumbra mask")
    except RuntimeError as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed. This installer targets the current distinct-colour + V4 shadow renderer.")
        return 4

    # Guard the important invariants before writing.
    required = [
        "u_antumbraColor",
        "SOLAR_SHADOW_ANGULAR_COVERAGE_PRECISION_V4",
        "SOLAR_SHADOW_FIRST_IMPACT_CLIPPING_V2",
        "SOLAR_SHADOW_SOLID_PENUMBRA_FOOTPRINT_V2",
        "function rayEllipsoidIntersectionDistance(",
        "function clipConeTriangleToEarth(",
    ]
    missing = [item for item in required if item not in updated]
    if missing:
        print("PATCH FAILED: Post-patch validation failed: " + ", ".join(missing))
        print("No files were changed.")
        return 5

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"{TARGET.name}.before-first-impact-{timestamp}.bak")
    shutil.copy2(TARGET, backup)
    temp = TARGET.with_suffix(TARGET.suffix + ".tmp")
    try:
        temp.write_text(updated, encoding="utf-8", newline="\n")
        os.replace(temp, TARGET)
    except Exception:
        if temp.exists():
            temp.unlink()
        raise

    print("Solar shadow refinement V2 installed successfully.")
    print("Changes:")
    print("  - Each 3D cone generator stops at its FIRST WGS84 ellipsoid impact.")
    print("  - No far-side continuation is retained for rays that enter the Earth.")
    print("  - Existing triangle/ellipsoid clipping remains as a safety net at tangent boundaries.")
    print("  - Ground penumbra uses a solid bounded footprint with anti-aliased edges only.")
    print("  - Umbra, antumbra and penumbra retain independent colours and opacity.")
    print(f"Backup: {backup}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        raise
