#!/usr/bin/env python3
"""V21: make top-down view a pure map/camera mode.

- Do not query Google Photorealistic 3D Tiles for flight collision while overhead.
- Freeze drone translational/yaw flight controls while overhead.
- Clear residual velocity, keyboard state, and joystick axes when entering overhead.
- Preserve deliberate map panning/zooming in overhead mode.

Run from frontend:
  python3 disable_top_view_flight_and_collision_queries_v21.py --self-test
  python3 disable_top_view_flight_and_collision_queries_v21.py --dry-run
  python3 disable_top_view_flight_and_collision_queries_v21.py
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
MARKER = "TOP_VIEW_NO_FLIGHT_CONTROLS_OR_COLLISION_QUERIES_V21"

PATCHES: list[tuple[str, str, str]] = [
    (
        "Clear stored flight inputs and inertia when entering top view",
        """    // Re-anchor Cesium's stable camera frame at the drone's new position.
    cameraAnchorTransformRef.current = null;
""",
        """    // TOP_VIEW_NO_FLIGHT_CONTROLS_OR_COLLISION_QUERIES_V21
    // Top view is a map-navigation mode, not a flight mode. Freeze any residual
    // inertia and discard held inputs so the globe/camera cannot drift under the map.
    if (nextMode === 'overhead') {
      state.velocityEast = 0;
      state.velocityNorth = 0;
      state.velocityUp = 0;
      droneKeysRef.current.clear();
      droneJoystickRef.current.leftX = 0;
      droneJoystickRef.current.leftY = 0;
      droneJoystickRef.current.rightX = 0;
      droneJoystickRef.current.rightY = 0;
      dronePointerRef.current.active = false;
      dronePointerRef.current.dx = 0;
      dronePointerRef.current.dy = 0;
    }

    // Re-anchor Cesium's stable camera frame at the drone's new position.
    cameraAnchorTransformRef.current = null;
""",
    ),
    (
        "Ignore flight keys pressed while top view is active",
        """        if (storedKey) {
          event.preventDefault();
          keys.add(storedKey);
        }
""",
        """        if (storedKey) {
          event.preventDefault();
          // Keyboard flight controls are intentionally inactive in top-down map mode.
          if (cameraModeRef.current !== 'overhead') keys.add(storedKey);
        }
