#!/usr/bin/env python3
# CONSTELLATION_ARTWORK_INSTALLER_V1
# Install the user's 88 constellation illustrations into the Eclipse Simulator frontend.
from __future__ import annotations

import json
import shutil
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = ROOT / "src" / "App.tsx"
TS_TARGET = ROOT / "src" / "constellation-art.ts"
PUBLIC_DIR = ROOT / "public" / "astronomy" / "constellation-art"
USER_ART_DIR = ROOT / "user-art"
CUSTOM_ART_DIR = ROOT / "custom-art"
INDEX_URL = "https://raw.githubusercontent.com/Stellarium/stellarium-skycultures/master/western/index.json"
RAW_BASE = "https://raw.githubusercontent.com/Stellarium/stellarium-skycultures/master/western/"
USER_ART_MAP = {
    "And": "And.png", "Ant": "Ant.png", "Aps": "Aps.png", "Aqr": "Aqr.png",
    "Aql": "Aql.png", "Ara": "Ara.png", "Car": "Car.png", "Ari": "Ari.png",
    "Aur": "Aur.png", "Boo": "Boo.png", "Cae": "Cae.png", "Cam": "Cam.png",
    "Cnc": "Cnc.png", "CVn": "CVn.png",
}
CENTERS = [('And', 'Andromeda', 0.8, 41.5), ('Ant', 'Antlia', 10.1, -32.5), ('Aps', 'Apus', 16.1, -75.3), ('Aqr', 'Aquarius', 22.3, -11.4), ('Aql', 'Aquila', 19.7, 3.4), ('Ara', 'Ara', 17.4, -56.2), ('Ari', 'Aries', 2.6, 20.8), ('Aur', 'Auriga', 6.0, 42.0), ('Boo', 'Bootes', 14.7, 31.2), ('Cae', 'Caelum', 4.7, -37.9), ('Cam', 'Camelopardalis', 8.9, 69.4), ('Cnc', 'Cancer', 8.4, 20.0), ('CVn', 'Canes Venatici', 13.1, 40.1), ('CMa', 'Canis Major', 6.8, -22.1), ('CMi', 'Canis Minor', 7.6, 6.4), ('Cap', 'Capricornus', 21.0, -18.0), ('Car', 'Carina', 9.0, -60.5), ('Cas', 'Cassiopeia', 1.3, 62.2), ('Cen', 'Centaurus', 13.0, -47.3), ('Cep', 'Cepheus', 22.0, 71.0), ('Cet', 'Cetus', 1.4, -7.2), ('Cha', 'Chamaeleon', 10.7, -79.2), ('Cir', 'Circinus', 15.3, -63.0), ('Col', 'Columba', 5.8, -35.1), ('Com', 'Coma Berenices', 12.8, 23.3), ('CrA', 'Corona Australis', 18.6, -41.1), ('CrB', 'Corona Borealis', 15.8, 32.6), ('Crv', 'Corvus', 12.4, -18.4), ('Crt', 'Crater', 11.4, -15.9), ('Cru', 'Crux', 12.4, -60.2), ('Cyg', 'Cygnus', 20.6, 44.5), ('Del', 'Delphinus', 20.7, 11.7), ('Dor', 'Dorado', 5.2, -59.4), ('Dra', 'Draco', 17.3, 61.8), ('Equ', 'Equuleus', 21.2, 7.8), ('Eri', 'Eridanus', 3.3, -29.6), ('For', 'Fornax', 2.8, -31.6), ('Gem', 'Gemini', 7.1, 22.6), ('Gru', 'Grus', 22.5, -46.9), ('Her', 'Hercules', 17.3, 30.0), ('Hor', 'Horologium', 3.3, -53.3), ('Hya', 'Hydra', 10.6, -14.4), ('Hyi', 'Hydrus', 2.3, -70.4), ('Ind', 'Indus', 21.0, -59.7), ('Lac', 'Lacerta', 22.5, 46.1), ('Leo', 'Leo', 10.7, 13.1), ('LMi', 'Leo Minor', 10.2, 32.1), ('Lep', 'Lepus', 5.6, -19.0), ('Lib', 'Libra', 15.2, -15.2), ('Lup', 'Lupus', 15.3, -42.8), ('Lyn', 'Lynx', 8.0, 47.5), ('Lyr', 'Lyra', 18.9, 36.8), ('Men', 'Mensa', 5.4, -77.5), ('Mic', 'Microscopium', 21.0, -36.3), ('Mon', 'Monoceros', 7.1, -5.9), ('Mus', 'Musca', 12.4, -70.1), ('Nor', 'Norma', 15.9, -51.3), ('Oct', 'Octans', 21.0, -82.0), ('Oph', 'Ophiuchus', 17.4, 7.9), ('Ori', 'Orion', 5.6, 5.9), ('Pav', 'Pavo', 19.6, -65.8), ('Peg', 'Pegasus', 22.7, 19.4), ('Per', 'Perseus', 3.2, 45.0), ('Phe', 'Phoenix', 1.2, -50.8), ('Pic', 'Pictor', 5.7, -53.4), ('Psc', 'Pisces', 0.5, 13.7), ('PsA', 'Piscis Austrinus', 22.3, -30.6), ('Pup', 'Puppis', 7.6, -31.2), ('Pyx', 'Pyxis', 8.9, -27.4), ('Ret', 'Reticulum', 3.9, -60.0), ('Sge', 'Sagitta', 19.6, 18.8), ('Sgr', 'Sagittarius', 19.1, -25.8), ('Sco', 'Scorpius', 16.9, -30.7), ('Scl', 'Sculptor', 0.4, -32.1), ('Sct', 'Scutum', 18.7, -10.1), ('Ser', 'Serpens', 16.9, 1.2), ('Sex', 'Sextans', 10.3, -2.6), ('Tau', 'Taurus', 4.7, 14.9), ('Tel', 'Telescopium', 19.3, -51.0), ('Tri', 'Triangulum', 2.1, 31.5), ('TrA', 'Triangulum Australe', 16.1, -65.4), ('Tuc', 'Tucana', 23.8, -65.8), ('UMa', 'Ursa Major', 11.3, 50.7), ('UMi', 'Ursa Minor', 15.0, 77.5), ('Vel', 'Vela', 9.4, -47.1), ('Vir', 'Virgo', 13.4, -4.2), ('Vol', 'Volans', 8.0, -70.5), ('Vul', 'Vulpecula', 20.2, 24.4)]

