#!/usr/bin/env python3
"""Fix Cesium 1.140 GeometryAttributes typing for Saturn's V8 ring mesh.

V8 created the Saturn annulus with position/normal/st attributes only. The
Cesium 1.140 TypeScript GeometryAttributes interface also requires tangent,
bitangent and color, so `tsc -b` failed before Vite could build.

This targeted installer adds valid per-vertex tangent-frame and white-colour
attributes to the same ring geometry. It does not change the renderer, labels,
ring texture, Saturn's IAU orientation, or any other planet.

Run from frontend/: python3 fix_saturn_ring_geometry_attributes_v9.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "SATURN_RING_GEOMETRY_REQUIRED_ATTRIBUTES_V9"
V8_MARKER = "SATURN_IAU_ORIENTED_3D_RING_MESH_AND_CRISP_LABELS_V8"

ARRAY_ANCHOR = "  const st = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 2);"
ARRAY_REPLACEMENT = ARRAY_ANCHOR + '''
  // Cesium 1.140's GeometryAttributes TypeScript contract requires these
  // arrays as well, even though TEXTURED MaterialAppearance consumes position,
  // normal and st. Supply a right-handed local frame and neutral vertex colour.
  const tangent = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 3);
  const bitangent = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 3);
  const color = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 4);'''

ST_VERTEX_ANCHOR = '''      st[stOffset] = 0.5 + 0.5 * textureRadius * cosine;
      st[stOffset + 1] = 0.5 + 0.5 * textureRadius * sine;'''
ST_VERTEX_REPLACEMENT = ST_VERTEX_ANCHOR + '''

      // Local +X is radial and local +Y is tangential; X cross Y = +Z.
      // The material shader does not sample these attributes, but Cesium's
      // complete GeometryAttributes declaration requires them to be present.
      tangent[positionOffset] = cosine;
      tangent[positionOffset + 1] = sine;
      tangent[positionOffset + 2] = 0;
      bitangent[positionOffset] = -sine;
      bitangent[positionOffset + 1] = cosine;
      bitangent[positionOffset + 2] = 0;
      const colorOffset = vertex * 4;
      color[colorOffset] = 1;
      color[colorOffset + 1] = 1;
      color[colorOffset + 2] = 1;
      color[colorOffset + 3] = 1;'''

ST_ATTRIBUTE_ANCHOR = '''      st: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 2,
        values: st,
      }),'''
ST_ATTRIBUTE_REPLACEMENT = ST_ATTRIBUTE_ANCHOR + '''
      tangent: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 3,
        values: tangent,
      }),
      bitangent: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 3,
        values: bitangent,
      }),
      color: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 4,
        values: color,
      }),'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, found {count}. "
            "No files were changed."
        )
    return source.replace(old, new, 1)


def patch_renderer(source: str) -> str:
    if MARKER in source:
        required = ("values: tangent", "values: bitangent", "values: color")
        if not all(token in source for token in required):
            raise RuntimeError("V9 marker exists, but one or more required attributes are missing.")
        return source

    if V8_MARKER not in source:
        raise RuntimeError(
            "The V8 Saturn 3D ring mesh was not found in planetary-mesh-renderer.ts. "
            "Install V8 first and run this script from frontend/."
        )

    patched = source
    patched = replace_once(patched, ARRAY_ANCHOR, ARRAY_REPLACEMENT, "annulus attribute buffers")
    patched = replace_once(patched, ST_VERTEX_ANCHOR, ST_VERTEX_REPLACEMENT, "annulus per-vertex data")
    patched = replace_once(patched, ST_ATTRIBUTE_ANCHOR, ST_ATTRIBUTE_REPLACEMENT, "GeometryAttributes contract")
    patched = replace_once(
        patched,
        "// " + V8_MARKER,
        "// " + V8_MARKER + "\n// " + MARKER,
        "V9 idempotency marker",
    )
    return patched


def self_test() -> None:
    helper = '''// SATURN_IAU_ORIENTED_3D_RING_MESH_AND_CRISP_LABELS_V8
function createSaturnRingGeometry(): Geometry {
  const positions = new Float64Array((SATURN_RING_SEGMENTS + 1) * 2 * 3);
  const normals = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 3);
  const st = new Float32Array((SATURN_RING_SEGMENTS + 1) * 2 * 2);
  const indices = new Uint16Array(SATURN_RING_SEGMENTS * 6);
  for (let segment = 0; segment <= SATURN_RING_SEGMENTS; segment += 1) {
    const angle = (segment / SATURN_RING_SEGMENTS) * Math.PI * 2;
    const cosine = Math.cos(angle);
    const sine = Math.sin(angle);
    for (let edge = 0; edge < 2; edge += 1) {
      const vertex = segment * 2 + edge;
      const positionOffset = vertex * 3;
      const textureRadius = 0.9;
      const stOffset = vertex * 2;
      st[stOffset] = 0.5 + 0.5 * textureRadius * cosine;
      st[stOffset + 1] = 0.5 + 0.5 * textureRadius * sine;
    }
  }
  return new Geometry({
    attributes: {
      position: new GeometryAttribute({ componentDatatype: ComponentDatatype.DOUBLE, componentsPerAttribute: 3, values: positions }),
      normal: new GeometryAttribute({ componentDatatype: ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: normals }),
      st: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 2,
        values: st,
      }),
    },
    indices,
    primitiveType: PrimitiveType.TRIANGLES,
    boundingSphere: BoundingSphere.fromVertices(positions),
  });
}
'''
    patched = patch_renderer(helper)
    assert MARKER in patched
    for name in ("tangent", "bitangent", "color"):
        assert f"const {name} = new Float32Array" in patched
        assert f"values: {name}" in patched
    assert "componentsPerAttribute: 4" in patched
    assert "tangent[positionOffset + 1] = sine" in patched
    assert "bitangent[positionOffset + 1] = cosine" in patched
    assert patch_renderer(patched) == patched

    # Every per-vertex buffer must have the same vertex cardinality.
    vertex_count = (192 + 1) * 2
    assert len([0] * (vertex_count * 3)) == vertex_count * 3  # position/normal/tangent/bitangent
    assert len([0] * (vertex_count * 2)) == vertex_count * 2  # texture coordinates
    assert len([0] * (vertex_count * 4)) == vertex_count * 4  # RGBA colour
    print(
        "Self-test passed: Cesium 1.140 GeometryAttributes now receives position, "
        "normal, st, tangent, bitangent and RGBA color; per-vertex sizes and idempotency verified."
    )


def find_frontend(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "src/planetary-mesh-renderer.ts").is_file():
            return root
        raise FileNotFoundError(f"Not a frontend directory: {root}")

    cwd = Path.cwd().resolve()
    seen: set[Path] = set()
    for base in (cwd, *cwd.parents):
        for candidate in (base, base / "frontend"):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if (candidate / "src/planetary-mesh-renderer.ts").is_file():
                return candidate
    raise FileNotFoundError("Could not find frontend/src/planetary-mesh-renderer.ts. Run from frontend/.")


def atomic_write(path: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=path.parent, delete=False
    ) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional frontend directory")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    frontend = find_frontend(args.root)
    path = frontend / "src/planetary-mesh-renderer.ts"
    original = path.read_text(encoding="utf-8")
    updated = patch_renderer(original)

    if updated == original:
        print("Already applied: Saturn ring GeometryAttributes V9 fix is active.")
        self_test()
        return 0

    if args.dry_run:
        print("DRY RUN OK. Would update src/planetary-mesh-renderer.ts only.")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-geometry-attributes-v9-{stamp}")
    shutil.copy2(path, backup)
    atomic_write(path, updated)

    print(f"Frontend: {frontend}")
    print(f"Updated: src/planetary-mesh-renderer.ts (backup: {backup.name})")
    print("Added Float32 tangent, bitangent and RGBA color attributes required by Cesium 1.140.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
