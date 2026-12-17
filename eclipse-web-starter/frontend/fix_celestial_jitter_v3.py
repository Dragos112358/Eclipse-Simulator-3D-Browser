#!/usr/bin/env python3
"""Reduce celestial proxy/depth jitter and synchronise DE440 camera tracking.

Run from eclipse-web-starter/frontend:
    python3 fix_celestial_jitter_v3.py

Changes only:
  - src/App.tsx
  - ../backend/app/celestial.py

The installer validates all anchors before writing, creates timestamped backups,
uses atomic writes, and is safe to run again.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

MARKER = "// CELESTIAL_RENDER_STABILITY_V3"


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
        for rel in (Path("eclipse-web-starter/frontend"), Path("frontend")):
            nested = candidate / rel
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


def replace_exact(source: str, old: str, new: str, label: str, expected: int = 1) -> str:
    count = source.count(old)
    if count != expected:
        raise ValueError(
            f"Ancora '{label}' trebuia să apară de {expected} ori, dar apare de {count}. "
            "Nu am scris niciun fișier."
        )
    return source.replace(old, new, expected)


def patch_app(source: str) -> str:
    if MARKER in source:
        return source

    # 1. Bring proxy geometry closer to the camera. The angular size is still
    # computed from DE440 angular diameter, so the apparent physical size stays true.
    old_constants = (
        "const CELESTIAL_VISUAL_DISTANCE_M = 50_000_000; // 50,000 km, same as OrbitalManager.\n"
        "const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS = 1_800;\n"
        "const CELESTIAL_ECEF_MAX_OFFSET_SECONDS = 3_600;"
    )
    new_constants = '''const CELESTIAL_VISUAL_DISTANCE_M = 5_000_000; // 5,000 km visual proxy for ground/LEO views.
const CELESTIAL_GEO_VISUAL_DISTANCE_M = 50_000_000; // Keep GEO proxies beyond the Earth surface.
const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS = 1_200;
const CELESTIAL_ECEF_MAX_OFFSET_SECONDS = 2_400;

// Keep the celestial proxy outside the visible Earth surface while avoiding
// unnecessarily large GPU/depth-buffer distances in normal ground observations.
function getCelestialVisualDistance(mode: CameraMode, overheadHeightM: number): number {
  if (mode === 'geo') return CELESTIAL_GEO_VISUAL_DISTANCE_M;
  if (mode === 'overhead') return Math.max(CELESTIAL_VISUAL_DISTANCE_M, overheadHeightM + 7_000_000);
  return CELESTIAL_VISUAL_DISTANCE_M;
}

function getCelestialFarPlane(mode: CameraMode, overheadHeightM: number): number {
  const visualDistance = getCelestialVisualDistance(mode, overheadHeightM);
  if (mode === 'geo') return 75_000_000;
  if (mode === 'leo') return 20_000_000;
  if (mode === 'overhead') return Math.max(visualDistance * 1.5, overheadHeightM + 12_000_000);
  return visualDistance * 1.6;
}'''
    source = replace_exact(source, old_constants, new_constants, "proxy distance and ECEF interpolation constants")

    # 2. Capture the proxy distance once per rendered frame, so positions,
    # ellipsoid radii and Saturn rings all use the same scale in that frame.
    step_start = """        const current = activeViewer();
        const state = droneStateRef.current;
        if (!current || !state) return;
        const previous = lastDroneFrameTimestamp ?? timestamp;"""
    step_start_new = """        const current = activeViewer();
        const state = droneStateRef.current;
        if (!current || !state) return;
        const celestialVisualDistance = getCelestialVisualDistance(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );
        const previous = lastDroneFrameTimestamp ?? timestamp;"""
    source = replace_exact(source, step_start, step_start_new, "per-frame celestial visual distance")

    # 3. Replace the ECEF -> world -> local round-trip in the lock aim with a
    # direct target-in-anchor calculation. Camera and target are now subtracted
    # in the same local coordinate frame (one transform, one frame snapshot).
    old_aim_core = '''            const activeAnchorTransform = cameraAnchorTransformRef.current;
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
                Cartesian3.normalize(directionAnchor, current.camera.direction);'''
    new_aim_core = '''            if (lockedTargetEcef && anchorInverse) {
              // Convert the target into the camera's fixed ENU anchor once, then
              // subtract the camera position in that same frame. This avoids an
              // unnecessary large-ECEF subtract/normalise/inverse-transform chain.
              const lockedTargetAnchor = Matrix4.multiplyByPoint(
                anchorInverse,
                lockedTargetEcef,
                new Cartesian3(),
              );
              const directionAnchor = Cartesian3.subtract(
                lockedTargetAnchor,
                current.camera.position,
                new Cartesian3(),
              );
              const directionLength = Cartesian3.magnitude(directionAnchor);
              if (Number.isFinite(directionLength) && directionLength > 1) {
                Cartesian3.divideByScalar(directionAnchor, directionLength, directionAnchor);
                Cartesian3.clone(directionAnchor, current.camera.direction);'''
    source = replace_exact(source, old_aim_core, new_aim_core, "direct same-frame ECEF camera aim")

    # 4. Use the same reduced distance for proxy centres and their apparent radii.
    source = replace_exact(
        source,
        """                CELESTIAL_VISUAL_DISTANCE_M,
                new Cartesian3(),
              ),
              new Cartesian3(),
            );""",
        """                celestialVisualDistance,
                new Cartesian3(),
              ),
              new Cartesian3(),
            );""",
        "per-frame proxy placement distance",
    )
    source = replace_exact(
        source,
        """const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * CELESTIAL_VISUAL_DISTANCE_M);""",
        """const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * celestialVisualDistance);""",
        "per-frame proxy radii",
    )

    # 5. Update the far plane in the frame loop. The 75,000 km far plane was
    # excessive for 5,000 km proxies and made tiny planetary discs depth-unstable.
    camera_frame_anchor = """          // Place the 50,000 km visual proxies from the camera's *current* world
          // position, after setting this frame's camera pose. The real ECEF target
          // is retained above, so all objects use the same time and observer frame."""
    camera_frame_replacement = """          // CELESTIAL_RENDER_STABILITY_V3
          // Tighten the depth range around the proxy distance for ground views;
          // retain a larger range for overhead/LEO/GEO views that need the full Earth.
          const frameFrustum = current.camera.frustum;
          if ('far' in frameFrustum && typeof frameFrustum.far === 'number') {
            frameFrustum.far = getCelestialFarPlane(
              cameraModeRef.current,
              overheadCameraHeightRef.current,
            );
          }

          // Place the 5,000 km visual proxies from the camera's *current* world
          // position, after setting this frame's camera pose. The real ECEF target
          // is retained above, so all objects use the same time and observer frame."""
    source = replace_exact(source, camera_frame_anchor, camera_frame_replacement, "frame far-plane update")

    # 6. Apply the same view-dependent scale to the asynchronous initial buffer
    # update (before the next preUpdate frame runs). The existing backend request
    # ceiling stays at 2 Hz; the narrower 40-minute sample window covers 3,000x playback.
    source = replace_exact(
        source,
        """        const cameraPosition = Cartesian3.clone(currentViewer.camera.positionWC, new Cartesian3());
        const worldPositions: Record<string, Cartesian3> = {};
        let maximumDistanceM = CELESTIAL_VISUAL_DISTANCE_M * 1.15;""",
        """        const cameraPosition = Cartesian3.clone(currentViewer.camera.positionWC, new Cartesian3());
        const celestialVisualDistance = getCelestialVisualDistance(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );
        const worldPositions: Record<string, Cartesian3> = {};
        let maximumDistanceM = celestialVisualDistance * 1.15;""",
        "async refresh visual distance",
    )
    source = replace_exact(
        source,
        """Cartesian3.multiplyByScalar(cameraToBody, CELESTIAL_VISUAL_DISTANCE_M, new Cartesian3()),""",
        """Cartesian3.multiplyByScalar(cameraToBody, celestialVisualDistance, new Cartesian3()),""",
        "async proxy placement distance",
    )
    source = replace_exact(
        source,
        """Math.tan(CesiumMath.toRadians(body.angular_diameter_deg / 2)) * CELESTIAL_VISUAL_DISTANCE_M,""",
        """Math.tan(CesiumMath.toRadians(body.angular_diameter_deg / 2)) * celestialVisualDistance,""",
        "async proxy radii",
    )
    source = replace_exact(
        source,
        """const ringWidthM = (saturn.ring_outer_radius_km * 2 / saturn.distance_km) * CELESTIAL_VISUAL_DISTANCE_M;""",
        """const ringWidthM = (saturn.ring_outer_radius_km * 2 / saturn.distance_km) * celestialVisualDistance;""",
        "Saturn ring scale",
    )
    source = replace_exact(
        source,
        """        const frustum = currentViewer.camera.frustum;
        if ('far' in frustum && typeof frustum.far === 'number') {
          // Keep the depth range finite; the sky bodies are visual proxies near the camera.
          frustum.far = Math.max(75_000_000, maximumDistanceM * 1.08);
        }""",
        """        const frustum = currentViewer.camera.frustum;
        if ('far' in frustum && typeof frustum.far === 'number') {
          frustum.far = Math.max(
            getCelestialFarPlane(cameraModeRef.current, overheadCameraHeightRef.current),
            maximumDistanceM * 1.08,
          );
        }""",
        "async refresh far plane",
    )

    # Sanity-check that no old 50,000 km references remain in active placement code.
    if "CELESTIAL_VISUAL_DISTANCE_M = 50_000_000" in source:
        raise ValueError("Constanta veche de 50.000 km încă există.")
    if source.count(MARKER) != 1:
        raise ValueError("Markerul de stabilitate nu a fost instalat exact o dată.")
    return source


