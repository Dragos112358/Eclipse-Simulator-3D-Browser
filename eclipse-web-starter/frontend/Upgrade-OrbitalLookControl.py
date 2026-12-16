#!/usr/bin/env python3
"""Add mouse-controlled orbital look while keeping the drone nadir-aligned.

Run from the WSL frontend directory:
    python3 Upgrade-OrbitalLookControl.py

Restore the App.tsx backup created by this upgrade:
    python3 Upgrade-OrbitalLookControl.py --restore
"""
from __future__ import annotations

import argparse
import codecs
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

REQUIRED_MARKER = "CAMERA_ORBIT_DYNAMICS_V2"
PATCH_MARKER = "ORBITAL_MOUSE_LOOK_NADIR_V1"
BACKUP_DIR = ".orbital-look-control-backups"


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def locate_frontend(requested: str | None) -> Path:
    candidates: list[Path] = []
    if requested:
        candidates.append(Path(requested).expanduser())
    script_dir = Path(__file__).resolve().parent
    cwd = Path.cwd()
    candidates.extend((cwd, cwd / "frontend", script_dir, script_dir / "frontend"))
    checked: list[str] = []
    for candidate in candidates:
        resolved = candidate.resolve()
        checked.append(str(resolved))
        if (resolved / "src" / "App.tsx").is_file():
            return resolved
    fail(
        "Nu gasesc src/App.tsx. Ruleaza din frontend sau da --frontend /cale/frontend.\n"
        + "Cai verificate:\n  - " + "\n  - ".join(checked)
    )


def replace_once(source: str, pattern: str, replacement: str, description: str, flags: int = 0) -> str:
    updated, count = re.subn(pattern, replacement, source, count=1, flags=flags)
    if count != 1:
        fail(f"Nu am gasit exact o potrivire pentru '{description}' (gasite: {count}). Niciun fisier nu a fost modificat.")
    return updated