def fail(message: str) -> None:
    print("INSTALL FAILED:", message, file=sys.stderr)
    raise SystemExit(1)

def backup(path: Path) -> None:
    if path.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = path.with_name(path.name + f".backup-constellation-art-{stamp}")
        shutil.copy2(path, dest)
        print("Backup:", dest.name)

def download_bytes(url: str, attempts: int = 4) -> bytes:
    headers = {
        "User-Agent": "Eclipse-Simulator-Constellation-Art-Installer/1.0",
        "Accept": "*/*",
    }
    last_error = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = response.read()
            if len(payload) < 128:
                raise RuntimeError(f"Downloaded file is unexpectedly small ({len(payload)} bytes).")
            if payload.lstrip().startswith(b"<!DOCTYPE html") or payload.lstrip().startswith(b"<html"):
                raise RuntimeError("The server returned an HTML page instead of an image.")
            return payload
        except Exception as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(1.0 + attempt * 1.5)
    raise RuntimeError(f"Could not download {url}: {last_error}")

def download_to(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 128:
        return
    payload = download_bytes(url)
    temporary = destination.with_suffix(destination.suffix + ".download")
    temporary.write_bytes(payload)
    temporary.replace(destination)

def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)

def build_art_manifest() -> dict:
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    if not USER_ART_DIR.exists() or not CUSTOM_ART_DIR.exists():
        fail("The package's user-art/custom-art folders are missing. Extract the entire ZIP into frontend/, not only the Python script.")
    print("Downloading Stellarium Western catalogue metadata…")
    index_data = json.loads(download_bytes(INDEX_URL).decode("utf-8"))
    # IAU abbreviations are case-sensitive by convention in Stellarium (e.g. "Tra"),
    # while the simulator's legacy table uses "TrA". Normalize both sides.
    by_iau = {str(item.get("iau") or "").casefold(): item for item in index_data.get("constellations", []) if item.get("iau")}
    output = []
    failures = []

    for iau, name, ra_hours, dec_degrees in CENTERS:
        source_item = by_iau.get(iau.casefold(), {})
        image_meta = source_item.get("image") or {}
        local_asset_name = USER_ART_MAP.get(iau)
        local_asset = USER_ART_DIR / local_asset_name if local_asset_name else None

        if local_asset is not None and local_asset.exists():
            image_name = f"{iau}.png"
            shutil.copy2(local_asset, PUBLIC_DIR / image_name)
            width_px = max(128, int((image_meta.get("size") or [256, 256])[0]))
            width_degrees = 14.0 if width_px >= 512 else 10.5 if width_px >= 256 else 7.5
            remove_black = False
            print(f"  {iau}: reused supplied Unreal texture")
        elif image_meta.get("file"):
            source_file = image_meta["file"]
            extension = Path(source_file).suffix.lower() or ".webp"
            image_name = f"{iau}{extension}"
            try:
                download_to(RAW_BASE + source_file, PUBLIC_DIR / image_name)
            except Exception as exc:
                failures.append(f"{iau} ({source_file}): {exc}")
                continue
            size = image_meta.get("size") or [256, 256]
            max_size = max(int(size[0]), int(size[1]))
            width_degrees = 15.0 if max_size >= 512 else 10.5 if max_size >= 256 else 7.5
            remove_black = True
            print(f"  {iau}: downloaded {source_file}")
        else:
            image_name = f"{iau}.svg"
            custom_path = CUSTOM_ART_DIR / image_name
            if not custom_path.exists() or custom_path.stat().st_size < 128:
                failures.append(f"{iau}: supplemental SVG {image_name} is missing")
                continue
            shutil.copy2(custom_path, PUBLIC_DIR / image_name)
            width_degrees = 12.0
            remove_black = False
            print(f"  {iau}: installed supplemental vector illustration")

        output.append({
            "iau": iau,
            "name": name,
            "raHours": float(ra_hours),
            "decDegrees": float(dec_degrees),
            "image": image_name,
            "widthDegrees": float(width_degrees),
            "rollDegrees": 0.0,
            "removeBlackBackground": bool(remove_black),
            "source": "Stellarium Western" if image_meta.get("file") and iau in by_iau else "Eclipse Simulator supplemental artwork",
        })

    if failures:
        print("\nSome art files could not be prepared:")
        for failure in failures:
            print(" -", failure)
        fail("No TypeScript/React files were changed. Fix the network/missing files and run again; successful downloads are retained.")
    if len(output) != 88:
        fail(f"Expected 88 constellation illustrations; generated {len(output)}.")
    manifest = {
        "schemaVersion": 1,
        "coordinateSystem": "J2000 RA/Dec, precessed to simulated date and rotated to ECEF",
        "sphereRadiusMeters": 100_000_000_000,
        "illustrationCount": len(output),
        "stellariumArtworkCount": sum(1 for item in output if item["source"] == "Stellarium Western"),
        "supplementalArtworkCount": sum(1 for item in output if item["source"] != "Stellarium Western"),
        "constellations": output,
    }
    manifest_path = PUBLIC_DIR / "manifest.json"
    backup(manifest_path)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    credits = """# Constellation artwork credits

## Stellarium Western sky culture

85 illustrations are sourced from the Stellarium `stellarium-skycultures` repository:
https://github.com/Stellarium/stellarium-skycultures/tree/master/western

Illustrations: Johan Meuris.
Illustration licence: Free Art License (FAL).
https://artlibre.org/licence.php/lalgb.html

## Three supplemental illustrations

The Stellarium Western sky culture has no individual artwork files for Puppis, Serpens, or Vela. This package supplies original simple vector illustrations for those three missing entries. They are supplemental Eclipse Simulator artwork, not Stellarium illustrations.

## Supplied Unreal textures

The 14 user-supplied `.uasset` texture files were unpacked from their embedded JPEG source images and converted to transparent PNG overlays. They are used for their matching constellation IDs when present.
"""
    (PUBLIC_DIR / "CREDITS.md").write_text(credits, encoding="utf-8")
    return manifest

