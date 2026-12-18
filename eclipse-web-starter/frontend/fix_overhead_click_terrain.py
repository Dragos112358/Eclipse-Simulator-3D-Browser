#!/usr/bin/env python3
"""Fix overhead click-vs-drag classification and terrain-correct teleporting.

Run from eclipse-web-starter/frontend:
    python3 fix_overhead_click_terrain.py

Changes only src/App.tsx and writes a timestamped backup first.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

MARKER = "OVERHEAD_CLICK_TERRAIN_FIX_V1"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one matching source block, found {count}. "
            "No project files were modified. This patch expects the previously "
            "installed OVERHEAD_CAMERA_PAN_ZOOM_V1 patch."
        )
    return source.replace(old, new, 1)


def replace_region(source: str, start_anchor: str, end_anchor: str, new: str, label: str) -> str:
    start_count = source.count(start_anchor)
    if start_count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one start anchor, found {start_count}. "
            "No project files were modified."
        )
    start = source.index(start_anchor)
    end = source.find(end_anchor, start)
    if end < 0:
        raise RuntimeError(f"{label}: end anchor was not found. No project files were modified.")
    return source[:start] + new + source[end:]


def locate_frontend() -> Path:
    here = Path(__file__).resolve().parent
    cwd = Path.cwd()
    candidates = [here, cwd, here.parent / "frontend", cwd / "frontend"]
    for candidate in candidates:
        candidate = candidate.resolve()
        if (candidate / "src" / "App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Nu gasesc src/App.tsx. Pune scriptul in eclipse-web-starter/frontend "
        "si ruleaza-l de acolo."
    )


TERRAIN_HELPER_ANCHOR = """async function sampleGroundHeight(
  provider: CesiumTerrainProvider,
  longitude: number,
  latitude: number,
): Promise<number | null> {
  const positions = await sampleTerrainMostDetailed(
    provider,
    [Cartographic.fromDegrees(longitude, latitude)],
    true,
  );
  const height = positions[0]?.height;
  return typeof height === 'number' && Number.isFinite(height) ? height : null;
}
"""

TERRAIN_RETRY_HELPER = TERRAIN_HELPER_ANCHOR + """
// OVERHEAD_CLICK_TERRAIN_FIX_V1 · sample the highest available terrain LOD.
// A failed/empty sample is retried; we never silently treat the ellipsoid as ground.
async function sampleGroundHeightWithRetry(
  provider: CesiumTerrainProvider,
  longitude: number,
  latitude: number,
  attempts = 3,
): Promise<number> {
  let lastError: unknown = null;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      const height = await sampleGroundHeight(provider, longitude, latitude);
      if (height !== null) return height;
      lastError = new Error('Terrain provider returned no finite elevation.');
    } catch (error) {
      lastError = error;
    }
    if (attempt + 1 < attempts) {
      await new Promise<void>((resolve) => window.setTimeout(resolve, 300 * (attempt + 1)));
    }
  }
  throw new Error(`Terrain elevation could not be sampled after ${attempts} attempts: ${errorMessage(lastError)}`);
}
"""

NEW_POINTER_HANDLERS = """      onPointerDown = (event) => {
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
          const mapState = droneStateRef.current;
          overheadPanRef.current.active = true;
          overheadPanRef.current.moved = false;
          overheadPanRef.current.startX = event.clientX;
          overheadPanRef.current.startY = event.clientY;
          overheadPanRef.current.lastX = event.clientX;
          overheadPanRef.current.lastY = event.clientY;
          overheadPanRef.current.startLatitude = mapState?.latitude ?? 0;
          overheadPanRef.current.startLongitude = mapState?.longitude ?? 0;
          // Do NOT capture the pointer or pan on pointer-down. A normal click
          // must reach Cesium's LEFT_CLICK handler and remain a teleport.
          host.style.cursor = 'grab';
          return;
        }
        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        host.setPointerCapture?.(event.pointerId);
      };
      onPointerMove = (event) => {
        if (overheadPanRef.current.active) {
          if (event.buttons === 0) return;
          const totalDx = event.clientX - overheadPanRef.current.startX;
          const totalDy = event.clientY - overheadPanRef.current.startY;
          const totalDistance = Math.hypot(totalDx, totalDy);

          // 6 CSS pixels of tolerance separates an ordinary hand-jittered click
          // from a deliberate map drag. Until then the globe does not move.
          if (!overheadPanRef.current.moved && totalDistance < 6) {
            overheadPanRef.current.lastX = event.clientX;
            overheadPanRef.current.lastY = event.clientY;
            return;
          }
          if (!overheadPanRef.current.moved) {
            overheadPanRef.current.moved = true;
            host.style.cursor = 'grabbing';
            // Include the movement accumulated while crossing the drag threshold.
            overheadPanRef.current.lastX = overheadPanRef.current.startX;
            overheadPanRef.current.lastY = overheadPanRef.current.startY;
          }

          const dx = event.clientX - overheadPanRef.current.lastX;
          const dy = event.clientY - overheadPanRef.current.lastY;
          overheadPanRef.current.lastX = event.clientX;
          overheadPanRef.current.lastY = event.clientY;
          if (Math.abs(dx) + Math.abs(dy) < 0.01) return;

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
          // the observer north. Use a geodesic step so large zoom levels and
          // high latitudes do not make the linear lat/lon approximation explode.
          const eastMetres = -dx * metresPerPixel;
          const northMetres = dy * metresPerPixel;
          const travelMetres = Math.hypot(eastMetres, northMetres);
          if (travelMetres > 0) {
            const earthMeanRadiusM = 6_371_008.8;
            const angularDistance = (travelMetres / earthMeanRadiusM) % (Math.PI * 2);
            const bearing = Math.atan2(eastMetres, northMetres);
            const latitude1 = CesiumMath.toRadians(state.latitude);
            const longitude1 = CesiumMath.toRadians(state.longitude);
            const latitude2 = Math.asin(clamp(
              Math.sin(latitude1) * Math.cos(angularDistance) +
              Math.cos(latitude1) * Math.sin(angularDistance) * Math.cos(bearing),
              -1,
              1,
            ));
            const longitude2 = longitude1 + Math.atan2(
              Math.sin(bearing) * Math.sin(angularDistance) * Math.cos(latitude1),
              Math.cos(angularDistance) - Math.sin(latitude1) * Math.sin(latitude2),
            );
            state.latitude = clamp(CesiumMath.toDegrees(latitude2), -89.9, 89.9);
            state.longitude = wrapLongitude(CesiumMath.toDegrees(longitude2));
          }
          state.velocityEast = 0;
          state.velocityNorth = 0;
          state.velocityUp = 0;
          setLatitude(state.latitude.toFixed(5));
          setLongitude(state.longitude.toFixed(5));
          currentViewer.scene.requestRender();
          event.preventDefault();
          return;
        }

        if (!dronePointerRef.current.active || event.buttons === 0) return;
        dronePointerRef.current.dx += event.movementX;
        dronePointerRef.current.dy += event.movementY;
      };
      onPointerUp = () => {
        dronePointerRef.current.active = false;

        if (cameraModeRef.current === 'overhead') {
          const wasMapDrag = overheadPanRef.current.active && overheadPanRef.current.moved;
          const state = droneStateRef.current;
          const provider = terrainProviderRef.current;
          const targetLatitude = state?.latitude;
          const targetLongitude = state?.longitude;
          const startLatitude = overheadPanRef.current.startLatitude;
          const startLongitude = overheadPanRef.current.startLongitude;
          overheadPanRef.current.active = false;
          host.style.cursor = 'grab';

          if (wasMapDrag && state && Number.isFinite(targetLatitude) && Number.isFinite(targetLongitude)) {
            const restorePanStart = () => {
              const liveState = droneStateRef.current;
              if (!liveState ||
                  Math.abs(liveState.latitude - targetLatitude!) > 1e-8 ||
                  Math.abs(liveState.longitude - targetLongitude!) > 1e-8) return;
              liveState.latitude = startLatitude;
              liveState.longitude = startLongitude;
              liveState.velocityEast = 0;
              liveState.velocityNorth = 0;
              liveState.velocityUp = 0;
              setLatitude(startLatitude.toFixed(5));
              setLongitude(startLongitude.toFixed(5));
              cameraAnchorTransformRef.current = null;
              cameraAnchorInverseRef.current = null;
              activeViewer()?.scene.requestRender();
            };

            if (!provider) {
              restorePanStart();
              setMapNotice('Map pan cancelled: terrain elevation data is still loading. Wait for terrain to become available, then try again.');
            } else {
              const ticket = ++teleportRequestId;
              const retainedOffset = Math.max(
                DRONE_START_REFERENCE_OFFSET_M,
                clamp(droneAltitudeOffsetRef.current, DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M),
              );
              setMapNotice('Updating observer altitude from detailed terrain…');
              void sampleGroundHeightWithRetry(provider, targetLongitude!, targetLatitude!).then((groundHeight) => {
                const liveState = droneStateRef.current;
                if (ticket !== teleportRequestId || !activeViewer() || !liveState ||
                    Math.abs(liveState.longitude - targetLongitude!) > 1e-8 ||
                    Math.abs(liveState.latitude - targetLatitude!) > 1e-8) return;
                droneReferenceElevationRef.current = groundHeight;
                droneAltitudeOffsetRef.current = retainedOffset;
                liveState.altitude = groundHeight + retainedOffset;
                cameraAnchorTransformRef.current = null;
                cameraAnchorInverseRef.current = null;
                setMapNotice(`Map moved · terrain ${groundHeight.toFixed(1)} m (WGS84 ellipsoid) · observer clearance +${retainedOffset.toFixed(1)} m.`);
                activeViewer()?.scene.requestRender();
              }).catch((sampleError) => {
                if (ticket !== teleportRequestId) return;
                console.warn('[Drone] Terrain sample after map pan failed:', sampleError);
                restorePanStart();
                setMapNotice(`Map pan cancelled because terrain elevation could not be verified: ${errorMessage(sampleError)}`);
              });
            }
          }

          // Cesium handles LEFT_CLICK during the same pointer/mouse release cycle.
          // Keep the drag flag through that event, then clear it before the next gesture.
          window.requestAnimationFrame(() => { overheadPanRef.current.moved = false; });
          return;
        }

        overheadPanRef.current.active = false;
        overheadPanRef.current.moved = false;
      };"""

NEW_OVERHEAD_CLICK_HANDLER = """      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        // A map drag is never a teleport. The moved flag is held until the
        // current release event has finished, then reset on the next animation frame.
        if (cameraModeRef.current === 'overhead' && overheadPanRef.current.moved) return;
        if (selectAstronomicalBodyAt(movement.position)) return;
        if (cameraModeRef.current !== 'overhead') return;
        const current = activeViewer();
        const state = droneStateRef.current;
        if (!current || !state) return;

        // Pick the surface only to obtain longitude/latitude. Do NOT trust the
        // depth-buffer/ellipsoid hit for elevation; it can be 0 m or a coarse LOD.
        const pickRay = current.camera.getPickRay(movement.position);
        let picked: Cartesian3 | undefined;
        if (pickRay) {
          picked = current.scene.globe.pick(pickRay, current.scene) ?? undefined;
        }
        picked ??= current.camera.pickEllipsoid(movement.position, current.scene.globe.ellipsoid);
        if (!picked) {
          setMapNotice('No Earth surface at that point. Click directly on the globe.');
          return;
        }

        const carto = Cartographic.fromCartesian(picked, Ellipsoid.WGS84);
        const lat = CesiumMath.toDegrees(carto.latitude);
        const lon = wrapLongitude(CesiumMath.toDegrees(carto.longitude));
        const provider = terrainProviderRef.current;
        if (!provider) {
          setMapNotice('Teleport cancelled: detailed terrain is not ready yet. Wait for CESIUM ION TERRAIN, then click again. No 0 m elevation fallback was used.');
          return;
        }

        // Do not move the drone until the highest available terrain LOD is sampled.
        // This is what prevents placements below elevated terrain (e.g. Tibet).
        const ticket = ++teleportRequestId;
        const retainedReferenceOffset = Math.max(
          DRONE_START_REFERENCE_OFFSET_M,
          clamp(droneAltitudeOffsetRef.current, DRONE_MIN_REFERENCE_OFFSET_M, DRONE_MAX_REFERENCE_OFFSET_M),
        );
        setMapNotice(`Sampling detailed terrain elevation at ${lat.toFixed(5)}°, ${lon.toFixed(5)}°…`);
        void sampleGroundHeightWithRetry(provider, lon, lat).then((groundHeight) => {
          const liveState = droneStateRef.current;
          if (ticket !== teleportRequestId || !activeViewer() || !liveState) return;
          cameraAnchorTransformRef.current = null;
          cameraAnchorInverseRef.current = null;
          lastDroneFrameTimestamp = null;
          liveState.longitude = lon;
          liveState.latitude = lat;
          liveState.velocityEast = 0;
          liveState.velocityNorth = 0;
          liveState.velocityUp = 0;
          droneReferenceElevationRef.current = groundHeight;
          droneAltitudeOffsetRef.current = retainedReferenceOffset;
          liveState.altitude = groundHeight + retainedReferenceOffset;

          setLatitude(lat.toFixed(5));
          setLongitude(lon.toFixed(5));
          setMapNotice(`Drone positioned at ${lat.toFixed(5)}°, ${lon.toFixed(5)}° · terrain elevation ${groundHeight.toFixed(1)} m WGS84 · clearance +${retainedReferenceOffset.toFixed(1)} m.`);
          activeViewer()?.scene.requestRender();
        }).catch((sampleError) => {
          if (ticket !== teleportRequestId) return;
          console.warn('[Drone] Teleport terrain sampling failed:', sampleError);
          setMapNotice(`Teleport cancelled: terrain elevation could not be verified. The drone was not moved. ${errorMessage(sampleError)}`);
        });