def patch_backend(source: str) -> str:
    marker = "# CELESTIAL_POSITION_SAMPLING_STABILITY_V3"
    if marker in source:
        return source

    old_header = '''# Five equally spaced samples cover +/- one hour around the requested instant.
# At 3,000x playback and a 0.5 s request cadence this leaves ample room for
# local request latency while keeping the interpolation local and well behaved.
POSITION_SAMPLE_STEP_SECONDS = 1_800.0
POSITION_SAMPLE_OFFSETS_SECONDS = (-3_600.0, -1_800.0, 0.0, 1_800.0, 3_600.0)'''
    new_header = '''# CELESTIAL_POSITION_SAMPLING_STABILITY_V3
# Five equally spaced samples cover +/- 40 minutes around the requested instant.
# The 20-minute step reduces 4th-order interpolation error in the
# rapidly rotating ITRS frame. The frontend polls faster at accelerated playback.
POSITION_SAMPLE_STEP_SECONDS = 1_200.0
POSITION_SAMPLE_OFFSETS_SECONDS = (-2_400.0, -1_200.0, 0.0, 1_200.0, 2_400.0)'''
    source = replace_exact(source, old_header, new_header, "backend five-point ECEF sample window")

    old_doc = '''    Topocentric apparent alt/az, distances and angular sizes remain available for
    telescope information. For scene placement, each body additionally carries
    five apparent ECEF positions at -3600, -1800, 0, +1800 and +3600 seconds.
    The frontend evaluates a bounded 4th-degree Lagrange interpolant every frame;
    it does not extrapolate stale ENU directions or astronomical distances.'''
    new_doc = '''    Topocentric apparent alt/az, distances and angular sizes remain available for
    telescope information. For scene placement, each body additionally carries
    five apparent ECEF positions at -2400, -1200, 0, +1200 and +2400 seconds.
    The frontend evaluates a bounded 4th-degree Lagrange interpolant every frame;
    the shorter window reduces frame-to-frame angular error at accelerated playback.'''
    source = replace_exact(source, old_doc, new_doc, "backend ECEF interpolation documentation")
    return source


