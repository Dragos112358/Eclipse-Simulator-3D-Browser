#!/usr/bin/env python3
"""Fix the Cesium CallbackProperty optional-time TypeScript error from V7.1.

The callback may be invoked without a JulianDate during Cesium startup or
property evaluation. The IAU orientation function requires a real JulianDate,
so this patch guards `time` and retains the last valid quaternion as fallback.
Only frontend/src/planetary-rotation.ts is changed. A timestamped backup is
created before writing.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

MARKER = "PLANET_ROTATION_CALLBACK_OPTIONAL_TIME_GUARD_V7_2"
OLD = '''  return new CallbackProperty((time, result) => {
    const observerPosition = getObserverPositionEcef();
    if (observerPosition) {
      const orientation = computeIauPlanetOrientationEcef(
        bodyName, time, observerPosition, result as Quaternion | undefined,
      );
'''
NEW = '''  return new CallbackProperty((time, result) => {
    const observerPosition = getObserverPositionEcef();
    // Cesium 1.140 types CallbackProperty time as JulianDate | undefined.
    // During startup/evaluation there may be no simulation timestamp yet;
    // keep the last valid body orientation until a real clock time is supplied.
    if (time && observerPosition) {
      const orientation = computeIauPlanetOrientationEcef(
        bodyName, time, observerPosition, result as Quaternion | undefined,
      );
'''


def find_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "frontend/src/planetary-rotation.ts").is_file():
            return root
        raise FileNotFoundError(f"frontend/src/planetary-rotation.ts not found under {root}")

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
        if (candidate / "frontend/src/planetary-rotation.ts").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from frontend/, project root, or repository root."
    )


def patch(source: str) -> str:
    if MARKER in source:
        return source
    count = source.count(OLD)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed: expected exactly one V7.1 CallbackProperty block, found {count}. "
            "No files were changed."
        )
    updated = source.replace(OLD, NEW, 1)
    if "if (time && observerPosition)" not in updated:
        raise RuntimeError("Post-check failed: optional JulianDate guard is missing. No files were changed.")
    if "bodyName, time, observerPosition" not in updated:
        raise RuntimeError("Post-check failed: IAU orientation call was unexpectedly changed. No files were changed.")
    return updated + f"\n// {MARKER}\n"


def self_test() -> None:
    fixture = "\n".join([
        "export function createIauPlanetOrientationProperty(",
        "  bodyName: string,",
        "  getObserverPositionEcef: PlanetOrientationObserverProvider,",
        "): CallbackProperty {",
        "  const lastQuaternion = new Quaternion();",
        "  let hasLastQuaternion = false;",
        "  return new CallbackProperty((time, result) => {",
        "    const observerPosition = getObserverPositionEcef();",
        "    if (observerPosition) {",
        "      const orientation = computeIauPlanetOrientationEcef(",
        "        bodyName, time, observerPosition, result as Quaternion | undefined,",
        "      );",
        "      if (orientation) {",
        "        Quaternion.clone(orientation, lastQuaternion);",
        "        hasLastQuaternion = true;",
        "        return orientation;",
        "      }",
        "    }",
        "    return hasLastQuaternion ? lastQuaternion : Quaternion.IDENTITY;",
        "  }, false);",
        "}",
    ])
    fixed = patch(fixture)
    assert "if (time && observerPosition)" in fixed
    assert "bodyName, time, observerPosition" in fixed
    assert MARKER in fixed
    assert patch(fixed) == fixed
    print("Self-test passed: optional JulianDate guard, last-valid-quaternion fallback, IAU call preserved, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test without touching project files")
    parser.add_argument("--dry-run", action="store_true", help="Validate and report changes without writing")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    path = root / "frontend/src/planetary-rotation.ts"
    original = path.read_text(encoding="utf-8")
    updated = patch(original)

    if updated == original:
        print("Already applied: optional JulianDate guard is present.")
        self_test()
        return 0

    if args.dry_run:
        print("DRY RUN OK. The following file would be updated:")
        print("  - frontend/src/planetary-rotation.ts")
        print("No files were changed.")
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"planetary-rotation.ts.bak-iau-time-guard-v7-2-{timestamp}")
    shutil.copy2(path, backup)
    temporary = path.with_name(path.name + ".v7-2-installing")
    temporary.write_text(updated, encoding="utf-8")
    temporary.replace(path)

    print(f"Project: {root}")
    print("Updated: frontend/src/planetary-rotation.ts")
    print(f"Backup: {backup.name}")
    print("Cesium's optional CallbackProperty time is now guarded; last valid orientation is retained during time-less evaluations.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
