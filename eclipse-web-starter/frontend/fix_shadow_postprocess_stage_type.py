#!/usr/bin/env python3
"""Fix the Cesium 1.140 PostProcessStageCollection.add() return type.

Run from eclipse-web-starter/frontend:
    python3 fix_shadow_postprocess_stage_type.py

The collection's add() method can return either a PostProcessStage or a
PostProcessStageComposite. Derive the exact return type from the Viewer API so
this stays aligned with the installed Cesium typings without a cast.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "solar-eclipse-cones.ts"
OLD = "  private groundProjectionStage: PostProcessStage | null = null;"
NEW = "  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;"
MARKER = "SHADOW_POSTPROCESS_STAGE_RETURN_TYPE_FIX_V1"


def main() -> int:
    if not TARGET.is_file():
        print(f"PATCH FAILED: Could not find {TARGET}")
        return 2

    source = TARGET.read_text(encoding="utf-8")
    if MARKER in source or NEW in source:
        print("Shadow post-process stage type fix is already installed. No files changed.")
        return 0

    count = source.count(OLD)
    if count != 1:
        print(f"PATCH FAILED: Expected exactly one target field declaration, found {count}.")
        print("No files were changed. Check that the V3 interpolation installer has been applied.")
        return 3

    if "PostProcessStage," not in source or "type Viewer" not in source:
        print("PATCH FAILED: The expected Cesium imports were not found.")
        print("No files were changed.")
        return 4

    updated = source.replace(OLD, NEW, 1)
    # Place a comment beside the changed field for easy diagnosis and safe
    # repeat-run detection without changing runtime behaviour.
    updated = updated.replace(
        NEW,
        f"  // {MARKER}: infer PostProcessStage | PostProcessStageComposite from Cesium's add() API.\n{NEW}",
        1,
    )

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"solar-eclipse-cones.ts.{stamp}.bak")
    shutil.copy2(TARGET, backup)
    try:
        TARGET.write_text(updated, encoding="utf-8")
    except Exception as exc:
        shutil.copy2(backup, TARGET)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("The original file was restored from its backup.")
        return 5

    print("Shadow post-process stage type fix installed successfully.")
    print("Changed:")
    print("  - Field now derives the return type of viewer.scene.postProcessStages.add()")
    print("  - Supports both PostProcessStage and PostProcessStageComposite")
    print("  - No runtime/shader/geometry behaviour changed")
    print(f"Backup: {backup.name}")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
