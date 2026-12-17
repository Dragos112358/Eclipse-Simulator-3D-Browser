#!/usr/bin/env python3
"""Fix celestial lock camera aiming in the local Cesium frontend.

Run from eclipse-web-starter/frontend:
    python3 lock_celestial_camera_aim_v2.py

This patch keeps the existing DE440 optics lock and adds a frame-by-frame,
ECEF-based camera aim so the Cesium camera actually points at the selected body.
Only src/App.tsx is modified; a timestamped backup is created first.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

MARKER = "// CELESTIAL_LOCK_AIM_ECEF_V2"

# This block runs after the drone camera pose is written in the fixed ENU anchor
# frame. It re-aims the camera from its actual world position to the selected
# body's interpolated ECEF position, then rebuilds a stable orthonormal camera basis.
CAMERA_POSE_ANCHOR = """          Cartesian3.cross(current.camera.direction, current.camera.up, current.camera.right);
          Cartesian3.normalize(current.camera.right, current.camera.right);
"""

CAMERA_AIM_BLOCK = """          // CELESTIAL_LOCK_AIM_ECEF_V2
          // Aim from the camera's actual ECEF position at the selected body's live ECEF
          // position. This is intentionally done after the drone pose is written, so it
          // wins over the normal chase-camera orientation on every Cesium frame.
          if (opticsModeRef.current) {
            const lockedTargetEcef = celestialTargetsEcef[opticsTargetRef.current];
            const activeAnchorTransform = cameraAnchorTransformRef.current;
            if (lockedTargetEcef && activeAnchorTransform && anchorInverse) {
              const cameraWorldPosition = Matrix4.multiplyByPoint(
                activeAnchorTransform,
                current.camera.position,
                new Cartesian3(),
              );
              const directionWorld = Cartesian3.subtract(
                lockedTargetEcef,
                cameraWorldPosition,
                new Cartesian3(),
              );
              const directionLength = Cartesian3.magnitude(directionWorld);
              if (Number.isFinite(directionLength) && directionLength > 1) {
                Cartesian3.divideByScalar(directionWorld, directionLength, directionWorld);
                const directionAnchor = Matrix4.multiplyByPointAsVector(
                  anchorInverse,
                  directionWorld,
                  new Cartesian3(),
                );
                Cartesian3.normalize(directionAnchor, current.camera.direction);

                // Keep the previous roll when possible, but remove any component
                // parallel to the new view direction. Fall back to local ENU axes
                // when looking almost exactly along the previous up vector.
                const upAnchor = Cartesian3.clone(current.camera.up, new Cartesian3());
                const upProjection = Cartesian3.multiplyByScalar(
                  current.camera.direction,
                  Cartesian3.dot(upAnchor, current.camera.direction),
                  new Cartesian3(),
                );
                Cartesian3.subtract(upAnchor, upProjection, upAnchor);

                if (Cartesian3.magnitudeSquared(upAnchor) < 1e-10) {
                  const localUpAnchor = Matrix4.multiplyByPointAsVector(
                    droneEnuToAnchor,
                    Cartesian3.UNIT_Z,
                    new Cartesian3(),
                  );
                  const localUpProjection = Cartesian3.multiplyByScalar(
                    current.camera.direction,
                    Cartesian3.dot(localUpAnchor, current.camera.direction),
                    new Cartesian3(),
                  );
                  Cartesian3.subtract(localUpAnchor, localUpProjection, upAnchor);
                }
                if (Cartesian3.magnitudeSquared(upAnchor) < 1e-10) {
                  const localNorthAnchor = Matrix4.multiplyByPointAsVector(
                    droneEnuToAnchor,
                    Cartesian3.UNIT_Y,
                    new Cartesian3(),
                  );
                  const northProjection = Cartesian3.multiplyByScalar(
                    current.camera.direction,
                    Cartesian3.dot(localNorthAnchor, current.camera.direction),
                    new Cartesian3(),
                  );
                  Cartesian3.subtract(localNorthAnchor, northProjection, upAnchor);
                }

                Cartesian3.normalize(upAnchor, current.camera.up);
                Cartesian3.cross(current.camera.direction, current.camera.up, current.camera.right);
                Cartesian3.normalize(current.camera.right, current.camera.right);
                Cartesian3.cross(current.camera.right, current.camera.direction, current.camera.up);
                Cartesian3.normalize(current.camera.up, current.camera.up);
              }
            }
          }
"""

# The normal selection handler already opens Live Telemetry. Ensure it also enters
# the exact same optics lock used by the Optics & Telescope panel.
SELECTION_ANCHOR = """        astronomicalTelemetryTargetRef.current = name;
        setAstronomicalTelemetryBody(body);
        setAstronomicalTelemetryStatus('LIVE EPHEMERIS · SKYFIELD / JPL DE440');
        astronomicalTelemetryOpenRef.current = true;
        setAstronomicalTelemetryOpen(true);
