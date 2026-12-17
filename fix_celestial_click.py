#!/usr/bin/env python3
"""Patch Cesium planet picking in eclipse-web-starter/frontend/src/App.tsx.

Run from anywhere:
    python fix_celestial_click.py [path-to-repo-or-frontend]

The script only edits the active frontend App.tsx, creates a timestamped backup,
adds a forgiving screen-space picking radius, and binds both left and right click
for astronomical body selection. It does not access GitHub or change remote files.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path


DEFAULT_RELATIVE = Path("eclipse-web-starter/frontend/src/App.tsx")
MARKER = "// CELESTIAL_FORGIVING_PICK_V1"


def locate_app(root: Path) -> Path:
    candidates = [
        root / DEFAULT_RELATIVE,
        root / "frontend/src/App.tsx",
        root / "src/App.tsx",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    # Also allow the user to pass the frontend folder itself.
    matches = list(root.glob("**/frontend/src/App.tsx"))
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise RuntimeError(
            "Am găsit mai multe App.tsx. Rulează scriptul cu calea exactă către repo "
            "sau frontend pentru a evita modificarea unei copii istorice."
        )
    raise FileNotFoundError(
        f"Nu găsesc {DEFAULT_RELATIVE} în {root}. Dă ca argument folderul repo-ului."
    )


def patch(source: str) -> str:
    if MARKER in source:
        raise RuntimeError("Patch-ul pare deja aplicat (marker existent). Nu modific nimic.")

    start = source.find("      const pickAstronomicalBody = (screenPosition: Cartesian2): string | null => {")
    end = source.find("\n      const selectAstronomicalBody = (name: string) => {", start)
    if start < 0 or end < 0:
        raise RuntimeError("Nu am găsit funcția pickAstronomicalBody în forma așteptată.")

    replacement = r'''      // CELESTIAL_FORGIVING_PICK_V1
      // A planet is selectable from a generous screen-space area around its
      // rendered centre. The physical disc still wins when the cursor is on it.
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

        // The click target is at least 34 px in radius (68 px diameter),
        // even when a planet itself is only a few pixels wide. This deliberately
        // makes picking forgiving without making the whole sky one target.
        const MIN_PICK_RADIUS_PX = 34;
        const MAX_PICK_RADIUS_PX = 86;
        const pixelsPerDegree = height / Math.max(fovDegrees, 0.00001);
        const fallbackAngleDeg = (MIN_PICK_RADIUS_PX / pixelsPerDegree);
        const maximumAngleDeg = (MAX_PICK_RADIUS_PX / pixelsPerDegree);

        let best: {
          name: string;
          insidePhysicalDisc: boolean;
          angle: number;
          distance: number;
          radius: number;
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
            Math.max(physicalRadiusDeg, fallbackAngleDeg),
          );
          if (angle > effectiveRadiusDeg) continue;

          const candidate = {
            name,
            insidePhysicalDisc: angle <= physicalRadiusDeg,
            angle,
            distance,
            radius: body.physical_radius_km,
          };

          // Prefer an actual hit on the apparent disc. Otherwise select the
          // closest centre among the forgiving hit zones; distance/radius break
          // near-ties deterministically when planets visually overlap.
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

    # Keep one shared selection/teleport handler, but allow right click to select
    # planets too. Right-click on the Earth remains a no-op (no accidental teleport).
    original_end = "      }, ScreenSpaceEventType.LEFT_CLICK);"
    idx = result.find(original_end, start)
    if idx < 0:
        raise RuntimeError("Nu am găsit închiderea handler-ului LEFT_CLICK.")
    insertion_end = idx + len(original_end)
    right_click = r'''
      // Right-click is an additional planet-selection gesture. It intentionally
      // does not run the overhead Earth teleport logic.
      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        const astronomicalHit = pickAstronomicalBody(movement.position);
        if (astronomicalHit) selectAstronomicalBody(astronomicalHit);
      }, ScreenSpaceEventType.RIGHT_CLICK);'''
    result = result[:insertion_end] + right_click + result[insertion_end:]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Make Cesium planet picking more forgiving.")
    parser.add_argument(
        "project_dir",
        nargs="?",
        default=".",
        help="Folderul rădăcină al repo-ului (implicit: directorul curent).",
    )
    args = parser.parse_args()

    root = Path(args.project_dir).expanduser().resolve()
    if not root.is_dir():
        print(f"EROARE: folderul nu există: {root}", file=sys.stderr)
        return 2

    try:
        app = locate_app(root)
        original = app.read_text(encoding="utf-8")
        updated = patch(original)

        timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = app.with_name(f"{app.name}.backup-click-fix-{timestamp}")
        shutil.copy2(app, backup)
        app.write_text(updated, encoding="utf-8", newline="")

        print("OK: picking-ul planetelor a fost modificat.")
        print(f"Fișier:  {app}")
        print(f"Backup:  {backup}")
        print("Click stânga: selectează planeta și păstrează teleportarea în top view.")
        print("Click dreapta: selectează planeta fără teleportarea dronei.")
        print("Zonă de selecție: minimum 34 px rază în jurul centrului planetei.")
        print("Repornește serverul Vite dacă nu se actualizează automat.")
        return 0
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
