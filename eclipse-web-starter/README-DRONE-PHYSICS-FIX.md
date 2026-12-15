# Eclipse Simulator — Drone Physics + Cesium Cloud Fix

This update changes only the frontend. The Python backend and `frontend/.env` are not modified.

## What this fixes

1. **Cesium WebGL texture-size error** — upgrades CesiumJS from 1.127.0 to 1.140.0 and adds Vite aliasing/deduplication so the viewer and cloud renderer use one `@cesium/engine` instance. Cesium's modular packages can otherwise resolve incompatible engine versions and leave the WebGL context-limit singleton at zero.
2. **Cloud rendering safety/performance** — reduces the procedural cloud field from eight to four cumulus objects, lowers noise detail, only rebuilds the field after the drone has travelled 8 km, and catches scene-render errors so an optional cloud layer cannot take down the entire globe.
3. **Q/E physics** — vertical movement now uses the same propulsion, quadratic air drag, combined speed cap, input-vector normalization, and low-speed braking as W/A/S/D. Q descends and E climbs, both with acceleration and inertia.
4. **Browser performance** — reuses Cesium `ConstantPositionProperty` / `ConstantProperty` instances instead of allocating replacements every animation frame, and reduces terrain height sampling from about 2.9 requests/s to 1 request/s.

The original Unreal pawn clamps total acceleration to 2000 Unreal units/s². With Unreal's centimetre units, that is 20 m/s²; the web flight model keeps that acceleration and the original 100 m/s speed cap. Q/E now share that model rather than using a separate vertical damping formula.

## Install on WSL

Stop Vite with `Ctrl+C`. Extract this archive into the existing project root:

```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Drone-Physics-Fix.zip \
  -d /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter
```

Then reinstall/update the frontend dependency tree:

```bash
cd /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter/frontend

npm install
rm -rf node_modules/.vite

npm ls cesium @cesium/engine @cesium/widgets
npm run build
```

The dependency tree should use Cesium 1.140.0, with a single compatible engine version. Then launch:

```bash
npm run dev -- --host 127.0.0.1
```

Open `http://localhost:5173`.

Keep your existing `frontend/.env` and Cesium ion token. The archive intentionally does not contain `.env`, `node_modules`, or `package-lock.json`; `npm install` updates the local lockfile for the pinned Cesium version.

## Controls

- W/S: forward/backward
- A/D: strafe
- Q/E: descend/climb with the same acceleration and drag as WASD
- Shift: boost
- Mouse drag: look
- Mouse wheel / +/-: zoom

## Important rendering note

CesiumJS renders WebGL in the browser, so the laptop still performs the 3D rendering. The Python astronomy calculations remain on the backend. This is not GPU rendering on the cluster and is not Unreal Pixel Streaming.
