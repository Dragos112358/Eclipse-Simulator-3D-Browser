# Drone lean frame correction

This patch replaces `frontend/src/App.tsx` and includes the current `drone.glb` in
`frontend/public/meshes/drone.glb`.

## Scope

- Keeps the currently working drone heading/orientation correction unchanged
  (`DRONE_MESH_HEADING_OFFSET_DEG = -90`).
- Does not change the keyboard mapping, flight physics, camera, altitude reference,
  or rotor spin animation.
- Changes only the two local axes used to tilt the Body node:
  - W/S: pitch around Body-node local -Y.
  - A/D: bank around Body-node local +X.
- A/D remains lateral translation input; it does not apply yaw.

## Install

From the project root in WSL:

```bash
unzip -o ~/Downloads/Eclipse-Simulator-Drone-Lean-Frame-Correction.zip -d .
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

The archive does not touch `.env`, package files, Vite configuration, or backend files.
