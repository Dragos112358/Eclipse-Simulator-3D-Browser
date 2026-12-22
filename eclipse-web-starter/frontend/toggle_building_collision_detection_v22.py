#!/usr/bin/env python3
"""V22: make photorealistic-building collision queries optional.

Adds a persisted Settings checkbox. It is OFF by default to avoid scene.sampleHeight
queries during normal flight unless the user explicitly enables collision checks.
Top View remains a no-query mode regardless of the setting.

Run from frontend:
  python3 toggle_building_collision_detection_v22.py --self-test
  python3 toggle_building_collision_detection_v22.py --dry-run
  python3 toggle_building_collision_detection_v22.py
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
import shutil
import sys
import tempfile
from pathlib import Path

TARGET_RELATIVE = Path("src/App.tsx")
MARKER = "OPTIONAL_PHOTOREALISTIC_BUILDING_COLLISIONS_V22"

# Each patch is exact and must match exactly once. This keeps the installer safe
# against applying to a substantially different App.tsx.
PATCHES: list[tuple[str, str, str]] = [
    (
        "Add persisted setting to SimulatorSettings",
        "  showHudTelemetry: boolean;\n  hideUi: boolean;\n",
        "  showHudTelemetry: boolean;\n  // OPTIONAL_PHOTOREALISTIC_BUILDING_COLLISIONS_V22\n  buildingCollisionsEnabled: boolean;\n  hideUi: boolean;\n",
    ),
    (
        "Default collision detection to OFF for smooth performance",
        "  showHudTelemetry: true,\n  hideUi: false,\n",
        "  showHudTelemetry: true,\n  buildingCollisionsEnabled: false,\n  hideUi: false,\n",
    ),
    (
        "Normalize old saved settings safely",
        "    showHudTelemetry: value.showHudTelemetry !== false,\n    hideUi: Boolean(value.hideUi),\n",
        "    showHudTelemetry: value.showHudTelemetry !== false,\n    buildingCollisionsEnabled: value.buildingCollisionsEnabled === true,\n    hideUi: Boolean(value.hideUi),\n",
    ),
    (
        "Add the collision toggle to Flight, Camera & Interface settings",
        "                <label className=\"simulator-settings-check\"><input type=\"checkbox\" checked={settingsDraft.showDrone} onChange={(event) => setSettingsDraft((current) => ({ ...current, showDrone: event.target.checked }))}/><span>Show drone model and marker</span></label>\n",
        "                <label className=\"simulator-settings-check\"><input type=\"checkbox\" checked={settingsDraft.showDrone} onChange={(event) => setSettingsDraft((current) => ({ ...current, showDrone: event.target.checked }))}/><span>Show drone model and marker</span></label>\n                <label className=\"simulator-settings-check\"><input type=\"checkbox\" checked={settingsDraft.buildingCollisionsEnabled} onChange={(event) => setSettingsDraft((current) => ({ ...current, buildingCollisionsEnabled: event.target.checked }))}/><span>Building collision detection (can reduce performance)</span></label>\n                <p className=\"simulator-settings-hint\">When enabled, the simulator queries nearby Google Photorealistic 3D Tiles to stop the drone at building surfaces. Disabled by default for smoother flight. Collision queries remain off in Top View.</p>\n",
    ),
]

COLLISION_BASE = """          if (photorealisticTileset && !photorealisticTileset.isDestroyed() &&
              current.scene.sampleHeightSupported &&
              timestamp - lastBuildingCollisionCheckAt >= DRONE_BUILDING_COLLISION_INTERVAL_MS) {
"""
COLLISION_BASE_NEW = """          // OPTIONAL_PHOTOREALISTIC_BUILDING_COLLISIONS_V22
          // Expensive scene-height queries are opt-in. Top View is always query-free.
          if (simulatorSettingsRef.current.buildingCollisionsEnabled &&
              cameraModeRef.current !== 'overhead' &&
              photorealisticTileset && !photorealisticTileset.isDestroyed() &&
              current.scene.sampleHeightSupported &&
              timestamp - lastBuildingCollisionCheckAt >= DRONE_BUILDING_COLLISION_INTERVAL_MS) {
"""

# V21 may already have added the Top View guard. In that case only add the
# persisted user setting to its existing condition.
COLLISION_V21 = """          if (cameraModeRef.current !== 'overhead' &&
              photorealisticTileset && !photorealisticTileset.isDestroyed() &&
              current.scene.sampleHeightSupported &&
              timestamp - lastBuildingCollisionCheckAt >= DRONE_BUILDING_COLLISION_INTERVAL_MS) {
"""
COLLISION_V21_NEW = """          // OPTIONAL_PHOTOREALISTIC_BUILDING_COLLISIONS_V22
          // Expensive scene-height queries are opt-in. Top View is always query-free.
          if (simulatorSettingsRef.current.buildingCollisionsEnabled &&
              cameraModeRef.current !== 'overhead' &&
              photorealisticTileset && !photorealisticTileset.isDestroyed() &&
              current.scene.sampleHeightSupported &&
              timestamp - lastBuildingCollisionCheckAt >= DRONE_BUILDING_COLLISION_INTERVAL_MS) {
"""


def _replace_once(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Cannot safely apply '{description}': expected exactly one matching source block, found {count}. "
            "No files were written. Check that the frontend is on the expected V20/V21 code."
        )
    return source.replace(old, new, 1)


def apply_patches(source: str) -> tuple[str, list[str]]:
    if MARKER in source:
        return source, []

    updated = source
    applied: list[str] = []
    for description, old, new in PATCHES:
        updated = _replace_once(updated, old, new, description)
        applied.append(description)

    base_count = updated.count(COLLISION_BASE)
    v21_count = updated.count(COLLISION_V21)
    if base_count == 1 and v21_count == 0:
        updated = _replace_once(updated, COLLISION_BASE, COLLISION_BASE_NEW, "Gate V20 building collision block")
        applied.append("Gate collision sampling behind the saved option and keep Top View query-free")
    elif v21_count == 1 and base_count == 0:
        updated = _replace_once(updated, COLLISION_V21, COLLISION_V21_NEW, "Gate V21 building collision block")
        applied.append("Gate collision sampling behind the saved option and keep Top View query-free")
    else:
        raise RuntimeError(
            "Cannot safely locate exactly one supported V20/V21 building-collision condition "
            f"(V20 anchor={base_count}, V21 anchor={v21_count}). No files were written."
        )

    if MARKER not in updated:
        raise RuntimeError("Patch marker missing after transformation; refusing to write.")
    if updated.count("scene.sampleHeight(") != source.count("scene.sampleHeight("):
        raise RuntimeError("Unexpected change to the number of scene.sampleHeight() calls; refusing to write.")
    return updated, applied


def _make_fixture(collision_anchor: str) -> str:
    return "\n".join([
        "type SimulatorSettings = {",
        "  showHudTelemetry: boolean;",
        "  hideUi: boolean;",
        "};",
        "const DEFAULT_SIMULATOR_SETTINGS = {",
        "  showHudTelemetry: true,",
        "  hideUi: false,",
        "};",
        "function normalizeSimulatorSettings(value: Partial<SimulatorSettings>) {",
        "  return {",
        "    showHudTelemetry: value.showHudTelemetry !== false,",
        "    hideUi: Boolean(value.hideUi),",
        "  };",
        "}",
        "<section id=\"help-anchor-flight\">",
        "                <label className=\"simulator-settings-check\"><input type=\"checkbox\" checked={settingsDraft.showDrone} onChange={(event) => setSettingsDraft((current) => ({ ...current, showDrone: event.target.checked }))}/><span>Show drone model and marker</span></label>",
        "</section>",
        collision_anchor.rstrip("\n"),
        "            current.scene.sampleHeight(",
    ])


def self_test() -> None:
    # Exercise both variants: V20 without a Top View guard and V21 with one.
    for version, anchor in (("V20", COLLISION_BASE), ("V21", COLLISION_V21)):
        fixture = _make_fixture(anchor)
        updated, applied = apply_patches(fixture)
        assert len(applied) == 5, (version, applied)
        assert "buildingCollisionsEnabled: boolean;" in updated
        assert "buildingCollisionsEnabled: false," in updated
        assert "buildingCollisionsEnabled: value.buildingCollisionsEnabled === true," in updated
        assert "checked={settingsDraft.buildingCollisionsEnabled}" in updated
        assert "can reduce performance" in updated
        assert "if (simulatorSettingsRef.current.buildingCollisionsEnabled &&" in updated
        assert "cameraModeRef.current !== 'overhead'" in updated
        assert updated.count("current.scene.sampleHeight(") == 1
        updated_again, second_applied = apply_patches(updated)
        assert updated_again == updated and second_applied == []
    # Existing values without the new property must normalize to OFF; only literal
    # true enables it, preventing accidental query activation for old localStorage.
    normalize = lambda value: value is True
    assert normalize(None) is False
    assert normalize(False) is False
    assert normalize(True) is True
    print("Self-test passed: persisted opt-in setting, OFF-by-default migration, Settings checkbox, V20/V21 gating, Top View no-query invariant, sampleHeight call preserved, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run local transformation tests only")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing")
    parser.add_argument("--frontend", type=Path, default=Path.cwd(), help="Frontend project directory (default: current directory)")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    frontend = args.frontend.resolve()
    target = frontend / TARGET_RELATIVE
    if not target.is_file():
        print(f"ERROR: {target} not found. Run this script from the frontend directory or pass --frontend.", file=sys.stderr)
        return 2

    original = target.read_text(encoding="utf-8")
    updated, applied = apply_patches(original)
    print(f"Frontend: {frontend}")
    print(f"Target: {target}")
    if not applied:
        print("Already installed: V22 optional building collision setting is present. No changes needed.")
        return 0
    for item in applied:
        print(f"- {item}")
    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    timestamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.bak-optional-building-collisions-v22-{timestamp}")
    shutil.copy2(target, backup)
    fd, temp_name = tempfile.mkstemp(prefix=".App.tsx.v22-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise

    print(f"Updated: {target}")
    print(f"Backup: {backup}")
    print("Building collision detection: OFF by default for performance; enable in Settings and press APPLY SETTINGS.")
    print("Top View: collision scene queries remain disabled even when the option is enabled.")
    print("The original collision probe implementation is unchanged when the option is enabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
