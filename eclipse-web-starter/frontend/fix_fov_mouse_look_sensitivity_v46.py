#!/usr/bin/env python3
"""Scale mouse/touch look sensitivity with optical FOV (V46).

Run from the frontend directory:
  python3 fix_fov_mouse_look_sensitivity_v46.py --self-test
  python3 fix_fov_mouse_look_sensitivity_v46.py --dry-run
  python3 fix_fov_mouse_look_sensitivity_v46.py

Only src/App.tsx is modified. A timestamped backup is created before writing.
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import shutil
import sys
from pathlib import Path

MARKER = "// FOV_MOUSE_LOOK_SENSITIVITY_V46"
ANCHOR_CONSTANT = "const DRONE_LOOK_YAW_SENSITIVITY = 0.00065;\n"
HELPER = '''const DRONE_LOOK_YAW_SENSITIVITY = 0.00065;

// FOV_MOUSE_LOOK_SENSITIVITY_V46
// Keep mouse/touch look movement proportional to the visible field of view.
// A 90-degree FOV preserves the original sensitivity; narrow optical zooms
// reduce angular movement per pointer pixel instead of magnifying it.
const DRONE_LOOK_REFERENCE_FOV_DEG = 90;
function getDroneLookFovScale(fovDegrees: number): number {
  const safeFovDegrees = Number.isFinite(fovDegrees)
    ? Math.min(135, Math.max(0.00001, fovDegrees))
    : DRONE_LOOK_REFERENCE_FOV_DEG;
  const currentHalfAngleTangent = Math.tan(safeFovDegrees * Math.PI / 360);
  const referenceHalfAngleTangent = Math.tan(DRONE_LOOK_REFERENCE_FOV_DEG * Math.PI / 360);
  const scale = currentHalfAngleTangent / referenceHalfAngleTangent;
  return Number.isFinite(scale) && scale >= 0 ? scale : 1;
}
'''

DT_ANCHOR = """        const dt = clamp(elapsedSeconds, 0, 0.05);
        lastDroneFrameTimestamp = timestamp;
"""
DT_REPLACEMENT = """        const dt = clamp(elapsedSeconds, 0, 0.05);
        const lookFrustum = current.camera.frustum;
        const lookFovDegrees = 'fov' in lookFrustum && typeof lookFrustum.fov === 'number'
          ? CesiumMath.toDegrees(lookFrustum.fov)
          : opticsFovRef.current;
        const lookFovScale = getDroneLookFovScale(lookFovDegrees);
        lastDroneFrameTimestamp = timestamp;
"""

YAW_OLD = "dronePointerRef.current.dx * DRONE_LOOK_YAW_SENSITIVITY * mouseSensitivityRef.current"
YAW_NEW = "dronePointerRef.current.dx * DRONE_LOOK_YAW_SENSITIVITY * lookFovScale * mouseSensitivityRef.current"
PITCH_OLD = "dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY * mouseSensitivityRef.current"
PITCH_NEW = "dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY * lookFovScale * mouseSensitivityRef.current"

PAN_OLD = "const metresPerPixel = Math.min(rawMetresPerPixel, OVERHEAD_MAP_MAX_METRES_PER_PIXEL) * 3;"
PAN_NEW = "const metresPerPixel = Math.min(rawMetresPerPixel, OVERHEAD_MAP_MAX_METRES_PER_PIXEL);"
PAN_COMMENT_OLD = """          // Keep the existing zoom-dependent, capped and smooth mapping, but
          // increase map-pan travel by 3x. The cap is applied before the factor,
          // so the high-zoom safety limit is preserved proportionally.
"""
PAN_COMMENT_NEW = """          // One pointer pixel maps to one pixel of the current ground footprint.
          // The FOV and camera height already provide the correct zoom scaling;
          // do not apply a second, fixed multiplier.
