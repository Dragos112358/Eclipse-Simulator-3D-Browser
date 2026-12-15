# Eclipse Simulator — Origin Anchor & Terrain Flicker Fix

This update is based on the latest `frontend/src/App.tsx` from the previous Flicker & Clouds update. It keeps the Python API, eclipse UI, drone controls/physics, Top View teleport, NASA cloud imagery, and the existing Cesium 1.140 setup.

## Why the previous version could flicker

The previous chase camera rebuilt a world-space ECEF destination and called `camera.setView()` on every frame. It also requested `sampleTerrainMostDetailed()` repeatedly while the drone and chase camera moved. Those requests are not needed for every frame and can increase terrain tile churn.

The original Unreal source uses a georeferenced local origin at spawn: it calls `CesiumGeoreference::SetOriginLongitudeLatitudeHeight(...)`, then puts the pawn at local `(0,0,0)`. Its map-mode code also explicitly limits the frame rate to 30 FPS with a comment that this is to reduce flicker.

## What this update changes

1. **Drone-centred ENU camera anchor** — every render frame the camera is transformed into an East-North-Up frame centred on the drone with `camera.lookAtTransform(enuFrame)`. Camera position and orientation are then set as small local metre offsets. It no longer calls `camera.setView()` with a new large ECEF destination on every frame.
2. **No continuous network terrain sampling during flight** — the drone and chase camera read heights from the already-loaded terrain mesh using `scene.globe.getHeight()`. `sampleTerrainMostDetailed()` remains for initial placement and teleport refinement only.
3. **Avoid depth-buffer flicker for the drone marker** — `globe.depthTestAgainstTerrain` is disabled, and the drone billboard is exempt from depth testing. Cesium's own Globe documentation warns that depth-testing primitives against terrain can make near-surface primitives disappear due to numerical noise or terrain LOD changes.
4. **Preserves the current terrain cache and LOD settings** — no aggressive new tuning or changes to the backend.

## Install

1. Stop Vite with `Ctrl+C`.
2. Extract this ZIP into the project root (the folder containing `frontend/` and `backend/`).
3. Run:

```bash
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

4. Open `http://localhost:5173`.

The ZIP only replaces `frontend/src/App.tsx`. Keep `.env`, `package.json`, `vite.config.ts`, CSS, and the Python backend unchanged. Keep your existing Cesium 1.140 dependencies and ion token.

## Notes / limitations

- This is the CesiumJS equivalent of a local georeferenced anchor; it is not the Unreal `CesiumGeoreference` component itself.
- `scene.globe.getHeight()` returns a height only when Cesium has a resident rendered terrain mesh at that coordinate. While a tile is not loaded, the last valid terrain height is retained.
- This addresses camera transform churn, repeated terrain requests, and depth-test artefacts. If the **imagery tiles themselves** still flash while the drone icon and camera remain stable, capture a short screen recording plus Console output; that would point to tile/imagery streaming or GPU/WebGL, not the drone anchor.
- TypeScript/TSX syntax was checked in the build environment. A full app build must be run in the user's WSL project because that environment contains the installed dependencies and Cesium package resolution.
