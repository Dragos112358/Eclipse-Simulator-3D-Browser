#!/usr/bin/env python3
"""Tune drone acceleration/air resistance and remove key legends from virtual sticks.

Run from the frontend directory:
  python3 tune_drone_flight_feel_and_clean_joysticks_v18.py --self-test
  python3 tune_drone_flight_feel_and_clean_joysticks_v18.py --dry-run
  python3 tune_drone_flight_feel_and_clean_joysticks_v18.py
"""
from __future__ import annotations

import argparse
import datetime as _dt
import math
import sys
from pathlib import Path

APP_PHYSICS_OLD = """// DRONE_300_KMH_AND_CESIUM_OSM_BUILDINGS_3D_V13
const DRONE_ACCELERATION_MPS2 = 20;
const DRONE_AIR_DRAG = 0.0012; // Low enough to reach 300 km/h under sustained thrust.
const DRONE_MAX_SPEED_MPS = 300 / 3.6; // Exactly 300 km/h; Shift changes acceleration, not top speed.
"""
APP_PHYSICS_NEW = """// DRONE_FLIGHT_FEEL_TUNE_V18
// Faster response with stronger quadratic air resistance; the hard 300 km/h cap is unchanged.
const DRONE_ACCELERATION_MPS2 = 36;
const DRONE_AIR_DRAG = 0.0032;
const DRONE_MAX_SPEED_MPS = 300 / 3.6; // Exactly 300 km/h; Shift changes acceleration, not top speed.
"""

COMPONENT_START = "type VirtualJoystickProps = {"
COMPONENT_END = "export default function App() {"

COMPONENT_NEW = r'''type VirtualJoystickProps = {
  side: 'left' | 'right';
  label: string;
  onChange: (x: number, y: number) => void;
};

// VIRTUAL_DRONE_JOYSTICKS_V18: clean, icon-only direction markings; no keyboard-key legends.
function VirtualJoystick({ side, label, onChange }: VirtualJoystickProps) {
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const activePointerRef = useRef<number | null>(null);

  const updateFromPointer = useCallback((event: ReactPointerEvent<HTMLButtonElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const radiusX = Math.max(1, rect.width * 0.34);
    const radiusY = Math.max(1, rect.height * 0.34);
    let x = (event.clientX - (rect.left + rect.width / 2)) / radiusX;
    let y = (event.clientY - (rect.top + rect.height / 2)) / radiusY;
    const magnitude = Math.hypot(x, y);
    if (magnitude > 1) {
      x /= magnitude;
      y /= magnitude;
    }
    if (Math.hypot(x, y) < 0.045) {
      x = 0;
      y = 0;
    }
    setOffset({ x, y });
    onChange(x, y);
  }, [onChange]);

  const endPointer = useCallback((event: ReactPointerEvent<HTMLButtonElement>) => {
    if (activePointerRef.current !== event.pointerId) return;
    activePointerRef.current = null;
    setOffset({ x: 0, y: 0 });
    onChange(0, 0);
  }, [onChange]);

  useEffect(() => {
    const reset = () => {
      activePointerRef.current = null;
      setOffset({ x: 0, y: 0 });
      onChange(0, 0);
    };
    window.addEventListener('blur', reset);
    return () => {
      window.removeEventListener('blur', reset);
      onChange(0, 0);
    };
  }, [onChange]);

  return (
    <button
      type="button"
      className={`virtual-stick virtual-stick-${side}`}
      aria-label={`${label} joystick`}
      title={label}
      onPointerDown={(event) => {
        if (event.pointerType === 'mouse' && event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        activePointerRef.current = event.pointerId;
        try { event.currentTarget.setPointerCapture(event.pointerId); } catch { /* pointer may already be captured by the browser */ }
        updateFromPointer(event);
      }}
      onPointerMove={(event) => {
        if (activePointerRef.current !== event.pointerId) return;
        event.preventDefault();
        event.stopPropagation();
        updateFromPointer(event);
      }}
      onPointerUp={endPointer}
      onPointerCancel={endPointer}
      onLostPointerCapture={endPointer}
      onContextMenu={(event) => event.preventDefault()}
    >
      <span className="virtual-stick-caption">{label}</span>
      <span className="virtual-stick-base" aria-hidden="true">
        <i className="virtual-stick-axis virtual-stick-axis-x" />
        <i className="virtual-stick-axis virtual-stick-axis-y" />
        <i className="virtual-stick-direction virtual-stick-direction-up">↑</i>
        <i className="virtual-stick-direction virtual-stick-direction-right">→</i>
        <i className="virtual-stick-direction virtual-stick-direction-down">↓</i>
        <i className="virtual-stick-direction virtual-stick-direction-left">←</i>
        <span
          className="virtual-stick-knob"
          style={{ transform: `translate(calc(-50% + ${offset.x * 34}px), calc(-50% + ${offset.y * 34}px))` }}
        />
      </span>
    </button>
  );
}

'''

