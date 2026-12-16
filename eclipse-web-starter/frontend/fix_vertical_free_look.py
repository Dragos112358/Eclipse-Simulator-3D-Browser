#!/usr/bin/env python3
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path


OLD_PITCH_LINE = "            state.pitch = clamp(state.pitch - dronePointerRef.current.dy * 0.0018, -1.15, 1.15);"
NEW_PITCH_LINE = "            state.pitch = clamp(state.pitch - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY, DRONE_LOOK_PITCH_MIN_RAD, DRONE_LOOK_PITCH_MAX_RAD);"
OLD_MIN_CAMERA = "              CesiumMath.toRadians(-75),"
OLD_MAX_CAMERA = "              CesiumMath.toRadians(35),"
NEW_MIN_CAMERA = "              CesiumMath.toRadians(GROUND_CAMERA_MIN_PITCH_DEG),"
NEW_MAX_CAMERA = "              CesiumMath.toRadians(GROUND_CAMERA_MAX_PITCH_DEG),"
OLD_SUN_MIN = "        -1.15,"
OLD_SUN_MAX = "        1.15,"
NEW_SUN_MIN = "        DRONE_LOOK_PITCH_MIN_RAD,"
NEW_SUN_MAX = "        DRONE_LOOK_PITCH_MAX_RAD,"

CONSTANT_ANCHOR = "const GROUND_CAMERA_PITCH_DEG = -12;"
NEW_CONSTANTS = """const GROUND_CAMERA_PITCH_DEG = -12;
// Free-look elevation limits relative to the local horizon. Positive is skyward.
const GROUND_CAMERA_MIN_PITCH_DEG = -85;
const GROUND_CAMERA_MAX_PITCH_DEG = 89;
// Mouse-look sensitivity in radians per pixel. A larger value makes vertical
// inspection easier without translating the drone or changing optical FOV.
const DRONE_LOOK_PITCH_SENSITIVITY = 0.0035;
const DRONE_LOOK_PITCH_MIN_RAD = -1.35;
const DRONE_LOOK_PITCH_MAX_RAD = 1.76;"""


def fail(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr)
    raise SystemExit(1)


def find_app_file() -> Path:
    bases = [Path.cwd(), Path(__file__).resolve().parent, *Path.cwd().parents]
    for base in bases:
        for path in (
            base / "src" / "App.tsx",
            base / "frontend" / "src" / "App.tsx",
            base / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
        ):
            if path.is_file():
                return path.resolve()
    fail("Nu gasesc frontend/src/App.tsx. Copiaza installer-ul in frontend/ si ruleaza-l de acolo.")


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(
            f"Nu pot identifica fragmentul '{label}' (aparitii gasite: {count}). "
            "Nu am modificat niciun fisier. Actualizeaza local repository-ul sau trimite-mi noua eroare."
        )
    return source.replace(old, new, 1)


def main() -> None:
    app_path = find_app_file()
    source = app_path.read_text(encoding="utf-8")

    # Idempotence: do not reapply or create another backup unnecessarily.
    if (
        "const GROUND_CAMERA_MAX_PITCH_DEG = 89;" in source
        and "DRONE_LOOK_PITCH_SENSITIVITY = 0.0035" in source
        and NEW_PITCH_LINE in source
        and NEW_MAX_CAMERA in source
    ):
        print("[OK] Vertical free-look limits are already installed.")
        return

    # Validate all anchors before constructing or writing any change.
    anchors = (
        (CONSTANT_ANCHOR, "ground camera pitch constant"),
        (OLD_PITCH_LINE, "mouse vertical pitch sensitivity/clamp"),
        (OLD_MIN_CAMERA, "minimum camera look angle"),
        (OLD_MAX_CAMERA, "maximum camera look angle"),
        (OLD_SUN_MIN, "Sun auto-aim lower pitch clamp"),
        (OLD_SUN_MAX, "Sun auto-aim upper pitch clamp"),
    )
    for old, label in anchors:
        if source.count(old) != 1:
            fail(f"Nu pot identifica exact '{label}' (aparitii gasite: {source.count(old)}).")

    updated = source
    updated = replace_exact(updated, CONSTANT_ANCHOR, NEW_CONSTANTS, "ground camera pitch constants")
    updated = replace_exact(updated, OLD_PITCH_LINE, NEW_PITCH_LINE, "mouse vertical look")
    updated = replace_exact(updated, OLD_MIN_CAMERA, NEW_MIN_CAMERA, "minimum look angle")
    updated = replace_exact(updated, OLD_MAX_CAMERA, NEW_MAX_CAMERA, "maximum look angle")
    updated = replace_exact(updated, OLD_SUN_MIN, NEW_SUN_MIN, "Sun auto-aim lower clamp")
    updated = replace_exact(updated, OLD_SUN_MAX, NEW_SUN_MAX, "Sun auto-aim upper clamp")

    expected = (
        "const GROUND_CAMERA_MIN_PITCH_DEG = -85;",
        "const GROUND_CAMERA_MAX_PITCH_DEG = 89;",
        "const DRONE_LOOK_PITCH_SENSITIVITY = 0.0035;",
        NEW_PITCH_LINE,
        NEW_MIN_CAMERA,
        NEW_MAX_CAMERA,
        NEW_SUN_MIN,
        NEW_SUN_MAX,
    )
    missing = [item for item in expected if item not in updated]
    if missing:
        fail("Verificarea finala a patch-ului a esuat. Nu am scris fisierul.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = Path.home() / ".eclipse-simulator-backups" / f"vertical-free-look-{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(app_path, backup_dir / "App.tsx")

    temp_path = app_path.with_name("App.tsx.vertical-look.tmp")
    temp_path.write_text(updated, encoding="utf-8")
    temp_path.replace(app_path)

    print("[OK] Vertical mouse-look sensitivity increased to 0.0035 rad/pixel.")
    print("[OK] Camera can look up to 89 degrees above the horizon.")
    print("[OK] Camera can look down to 85 degrees below the horizon.")
    print("[OK] Sun auto-aim uses the expanded pitch range.")
    print("[OK] No changes to drone position, speed, FOV or celestial tracking.")
    print(f"[OK] Updated: {app_path}")
    print(f"[OK] Backup:  {backup_dir}")
    print()
    print("Next:")
    print(f"  cd {app_path.parent.parent}")
    print("  npm run build")


if __name__ == "__main__":
    main()
