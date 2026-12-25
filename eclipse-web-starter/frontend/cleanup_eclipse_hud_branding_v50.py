#!/usr/bin/env python3
"""V50 - Remove redundant top-right branding and the obsolete SHIFT/BOOST hint.

Run from the frontend folder:
  python3 cleanup_eclipse_hud_branding_v50.py --self-test
  python3 cleanup_eclipse_hud_branding_v50.py --dry-run
  python3 cleanup_eclipse_hud_branding_v50.py

Only frontend/src/App.tsx is modified. A timestamped backup is created first.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

BRAND_BLOCK = (
    '      <div className="brand-lockup">\n'
    '        <div className="brand-symbol">◉</div>\n'
    '        <div><strong>ECLIPSE SIMULATOR</strong><span>EARTH FLIGHT · ORIGINAL PYTHON ENGINE</span></div>\n'
    '      </div>\n'
)

SHIFT_BOOST_HINT = '            <span><kbd>SHIFT</kbd> BOOST</span>\n'


def patch_source(source: str) -> tuple[str, list[str]]:
    """Remove only the two requested UI snippets; tolerate already-removed snippets."""
    updated = source
    changes: list[str] = []

    brand_count = updated.count(BRAND_BLOCK)
    if brand_count > 1:
        raise ValueError(f"Brand block appears {brand_count} times; refusing an ambiguous edit.")
    if brand_count == 1:
        updated = updated.replace(BRAND_BLOCK, "", 1)
        changes.append("removed top-right ECLIPSE SIMULATOR / EARTH FLIGHT branding")

    hint_count = updated.count(SHIFT_BOOST_HINT)
    if hint_count > 1:
        raise ValueError(f"SHIFT/BOOST hint appears {hint_count} times; refusing an ambiguous edit.")
    if hint_count == 1:
        updated = updated.replace(SHIFT_BOOST_HINT, "", 1)
        changes.append("removed obsolete SHIFT / BOOST bottom hint")

    return updated, changes


def run_self_test() -> None:
    fixture = (
        '<main>\n'
        + BRAND_BLOCK
        + '      <div className="flight-hud">HUD stays</div>\n'
        + '      <div className="bottom-hints">\n'
        + '            <span><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> MOVE</span>\n'
        + SHIFT_BOOST_HINT
        + '            <span>DRAG MOUSE · LOOK</span>\n'
        + '      </div>\n'
        + '</main>\n'
    )
    patched, changes = patch_source(fixture)
    assert len(changes) == 2, f"Expected 2 changes, got {changes!r}"
    assert 'ECLIPSE SIMULATOR' not in patched
    assert 'EARTH FLIGHT' not in patched
    assert 'SHIFT</kbd> BOOST' not in patched
    assert 'flight-hud' in patched and 'HUD stays' in patched
    assert 'DRAG MOUSE · LOOK' in patched and 'MOVE' in patched
    patched_again, second_changes = patch_source(patched)
    assert patched_again == patched and not second_changes, "Patch is not idempotent."
    print("V50 SELF-TEST: OK")
    print("- removes only the requested top-right branding block")
    print("- removes only the obsolete SHIFT / BOOST hint")
    print("- preserves HUD, movement hints and all simulator logic")
    print("- patch is idempotent")


def resolve_target() -> Path:
    frontend = Path(__file__).resolve().parent
    target = frontend / "src" / "App.tsx"
    if target.is_file():
        return target

    cwd_target = Path.cwd() / "src" / "App.tsx"
    if cwd_target.is_file():
        return cwd_target

    raise FileNotFoundError(
        "Could not find src/App.tsx. Place this installer in the frontend folder "
        "or run it from that folder."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="V50: clean redundant Eclipse Simulator UI labels.")
    parser.add_argument("--self-test", action="store_true", help="run isolated patch tests")
    parser.add_argument("--dry-run", action="store_true", help="show planned changes without writing files")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return 0

    target = resolve_target()
    original = target.read_text(encoding="utf-8")
    updated, changes = patch_source(original)

    if not changes:
        print("V50: ALREADY INSTALLED — no changes needed.")
        print(f"Verified file: {target}")
        return 0

    print("V50 DRY-RUN: OK" if args.dry_run else "V50 PATCH: READY")
    print(f"Verified file: {target}")
    print("Would modify only: src/App.tsx")
    for change in changes:
        print(f"- {change}")

    if args.dry_run:
        print("No files were modified.")
        return 0

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.backup-eclipse-ui-cleanup-v50-{timestamp}.bak")
    backup.write_bytes(target.read_bytes())
    target.write_text(updated, encoding="utf-8", newline="")

    # Verify the exact requested fragments are gone and that the file is readable.
    written = target.read_text(encoding="utf-8")
    if BRAND_BLOCK in written or SHIFT_BOOST_HINT in written:
        # Restore from backup rather than leave a partially applied edit.
        target.write_bytes(backup.read_bytes())
        raise RuntimeError("Post-write verification failed; original App.tsx restored from backup.")

    print("V50: INSTALLATION SUCCESSFUL")
    print(f"Modified file: {target}")
    print(f"Backup created: {backup}")
    print("No flight physics, camera controls, telemetry calculations or astronomy code was changed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - command-line installer should report clear failures
        print(f"V50 ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
