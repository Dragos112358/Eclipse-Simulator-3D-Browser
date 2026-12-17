#!/usr/bin/env python3
"""Patch V2.2: remove NASA VIIRS clouds, reuse the interactive Location Placement
map for saved launch points, and port the full desktop Credits & Licenses catalogue.

Run from eclipse-web-starter/frontend:
    python3 fix_settings_performance_v2_2.py

The script edits src/App.tsx, src/simulator-settings.css and the existing
LocationPlacement component. It does not write to GitHub. Timestamped backups
are created before the files are changed.
"""

from __future__ import annotations

import datetime as _datetime
import re
import shutil
import sys
from pathlib import Path

MARKER = "// ECLIPSE_SIMULATOR_SETTINGS_V2_LOCATION_AND_CREDITS"


def find_frontend_root() -> Path:
    candidates: list[Path] = []
    if len(sys.argv) > 1:
        supplied = Path(sys.argv[1]).expanduser().resolve()
        candidates.extend([supplied, supplied / "frontend", supplied / "eclipse-web-starter" / "frontend"])
    here = Path.cwd().resolve()
    script_dir = Path(__file__).resolve().parent
    candidates.extend([
        here,
        here / "frontend",
        here / "eclipse-web-starter" / "frontend",
        script_dir,
        script_dir / "frontend",
        script_dir / "eclipse-web-starter" / "frontend",
    ])
    for candidate in candidates:
        if (candidate / "src" / "App.tsx").is_file() and (candidate / "package.json").is_file():
            return candidate
    searched = "\n".join(f"  - {p}" for p in candidates)
    raise FileNotFoundError(
        "Nu gasesc frontend/src/App.tsx. Ruleaza scriptul din eclipse-web-starter/frontend "
        "(langa package.json) sau da-i calea frontend-ului.\nCai verificate:\n" + searched
    )


def replace_once(source: str, old: str, new: str, label: str, *, allow_already: bool = True) -> str:
    count = source.count(old)
    if count == 1:
        return source.replace(old, new, 1)
    if count == 0 and allow_already and new and new in source:
        return source
    raise RuntimeError(
        f"Nu pot aplica '{label}': ancora trebuia sa apara o singura data, dar apare de {count} ori. "
        "Nu am scris niciun fisier."
    )


def replace_all_exact(source: str, old: str, new: str, label: str, *, min_count: int = 1) -> str:
    """Replace every occurrence when the same bookkeeping line is legitimately repeated."""
    count = source.count(old)
    if count < min_count:
        raise RuntimeError(
            f"Nu pot aplica '{label}': ancora trebuia sa apara de cel putin {min_count} ori, "
            f"dar apare de {count} ori. Nu am scris niciun fisier."
        )
    return source.replace(old, new)


def remove_regex_once(source: str, pattern: str, label: str, *, flags: int = re.MULTILINE | re.DOTALL) -> str:
    updated, count = re.subn(pattern, "", source, count=1, flags=flags)
    if count != 1:
        raise RuntimeError(f"Nu pot elimina '{label}': blocul a fost gasit de {count} ori. Nu am scris niciun fisier.")
    return updated


def remove_lines_by_code(source: str, code_line: str, label: str) -> str:
    """Remove a standalone code line regardless of indentation or CRLF/LF."""
    target = code_line.strip()
    kept = []
    removed = 0
    for line in source.splitlines(keepends=True):
        if line.strip() == target:
            removed += 1
            continue
        kept.append(line)
    # Zero is safe: the line may already have been removed in a partially patched tree.
    return "".join(kept)


