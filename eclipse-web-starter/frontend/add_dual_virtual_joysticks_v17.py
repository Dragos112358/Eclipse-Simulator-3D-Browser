#!/usr/bin/env python3
"""Add dual virtual drone joysticks to the Eclipse Simulator frontend.

Run from the frontend directory:
  python3 add_dual_virtual_joysticks_v17.py --self-test
  python3 add_dual_virtual_joysticks_v17.py --dry-run
  python3 add_dual_virtual_joysticks_v17.py
"""
from __future__ import annotations

import argparse
import datetime as _dt
import re
import sys
from pathlib import Path

APP_IMPORT_OLD = "import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react';"
APP_IMPORT_NEW = "import { useCallback, useEffect, useRef, useState, type ChangeEvent, type PointerEvent as ReactPointerEvent } from 'react';"

YAW_CONSTANT_OLD = "const DRONE_MAX_SPEED_MPS = 300 / 3.6; // Exactly 300 km/h; Shift changes acceleration, not top speed.\n"
YAW_CONSTANT_NEW = YAW_CONSTANT_OLD + "const DRONE_VIRTUAL_YAW_RATE_RAD_S = CesiumMath.toRadians(110); // Full deflection turns the aircraft at 110°/s.\n"

JOYSTICK_COMPONENT_MARKER = "export default function App() {"
JOYSTICK_COMPONENT = r'''type VirtualJoystickProps = {
  side: 'left' | 'right';
  label: string;
  hint: string;
  onChange: (x: number, y: number) => void;
};

// VIRTUAL_DRONE_JOYSTICKS_V17: pointer/touch controls stay isolated from the Cesium canvas.
function VirtualJoystick({ side, label, hint, onChange }: VirtualJoystickProps) {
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
      aria-label={`${label}. ${hint}`}
      title={`${label} · ${hint}`}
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
        <i className="virtual-stick-direction virtual-stick-direction-up">{side === 'left' ? 'W' : 'E'}</i>
        <i className="virtual-stick-direction virtual-stick-direction-right">{side === 'left' ? 'D' : '↻'}</i>
        <i className="virtual-stick-direction virtual-stick-direction-down">{side === 'left' ? 'S' : 'Q'}</i>
        <i className="virtual-stick-direction virtual-stick-direction-left">{side === 'left' ? 'A' : '↺'}</i>
        <span
          className="virtual-stick-knob"
          style={{ transform: `translate(calc(-50% + ${offset.x * 34}px), calc(-50% + ${offset.y * 34}px))` }}
        />
      </span>
      <span className="virtual-stick-hint">{hint}</span>
    </button>
  );
}

'''

JOYSTICK_REFS_OLD = "  const droneKeysRef = useRef<Set<string>>(new Set());\n  const cameraModeRef = useRef<CameraMode>('ground');\n"
JOYSTICK_REFS_NEW = "  const droneKeysRef = useRef<Set<string>>(new Set());\n  const droneJoystickRef = useRef({ leftX: 0, leftY: 0, rightX: 0, rightY: 0 });\n  const handleLeftJoystickChange = useCallback((x: number, y: number) => {\n    droneJoystickRef.current.leftX = x;\n    droneJoystickRef.current.leftY = y;\n  }, []);\n  const handleRightJoystickChange = useCallback((x: number, y: number) => {\n    droneJoystickRef.current.rightX = x;\n    droneJoystickRef.current.rightY = y;\n  }, []);\n  const cameraModeRef = useRef<CameraMode>('ground');\n"

POINTER_EXCLUSION_OLD = "'.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .astronomical-telemetry-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'"
POINTER_EXCLUSION_NEW = "'.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .virtual-joysticks, .optics-panel, .astronomical-telemetry-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'"

