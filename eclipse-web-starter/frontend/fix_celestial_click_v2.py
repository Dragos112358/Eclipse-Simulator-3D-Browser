#!/usr/bin/env python3
"""Upgrade forgiving planet picking to accept normal/left/right clicks.

Run from eclipse-web-starter/frontend:
    python3 fix_celestial_click_v2.py

Edits only src/App.tsx and creates a timestamped backup first.
"""
from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path

V1_MARKER = "// CELESTIAL_FORGIVING_PICK_V1"
V2_MARKER = "// CELESTIAL_FORGIVING_PICK_V2"


def locate_app() -> Path:
    candidates = [
        Path.cwd() / "src" / "App.tsx",
        Path(__file__).resolve().parent / "src" / "App.tsx",
    ]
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


def apply_v1_if_needed(source: str) -> str:
    """Support both a clean repo checkout and the user's already-patched V1."""
    if V1_MARKER in source or V2_MARKER in source:
        return source

    start = source.find("      const pickAstronomicalBody = (screenPosition: Cartesian2): string | null => {")
    end = source.find("\n      const selectAstronomicalBody = (name: string) => {", start)
    if start < 0 or end < 0:
        raise RuntimeError("Nu am gasit functia pickAstronomicalBody in App.tsx.")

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
        const MIN_PICK_RADIUS_PX = 34;
        const MAX_PICK_RADIUS_PX = 86;
        const pixelsPerDegree = height / Math.max(fovDegrees, 0.00001);
        const forgivingAngleDeg = MIN_PICK_RADIUS_PX / pixelsPerDegree;
        const maximumAngleDeg = MAX_PICK_RADIUS_PX / pixelsPerDegree;

        let best: { name: string; insidePhysicalDisc: boolean; angle: number; distance: number } | null = null;
        for (const [name, body] of Object.entries(bodies)) {
          if (!(name in ASTRONOMICAL_RADII_KM)) continue;
          const renderPosition = celestialRenderPositionsRef.current[name];
          if (!renderPosition) continue;
          const cameraToBody = Cartesian3.subtract(renderPosition, current.camera.positionWC, new Cartesian3());
          const distance = Cartesian3.magnitude(cameraToBody);
          if (!(distance > 0)) continue;
          Cartesian3.divideByScalar(cameraToBody, distance, cameraToBody);
          const dot = clamp(Cartesian3.dot(direction, cameraToBody), -1, 1);
          const angle = CesiumMath.toDegrees(Math.acos(dot));
          const physicalRadiusDeg = Math.atan2(body.physical_radius_km, Math.max(body.distance_km, 1)) * CesiumMath.DEGREES_PER_RADIAN;
          const effectiveRadiusDeg = Math.min(maximumAngleDeg, Math.max(physicalRadiusDeg, forgivingAngleDeg));
          if (angle > effectiveRadiusDeg) continue;
          const candidate = { name, insidePhysicalDisc: angle <= physicalRadiusDeg, angle, distance };
          if (!best
            || (candidate.insidePhysicalDisc && !best.insidePhysicalDisc)
            || (candidate.insidePhysicalDisc === best.insidePhysicalDisc
              && (candidate.angle < best.angle - 0.0001
                || (Math.abs(candidate.angle - best.angle) <= 0.0001 && candidate.distance < best.distance)))) {
            best = candidate;
          }
        }
        return best?.name ?? null;
      };
