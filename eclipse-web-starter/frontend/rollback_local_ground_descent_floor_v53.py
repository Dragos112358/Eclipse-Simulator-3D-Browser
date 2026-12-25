#!/usr/bin/env python3
"""V53 rollback: restore the pre-V52 vertical flight limiter only.

Run from the frontend directory:
  python3 rollback_local_ground_descent_floor_v53.py --self-test
  python3 rollback_local_ground_descent_floor_v53.py --dry-run
  python3 rollback_local_ground_descent_floor_v53.py

This removes only LOCAL_GROUND_RELATIVE_DESCENT_FLOOR_V52 and restores the
original launch/teleport-reference floor. V48 local AGL telemetry and all
other project changes are left untouched.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import sys
from pathlib import Path

MARKER = "LOCAL_GROUND_RELATIVE_DESCENT_FLOOR_V52"
V48_MARKER = "LOCAL_AGL_GROUND_TRACKING_V48"
V51_MARKER = "DRONE_KEYBOARD_YAW_ZX_V51"

V52_BLOCK = """          // LOCAL_GROUND_RELATIVE_DESCENT_FLOOR_V52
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

PRE_V52_BLOCK = """          const previousReferenceOffset = droneAltitudeOffsetRef.current;
          let nextReferenceOffset = clamp(
            previousReferenceOffset + state.velocityUp * dt,
            DRONE_MIN_REFERENCE_OFFSET_M,
            DRONE_MAX_REFERENCE_OFFSET_M,
          );
"""


def transform(source: str) -> str:
    if MARKER not in source:
        if PRE_V52_BLOCK in source:
            return source  # already rolled back
        raise ValueError(
            "The V52 descent-floor block was not found. No file was modified; "
            "this App.tsx may be from another version or has been edited manually."
        )
    count = source.count(V52_BLOCK)
    if count != 1:
        raise ValueError(
            f"Expected exactly one complete V52 block, found {count}. "
            "No file was modified."
        )
    if V48_MARKER not in source:
        raise ValueError("V48 local AGL code was not found; refusing an unsafe partial rollback.")
    return source.replace(V52_BLOCK, PRE_V52_BLOCK, 1)


def run_self_test() -> None:
    prefix = (
        f"// {V48_MARKER}\n"
        f"// {V51_MARKER}\n"
        "function f() {\n"
    )
    suffix = (
        "  // Other V48/V51 code remains in place.\n"
        "}\n"
    )
    fake_v52 = prefix + V52_BLOCK + suffix
    rolled_back = transform(fake_v52)
    assert MARKER not in rolled_back
    assert PRE_V52_BLOCK in rolled_back
    assert V48_MARKER in rolled_back
    assert V51_MARKER in rolled_back
    assert transform(rolled_back) == rolled_back, "Rollback is not idempotent"
    assert transform(rolled_back) == rolled_back

    # The restored lower bound is the historical fixed launch/teleport reference.
    # A descending input may approach 0.6 m above that reference, never jump
    # to a newly sampled local surface from within the integration loop.
    reference_offset = 138.9
    velocity_up = -2.0
    dt = 0.05
    next_offset = min(12_000.0, max(0.6, reference_offset + velocity_up * dt))
    assert abs(next_offset - 138.8) < 1e-9

    # Reject partial/corrupt V52 markers rather than guessing at source edits.
    try:
        transform(prefix + "// " + MARKER + "\n" + suffix)
    except ValueError:
        pass
    else:
        raise AssertionError("Partial V52 block should be rejected")

    print("V53 SELF-TEST: OK")
    print("- removes only the V52 local-ground-relative descent-floor block")
    print("- restores the pre-V52 launch/teleport-reference minimum offset")
    print("- keeps V48 local AGL telemetry and V51 keyboard yaw markers intact")
    print("- rejects partial patches and is idempotent")


def main() -> int:
    parser = argparse.ArgumentParser(description="V53 rollback of V52 descent-floor change")
    parser.add_argument("--self-test", action="store_true", help="run isolated rollback tests")
    parser.add_argument("--dry-run", action="store_true", help="show the planned change without writing")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        if not args.dry_run:
            return 0

    app_path = Path("src/App.tsx")
    if not app_path.is_file():
        print("V53 ERROR: src/App.tsx not found. Run this script from the frontend directory.", file=sys.stderr)
        return 2

    original = app_path.read_text(encoding="utf-8")
    try:
        updated = transform(original)
    except ValueError as exc:
        print(f"V53 ERROR: {exc}", file=sys.stderr)
        return 3

    if updated == original:
        print("V53: ALREADY ROLLED BACK (no changes needed)")
        print(f"Verified file: {app_path.resolve()}")
        return 0

    print("V53 DRY-RUN: OK" if args.dry_run else "V53 ROLLBACK: READY")
    print(f"File: {app_path.resolve()}")
    print("Planned change: restore the exact pre-V52 vertical integration and lower limit.")
    print("Preserved: V48 local AGL HUD, V49 map navigation, V50 UI cleanup, V51 Z/X yaw.")
    print("Files to modify: src/App.tsx only")

    if args.dry_run:
        diff = difflib.unified_diff(
            original.splitlines(), updated.splitlines(),
            fromfile="src/App.tsx (before)", tofile="src/App.tsx (V53 rollback)",
            lineterm="",
        )
        print("\n".join(diff))
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = app_path.with_name(f"App.tsx.backup-eclipse-v53-before-rollback-{stamp}.bak")
    backup_path.write_text(original, encoding="utf-8")
    app_path.write_text(updated, encoding="utf-8")

    print("V53: ROLLBACK INSTALLED")
    print(f"Modified: {app_path.resolve()}")
    print(f"Backup: {backup_path.resolve()}")
    print("No other project files were modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