def credits_data_ts() -> str:
    return r'''// ECLIPSE_SIMULATOR_SETTINGS_V2_LOCATION_AND_CREDITS
// Credits retained from the original desktop application and adapted to the
// browser implementation where the underlying rendering technology differs.
type SimulatorCreditEntry = { title: string; details: string; url?: string };
type SimulatorCreditSection = { title: string; entries: SimulatorCreditEntry[] };
const SIMULATOR_CREDITS: SimulatorCreditSection[] = [
  {
    title: 'DEVELOPMENT',
    entries: [
      { title: 'Thesis Supervisor', details: 'Assoc. Prof. Victor-Iosif Asavei, PhD' },
      { title: 'Thesis Supervisor', details: 'Lect. Florin-Catalin Tudose, PhD' },
      { title: 'Scientific Coordinator', details: 'Astronomer Catalin Beldea' },
      { title: 'Developer', details: 'Dragos-Eduard-Gabriel Boncan' },
    ],
  },
  {
    title: 'SOFTWARE & ASTRONOMY ENGINE',
    entries: [
      { title: '3D Globe Rendering', details: 'CesiumJS and Cesium ion power the browser edition. The original native desktop edition used Cesium for Unreal.', url: 'https://cesium.com/' },
      { title: 'Astronomical Calculations', details: 'Powered by Skyfield (Brandon Rhodes).', url: 'https://rhodesmill.org/skyfield/' },
      { title: 'Ephemeris Data', details: 'NASA JPL DE441/DE440 SPICE kernels supplied by NASA NAIF.', url: 'https://naif.jpl.nasa.gov/' },
      { title: 'Solar Eclipses Catalog', details: 'Historical eclipse database (13000 BC – 17000 AD) compiled by John Irwin.', url: 'http://www.jir1667.plus.com/eclipse/eclipsecats3/index.html' },
      { title: 'Earth Rotation Data', details: 'finals2000A.all supplied by the International Earth Rotation and Reference Systems Service (IERS).', url: 'https://www.iers.org/IERS/EN/DataProducts/EarthOrientationData/eop.html' },
      { title: 'Background Stars Catalog', details: 'HYG Database by David Nash / Astronexus (CC BY-SA 4.0).', url: 'https://www.astronexus.com/hyg' },
      { title: 'Video Processing (FFmpeg)', details: 'This project uses FFmpeg, open-source software licensed under GPLv3. Source code is available on the official website.', url: 'https://ffmpeg.org/' },
      { title: 'Fallback Map Imagery', details: 'OpenStreetMap raster tiles. Map data © OpenStreetMap contributors; attribution and ODbL terms apply.', url: 'https://www.openstreetmap.org/copyright' },
      { title: 'Geocoding Service', details: 'Powered by Nominatim. Map data © OpenStreetMap contributors.', url: 'https://www.openstreetmap.org/copyright' },
      { title: 'Python Language', details: 'Backend server powered by Python Software Foundation technology.', url: 'https://www.python.org/' },
      { title: 'NumPy Library', details: 'Scientific computing library for Python (BSD license).', url: 'https://numpy.org/' },
      { title: 'GeoPy Library', details: 'Geocoding client for Python (MIT license).', url: 'https://geopy.readthedocs.io/' },
    ],
  },
  {
    title: 'VISUAL CONTENT (TEXTURES & 3D MODELS)',
    entries: [
      { title: 'Earth 2D Texture', details: 'NASA Scientific Visualization Studio (Public Domain).', url: 'https://svs.gsfc.nasa.gov/2915' },
      { title: 'Moon Texture', details: 'NASA Scientific Visualization Studio (Public Domain).', url: 'https://svs.gsfc.nasa.gov/4720/' },
      { title: 'Total Solar Eclipse Photo', details: 'NASA Science (Public Domain).', url: 'https://science.nasa.gov/solar-system/skywatching/april-8-total-solar-eclipse-through-the-eyes-of-nasa/' },
      { title: 'Planetary Textures', details: 'Provided by SolarSystemScope.com (CC BY 4.0).', url: 'https://www.solarsystemscope.com/textures/' },
      { title: 'Europa Texture', details: 'USGS Astrogeology Science Center (Public Domain).', url: 'https://astrogeology.usgs.gov/search/map/europa_voyager_galileo_ssi_global_mosaic_500m' },
      { title: 'Io Texture', details: 'USGS Astrogeology Science Center (Public Domain).', url: 'https://astrogeology.usgs.gov/search/map/io_galileo_ssi_voyager_color_merged_global_mosaic_1km' },
      { title: 'Ganymede Texture', details: 'NASA Science 3D Resources (Public Domain).', url: 'https://science.nasa.gov/3d-resources/jupiter-ganymede/' },
      { title: 'Callisto Texture', details: 'By Askaniy via Wikimedia Commons (CC BY-SA).', url: 'https://commons.wikimedia.org/wiki/File:Callisto_map_by_Askaniy.png' },
      { title: 'Triton Texture', details: 'By Askaniy via DeviantArt (CC BY-SA).', url: 'https://www.deviantart.com/askaniy/art/Triton-Texture-Map-14K-761940736' },
      { title: 'Titan Atmosphere Texture', details: 'Based on original radar work by FarGetaNik (Celestia Motherlode), processed under CC BY-SA.', url: 'http://www.celestiamotherlode.net/addon/addon_1675.html' },
      { title: '3D Drone Model', details: '“DJI FPV by SDC” by SDC PERFORMANCE (CC BY 4.0).', url: 'https://sketchfab.com/3d-models/dji-fpv-by-sdc-high-performance-drone-d471ea8c6235457b8e131842e2cf3783' },
      { title: 'Constellation Illustrations', details: 'Western Skycultures from Stellarium (GPL).', url: 'https://github.com/Stellarium/stellarium-skycultures/tree/master/western/illustrations' },
    ],
  },
  {
    title: 'RESEARCH & INSPIRATION',
    entries: [
      { title: 'Eclipse Geometry & Concepts', details: 'Inspired by the work of Xavier Jubier.', url: 'http://xjubier.free.fr/en/site_pages/solar_eclipses/TSE_2026_GoogleMapFull.html' },
      { title: 'User Interface Icons', details: 'Generated with the assistance of Anthropic Claude.', url: 'https://www.anthropic.com/' },
    ],
  },
];
'''


def credits_jsx() -> str:
    return r'''      {settingsCreditsOpen && (
        <section className="simulator-credits-overlay" role="dialog" aria-modal="true" aria-label="Credits and licenses">
          <div className="simulator-credits-window">
            <header className="simulator-credits-header">
              <div>
                <span className="simulator-credits-kicker">ECLIPSE SIMULATOR · ATTRIBUTION</span>
                <h2>CREDITS &amp; LICENSES</h2>
              </div>
              <button type="button" className="simulator-credits-close" onClick={() => setSettingsCreditsOpen(false)} aria-label="Close credits">×</button>
            </header>
            <div className="simulator-credits-scroll">
              {SIMULATOR_CREDITS.map((section, sectionIndex) => (
                <section className="simulator-credits-section" key={section.title}>
                  <h3><span>{String(sectionIndex + 1).padStart(2, '0')}</span>{section.title}</h3>
                  {section.entries.map((entry, entryIndex) => (
                    <article className="simulator-credits-entry" key={`${entry.title}-${entryIndex}`}>
                      <div className="simulator-credits-entry-heading">
                        <strong>• {entry.title}</strong>
                        {entry.url && <a href={entry.url} target="_blank" rel="noreferrer">VIEW LINK ↗</a>}
                      </div>
                      <p>{entry.details}</p>
                    </article>
                  ))}
                </section>
              ))}
              <p className="simulator-credits-legal">
                This software requires an active internet connection to retrieve current ephemeris data and remote map resources.
                All textures, models, software libraries and astronomical datasets remain subject to their respective licenses and attribution requirements.
                The original native desktop edition uses Unreal® Engine. Unreal® is a trademark or registered trademark of Epic Games, Inc. in the United States and elsewhere. Unreal® Engine, Copyright 1998–2026, Epic Games, Inc. All rights reserved.
                The browser edition uses CesiumJS for 3D globe rendering; it is not an Unreal Engine runtime.
              </p>
            </div>
            <footer className="simulator-credits-footer">
              <span>THIRD-PARTY WORKS REMAIN THE PROPERTY OF THEIR RESPECTIVE AUTHORS</span>
              <button type="button" onClick={() => setSettingsCreditsOpen(false)}>CLOSE</button>
            </footer>
          </div>
        </section>
      )}
'''


