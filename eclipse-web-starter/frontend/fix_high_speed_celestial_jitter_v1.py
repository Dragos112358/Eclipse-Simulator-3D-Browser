#!/usr/bin/env python3
"""Patch high-speed celestial jitter in the Eclipse Simulator browser project.

Run from the frontend folder, with this script saved in that folder:
    python3 fix_high_speed_celestial_jitter_v1.py

The installer modifies only:
    frontend/src/App.tsx
    backend/app/celestial.py

It creates timestamped backups before writing either file.
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

APP_MARKER = "CELESTIAL_HIGH_SPEED_FRAME_SYNC_V1"
BACKEND_MARKER = "CELESTIAL_HIGH_SPEED_WINDOW_V1"


def replace_once(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Anchor mismatch for {description}: expected exactly 1 match, found {count}. "
            "No project files have been changed."
        )
    return source.replace(old, new, 1)


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def patch_app(source: str) -> str:
    if APP_MARKER in source:
        return source

    if "// CELESTIAL_SMOOTH_INTERPOLATION_V4" not in source:
        raise RuntimeError("App.tsx does not contain the expected V4 interpolation marker.")
    if "onCelestialPreRender = () => {" not in source:
        raise RuntimeError("App.tsx does not contain the expected celestial preRender handler.")
    if "current.dataSourceDisplay.update(current.clock.currentTime)" in source:
        raise RuntimeError("A DataSourceDisplay refresh already exists, but the V1 marker is missing; refusing to guess.")

    source = replace_once(
        source,
        "const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS = 1_200;",
        "const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS = 3_600;",
        "frontend ECEF sample-step fallback",
    )
    source = replace_once(
        source,
        "const CELESTIAL_ECEF_MAX_OFFSET_SECONDS = 3_600;",
        "const CELESTIAL_ECEF_MAX_OFFSET_SECONDS = 10_800;",
        "frontend maximum interpolation offset",
    )

    old_end = """        if ('far' in camera.frustum && typeof camera.frustum.far === 'number') {
          camera.frustum.far = farPlane;
        }
      };
      viewer.scene.preRender.addEventListener(onCelestialPreRender);"""
    new_end = """        if ('far' in camera.frustum && typeof camera.frustum.far === 'number') {
          camera.frustum.far = farPlane;
        }

        // CELESTIAL_HIGH_SPEED_FRAME_SYNC_V1
        // CallbackPositionProperty / CallbackProperty buffers were written above,
        // after Cesium's normal scene update. Refresh entity visualizers now,
        // while preRender still runs before the draw, so this frame consumes the
        // current Sun/Moon/planet positions instead of the previous frame's values.
        current.dataSourceDisplay.update(current.clock.currentTime);
      };
      viewer.scene.preRender.addEventListener(onCelestialPreRender);"""
    source = replace_once(source, old_end, new_end, "preRender entity-visualizer synchronization point")

    if source.count(APP_MARKER) != 1:
        raise RuntimeError("Frontend patch validation failed: frame-sync marker count is not 1.")
    return source


def patch_backend(source: str) -> str:
    if BACKEND_MARKER in source:
        return source

    if "# CELESTIAL_SMOOTH_INTERPOLATION_V4" not in source:
        raise RuntimeError("celestial.py does not contain the expected V4 interpolation marker.")

    source = replace_once(
        source,
        "# Seven equally spaced ECEF samples cover +/- 60 minutes around the requested instant.\n"
        "# Piecewise quintic Hermite interpolation gives continuous position, velocity and acceleration.\n"
        "POSITION_SAMPLE_STEP_SECONDS = 1_200.0\n"
        "POSITION_SAMPLE_OFFSETS_SECONDS = (-3_600.0, -2_400.0, -1_200.0, 0.0, 1_200.0, 2_400.0, 3_600.0)",
        "# Seven equally spaced ECEF samples cover +/- 3 hours around the requested instant.\n"
        "# A 1-hour grid widens the usable prediction window for high simulation rates.\n"
        "# Piecewise quintic Hermite interpolation gives continuous position, velocity and acceleration.\n"
        "# CELESTIAL_HIGH_SPEED_WINDOW_V1\n"
        "POSITION_SAMPLE_STEP_SECONDS = 3_600.0\n"
        "POSITION_SAMPLE_OFFSETS_SECONDS = (-10_800.0, -7_200.0, -3_600.0, 0.0, 3_600.0, 7_200.0, 10_800.0)",
        "backend sample window constants",
    )
    source = replace_once(
        source,
        """    \"\"\"Return apparent celestial data and five global ECEF interpolation points.

    Topocentric apparent alt/az, distances and angular sizes remain available for
    telescope information. For scene placement, each body additionally carries
    seven apparent ECEF positions at -3600, -2400, -1200, 0, +1200, +2400 and +3600 seconds.
    The frontend evaluates a piecewise quintic Hermite spline every frame, with
    C2-continuous position, velocity and acceleration across segment boundaries.
    \"\"\"""",
        """    \"\"\"Return apparent celestial data and seven global ECEF interpolation points.

    Topocentric apparent alt/az, distances and angular sizes remain available for
    telescope information. For scene placement, each body additionally carries
    seven apparent ECEF positions from -10800 through +10800 seconds, at 3600-second
    intervals. The frontend evaluates a piecewise quintic Hermite spline every
    frame, with C2-continuous position, velocity and acceleration across boundaries.
    \"\"\"""",
        "backend interpolation-window docstring",
    )
    source = replace_once(
        source,
        "        apparent = apparent_samples[2]",
        "        apparent = apparent_samples[3]",
        "central apparent sample index",
    )
    source = replace_once(
        source,
        "        # Adjacent +/- 30 minute samples supply backwards-compatible telemetry.\n"
        "        previous_apparent = apparent_samples[1]\n"
        "        next_apparent = apparent_samples[3]",
        "        # Adjacent +/- 1 hour samples supply centred telemetry derivatives.\n"
        "        previous_apparent = apparent_samples[2]\n"
        "        next_apparent = apparent_samples[4]",
        "telemetry sample indices",
    )
    source = replace_once(
        source,
        "    pole_previous = observe_saturn_pole(sample_times[1], observer_samples[1])\n"
        "    pole_current = observe_saturn_pole(sample_times[2], observer_samples[2])\n"
        "    pole_next = observe_saturn_pole(sample_times[3], observer_samples[3])",
        "    pole_previous = observe_saturn_pole(sample_times[2], observer_samples[2])\n"
        "    pole_current = observe_saturn_pole(sample_times[3], observer_samples[3])\n"
        "    pole_next = observe_saturn_pole(sample_times[4], observer_samples[4])",
        "Saturn pole sample indices",
    )

    required = [
        "POSITION_SAMPLE_STEP_SECONDS = 3_600.0",
        "POSITION_SAMPLE_OFFSETS_SECONDS = (-10_800.0, -7_200.0, -3_600.0, 0.0, 3_600.0, 7_200.0, 10_800.0)",
        "apparent = apparent_samples[3]",
        "previous_apparent = apparent_samples[2]",
        "next_apparent = apparent_samples[4]",
        "pole_previous = observe_saturn_pole(sample_times[2], observer_samples[2])",
        "pole_current = observe_saturn_pole(sample_times[3], observer_samples[3])",
        "pole_next = observe_saturn_pole(sample_times[4], observer_samples[4])",
    ]
    missing = [item for item in required if item not in source]
    if missing:
        raise RuntimeError(f"Backend patch validation failed; missing expected changes: {missing}")
    return source


