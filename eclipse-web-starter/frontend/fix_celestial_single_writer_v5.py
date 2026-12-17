#!/usr/bin/env python3
"""Fix celestial jitter by giving Cesium one per-frame writer for camera aim and planet proxies.

Run from eclipse-web-starter/frontend:
    python3 fix_celestial_single_writer_v5.py

Requires the earlier celestial lock + V3/V4 interpolation patches. This patch:
- removes the asynchronous DE440 response handler as a writer of planet positions/radii;
- removes planet proxy writes from the drone preUpdate loop;
- updates camera aim and every planet proxy together in scene.preRender;
- keeps the same frame's interpolated ECEF target map for camera and render geometry.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

MARKER = "// CELESTIAL_SINGLE_RENDER_WRITER_V5"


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


def require_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Ancora '{label}' trebuie să apară o dată; apare de {count}. Nu am scris fișiere.")
    return source.replace(old, new, 1)


def require_regex_once(source: str, pattern: str, replacement: str, label: str, flags: int = 0) -> str:
    updated, count = re.subn(pattern, replacement, source, count=1, flags=flags)
    if count != 1:
        raise ValueError(f"Nu am găsit exact o dată secțiunea '{label}'. Nu am scris fișiere.")
    return updated


PRE_RENDER_HANDLER = r'''      // CELESTIAL_SINGLE_RENDER_WRITER_V5
      // This is the ONLY writer of celestial proxy position/radius buffers.
      // scene.preRender runs after Cesium's update/input stage and immediately
      // before drawing, so the camera and the rendered body use one frame snapshot.
      onCelestialPreRender = () => {
        const current = activeViewer();
        if (!current) return;
        const targets = celestialFrameTargetsEcefRef.current;
        if (Object.keys(targets).length === 0) return;

        const camera = current.camera;
        const anchorInverse = cameraAnchorInverseRef.current;
        if (!anchorInverse) return;

        // Aim the final camera pose at the selected apparent ECEF direction.
        // Both target and camera position are converted into the same fixed ENU anchor.
        const lockedName = opticsTargetRef.current;
        if (opticsModeRef.current && lockedName !== 'Free (None)') {
          const lockedTargetEcef = targets[lockedName];
          if (lockedTargetEcef) {
            const targetAnchor = Matrix4.multiplyByPoint(
              anchorInverse,
              lockedTargetEcef,
              new Cartesian3(),
            );
            const directionAnchor = Cartesian3.subtract(
              targetAnchor,
              camera.position,
              new Cartesian3(),
            );
            const directionLength = Cartesian3.magnitude(directionAnchor);
            if (Number.isFinite(directionLength) && directionLength > 1) {
              Cartesian3.divideByScalar(directionAnchor, directionLength, directionAnchor);
              Cartesian3.clone(directionAnchor, camera.direction);

              // Keep roll stable by projecting the previous up vector onto the new view plane.
              const upAnchor = Cartesian3.clone(camera.up, new Cartesian3());
              Cartesian3.subtract(
                upAnchor,
                Cartesian3.multiplyByScalar(
                  camera.direction,
                  Cartesian3.dot(upAnchor, camera.direction),
                  new Cartesian3(),
                ),
                upAnchor,
              );
              if (Cartesian3.magnitudeSquared(upAnchor) < 1e-10) {
                Cartesian3.clone(Cartesian3.UNIT_Z, upAnchor);
                Cartesian3.subtract(
                  upAnchor,
                  Cartesian3.multiplyByScalar(
                    camera.direction,
                    Cartesian3.dot(upAnchor, camera.direction),
                    new Cartesian3(),
                  ),
                  upAnchor,
                );
              }
              if (Cartesian3.magnitudeSquared(upAnchor) < 1e-10) {
                Cartesian3.clone(Cartesian3.UNIT_Y, upAnchor);
                Cartesian3.subtract(
                  upAnchor,
                  Cartesian3.multiplyByScalar(
                    camera.direction,
                    Cartesian3.dot(upAnchor, camera.direction),
                    new Cartesian3(),
                  ),
                  upAnchor,
                );
              }
              if (Cartesian3.magnitudeSquared(upAnchor) > 1e-12) {
                Cartesian3.normalize(upAnchor, camera.up);
                Cartesian3.cross(camera.direction, camera.up, camera.right);
                Cartesian3.normalize(camera.right, camera.right);
                Cartesian3.cross(camera.right, camera.direction, camera.up);
                Cartesian3.normalize(camera.up, camera.up);
              }
            }
          }
        }

        const cameraWorldPosition = Cartesian3.clone(camera.positionWC, new Cartesian3());
        const visualDistance = getCelestialVisualDistance(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );

        for (const [bodyName, targetEcef] of Object.entries(targets)) {
          const cameraToBody = Cartesian3.subtract(
            targetEcef,
            cameraWorldPosition,
            new Cartesian3(),
          );
          const cameraDistance = Cartesian3.magnitude(cameraToBody);
          if (!Number.isFinite(cameraDistance) || cameraDistance <= 1) continue;
          Cartesian3.divideByScalar(cameraToBody, cameraDistance, cameraToBody);

          const proxyPosition = Cartesian3.add(
            cameraWorldPosition,
            Cartesian3.multiplyByScalar(cameraToBody, visualDistance, new Cartesian3()),
            new Cartesian3(),
          );
          const positionBuffer = celestialRenderPositionsRef.current[bodyName] ??
            (celestialRenderPositionsRef.current[bodyName] = new Cartesian3());
          Cartesian3.clone(proxyPosition, positionBuffer);

          const bodyData = celestialPositionsRef.current[bodyName];
          if (bodyData) {
            const physicalRadiusM = bodyData.physical_radius_km * 1000;
            const angularRadius = Math.asin(clamp(physicalRadiusM / cameraDistance, 0, 0.999999999));
            const visualRadiusM = Math.max(0.01, Math.tan(angularRadius) * visualDistance);
            const radiiBuffer = celestialRenderRadiiRef.current[bodyName] ??
              (celestialRenderRadiiRef.current[bodyName] = new Cartesian3());
            radiiBuffer.x = visualRadiusM;
            radiiBuffer.y = visualRadiusM;
            radiiBuffer.z = visualRadiusM;
          }
        }

        // Saturn's ring billboard shares exactly the same per-frame proxy centre as Saturn.
        const saturnPosition = celestialRenderPositionsRef.current.Saturn;
        if (saturnPosition) {
          const ringPosition = celestialRenderPositionsRef.current.SaturnRings ??
            (celestialRenderPositionsRef.current.SaturnRings = new Cartesian3());
          Cartesian3.clone(saturnPosition, ringPosition);
        }

        const farPlane = getCelestialFarPlane(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );
        if ('far' in camera.frustum && typeof camera.frustum.far === 'number') {
          camera.frustum.far = farPlane;
        }
      };
      viewer.scene.preRender.addEventListener(onCelestialPreRender);
'''


def patch_app(source: str) -> str:
    if MARKER in source:
        return source

    if "// CELESTIAL_SMOOTH_INTERPOLATION_V4" not in source:
        raise ValueError(
            "Nu găsesc markerul V4. Aplică mai întâi fix_celestial_smooth_interpolation_v4.py "
            "și apoi rulează acest patch. Nu am scris fișiere."
        )
    if "const getCelestialVisualDistance" not in source and "function getCelestialVisualDistance" not in source:
        raise ValueError("Nu găsesc helper-ul getCelestialVisualDistance din V3. Nu am scris fișiere.")
    if "const getCelestialFarPlane" not in source and "function getCelestialFarPlane" not in source:
        raise ValueError("Nu găsesc helper-ul getCelestialFarPlane din V3. Nu am scris fișiere.")

    # 1. Keep the interpolated ECEF targets for the exact rendered frame.
    render_refs_anchor = "  const celestialRenderRadiiRef = useRef<Record<string, Cartesian3>>({});\n"
    render_refs_new = render_refs_anchor + (
        "  // CELESTIAL_SINGLE_RENDER_WRITER_V5 · one frame snapshot for camera aim and body geometry.\n"
        "  const celestialFrameTargetsEcefRef = useRef<Record<string, Cartesian3>>({});\n"
    )
    source = require_once(source, render_refs_anchor, render_refs_new, "frame target ref")

    event_var_anchor = "    let onDronePreUpdate: (() => void) | null = null;\n"
    event_var_new = event_var_anchor + "    let onCelestialPreRender: (() => void) | null = null;\n"
    source = require_once(source, event_var_anchor, event_var_new, "preRender event variable")

    # 2. Save the exact targets generated for this simulation frame.
    anchor_setup = "          if (!cameraAnchorTransformRef.current || !cameraAnchorInverseRef.current) {\n"
    save_targets = (
        "          // Freeze this frame's DE440 target positions for the preRender camera + geometry pass.\n"
        "          celestialFrameTargetsEcefRef.current = celestialTargetsEcef;\n\n"
        + anchor_setup
    )
    source = require_once(source, anchor_setup, save_targets, "frame ECEF target snapshot")

    # 3. Remove both the preUpdate camera aim and proxy buffer writes. These are
    #    reintroduced once, together, in scene.preRender below.
    aim_marker = "          // CELESTIAL_LOCK_AIM_ECEF_V2"
    aim_start = source.find(aim_marker)
    if aim_start < 0:
        # Accept the markerless camera aim from a small number of local variants.
        aim_marker = "          // Aim from the camera's actual ECEF position"
        aim_start = source.find(aim_marker)
    if aim_start < 0:
        raise ValueError("Nu găsesc blocul de camera aim din preUpdate. Nu am scris fișiere.")
    telemetry_anchor = "          telemetryTimer += dt;"
    telemetry_pos = source.find(telemetry_anchor, aim_start)
    if telemetry_pos < 0:
        raise ValueError("Nu găsesc sfârșitul blocului de render înainte de telemetryTimer. Nu am scris fișiere.")
    source = source[:aim_start] + (
        "          // Planet aim and proxy positions are owned by the single preRender pass (V5).\n"
        + source[telemetry_pos:]
    )

    # 4. In the async backend response path, retain entity/material creation but
    #    never mutate the live position/radius buffers. This was the second writer.
    async_start = "        const observerPosition = Cartesian3.fromDegrees(\n          observer.longitude,"
    async_start_pos = source.find(async_start)
    if async_start_pos < 0:
        raise ValueError("Nu găsesc inițializarea async a proxy-urilor planetare. Nu am scris fișiere.")
    texture_anchor = "          const textureUrl = PLANET_TEXTURES[name];"
    texture_pos = source.find(texture_anchor, async_start_pos)
    if texture_pos < 0:
        raise ValueError("Nu găsesc crearea materialului planetar. Nu am scris fișiere.")

    async_prefix = '''        const observerPosition = Cartesian3.fromDegrees(
          observer.longitude,
          observer.latitude,
          observer.altitude,
        );
        const enuToFixed = Transforms.eastNorthUpToFixedFrame(
          observerPosition,
          Ellipsoid.WGS84,
          new Matrix4(),
        );
        const celestialVisualDistance = getCelestialVisualDistance(
          cameraModeRef.current,
          overheadCameraHeightRef.current,
        );

        for (const [name, body] of Object.entries(sample.bodies)) {
          // Allocate stable buffers only. scene.preRender is their sole writer.
          celestialRenderPositionsRef.current[name] ??= new Cartesian3();
          celestialRenderRadiiRef.current[name] ??= new Cartesian3();
'''
    source = source[:async_start_pos] + async_prefix + source[texture_pos:]

    # Remove the old async position/radius buffer mutations after material creation.
    visual_radius_start = source.find("          const visualRadiusM = Math.max(", async_start_pos)
    entity_anchor = "          const entityId = `celestial-${name.toLowerCase()}`;"
    entity_pos = source.find(entity_anchor, visual_radius_start)
    if visual_radius_start < 0 or entity_pos < 0:
        raise ValueError("Nu găsesc scrierea async a bufferelor planetare. Nu am scris fișiere.")
    source = source[:visual_radius_start] + source[entity_pos:]

    # 5. Saturn ring setup is retained, but its centre is also written only at preRender.
    source = require_once(
        source,
        "        const saturnPosition = worldPositions.Saturn;\n",
        "",
        "async Saturn worldPositions reference",
    )
    source = require_once(
        source,
        "        if (saturn && saturnPosition && saturn.ring_outer_radius_km) {\n",
        "        if (saturn && saturn.ring_outer_radius_km) {\n",
        "async Saturn ring guard",
    )
    ring_write = '''          const ringPositionBuffer = celestialRenderPositionsRef.current.SaturnRings ??
            (celestialRenderPositionsRef.current.SaturnRings = new Cartesian3());
          Cartesian3.clone(saturnPosition, ringPositionBuffer);
'''
    ring_init = '''          celestialRenderPositionsRef.current.SaturnRings ??=
            new Cartesian3();
'''
    source = require_once(source, ring_write, ring_init, "async Saturn ring centre write")

    # Remove the async far-plane write; the preRender pass owns it now.
    far_pattern = r"\n        const frustum = currentViewer\.camera\.frustum;\n        if \('far' in frustum && typeof frustum\.far === 'number'\) \{\n          frustum\.far = Math\.max\([\s\S]*?\n        \}\n"
    source = require_regex_once(source, far_pattern, "\n", "async far-plane write")

    # 6. Install the final preRender pass after the drone preUpdate callback is defined.
    attach_anchor = "      onDronePreUpdate = stepDrone;\n      viewer.scene.preUpdate.addEventListener(stepDrone);\n"
    attach_new = PRE_RENDER_HANDLER + "\n" + attach_anchor
    source = require_once(source, attach_anchor, attach_new, "preRender event attach")

    # 7. Detach and clear refs during cleanup.
    cleanup_anchor = "      if (viewer && onDronePreUpdate) viewer.scene.preUpdate.removeEventListener(onDronePreUpdate);\n"
    cleanup_new = cleanup_anchor + "      if (viewer && onCelestialPreRender) viewer.scene.preRender.removeEventListener(onCelestialPreRender);\n"
    source = require_once(source, cleanup_anchor, cleanup_new, "preRender cleanup")
    reset_anchor = "      celestialRenderPositionsRef.current = {};\n      celestialRenderRadiiRef.current = {};\n"
    reset_new = reset_anchor + "      celestialFrameTargetsEcefRef.current = {};\n"
    source = require_once(source, reset_anchor, reset_new, "frame target reset")

    if source.count(MARKER) != 2:
        # One marker is on the frame ref and one is on the actual callback. Keep this explicit.
        raise ValueError("Markerul V5 nu a fost instalat în cele două locuri așteptate.")
    return source


def main() -> int:
    parser = argparse.ArgumentParser(description="Give celestial camera and proxy geometry one synchronized Cesium frame writer.")
    parser.add_argument("--root", help="Frontend folder containing src/App.tsx")
    args = parser.parse_args()

    try:
        frontend = find_frontend_root(args.root)
        app_path = frontend / "src" / "App.tsx"
        original = app_path.read_text(encoding="utf-8")
        updated = patch_app(original)
        if updated == original:
            print("Patch V5 este deja instalat. Nu am modificat fișierul.")
            return 0

        # Lightweight structural checks before writing.
        if updated.count("viewer.scene.preRender.addEventListener(onCelestialPreRender);") != 1:
            raise ValueError("Listenerul preRender nu este unic. Nu am scris fișierul.")
        if updated.count("Cartesian3.clone(proxyPosition, positionBuffer);") != 1:
            raise ValueError("Nu există un singur writer pentru proxy positions. Nu am scris fișierul.")
        if "Cartesian3.clone(position, positionBuffer);" in updated:
            raise ValueError("A rămas vechiul writer async pentru poziții. Nu am scris fișierul.")
        if "radiiBuffer.x = visualRadiusM;" not in updated:
            raise ValueError("Lipsește actualizarea per-frame a razelor. Nu am scris fișierul.")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = app_path.with_name(f"App.tsx.backup_celestial_single_writer_v5_{timestamp}")
        shutil.copy2(app_path, backup)
        if app_path.read_text(encoding="utf-8") != original:
            raise RuntimeError("App.tsx s-a schimbat în timpul verificării; nu am scris fișierul.")
        atomic_write(app_path, updated)

        print("PATCH V5 APLICAT CU SUCCES")
        print(f"Fișier modificat: {app_path}")
        print(f"Backup: {backup}")
        print("\nCorecții:")
        print("  • Un singur writer pentru pozițiile și razele tuturor planetelor.")
        print("  • Camera urmărește ținta în scene.preRender, chiar înainte de desenare.")
        print("  • Eliminată scrierea concurentă din răspunsurile asincrone DE440.")
        print("  • Camera și proxy-urile folosesc exact același snapshot ECEF al frame-ului.")
        print("\nRulează npm run build, apoi repornește backend-ul și frontend-ul.")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Nu am scris niciun fișier.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
