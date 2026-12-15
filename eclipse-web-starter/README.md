# Eclipse Simulator — Terrain / AGL correction

This update replaces only `frontend/src/App.tsx`.

## What changed

- Ground elevation is now sampled directly from the loaded `CesiumTerrainProvider` with `sampleTerrainMostDetailed`.
- It no longer uses `scene.sampleHeightMostDetailed` for the drone's ground clearance. That scene query can include non-ground scene content; terrain-only sampling avoids confusing scene primitives (e.g. cloud geometry) with the ground.
- Initial and subsequent ground samples are taken only after Cesium World Terrain is available.
- Delayed terrain responses are ignored if the drone has moved more than 150 m from the queried point.
- Fixed a 57.3x navigation/camera offset error: the previous code divided by metres-per-degree and then multiplied by degrees-per-radian. The corrected calculation divides by metres-per-radian before converting to degrees.
- The HUD label is now `ABS ALT · WGS84`, because Cesium terrain Cartographic heights are referenced to the WGS84 ellipsoid, not mean sea level.
- The Python `elevation_m` field is unchanged; it remains the observer elevation sent to the original Python calculation API.

## Install

Extract this archive into the project root (the folder containing `frontend/`). It overwrites only `frontend/src/App.tsx`.

Then:

```bash
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

Keep your `.env`, `package.json`, Vite config, and Python backend unchanged.
