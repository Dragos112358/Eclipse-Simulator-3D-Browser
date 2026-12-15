# Top View Zoom & Teleport Update

This update replaces only `frontend/src/App.tsx` in the current Eclipse Simulator Web project.

## What changed

- Top View wheel zoom and +/- buttons now cover a much wider continuous range: 2 m to 20,000 km above the drone.
- Clicking the rendered Earth surface in Top View teleports the drone itself to the clicked longitude/latitude.
- The teleport uses `scene.globe.pick(camera.getPickRay(...))` to intersect the rendered terrain, then refines the ground elevation using the existing Cesium World Terrain provider (`sampleTerrainMostDetailed`).
- Current drone AGL is preserved after teleport; horizontal and vertical momentum are reset so it stays at the new location.
- Observation coordinate fields update to the clicked position.
- Top View clicks do not alter the drone's ground-view mouse-look heading/pitch.
- The HUD hint changes to explain click-to-teleport and zoom controls.

## Install

Stop Vite with Ctrl+C, extract the ZIP at the project root (the folder containing `frontend/`), then run:

```bash
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

This patch replaces only `frontend/src/App.tsx`. Keep the existing `.env`, `package.json`, `vite.config.ts`, `vite-env.d.ts`, CSS, backend, and Cesium ion token.

## Usage

1. Switch to TOP VIEW using the first toolbar button.
2. Use the mouse wheel or the `+` / `-` controls to zoom from close terrain inspection out to a wide Earth view.
3. Click directly on the rendered land or ocean surface. The drone moves there and the camera stays centred over it.
4. Return to GROUND VIEW to resume normal flight controls.

Note: a click on empty space outside the globe cannot teleport. If the terrain tile under the click is not yet rendered, the app uses the WGS84 ellipsoid position immediately and asynchronously refines the altitude from Cesium World Terrain.
