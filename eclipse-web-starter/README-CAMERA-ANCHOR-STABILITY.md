# Eclipse Simulator — Camera Anchor Stability Fix

This patch is based on the Vertical Reference Fix and changes only `frontend/src/App.tsx`.

## What changed

- The Cesium camera now uses one fixed local ENU reference frame established at launch.
- `camera.lookAtTransform()` is no longer called during normal per-frame flight updates. It is called only when the simulator starts or after an explicit map teleport / observation-point change.
- The drone's current ECEF position and its current local camera axes are transformed into that fixed reference frame each update. This lets the camera follow the drone without continuously replacing its coordinate system.
- The fixed vertical reference from the previous patch remains in place. Terrain LOD changes do not adjust the drone altitude during flight.
- The camera anchor is reset after an explicit teleport or a one-time terrain-height refinement at the new launch point.

## Install

From the project root in WSL:

```bash
unzip -o ~/Downloads/Eclipse-Simulator-Camera-Anchor-Stability-Fix.zip -d .
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

Keep `.env`, `package.json`, `package-lock.json`, Vite configuration, CSS, and backend files unchanged.

## Validation

The TSX source passed TypeScript transpilation with zero syntax diagnostics, and the ZIP archive passed `unzip -t`. A full Vite build was not run in the user's WSL project, so `npm run build` remains the runtime verification step.
