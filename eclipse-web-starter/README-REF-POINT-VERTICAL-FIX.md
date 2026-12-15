# Eclipse Simulator — fixed vertical reference fix

This update is based on the previous `Eclipse-Simulator-Origin-Anchor-Fix` package. It changes only `frontend/src/App.tsx`.

## What changed

- The drone's vertical position is now measured from a **fixed terrain reference** established at launch or at an explicit teleport/reposition. The reference does not follow the terrain mesh as the aircraft moves.
- The per-frame `scene.globe.getHeight()` correction was removed. Terrain LOD refinement can therefore no longer push the drone up or down every frame.
- The chase camera now has a fixed height offset relative to the drone. It no longer raises/lowers itself based on terrain samples.
- Detailed terrain sampling remains only for launch, teleport, and an explicit observation-point change. Late terrain responses are ignored if the drone has already moved away.
- The HUD label is now `ALT · REF POINT`, because that value is no longer the live height above the terrain directly beneath the drone. `ABS ALT · WGS84` remains the ellipsoid altitude.

This follows the fixed-origin idea in the Unreal pawn: terrain establishes the initial reference, while flight physics controls the aircraft's own vertical position. It does **not** implement terrain-following or terrain collision avoidance. If the drone crosses onto terrain higher than its current altitude, raise it with `E` rather than expecting it to climb automatically.

## Install

From the project root, replace the frontend file with the one in this archive. Then run:

```bash
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

Keep `.env`, `package.json`, `vite.config.ts`, CSS, and the backend unchanged.