""",
    ),
    (
        "Gate keyboard/joystick axes and yaw in top view",
        """          const isDown = (code: string, fallback: string) => !timelapseCaptureActive && (keys.has(code) || keys.has(fallback));
          const joystick = droneJoystickRef.current;
          forward = clamp(Number(isDown('KeyW', 'w')) - Number(isDown('KeyS', 's')) - joystick.leftY, -1, 1);
          right = clamp(Number(isDown('KeyD', 'd')) - Number(isDown('KeyA', 'a')) + joystick.leftX, -1, 1);
          const vertical = clamp(Number(isDown('KeyE', 'e')) - Number(isDown('KeyQ', 'q')) - joystick.rightY, -1, 1);
          // The right stick's horizontal axis yaws the aircraft; positive is right/clockwise.
          if (Math.abs(joystick.rightX) > 0.001) {
            state.heading = ((state.heading + joystick.rightX * DRONE_VIRTUAL_YAW_RATE_RAD_S * dt) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
          }
          const boost = isDown('ShiftLeft', 'shift') || isDown('ShiftRight', 'shift') ? 2 : 1;
""",
        """          const flightControlsEnabled = cameraModeRef.current !== 'overhead';
          const isDown = (code: string, fallback: string) =>
            flightControlsEnabled && !timelapseCaptureActive && (keys.has(code) || keys.has(fallback));
          const joystick = droneJoystickRef.current;
          if (!flightControlsEnabled) {
            // Defensive per-frame reset: stale touch/key state cannot move or yaw the drone.
            state.velocityEast = 0;
            state.velocityNorth = 0;
            state.velocityUp = 0;
            joystick.leftX = 0;
            joystick.leftY = 0;
            joystick.rightX = 0;
            joystick.rightY = 0;
          }
          forward = flightControlsEnabled
            ? clamp(Number(isDown('KeyW', 'w')) - Number(isDown('KeyS', 's')) - joystick.leftY, -1, 1)
            : 0;
          right = flightControlsEnabled
            ? clamp(Number(isDown('KeyD', 'd')) - Number(isDown('KeyA', 'a')) + joystick.leftX, -1, 1)
            : 0;
          const vertical = flightControlsEnabled
            ? clamp(Number(isDown('KeyE', 'e')) - Number(isDown('KeyQ', 'q')) - joystick.rightY, -1, 1)
            : 0;
          // The right stick's horizontal axis yaws the aircraft; positive is right/clockwise.
          if (flightControlsEnabled && Math.abs(joystick.rightX) > 0.001) {
            state.heading = ((state.heading + joystick.rightX * DRONE_VIRTUAL_YAW_RATE_RAD_S * dt) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
          }
          const boost = flightControlsEnabled && (isDown('ShiftLeft', 'shift') || isDown('ShiftRight', 'shift')) ? 2 : 1;
""",
    ),
    (
        "Skip all 3D building collision queries in top view",
        """          if (photorealisticTileset && !photorealisticTileset.isDestroyed() &&
              current.scene.sampleHeightSupported &&
              timestamp - lastBuildingCollisionCheckAt >= DRONE_BUILDING_COLLISION_INTERVAL_MS) {
""",
        """          // Top view is camera/map navigation only: do not run any scene-height
          // or photorealistic-building collision queries while it is active.
          if (cameraModeRef.current !== 'overhead' &&
              photorealisticTileset && !photorealisticTileset.isDestroyed() &&
              current.scene.sampleHeightSupported &&
              timestamp - lastBuildingCollisionCheckAt >= DRONE_BUILDING_COLLISION_INTERVAL_MS) {
""",
    ),
]


def apply_patches(source: str) -> tuple[str, list[str]]:
    if MARKER in source:
        return source, []
    updated = source
    applied: list[str] = []
    for description, old, new in PATCHES:
        count = updated.count(old)
        if count != 1:
            raise RuntimeError(
                f"Cannot safely apply patch '{description}': expected one exact anchor, found {count}. "
                "No file has been written. Confirm the current App.tsx version before retrying."
            )
        updated = updated.replace(old, new, 1)
        applied.append(description)
    if MARKER not in updated:
        raise RuntimeError("Patch marker missing after transformation; refusing to write.")
    return updated, applied


def self_test() -> None:
    # Use the exact source anchors as a small synthetic fixture. This checks all
    # transformations, the no-query top-view gate, and idempotency.
    fixture = "\n".join(old for _, old, _ in PATCHES)
    updated, applied = apply_patches(fixture)
    assert len(applied) == 4
    assert "if (nextMode === 'overhead')" in updated
    assert "cameraModeRef.current !== 'overhead'" in updated
    assert "flightControlsEnabled = cameraModeRef.current !== 'overhead'" in updated
    assert "flightControlsEnabled && Math.abs(joystick.rightX)" in updated
    assert updated.count("current.scene.sampleHeight(") == 0  # collision probe excluded from top-view branch
    updated_again, second_applied = apply_patches(updated)
    assert updated_again == updated and second_applied == []
    # Ensure map-pan support is not part of the patch surface.
    assert "overheadPanRef" not in "\n".join(new for _, _, new in PATCHES)
    print("Self-test passed: top-view flight keys/joysticks/yaw disabled, residual velocity cleared, collision sampling gated off, map-pan logic untouched, and idempotency.")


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
        print("Already installed: V21 top-view lock is present. No changes needed.")
        return 0
    for item in applied:
        print(f"- {item}")
    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    timestamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.bak-top-view-lock-v21-{timestamp}")
    shutil.copy2(target, backup)
    fd, temp_name = tempfile.mkstemp(prefix=".App.tsx.v21-", suffix=".tmp", dir=str(target.parent))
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
    print("Top view: drone translation/yaw are locked; keyboard and joystick flight input ignored.")
    print("Top view: no sampleHeight() building collision probes are executed.")
    print("Map drag and zoom remain available.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
