# Eclipse Catalogue — left navigation update

This update changes only the eclipse catalogue React component and its stylesheet. It adds a vertically scrollable left-hand navigation inspired by the original Unreal `UEclipseBrowserWidget` structure from pinned upstream commit `ac1f038b2a91e40f60824c37e2bbdb77f0c949f6`.

## What changed

- Left navigation with SUN / MOON mode selection.
- Three catalogue groups: ALL ECLIPSES, TOTAL ECLIPSES, PARTIAL ECLIPSES.
- Event subtypes remain individually selectable in the sidebar, matching the original widget's type toggles.
- Solar grouping: Total includes Total, Annular, Hybrid; Partial includes Partial.
- Lunar grouping: Total includes Umbral Total and Umbral Central; Partial includes Penumbral Partial, Penumbral Total and Umbral Partial. Penumbral Total remains grouped with partial events because the source classifies it as a penumbral, non-umbral eclipse; it is still independently selectable.
- Sidebar can collapse to a narrow strip. On narrow screens it defaults to a compact icon rail.
- Main catalogue retains year range, sort, location filters, 50-event paging, Saros action, Details and View.

## Files in this patch

- `frontend/src/components/eclipse-catalog/EclipseCatalog.tsx`
- `frontend/src/components/eclipse-catalog/eclipse-catalog.css`

No backend, `.env`, package manifest, Cesium setup or drone flight logic is changed.

## Apply

From the project root:

```bash
unzip -o /mnt/c/Users/Gaby/Downloads/Eclipse-Simulator-Eclipse-Left-Sidebar-Update.zip -d .
```

Restart Vite if it does not hot-reload the component automatically:

```bash
cd frontend
npm run build
npm run dev -- --host 127.0.0.1
```

The full `npm run build` was not run in the packaging environment because dependencies (`node_modules`) are not installed there. TSX transpile syntax checks succeeded, and the existing backend catalog tests remain green (5 passed).
