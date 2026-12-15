# Drone axes and keyboard input fix

This patch is based on the latest Unreal Drone GLB Ready Fix and includes the same `drone.glb`.

## What changed
- Aligns the imported FBX-derived drone mesh with the controller's forward heading using a +90 degree visual yaw correction. Flight coordinates, georeference, altitude reference, and camera anchor are not changed.
- Corrects body roll to use the imported model's local forward axis (+Z after FBX Z-up to glTF Y-up conversion), while pitch remains around local right (+X). Corrects propeller spin to glTF local +Y, the converted FBX +Z shaft axis.
- Tracks physical keyboard codes (`KeyW`, `KeyA`, `KeyS`, `KeyD`, `KeyQ`, `KeyE`, left/right Shift) so simultaneously held keys remain independent.
- Removes the 1.5-second key watchdog, which could release a held control when key-repeat events were not delivered.
- Normalizes only horizontal WASD input. Vertical Q/E input remains independent, so W+E produces full forward and climb thrust at the same time. Horizontal W+D remains normalized to prevent diagonal horizontal speed from increasing.
- Keys are still cleared on keyup, window blur, and page visibility loss.

## Install from WSL project root
```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Drone-Axes-Keyboard-Fix.zip -d .
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

Files included:
- `frontend/src/App.tsx`
- `frontend/public/meshes/drone.glb`

The original FBX files, `.env`, package files, Vite configuration and backend are not changed.
