# Eclipse Simulator Full-screen Update — TypeScript fixes

This patch replaces `frontend/src/App.tsx` and `frontend/src/style.css`, and adds `frontend/src/vite-env.d.ts`.

Fixes included:
- Declares Vite's `import.meta.env` types and the two environment variables used by the app.
- Wraps Cesium entity position, orientation, billboard aligned-axis and billboard rotation values in `ConstantPositionProperty` / `ConstantProperty`, as required by Cesium's Entity API typings.

Install by extracting this archive into the root of `eclipse-web-starter`, overwriting files when prompted. Keep your existing `.env` file and the Python backend unchanged.
