#!/usr/bin/env python3
"""Restore proper overhead zoom and add mouse-drag panning to Eclipse Simulator.

Copy this script into eclipse-web-starter/frontend/ and run:
    python fix_overhead_camera.py

Only src/App.tsx is modified. A timestamped backup is created first.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
import shutil

MARKER = "OVERHEAD_CAMERA_PAN_ZOOM_V1"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one matching source block, found {count}. "
            "No project files were modified. Your App.tsx may differ; send it to me "
            "and I will adapt the patch."
        )
    return source.replace(old, new, 1)


def locate_frontend() -> Path:
    here = Path(__file__).resolve().parent
    candidates = [here, Path.cwd(), here.parent / "frontend", Path.cwd() / "frontend"]
    for candidate in candidates:
        candidate = candidate.resolve()
        if (candidate / "src/App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Nu gasesc src/App.tsx. Pune fix_overhead_camera.py in "
        "eclipse-web-starter/frontend/ si ruleaza-l de acolo."
    )


def main() -> int:
    frontend = locate_frontend()
    app_path = frontend / "src/App.tsx"
    app = app_path.read_text(encoding="utf-8")

    """if MARKER in app:
        print("Overhead pan/zoom patch is already installed. No files changed.")
        return 0"""

    updated = app

    # The original code already declared these limits, but never used them to
    # drive the overhead camera. Extend the maximum to 100,000 km for a wider
    # space/Earth overview.
    updated = replace_once(
        updated,
        "const OVERHEAD_CAMERA_MAX_HEIGHT_M = 20_000_000;",
        "const OVERHEAD_CAMERA_MAX_HEIGHT_M = 2_000_000_000; // 2,000,000 km · wide Earth overview",
        "Extend overhead zoom range",
    )

    # Store drag gesture data independently from the drone-look gesture.
    updated = replace_once(
        updated,
        "  const dronePointerRef = useRef({ active: false, dx: 0, dy: 0 });",
        "  const dronePointerRef = useRef({ active: false, dx: 0, dy: 0 });\n"
        "  // OVERHEAD_CAMERA_PAN_ZOOM_V1 · map drag state; separate from flight look.\n"
        "  const overheadPanRef = useRef({ active: false, lastX: 0, lastY: 0, moved: false });",
        "Add overhead drag state",
    )

    old_zoom = """  const zoomBy = useCallback((direction: -1 | 1) => {
    // Global zoom is optical in every camera mode, with or without a target.
    // FOV changes only; camera position, chase distance and drone altitude stay put.
    setOpticsFovValue(
      clamp(opticsFovRef.current * (direction > 0 ? 1.25 : 0.8), 0.00001, 135),
    );
  }, [setOpticsFovValue]);"""
    new_zoom = """  // OVERHEAD_CAMERA_PAN_ZOOM_V1 · in top view zoom by moving the camera along
  // the local nadir axis. FOV-only zoom cannot produce a useful full-Earth view.
  const scaleOverheadCameraHeight = useCallback((factor: number) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed() || !Number.isFinite(factor) || factor <= 0) return;
    overheadCameraHeightRef.current = clamp(
      overheadCameraHeightRef.current * factor,
      OVERHEAD_CAMERA_MIN_HEIGHT_M,
      OVERHEAD_CAMERA_MAX_HEIGHT_M,
    );
    viewer.scene.requestRender();
  }, []);

  const zoomBy = useCallback((direction: -1 | 1) => {
    if (cameraModeRef.current === 'overhead') {
      scaleOverheadCameraHeight(direction > 0 ? 1.25 : 0.8);
      return;
    }
    // All non-overhead modes retain the existing optical/FOV zoom behaviour.
    setOpticsFovValue(
      clamp(opticsFovRef.current * (direction > 0 ? 1.25 : 0.8), 0.00001, 135),
    );
  }, [setOpticsFovValue, scaleOverheadCameraHeight]);"""
    updated = replace_once(updated, old_zoom, new_zoom, "Replace overhead zoom behaviour")

    # Switch wheel zoom to camera height in overhead mode; retain FOV zoom in
    # ground/FPV/orbit/LEO/GEO modes.
    old_wheel = """        event.preventDefault();
        const multiplier = Math.exp(event.deltaY * 0.0012);
        // Wheel zoom always changes FOV, in ground/overhead mode and whether
        // a celestial target is selected or not. It never translates the camera.
        const currentViewer = activeViewer();
        const frustum = currentViewer?.camera.frustum;
        const actualFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
          ? CesiumMath.toDegrees(frustum.fov)
          : opticsFovRef.current;
        setOpticsFovValue(clamp(actualFov * multiplier, 0.00001, 135));"""
    new_wheel = """        event.preventDefault();
        const multiplier = Math.exp(event.deltaY * 0.0012);
        if (cameraModeRef.current === 'overhead') {
          // Wheel down raises the nadir camera; wheel up lowers it.
          scaleOverheadCameraHeight(multiplier);
          return;
        }
        // Other modes keep their established optical/FOV zoom behaviour.
        const currentViewer = activeViewer();
        const frustum = currentViewer?.camera.frustum;
        const actualFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
          ? CesiumMath.toDegrees(frustum.fov)
          : opticsFovRef.current;
        setOpticsFovValue(clamp(actualFov * multiplier, 0.00001, 135));"""
    updated = replace_once(updated, old_wheel, new_wheel, "Route mouse wheel to overhead height zoom")

    # Add overhead panning while preserving the original mouse-look for all
    # other camera modes. Pan is applied to the observer's geodetic position;
    # stepDrone already converts that position into the stable camera ENU frame.
    old_pointer = """      onPointerDown = (event) => {
        if (event.button !== 0) return;
        if ((event.target as HTMLElement | null)?.closest(
          '.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .astronomical-telemetry-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'
        )) return;

        if (opticsModeRef.current && opticsTargetRef.current !== 'Free (None)') {
          // A click on the 3D scene is the explicit "unlock" gesture.
          setOpticsOpen(false);
          restoreOpticsCamera();
          setOpticsMessage('Tracking released. Free drone camera controls are active.');
        }

        if (cameraModeRef.current === 'overhead') return;
        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        host.setPointerCapture?.(event.pointerId);
      };
      onPointerMove = (event) => {
        if (!dronePointerRef.current.active || event.buttons === 0) return;
        dronePointerRef.current.dx += event.movementX;
        dronePointerRef.current.dy += event.movementY;
      };
      onPointerUp = () => { dronePointerRef.current.active = false; };"""

    new_pointer = """      onPointerDown = (event) => {
        if (event.button !== 0) return;
        if ((event.target as HTMLElement | null)?.closest(
          '.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .astronomical-telemetry-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'
        )) return;

        if (opticsModeRef.current && opticsTargetRef.current !== 'Free (None)') {
          // A click on the 3D scene is the explicit "unlock" gesture.
          setOpticsOpen(false);
          restoreOpticsCamera();
          setOpticsMessage('Tracking released. Free drone camera controls are active.');
        }

        if (cameraModeRef.current === 'overhead') {
          overheadPanRef.current.active = true;
          overheadPanRef.current.lastX = event.clientX;
          overheadPanRef.current.lastY = event.clientY;
          overheadPanRef.current.moved = false;
          host.style.cursor = 'grabbing';
          event.preventDefault();
          host.setPointerCapture?.(event.pointerId);
          return;
        }
        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        host.setPointerCapture?.(event.pointerId);
      };
      onPointerMove = (event) => {
        if (overheadPanRef.current.active) {
          if (event.buttons === 0) {
            overheadPanRef.current.active = false;
            host.style.cursor = 'grab';
            return;
          }

          const dx = event.clientX - overheadPanRef.current.lastX;
          const dy = event.clientY - overheadPanRef.current.lastY;
          overheadPanRef.current.lastX = event.clientX;
          overheadPanRef.current.lastY = event.clientY;
          if (Math.abs(dx) + Math.abs(dy) < 0.01) return;
          if (Math.abs(dx) + Math.abs(dy) >= 1.5) overheadPanRef.current.moved = true;

          const currentViewer = activeViewer();
          const state = droneStateRef.current;
          if (!currentViewer || !state) return;

          const canvasHeight = Math.max(1, currentViewer.canvas.clientHeight);
          const aspect = Math.max(0.01, currentViewer.canvas.clientWidth / canvasHeight);
          const frustum = currentViewer.camera.frustum;
          const horizontalOrVerticalFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
            ? frustum.fov
            : CesiumMath.toRadians(90);
          const verticalFov = aspect >= 1
            ? 2 * Math.atan(Math.tan(horizontalOrVerticalFov / 2) / aspect)
            : horizontalOrVerticalFov;
          const observerHeightAboveGround = Math.max(0, state.altitude - droneReferenceElevationRef.current);
          const cameraHeight = Math.max(
            OVERHEAD_CAMERA_MIN_HEIGHT_M,
            overheadCameraHeightRef.current + observerHeightAboveGround,
          );
          const metresPerPixel = (2 * cameraHeight * Math.tan(verticalFov / 2)) / canvasHeight;

          // Dragging the map right moves the observer west; dragging down moves
          // the observer north, so the globe follows the pointer like a map.
          const eastMetres = -dx * metresPerPixel;
          const northMetres = dy * metresPerPixel;
          const latitudeRad = CesiumMath.toRadians(state.latitude);
          const sinLatitude = Math.sin(latitudeRad);
          const eccentricitySquared = 6.69437999014e-3;
          const w = 1 - eccentricitySquared * sinLatitude * sinLatitude;
          const meridionalRadius = 6378137.0 * (1 - eccentricitySquared) / Math.pow(w, 1.5);
          const primeVerticalRadius = 6378137.0 / Math.sqrt(w);
          const nextLatitudeRad = latitudeRad + northMetres / meridionalRadius;
          state.latitude = clamp(CesiumMath.toDegrees(nextLatitudeRad), -89.9, 89.9);
          const longitudeScale = Math.max(0.01, Math.cos(latitudeRad));
          state.longitude = wrapLongitude(
            state.longitude + CesiumMath.toDegrees(eastMetres / (primeVerticalRadius * longitudeScale)),
          );
          state.velocityEast = 0;
          state.velocityNorth = 0;
          state.velocityUp = 0;
          setLatitude(state.latitude.toFixed(5));
          setLongitude(state.longitude.toFixed(5));
          currentViewer.scene.requestRender();
          return;
        }

        if (!dronePointerRef.current.active || event.buttons === 0) return;
        dronePointerRef.current.dx += event.movementX;
        dronePointerRef.current.dy += event.movementY;
      };
      onPointerUp = () => {
        dronePointerRef.current.active = false;
        overheadPanRef.current.active = false;
        if (cameraModeRef.current === 'overhead') host.style.cursor = 'grab';
      };"""
    updated = replace_once(updated, old_pointer, new_pointer, "Enable overhead map dragging")

    # Cesium's LEFT_CLICK action is also the overhead teleport action. Suppress
    # that action after a drag so releasing the mouse does not teleport the drone.
    updated = replace_once(
        updated,
        "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n"
        "        if (selectAstronomicalBodyAt(movement.position)) return;\n"
        "        if (cameraModeRef.current !== 'overhead') return;",
        "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n"
        "        if (cameraModeRef.current === 'overhead' && overheadPanRef.current.moved) {\n"
        "          overheadPanRef.current.moved = false;\n"
        "          return; // A drag pans the map; it is not a click-to-teleport.\n"
        "        }\n"
        "        if (selectAstronomicalBodyAt(movement.position)) return;\n"
        "        if (cameraModeRef.current !== 'overhead') return;",
        "Prevent drag from triggering overhead teleport",
    )

    # Teach users that top view now supports drag-to-pan.
    updated = replace_once(
        updated,
        "            <span>CLICK TERRAIN · TELEPORT DRONE</span>\n"
        "            <span>SCROLL OR ± · ZOOM</span>\n"
        "            <span>TOP-DOWN · NADIR</span>",
        "            <span>DRAG MAP · PAN / CLICK · TELEPORT DRONE</span>\n"
        "            <span>SCROLL OR ± · ZOOM</span>\n"
        "            <span>TOP-DOWN · NADIR</span>",
        "Update overhead controls hint",
    )

    # Tag the patch so a second run is harmless.
    updated = updated.replace(
        "export default function App() {",
        "// OVERHEAD_CAMERA_PAN_ZOOM_V1\nexport default function App() {",
        1,
    )

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(app_path.name + f".backup-overhead-pan-zoom-{timestamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")

    print("Overhead camera fix installed successfully.")
    print(f"Updated: {app_path}")
    print(f"Backup:  {backup}")
    print("Changes: altitude-based overhead zoom (2 m–100,000 km), mouse drag-to-pan, and drag/click separation.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
