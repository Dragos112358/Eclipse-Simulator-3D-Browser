# Drone orientation and lateral roll correction

This patch replaces `frontend/src/App.tsx` and includes the same `frontend/public/meshes/drone.glb` model from the previous patch.

## Exact corrections
- Removes the erroneous +90 degree model heading offset. The previous patch had introduced that offset; this patch restores the model's zero offset. Relative to the previous patch, this is a 90-degree turn to the left.
- Restores the correct source-FBX component-local rotation axes. The GLB has `DroneRoot` as the FBX-to-glTF axis-conversion parent. `Body` and its rotor children still use the original FBX local axes beneath that parent.
- A/D lateral input now rolls the body about the FBX forward axis (local +Y with the Unreal sign convention), not around the vertical axis. This prevents the previous yaw-like spin when strafing.
- Rotor spin uses the FBX local +Z shaft axis, not glTF +Y, because the rotor node itself is expressed in the source-FBX child frame beneath the converted root.
- Keeps the independent W/A/S/D/Q/E key tracking and horizontal-plus-vertical simultaneous acceleration from the previous keyboard fix.
- Does not alter flight direction integration, the georeference, altitude reference, camera anchor, backend or `.env`.

## Install from WSL project root
```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Drone-Orientation-Fix.zip -d .
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

Included:
- `frontend/src/App.tsx`
- `frontend/public/meshes/drone.glb`