'''
    source = source[:start] + replacement + source[end:]

    left_end = "      }, ScreenSpaceEventType.LEFT_CLICK);"
    idx = source.find(left_end, start)
    if idx < 0:
        raise RuntimeError("Nu am gasit handler-ul LEFT_CLICK din App.tsx.")
    idx += len(left_end)
    right_handler = r'''
      // Right-click fallback from V1; upgraded to share the same deduplicated picker in V2.
      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        const astronomicalHit = pickAstronomicalBody(movement.position);
        if (astronomicalHit) selectAstronomicalBody(astronomicalHit);
      }, ScreenSpaceEventType.RIGHT_CLICK);'''
    return source[:idx] + right_handler + source[idx:]


def upgrade_to_v2(source: str) -> str:
    if V2_MARKER in source:
        raise RuntimeError("Fix-ul V2 este deja aplicat. Nu modific nimic.")
    if V1_MARKER not in source:
        raise RuntimeError("Nu am putut pregati versiunea V1 a functiei de selectie.")

    # Add native-event handler variables to the effect's existing listener list.
    old_decl = "    let onPointerUp: (() => void) | null = null;"
    new_decl = old_decl + """
    let onNativeCanvasClick: ((event: MouseEvent) => void) | null = null;
    let onNativeCanvasContextMenu: ((event: MouseEvent) => void) | null = null;
    let onNativeCanvasAuxClick: ((event: MouseEvent) => void) | null = null;"""
    if source.count(old_decl) != 1:
        raise RuntimeError("Nu am gasit declaratia asteptata onPointerUp pentru cleanup.")
    source = source.replace(old_decl, new_decl, 1)

    # One shared handler serves Cesium LEFT/RIGHT_CLICK and native browser click events.
    anchor = """        setAstronomicalTelemetryOpen(true);
      };

      clickHandler = new ScreenSpaceEventHandler(viewer.scene.canvas);"""
    helper = r'''        setAstronomicalTelemetryOpen(true);
      };

      // CELESTIAL_FORGIVING_PICK_V2
      // All input paths use one picker; duplicate Cesium/native events are coalesced.
      let lastCelestialPick: { name: string; at: number } | null = null;
      const selectAstronomicalBodyAt = (position: Cartesian2): boolean => {
        const name = pickAstronomicalBody(position);
        if (!name) return false;
        const now = performance.now();
        if (lastCelestialPick?.name === name && now - lastCelestialPick.at < 280) return true;
        lastCelestialPick = { name, at: now };
        selectAstronomicalBody(name);
        return true;
      };

      clickHandler = new ScreenSpaceEventHandler(viewer.scene.canvas);'''
    if source.count(anchor) != 1:
        raise RuntimeError("Nu am gasit locul unde se initializeaza handler-ul Cesium.")
    source = source.replace(anchor, helper, 1)

    old_left_prefix = r'''        const astronomicalHit = pickAstronomicalBody(movement.position);
        if (astronomicalHit) {
          selectAstronomicalBody(astronomicalHit);
          return;
        }'''
    if source.count(old_left_prefix) != 1:
        raise RuntimeError("Nu am gasit logica initiala de selectie din LEFT_CLICK.")
    source = source.replace(old_left_prefix, "        if (selectAstronomicalBodyAt(movement.position)) return;", 1)

    old_right = r'''      // Right-click fallback from V1; upgraded to share the same deduplicated picker in V2.
      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        const astronomicalHit = pickAstronomicalBody(movement.position);
        if (astronomicalHit) selectAstronomicalBody(astronomicalHit);
      }, ScreenSpaceEventType.RIGHT_CLICK);'''
    new_right = r'''      // Cesium right-click selects planets too, without triggering map teleport.
      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        selectAstronomicalBodyAt(movement.position);
      }, ScreenSpaceEventType.RIGHT_CLICK);

      // Native browser events provide the familiar single-click behaviour (like a link)
      // and a fallback in case Cesium's input handler misses a click after pointer capture.
      const canvas = viewer.scene.canvas;
      const positionFromMouseEvent = (event: MouseEvent): Cartesian2 => {
        const rect = canvas.getBoundingClientRect();
        return new Cartesian2(event.clientX - rect.left, event.clientY - rect.top);
      };
      const isInsideCanvas = (position: Cartesian2): boolean =>
        position.x >= 0 && position.y >= 0 &&
        position.x <= canvas.clientWidth && position.y <= canvas.clientHeight;

      onNativeCanvasClick = (event) => {
        if (event.button !== 0) return;
        const position = positionFromMouseEvent(event);
        if (isInsideCanvas(position)) selectAstronomicalBodyAt(position);
      };
      onNativeCanvasContextMenu = (event) => {
        const position = positionFromMouseEvent(event);
        if (!isInsideCanvas(position)) return;
        event.preventDefault();
        selectAstronomicalBodyAt(position);
      };
      onNativeCanvasAuxClick = (event) => {
        if (event.button !== 2) return;
        const position = positionFromMouseEvent(event);
        if (!isInsideCanvas(position)) return;
        event.preventDefault();
        selectAstronomicalBodyAt(position);
      };
      // Listen on the host as well as Cesium's canvas: pointer capture can retarget
      // the browser's final click event to the host element.
      host.addEventListener('click', onNativeCanvasClick);
      host.addEventListener('contextmenu', onNativeCanvasContextMenu);
      host.addEventListener('auxclick', onNativeCanvasAuxClick);'''
    # The previously supplied V1 script used this slightly different comment.
    source = source.replace(
        "// Right-click also selects a planet, but never teleports the drone.",
        "// Right-click fallback from V1; upgraded to share the same deduplicated picker in V2.",
        1,
    )
    if source.count(old_right) != 1:
        raise RuntimeError("Nu am gasit handler-ul RIGHT_CLICK din versiunea anterioara.")
    source = source.replace(old_right, new_right, 1)

    # Remove native listeners when React tears down the Cesium viewer.
    cleanup_anchor = "      if (onWheel) host.removeEventListener('wheel', onWheel);"
    cleanup_replacement = cleanup_anchor + """
      if (onNativeCanvasClick) host.removeEventListener('click', onNativeCanvasClick);
      if (onNativeCanvasContextMenu) host.removeEventListener('contextmenu', onNativeCanvasContextMenu);
      if (onNativeCanvasAuxClick) host.removeEventListener('auxclick', onNativeCanvasAuxClick);"""
    if source.count(cleanup_anchor) != 1:
        raise RuntimeError("Nu am gasit blocul de cleanup al listener-elor frontend.")
    source = source.replace(cleanup_anchor, cleanup_replacement, 1)

    return source


def main() -> int:
    try:
        app = locate_app()
        original = app.read_text(encoding="utf-8")
        staged = apply_v1_if_needed(original)
        updated = upgrade_to_v2(staged)

        timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = app.with_name(f"{app.name}.backup-click-v2-{timestamp}")
        shutil.copy2(app, backup)
        app.write_text(updated, encoding="utf-8", newline="")

        print("OK: selectia planetelor a fost actualizata la V2.")
        print(f"Fisier modificat: {app}")
        print(f"Backup: {backup}")
        print("Click stanga / click normal: selecteaza planeta (inclusiv evenimentul nativ al browserului).")
        print("Click dreapta: selecteaza planeta si nu mai deschide meniul contextual peste scena.")
        print("Click dreapta nu teleporteaza drona; click stanga pastreaza teleportarea existenta in Top View.")
        print("Raza de selectie ramane permisiva: minimum 34 px, cu limita maxima de 86 px.")
        return 0
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
