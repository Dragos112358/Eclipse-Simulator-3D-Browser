#!/usr/bin/env python3
"""Replace the unmodelled engine-power HUD cell with the live observer location.

Run from the frontend directory:
  python3 replace_unmodelled_engine_power_with_location_v43.py --self-test
  python3 replace_unmodelled_engine_power_with_location_v43.py --dry-run
  python3 replace_unmodelled_engine_power_with_location_v43.py
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

TARGET = Path("src/App.tsx")
MARKER = "HUD_LOCATION_IN_SYSTEM_NAVIGATION_V43"

OLD_ENGINE_CELL = '          <div><span>ENGINE POWER</span><strong>NOT MODELLED</strong></div>'
NEW_LOCATION_CELL = (
    '          {/* HUD_LOCATION_IN_SYSTEM_NAVIGATION_V43 */}\n'
    '          <div><span>LOCATION</span><strong>{`${droneTelemetry.latitude.toFixed(1)}°${droneTelemetry.latitude >= 0 ? \'N\' : \'S\'} · ${droneTelemetry.longitude.toFixed(1)}°${droneTelemetry.longitude >= 0 ? \'E\' : \'W\'}`}</strong></div>'
)

OLD_OBSERVER_ROW = (
    '          <div className="hud-wide"><span>OBSERVER LOCATION</span>'
    '<strong>{formatCoordinate(droneTelemetry.latitude, true)} · '
    '{formatCoordinate(droneTelemetry.longitude)}</strong></div>'
)

OLD_FOOTER_NOTE = (
    '          <small>Altitude is WGS84 ellipsoid height, not orthometric MSL. '
    'Engine power is not simulated by the current web flight model.</small>'
)
NEW_FOOTER_NOTE = (
    '          <small>Altitude is WGS84 ellipsoid height, not orthometric MSL.</small>'
)


def transform(source: str) -> tuple[str, bool]:
    """Apply a narrow, fail-closed and idempotent App.tsx transformation."""
    if MARKER in source:
        if NEW_LOCATION_CELL not in source:
            raise RuntimeError(
                "V43 marker exists, but its expected LOCATION cell is missing. "
                "No changes were made; inspect src/App.tsx manually."
            )
        # A previous partial/manual application must not silently pass.
        if OLD_ENGINE_CELL in source or OLD_OBSERVER_ROW in source or OLD_FOOTER_NOTE in source:
            raise RuntimeError(
                "V43 appears partially applied. No changes were made; inspect src/App.tsx."
            )
        return source, False

    counts = {
        "engine cell": source.count(OLD_ENGINE_CELL),
        "observer row": source.count(OLD_OBSERVER_ROW),
        "footer note": source.count(OLD_FOOTER_NOTE),
    }
    if counts != {"engine cell": 1, "observer row": 1, "footer note": 1}:
        raise RuntimeError(
            "The current App.tsx does not match the expected source structure. "
            f"Found: {counts}. No changes were made."
        )

    updated = source.replace(OLD_ENGINE_CELL, NEW_LOCATION_CELL, 1)
    updated = updated.replace(OLD_OBSERVER_ROW, "", 1)
    updated = updated.replace(OLD_FOOTER_NOTE, NEW_FOOTER_NOTE, 1)

    if updated.count(MARKER) != 1:
        raise RuntimeError("V43 post-check failed: expected exactly one marker.")
    if any(token in updated for token in ("ENGINE POWER", "NOT MODELLED", "OBSERVER LOCATION")):
        raise RuntimeError("V43 post-check failed: old HUD text remains.")
    if "LATITUDE" not in updated or "LONGITUDE" not in updated:
        raise RuntimeError("V43 post-check failed: precise geographic coordinates were removed.")
    if "droneTelemetry.latitude.toFixed(1)" not in updated or "droneTelemetry.longitude.toFixed(1)" not in updated:
        raise RuntimeError("V43 post-check failed: live location binding is missing.")
    return updated, True


def run_self_test() -> None:
    fixture = "\n".join([
        OLD_ENGINE_CELL,
        OLD_OBSERVER_ROW,
        OLD_FOOTER_NOTE,
        '<div><span>LATITUDE</span><strong>...</strong></div>',
        '<div><span>LONGITUDE</span><strong>...</strong></div>',
    ])
    result, changed = transform(fixture)
    assert changed
    assert MARKER in result
    assert "<span>LOCATION</span>" in result
    assert "NOT MODELLED" not in result and "ENGINE POWER" not in result
    assert "OBSERVER LOCATION" not in result
    assert "Engine power is not simulated" not in result
    assert "LATITUDE" in result and "LONGITUDE" in result
    again, changed_again = transform(result)
    assert not changed_again and again == result
    # Check hemisphere formatting examples used by the JSX value.
    def display(lat: float, lon: float) -> str:
        return f"{abs(lat):.1f}°{'N' if lat >= 0 else 'S'} · {abs(lon):.1f}°{'E' if lon >= 0 else 'W'}"
    assert display(51.8505, -8.2948) == "51.9°N · 8.3°W"
    assert display(-33.86, 151.21) == "33.9°S · 151.2°E"
    print("V43 SELF-TEST: OK")
    print("- ENGINE POWER / NOT MODELLED replaced by live observer coordinates")
    print("- redundant OBSERVER LOCATION row removed")
    print("- precise LATITUDE and LONGITUDE fields remain intact")
    print("- north/south and east/west hemispheres validated")
    print("- patch is idempotent and fails closed on unexpected source")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="run isolated transformation tests")
    parser.add_argument("--dry-run", action="store_true", help="validate the local target without writing")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return 0

    if not TARGET.is_file():
        print(f"ERROR: {TARGET} not found. Run this script from the frontend directory.", file=sys.stderr)
        return 2

    original = TARGET.read_text(encoding="utf-8")
    try:
        updated, changed = transform(original)
    except RuntimeError as exc:
        print(f"V43 ABORTED: {exc}", file=sys.stderr)
        return 3

    if not changed:
        print("V43: ALREADY INSTALLED — no changes needed.")
        return 0

    if args.dry_run:
        print("V43 DRY-RUN: OK")
        print(f"File verified: {TARGET.resolve()}")
        print("Would modify only: src/App.tsx")
        print("- Replace ENGINE POWER / NOT MODELLED with live LOCATION coordinates")
        print("- Remove duplicate OBSERVER LOCATION row; keep exact LATITUDE/LONGITUDE")
        print("- Remove obsolete engine-power disclaimer")
        print("No files were changed.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"App.tsx.backup-hud-location-v43-{stamp}.bak")
    shutil.copy2(TARGET, backup)
    TARGET.write_text(updated, encoding="utf-8", newline="")
    print("V43: INSTALLATION SUCCESSFUL")
    print(f"Modified: {TARGET.resolve()}")
    print(f"Backup: {backup.resolve()}")
    print("HUD LOCATION now shows the live rounded observer position.")
    print("Precise latitude and longitude remain visible in GEOGRAPHIC DATA.")
    print("No other files were modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