def patch_app(source: str) -> str:
    if MARKER in source:
        print("OK: Patch-ul V2.2 este deja prezent in App.tsx.")
        return source

    # Settings styles are stored in their own stylesheet; make sure App imports it.
    if "import './simulator-settings.css';" not in source:
        source = replace_once(
            source,
            "import './simulator-menus.css';\n",
            "import './simulator-menus.css';\nimport './simulator-settings.css';\n",
            "import simulator settings stylesheet",
        )

    # Remove cloud imagery-only imports and constants.
    source = replace_once(source, "  Credit,\n", "", "Cesium Credit import")
    source = replace_once(source, "  WebMapServiceImageryProvider,\n", "", "WMS cloud imagery import")
    source = replace_once(source, "  WebMercatorTilingScheme,\n", "", "WMS tiling scheme import")
    source = replace_once(source, "const NASA_CLOUD_LAYER_ID = 'VIIRS_SNPP_CorrectedReflectance_TrueColor';\n", "", "NASA VIIRS layer constant")

    # Delete the old NASA WMS imagery provider factory.
    source = remove_regex_once(
        source,
        r"^function createNasaCloudImageryProvider\(dateValue: string, maximumLevel = 9\): WebMapServiceImageryProvider \{.*?^\}\n\n(?=function errorMessage\()",
        "NASA VIIRS provider factory",
    )

    # Remove NASA cloud fields from the persisted settings schema. Unknown old localStorage keys are ignored.
    for old in [
        "type SettingsCloudQuality = 'off' | 'low' | 'balanced' | 'high';\n",
        "  cloudQuality: SettingsCloudQuality;\n",
        "  cloudOpacity: number;\n",
        "  cloudsVisible: boolean;\n",
        "  cloudQuality: 'high',\n",
        "  cloudOpacity: 0.72,\n",
        "  cloudsVisible: false,\n",
        "    cloudQuality: allowed(value.cloudQuality, ['off', 'low', 'balanced', 'high'] as const, DEFAULT_SIMULATOR_SETTINGS.cloudQuality),\n",
        "    cloudOpacity: clampNumber(value.cloudOpacity, DEFAULT_SIMULATOR_SETTINGS.cloudOpacity, 0.1, 1),\n",
        "    cloudsVisible: Boolean(value.cloudsVisible),\n",
    ]:
        source = replace_once(source, old, "", f"remove settings cloud field: {old.strip()}")

    # Remove the cloud icon from the toolbar icon component.
    source = replace_once(
        source,
        "function Icon({ name }: { name: 'view' | 'eclipse' | 'cloud' | 'play' | 'pause' | 'close' | 'minus' | 'plus' }) {",
        "function Icon({ name }: { name: 'view' | 'eclipse' | 'play' | 'pause' | 'close' | 'minus' | 'plus' }) {",
        "Icon union cloud case",
    )
    source = replace_once(
        source,
        "    case 'cloud':\n      return <svg viewBox=\"0 0 32 32\" aria-hidden=\"true\"><path {...common} d=\"M8 24h16a5 5 0 0 0 .4-10 8.5 8.5 0 0 0-16.3-1.6A5.8 5.8 0 0 0 8 24Z\"/><path {...common} d=\"M11 28h13\" opacity=\".55\"/></svg>;\n",
        "",
        "remove cloud toolbar icon",
    )

    # Remove all NASA cloud references and state/ref holders.
    for old in [
        "  const cloudSatelliteLayerRef = useRef<ImageryLayer | null>(null);\n",
        "  const baseImageryLayersRef = useRef<ImageryLayer[]>([]);\n",
        "  const cloudImageryDateRef = useRef('');\n",
        "  const setCloudImageryDateRef = useRef<((dateValue: string, forceReload?: boolean) => void) | null>(null);\n",
        "  const cloudsVisibleRef = useRef(false);\n",
        "  const [cloudsVisible, setCloudsVisible] = useState(simulatorSettings.cloudsVisible && simulatorSettings.cloudQuality !== 'off');\n",
    ]:
        source = replace_once(source, old, "", f"remove cloud state: {old.strip()}")

    source = remove_regex_once(
        source,
        r"^  const toggleClouds = useCallback\(\(\) => \{.*?^  \}, \[\]\);\n\n(?=  const togglePlay =)",
        "NASA cloud toolbar toggle callback",
    )
    source = replace_once(source, "    let satelliteCloudLayer: ImageryLayer | null = null;\n", "", "NASA cloud layer local variable")
    source = replace_once(source, "    cloudsVisibleRef.current = startupSettings.cloudsVisible && startupSettings.cloudQuality !== 'off';\n    setCloudsVisible(cloudsVisibleRef.current);\n\n", "", "NASA cloud startup state")
    source = replace_once(source, "        fallbackLayer.show = !cloudsVisibleRef.current;\n", "        fallbackLayer.show = true;\n", "show fallback basemap normally")
    source = replace_once(source, "            ionLayer.show = !cloudsVisibleRef.current;\n", "            ionLayer.show = true;\n", "show Cesium imagery normally")

    # Remove the NASA layer installer and date-refresh effect.
    source = remove_regex_once(
        source,
        r"^      // NASA GIBS VIIRS true-colour daily imagery contains real observed clouds\.\n      // It follows the selected simulation date \(not the computer's current date\)\.\n      const installNasaCloudImagery = .*?^      installNasaCloudImagery\(INITIAL_DATE\);\n\n",
        "NASA VIIRS imagery installer",
    )
    source = replace_once(source, "  useEffect(() => {\n    setCloudImageryDateRef.current?.(date);\n  }, [date]);\n\n", "", "NASA cloud imagery date reload effect")
    source = replace_once(source, "      // Terrain samples are fetched from the terrain provider only; the NASA cloud layer is imagery.\n", "      // Terrain height is sampled only from the terrain provider, never from imagery layers.\n", "update terrain sampling comment")

    # The scene-render-error handler used to disable the optional NASA layer. Keep a useful generic WebGL diagnostic.
    source = replace_once(
        source,
        """      onSceneRenderError = (_scene, renderError) => {
        const message = errorMessage(renderError);
        console.error('[Cesium] Scene render error:', renderError);
        if (/maximum texture size|texture size \\(0\\)/i.test(message)) {
          if (satelliteCloudLayer) satelliteCloudLayer.show = false;
          cloudsVisibleRef.current = false;
          setCloudsVisible(false);
          for (const baseLayer of baseImageryLayersRef.current) {
            if (baseLayer && !baseLayer.isDestroyed()) baseLayer.show = true;
          }
          setMapNotice('The optional NASA satellite layer was disabled after a WebGL texture error. The globe and drone remain available.');
        }
      };
""",
        """      onSceneRenderError = (_scene, renderError) => {
        const message = errorMessage(renderError);
        console.error('[Cesium] Scene render error:', renderError);
        if (/maximum texture size|texture size \\(0\\)/i.test(message)) {
          setMapNotice('A WebGL texture-size issue was detected. Try reducing terrain detail or 3D resolution in Settings.');
        }
      };
""",
        "remove NASA-specific WebGL fallback handler",
    )

    # Remove base-layer bookkeeping used only by the removed cloud toggle.
    # The ionLayer assignment can occur in more than one fallback/retry branch;
    # those repeated occurrences are intentional and all are cloud-toggle state.
    source = re.sub(
        r"^[ \t]*baseImageryLayersRef\.current = \[ionLayer\];\n",
        "",
        source,
        flags=re.MULTILINE,
    )
    for old in [
        "baseImageryLayersRef.current = [fallbackLayer];",
        "baseImageryLayersRef.current = fallbackLayer ? [fallbackLayer] : [];",
        "if (satelliteCloudLayer && !viewer?.isDestroyed()) satelliteCloudLayer.show = false;",
        "cloudSatelliteLayerRef.current = null;",
        "baseImageryLayersRef.current = [];",
        "setCloudImageryDateRef.current = null;",
        "cloudImageryDateRef.current = '';",
    ]:
        source = remove_lines_by_code(source, old, f"remove cloud-only bookkeeping: {old}")

    # Remove cloud UI from the toolbar, settings, scene status and live-apply handler.
    source = replace_once(
        source,
        """          <button type=\"button\" className={`tool-button ${cloudsVisible ? 'selected' : ''}`} onClick={toggleClouds} title={cloudsVisible ? 'Return to Cesium ion imagery' : 'Show observed cloud cover in NASA VIIRS satellite imagery'}>
            <span className=\"tool-icon\"><Icon name=\"cloud\"/></span>
            <span className=\"tool-caption\">CLOUDS {cloudsVisible ? 'SATELLITE' : 'OFF'}</span>
          </button>
""",
        "",
        "remove NASA cloud toolbar button",
    )
    source = replace_once(
        source,
        """                <div className=\"simulator-settings-row\">
                  <label htmlFor=\"settings-cloud-quality\">NASA cloud imagery detail</label>
                  <select id=\"settings-cloud-quality\" value={settingsDraft.cloudQuality} onChange={(event) => setSettingsDraft((current) => ({ ...current, cloudQuality: event.target.value as SettingsCloudQuality, cloudsVisible: event.target.value === 'off' ? false : current.cloudsVisible }))}>
                    <option value=\"off\">Off</option><option value=\"low\">Low · faster tiles</option><option value=\"balanced\">Balanced</option><option value=\"high\">High · detailed tiles</option>
                  </select>
                </div>
                <div className=\"simulator-settings-slider-row\">
                  <label htmlFor=\"settings-cloud-opacity\">Cloud layer opacity <strong>{Math.round(settingsDraft.cloudOpacity * 100)}%</strong></label>
                  <input id=\"settings-cloud-opacity\" type=\"range\" min=\"0.1\" max=\"1\" step=\"0.01\" value={settingsDraft.cloudOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, cloudOpacity: Number(event.target.value) }))}/>
                </div>
                <label className=\"simulator-settings-check\"><input type=\"checkbox\" checked={settingsDraft.cloudsVisible && settingsDraft.cloudQuality !== 'off'} disabled={settingsDraft.cloudQuality === 'off'} onChange={(event) => setSettingsDraft((current) => ({ ...current, cloudsVisible: event.target.checked }))}/><span>Show NASA VIIRS cloud imagery on startup</span></label>
""",
        "",
        "remove NASA cloud settings controls",
    )
    source = replace_once(
        source,
        "      <div className=\"scene-status\"><span>{imageryStatus}</span><i/> <span>{terrainStatus}</span>{cloudsVisible && <><i/><span>NASA VIIRS TRUE-COLOUR · DAILY</span></>}</div>\n",
        "      <div className=\"scene-status\"><span>{imageryStatus}</span><i/> <span>{terrainStatus}</span></div>\n",
        "remove NASA cloud scene status",
    )
    source = replace_once(
        source,
        """    const shouldShowClouds = next.cloudsVisible && next.cloudQuality !== 'off';
    cloudsVisibleRef.current = shouldShowClouds;
    setCloudsVisible(shouldShowClouds);
    for (const baseLayer of baseImageryLayersRef.current) {
      if (baseLayer && !baseLayer.isDestroyed()) baseLayer.show = !shouldShowClouds;
    }
    if (cloudSatelliteLayerRef.current && !cloudSatelliteLayerRef.current.isDestroyed()) {
      cloudSatelliteLayerRef.current.alpha = next.cloudOpacity;
      cloudSatelliteLayerRef.current.show = shouldShowClouds;
    }
    if (setCloudImageryDateRef.current) {
      setCloudImageryDateRef.current(cloudImageryDateRef.current || INITIAL_DATE, true);
    }

""",
        "",
        "remove NASA cloud live apply behaviour",
    )

    # Remove the old 3D-globe click-to-set-start mode; the 2D LocationPlacement
    # component below will be the single launch-location workflow.
    for old in [
        "  const settingsPickStartModeRef = useRef(false);\n",
        "  const lastSettingsMapPickRef = useRef<{ at: number; x: number; y: number } | null>(null);\n",
        "  const [settingsPickMode, setSettingsPickMode] = useState(false);\n",
    ]:
        source = replace_once(source, old, "", f"remove previous 3D start-picker state: {old.strip()}")
    source = replace_once(
        source,
        "  const [settingsCreditsOpen, setSettingsCreditsOpen] = useState(false);\n",
        "  const [settingsCreditsOpen, setSettingsCreditsOpen] = useState(false);\n  const [settingsLocationPickerOpen, setSettingsLocationPickerOpen] = useState(false);\n",
        "add LocationPlacement modal state",
    )
    source = remove_regex_once(
        source,
        r"^      const pickSettingsStartLocationAt = \(position: Cartesian2\): boolean => \{.*?^      \};\n\n(?=      clickHandler = new ScreenSpaceEventHandler)",
        "old Cesium canvas start-location picker helper",
    )
    source = replace_once(
        source,
        "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        if (pickSettingsStartLocationAt(movement.position)) return;\n        if (selectAstronomicalBodyAt(movement.position)) return;\n",
        "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        if (selectAstronomicalBodyAt(movement.position)) return;\n",
        "remove old picker from Cesium left click",
    )
    source = replace_once(
        source,
        "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        if (!settingsPickStartModeRef.current) selectAstronomicalBodyAt(movement.position);\n      }, ScreenSpaceEventType.RIGHT_CLICK);\n",
        "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        selectAstronomicalBodyAt(movement.position);\n      }, ScreenSpaceEventType.RIGHT_CLICK);\n",
        "restore ordinary celestial right click",
    )
    source = replace_once(
        source,
        "        if (pickSettingsStartLocationAt(position)) return;\n        selectAstronomicalBodyAt(position);\n",
        "        selectAstronomicalBodyAt(position);\n",
        "remove old picker from native left click",
    )
    source = replace_all_exact(
        source,
        "        if (!settingsPickStartModeRef.current) selectAstronomicalBodyAt(position);\n",
        "        selectAstronomicalBodyAt(position);\n",
        "restore ordinary native right-click and auxiliary-click selection",
        min_count=2,
    )
    source = replace_once(
        source,
        """        if (event.key.toLowerCase() === 'escape') {
          setEclipsePanelOpen(false);
          if (settingsPickStartModeRef.current) {
            settingsPickStartModeRef.current = false;
            lastSettingsMapPickRef.current = null;
            setSettingsPickMode(false);
            setSettingsOpen(true);
          }
        }
""",
        "        if (event.key.toLowerCase() === 'escape') setEclipsePanelOpen(false);\n",
        "remove old 3D picker Escape handling",
    )
    source = replace_once(
        source,
        "    setSettingsOpen(false);\n    setSettingsPickMode(false);\n    settingsPickStartModeRef.current = false;\n    setMapNotice(applyNotice);\n",
        "    setSettingsOpen(false);\n    setSettingsLocationPickerOpen(false);\n    setMapNotice(applyNotice);\n",
        "remove old picker reset on apply",
    )
    source = remove_regex_once(
        source,
        r"^      \{settingsPickMode && \(\n        <div className=\"settings-map-pick-banner\".*?^      \)}\n\n(?=      \{cameraPerspectivesOpen &&)",
        "old 3D map-pick banner",
    )

    # Replace the coordinate-only start panel with a summary and an entry point to
    # the existing city-search / draggable 2D map component.
    source = replace_once(
        source,
        """              <section className=\"simulator-settings-section\">
                <div className=\"simulator-settings-section-title\"><span>04</span><h3>FLIGHT START LOCATION</h3></div>
                <div className=\"simulator-settings-coordinate-grid\">
                  <label>Latitude
                    <input type=\"number\" min=\"-89.9\" max=\"89.9\" step=\"0.00001\" value={settingsDraft.startLatitude} onChange={(event) => setSettingsDraft((current) => ({ ...current, startLatitude: Number(event.target.value) }))}/>
                  </label>
                  <label>Longitude
                    <input type=\"number\" min=\"-180\" max=\"180\" step=\"0.00001\" value={settingsDraft.startLongitude} onChange={(event) => setSettingsDraft((current) => ({ ...current, startLongitude: Number(event.target.value) }))}/>
                  </label>
                </div>
                <div className=\"simulator-settings-slider-row\">
                  <label htmlFor=\"settings-start-altitude\">Drone height above ground <strong>{Math.round(settingsDraft.startAltitudeOffset)} m</strong></label>
                  <input id=\"settings-start-altitude\" type=\"range\" min=\"1\" max=\"12000\" step=\"1\" value={settingsDraft.startAltitudeOffset} onChange={(event) => setSettingsDraft((current) => ({ ...current, startAltitudeOffset: Number(event.target.value) }))}/>
                </div>
                <div className=\"simulator-settings-button-row\">
                  <button type=\"button\" className=\"settings-secondary-button\" onClick={() => {
                    const current = droneStateRef.current;
                    if (!current) { setSettingsMessage('Drone telemetry is not ready yet.'); return; }
                    setSettingsDraft((draft) => ({ ...draft, startLatitude: current.latitude, startLongitude: current.longitude, startAltitudeOffset: Math.max(0.6, current.altitude - droneReferenceElevationRef.current) }));
                    setSettingsMessage('Current drone position copied. Press APPLY SETTINGS to save it as the next launch point.');
                  }}>USE CURRENT DRONE POSITION</button>
                  <button type=\"button\" className=\"settings-map-button\" onClick={() => {
                    settingsPickStartModeRef.current = true;
                    lastSettingsMapPickRef.current = null;
                    setSettingsPickMode(true);
                    setSettingsOpen(false);
                    setMainMenuOpen(false);
                    selectCameraPerspective('overhead');
                    setMapNotice('START LOCATION PICKER · Click the Earth once. This will not teleport the drone.');
                  }}>PICK ON 3D GLOBE</button>
                </div>
                <p className=\"simulator-settings-hint\">The selected coordinates and altitude are saved for the next application start; they do not move the drone immediately.</p>
              </section>
""",
        """              <section className=\"simulator-settings-section\">
                <div className=\"simulator-settings-section-title\"><span>04</span><h3>FLIGHT START LOCATION</h3></div>
                <div className=\"simulator-settings-static-row simulator-settings-start-location-display\">
                  <span>Saved launch coordinates</span>
                  <strong>{settingsDraft.startLatitude.toFixed(5)}°, {settingsDraft.startLongitude.toFixed(5)}° · {Math.round(settingsDraft.startAltitudeOffset)} m AGL</strong>
                </div>
                <div className=\"simulator-settings-button-row\">
                  <button type=\"button\" className=\"settings-secondary-button\" onClick={() => {
                    const current = droneStateRef.current;
                    if (!current) { setSettingsMessage('Drone telemetry is not ready yet.'); return; }
                    setSettingsDraft((draft) => ({ ...draft, startLatitude: current.latitude, startLongitude: current.longitude, startAltitudeOffset: Math.max(0.6, current.altitude - droneReferenceElevationRef.current) }));
                    setSettingsMessage('Current drone position copied. Press APPLY SETTINGS to save it as the next launch point.');
                  }}>USE CURRENT DRONE POSITION</button>
                  <button type=\"button\" className=\"settings-map-button\" onClick={() => {
                    setSettingsOpen(false);
                    setSettingsLocationPickerOpen(true);
                  }}>OPEN INTERACTIVE MAP</button>
                </div>
                <p className=\"simulator-settings-hint\">Search for a city, enter exact latitude / longitude, or click the 2D world map. Drag to pan and use the mouse wheel or + / − controls to zoom. The selected location is saved as the next launch point only after you press APPLY SETTINGS.</p>
              </section>
""",
        "replace start location controls with 2D LocationPlacement launcher",
    )

    # Render the full original credits catalogue as its own scrollable dialog.
    source = replace_once(
        source,
        """              <section className=\"simulator-settings-section\">
                <div className=\"simulator-settings-section-title\"><span>06</span><h3>CREDITS &amp; LICENSES</h3></div>
                <button type=\"button\" className=\"settings-secondary-button settings-credits-toggle\" onClick={() => setSettingsCreditsOpen((open) => !open)}>{settingsCreditsOpen ? 'HIDE CREDITS' : 'VIEW CREDITS & LICENSES'}</button>
                {settingsCreditsOpen && (
                  <div className=\"simulator-settings-credits\">
                    <p><strong>CesiumJS / Cesium ion</strong> — 3D globe rendering, World Imagery and World Terrain. <a href=\"https://cesium.com/\" target=\"_blank\" rel=\"noreferrer\">Cesium</a></p>
                    <p><strong>NASA GIBS / VIIRS</strong> — optional observed cloud and satellite imagery layer. <a href=\"https://www.earthdata.nasa.gov/data/tools/gibs\" target=\"_blank\" rel=\"noreferrer\">NASA GIBS</a></p>
                    <p><strong>OpenStreetMap</strong> — fallback map tiles. <a href=\"https://www.openstreetmap.org/copyright\" target=\"_blank\" rel=\"noreferrer\">OpenStreetMap attribution</a></p>
                    <p><strong>Skyfield / JPL DE440</strong> — astronomical ephemeris calculations supplied by the simulator backend. <a href=\"https://rhodesmill.org/skyfield/\" target=\"_blank\" rel=\"noreferrer\">Skyfield</a> · <a href=\"https://ssd.jpl.nasa.gov/planets/eph_export.html\" target=\"_blank\" rel=\"noreferrer\">JPL ephemerides</a></p>
                    <p className=\"simulator-settings-hint\">Third-party data and libraries retain their own terms and attribution requirements. Check the dependency licence files and the provider terms when redistributing the project.</p>
                  </div>
                )}
              </section>
""",
        """              <section className=\"simulator-settings-section\">
                <div className=\"simulator-settings-section-title\"><span>06</span><h3>CREDITS &amp; LICENSES</h3></div>
                <button type=\"button\" className=\"settings-secondary-button settings-credits-toggle\" onClick={() => setSettingsCreditsOpen(true)}>VIEW CREDITS &amp; LICENSES</button>
                <p className=\"simulator-settings-hint\">Development contributors, astronomy data providers, software dependencies, visual assets, licenses and research references.</p>
              </section>
""",
        "replace short inline credits with full credits viewer button",
    )

    # Insert the complete desktop credits list as typed data.
    source = replace_once(source, "function loadSimulatorSettings(): SimulatorSettings {\n", credits_data_ts() + "\nfunction loadSimulatorSettings(): SimulatorSettings {\n", "insert complete credits dataset")

    # Add the reusable 2D city / coordinates / map picker and standalone credits dialog.
    jsx_insert = credits_jsx() + r'''      {settingsLocationPickerOpen && (
        <LocationPlacement
          initialLocation={{
            latitude: settingsDraft.startLatitude,
            longitude: settingsDraft.startLongitude,
            elevation_m: settingsDraft.startAltitudeOffset,
          }}
          altitudeMode="agl"
          onClose={() => {
            setSettingsLocationPickerOpen(false);
            setSettingsOpen(true);
          }}
          onApply={(location) => {
            setSettingsDraft((draft) => ({
              ...draft,
              startLatitude: location.latitude,
              startLongitude: location.longitude,
              startAltitudeOffset: Math.max(0.6, location.elevation_m),
            }));
            setSettingsMessage(`Next launch point selected: ${location.latitude.toFixed(5)}°, ${location.longitude.toFixed(5)}° · ${Math.round(location.elevation_m)} m AGL. Press APPLY SETTINGS to save.`);
            setSettingsLocationPickerOpen(false);
            setSettingsOpen(true);
          }}
        />
      )}
'''
    source = replace_once(source, "      {cameraPerspectivesOpen && (\n", jsx_insert + "      {cameraPerspectivesOpen && (\n", "render credits and interactive launch map")

    # Mark the completed patch near the settings state block as an idempotency guard.
    source = replace_once(
        source,
        "  const [settingsLocationPickerOpen, setSettingsLocationPickerOpen] = useState(false);\n",
        "  const [settingsLocationPickerOpen, setSettingsLocationPickerOpen] = useState(false);\n  " + MARKER + "\n",
        "mark settings V2",
    )

    # Sanity checks: old feature paths must be entirely gone and both new workflows present.
    forbidden = [
        "NASA_CLOUD_LAYER_ID", "NASA VIIRS", "VIIRS_SNPP", "cloudsVisible", "cloudsVisibleRef",
        "setCloudsVisible", "cloudQuality", "cloudOpacity", "toggleClouds", "createNasaCloudImageryProvider",
        "satelliteCloudLayer", "cloudSatelliteLayerRef", "setCloudImageryDateRef", "cloudImageryDateRef",
        "WebMapServiceImageryProvider", "WebMercatorTilingScheme", "baseImageryLayersRef",
        "settingsPickMode", "settingsPickStartModeRef",
        "pickSettingsStartLocationAt", "PICK ON 3D GLOBE",
    ]
    leftovers = [term for term in forbidden if term in source]
    if leftovers:
        raise RuntimeError("Au ramas referinte vechi dupa patch: " + ", ".join(leftovers) + ". Nu am scris niciun fisier.")
    required = ["SIMULATOR_CREDITS", "<LocationPlacement", "OPEN INTERACTIVE MAP", "simulator-credits-overlay"]
    missing = [term for term in required if term not in source]
    if missing:
        raise RuntimeError("Lipsesc elemente noi din App.tsx: " + ", ".join(missing) + ". Nu am scris niciun fisier.")
    return source



