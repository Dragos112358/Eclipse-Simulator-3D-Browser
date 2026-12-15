# Unreal drone GLB readiness fix

This patch fixes the Cesium model initialization race. It adds the GLB to the scene, requests a render, waits for `Model.readyEvent` (and verifies `Model.ready`) before calling `getNode()` or touching node matrices. The fallback billboard stays visible until the four rotor nodes are available.

It also corrects the rotor spin axis to glTF local +Y after the FBX Z-up to glTF Y-up conversion baked into `drone.glb`.

## Files
- `frontend/src/App.tsx`
- `frontend/public/meshes/drone.glb`

## Install from WSL project root
```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Unreal-Drone-Ready-Fix.zip -d .
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

The original FBX files, `.env`, package files, Vite configuration and backend are not changed.