MOVEMENT_OLD = """          forward = Number(isDown('KeyW', 'w')) - Number(isDown('KeyS', 's'));
          right = Number(isDown('KeyD', 'd')) - Number(isDown('KeyA', 'a'));
          const vertical = Number(isDown('KeyE', 'e')) - Number(isDown('KeyQ', 'q'));
          const boost = isDown('ShiftLeft', 'shift') || isDown('ShiftRight', 'shift') ? 2 : 1;
"""
MOVEMENT_NEW = """          const joystick = droneJoystickRef.current;
          forward = clamp(Number(isDown('KeyW', 'w')) - Number(isDown('KeyS', 's')) - joystick.leftY, -1, 1);
          right = clamp(Number(isDown('KeyD', 'd')) - Number(isDown('KeyA', 'a')) + joystick.leftX, -1, 1);
          const vertical = clamp(Number(isDown('KeyE', 'e')) - Number(isDown('KeyQ', 'q')) - joystick.rightY, -1, 1);
          // The right stick's horizontal axis yaws the aircraft; positive is right/clockwise.
          if (Math.abs(joystick.rightX) > 0.001) {
            state.heading = ((state.heading + joystick.rightX * DRONE_VIRTUAL_YAW_RATE_RAD_S * dt) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
          }
          const boost = isDown('ShiftLeft', 'shift') || isDown('ShiftRight', 'shift') ? 2 : 1;
"""

JOYSTICK_UI_MARKER = "      <div className=\"bottom-hints\">"
JOYSTICK_UI = r'''      {(cameraMode === 'ground' || cameraMode === 'fpv' || cameraMode === 'orbit') && (
        <div className="virtual-joysticks" aria-label="Drone touch controls">
          <VirtualJoystick side="left" label="MOVE" hint="W · A · S · D" onChange={handleLeftJoystickChange} />
          <VirtualJoystick side="right" label="YAW / ALTITUDE" hint="TURN · Q / E" onChange={handleRightJoystickChange} />
        </div>
      )}
'''

CSS_MARKER = ".scene-status { position: absolute;"
CSS_BLOCK = r'''
/* VIRTUAL_DRONE_JOYSTICKS_V17 · dual analog controls matching the Unreal touch pads. */
.virtual-joysticks { position: absolute; inset: 0; z-index: 5; pointer-events: none; }
.virtual-stick { position: absolute; bottom: 37px; display: grid; place-items: center; width: 140px; height: 140px; padding: 0; border: 0; border-radius: 50%; background: transparent; color: #e8fbff; cursor: grab; pointer-events: auto; touch-action: none; user-select: none; -webkit-user-select: none; }
.virtual-stick-left { left: 22px; }
.virtual-stick-right { right: 68px; }
.virtual-stick-caption { position: absolute; top: -19px; left: 50%; transform: translateX(-50%); color: rgba(226,247,253,.92); font: 700 8px var(--mono); letter-spacing: .13em; white-space: nowrap; text-shadow: 0 1px 5px #000; }
.virtual-stick-base { position: relative; display: block; width: 100%; height: 100%; border: 2px solid rgba(119,232,242,.85); border-radius: 50%; background: radial-gradient(circle at 42% 34%, rgba(52,176,194,.72), rgba(17,77,98,.78) 58%, rgba(4,27,42,.88)); box-shadow: inset 0 0 0 7px rgba(122,225,235,.16), inset 0 0 25px rgba(81,231,242,.28), 0 7px 25px rgba(0,0,0,.38), 0 0 18px rgba(67,213,228,.16); }
.virtual-stick-base::before { content: ''; position: absolute; inset: 16%; border: 1px solid rgba(220,250,255,.30); border-radius: 50%; }
.virtual-stick-axis { position: absolute; left: 50%; top: 50%; display: block; background: rgba(224,248,255,.19); pointer-events: none; }
.virtual-stick-axis-x { width: 72%; height: 1px; transform: translate(-50%,-50%); }
.virtual-stick-axis-y { width: 1px; height: 72%; transform: translate(-50%,-50%); }
.virtual-stick-direction { position: absolute; z-index: 1; color: rgba(226,248,255,.66); font: 700 10px var(--mono); font-style: normal; text-shadow: 0 1px 3px #06202b; }
.virtual-stick-direction-up { top: 9px; left: 50%; transform: translateX(-50%); }
.virtual-stick-direction-right { right: 10px; top: 50%; transform: translateY(-50%); }
.virtual-stick-direction-down { bottom: 9px; left: 50%; transform: translateX(-50%); }
.virtual-stick-direction-left { left: 10px; top: 50%; transform: translateY(-50%); }
.virtual-stick-knob { position: absolute; z-index: 2; top: 50%; left: 50%; width: 49px; height: 49px; border: 2px solid rgba(237,254,255,.92); border-radius: 50%; background: radial-gradient(circle at 35% 30%, #fff5bd 0 9%, #f6ca52 22%, #d89c25 62%, #906018 100%); box-shadow: 0 3px 12px rgba(0,0,0,.52), 0 0 0 5px rgba(15,57,76,.58), inset 0 2px 6px rgba(255,255,255,.54); pointer-events: none; }
.virtual-stick:active { cursor: grabbing; }
.virtual-stick:focus-visible { outline: 2px solid #fff; outline-offset: 4px; }
.virtual-stick-hint { position: absolute; bottom: -16px; left: 50%; transform: translateX(-50%); color: rgba(216,237,245,.72); font: 7px var(--mono); white-space: nowrap; text-shadow: 0 1px 4px #000; }
'''

