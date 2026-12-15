# Eclipse Simulator — Menu/Toolbar Overlap Fix

This patch fixes the visual collision visible when the main MENU panel is open.

## What changes
- Moves the scrollable left menu below the complete four-button toolbar on desktop.
- Uses compact-screen offsets for tablet/mobile layouts so the toolbar remains visible.
- Keeps the MENU button and the four toolbar buttons in their existing horizontal row.
- Keeps the first menu entry and the `SIMULATOR MENU` heading unobstructed.

## Files included
- `frontend/src/simulator-menus.css`

No `App.tsx`, Cesium setup, drone model, flight physics, keyboard controls, camera controls, backend, `.env`, or package files are changed.

## Install (WSL)
From the project root:

```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-MENU-TOOLBAR-OVERLAP-FIX.zip -d .
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

After opening the menu, the panel title should begin below the four-button toolbar rather than behind it.
