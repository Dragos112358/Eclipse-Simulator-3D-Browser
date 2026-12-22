#!/usr/bin/env python3
"""Remove joystick captions and compact/reposition the flight HUD to prevent overlap.

Run from the frontend directory:
  python3 clean_joystick_overlay_and_compact_flight_hud_v19.py --self-test
  python3 clean_joystick_overlay_and_compact_flight_hud_v19.py --dry-run
  python3 clean_joystick_overlay_and_compact_flight_hud_v19.py
"""
from __future__ import annotations

import argparse
import datetime as _dt
import sys
from pathlib import Path

MARKER = "VIRTUAL_JOYSTICKS_MINIMAL_OVERLAY_AND_COMPACT_HUD_V19"

REPLACEMENTS = (
    (
        "  label: string;\n  onChange: (x: number, y: number) => void;\n};",
        "  onChange: (x: number, y: number) => void;\n};",
        "joystick prop type",
    ),
    (
        "function VirtualJoystick({ side, label, onChange }: VirtualJoystickProps) {",
        "function VirtualJoystick({ side, onChange }: VirtualJoystickProps) {",
        "joystick component signature",
    ),
    (
        '      aria-label={`${label} joystick`}\n      title={label}\n',
        "      aria-label={side === 'left' ? 'Flight movement joystick' : 'Yaw and altitude joystick'}\n",
        "joystick accessible name",
    ),
    (
        '      <span className="virtual-stick-caption">{label}</span>\n',
        "",
        "visible joystick captions",
    ),
    (
        '<VirtualJoystick side="left" label="MOVE" onChange={handleLeftJoystickChange} />',
        '<VirtualJoystick side="left" onChange={handleLeftJoystickChange} />',
        "left joystick call",
    ),
    (
        '<VirtualJoystick side="right" label="YAW / ALTITUDE" onChange={handleRightJoystickChange} />',
        '<VirtualJoystick side="right" onChange={handleRightJoystickChange} />',
        "right joystick call",
    ),
)

CAPTION_CSS = (
    ".virtual-stick-caption { position: absolute; top: -19px; left: 50%; "
    "transform: translateX(-50%); color: rgba(226,247,253,.92); "
    "font: 700 8px var(--mono); letter-spacing: .13em; white-space: nowrap; "
    "text-shadow: 0 1px 5px #000; }\n"
)

HUD_CSS = r'''

/* VIRTUAL_JOYSTICKS_MINIMAL_OVERLAY_AND_COMPACT_HUD_V19
   Keep the telemetry readable while clearing the left virtual stick below it. */
.flight-hud {
  top: 100px;
  padding: 14px 15px 14px;
}
.hud-clock { margin-top: 13px; gap: 3px; }
.hud-speed { margin-top: 9px; }
.hud-divider { margin: 12px 0 10px; }
.hud-section-title { margin: 9px 0 5px; }
.hud-grid { gap: 10px 10px; }
.hud-grid strong { margin-top: 4px; }
.hud-eclipse-status { margin-top: 12px; padding-top: 9px; }

@media (max-width: 760px) {
  .flight-hud {
    top: 88px;
    max-height: calc(100dvh - 250px);
    padding: 10px;
  }
  .hud-clock { margin-top: 10px; gap: 3px; }
  .hud-section-title { margin: 7px 0 4px; }
  .hud-grid { gap: 7px 6px; }
  .hud-eclipse-status { margin-top: 9px; padding-top: 7px; }
}
'''


