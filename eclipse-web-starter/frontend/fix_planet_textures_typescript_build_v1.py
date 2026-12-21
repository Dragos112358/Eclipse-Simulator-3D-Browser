
#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

MARKER = "PLANET_TEXTURE_ELLIPSOID_GRAPHICS_TYPES_V1"

OLD_IMPORT = "  Ellipsoid,\n  GeoJsonDataSource,"
NEW_IMPORT = "  Ellipsoid,\n  EllipsoidGraphics,\n  GeoJsonDataSource,"

OLD_BLOCK = '''              entity.ellipsoid = {
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
                show: name !== 'Sun' && name !== 'Moon',
              };
'''
NEW_BLOCK = '''              // PLANET_TEXTURE_ELLIPSOID_GRAPHICS_TYPES_V1
              entity.ellipsoid = new EllipsoidGraphics({
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
                show: name !== 'Sun' && name !== 'Moon',
              });
'''


def find_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "frontend/src/App.tsx").is_file():
            return root
        raise FileNotFoundError(f"frontend/src/App.tsx not found under {root}")

    cwd = Path.cwd().resolve()
    candidates = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "frontend/src/App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run this from the project root, "
        "repository root, or frontend/ folder."
    )


def patch(source: str) -> str:
    if MARKER in source:
        return source

    if "  EllipsoidGraphics," not in source:
        count = source.count(OLD_IMPORT)
        if count != 1:
            raise RuntimeError(
                f"Import preflight failed: expected 1 Cesium import anchor, found {count}. No file changed."
            )
        source = source.replace(OLD_IMPORT, NEW_IMPORT, 1)

    count = source.count(OLD_BLOCK)
    if count != 1:
        raise RuntimeError(
            f"Ellipsoid preflight failed: expected 1 plain-object fallback block, found {count}. No file changed."
        )
    return source.replace(OLD_BLOCK, NEW_BLOCK, 1)


def self_test() -> None:
    fixture = '''import {
  Ellipsoid,
  GeoJsonDataSource,
} from 'cesium';

              entity.ellipsoid = {
                radii: makeLiveCelestialRadiiProperty(celestialRenderRadiiRef.current, name),
                material,
                fill: true,
                outline: false,
                show: name !== 'Sun' && name !== 'Moon',
              };
'''
    updated = patch(fixture)
    assert "  EllipsoidGraphics," in updated
    assert "entity.ellipsoid = new EllipsoidGraphics({" in updated
    assert MARKER in updated
    assert patch(updated) == updated
    print("Self-test passed: Cesium import, typed EllipsoidGraphics constructor, idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fix Cesium Entity.ellipsoid TypeScript type errors."
    )
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test without modifying project files")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    original = app_path.read_text(encoding="utf-8")
    updated = patch(original)

    if updated == original:
        print("Already applied: App.tsx already uses EllipsoidGraphics.")
        self_test()
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-ellipsoid-graphics-fix-{timestamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")
    print(f"Updated: {app_path}")
    print(f"Backup: {backup.name}")
    print("Fixed TS2322: the fallback ellipsoid is now a Cesium EllipsoidGraphics instance.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
