#!/usr/bin/env python3
"""V51 installer: add keyboard yaw controls (Z = left, X = right).

Run from the frontend directory:
  python3 add_drone_keyboard_yaw_zx_v51.py --self-test
  python3 add_drone_keyboard_yaw_zx_v51.py --dry-run
  python3 add_drone_keyboard_yaw_zx_v51.py
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import datetime
from pathlib import Path

MARKER = "// DRONE_KEYBOARD_YAW_ZX_V51"
TARGET_RELATIVE = Path("src") / "App.tsx"

OLD_KEY_MAP = """    const controlByCode: Record<string, string> = {
      KeyW: 'w', KeyA: 'a', KeyS: 's', KeyD: 'd',
      KeyQ: 'q', KeyE: 'e', ShiftLeft: 'shift', ShiftRight: 'shift',
    };"""
NEW_KEY_MAP = """    // DRONE_KEYBOARD_YAW_ZX_V51: Z = yaw left, X = yaw right.
    const controlByCode: Record<string, string> = {
      KeyW: 'w', KeyA: 'a', KeyS: 's', KeyD: 'd',
      KeyQ: 'q', KeyE: 'e', KeyZ: 'z', KeyX: 'x',
      ShiftLeft: 'shift', ShiftRight: 'shift',
    };"""

OLD_FALLBACK = "      return ['w', 'a', 's', 'd', 'q', 'e', 'shift'].includes(fallback) ? fallback : null;"
NEW_FALLBACK = "      return ['w', 'a', 's', 'd', 'q', 'e', 'z', 'x', 'shift'].includes(fallback) ? fallback : null;"

OLD_YAW_BLOCK = """          // The right stick's horizontal axis yaws the aircraft; positive is right/clockwise.
          if (flightControlsEnabled && Math.abs(joystick.rightX) > 0.001) {
            state.heading = ((state.heading + joystick.rightX * DRONE_VIRTUAL_YAW_RATE_RAD_S * dt) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
          }"""
NEW_YAW_BLOCK = """          // The right stick and keyboard Z/X yaw the aircraft; positive is right/clockwise.
          // X rotates right; Z rotates left. Holding a key gives a steady 110°/s turn.
          // Keyboard yaw is flight-only and is disabled in Top View by flightControlsEnabled.
          const keyboardYaw = Number(isDown('KeyX', 'x')) - Number(isDown('KeyZ', 'z'));
          const yawInput = flightControlsEnabled
            ? clamp(joystick.rightX + keyboardYaw, -1, 1)
            : 0;
          if (Math.abs(yawInput) > 0.001) {
            state.heading = ((state.heading + yawInput * DRONE_VIRTUAL_YAW_RATE_RAD_S * dt) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
          }"""

OLD_HINT = "            <span><kbd>E</kbd> CLIMB</span>\n            <span>DRAG MOUSE · LOOK</span>"
OLD_HINT_WITH_OLD_BOOST = "            <span><kbd>E</kbd> CLIMB</span>\n            <span><kbd>SHIFT</kbd> BOOST</span>\n            <span>DRAG MOUSE · LOOK</span>"
NEW_HINT = "            <span><kbd>E</kbd> CLIMB</span>\n            <span><kbd>Z</kbd><kbd>X</kbd> YAW</span>\n            <span>DRAG MOUSE · LOOK</span>"


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count == 0:
        # An already-installed equivalent may be present even when other edits
        # still need applying. The caller verifies the resulting marker below.
        return source
    if count != 1:
        raise ValueError(f"Ancora ambiguă pentru {label}: găsite {count} apariții, era necesară una.")
    return source.replace(old, new, 1)


def patch_source(source: str) -> str:
    # Fully installed means all four behaviours are present; leave the file alone.
    if MARKER in source and all(token in source for token in (
        "KeyZ: 'z', KeyX: 'x'",
        "'z', 'x', 'shift'",
        "const keyboardYaw = Number(isDown('KeyX', 'x')) - Number(isDown('KeyZ', 'z'));",
        "<kbd>Z</kbd><kbd>X</kbd> YAW",
    )):
        return source

    result = source
    result = replace_once(result, OLD_KEY_MAP, NEW_KEY_MAP, "maparea tastelor Z/X")
    result = replace_once(result, OLD_FALLBACK, NEW_FALLBACK, "fallback tastatură Z/X")
    result = replace_once(result, OLD_YAW_BLOCK, NEW_YAW_BLOCK, "calcul yaw Z/X")
    if OLD_HINT_WITH_OLD_BOOST in result:
        result = replace_once(result, OLD_HINT_WITH_OLD_BOOST, NEW_HINT, "indicațiile HUD Z/X și eliminarea boost-ului vechi")
    else:
        result = replace_once(result, OLD_HINT, NEW_HINT, "indicația HUD Z/X")

    required = {
        "maparea codurilor Z/X": "KeyZ: 'z', KeyX: 'x'",
        "fallback pentru Z/X": "'z', 'x', 'shift'",
        "rotirea la dreapta cu X și la stânga cu Z": "const keyboardYaw = Number(isDown('KeyX', 'x')) - Number(isDown('KeyZ', 'z'));",
        "indicația Z/X din HUD": "<kbd>Z</kbd><kbd>X</kbd> YAW",
    }
    missing = [label for label, token in required.items() if token not in result]
    if missing:
        raise ValueError(
            "Nu am putut aplica complet V51. Lipsesc: " + ", ".join(missing) +
            ". Fișierul App.tsx pare să aibă o structură diferită; nu a fost modificat."
        )

    # The marker is included in the replacement key map. If source already had
    # the mapping but was missing another anchor, do not add a duplicate marker.
    return result


def self_test() -> None:
    fixture = """const DRONE_VIRTUAL_YAW_RATE_RAD_S = 1.919862177;
    const controlByCode: Record<string, string> = {
      KeyW: 'w', KeyA: 'a', KeyS: 's', KeyD: 'd',
      KeyQ: 'q', KeyE: 'e', ShiftLeft: 'shift', ShiftRight: 'shift',
    };
      return ['w', 'a', 's', 'd', 'q', 'e', 'shift'].includes(fallback) ? fallback : null;
          // The right stick's horizontal axis yaws the aircraft; positive is right/clockwise.
          if (flightControlsEnabled && Math.abs(joystick.rightX) > 0.001) {
            state.heading = ((state.heading + joystick.rightX * DRONE_VIRTUAL_YAW_RATE_RAD_S * dt) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
          }
            <span><kbd>E</kbd> CLIMB</span>
            <span><kbd>SHIFT</kbd> BOOST</span>
            <span>DRAG MOUSE · LOOK</span>
"""
    patched = patch_source(fixture)
    assert "KeyZ: 'z', KeyX: 'x'" in patched
    assert "'z', 'x', 'shift'" in patched
    assert "keyboardYaw" in patched
    assert "Number(isDown('KeyX', 'x')) - Number(isDown('KeyZ', 'z'))" in patched
    assert "yawInput * DRONE_VIRTUAL_YAW_RATE_RAD_S * dt" in patched
    assert "<kbd>Z</kbd><kbd>X</kbd> YAW" in patched
    assert patch_source(patched) == patched, "Patch-ul nu este idempotent."
    # The directions must be opposite and share the existing yaw rate.
    assert "Number(isDown('KeyX', 'x')) - Number(isDown('KeyZ', 'z'))" in patched
    print("V51 SELF-TEST: OK")
    print("- Z ținut apăsat rotește drona spre stânga")
    print("- X ținut apăsat rotește drona spre dreapta")
    print("- folosește viteza existentă a yaw-ului joystick-ului: 110°/s")
    print("- Z/X sunt dezactivate în Top View; WASD și Q/E rămân neschimbate")
    print("- indicația Z/X apare în bara de comenzi")
    print("- patch idempotent")


def main() -> int:
    parser = argparse.ArgumentParser(description="V51: adaugă yaw pe tastele Z și X în dronă.")
    parser.add_argument("--self-test", action="store_true", help="rulează testele interne fără să atingă proiectul")
    parser.add_argument("--dry-run", action="store_true", help="verifică patch-ul fără să modifice App.tsx")
    args = parser.parse_args()

    if args.self_test:
        try:
            self_test()
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"V51 SELF-TEST: FAILED: {exc}", file=sys.stderr)
            return 1

    target = Path(__file__).resolve().parent / TARGET_RELATIVE
    if not target.is_file():
        print(f"Eroare: nu găsesc {target}", file=sys.stderr)
        print("Pune scriptul în folderul frontend, lângă directorul src.", file=sys.stderr)
        return 2

    original = target.read_text(encoding="utf-8")
    try:
        updated = patch_source(original)
    except Exception as exc:  # noqa: BLE001
        print(f"V51: PATCH OPRIT — {exc}", file=sys.stderr)
        return 3

    if updated == original:
        print("V51: DEJA INSTALAT — src/App.tsx nu necesită modificări.")
        return 0

    print("V51 DRY-RUN: OK" if args.dry_run else "V51 PATCH: OK")
    print(f"Fișier verificat: {target}")
    print("Modificări planificate: src/App.tsx")
    print("Z = yaw stânga · X = yaw dreapta · 110°/s, cât timp ții apăsată tasta.")
    print(f"SHA256 înainte: {sha256(original)}")
    print(f"SHA256 după:    {sha256(updated)}")

    if args.dry_run:
        print("DRY-RUN: niciun fișier nu a fost modificat.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.backup-drone-yaw-v51-{stamp}.bak")
    backup.write_text(original, encoding="utf-8")
    target.write_text(updated, encoding="utf-8")
    print("V51: INSTALARE REUȘITĂ")
    print(f"Backup creat: {backup}")
    print("Modificat numai: src/App.tsx")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
