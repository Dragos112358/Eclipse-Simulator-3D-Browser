# Eclipse Simulator Web — Full-screen flight cockpit

This update replaces only these two frontend files:

- `frontend/src/App.tsx`
- `frontend/src/style.css`

It does not modify the Python backend, the upstream `Server.py`, `frontend/.env`, Cesium ion token, Vite configuration, or dependencies. It uses CesiumJS 1.127.0 already pinned in the starter.

## Install in WSL

Stop the current Vite process with `Ctrl+C`, then extract the ZIP over the existing project root:

```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Fullscreen-Update.zip \
  -d /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter
```

Run a production build first:

```bash
cd /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter/frontend
npm run build
```

Then start the local frontend:

```bash
npm run dev -- --host 127.0.0.1
```

Open `http://localhost:5173`. Keep your existing backend running on port `8000`. Keep `frontend/.env` and its Cesium ion token unchanged. For true browser full-screen, press `F11`.

## Four main controls

1. **Ground / Top view** — toggles between the low third-person chase camera and a nadir camera looking straight down (90°). Mouse wheel and the +/- controls zoom in and out in both modes.
2. **Eclipse data** — opens the date, UTC time, observing coordinates, elevation and language form. `CALCULATE ECLIPSE` sends the request to the existing FastAPI endpoints backed by the original Python `Server.py` calculations. The result, contact times, apparent-disc schematic and original Python report remain in the panel.
3. **Clouds** — toggles a local procedural cumulus-cloud field using CesiumJS `CloudCollection`. These are visual clouds, not live weather observations or a forecast feed.
4. **Play / Pause** — advances or pauses the Cesium scene clock at 300 simulated seconds per real second. With globe lighting enabled, this advances the scene's day/night illumination and UTC clock display. This first UI update does not submit a new Python eclipse calculation on every animation frame.

## Flight controls

The drone starts automatically near the surface at the selected launch point (6 m AGL, adjusted as terrain samples become available); there is no separate “Fly Drone” button.

- `W` / `S`: forward / backward.
- `A` / `D`: strafe left / right.
- `Q` / `E`: descend / climb.
- `Shift`: temporary speed boost.
- Hold and drag the left mouse button over the 3D scene: change heading and camera pitch.
- Mouse wheel or +/-: camera zoom.

Movement is integrated in the local WGS84 tangent frame. Terrain height is resampled periodically from Cesium World Terrain, and the aircraft maintains a minimum clearance above the last sampled terrain height. This is not yet a full collision-avoidance system for trees, buildings or abrupt cliffs.

## Notes and limits

- The drone marker is still a generated SVG billboard. The original Unreal `SM_Drone2` and propeller assets are not automatically usable by CesiumJS; they must be exported to glTF/GLB for a matching 3D model.
- The cloud field is procedurally generated and local to the aircraft. It is not the original Unreal weather simulation and does not represent live meteorological data.
- The Play/Pause button advances Cesium's scene clock and lighting. Continuous eclipse/contact recomputation from Python is a separate next-stage feature.
- CesiumJS renders WebGL in the browser. The Python astronomy calculations still run on the API server; this is not Unreal Pixel Streaming.

No new npm packages are required. If `npm run build` reports an error, send the complete output before changing dependencies.