"""


def main() -> int:
    frontend = locate_frontend()
    app_path = frontend / "src" / "App.tsx"
    source = app_path.read_text(encoding="utf-8")

    if MARKER in source:
        print("Overhead click/terrain fix is already installed. No files changed.")
        return 0

    updated = source

    if "OVERHEAD_CAMERA_PAN_ZOOM_V1" not in source:
        raise RuntimeError(
            "The expected overhead pan/zoom patch was not found. "
            "No project files were modified."
        )

    # Keep the gesture state required to distinguish clicks from drags and
    # to roll back a pan if the terrain service cannot verify its elevation.
    old_ref = "  const overheadPanRef = useRef({ active: false, lastX: 0, lastY: 0, moved: false });"
    new_ref = (
        "  const overheadPanRef = useRef({ active: false, lastX: 0, lastY: 0, moved: false, "
        "startX: 0, startY: 0, startLatitude: 0, startLongitude: 0 });"
    )
    updated = replace_once(updated, old_ref, new_ref, "Extend overhead gesture state")

    # Add a retrying exact terrain sampler immediately after the existing helper.
    if "async function sampleGroundHeightWithRetry(" not in updated:
        updated = replace_once(
            updated,
            TERRAIN_HELPER_ANCHOR,
            TERRAIN_RETRY_HELPER,
            "Add detailed terrain sampling with retries",
        )

    # Replace the previous pan handlers. Pointer capture is intentionally removed
    # from overhead mode so Cesium receives ordinary clicks; panning starts only
    # after the 6 px gesture threshold is crossed.
    updated = replace_region(
        updated,
        "      onPointerDown = (event) => {",
        "      host.addEventListener('pointerdown', onPointerDown);",
        NEW_POINTER_HANDLERS + "\n",
        "Replace overhead pointer gesture handling",
    )

    # Replace ellipsoid-height teleporting with a terrain-first async placement.
    click_start = "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        if (cameraModeRef.current === 'overhead' && overheadPanRef.current.moved) {"
    click_end = "      }, ScreenSpaceEventType.LEFT_CLICK);"
    updated = replace_region(
        updated,
        click_start,
        click_end,
        NEW_OVERHEAD_CLICK_HANDLER,
        "Replace overhead click-to-teleport handler",
    )

    updated = updated.replace(
        "export default function App() {",
        f"// {MARKER}\nexport default function App() {{",
        1,
    )

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(app_path.name + f".backup-overhead-click-terrain-{timestamp}")
    shutil.copy2(app_path, backup)
    app_path.write_text(updated, encoding="utf-8")

    print("Overhead click and terrain teleport fix installed successfully.")
    print(f"Updated: {app_path}")
    print(f"Backup:  {backup}")
    print("Changes:")
    print("  - Click remains a click unless pointer movement reaches 6 CSS pixels.")
    print("  - Overhead drag pans only after crossing the movement threshold.")
    print("  - Ordinary overhead clicks reach Cesium LEFT_CLICK; drag releases are suppressed.")
    print("  - Teleport samples detailed Cesium ion terrain before moving the drone.")
    print("  - Elevation is WGS84 terrain height plus at least 3 m clearance.")
    print("  - Terrain sampling retries; if it cannot be verified, teleport is cancelled rather than using 0 m.")
    print("  - After map pan, observer altitude is re-sampled; failed samples roll back the pan.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