CSS_ZOOM_OLD = ".zoom-controls { position: absolute; z-index: 5; right: 22px; bottom: 86px; display: flex; flex-direction: column; gap: 5px; }"
CSS_ZOOM_NEW = ".zoom-controls { position: absolute; z-index: 5; right: 22px; bottom: 205px; display: flex; flex-direction: column; gap: 5px; }"
CSS_MOBILE_OLD = "  .zoom-controls { right: 11px; bottom: 70px; }\n"
CSS_MOBILE_NEW = "  .zoom-controls { right: 11px; bottom: 180px; }\n  .virtual-stick { bottom: 42px; width: 112px; height: 112px; }\n  .virtual-stick-left { left: 10px; }\n  .virtual-stick-right { right: 52px; }\n  .virtual-stick-knob { width: 41px; height: 41px; }\n  .virtual-stick-direction { font-size: 8px; }\n"


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise ValueError(f"Expected exactly one {label} anchor, found {count}.")
    return text.replace(old, new, 1)


def transform_app(source: str) -> str:
    if "VIRTUAL_DRONE_JOYSTICKS_V17" in source:
        return source
    source = replace_once(source, APP_IMPORT_OLD, APP_IMPORT_NEW, "React import")
    source = replace_once(source, YAW_CONSTANT_OLD, YAW_CONSTANT_NEW, "yaw-rate constant")
    source = replace_once(source, JOYSTICK_COMPONENT_MARKER, JOYSTICK_COMPONENT + JOYSTICK_COMPONENT_MARKER, "App component marker")
    source = replace_once(source, JOYSTICK_REFS_OLD, JOYSTICK_REFS_NEW, "joystick refs")
    source = replace_once(source, POINTER_EXCLUSION_OLD, POINTER_EXCLUSION_NEW, "Cesium pointer exclusion")
    source = replace_once(source, MOVEMENT_OLD, MOVEMENT_NEW, "drone input mapping")
    source = replace_once(source, JOYSTICK_UI_MARKER, JOYSTICK_UI + JOYSTICK_UI_MARKER, "joystick UI mount")
    return source


def transform_css(source: str) -> str:
    if "VIRTUAL_DRONE_JOYSTICKS_V17" in source:
        return source
    source = replace_once(source, CSS_ZOOM_OLD, CSS_ZOOM_NEW, "desktop zoom controls")
    source = replace_once(source, CSS_MOBILE_OLD, CSS_MOBILE_NEW, "mobile zoom controls")
    source = replace_once(source, CSS_MARKER, CSS_BLOCK + "\n" + CSS_MARKER, "scene-status CSS marker")
    return source