def main() -> int:
    parser = argparse.ArgumentParser(description="Stabilise celestial proxies, depth precision and DE440 camera tracking.")
    parser.add_argument("--root", help="Frontend folder containing src/App.tsx")
    args = parser.parse_args()

    try:
        frontend = find_frontend_root(args.root)
        app_path = frontend / "src" / "App.tsx"
        backend_path = frontend.parent / "backend" / "app" / "celestial.py"
        if not backend_path.is_file():
            # Some layouts place frontend/backend under eclipse-web-starter.
            raise FileNotFoundError(f"Nu găsesc backend-ul așteptat: {backend_path}")

        app_original = app_path.read_text(encoding="utf-8")
        backend_original = backend_path.read_text(encoding="utf-8")
        app_updated = patch_app(app_original)
        backend_updated = patch_backend(backend_original)

        if app_updated == app_original and backend_updated == backend_original:
            print("Patch V3 este deja instalat. Nu am modificat fișiere.")
            return 0

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backups: list[tuple[Path, Path]] = []
        for path, original in ((app_path, app_original), (backend_path, backend_original)):
            if path.read_text(encoding="utf-8") != original:
                raise RuntimeError(f"Fișierul s-a schimbat în timpul verificării: {path}")
            backup = path.with_name(f"{path.name}.backup_celestial_stability_{timestamp}")
            shutil.copy2(path, backup)
            backups.append((path, backup))

        try:
            atomic_write(app_path, app_updated)
            atomic_write(backend_path, backend_updated)
        except Exception:
            # Restore both original files if either atomic replacement fails.
            atomic_write(app_path, app_original)
            atomic_write(backend_path, backend_original)
            raise

        print("PATCH V3 APLICAT CU SUCCES")
        print(f"Frontend: {app_path}")
        print(f"Backend:  {backend_path}")
        print("Backup-uri:")
        for path, backup in backups:
            print(f"  • {backup}")
        print("\nModificări:")
        print("  • Proxy-urile vizuale sunt la 5.000 km în ground/LEO; păstrează o distanță adaptată în overhead/GEO.")
        print("  • Raza fiecărei planete este recalculată din diametrul unghiular DE440 și aceeași distanță de proxy.")
        print("  • Far plane este redus adaptiv pentru ground view, ca să îmbunătățească precizia depth-buffer-ului.")
        print("  • Camera și ținta sunt convertite în același ENU anchor înainte de calculul direcției.")
        print("  • ECEF samples: pas 1200 s, fereastră ±2400 s; eroare de interpolare redusă la playback accelerat.")
        print("  • Polling-ul DE440 rămâne limitat la maximum 2 cereri/secundă; fereastra nouă acoperă playback accelerat până la 3.000x.")
        print("\nIMPORTANT: repornește backend-ul Python și frontend-ul după aplicare.")
        print("Verifică apoi: npm run build")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Nu am scris niciun fișier.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