def patch_app() -> None:
    if not APP.exists():
        fail(f"Could not find {APP}. Run this script from eclipse-web-starter/frontend/.")
    source = APP.read_text(encoding="utf-8")
    if "CONSTELLATION_ART_OVERLAY_V1" in source:
        print("App.tsx already contains the constellation-art integration; no duplicate patch applied.")
        TS_TARGET.write_text((ROOT / "constellation-art.ts").read_text(encoding="utf-8"), encoding="utf-8")
        return

    star_import = next((line for line in source.splitlines() if "StarFieldOverlay" in line and "from './star-field';" in line), None)
    if star_import is None:
        fail("Could not find the star-field import in App.tsx. Assets were installed, but App.tsx was not changed.")
    source = replace_once(source, star_import, star_import + "\nimport { ConstellationArtOverlay } from './constellation-art';", "Constellation art import")

    state_anchor = "const [showStarTwinkle, setShowStarTwinkle] = useState(true);"
    state_insert = state_anchor + """
  // CONSTELLATION_ART_OVERLAY_V1
  const [showConstellationArt, setShowConstellationArt] = useState(false);
  const [constellationArtOpacity, setConstellationArtOpacity] = useState(0.72);
  const [constellationArtScale, setConstellationArtScale] = useState(1.0);"""
    source = replace_once(source, state_anchor, state_insert, "Constellation-art state")

    ref_anchor = "const starGlowMultiplierRef = useRef(1000);"
    ref_insert = ref_anchor + """
  const showConstellationArtRef = useRef(false);
  const constellationArtOpacityRef = useRef(0.72);
  const constellationArtScaleRef = useRef(1.0);
  const constellationArtOverlayRef = useRef<ConstellationArtOverlay | null>(null);"""
    source = replace_once(source, ref_anchor, ref_insert, "Constellation-art refs")

    public_base_line = next((line for line in source.splitlines() if "const publicBase = import.meta.env.BASE_URL.endsWith" in line), None)
    if public_base_line is None:
        fail("Could not find the publicBase URL setup in App.tsx. Assets were installed, but App.tsx was not changed.")
    art_init = public_base_line + """
      const constellationArtOverlay = new ConstellationArtOverlay(viewer);
      constellationArtOverlayRef.current = constellationArtOverlay;
      constellationArtOverlay.setVisible(showConstellationArtRef.current);
      constellationArtOverlay.setOpacity(constellationArtOpacityRef.current);
      constellationArtOverlay.setScale(constellationArtScaleRef.current);
      void constellationArtOverlay.load(`${publicBase}astronomy/constellation-art/manifest.json`)
        .then((count) => console.info(`[Constellation Art] Loaded ${count} / 88 illustrations.`))
        .catch((error) => console.error('[Constellation Art] Could not load artwork:', error));"""
    source = replace_once(source, public_base_line, art_init, "Constellation-art initialization")

    far_anchor = "const starFieldVisible = starFieldOverlayRef.current?.isVisible() ?? false;"
    far_insert = far_anchor + """
        const constellationArtVisible = constellationArtOverlayRef.current?.isVisible() ?? false;
        if (constellationArtVisible) current.scene.globe.depthTestAgainstTerrain = true;"""
    source = replace_once(source, far_anchor, far_insert, "Constellation-art far-plane visibility")

    far_star_line = "starFieldVisible ? STAR_FIELD_SHELL_RADIUS_M * 1.25 : 0,"
    source = replace_once(source, far_star_line,
        far_star_line + "\n          constellationArtVisible ? STAR_FIELD_SHELL_RADIUS_M * 1.25 : 0,",
        "Constellation-art far-plane radius")

    cleanup_anchor = "starFieldOverlayRef.current = null;"
    cleanup_insert = cleanup_anchor + """
       constellationArtOverlayRef.current?.destroy();
       constellationArtOverlayRef.current = null;"""
    source = replace_once(source, cleanup_anchor, cleanup_insert, "Constellation-art cleanup")

    ui_anchor = '<div className="star-field-import-actions">'
    ui = r"""<div className="solar-shadow-section-title">CONSTELLATION ILLUSTRATIONS · ALL 88 IAU CONSTELLATIONS</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Constellation Art (88)</strong>
              <small>Stellarium Western illustrations plus three supplemental vector drawings; Earth-centred celestial sphere.</small>
            </span>
            <input type="checkbox" checked={showConstellationArt} onChange={(event) => {
              const enabled = event.target.checked;
              showConstellationArtRef.current = enabled;
              setShowConstellationArt(enabled);
              constellationArtOverlayRef.current?.setVisible(enabled);
              const activeViewer = viewerRef.current;
              if (activeViewer && !activeViewer.isDestroyed()) {
                activeViewer.scene.globe.depthTestAgainstTerrain = enabled || (starFieldOverlayRef.current?.isVisible() ?? false);
              }
            }} />
          </label>
          <div className="star-glow-control">
            <div className="star-glow-control-heading"><strong>Constellation Art Opacity</strong><output>{Math.round(constellationArtOpacity * 100)}%</output></div>
            <input className="star-glow-range" type="range" min="0.1" max="1" step="0.05" value={constellationArtOpacity} onChange={(event) => {
              const value = Number(event.target.value);
              constellationArtOpacityRef.current = value;
              setConstellationArtOpacity(value);
              constellationArtOverlayRef.current?.setOpacity(value);
            }} />
          </div>
          <div className="star-glow-control">
            <div className="star-glow-control-heading"><strong>Constellation Art Scale</strong><output>{constellationArtScale.toFixed(2)}×</output></div>
            <input className="star-glow-range" type="range" min="0.5" max="2" step="0.05" value={constellationArtScale} onChange={(event) => {
              const value = Number(event.target.value);
              constellationArtScaleRef.current = value;
              setConstellationArtScale(value);
              constellationArtOverlayRef.current?.setScale(value);
            }} />
          </div>
          <div className="solar-shadow-note">
            Art is placed by your Unreal RA/Dec constellation centres on the same 100-million-km Earth-centred celestial sphere as the stars.
            Black backgrounds are converted to alpha, and globe/terrain depth testing hides artwork behind the Earth.
          </div>
          """
    source = replace_once(source, ui_anchor, ui + ui_anchor, "Constellation-art Overlays control")

    backup(APP)
    backup(TS_TARGET)
    APP.write_text(source, encoding="utf-8")
    shutil.copy2(ROOT / "constellation-art.ts", TS_TARGET)
    print("Updated:", APP)
    print("Created:", TS_TARGET)

def main() -> None:
    if not (ROOT / "package.json").exists() or not (ROOT / "src").exists():
        fail("Run this installer from eclipse-web-starter/frontend/.")
    print("Preparing artwork for all 88 IAU constellations…")
    manifest = build_art_manifest()
    print(f"Artwork ready: {manifest['illustrationCount']} total · {manifest['stellariumArtworkCount']} Stellarium · {manifest['supplementalArtworkCount']} supplemental.")
    patch_app()
    print("\nInstallation complete.")
    print("Next: npm run build")
    print("If the build passes: npm run dev")

if __name__ == "__main__":
    main()
