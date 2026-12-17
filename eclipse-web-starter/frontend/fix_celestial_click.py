#!/usr/bin/env python3
"""Apply the forgiving Cesium planet-click fix to this frontend.

Recommended use:
  1. Copy this file into eclipse-web-starter/frontend/
  2. cd eclipse-web-starter/frontend
  3. python3 fix_celestial_click.py

It edits only src/App.tsx and makes a timestamped backup first.
"""
from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path

MARKER = "// CELESTIAL_FORGIVING_PICK_V1"


def locate_app() -> Path:
    # Prefer the current working directory (the frontend folder), then the
    # folder containing this script. This also works when called from elsewhere.
    candidates = [Path.cwd() / "src" / "App.tsx", Path(__file__).resolve().parent / "src" / "App.tsx"]
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "Nu gasesc src/App.tsx. Pune scriptul direct in eclipse-web-starter/frontend "
        "si ruleaza-l din acel folder."
    )


def patch(source: str) -> str:
    if MARKER in source:
        raise RuntimeError("Fix-ul pare deja aplicat (marker existent). Nu modific nimic.")

    start = source.find("      const pickAstronomicalBody = (screenPosition: Cartesian2): string | null => {")
    end = source.find("\n      const selectAstronomicalBody = (name: string) => {", start)
    if start < 0 or end < 0:
        raise RuntimeError("Nu am gasit functia pickAstronomicalBody in App.tsx. Fisierul nu pare versiunea asteptata.")

    replacement = r'''      // CELESTIAL_FORGIVING_PICK_V1
      // Select planets using a forgiving screen-space target around each centre.
      const pickAstronomicalBody = (screenPosition: Cartesian2): string | null => {
        const current = activeViewer();
        if (!current) return null;
        const bodies = celestialPositionsRef.current;
        const ray = current.camera.getPickRay(screenPosition);
        if (!ray) return null;

        const direction = Cartesian3.normalize(ray.direction, new Cartesian3());
        const height = Math.max(1, current.canvas.clientHeight);
        const frustum = current.camera.frustum;
        const fovDegrees = 'fov' in frustum && typeof frustum.fov === 'number'
          ? CesiumMath.toDegrees(frustum.fov)
          : 90;

        // Minimum hit radius: 34 CSS pixels. A cap prevents an excessively
        // large target when the camera is zoomed very far out.
        const MIN_PICK_RADIUS_PX = 34;
        const MAX_PICK_RADIUS_PX = 86;
        const pixelsPerDegree = height / Math.max(fovDegrees, 0.00001);
        const forgivingAngleDeg = MIN_PICK_RADIUS_PX / pixelsPerDegree;
        const maximumAngleDeg = MAX_PICK_RADIUS_PX / pixelsPerDegree;

        let best: {
          name: string;
          insidePhysicalDisc: boolean;
          angle: number;
          distance: number;
        } | null = null;

        for (const [name, body] of Object.entries(bodies)) {
          if (!(name in ASTRONOMICAL_RADII_KM)) continue;
          const renderPosition = celestialRenderPositionsRef.current[name];
          if (!renderPosition) continue;

          const cameraToBody = Cartesian3.subtract(
            renderPosition,
            current.camera.positionWC,
            new Cartesian3(),
          );
          const distance = Cartesian3.magnitude(cameraToBody);
          if (!(distance > 0)) continue;
          Cartesian3.divideByScalar(cameraToBody, distance, cameraToBody);

          const dot = clamp(Cartesian3.dot(direction, cameraToBody), -1, 1);
          const angle = CesiumMath.toDegrees(Math.acos(dot));
          const physicalRadiusDeg = Math.atan2(
            body.physical_radius_km,
            Math.max(body.distance_km, 1),
          ) * CesiumMath.DEGREES_PER_RADIAN;
          const effectiveRadiusDeg = Math.min(
            maximumAngleDeg,
            Math.max(physicalRadiusDeg, forgivingAngleDeg),
          );
          if (angle > effectiveRadiusDeg) continue;

          const candidate = {
            name,
            insidePhysicalDisc: angle <= physicalRadiusDeg,
            angle,
            distance,
          };

          // A hit on the actual visible disc wins. Outside it, choose the
          // closest apparent centre; use distance as a stable tie-breaker.
          if (!best
            || (candidate.insidePhysicalDisc && !best.insidePhysicalDisc)
            || (candidate.insidePhysicalDisc === best.insidePhysicalDisc
              && (candidate.angle < best.angle - 0.0001
                || (Math.abs(candidate.angle - best.angle) <= 0.0001
                  && candidate.distance < best.distance)))) {
            best = candidate;
          }
        }
        return best?.name ?? null;
      };
'''
    result = source[:start] + replacement + source[end:]

    left_click_end = "      }, ScreenSpaceEventType.LEFT_CLICK);"
    idx = result.find(left_click_end, start)
    if idx < 0:
        raise RuntimeError("Nu am gasit inchiderea handler-ului LEFT_CLICK.")
    insertion_end = idx + len(left_click_end)
    right_click = r'''
      // Right-click also selects a planet, but never teleports the drone.
      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        const astronomicalHit = pickAstronomicalBody(movement.position);
        if (astronomicalHit) selectAstronomicalBody(astronomicalHit);
      }, ScreenSpaceEventType.RIGHT_CLICK);'''
    return result[:insertion_end] + right_click + result[insertion_end:]


def main() -> int:
    try:
        app = locate_app()
        original = app.read_text(encoding="utf-8")
        updated = patch(original)

        timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = app.with_name(f"{app.name}.backup-click-fix-{timestamp}")
        shutil.copy2(app, backup)
        app.write_text(updated, encoding="utf-8", newline="")

        print("OK: fix-ul pentru selectia planetelor a fost aplicat.")
        print(f"Frontend: {app.parent.parent}")
        print(f"Fisier modificat: {app}")
        print(f"Backup: {backup}")
        print("Click stanga: selectie permisiva + teleportarea existenta in Top View.")
        print("Click dreapta: selectie permisiva a planetelor, fara teleportare.")
        print("Raza minima de selectie: 34 px in jurul centrului planetei.")
        return 0
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