def replace_once(source: str, old: str, new: str, what: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Expected exactly one {what} anchor, found {count}.")
    return source.replace(old, new, 1)


def transform_app(source: str) -> str:
    if MARKER in source:
        return source
    if "VIRTUAL_DRONE_JOYSTICKS_V18" not in source:
        raise ValueError("V18 joystick component not found. Install V17 and V18 first.")
    for old, new, what in REPLACEMENTS:
        source = replace_once(source, old, new, what)
    return source.replace(
        "// VIRTUAL_DRONE_JOYSTICKS_V18: clean, icon-only direction markings; no keyboard-key legends.",
        "// VIRTUAL_DRONE_JOYSTICKS_V18: clean, icon-only direction markings; no keyboard-key legends.\n// " + MARKER,
        1,
    )


def transform_css(source: str) -> str:
    if MARKER in source:
        return source
    if ".virtual-stick-caption" not in source:
        raise ValueError("Joystick caption stylesheet was not found. Confirm V17/V18 are installed.")
    source = source.replace(CAPTION_CSS, "", 1)
    return source.rstrip() + HUD_CSS + "\n"


def self_test() -> None:
    component = r'''type VirtualJoystickProps = {
  side: 'left' | 'right';
  label: string;
  onChange: (x: number, y: number) => void;
};
// VIRTUAL_DRONE_JOYSTICKS_V18: clean, icon-only direction markings; no keyboard-key legends.
function VirtualJoystick({ side, label, onChange }: VirtualJoystickProps) {
  return (
    <button
      aria-label={`${label} joystick`}
      title={label}
    >
      <span className="virtual-stick-caption">{label}</span>
      <i className="virtual-stick-direction virtual-stick-direction-up">↑</i>
    </button>
  );
}
export default function App() {
  <VirtualJoystick side="left" label="MOVE" onChange={handleLeftJoystickChange} />
  <VirtualJoystick side="right" label="YAW / ALTITUDE" onChange={handleRightJoystickChange} />
}
'''
    patched_app = transform_app(component)
    assert "label: string" not in patched_app
    assert "{ side, label, onChange }" not in patched_app
    assert "virtual-stick-caption" not in patched_app
    assert "title={label}" not in patched_app
    assert 'label="MOVE"' not in patched_app
    assert 'label="YAW / ALTITUDE"' not in patched_app
    assert "Flight movement joystick" in patched_app
    assert "Yaw and altitude joystick" in patched_app
    assert 'virtual-stick-direction-up">↑</i>' in patched_app
    assert transform_app(patched_app) == patched_app

    css = CAPTION_CSS + ".flight-hud { top: 109px; padding: 16px 17px 17px; }\n"
    patched_css = transform_css(css)
    assert ".virtual-stick-caption" not in patched_css
    assert "top: 100px" in patched_css
    assert "max-height: calc(100dvh - 250px)" in patched_css
    assert MARKER in patched_css
    assert transform_css(patched_css) == patched_css
    print("Self-test passed: no visible joystick labels, accessible joystick names retained, compact HUD spacing, mobile scroll clearance, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Remove joystick labels and compact the flight HUD.")
    parser.add_argument("--self-test", action="store_true", help="Run isolated self-tests.")
    parser.add_argument("--dry-run", action="store_true", help="Validate changes without writing files.")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    frontend = Path.cwd()
    if not (frontend / "package.json").is_file():
        print("Error: run this script from the frontend directory (package.json not found).", file=sys.stderr)
        return 2
    app_path = frontend / "src" / "App.tsx"
    css_path = frontend / "src" / "style.css"
    if not app_path.is_file() or not css_path.is_file():
        print("Error: expected src/App.tsx and src/style.css in the current frontend directory.", file=sys.stderr)
        return 2

    original_app = app_path.read_text(encoding="utf-8")
    original_css = css_path.read_text(encoding="utf-8")
    try:
        updated_app = transform_app(original_app)
        updated_css = transform_css(original_css)
    except ValueError as exc:
        print(f"Preflight failed: {exc}\nNo files were written.", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend.resolve()}")
    print(f"App.tsx: {'already updated' if updated_app == original_app else 'removed visible labels; retained accessibility names'}")
    print(f"style.css: {'already updated' if updated_css == original_css else 'removed caption styling; compacted HUD and mobile layout'}")
    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    changes = [(app_path, original_app, updated_app), (css_path, original_css, updated_css)]
    backups: list[tuple[Path, Path]] = []
    try:
        for path, before, after in changes:
            if before == after:
                continue
            backup = path.with_name(f"{path.name}.bak-joystick-clean-hud-v19-{stamp}")
            backup.write_text(before, encoding="utf-8")
            backups.append((path, backup))
            path.write_text(after, encoding="utf-8")
            print(f"Updated: {path.relative_to(frontend)} (backup: {backup.name})")
    except Exception:
        for path, backup in reversed(backups):
            try:
                path.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
            except Exception:
                pass
        raise

    self_test()
    print("Joysticks: visual captions and title tooltips removed; accessible labels retained.")
    print("HUD: moved up and compacted; mobile HUD gets a bounded scroll area to clear the left stick.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