def main() -> int:
    frontend_dir = Path(__file__).resolve().parent
    app_path = frontend_dir / "src" / "App.tsx"
    backend_path = frontend_dir.parent / "backend" / "app" / "celestial.py"

    if not app_path.is_file() or not backend_path.is_file():
        print("ERROR: Project files were not found.")
        print(f"Expected frontend file: {app_path}")
        print(f"Expected backend file:  {backend_path}")
        print("Save this installer in eclipse-web-starter/frontend and run it from there.")
        return 2

    app_original = app_path.read_text(encoding="utf-8")
    backend_original = backend_path.read_text(encoding="utf-8")

    app_done = APP_MARKER in app_original
    backend_done = BACKEND_MARKER in backend_original
    if app_done and backend_done:
        print("Patch V1 is already installed in both files. No changes made.")
        return 0
    if app_done != backend_done:
        print("ERROR: A partial V1 patch was detected. No files were changed.")
        print(f"Frontend marker present: {app_done}; backend marker present: {backend_done}")
        return 3

    try:
        app_patched = patch_app(app_original)
        backend_patched = patch_backend(backend_original)
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 4

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    app_backup = app_path.with_name(f"App.tsx.bak.high_speed_celestial_v1_{timestamp}")
    backend_backup = backend_path.with_name(f"celestial.py.bak.high_speed_celestial_v1_{timestamp}")

    try:
        app_backup.write_text(app_original, encoding="utf-8")
        backend_backup.write_text(backend_original, encoding="utf-8")
        atomic_write(app_path, app_patched)
        atomic_write(backend_path, backend_patched)
    except Exception as exc:
        # Restore originals if either atomic write fails after backups were created.
        try:
            if app_backup.exists():
                atomic_write(app_path, app_original)
            if backend_backup.exists():
                atomic_write(backend_path, backend_original)
        except Exception as restore_exc:
            print(f"ERROR: {exc}; automatic restore also failed: {restore_exc}")
            return 5
        print(f"ERROR: Could not write patch; original files restored: {exc}")
        return 5

    print("SUCCESS: High-speed celestial jitter patch V1 installed.")
    print("Modified:")
    print(f"  {app_path}")
    print(f"  {backend_path}")
    print("Backups:")
    print(f"  {app_backup}")
    print(f"  {backend_backup}")
    print("Changes:")
    print("  1. Refreshes Cesium entity visualizers in preRender after writing this frame's celestial buffers.")
    print("  2. Expands the ECEF interpolation window to +/- 10,800 simulated seconds (3 hours).")
    print("  3. Uses the true centre sample for ephemeris telemetry and Saturn pole orientation.")
    print("Next: restart the Python backend, then run npm run build and npm run dev in the frontend.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
