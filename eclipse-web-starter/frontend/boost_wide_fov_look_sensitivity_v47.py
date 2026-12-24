#!/usr/bin/env python3
"""Increase wide-FOV mouse/touch navigation sensitivity by about 35% (V47).

Run from the frontend directory:
  python3 boost_wide_fov_look_sensitivity_v47.py --self-test
  python3 boost_wide_fov_look_sensitivity_v47.py --dry-run
  python3 boost_wide_fov_look_sensitivity_v47.py

Requires the V46 FOV-aware look sensitivity patch. Only src/App.tsx is modified.
A timestamped backup is created before writing.
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import shutil
import sys
from pathlib import Path

MARKER = "// FOV_MOUSE_LOOK_SENSITIVITY_V47"
V46_MARKER = "// FOV_MOUSE_LOOK_SENSITIVITY_V46"

V46_HELPER = '''// FOV_MOUSE_LOOK_SENSITIVITY_V46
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

V47_HELPER = '''// FOV_MOUSE_LOOK_SENSITIVITY_V47
// FOV still reduces sensitivity for narrow optical zooms. Starting at 45°,
// smoothly add up to 35% extra response so wide views feel less sluggish.
// At 90° and above, the multiplier over V46 is exactly 1.35.
const DRONE_LOOK_REFERENCE_FOV_DEG = 90;
const DRONE_LOOK_BOOST_START_FOV_DEG = 45;
const DRONE_LOOK_WIDE_FOV_BOOST = 1.35;
function getDroneLookFovScale(fovDegrees: number): number {
  const safeFovDegrees = Number.isFinite(fovDegrees)
    ? Math.min(135, Math.max(0.00001, fovDegrees))
    : DRONE_LOOK_REFERENCE_FOV_DEG;
  const currentHalfAngleTangent = Math.tan(safeFovDegrees * Math.PI / 360);
  const referenceHalfAngleTangent = Math.tan(DRONE_LOOK_REFERENCE_FOV_DEG * Math.PI / 360);
  const fovScale = currentHalfAngleTangent / referenceHalfAngleTangent;
  const boostProgress = Math.min(1, Math.max(0,
    (safeFovDegrees - DRONE_LOOK_BOOST_START_FOV_DEG) /
    (DRONE_LOOK_REFERENCE_FOV_DEG - DRONE_LOOK_BOOST_START_FOV_DEG),
  ));
  // Smoothstep avoids a sensitivity jump at the 45° and 90° transition points.
  const smoothBoost = boostProgress * boostProgress * (3 - 2 * boostProgress);
  const wideFovBoost = 1 + (DRONE_LOOK_WIDE_FOV_BOOST - 1) * smoothBoost;
  const scale = fovScale * wideFovBoost;
  return Number.isFinite(scale) && scale >= 0 ? scale : 1;
}
'''

PAN_V46 = "const metresPerPixel = Math.min(rawMetresPerPixel, OVERHEAD_MAP_MAX_METRES_PER_PIXEL);"
PAN_V47 = "const metresPerPixel = Math.min(rawMetresPerPixel, OVERHEAD_MAP_MAX_METRES_PER_PIXEL) * 1.35;"
PAN_COMMENT_V46 = '''          // One pointer pixel maps to one pixel of the current ground footprint.
          // The FOV and camera height already provide the correct zoom scaling;
          // do not apply a second, fixed multiplier.
'''
PAN_COMMENT_V47 = '''          // Keep the correct FOV/height-based ground footprint, with a modest
          // 35% user-facing pan boost so Top View does not feel sluggish.
'''


def replace_exactly(source: str, old: str, new: str, expected: int, label: str) -> str:
    count = source.count(old)
    if count != expected:
        raise ValueError(f"Expected {expected} {label} anchor(s), found {count}.")
    return source.replace(old, new)


def transform_app(source: str) -> str:
    if MARKER in source:
        if PAN_V47 not in source:
            raise ValueError("V47 marker exists, but the Top View pan adjustment is missing. Restore App.tsx from backup first.")
        if "const wideFovBoost = 1 + (DRONE_LOOK_WIDE_FOV_BOOST - 1) * smoothBoost;" not in source:
            raise ValueError("V47 marker exists, but the adaptive FOV boost is incomplete. Restore App.tsx from backup first.")
        return source

    if V46_MARKER not in source:
        raise ValueError("V46 FOV mouse/touch sensitivity was not found. Install V46 first; no files were written.")
    source = replace_exactly(source, V46_HELPER, V47_HELPER, 1, "V46 FOV sensitivity helper")
    source = replace_exactly(source, PAN_V46, PAN_V47, 1, "Top View metres-per-pixel expression")
    if PAN_COMMENT_V46 in source:
        source = replace_exactly(source, PAN_COMMENT_V46, PAN_COMMENT_V47, 1, "Top View pan comment")
    return source


def v46_scale(fov_degrees: float) -> float:
    if not math.isfinite(fov_degrees):
        fov_degrees = 90.0
    safe = min(135.0, max(0.00001, fov_degrees))
    return math.tan(math.radians(safe / 2.0)) / math.tan(math.radians(90.0 / 2.0))


def v47_scale(fov_degrees: float) -> float:
    if not math.isfinite(fov_degrees):
        fov_degrees = 90.0
    safe = min(135.0, max(0.00001, fov_degrees))
    base = v46_scale(safe)
    progress = min(1.0, max(0.0, (safe - 45.0) / (90.0 - 45.0)))
    smooth = progress * progress * (3.0 - 2.0 * progress)
    return base * (1.0 + 0.35 * smooth)


def self_test() -> None:
    for fov in (90.0, 100.0, 110.0, 135.0):
        assert math.isclose(v47_scale(fov) / v46_scale(fov), 1.35, rel_tol=1e-12)
    assert math.isclose(v47_scale(0.5), v46_scale(0.5), rel_tol=1e-12)
    assert math.isclose(v47_scale(45.0), v46_scale(45.0), rel_tol=1e-12)
    assert 1.0 < v47_scale(60.0) / v46_scale(60.0) < 1.35
    assert v47_scale(45.0) < v47_scale(60.0) < v47_scale(90.0)
    assert math.isfinite(v47_scale(float("nan")))

    fixture = V46_HELPER + PAN_V46 + "\n" + PAN_COMMENT_V46
    patched = transform_app(fixture.replace(V46_MARKER, V46_MARKER, 1))
    assert MARKER in patched
    assert "DRONE_LOOK_WIDE_FOV_BOOST = 1.35" in patched
    assert "const wideFovBoost = 1 + (DRONE_LOOK_WIDE_FOV_BOOST - 1) * smoothBoost;" in patched
    assert PAN_V47 in patched and PAN_V46 not in patched
    assert PAN_COMMENT_V47 in patched
    assert transform_app(patched) == patched

    print("V47 SELF-TEST: OK")
    print("- FOV 90° / 100° / 135°: exactly 35% more mouse/touch look sensitivity than V46")
    print("- FOV 0.5° and 45°: unchanged from V46, preserving fine optical-zoom control")
    print("- 45°–90°: smooth gradual increase, without a threshold jump")
    print("- Top View pan: 35% faster than V46 while retaining FOV/height ground-scale geometry")
    print("- Drone physics, speed cap and astronomy calculations are untouched")
    print("- patch is idempotent")


def main() -> int:
    parser = argparse.ArgumentParser(description="Boost mouse/touch navigation response at wide FOVs.")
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
        print("V47 is already installed. No changes are necessary.")
        return 0
    print("Planned change: +35% look sensitivity at FOV >= 90°, smoothly blended from 45°.")
    print("Top View: +35% pan response over V46; FOV/height geographic scaling is retained.")
    print("Unchanged: drone acceleration, 300 km/h speed cap, collisions and astronomy calculations.")
    if args.dry_run:
        print("V47 DRY-RUN: OK. No files were written.")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.backup-wide-fov-sensitivity-v47-{stamp}.bak")
    shutil.copy2(app_path, backup)
    try:
        app_path.write_text(updated, encoding="utf-8")
    except Exception:
        shutil.copy2(backup, app_path)
        raise

    print("V47: INSTALARE REUȘITĂ")
    print(f"Fișier modificat: {app_path}")
    print(f"Backup creat: {backup}")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