def replace_literal_once(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(f"Nu am gasit exact o aparitie pentru '{description}' (gasite: {count}). Niciun fisier nu a fost modificat.")
    return source.replace(old, new, 1)


def apply_patch(source: str) -> str:
    if PATCH_MARKER in source:
        fail("Controlul orbital cu mouse-ul este deja instalat. Nu am modificat nimic.")
    if REQUIRED_MARKER not in source:
        fail(
            "Nu gasesc CAMERA_ORBIT_DYNAMICS_V2. Ruleaza acest patch peste App.tsx dupa "
            "Upgrade-CameraOrbitalDynamics.py, nu peste versiunea initiala."
        )

    # Persist independent look yaw/pitch inside the active orbital session.
    source = replace_once(
        source,
        r"(type\s+OrbitalMotion\s*=\s*\{.*?\n\s*elapsedSeconds:\s*number;)",
        lambda m: m.group(1) + "\n  // User-controlled yaw and camera pitch; orbit trajectory is not affected.\n"
                  "  lookYawOffsetRad: number;\n  lookPitchRad: number;",
        "OrbitalMotion type",
        flags=re.DOTALL,
    )

    source = replace_literal_once(
        source,
        "        elapsedSeconds: 0,\n        returnPose,",
        "        elapsedSeconds: 0,\n        lookYawOffsetRad: 0,\n        lookPitchRad: CesiumMath.toRadians(-80),\n        returnPose,",
        "orbital motion initialization",
    )

    # Consume the existing left-mouse drag deltas in orbit mode. Horizontal drag
    # yaws the craft around local up; vertical drag tilts only the camera gimbal.
    # The aircraft's pitch/roll remain zero in its local ENU frame, so its belly
    # always points toward the Earth's centre.
    old_tracking = """            state.heading = (Math.atan2(state.velocityEast, state.velocityNorth) + Math.PI * 2) % (Math.PI * 2);
            state.pitch = Math.atan2(state.velocityUp, Math.hypot(state.velocityEast, state.velocityNorth));"""
    new_tracking = """            const orbitalTrackHeading = Math.atan2(state.velocityEast, state.velocityNorth);
            if (dronePointerRef.current.active) {
              orbitalMotion.lookYawOffsetRad += dronePointerRef.current.dx * 0.0025;
              orbitalMotion.lookPitchRad = clamp(
                orbitalMotion.lookPitchRad - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY,
                CesiumMath.toRadians(-89),
                CesiumMath.toRadians(89),
              );
              dronePointerRef.current.dx = 0;
              dronePointerRef.current.dy = 0;
            }
            state.heading = ((orbitalTrackHeading + orbitalMotion.lookYawOffsetRad) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
            // Camera-only pitch. The model matrix below is still built with
            // zero pitch and roll, preserving the permanent belly-to-Earth attitude.
            state.pitch = orbitalMotion.lookPitchRad;"""
    source = replace_literal_once(source, old_tracking, new_tracking, "orbital track heading / pitch calculation")

    # Place the orbital camera close to the vehicle and point it using the
    # mouse-controlled heading/pitch. Start at -80 degrees (toward Earth); the
    # mouse may look all the way to either horizon/zenith without changing orbit.
    camera_pattern = (
        r"          \} else if \(cameraModeRef\.current === 'leo' \|\| cameraModeRef\.current === 'geo'\) \{\n"
        r".*?"
        r"(?=          \} else \{\n            // Satellite / nadir view)"
    )
    camera_replacement = """          } else if (cameraModeRef.current === 'leo' || cameraModeRef.current === 'geo') {
            // Orbital look: the drone stays nadir-aligned; mouse drag controls its
            // yaw around local up and the independent camera pitch/gimbal.
            const orbitalLookPitch = clamp(
              state.pitch,
              CesiumMath.toRadians(-89),
              CesiumMath.toRadians(89),
            );
            const orbitalLookCos = Math.cos(orbitalLookPitch);
            const orbitalLookSin = Math.sin(orbitalLookPitch);
            cameraOffsetEnu = new Cartesian3(
              -Math.sin(state.heading) * 2.5,
              -Math.cos(state.heading) * 2.5,
              1.8,
            );
            directionEnu = new Cartesian3(
              Math.sin(state.heading) * orbitalLookCos,
              Math.cos(state.heading) * orbitalLookCos,
              orbitalLookSin,
            );
            upEnu = new Cartesian3(
              -Math.sin(state.heading) * orbitalLookSin,
              -Math.cos(state.heading) * orbitalLookSin,
              orbitalLookCos,
            );
"""
    source = replace_once(source, camera_pattern, camera_replacement, "LEO/GEO camera branch", flags=re.DOTALL)

    # Give a visible reminder of the controls in LEO and GEO.
    source = replace_literal_once(
        source,
        "        {cameraMode === 'overhead' ? (",
        "        {cameraMode === 'leo' || cameraMode === 'geo' ? (\n"
        "          <>\n"
        "            <span>DRAG MOUSE · YAW / LOOK</span>\n"
        "            <span>DRONE ATTITUDE · BELLY TO EARTH</span>\n"
        "            <span>DEFAULT VIEW · NADIR</span>\n"
        "          </>\n"
        "        ) : cameraMode === 'overhead' ? (",
        "bottom-hints camera-mode condition",
    )

    source = source.replace("type CameraMode =", f"// {PATCH_MARKER}\ntype CameraMode =", 1)
    return source


def restore(frontend: Path) -> None:
    root = frontend / BACKUP_DIR
    if not root.is_dir():
        fail(f"Nu exista backup in {root}.")
    backups = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name)
    if not backups:
        fail("Nu exista backupuri pentru acest upgrade.")
    backup = backups[-1] / "App.tsx"
    if not backup.is_file():
        fail(f"Backup incomplet: {backup}")
    shutil.copy2(backup, frontend / "src" / "App.tsx")
    print(f"RESTORED: {backup}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mouse look for LEO/GEO while keeping the drone belly-down toward Earth.")
    parser.add_argument("--frontend", help="Frontend folder; defaults to this script's folder or current directory.")
    parser.add_argument("--restore", action="store_true", help="Restore App.tsx from this upgrade's latest backup.")
    args = parser.parse_args()

    frontend = locate_frontend(args.frontend)
    app_path = frontend / "src" / "App.tsx"
    raw = app_path.read_bytes()
    had_bom = raw.startswith(codecs.BOM_UTF8)
    try:
        source = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        fail(f"App.tsx nu este UTF-8: {exc}")

    if args.restore:
        restore(frontend)
        return

    patched = apply_patch(source)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = frontend / BACKUP_DIR / stamp
    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(app_path, backup / "App.tsx")
    try:
        data = patched.encode("utf-8")
        if had_bom:
            data = codecs.BOM_UTF8 + data
        app_path.write_bytes(data)
    except Exception:
        shutil.copy2(backup / "App.tsx", app_path)
        raise

    print("SUCCESS: orbital mouse-look installed.")
    print("LEO/GEO: left mouse drag controls yaw and look direction; default look is toward Earth.")
    print("The drone body remains level in its local orbital frame: no pitch/roll, belly always toward Earth.")
    print(f"Backup: {backup}")
    print("Run: npm run build && npm run dev")
    print("Undo: python3 Upgrade-OrbitalLookControl.py --restore")


if __name__ == "__main__":
    main()
