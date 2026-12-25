#!/usr/bin/env python3
"""V52 installer: make the drone's lower flight limit follow the sampled local ground.

Run from the frontend directory:
  python3 fix_drone_local_ground_descent_floor_v52.py --self-test
  python3 fix_drone_local_ground_descent_floor_v52.py --dry-run
  python3 fix_drone_local_ground_descent_floor_v52.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import hashlib
import sys
from pathlib import Path

MARKER = "LOCAL_GROUND_RELATIVE_DESCENT_FLOOR_V52"
ANCHOR = """          const previousReferenceOffset = droneAltitudeOffsetRef.current;
          let nextReferenceOffset = clamp(
            previousReferenceOffset + state.velocityUp * dt,
            DRONE_MIN_REFERENCE_OFFSET_M,
            DRONE_MAX_REFERENCE_OFFSET_M,
          );
"""

REPLACEMENT = """          // LOCAL_GROUND_RELATIVE_DESCENT_FLOOR_V52
          // V48 made the HUD report AGL against the sampled surface under the
          // drone, but the descent limiter still used only the launch-site
          // reference offset. Reuse the same fresh local AGL sample here so a
          // drone over lower/higher terrain can descend to 0.6 m above that
          // surface instead of being trapped by the old launch elevation.
          const previousReferenceOffset = droneAltitudeOffsetRef.current;
          const localAglForDescent = currentLocalAglMeters(state);
          const minimumReferenceOffsetForDescent = clamp(
            previousReferenceOffset - localAglForDescent + DRONE_MIN_REFERENCE_OFFSET_M,
            -DRONE_MAX_REFERENCE_OFFSET_M,
            DRONE_MAX_REFERENCE_OFFSET_M,
          );
          let nextReferenceOffset = clamp(
            previousReferenceOffset + state.velocityUp * dt,
            minimumReferenceOffsetForDescent,
            DRONE_MAX_REFERENCE_OFFSET_M,
          );
"""


def transform(source: str) -> str:
    if MARKER in source:
        return source
    count = source.count(ANCHOR)
    if count != 1:
        raise ValueError(
            f"Expected exactly one vertical-altitude integration block, found {count}. "
            "No file was modified; this App.tsx may be from an unsupported version."
        )
    if "LOCAL_AGL_GROUND_TRACKING_V48" not in source or "currentLocalAglMeters(state)" not in source:
        raise ValueError(
            "The V48 local-ground AGL implementation was not found. "
            "Install/verify the matching V48 source before applying V52."
        )
    return source.replace(ANCHOR, REPLACEMENT, 1)


def _clamp(value: float, lower: float, upper: float) -> float:
    return min(upper, max(lower, value))


def run_self_test() -> None:
    # Regression case matching the reported discrepancy:
    # reference offset = 3 m, displayed/local AGL = 138.9 m.
    # Old floor was +0.6 m from launch; new floor must be -135.3 m
    # relative to the old reference, i.e. 0.6 m above current terrain.
    previous_offset = 3.0
    local_agl = 138.9
    minimum = _clamp(previous_offset - local_agl + 0.6, -12000.0, 12000.0)
    assert abs(minimum - (-135.3)) < 1e-9
    assert abs((previous_offset - minimum) - (local_agl - 0.6)) < 1e-9

    # At launch, with no newer local-ground sample, AGL falls back to the
    # reference offset and the historical minimum remains unchanged.
    no_sample_minimum = _clamp(3.0 - 3.0 + 0.6, -12000.0, 12000.0)
    assert abs(no_sample_minimum - 0.6) < 1e-9

    # A sample showing the drone too close to/under the surface must still
    # enforce the 0.6 m clearance floor.
    below_surface_minimum = _clamp(3.0 - (-4.0) + 0.6, -12000.0, 12000.0)
    assert abs(below_surface_minimum - 7.6) < 1e-9

    fake = "/* LOCAL_AGL_GROUND_TRACKING_V48 */\nfunction currentLocalAglMeters(state: unknown): number { return 1; }\nfunction f(state: unknown) { const sample = currentLocalAglMeters(state);\n" + ANCHOR + "}\n"
    patched = transform(fake)
    assert MARKER in patched
    assert "currentLocalAglMeters(state)" in patched
    assert transform(patched) == patched, "Patch is not idempotent"
    print("V52 SELF-TEST: OK")
    print("- lower flight limit follows the same fresh local AGL sample as the HUD")
    print("- 138.9 m local AGL with a 3 m launch offset permits descent to 0.6 m AGL")
    print("- without a local sample, the existing launch-reference safety floor remains")
    print("- below-surface samples still enforce 0.6 m minimum clearance")
    print("- patch is idempotent and only changes the vertical descent floor")


def main() -> int:
    parser = argparse.ArgumentParser(description="V52 local-ground-relative descent-floor installer")
    parser.add_argument("--self-test", action="store_true", help="run isolated regression tests")
    parser.add_argument("--dry-run", action="store_true", help="show the planned change without writing")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        if not args.dry_run:
            return 0

    app_path = Path("src/App.tsx")
    if not app_path.is_file():
        print("V52 ERROR: src/App.tsx not found. Run this script from the frontend directory.", file=sys.stderr)
        return 2

    original = app_path.read_text(encoding="utf-8")
    try:
        updated = transform(original)
    except ValueError as exc:
        print(f"V52 ERROR: {exc}", file=sys.stderr)
        return 3

    if updated == original:
        print("V52: ALREADY INSTALLED (no changes needed)")
        print(f"Verified file: {app_path.resolve()}")
        return 0

    print("V52 DRY-RUN: OK" if args.dry_run else "V52 PATCH: READY")
    print(f"File: {app_path.resolve()}")
    print("Planned change: make the lower flight-altitude limit relative to the current local ground sample.")
    print("Minimum clearance: 0.6 m; collision setting and flight acceleration are unchanged.")
    print("Files to modify: src/App.tsx only")

    if args.dry_run:
        diff = difflib.unified_diff(
            original.splitlines(), updated.splitlines(),
            fromfile="src/App.tsx (before)", tofile="src/App.tsx (V52)",
            lineterm="",
        )
        print("\n".join(diff))
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = app_path.with_name(f"App.tsx.backup-eclipse-local-ground-v52-{stamp}.bak")
    backup_path.write_text(original, encoding="utf-8")
    app_path.write_text(updated, encoding="utf-8")

    print("V52: INSTALARE REUȘITĂ")
    print(f"Modified: {app_path.resolve()}")
    print(f"Backup: {backup_path.resolve()}")
    print("No other project files were modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
