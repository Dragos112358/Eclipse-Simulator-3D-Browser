#!/usr/bin/env python3
"""Fix the two Cesium 1.140 TypeScript errors introduced by V6.1.

- Billboard.image is typed as a string, so convert the already-projected canvas
  to a data URL ONCE at texture load (not in the per-frame updater).
- Billboard.width is optional, so guard its undefined initial value before
  comparing. The per-frame update still does no canvas work.

Run from frontend/:
  python3 fix_planet_billboard_performance_v6_2.py --self-test
  python3 fix_planet_billboard_performance_v6_2.py --dry-run
  python3 fix_planet_billboard_performance_v6_2.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

MARKER = "PLANET_BILLBOARD_CESIUM_140_TYPES_V6_2"
OLD_IMAGE = "state.billboard.image = initialCanvas;"
NEW_IMAGE = "state.billboard.image = canvasToDataUrl(initialCanvas);"
OLD_WIDTH = "if (Math.abs(state.billboard.width - diameterPixels) > 0.5) {"
NEW_WIDTH = "if (typeof state.billboard.width !== 'number' || Math.abs(state.billboard.width - diameterPixels) > 0.5) {"


def find_root(explicit: str | None = None) -> Path:
    required = Path("frontend/src/celestial-disc-renderer.ts")
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / required).is_file():
            return root
        raise FileNotFoundError(f"frontend/src/celestial-disc-renderer.ts not found under {root}")
    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / required).is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from frontend/, the project root, "
        "or repository root."
    )


def patch(source: str) -> str:
    if MARKER in source:
        return source
    if "PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1" not in source:
        raise RuntimeError(
            "Expected V6.1 renderer marker was not found. This patch only fixes V6.1; "
            "no files were changed."
        )
    if source.count(OLD_IMAGE) != 1:
        raise RuntimeError(
            f"Preflight failed: expected one one-time canvas assignment, found {source.count(OLD_IMAGE)}. "
            "No files were changed."
        )
    if source.count(OLD_WIDTH) != 1:
        raise RuntimeError(
            f"Preflight failed: expected one optional billboard-width comparison, found {source.count(OLD_WIDTH)}. "
            "No files were changed."
        )
    updated = source.replace(OLD_IMAGE, NEW_IMAGE, 1)
    updated = updated.replace(OLD_WIDTH, NEW_WIDTH, 1)
    # Put the marker beside the patched renderer so repeat runs are harmless.
    updated += f"\n// {MARKER}\n"

    if NEW_IMAGE not in updated or NEW_WIDTH not in updated:
        raise RuntimeError("Post-check failed: TypeScript fixes are incomplete. No files were changed.")
    method_start = updated.find("  private updatePlanetBillboards(")
    method_end = updated.find("  private async loadMoonTexture", method_start)
    if method_start < 0 or method_end < 0:
        raise RuntimeError("Post-check failed: could not isolate planet updater. No files were changed.")
    method = updated[method_start:method_end]
    forbidden = ("getImageData(", "putImageData(", "toDataURL(", "projectEquirectangularToDisc(")
    found = [token for token in forbidden if token in method]
    if found:
        raise RuntimeError(
            f"Post-check failed: CPU canvas work still exists in the per-frame updater: {found}. "
            "No files were changed."
        )
    return updated


def self_test() -> None:
    fixture = "\n".join([
        "// PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1",
        "state.billboard.image = initialCanvas;",
        "if (Math.abs(state.billboard.width - diameterPixels) > 0.5) {",
        "  state.billboard.width = diameterPixels;",
        "}",
        "  private updatePlanetBillboards(frame: CelestialDiscFrame): void {",
        "    state.billboard.rotation = spinAngle;",
        "  }",
        "  private async loadMoonTexture(): Promise<void> {",
        "    // unchanged Moon path",
        "  }",
    ])
    result = patch(fixture)
    assert NEW_IMAGE in result
    assert NEW_WIDTH in result
    assert MARKER in result
    assert "toDataURL(" not in result[result.index("  private updatePlanetBillboards"):result.index("  private async loadMoonTexture")]
    assert patch(result) == result
    print("Self-test passed: Cesium 1.140 image type, optional width guard, one-time PNG encoding, no per-frame canvas work, idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test without modifying project files")
    parser.add_argument("--dry-run", action="store_true", help="Validate and list changes without writing files")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    path = root / "frontend/src/celestial-disc-renderer.ts"
    original = path.read_text(encoding="utf-8")
    updated = patch(original)
    if updated == original:
        print("Already applied: V6.2 Cesium TypeScript fixes are present.")
        self_test()
        return 0
    if args.dry_run:
        print("DRY RUN OK. The following file would be updated:")
        print("  - frontend/src/celestial-disc-renderer.ts")
        print("No files were changed.")
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"celestial-disc-renderer.ts.bak-planet-performance-v6-2-{timestamp}")
    shutil.copy2(path, backup)
    path.write_text(updated, encoding="utf-8")
    print(f"Project: {root}")
    print("Updated: frontend/src/celestial-disc-renderer.ts")
    print(f"Backup: {backup.name}")
    print("Fixed Cesium Billboard.image string type using a one-time data URL conversion.")
    print("Fixed optional Billboard.width check. No canvas pixel processing/encoding occurs per frame.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
