#!/usr/bin/env python3
"""Fix TypeScript closure narrowing for V15 Google Photorealistic 3D Tiles.

Run from frontend:
  python3 fix_google_photorealistic_imagery_layer_types_v16.py --self-test
  python3 fix_google_photorealistic_imagery_layer_types_v16.py --dry-run
  python3 fix_google_photorealistic_imagery_layer_types_v16.py
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

MARKER = "GOOGLE_PHOTOREALISTIC_IMAGERY_LAYER_STATE_V16"
OLD_DECLARATION = (
    "    let fallbackLayer: ImageryLayer | null = null;\n"
    "    let ionLayer: ImageryLayer | null = null;\n"
)
NEW_DECLARATION = (
    "    // " + MARKER + " — mutable holder keeps async callback updates visible to TS control-flow analysis.\n"
    "    const imageryLayerState: { fallback: ImageryLayer | null; ion: ImageryLayer | null } = {\n"
    "      fallback: null,\n"
    "      ion: null,\n"
    "    };\n"
    "    const setImageryLayerVisibility = (which: 'fallback' | 'ion', visible: boolean) => {\n"
    "      const layer: ImageryLayer | null = imageryLayerState[which];\n"
    "      if (layer) layer.show = visible;\n"
    "    };\n"
)


def patch_source(source: str) -> tuple[str, list[str]]:
    if MARKER in source:
        return source, ["App.tsx already contains the V16 imagery-layer state fix."]

    if "GOOGLE_PHOTOREALISTIC_3D_TILES_V15" not in source:
        raise ValueError("V15 Google Photorealistic 3D Tiles must be installed before V16.")
    if source.count(OLD_DECLARATION) != 1:
        raise ValueError("Could not find the unique V15 fallbackLayer/ionLayer declarations.")

    source = source.replace(OLD_DECLARATION, NEW_DECLARATION, 1)
    fallback_count = len(re.findall(r"\bfallbackLayer\b", source))
    ion_count = len(re.findall(r"\bionLayer\b", source))
    if fallback_count < 3 or ion_count < 3:
        raise ValueError(
            f"Unexpected V15 imagery-layer references (fallback={fallback_count}, ion={ion_count}); refusing unsafe patch."
        )

    source = re.sub(r"\bfallbackLayer\b", "imageryLayerState.fallback", source)
    source = re.sub(r"\bionLayer\b", "imageryLayerState.ion", source)

    # TypeScript can narrow a closure-captured mutable property to `never` when
    # assignments occur in other async closures. Read it inside this helper so
    # each check observes the live property rather than the stale local flow state.
    visibility_rewrites = {
        "if (imageryLayerState.ion) imageryLayerState.ion.show = false;": "setImageryLayerVisibility('ion', false);",
        "if (imageryLayerState.fallback) imageryLayerState.fallback.show = false;": "setImageryLayerVisibility('fallback', false);",
        "if (imageryLayerState.ion) imageryLayerState.ion.show = true;": "setImageryLayerVisibility('ion', true);",
        "if (imageryLayerState.fallback) imageryLayerState.fallback.show = true;": "setImageryLayerVisibility('fallback', true);",
    }
    rewrite_counts = {old: source.count(old) for old in visibility_rewrites}
    if any(count != 1 for count in rewrite_counts.values()):
        raise ValueError(f"Expected exactly one of each V15 async visibility toggle; found {rewrite_counts}.")
    for old, new in visibility_rewrites.items():
        source = source.replace(old, new, 1)

    if re.search(r"\bfallbackLayer\b|\bionLayer\b", source):
        raise ValueError("A legacy imagery-layer variable remains after replacement.")
    if source.count("imageryLayerState.fallback") < 2 or source.count("imageryLayerState.ion") < 2:
        raise ValueError("Imagery-layer state replacement did not cover all callbacks.")

    return source, [
        "Replaced closure-captured nullable layer locals with one typed mutable imageryLayerState holder.",
        "Updated the fallback imagery, ion imagery, photorealistic handoff, error recovery, and cleanup references.",
        "Kept Google Photorealistic 3D Tiles loading and visibility behavior unchanged.",
    ]


def self_test() -> None:
    fixture = '''// GOOGLE_PHOTOREALISTIC_3D_TILES_V15
function viewerSetup() {
    let fallbackLayer: ImageryLayer | null = null;
    let ionLayer: ImageryLayer | null = null;
    const showFallbackImagery = (current: Viewer) => {
      if (!current || fallbackLayer) return;
      fallbackLayer = current.imageryLayers.addImageryProvider(provider);
      fallbackLayer.show = true;
    };
    void (async () => {
      const current = activeViewer();
      ionLayer = current.imageryLayers.addImageryProvider(provider);
      ionLayer.show = true;
      if (fallbackLayer) {
        current.imageryLayers.remove(fallbackLayer, true);
        fallbackLayer = null;
      }
      if (ionLayer) ionLayer.show = false;
      if (fallbackLayer) fallbackLayer.show = false;
      if (ionLayer) ionLayer.show = true;
      if (fallbackLayer) fallbackLayer.show = true;
    })();
}
'''
    patched, notes = patch_source(fixture)
    assert MARKER in patched
    assert "const imageryLayerState: { fallback: ImageryLayer | null; ion: ImageryLayer | null }" in patched
    assert "imageryLayerState.fallback = current.imageryLayers.addImageryProvider(provider);" in patched
    assert "imageryLayerState.ion = current.imageryLayers.addImageryProvider(provider);" in patched
    assert "current.imageryLayers.remove(imageryLayerState.fallback, true);" in patched
    assert "imageryLayerState.fallback = null;" in patched
    assert "const setImageryLayerVisibility = (which: 'fallback' | 'ion', visible: boolean)" in patched
    assert "setImageryLayerVisibility('ion', false);" in patched
    assert "setImageryLayerVisibility('fallback', false);" in patched
    assert "setImageryLayerVisibility('ion', true);" in patched
    assert "setImageryLayerVisibility('fallback', true);" in patched
    assert "fallbackLayer" not in patched and "ionLayer" not in patched
    patched_twice, notes_twice = patch_source(patched)
    assert patched_twice == patched and "already contains the V16" in notes_twice[0]
    print("Self-test passed: typed mutable imagery-layer holder, async closure references, V15 loader preservation, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix V15 TypeScript closure narrowing for Google Photorealistic 3D Tiles.")
    parser.add_argument("--self-test", action="store_true", help="Run installer self-test and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing files.")
    parser.add_argument("--frontend", type=Path, default=Path(__file__).resolve().parent, help="Frontend directory (defaults to this script's directory).")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    frontend = args.frontend.expanduser().resolve()
    app_path = frontend / "src" / "App.tsx"
    if not app_path.is_file():
        print(f"ERROR: Could not find {app_path}. Put this script in frontend or pass --frontend.", file=sys.stderr)
        return 2

    original = app_path.read_text(encoding="utf-8")
    try:
        patched, changes = patch_source(original)
    except Exception as exc:
        print(f"ERROR: Preflight failed; no files were changed: {exc}", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend}")
    print(f"Target: {app_path}")
    if patched == original:
        print("V16 is already installed; no changes needed.")
        return 0
    for change in changes:
        print(f"- {change}")
    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-google-photorealistic-layer-state-v16-{stamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(patched, encoding="utf-8")
    print(f"Updated: {app_path}")
    print(f"Backup: {backup}")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
