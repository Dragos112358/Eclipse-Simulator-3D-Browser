#!/usr/bin/env python3
"""Stop celestial mesh rebuild flicker and camera/proxy phase jitter.

Run from the web frontend directory or the eclipse-web-starter root:
    python3 fix_celestial_render_stability.py

This is a follow-up to fix_celestial_jitter.py. It keeps the existing DE440 ECEF
sampling and low request rate, but avoids rebuilding ellipsoid geometry on every
HTTP response, removes horizon threshold popping, positions camera-relative sky
proxies after the current camera pose is calculated, and schedules polling from
request start rather than response completion.
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path


def find_project_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (
            (candidate / "frontend" / "src" / "App.tsx").is_file()
            and (candidate / "backend" / "app" / "celestial.py").is_file()
        ):
            return candidate
        nested = candidate / "eclipse-web-starter"
        if (
            (nested / "frontend" / "src" / "App.tsx").is_file()
            and (nested / "backend" / "app" / "celestial.py").is_file()
        ):
            return nested
    raise FileNotFoundError(
        "Nu gasesc eclipse-web-starter cu frontend/src/App.tsx si backend/app/celestial.py."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Anchor invalid pentru {label}: asteptam o aparitie, am gasit {count}. "
            "Nu s-a modificat niciun fisier."
        )
    return source.replace(old, new, 1)


def patch_app(source: str) -> str:
    required = (
        "position_ecef_samples_km",
        "CELESTIAL_VISUAL_DISTANCE_M",
        "function interpolateCelestialEcefKm(",
        "const celestialDeltaSeconds = celestialSampleTimeRef.current",
    )
    missing = [marker for marker in required if marker not in source]
    if missing:
        raise RuntimeError(
            "App.tsx nu pare sa aiba instalat patch-ul ECEF anterior. Lipsesc: "
            + ", ".join(missing)
        )

    # Replace the per-frame celestial block. ECEF rays are calculated before the
    # camera pose, but proxy positions are deferred until after the camera is set.
    start_marker = "          const celestialDeltaSeconds = celestialSampleTimeRef.current"
    end_marker = "          if (!cameraAnchorTransformRef.current || !cameraAnchorInverseRef.current) {"
    if source.count(start_marker) != 1 or source.count(end_marker) != 1:
        raise RuntimeError("Nu gasesc exact blocul per-frame DE440 din App.tsx.")
    start = source.index(start_marker)
    end = source.index(end_marker, start)
    new_block = r'''          const celestialDeltaSeconds = celestialSampleTimeRef.current
            ? clamp(
                JulianDate.secondsDifference(current.clock.currentTime, celestialSampleTimeRef.current),
                -CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
                CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
              )
            : 0;
          const celestialDirectionsEnu: Record<string, Cartesian3> = {};
          const celestialTargetsEcef: Record<string, Cartesian3> = {};
          if (celestialSampleTimeRef.current) {
            const fixedToEnu = Matrix4.inverseTransformation(droneEnuFrame, new Matrix4());
            for (const [bodyName, body] of Object.entries(celestialPositionsRef.current)) {
              const ecefKm = interpolateCelestialEcefKm(body.position_ecef_samples_km, celestialDeltaSeconds);
              if (!ecefKm) continue;
              const targetEcef = Cartesian3.multiplyByScalar(ecefKm, 1000, new Cartesian3());
              const observerToBody = Cartesian3.subtract(targetEcef, dronePosition, new Cartesian3());
              const distanceM = Cartesian3.magnitude(observerToBody);
              if (!Number.isFinite(distanceM) || distanceM <= 1) continue;
              const directionFixed = Cartesian3.divideByScalar(observerToBody, distanceM, new Cartesian3());
              const directionEnu = Matrix4.multiplyByPointAsVector(
                fixedToEnu,
                directionFixed,
                new Cartesian3(),
              );
              Cartesian3.normalize(directionEnu, directionEnu);
              celestialDirectionsEnu[bodyName] = directionEnu;
              celestialTargetsEcef[bodyName] = targetEcef;
            }
          }
'''
    source = source[:start] + new_block + source[end:]

    # Do not toggle a body on/off at the computed horizon threshold. The Cesium
    # globe/terrain depth buffer naturally occludes objects below the horizon;
    # explicit per-frame visibility toggling made near-horizon targets pop.
    source = replace_once(
        source,
        "              show: body.above_horizon,\n",
        "              show: true,\n",
        "new celestial entity visibility",
    )
    source = replace_once(
        source,
        "            entity.show = body.above_horizon;\n            if (entity.ellipsoid) entity.ellipsoid.radii = new ConstantProperty(radii);\n",
        "            // Keep the existing ellipsoid geometry and material. Replacing radii\n"
        "            // with a new Property on every DE440 response forces Cesium to\n"
        "            // rebuild the mesh and causes the texture to disappear/reappear.\n"
        "            entity.show = true;\n",
        "reused entity geometry stability",
    )

    # Label properties only need to be restored once per entity. Reassigning all
    # LabelGraphics properties on every network response is unnecessary churn.
    old_label = r'''          // Keep the planet labels visible even when an older entity is reused.
          const restoredLabel = entity.label ?? new LabelGraphics();
          restoredLabel.text = new ConstantProperty(name);
          restoredLabel.show = new ConstantProperty(true);
          restoredLabel.font = new ConstantProperty('bold 14px sans-serif');
          restoredLabel.fillColor = new ConstantProperty(Color.WHITE);
          restoredLabel.outlineColor = new ConstantProperty(Color.BLACK);
          restoredLabel.outlineWidth = new ConstantProperty(4);
          restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
          restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -24));
          restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
          restoredLabel.showBackground = new ConstantProperty(true);
          restoredLabel.backgroundColor = new ConstantProperty(new Color(0.02, 0.04, 0.08, 0.82));
          restoredLabel.backgroundPadding = new ConstantProperty(new Cartesian2(5, 3));
          entity.label = restoredLabel;
'''
    new_label = r'''          // Restore a missing label once. Do not recreate its Property objects
          // on every ephemeris response.
          if (!entity.label) {
            const restoredLabel = new LabelGraphics();
            restoredLabel.text = new ConstantProperty(name);
            restoredLabel.show = new ConstantProperty(true);
            restoredLabel.font = new ConstantProperty('bold 14px sans-serif');
            restoredLabel.fillColor = new ConstantProperty(Color.WHITE);
            restoredLabel.outlineColor = new ConstantProperty(Color.BLACK);
            restoredLabel.outlineWidth = new ConstantProperty(4);
            restoredLabel.style = new ConstantProperty(LabelStyle.FILL_AND_OUTLINE);
            restoredLabel.pixelOffset = new ConstantProperty(new Cartesian2(0, -24));
            restoredLabel.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
            restoredLabel.showBackground = new ConstantProperty(true);
            restoredLabel.backgroundColor = new ConstantProperty(new Color(0.02, 0.04, 0.08, 0.82));
            restoredLabel.backgroundPadding = new ConstantProperty(new Cartesian2(5, 3));
            entity.label = restoredLabel;
          }
'''
    source = replace_once(source, old_label, new_label, "one-time planet label restoration")

    # Schedule requests by their start time. The previous response+delay scheme
    # added network latency on top of the interval, allowing the simulation clock
    # to outrun the +/-1h ECEF interpolation window at high multipliers.
    source = replace_once(
        source,
        "      const ephemerisSampleTime = JulianDate.clone(currentViewer.clock.currentTime);\n",
        "      const requestStartedAt = performance.now();\n"
        "      const ephemerisSampleTime = JulianDate.clone(currentViewer.clock.currentTime);\n",
        "DE440 request start timestamp",
    )
    source = replace_once(
        source,
        "        scheduleNext(clockRate > 0 ? clamp(500_000 / clockRate, 500, 2000) : 2000);\n",
        "        const requestIntervalMs = clockRate > 0\n"
        "          ? clamp(500_000 / clockRate, 500, 2000)\n"
        "          : 2000;\n"
        "        scheduleNext(Math.max(0, requestIntervalMs - (performance.now() - requestStartedAt)));\n",
        "DE440 request cadence",
    )

    # Update the visual proxies after this frame's camera pose has been applied.
    # This avoids using camera.positionWC cached from the preceding render frame.
    camera_anchor = r'''          Cartesian3.cross(current.camera.direction, current.camera.up, current.camera.right);
          Cartesian3.normalize(current.camera.right, current.camera.right);
'''
    camera_replacement = camera_anchor + r'''
          // Place the 50,000 km visual proxies from the camera's *current* world
          // position, after setting this frame's camera pose. The real ECEF target
          // is retained above, so all objects use the same time and observer frame.
          const celestialAnchorTransform = cameraAnchorTransformRef.current;
          const celestialCameraWorldPosition = celestialAnchorTransform
            ? Matrix4.multiplyByPoint(
                celestialAnchorTransform,
                current.camera.position,
                new Cartesian3(),
              )
            : Cartesian3.clone(current.camera.positionWC, new Cartesian3());
          for (const [bodyName, targetEcef] of Object.entries(celestialTargetsEcef)) {
            const cameraToBody = Cartesian3.subtract(
              targetEcef,
              celestialCameraWorldPosition,
              new Cartesian3(),
            );
            const cameraDistance = Cartesian3.magnitude(cameraToBody);
            if (!Number.isFinite(cameraDistance) || cameraDistance <= 1) continue;
            Cartesian3.divideByScalar(cameraToBody, cameraDistance, cameraToBody);
            const bodyPosition = Cartesian3.add(
              celestialCameraWorldPosition,
              Cartesian3.multiplyByScalar(
                cameraToBody,
                CELESTIAL_VISUAL_DISTANCE_M,
                new Cartesian3(),
              ),
              new Cartesian3(),
            );
            const bodyEntity = current.entities.getById(`celestial-${bodyName.toLowerCase()}`);
            if (bodyEntity) {
              if (bodyEntity.position instanceof ConstantPositionProperty) bodyEntity.position.setValue(bodyPosition);
              else bodyEntity.position = new ConstantPositionProperty(bodyPosition);
              bodyEntity.show = true;
            }
            if (bodyName === 'Saturn') {
              const rings = current.entities.getById('celestial-saturn-rings');
              if (rings) {
                if (rings.position instanceof ConstantPositionProperty) rings.position.setValue(bodyPosition);
                else rings.position = new ConstantPositionProperty(bodyPosition);
                rings.show = true;
              }
            }
          }
'''
    source = replace_once(source, camera_anchor, camera_replacement, "post-camera celestial proxy positioning")

    # Also keep Saturn visible and stop the backend sample handler from hiding it.
    source = replace_once(
        source,
        "              show: saturn.above_horizon,\n",
        "              show: true,\n",
        "new Saturn ring visibility",
    )
    source = replace_once(
        source,
        "            ringEntity.show = saturn.above_horizon;\n",
        "            ringEntity.show = true;\n",
        "reused Saturn ring visibility",
    )

    # Any old horizon assignment left in the ECEF render path is a source of
    # pop-in. Ensure that no body/ring visibility is driven by above_horizon.
    if "bodyEntity.show = altitudeDegrees" in source or "bodyEntity.show = body.above_horizon" in source:
        raise RuntimeError("A ramas o atribuire veche de vizibilitate care poate produce pop-in.")
    return source


def main() -> int:
    try:
        root = find_project_root(Path.cwd().resolve())
        app_path = root / "frontend" / "src" / "App.tsx"
        original = app_path.read_text(encoding="utf-8")
        updated = patch_app(original)

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_root = Path.home() / ".eclipse-simulator-backups" / f"celestial-render-stability-{stamp}"
        backup_root.mkdir(parents=True, exist_ok=False)
        backup_path = backup_root / "frontend" / "src" / "App.tsx"
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        backup_path.write_text(original, encoding="utf-8")

        fd, temp_name = tempfile.mkstemp(
            prefix=f".{app_path.name}.", suffix=".tmp", dir=app_path.parent
        )
        temp_path = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(updated)
            os.replace(temp_path, app_path)
        finally:
            if temp_path.exists():
                temp_path.unlink()

        print("[OK] Geometria sferelor/texturile nu mai sunt reconstruite la fiecare raspuns DE440.")
        print("[OK] Proprietatile etichetelor sunt restaurate o singura data, nu la fiecare poll.")
        print("[OK] Vizibilitatea nu mai pulseaza la pragul orizontului; globul face occluderea natural.")
        print("[OK] Pozitiile proxy sunt calculate dupa pozitia camerei din frame-ul curent.")
        print("[OK] Intervalul de polling se calculeaza de la startul requestului, maximum 2 cereri/s.")
        print(f"[OK] Backup: {backup_path}")
        print("Urmatorul pas: npm run build in frontend; apoi reporneste backend-ul si reincarca pagina cu Ctrl+F5.")
        return 0
    except Exception as exc:
        print(f"[EROARE] {exc}", file=sys.stderr)
        print("Nu s-a modificat niciun fisier.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