def patch_location_component(source: str) -> str:
    marker = "// LOCATION_PLACEMENT_ALTITUDE_MODE_V1"
    if marker in source:
        return source
    source = replace_once(
        source,
        "type Props = {\n  initialLocation: LocationDraft;\n  onClose: () => void;\n  onApply: (location: LocationDraft) => void;\n};",
        "type Props = {\n  initialLocation: LocationDraft;\n  onClose: () => void;\n  onApply: (location: LocationDraft) => void;\n  altitudeMode?: 'msl' | 'agl';\n};\n\n" + marker,
        "add optional altitude mode to LocationPlacement",
    )
    source = replace_once(
        source,
        "export function LocationPlacement({ initialLocation, onClose, onApply }: Props) {",
        "export function LocationPlacement({ initialLocation, onClose, onApply, altitudeMode = 'msl' }: Props) {",
        "read altitude mode in LocationPlacement",
    )
    source = replace_once(
        source,
        "    setAltitudeText(String(Math.round(city.altitude_m)));\n",
        "    if (altitudeMode === 'msl') setAltitudeText(String(Math.round(city.altitude_m)));\n",
        "preserve AGL height when selecting a city",
    )
    source = replace_once(
        source,
        "        setAltitudeText(String(Math.round(altitude ?? 0)));\n",
        "        if (altitudeMode === 'msl') setAltitudeText(String(Math.round(altitude ?? 0)));\n",
        "preserve AGL height when using current location",
    )
    source = replace_once(
        source,
        "<label className=\"location-format-row\"><span>Alt (m):</span>",
        "<label className=\"location-format-row\"><span>{altitudeMode === 'agl' ? 'Alt AGL (m):' : 'Alt MSL (m):'}</span>",
        "show correct altitude label",
    )
    source = replace_once(
        source,
        "            <small>Altitude above mean sea level, in metres.</small>",
        "            <small>{altitudeMode === 'agl' ? 'Drone height above the local ground, in metres.' : 'Altitude above mean sea level, in metres.'}</small>",
        "show correct altitude description",
    )
    return source

