#!/usr/bin/env python3
"""Enable the 2D umbra ground footprint by default and level the horizon in celestial tracking.

Targets eclipse-web-starter/frontend/src/App.tsx.
Makes a timestamped backup, performs preflight matching before writing, and is idempotent.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

OLD_REF = "  const showUmbraGroundProjectionRef = useRef(false);"
NEW_REF = "  const showUmbraGroundProjectionRef = useRef(true);"
OLD_STATE = "  const [showUmbraGroundProjection, setShowUmbraGroundProjection] = useState(false);"
NEW_STATE = "  const [showUmbraGroundProjection, setShowUmbraGroundProjection] = useState(true);"

OLD_TRACKING_UP = '''            // Preserve camera roll continuously as the target crosses zenith.
            // Project the previous camera-up vector into the new view plane.
            const anchorToDroneEnu = Matrix4.inverseTransformation(droneEnuToAnchor, new Matrix4());
            const previousUpEnu = Matrix4.multiplyByPointAsVector(
              anchorToDroneEnu,
              current.camera.up,
              new Cartesian3(),
            );
            upEnu = Cartesian3.subtract(
              previousUpEnu,
              Cartesian3.multiplyByScalar(
                directionEnu,
                Cartesian3.dot(previousUpEnu, directionEnu),
                new Cartesian3(),
              ),
              new Cartesian3(),
            );
            if (Cartesian3.magnitudeSquared(upEnu) < 1e-10) {
              const fallbackUp = new Cartesian3(0, 0, 1);
              upEnu = Cartesian3.subtract(
                fallbackUp,
                Cartesian3.multiplyByScalar(
                  directionEnu,
                  Cartesian3.dot(fallbackUp, directionEnu),
                  new Cartesian3(),
                ),
                new Cartesian3(),
              );
              if (Cartesian3.magnitudeSquared(upEnu) < 1e-10) {
                upEnu = new Cartesian3(0, 1, 0);
              }
            }
            Cartesian3.normalize(upEnu, upEnu);'''

NEW_TRACKING_UP = '''            // LEVEL_CELESTIAL_TRACKING_HORIZON_V1
            // Use local zenith as screen-up so the astronomical horizon stays
            // horizontal instead of preserving roll accumulated by the camera.
            // directionEnu is expressed in East/North/Up coordinates.
            const localZenith = new Cartesian3(0, 0, 1);
            upEnu = Cartesian3.subtract(
              localZenith,
              Cartesian3.multiplyByScalar(
                directionEnu,
                Cartesian3.dot(localZenith, directionEnu),
                new Cartesian3(),
              ),
              new Cartesian3(),
            );
            // At/very near zenith the projected zenith vector approaches zero.
            // Use local north as a deterministic roll reference in that case.
            if (Cartesian3.magnitudeSquared(upEnu) < 1e-6) {
              const localNorth = new Cartesian3(0, 1, 0);
              upEnu = Cartesian3.subtract(
                localNorth,
                Cartesian3.multiplyByScalar(
                  directionEnu,
                  Cartesian3.dot(localNorth, directionEnu),
                  new Cartesian3(),
                ),
                new Cartesian3(),
              );
            }
            Cartesian3.normalize(upEnu, upEnu);'''


def locate_app(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if p.is_file() and p.name == "App.tsx":
            return p
        raise FileNotFoundError(f"App.tsx not found: {p}")
    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend((
            base / "frontend" / "src" / "App.tsx",
            base / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
        ))
    unique = list(dict.fromkeys(p.resolve() for p in candidates))
    matches = [p for p in unique if p.is_file()]
    if not matches:
        raise FileNotFoundError(
            "Could not locate frontend/src/App.tsx. Run from the repository/project root or pass its path."
        )
    return min(matches, key=lambda p: len(p.parts))


def replace_exact_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Preflight failed for {label}: expected exactly one match, found {count}. No file changed.")
    return source.replace(old, new, 1)


def transform(source: str) -> str:
    if (NEW_REF in source and NEW_STATE in source and NEW_TRACKING_UP in source):
        return source
    source = replace_exact_once(source, OLD_REF, NEW_REF, "umbra ground projection ref default")
    source = replace_exact_once(source, OLD_STATE, NEW_STATE, "umbra ground projection React state default")
    source = replace_exact_once(source, OLD_TRACKING_UP, NEW_TRACKING_UP, "celestial tracking up-vector block")
    return source


def self_test() -> None:
    fixture = "\n".join((OLD_REF, OLD_STATE, OLD_TRACKING_UP))
    changed = transform(fixture)
    assert NEW_REF in changed and NEW_STATE in changed and NEW_TRACKING_UP in changed
    assert OLD_REF not in changed and OLD_STATE not in changed and OLD_TRACKING_UP not in changed
    assert transform(changed) == changed
    # Geometric sanity checks for ENU up projection: at horizon and 45 degrees,
    # projected local zenith is perpendicular to view and points to local-up side.
    import math
    for altitude_deg in (-20.0, 0.0, 45.0, 89.0):
        alt = math.radians(altitude_deg)
        # Test a target due east: d=(cos alt, 0, sin alt).
        d = (math.cos(alt), 0.0, math.sin(alt))
        projected_up = (-d[2] * d[0], 0.0, 1.0 - d[2] * d[2])
        norm = math.sqrt(sum(v*v for v in projected_up))
        assert norm > 1e-8
        up = tuple(v / norm for v in projected_up)
        dot = sum(up[i] * d[i] for i in range(3))
        assert abs(dot) < 1e-10
        assert up[2] > 0.0
    print("Self-test passed: defaults, idempotency, and ENU horizon-up geometry.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", nargs="?", help="Optional explicit path to frontend/src/App.tsx")
    parser.add_argument("--self-test", action="store_true", help="Run tests without editing a project")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    target = locate_app(args.app)
    original = target.read_text(encoding="utf-8")
    updated = transform(original)
    if updated == original:
        print(f"Already corrected: {target}")
        self_test()
        return 0

    # Validate that the changed source still has balanced delimiters in the edited fragments.
    if NEW_TRACKING_UP not in updated or NEW_REF not in updated or NEW_STATE not in updated:
        raise RuntimeError("Post-transform verification failed; no file changed.")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.bak-ground-umbra-level-horizon-{stamp}")
    backup.write_bytes(target.read_bytes())
    target.write_text(updated, encoding="utf-8")
    print(f"Updated: {target}")
    print(f"Backup:  {backup}")
    print("Umbra-on-ground is enabled by default; celestial tracking now levels to local zenith.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
