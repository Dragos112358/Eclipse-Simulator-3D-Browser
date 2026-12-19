#!/usr/bin/env python3
"""Refine solar shadow 3D cone meshes: robust ellipsoid clipping and denser tessellation.

Run from eclipse-web-starter/frontend:
    python3 refine_solar_shadow_cone_mesh.py

Only src/solar-eclipse-cones.ts is modified. A timestamped backup is created.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "solar-eclipse-cones.ts"
MARKER = "SOLAR_SHADOW_ROBUST_MESH_CLIPPING_V1"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


NEW_GEOMETRY_FUNCTION = r'''type ConeMeshVertex = {
  position: Cartesian3;
  normal: Cartesian3;
};

/** Normalized WGS84 ellipsoid equation; points on the surface evaluate to 1. */
function ellipsoidRadiusSquared(position: Cartesian3, insetM = 0): number {
  const a = WGS84_A_M - insetM;
  const b = WGS84_B_M - insetM;
  const x = position.x / a;
  const y = position.y / a;
  const z = position.z / b;
  return x * x + y * y + z * z;
}

function interpolateConeVertex(a: ConeMeshVertex, b: ConeMeshVertex, t: number): ConeMeshVertex {
  const position = new Cartesian3(
    a.position.x + (b.position.x - a.position.x) * t,
    a.position.y + (b.position.y - a.position.y) * t,
    a.position.z + (b.position.z - a.position.z) * t,
  );
  const normal = new Cartesian3(
    a.normal.x + (b.normal.x - a.normal.x) * t,
    a.normal.y + (b.normal.y - a.normal.y) * t,
    a.normal.z + (b.normal.z - a.normal.z) * t,
  );
  if (Cartesian3.magnitudeSquared(normal) > 1e-18) Cartesian3.normalize(normal, normal);
  else Cartesian3.clone(Cartesian3.UNIT_X, normal);
  return { position, normal };
}

/**
 * Find the ellipsoid crossing on an edge whose endpoints lie on opposite sides.
 * Bisection is stable at grazing angles where the quadratic discriminant is tiny.
 */
function coneEllipsoidEdgeIntersection(
  a: ConeMeshVertex,
  b: ConeMeshVertex,
  insetM: number,
): ConeMeshVertex {
  const aOutside = ellipsoidRadiusSquared(a.position, insetM) >= 1;
  let lo = 0;
  let hi = 1;
  for (let iteration = 0; iteration < 36; iteration += 1) {
    const mid = (lo + hi) * 0.5;
    const candidate = interpolateConeVertex(a, b, mid);
    const midOutside = ellipsoidRadiusSquared(candidate.position, insetM) >= 1;
    if (midOutside === aOutside) lo = mid;
    else hi = mid;
  }
  return interpolateConeVertex(a, b, (lo + hi) * 0.5);
}

/**
 * Minimum normalized ellipsoid radius squared over a triangle. This detects a
 * triangle that spans the Earth even when all three of its vertices lie outside.
 * Coordinates are scaled by the WGS84 axes, then the closest point to the origin
 * on the triangle is found using the standard Voronoi-region test.
 */
function triangleMinimumEllipsoidRadiusSquared(
  a: Cartesian3,
  b: Cartesian3,
  c: Cartesian3,
  insetM: number,
): number {
  const axisA = WGS84_A_M - insetM;
  const axisB = WGS84_B_M - insetM;
  const pa = new Cartesian3(a.x / axisA, a.y / axisA, a.z / axisB);
  const pb = new Cartesian3(b.x / axisA, b.y / axisA, b.z / axisB);
  const pc = new Cartesian3(c.x / axisA, c.y / axisA, c.z / axisB);
  const ab = Cartesian3.subtract(pb, pa, new Cartesian3());
  const ac = Cartesian3.subtract(pc, pa, new Cartesian3());
  const ap = new Cartesian3(-pa.x, -pa.y, -pa.z);
  const d1 = Cartesian3.dot(ab, ap);
  const d2 = Cartesian3.dot(ac, ap);

  const squared = (point: Cartesian3) => Cartesian3.magnitudeSquared(point);
  if (d1 <= 0 && d2 <= 0) return squared(pa);

  const bp = new Cartesian3(-pb.x, -pb.y, -pb.z);
  const d3 = Cartesian3.dot(ab, bp);
  const d4 = Cartesian3.dot(ac, bp);
  if (d3 >= 0 && d4 <= d3) return squared(pb);

  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) {
    const v = d1 / Math.max(1e-30, d1 - d3);
    const closest = new Cartesian3(pa.x + ab.x * v, pa.y + ab.y * v, pa.z + ab.z * v);
    return squared(closest);
  }

  const cp = new Cartesian3(-pc.x, -pc.y, -pc.z);
  const d5 = Cartesian3.dot(ab, cp);
  const d6 = Cartesian3.dot(ac, cp);
  if (d6 >= 0 && d5 <= d6) return squared(pc);

  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) {
    const w = d2 / Math.max(1e-30, d2 - d6);
    const closest = new Cartesian3(pa.x + ac.x * w, pa.y + ac.y * w, pa.z + ac.z * w);
    return squared(closest);
  }

  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0) {
    const edge = Cartesian3.subtract(pc, pb, new Cartesian3());
    const numerator = d4 - d3;
    const denominator = Math.max(1e-30, numerator + (d5 - d6));
    const w = numerator / denominator;
    const closest = new Cartesian3(pb.x + edge.x * w, pb.y + edge.y * w, pb.z + edge.z * w);
    return squared(closest);
  }

  const denominator = va + vb + vc;
  if (Math.abs(denominator) < 1e-24) return Math.min(squared(pa), squared(pb), squared(pc));
  const inverse = 1 / denominator;
  const v = vb * inverse;
  const w = vc * inverse;
  const closest = new Cartesian3(
    pa.x + ab.x * v + ac.x * w,
    pa.y + ab.y * v + ac.y * w,
    pa.z + ab.z * v + ac.z * w,
  );
  return squared(closest);
}

/** Clip a triangle to the exterior of the WGS84 ellipsoid (Sutherland-Hodgman). */
function clipConeTriangleToEarth(
  triangle: readonly ConeMeshVertex[],
  insetM: number,
): ConeMeshVertex[] {
  const output: ConeMeshVertex[] = [];
  let previous = triangle[triangle.length - 1];
  let previousOutside = ellipsoidRadiusSquared(previous.position, insetM) >= 1;

  for (const current of triangle) {
    const currentOutside = ellipsoidRadiusSquared(current.position, insetM) >= 1;
    if (currentOutside) {
      if (!previousOutside) output.push(coneEllipsoidEdgeIntersection(previous, current, insetM));
      output.push(current);
    } else if (previousOutside) {
      output.push(coneEllipsoidEdgeIntersection(previous, current, insetM));
    }
    previous = current;
    previousOutside = currentOutside;
  }
  return output;
}

function addConeGeometry(definition: ConeDefinition): ConeMeshData | null {
  const axisVector = Cartesian3.subtract(definition.end, definition.start, new Cartesian3());
  const length = Cartesian3.magnitude(axisVector);
  if (!Number.isFinite(length) || length < 1 || definition.segments < 8) return null;
  const axis = Cartesian3.divideByScalar(axisVector, length, axisVector);

  let up = Cartesian3.UNIT_Z;
  if (Math.abs(Cartesian3.dot(axis, up)) > 0.999) up = Cartesian3.UNIT_X;
  const right = Cartesian3.normalize(Cartesian3.cross(axis, up, new Cartesian3()), new Cartesian3());
  up = Cartesian3.normalize(Cartesian3.cross(right, axis, new Cartesian3()), new Cartesian3());

  // 128 angular samples remove visible polygon facets. Axial subdivisions let
  // the mesh/ellipsoid intersection follow the curved WGS84 limb rather than
  // connecting one hit ray to a neighbouring ray that misses the Earth.
  const angularSegments = Math.max(128, definition.segments);
  const axialSegments = 20;
  const positions: number[] = [];
  const normals: number[] = [];
  const indices: number[] = [];
  const slope = (definition.endRadiusM - definition.startRadiusM) / length;
  const sideRings: ConeMeshVertex[][] = [];

  for (let axialIndex = 0; axialIndex <= axialSegments; axialIndex += 1) {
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

  const appendTriangle = (a: ConeMeshVertex, b: ConeMeshVertex, c: ConeMeshVertex) => {
    const ab = Cartesian3.subtract(b.position, a.position, new Cartesian3());
    const ac = Cartesian3.subtract(c.position, a.position, new Cartesian3());
    const areaVector = Cartesian3.cross(ab, ac, new Cartesian3());
    if (Cartesian3.magnitudeSquared(areaVector) < 1e-8) return;

    const baseIndex = positions.length / 3;
    for (const vertex of [a, b, c]) {
      positions.push(vertex.position.x, vertex.position.y, vertex.position.z);
      normals.push(vertex.normal.x, vertex.normal.y, vertex.normal.z);
    }
    indices.push(baseIndex, baseIndex + 1, baseIndex + 2);
  };

  const appendClippedTriangle = (
    a: ConeMeshVertex,
    b: ConeMeshVertex,
    c: ConeMeshVertex,
    subdivisionDepth = 0,
  ): void => {
    if (!definition.clipToEarth) {
      appendTriangle(a, b, c);
      return;
    }

    const inset = UNREAL_EARTH_CLIP_INSET_M;
    const aOutside = ellipsoidRadiusSquared(a.position, inset) >= 1;
    const bOutside = ellipsoidRadiusSquared(b.position, inset) >= 1;
    const cOutside = ellipsoidRadiusSquared(c.position, inset) >= 1;

    // A small triangle can cross the convex ellipsoid even when all three
    // corners are outside it. Subdivide only those grazing triangles until
    // the crossing is represented by actual inside/outside edges.
    if (aOutside && bOutside && cOutside && subdivisionDepth < 8 &&
        triangleMinimumEllipsoidRadiusSquared(a.position, b.position, c.position, inset) < 1.0) {
      const ab = interpolateConeVertex(a, b, 0.5);
      const bc = interpolateConeVertex(b, c, 0.5);
      const ca = interpolateConeVertex(c, a, 0.5);
      appendClippedTriangle(a, ab, ca, subdivisionDepth + 1);
      appendClippedTriangle(ab, b, bc, subdivisionDepth + 1);
      appendClippedTriangle(ca, bc, c, subdivisionDepth + 1);
      appendClippedTriangle(ab, bc, ca, subdivisionDepth + 1);
      return;
    }

    const polygon = clipConeTriangleToEarth([a, b, c], inset);
    if (polygon.length < 3) return;
    for (let index = 1; index < polygon.length - 1; index += 1) {
      appendTriangle(polygon[0], polygon[index], polygon[index + 1]);
    }
  };

  // Tessellate and clip every surface triangle individually. No un-clipped
  // far vertex can be connected across the globe to a clipped near vertex.
  for (let axialIndex = 0; axialIndex < axialSegments; axialIndex += 1) {
    const nearRing = sideRings[axialIndex];
    const farRing = sideRings[axialIndex + 1];
    for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
      const next = (angularIndex + 1) % angularSegments;
      const a = nearRing[angularIndex];
      const b = nearRing[next];
      const c = farRing[angularIndex];
      const d = farRing[next];
      appendClippedTriangle(a, b, c);
      appendClippedTriangle(b, d, c);
    }
  }

  // Close the Moon-facing/apex end so the translucent cone reads as a volume,
  // not as a loose ribbon. It is clipped with the same ellipsoid routine.
  const capNormal = new Cartesian3(-axis.x, -axis.y, -axis.z);
  const capCenter: ConeMeshVertex = {
    position: Cartesian3.clone(definition.start, new Cartesian3()),
    normal: capNormal,
  };
  const startRing = sideRings[0];
  for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
    const next = (angularIndex + 1) % angularSegments;
    const a: ConeMeshVertex = { position: startRing[angularIndex].position, normal: capNormal };
    const b: ConeMeshVertex = { position: startRing[next].position, normal: capNormal };
    appendClippedTriangle(capCenter, a, b);
  }

  // Uint16 is sufficient for the fixed 128x20 tessellation after triangle
  // clipping; retain Cesium's broad compatibility with older WebGL contexts.
  if (positions.length === 0 || positions.length / 3 > 65_535) return null;
  return {
    positions: new Float64Array(positions),
    normals: new Float32Array(normals),
    indices: new Uint16Array(indices),
  };
}

'''


def main() -> int:
    if not TARGET.exists():
        print(f"PATCH FAILED: Cannot find {TARGET}", file=sys.stderr)
        return 2
    source = TARGET.read_text(encoding="utf-8")
    if MARKER in source:
        print("Solar shadow cone mesh refinement is already installed. No files changed.")
        return 0

    start_anchor = "function addConeGeometry(definition: ConeDefinition): ConeMeshData | null {"
    end_anchor = "/** Return the first positive ray distance to the WGS84 ellipsoid. */"
    start = source.find(start_anchor)
    if start < 0:
        print("PATCH FAILED: addConeGeometry() anchor not found. No files changed.", file=sys.stderr)
        return 2
    end = source.find(end_anchor, start)
    if end < 0 or source.find(start_anchor, start + len(start_anchor)) >= 0:
        print("PATCH FAILED: cone geometry block boundaries are ambiguous. No files changed.", file=sys.stderr)
        return 2

    updated = source[:start] + NEW_GEOMETRY_FUNCTION + source[end:]

    old_constants = "const CONE_REBUILD_EPSILON_M = 1.5;\nconst CONE_REBUILD_INTERVAL_MS = 40.0;"
    new_constants = (
        f"// {MARKER}\n"
        "// Rebuild at every rendered frame on typical 30-60 FPS settings; this keeps\n"
        "// high-rate simulated motion from jumping between widely spaced cone meshes.\n"
        "const CONE_REBUILD_EPSILON_M = 0.25;\n"
        "const CONE_REBUILD_INTERVAL_MS = 16.0;"
    )
    updated = replace_once(updated, old_constants, new_constants, "Cone rebuild cadence")

    # Use the same high angular resolution for umbra, antumbra and penumbra.
    old_segments = "segments: 64,"
    if updated.count(old_segments) != 4:
        # There are four definitions only in some repo variants; the current code
        # has three (umbra, antumbra, penumbra). Accept the explicit current count.
        if updated.count(old_segments) != 3:
            raise RuntimeError(f"Cone tessellation: expected 3 or 4 segment settings, found {updated.count(old_segments)}.")
    updated = updated.replace(old_segments, "segments: 128,")

    # Ensure output remains syntactically balanced before touching the file.
    if updated.count("function addConeGeometry(") != 1 or MARKER not in updated:
        raise RuntimeError("Post-patch structural validation failed. No files changed.")
    if "clipConeTriangleToEarth" not in updated or "axialSegments = 20" not in updated:
        raise RuntimeError("Clipped mesh helpers are incomplete. No files changed.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"{TARGET.name}.{stamp}.bak")
    backup.write_text(source, encoding="utf-8")
    TARGET.write_text(updated, encoding="utf-8")

    print("Solar shadow cone mesh refinement installed successfully.")
    print("Changes:")
    print("  - 128 angular segments and 20 axial subdivisions for smooth cone surfaces")
    print("  - clips each triangle against the WGS84 ellipsoid; no hit/miss ray bridging")
    print("  - stable bisection intersections at grazing ellipsoid contacts")
    print("  - closes the Moon-facing/apex end so the cone reads as a volume")
    print("  - updates 3D cones at rendered-frame cadence to reduce visible jumps")
    print("  - preserves all three colours, opacities, ground shader V4 and Settings")
    print(f"Backup: {backup.name}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"PATCH FAILED: {exc}\nNo additional files were changed.", file=sys.stderr)
        raise SystemExit(2)