def css_additions() -> str:
    return r'''

/* SETTINGS V2 · Full credits catalogue inspired by the original desktop build. */
.simulator-credits-overlay {
  position: fixed;
  z-index: 95;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  background: rgba(2, 7, 17, .86);
  color: #eef3f8;
  font-family: 'DM Sans', sans-serif;
  backdrop-filter: blur(7px);
}
.simulator-credits-window {
  width: min(780px, calc(100vw - 28px));
  max-height: calc(100dvh - 36px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid rgba(104, 151, 190, .56);
  border-radius: 4px;
  background: rgba(12, 18, 30, .98);
  box-shadow: 0 24px 80px rgba(0,0,0,.62);
}
.simulator-credits-header {
  min-height: 64px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 17px;
  border-bottom: 1px solid rgba(155,190,218,.22);
  background: linear-gradient(110deg, #173b58, #1d2c43);
}
.simulator-credits-kicker {
  display: block;
  color: #8fc9e3;
  font: 800 8px ui-monospace, monospace;
  letter-spacing: .15em;
}
.simulator-credits-header h2 {
  margin: 4px 0 0;
  color: #fff;
  font: 850 17px 'DM Sans', sans-serif;
  letter-spacing: .045em;
}
.simulator-credits-close {
  width: 31px;
  min-width: 31px;
  height: 29px;
  border: 1px solid #925158;
  border-radius: 3px;
  background: #9c333d;
  color: #fff;
  font: 800 20px/1 Arial, sans-serif;
  cursor: pointer;
}
.simulator-credits-scroll {
  min-height: 0;
  flex: 1 1 auto;
  overflow-y: auto;
  padding: 8px 26px 18px;
  scrollbar-width: thin;
  scrollbar-color: #536b81 #111a24;
}
.simulator-credits-section { padding-top: 15px; }
.simulator-credits-section h3 {
  display: flex;
  align-items: center;
  gap: 9px;
  margin: 8px 0 8px;
  padding: 0 0 8px;
  border-bottom: 1px solid rgba(113,160,193,.25);
  color: #69c5e5;
  font: 850 11px ui-monospace, monospace;
  letter-spacing: .08em;
}
.simulator-credits-section h3 span {
  display: grid;
  place-items: center;
  width: 22px;
  height: 21px;
  border-radius: 2px;
  background: rgba(39,92,122,.5);
  color: #c8effc;
  font-size: 8px;
}
.simulator-credits-entry {
  padding: 8px 6px 9px 12px;
  border-bottom: 1px solid rgba(150,174,197,.10);
}
.simulator-credits-entry-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}
.simulator-credits-entry-heading strong {
  color: #f0f4f8;
  font-size: 11px;
  font-weight: 800;
}
.simulator-credits-entry-heading a {
  flex: 0 0 auto;
  color: #78c5e6;
  font: 800 8px ui-monospace, monospace;
  text-decoration: none;
}
.simulator-credits-entry-heading a:hover { color: #b8edff; text-decoration: underline; }
.simulator-credits-entry p {
  margin: 4px 0 0;
  color: #9eacba;
  font-size: 10px;
  line-height: 1.45;
}
.simulator-credits-legal {
  margin: 24px 0 4px;
  padding: 13px 10px 0;
  border-top: 1px solid rgba(150,174,197,.16);
  color: #7f8e9c;
  font-size: 9px;
  font-style: italic;
  line-height: 1.55;
  white-space: pre-line;
}
.simulator-credits-footer {
  min-height: 43px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 13px;
  border-top: 1px solid rgba(155,190,218,.18);
  background: #111b26;
}
.simulator-credits-footer span {
  color: #73889a;
  font: 7px ui-monospace, monospace;
  letter-spacing: .07em;
}
.simulator-credits-footer button {
  min-width: 78px;
  min-height: 29px;
  border: 1px solid #4a87a4;
  border-radius: 3px;
  background: #28536b;
  color: #fff;
  font: 800 8px ui-monospace, monospace;
  cursor: pointer;
}
.simulator-settings-start-location-display { margin: 5px 0 10px; }
.simulator-settings-start-location-display strong { text-align: right; }
@media (max-width: 600px) {
  .simulator-credits-overlay { align-items: flex-start; padding: 8px; }
  .simulator-credits-window { width: calc(100vw - 16px); max-height: calc(100dvh - 16px); }
  .simulator-credits-scroll { padding: 6px 13px 14px; }
  .simulator-credits-entry-heading { align-items: flex-start; flex-direction: column; gap: 4px; }
  .simulator-credits-footer { align-items: flex-start; flex-direction: column; }
  .simulator-credits-footer button { width: 100%; }
  .simulator-settings-start-location-display { align-items: flex-start; flex-direction: column; gap: 4px; }
  .simulator-settings-start-location-display strong { text-align: left; }
}
'''


