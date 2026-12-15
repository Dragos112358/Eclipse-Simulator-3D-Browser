# Eclipse Simulator — visible MENU button and separate catalogue/local-data actions

This patch replaces the actual simulator entry component (`frontend/src/App.tsx`). It is not a catalogue-only stylesheet patch.

## What appears after installation

- A separate **MENU** button is always visible at the upper-left of the Cesium scene.
- Clicking **MENU** opens the tall, vertically scrollable left panel shown in the reference image.
- Clicking **Eclipse Catalog** in that panel closes the navigation panel and opens the existing catalogue with **SUN** and **MOON** tabs.
- The second top toolbar button is **LOCAL DATA**. It independently opens the Xavier-Jubier-style local solar circumstances table.
- Ground View, Clouds and Play remain the other toolbar controls.

The other 14 main-menu sections are currently navigation placeholders; they display a notice because their individual Unreal controls have not yet been ported to the web edition.

## Important: use the Windows Downloads path from WSL

The WSL account in the supplied terminal output is `dragos`, so `~/Downloads` means `/home/dragos/Downloads`. The archive downloaded by the Windows browser is in `C:\Users\Gaby\Downloads`, mounted in WSL as `/mnt/c/Users/Gaby/Downloads`.

From the web project root run:

```bash
cd /mnt/c/Users/Gaby/Desktop/Proiect_Eclipsa_desktop/eclipse-web-starter
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-MENU-BUTTON-FIX.zip -d .
```

Confirm the files landed in the project (both commands must show matches):

```bash
grep -n "main-menu-toggle" frontend/src/App.tsx
grep -n "main-menu-toggle" frontend/src/simulator-menus.css
```

Then build and start the frontend:

```bash
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

## Included files

- `frontend/src/App.tsx` — contains the actual MENU toggle, left navigation panel, Eclipse Catalog routing, and Local Data button/panel.
- `frontend/src/simulator-menus.css` — styling and scroll behaviour for the left panel and local circumstances window.
- `frontend/src/components/eclipse-catalog/EclipseCatalog.tsx` — existing SUN/MOON catalogue component.
- `frontend/src/components/eclipse-catalog/eclipse-catalog.css` — catalogue styling.

No `.env`, package manifests, Vite configuration, backend engine, Cesium setup or drone-flight code is included. The flight key handlers, `stepDrone`, pointer-look handler and wheel-zoom handler were compared with the previous App baseline and are byte-for-byte identical.