OLD_LEFT_CALL = '<VirtualJoystick side="left" label="MOVE" hint="W · A · S · D" onChange={handleLeftJoystickChange} />'
NEW_LEFT_CALL = '<VirtualJoystick side="left" label="MOVE" onChange={handleLeftJoystickChange} />'
OLD_RIGHT_CALL = '<VirtualJoystick side="right" label="YAW / ALTITUDE" hint="TURN · Q / E" onChange={handleRightJoystickChange} />'
NEW_RIGHT_CALL = '<VirtualJoystick side="right" label="YAW / ALTITUDE" onChange={handleRightJoystickChange} />'
CSS_HINT_RULE = ".virtual-stick-hint { position: absolute; bottom: -16px; left: 50%; transform: translateX(-50%); color: rgba(216,237,245,.72); font: 7px var(--mono); white-space: nowrap; text-shadow: 0 1px 4px #000; }\n"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Expected exactly one {label} anchor, found {count}.")
    return source.replace(old, new, 1)


def replace_component(source: str) -> str:
    start_count = source.count(COMPONENT_START)
    end_count = source.count(COMPONENT_END)
    if start_count != 1 or end_count != 1:
        raise ValueError(
            "Expected one V17 VirtualJoystick component and one App component marker; "
            f"found {start_count} and {end_count}. Install V17 first."
        )
    start = source.index(COMPONENT_START)
    end = source.index(COMPONENT_END)
    if end <= start:
        raise ValueError("Virtual joystick component boundaries are out of order.")
    old_component = source[start:end]
    if "VIRTUAL_DRONE_JOYSTICKS_V18" in old_component:
        return source
    if "hint: string;" not in old_component or "virtual-stick-direction-up" not in old_component:
        raise ValueError("The installed joystick component does not match the expected V17 layout.")
    return source[:start] + COMPONENT_NEW + source[end:]


def transform_app(source: str) -> str:
    if "VIRTUAL_DRONE_JOYSTICKS_V18" in source and "DRONE_FLIGHT_FEEL_TUNE_V18" in source:
        return source
    if "DRONE_FLIGHT_FEEL_TUNE_V18" not in source:
        source = replace_once(source, APP_PHYSICS_OLD, APP_PHYSICS_NEW, "drone physics constants")
    source = replace_component(source)
    source = replace_once(source, OLD_LEFT_CALL, NEW_LEFT_CALL, "left joystick UI call")
    source = replace_once(source, OLD_RIGHT_CALL, NEW_RIGHT_CALL, "right joystick UI call")
    return source


def transform_css(source: str) -> str:
    if CSS_HINT_RULE in source:
        source = source.replace(CSS_HINT_RULE, "", 1)
    elif "VIRTUAL_DRONE_JOYSTICKS_V18" not in source:
        # V17 stylesheet is required; the hint style may already have been manually removed.
        if ".virtual-stick-caption" not in source or ".virtual-stick-knob" not in source:
            raise ValueError("Could not find the V17 joystick stylesheet. Install V17 first.")
    return source


def simulate_flight(acceleration: float, drag: float, boost: float = 1.0, duration_limit: float = 10.0) -> tuple[float, float]:
    speed = 0.0
    elapsed = 0.0
    dt = 0.05
    max_speed = 300.0 / 3.6
    while elapsed < duration_limit and speed < max_speed - 0.05:
        quadratic_drag = drag * speed
        speed += (acceleration * boost - speed * quadratic_drag) * dt
        speed = min(speed, max_speed)
        elapsed += dt
    return elapsed, speed