def patch_css(source: str) -> str:
    css_marker = "/* SETTINGS V2 · Full credits catalogue inspired by the original desktop build. */"
    if css_marker in source:
        return source
    return source.rstrip() + css_additions() + "\n"


def backup_file(path: Path, stamp: str) -> Path:
    backup = path.with_name(path.name + f".before-settings-v2_2-{stamp}.bak")
    shutil.copy2(path, backup)
    return backup


def main() -> int:
    try:
        frontend = find_frontend_root()
        app_path = frontend / "src" / "App.tsx"
        css_path = frontend / "src" / "simulator-settings.css"
        location_component_path = frontend / "src" / "components" / "location-placement" / "LocationPlacement.tsx"
        if not css_path.is_file():
            raise FileNotFoundError("Nu gasesc src/simulator-settings.css. Ruleaza mai intai fix_settings_performance.py.")
        if not location_component_path.is_file():
            raise FileNotFoundError("Nu gasesc src/components/location-placement/LocationPlacement.tsx.")

        original_app = app_path.read_text(encoding="utf-8")
        original_css = css_path.read_text(encoding="utf-8")
        original_location_component = location_component_path.read_text(encoding="utf-8")
        if MARKER in original_app:
            print("Patch-ul V2.2 este deja aplicat. Nu am modificat nimic.")
            return 0

        updated_app = patch_app(original_app)
        updated_css = patch_css(original_css)
        updated_location_component = patch_location_component(original_location_component)
        if (updated_app == original_app and updated_css == original_css
                and updated_location_component == original_location_component):
            print("Nu au fost necesare modificari.")
            return 0

        stamp = _datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        app_backup = backup_file(app_path, stamp)
        css_backup = backup_file(css_path, stamp)
        location_backup = backup_file(location_component_path, stamp)
        app_path.write_text(updated_app, encoding="utf-8", newline="\n")
        css_path.write_text(updated_css, encoding="utf-8", newline="\n")
        location_component_path.write_text(updated_location_component, encoding="utf-8", newline="\n")

        print("OK: Patch-ul V2.2 a fost aplicat local.")
        print(f"App.tsx backup: {app_backup.name}")
        print(f"simulator-settings.css backup: {css_backup.name}")
        print(f"LocationPlacement.tsx backup: {location_backup.name}")
        print("Schimbari:")
        print("  - NASA VIIRS / cloud imagery eliminat din setari, toolbar si incarcare.")
        print("  - Start Location foloseste LocationPlacement: cautare oras, coordonate exacte, harta 2D, pan si zoom.")
        print("  - Altitudinea din setarile de spawn este exprimata AGL; LocationPlacement pastreaza MSL pentru teleportarea normala.")
        print("  - Creditele originale au fost portate intr-o fereastra scrollabila cu linkuri.")
        print("  - Coordonatele si altitudinea de start se salveaza la APPLY SETTINGS pentru urmatoarea pornire.")
        print("Urmatorul pas: npm run build")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}")
        print("Nu am scris fisierele deoarece verificarile patch-ului nu au trecut.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