"""
SELECTION_REPLACEMENT = """        astronomicalTelemetryTargetRef.current = name;
        setAstronomicalTelemetryBody(body);
        astronomicalTelemetryOpenRef.current = true;
        setAstronomicalTelemetryOpen(true);
        setOpticsTargetState(name);
        fitSelectedBody('width');
        opticsOpenRef.current = false;
        setOpticsOpen(false);
        setAstronomicalTelemetryStatus(
          `LOCKED ON ${name.toUpperCase()} · SCROLL TO ZOOM · CLICK EMPTY SKY TO RELEASE`,
        );
"""

EFFECT_END_BASE = """      cameraAnchorInverseRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!globeReady) return undefined;
"""
EFFECT_END_LOCK_DEPS = """      cameraAnchorInverseRef.current = null;
    };
  }, [setOpticsTargetState, fitSelectedBody]);

  useEffect(() => {
    if (!globeReady) return undefined;
"""


def find_frontend_root(explicit: str | None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if not (root / "src" / "App.tsx").is_file():
            raise FileNotFoundError(f"Nu găsesc {root / 'src' / 'App.tsx'}")
        return root

    candidates = [Path.cwd().resolve(), Path(__file__).resolve().parent]
    for candidate in candidates:
        if (candidate / "src" / "App.tsx").is_file():
            return candidate
        for relative in (Path("eclipse-web-starter/frontend"), Path("frontend")):
            nested = candidate / relative
            if nested.joinpath("src", "App.tsx").is_file():
                return nested
    raise FileNotFoundError(
        "Nu găsesc src/App.tsx. Pune scriptul în eclipse-web-starter/frontend "
        "sau folosește --root /cale/către/frontend."
    )


def atomic_write(path: Path, content: str) -> None:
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


def replace_once(source: str, anchor: str, replacement: str, label: str) -> str:
    count = source.count(anchor)
    if count != 1:
        raise ValueError(f"Ancora '{label}' trebuie să apară o singură dată; apare de {count} ori. Nu am scris niciun fișier.")
    return source.replace(anchor, replacement, 1)


def main() -> int:
    parser = argparse.ArgumentParser(description="Make the Cesium camera continuously aim at the locked celestial body.")
    parser.add_argument("--root", help="Frontend folder containing src/App.tsx")
    args = parser.parse_args()

    try:
        root = find_frontend_root(args.root)
        app_path = root / "src" / "App.tsx"
        original = app_path.read_text(encoding="utf-8")

        if MARKER in original:
            print("Corecția de orientare ECEF este deja instalată. Nu am modificat fișiere.")
            return 0

        updated = original

        # First, install/repair the click -> optics lock wiring if it is missing.
        has_lock_call = "setOpticsTargetState(name);" in updated and "fitSelectedBody('width');" in updated
        if not has_lock_call:
            updated = replace_once(updated, SELECTION_ANCHOR, SELECTION_REPLACEMENT, "celestial selection callback")

        # The Cesium viewer effect must see the stable callbacks used by the selection handler.
        if EFFECT_END_LOCK_DEPS not in updated:
            if EFFECT_END_BASE in updated:
                updated = updated.replace(EFFECT_END_BASE, EFFECT_END_LOCK_DEPS, 1)
            elif "}, [setOpticsTargetState, fitSelectedBody]);\n\n  useEffect(() => {\n    if (!globeReady) return undefined;" not in updated:
                raise ValueError("Nu găsesc finalul efectului Cesium pentru a verifica dependențele callback-urilor. Nu am scris niciun fișier.")

        updated = replace_once(updated, CAMERA_POSE_ANCHOR, CAMERA_POSE_ANCHOR + CAMERA_AIM_BLOCK, "Cesium camera direction update")

        required = [
            MARKER,
            "const lockedTargetEcef = celestialTargetsEcef[opticsTargetRef.current];",
            "activeAnchorTransform,\n                current.camera.position,",
            "Cartesian3.cross(current.camera.direction, current.camera.up, current.camera.right);",
        ]
        missing = [item for item in required if item not in updated]
        if missing:
            raise RuntimeError("Verificarea rezultatului a eșuat; lipsesc: " + ", ".join(missing))

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = app_path.with_name(f"App.tsx.backup_celestial_aim_{timestamp}")
        shutil.copy2(app_path, backup_path)
        atomic_write(app_path, updated)

        print("PATCH APLICAT CU SUCCES")
        print(f"Frontend: {root}")
        print(f"Fișier modificat: {app_path}")
        print(f"Backup: {backup_path}")
        print("\nComportament după patch:")
        print("  • Camera urmărește în fiecare frame coordonatele ECEF ale corpului selectat.")
        print("  • Axele camerei sunt recalculate în sistemul ENU fix, fără să reseteze transformarea Cesium.")
        print("  • Zoom-ul optic existent rămâne activ; rotița schimbă FOV în timp ce lock-ul este păstrat.")
        print("\nRulează: npm run build")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Nu am scris niciun fișier.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