def self_test() -> None:
    normal_time, normal_speed = simulate_flight(36.0, 0.0032)
    boost_time, boost_speed = simulate_flight(36.0, 0.0032, boost=2.0)
    assert normal_speed >= 300.0 / 3.6 - 0.05 and normal_time <= 3.5
    assert boost_speed >= 300.0 / 3.6 - 0.05 and boost_time <= 1.5

    # Verify that increased no-input quadratic drag materially slows the drone.
    speed = 300.0 / 3.6
    for _ in range(20):  # 1 second at 20 Hz with the existing 3x release-drag multiplier.
        speed += (-speed * (0.0032 * speed * 3.0)) * 0.05
    assert speed * 3.6 < 180.0

    fixture_app = (
        APP_PHYSICS_OLD
        + "type VirtualJoystickProps = {\n  side: 'left' | 'right';\n  label: string;\n  hint: string;\n};\n"
        + "// VIRTUAL_DRONE_JOYSTICKS_V17\nfunction VirtualJoystick({ side, label, hint, onChange }: VirtualJoystickProps) {\n"
        + "  return (\n    <><i className=\"virtual-stick-direction-up\">{side === 'left' ? 'W' : 'E'}</i><span className=\"virtual-stick-hint\">{hint}</span></>\n  );\n}\n\n"
        + "export default function App() {\n"
        + OLD_LEFT_CALL + "\n" + OLD_RIGHT_CALL + "\n"
    )
    patched_app = transform_app(fixture_app)
    assert "DRONE_ACCELERATION_MPS2 = 36" in patched_app
    assert "DRONE_AIR_DRAG = 0.0032" in patched_app
    assert "300 / 3.6" in patched_app
    assert "'W'" not in patched_app and "'E'" not in patched_app
    assert "'Q'" not in patched_app and "'D'" not in patched_app
    assert "virtual-stick-hint" not in patched_app
    assert "label=\"MOVE\" hint=" not in patched_app
    assert "VIRTUAL_DRONE_JOYSTICKS_V18" in patched_app
    assert transform_app(patched_app) == patched_app

    fixture_css = CSS_HINT_RULE + ".virtual-stick-caption { position: absolute; }\n.virtual-stick-knob { position: absolute; }\n"
    patched_css = transform_css(fixture_css)
    assert ".virtual-stick-hint" not in patched_css
    assert ".virtual-stick-caption" in patched_css
    print(
        "Self-test passed: faster 300 km/h acceleration, stronger no-input air drag, "
        "unchanged hard speed cap, arrow-only joystick markings, no keyboard letters on controls, "
        "and idempotency."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Tune drone flight feel and clean virtual joystick markings.")
    parser.add_argument("--self-test", action="store_true", help="Run isolated self-tests.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing files.")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    frontend = Path.cwd()
    if not (frontend / "package.json").is_file() or not (frontend / "src" / "App.tsx").is_file():
        print("Error: run this script from the frontend directory (with package.json and src/App.tsx).", file=sys.stderr)
        return 2

    app_path = frontend / "src" / "App.tsx"
    css_path = frontend / "src" / "style.css"
    if not css_path.is_file():
        print(f"Error: required stylesheet not found: {css_path}", file=sys.stderr)
        return 2

    app_original = app_path.read_text(encoding="utf-8")
    css_original = css_path.read_text(encoding="utf-8")
    try:
        app_updated = transform_app(app_original)
        css_updated = transform_css(css_original)
    except ValueError as exc:
        print(f"Preflight failed: {exc}\nNo files were written. Confirm that V17 is installed.", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend.resolve()}")
    print(f"Target: {app_path.resolve()}")
    print(f"- App.tsx: {'already installed' if app_updated == app_original else 'flight physics tuned + clean joystick controls'}")
    print(f"- style.css: {'already installed' if css_updated == css_original else 'removed joystick keyboard hint line'}")
    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    changed = [(app_path, app_original, app_updated), (css_path, css_original, css_updated)]
    backups: list[tuple[Path, Path]] = []
    try:
        for path, original, updated in changed:
            if updated == original:
                continue
            backup = path.with_name(f"{path.name}.bak-drone-flight-feel-v18-{stamp}")
            backup.write_text(original, encoding="utf-8")
            backups.append((path, backup))
            path.write_text(updated, encoding="utf-8")
            print(f"Updated: {path.relative_to(frontend)} (backup: {backup.name})")
    except Exception:
        for path, backup in reversed(backups):
            try:
                if backup.exists():
                    path.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
            except Exception:
                pass
        raise

    print("Drone: 36 m/s² acceleration, 0.0032 quadratic air drag, unchanged 300 km/h hard cap.")
    print("Joysticks: MOVE and YAW / ALTITUDE captions with arrow-only directions; keyboard legends removed.")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
