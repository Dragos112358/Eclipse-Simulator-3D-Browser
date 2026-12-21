
#!/usr/bin/env python3
# Fix TS18047 in the direct planetary-texture binding patch.
# The viewer may be null during startup/shutdown; guard it before requestRender().

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

OLD = "        if (entity?.ellipsoid) {"
NEW = "        if (currentViewer && !currentViewer.isDestroyed() && entity?.ellipsoid) {"
MARKER = "PLANET_TEXTURE_VIEWER_NULL_GUARD_V1"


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
        "Could not locate eclipse-web-starter. Run from the project root, "
        "repository root, or frontend/ folder."
    )


def patch(source: str) -> str:
    if MARKER in source:
        return source
    count = source.count(OLD)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed: expected exactly one texture-loader null guard, found {count}. "
            "No file was modified."
        )
    return source.replace(OLD, f"        // {MARKER}\n{NEW}", 1)


def self_test() -> None:
    fixture = "\n".join([
        "        const currentViewer = viewerRef.current;",
        "        const entity = currentViewer?.entities.getById('celestial-mercury');",
        "        if (entity?.ellipsoid) {",
        "          entity.ellipsoid.material = material;",
        "          currentViewer.scene.requestRender();",
        "        }",
        "",
    ])
    result = patch(fixture)
    assert MARKER in result
    assert NEW in result
    assert patch(result) == result
    print("Self-test passed: explicit viewer null/destroyed guard and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix Cesium viewer nullability in planet texture loader.")
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test without modifying project files")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    cwd_root = find_root(args.root)
    app_path = cwd_root / "frontend/src/App.tsx"
    original = app_path.read_text(encoding="utf-8")
    updated = patch(original)

    if updated == original:
        print("Already applied: viewer null guard is present.")
        self_test()
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-planet-viewer-null-guard-{timestamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")

    print(f"Updated: {app_path}")
    print(f"Backup: {backup.name}")
    print("Fixed TS18047 by checking currentViewer is non-null and not destroyed.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