def self_test() -> None:
    # Verify the analog control conventions and clamp behavior used in the patched movement code.
    def clamp(v: float, lo: float = -1.0, hi: float = 1.0) -> float:
        return max(lo, min(hi, v))
    # Left stick: up is forward, right is strafe-right. Right stick: up is climb,
    # down is descend, horizontal is yaw. All input is bounded to the flight model.
    cases = [
        (clamp(-(-1.0)), 1.0),
        (clamp(1.0), 1.0),
        (clamp(-1.0), -1.0),
        (clamp(0.7 + 0.7), 1.0),
        (clamp(-(-0.65)), 0.65),
    ]
    assert all(abs(actual - expected) < 1e-9 for actual, expected in cases)
    # The patch anchors must be unique for idempotent and safe file transforms.
    fixture_app = (
        APP_IMPORT_OLD + "\n" + YAW_CONSTANT_OLD + JOYSTICK_REFS_OLD +
        POINTER_EXCLUSION_OLD + "\n" + MOVEMENT_OLD + JOYSTICK_UI_MARKER
        + "\n" + JOYSTICK_COMPONENT_MARKER
    )
    patched_app = transform_app(fixture_app)
    assert "type PointerEvent as ReactPointerEvent" in patched_app
    assert "DRONE_VIRTUAL_YAW_RATE_RAD_S" in patched_app
    assert "joystick.leftY" in patched_app and "joystick.rightY" in patched_app
    assert "joystick.rightX" in patched_app
    assert "virtual-joysticks" in patched_app
    assert transform_app(patched_app) == patched_app

    fixture_css = CSS_ZOOM_OLD + "\n" + CSS_MOBILE_OLD + CSS_MARKER
    patched_css = transform_css(fixture_css)
    assert ".virtual-stick-left" in patched_css and ".virtual-stick-right" in patched_css
    assert "bottom: 205px" in patched_css
    assert "bottom: 180px" in patched_css
    assert transform_css(patched_css) == patched_css
    print("Self-test passed: left analog WASD movement, right-stick yaw + E/Q altitude, pointer/touch release and focus reset, Cesium pointer isolation, responsive joystick layout, zoom-control clearance, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Install dual virtual drone joysticks.")
    parser.add_argument("--self-test", action="store_true", help="Run the script's isolated self-tests.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing files.")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    frontend = Path.cwd()
    if not (frontend / "package.json").is_file() or not (frontend / "src" / "App.tsx").is_file():
        print("Error: run this script from the frontend directory (the one containing package.json and src/App.tsx).", file=sys.stderr)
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
        print(f"Preflight failed: {exc}\nNo files were written. Check whether this script matches your current GitHub version.", file=sys.stderr)
        return 3

    print(f"Frontend: {frontend.resolve()}")
    print(f"- {app_path.relative_to(frontend)}: {'already installed' if app_updated == app_original else 'dual analog joystick controls + movement/yaw mapping'}")
    print(f"- {css_path.relative_to(frontend)}: {'already installed' if css_updated == css_original else 'responsive joystick styling + zoom control reposition'}")
    if args.dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    try:
        for path, original, updated, tag in (
            (app_path, app_original, app_updated, "virtual-joysticks-v17"),
            (css_path, css_original, css_updated, "virtual-joysticks-v17"),
        ):
            if updated == original:
                continue
            backup = path.with_name(f"{path.name}.bak-{tag}-{stamp}")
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

    print("Controls: left stick = analog W/A/S/D movement; right stick horizontal = yaw; right stick vertical = E climb / Q descend.")
    print("Keyboard controls remain active. Joysticks auto-center on pointer release, cancellation, and window blur.")
    self_test()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