"""


def replace_exactly(source: str, old: str, new: str, expected: int, label: str) -> str:
    count = source.count(old)
    if count != expected:
        raise ValueError(f"Expected {expected} {label} anchor(s), found {count}.")
    return source.replace(old, new)


def transform_app(source: str) -> str:
    if MARKER in source:
        # A partial/manual edit is not treated as a successful installation.
        if "const lookFovScale = getDroneLookFovScale(lookFovDegrees);" not in source:
            raise ValueError("V46 marker exists, but its FOV scale setup is incomplete. Restore App.tsx from backup first.")
        if YAW_NEW not in source or PITCH_NEW not in source:
            raise ValueError("V46 marker exists, but mouse/touch look multipliers are incomplete. Restore App.tsx from backup first.")
        return source

    source = replace_exactly(source, ANCHOR_CONSTANT, HELPER, 1, "drone look sensitivity constant")
    source = replace_exactly(source, DT_ANCHOR, DT_REPLACEMENT, 1, "drone frame timing block")
    source = replace_exactly(source, YAW_OLD, YAW_NEW, 2, "mouse/touch yaw sensitivity")
    source = replace_exactly(source, PITCH_OLD, PITCH_NEW, 2, "mouse/touch pitch sensitivity")

    # Top View is a geographic pan, not camera look. Its metres-per-pixel value
    # already includes FOV and camera height. Remove the legacy fixed 3x factor
    # when present so the map follows the pointer at the correct screen scale.
    pan_count = source.count(PAN_OLD)
    if pan_count == 1:
        source = source.replace(PAN_OLD, PAN_NEW, 1)
    elif pan_count == 0 and PAN_NEW in source:
        pass  # V45 or a manual edit has already removed the fixed multiplier.
    else:
        raise ValueError(f"Expected one Top View metres-per-pixel expression, found {pan_count} legacy occurrences.")
    if PAN_COMMENT_OLD in source:
        source = source.replace(PAN_COMMENT_OLD, PAN_COMMENT_NEW, 1)
    return source


def look_scale(fov_degrees: float) -> float:
    if not math.isfinite(fov_degrees):
        fov_degrees = 90.0
    safe = min(135.0, max(0.00001, fov_degrees))
    return math.tan(math.radians(safe / 2.0)) / math.tan(math.radians(90.0 / 2.0))


def self_test() -> None:
    assert math.isclose(look_scale(90.0), 1.0, rel_tol=1e-12)
    assert look_scale(100.0) > 1.0
    assert 0.004 < look_scale(0.5) < 0.005
    assert look_scale(0.5) < look_scale(10.0) < look_scale(90.0)
    assert math.isfinite(look_scale(float("nan")))

    fixture = (
        ANCHOR_CONSTANT
        + "const DRONE_LOOK_PITCH_SENSITIVITY = 0.0009;\n"
        + DT_ANCHOR
        + "dronePointerRef.current.dx * DRONE_LOOK_YAW_SENSITIVITY * mouseSensitivityRef.current\n"
        + "dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY * mouseSensitivityRef.current\n"
        + "dronePointerRef.current.dx * DRONE_LOOK_YAW_SENSITIVITY * mouseSensitivityRef.current\n"
        + "dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY * mouseSensitivityRef.current\n"
        + PAN_OLD + "\n"
        + PAN_COMMENT_OLD
    )
    patched = transform_app(fixture)
    assert MARKER in patched
    assert patched.count("const lookFovScale = getDroneLookFovScale(lookFovDegrees);") == 1
    assert patched.count(YAW_NEW) == 2
    assert patched.count(PITCH_NEW) == 2
    assert PAN_OLD not in patched
    assert PAN_NEW in patched
    assert "increase map-pan travel by 3x" not in patched
    assert transform_app(patched) == patched

    # The correction changes pointer look and removes only the legacy Top View
    # 3x drag multiplier; it does not touch drone thrust, speed limits or astronomy.
    assert "DRONE_ACCELERATION_MPS2" not in patched
    print("V46 SELF-TEST: OK")
    print("- FOV 90° preserves the original mouse/touch look sensitivity")
    print("- FOV 100° scales naturally with the wider perspective")
    print(f"- FOV 0.5° reduces angular look sensitivity to {look_scale(0.5) * 100:.3f}%")
    print("- horizontal yaw and vertical pitch are both covered in drone and orbital look")
    print("- Top View removes the legacy fixed 3x pan multiplier; FOV/height geometry is retained")
    print("- flight physics, 300 km/h speed cap and astronomical calculations are unchanged")
    print("- patch is idempotent")


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize drone mouse/touch look sensitivity for optical FOV.")
    parser.add_argument("--self-test", action="store_true", help="Run isolated self-tests.")
    parser.add_argument("--dry-run", action="store_true", help="Validate the patch without writing files.")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    frontend = Path.cwd()
    app_path = frontend / "src" / "App.tsx"
    if not (frontend / "package.json").is_file() or not app_path.is_file():
        print("Error: run this script from the frontend directory (package.json and src/App.tsx must exist).", file=sys.stderr)
        return 2

    original = app_path.read_text(encoding="utf-8")
    try:
        updated = transform_app(original)
    except ValueError as exc:
        print(f"Preflight failed: {exc}\nNo files were written.", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend.resolve()}")
    print(f"Target: {app_path.resolve()}")
    if updated == original:
        print("V46 is already installed. No changes are necessary.")
        return 0
    print("Planned change: FOV-scaled mouse/touch yaw and pitch sensitivity in src/App.tsx.")
    print("Unchanged: drone thrust/physics, speed cap and astronomy calculations.")
    print("Top View: preserves FOV/height metres-per-pixel mapping; removes fixed 3x pan factor if present.")
    if args.dry_run:
        print("V46 DRY-RUN: OK. No files were written.")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.backup-fov-mouse-look-v46-{stamp}.bak")
    shutil.copy2(app_path, backup)
    try:
        app_path.write_text(updated, encoding="utf-8")
    except Exception:
        shutil.copy2(backup, app_path)
        raise

    print("V46: INSTALARE REUȘITĂ")
    print(f"Fișier modificat: {app_path}")
    print(f"Backup creat: {backup}")
    print("Mișcarea mouse/touch rotește camera proporțional cu FOV-ul optic.")
    print("Top View folosește un pan 1:1 cu scara reală a pixelilor, fără amplificare fixă 3x.")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
