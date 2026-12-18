# Eclipse Simulator — 88 Constellation Artwork Installer

## Contents
- `install_constellation_artwork.py` — downloads the Stellarium Western illustrations,
  builds an 88-entry JSON manifest and patches the Cesium frontend.
- `constellation-art.ts` — Cesium billboard overlay source, placed into `src/` by the installer.
- `user-art/` — 14 uploaded Unreal `.uasset` texture images extracted to transparent PNG.
- `custom-art/` — three small supplemental SVGs for Puppis, Serpens and Vela, because those
  individual illustrations are absent from Stellarium's Western sky-culture index.

## Install
1. Extract the entire ZIP directly into `eclipse-web-starter/frontend/`.
2. From that directory run `python3 install_constellation_artwork.py`.
3. Run `npm run build`.
4. If the build passes, run `npm run dev`.

The installer uses only the Python standard library and downloads images over HTTPS.
If a download is interrupted, run it again; successfully downloaded files are kept.
It creates timestamped backups before editing `src/App.tsx` or `src/constellation-art.ts`.

## Positioning and rendering
The RA/Dec centre coordinates and roll/scale defaults are from the supplied Unreal
`GenerateConstellationLabels()` table. Cesium positions the billboards on the same
Earth-centred celestial sphere as the star catalogue and updates them against simulated UTC.
Black backgrounds from the Stellarium images are converted to alpha in the browser so that
the drawings float over the star field rather than covering it with black rectangles.

## Art coverage
85 illustrations come from Stellarium's Western sky culture. Three individual pictures
are not supplied there for Puppis, Serpens and Vela, so this package adds three original,
simple vector drawings for those entries. Those supplemental drawings are clearly
identified as non-Stellarium art in `CREDITS.md`.
