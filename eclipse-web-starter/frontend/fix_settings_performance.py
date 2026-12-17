#!/usr/bin/env python3
"""Add a persistent, functional Settings & Performance panel to the Cesium frontend.

Run from eclipse-web-starter/frontend:
    python3 fix_settings_performance.py

The script edits only src/App.tsx and creates src/simulator-settings.css.
It does not connect to GitHub or change remote files. A timestamped backup is
created before any file is modified.
"""

from __future__ import annotations

import datetime as _datetime
import shutil
import sys
from pathlib import Path

MARKER = "// ECLIPSE_SIMULATOR_SETTINGS_V1"


def find_frontend_root() -> Path:
    """Find the frontend directory from the current directory or an argument."""
    candidates: list[Path] = []
    if len(sys.argv) > 1:
        supplied = Path(sys.argv[1]).expanduser().resolve()
        candidates.extend(
            [
                supplied,
                supplied / "frontend",
                supplied / "eclipse-web-starter" / "frontend",
            ]
        )
    here = Path.cwd().resolve()
    script_dir = Path(__file__).resolve().parent
    candidates.extend(
        [
            here,
            here / "frontend",
            here / "eclipse-web-starter" / "frontend",
            script_dir,
            script_dir / "frontend",
            script_dir / "eclipse-web-starter" / "frontend",
        ]
    )
    for candidate in candidates:
        if (candidate / "src" / "App.tsx").is_file():
            return candidate
    searched = "\n".join(f"  - {p}" for p in candidates)
    raise FileNotFoundError(
        "Nu gasesc frontend/src/App.tsx. Ruleaza scriptul din "
        "eclipse-web-starter/frontend sau da-i calea frontend-ului.\n"
        f"Cai verificate:\n{searched}"
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Nu pot aplica patch-ul '{label}': ancora trebuia sa apara o singura "
            f"data, dar apare de {count} ori. Nu am scris niciun fisier."
        )
    return source.replace(old, new, 1)


def build_settings_helpers() -> str:
    return r'''// ECLIPSE_SIMULATOR_SETTINGS_V1
// Preferences are stored in this browser only. Cesium Ion tokens are kept in
// localStorage so the next page load can initialise Cesium with the same token.
type SettingsQualityPreset = 'performance' | 'balanced' | 'quality' | 'ultra';
type SettingsTerrainQuality = 'performance' | 'balanced' | 'quality' | 'ultra';
type SettingsCloudQuality = 'off' | 'low' | 'balanced' | 'high';
type SimulatorSettings = {
  displayMode: 'windowed' | 'fullscreen';
  qualityPreset: SettingsQualityPreset;
  terrainQuality: SettingsTerrainQuality;
  cacheTiles: 256 | 512 | 768 | 1024;
  cloudQuality: SettingsCloudQuality;
  cloudOpacity: number;
  cloudsVisible: boolean;
  fpsLimit: 30 | 40 | 60 | 0;
  resolutionScale: number;
  brightness: number;
  enableLighting: boolean;
  groundAtmosphere: boolean;
  waterEffect: boolean;
  showDrone: boolean;
  hideUi: boolean;
  mouseSensitivity: number;
  defaultFov: number;
  cesiumIonToken: string;
  startLatitude: number;
  startLongitude: number;
  startAltitudeOffset: number;
};

const SIMULATOR_SETTINGS_STORAGE_KEY = 'eclipse-simulator-browser-settings-v1';
const DEFAULT_SIMULATOR_SETTINGS: SimulatorSettings = {
  displayMode: 'windowed',
  qualityPreset: 'quality',
  terrainQuality: 'quality',
  cacheTiles: 768,
  cloudQuality: 'high',
  cloudOpacity: 0.72,
  cloudsVisible: false,
  fpsLimit: 60,
  resolutionScale: 90,
  brightness: 1,
  enableLighting: true,
  groundAtmosphere: true,
  waterEffect: true,
  showDrone: true,
  hideUi: false,
  mouseSensitivity: 1,
  defaultFov: 90,
  cesiumIonToken: '',
  startLatitude: INITIAL_LATITUDE,
  startLongitude: INITIAL_LONGITUDE,
  startAltitudeOffset: DRONE_START_REFERENCE_OFFSET_M,
};

const QUALITY_PRESET_VALUES: Record<SettingsQualityPreset, Pick<SimulatorSettings,
  'terrainQuality' | 'cacheTiles' | 'resolutionScale' | 'fpsLimit'>> = {
  performance: { terrainQuality: 'performance', cacheTiles: 256, resolutionScale: 55, fpsLimit: 30 },
  balanced: { terrainQuality: 'balanced', cacheTiles: 512, resolutionScale: 72, fpsLimit: 40 },
  quality: { terrainQuality: 'quality', cacheTiles: 768, resolutionScale: 90, fpsLimit: 60 },
  ultra: { terrainQuality: 'ultra', cacheTiles: 1024, resolutionScale: 100, fpsLimit: 60 },
};

function normalizeSimulatorSettings(input: Partial<SimulatorSettings> | null | undefined): SimulatorSettings {
  const value = { ...DEFAULT_SIMULATOR_SETTINGS, ...(input ?? {}) } as SimulatorSettings;
  const clampNumber = (raw: unknown, fallback: number, min: number, max: number) => {
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? Math.min(max, Math.max(min, parsed)) : fallback;
  };
  const allowed = <T extends string,>(raw: unknown, options: readonly T[], fallback: T): T =>
    options.includes(raw as T) ? raw as T : fallback;
  const cache = Number(value.cacheTiles);
  const fps = Number(value.fpsLimit);
  return {
    displayMode: allowed(value.displayMode, ['windowed', 'fullscreen'] as const, DEFAULT_SIMULATOR_SETTINGS.displayMode),
    qualityPreset: allowed(value.qualityPreset, ['performance', 'balanced', 'quality', 'ultra'] as const, DEFAULT_SIMULATOR_SETTINGS.qualityPreset),
    terrainQuality: allowed(value.terrainQuality, ['performance', 'balanced', 'quality', 'ultra'] as const, DEFAULT_SIMULATOR_SETTINGS.terrainQuality),
    cacheTiles: ([256, 512, 768, 1024].includes(cache) ? cache : DEFAULT_SIMULATOR_SETTINGS.cacheTiles) as SimulatorSettings['cacheTiles'],
    cloudQuality: allowed(value.cloudQuality, ['off', 'low', 'balanced', 'high'] as const, DEFAULT_SIMULATOR_SETTINGS.cloudQuality),
    cloudOpacity: clampNumber(value.cloudOpacity, DEFAULT_SIMULATOR_SETTINGS.cloudOpacity, 0.1, 1),
    cloudsVisible: Boolean(value.cloudsVisible),
    fpsLimit: ([0, 30, 40, 60].includes(fps) ? fps : DEFAULT_SIMULATOR_SETTINGS.fpsLimit) as SimulatorSettings['fpsLimit'],
    resolutionScale: clampNumber(value.resolutionScale, DEFAULT_SIMULATOR_SETTINGS.resolutionScale, 50, 100),
    brightness: clampNumber(value.brightness, DEFAULT_SIMULATOR_SETTINGS.brightness, 0.7, 1.5),
    enableLighting: Boolean(value.enableLighting),
    groundAtmosphere: Boolean(value.groundAtmosphere),
    waterEffect: Boolean(value.waterEffect),
    showDrone: Boolean(value.showDrone),
    hideUi: Boolean(value.hideUi),
    mouseSensitivity: clampNumber(value.mouseSensitivity, DEFAULT_SIMULATOR_SETTINGS.mouseSensitivity, 0.25, 2.5),
    defaultFov: clampNumber(value.defaultFov, DEFAULT_SIMULATOR_SETTINGS.defaultFov, 35, 115),
    cesiumIonToken: typeof value.cesiumIonToken === 'string' ? value.cesiumIonToken.trim() : '',
    startLatitude: clampNumber(value.startLatitude, DEFAULT_SIMULATOR_SETTINGS.startLatitude, -89.9, 89.9),
    startLongitude: clampNumber(value.startLongitude, DEFAULT_SIMULATOR_SETTINGS.startLongitude, -180, 180),
    startAltitudeOffset: clampNumber(value.startAltitudeOffset, DEFAULT_SIMULATOR_SETTINGS.startAltitudeOffset, 0.6, 12000),
  };
}

function loadSimulatorSettings(): SimulatorSettings {
  if (typeof window === 'undefined') return DEFAULT_SIMULATOR_SETTINGS;
  try {
    const raw = window.localStorage.getItem(SIMULATOR_SETTINGS_STORAGE_KEY);
    return raw ? normalizeSimulatorSettings(JSON.parse(raw) as Partial<SimulatorSettings>) : DEFAULT_SIMULATOR_SETTINGS;
  } catch (error) {
    console.warn('[Settings] Could not read saved browser settings; using defaults.', error);
    return DEFAULT_SIMULATOR_SETTINGS;
  }
}
'''


def build_settings_jsx() -> str:
    return r'''      {settingsOpen && (
        <section className="simulator-settings-overlay" role="dialog" aria-modal="true" aria-label="Settings and performance">
          <div className="simulator-settings-window">
            <header className="simulator-settings-header">
              <div>
                <span className="simulator-settings-kicker">LOCAL BROWSER PREFERENCES</span>
                <h2>SETTINGS &amp; PERFORMANCE</h2>
              </div>
              <button type="button" className="simulator-settings-close" onClick={() => setSettingsOpen(false)} aria-label="Close settings">×</button>
            </header>

            <div className="simulator-settings-scroll">
              <section className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>01</span><h3>DISPLAY &amp; PERFORMANCE</h3></div>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-display-mode">Display mode</label>
                  <select id="settings-display-mode" value={settingsDraft.displayMode} onChange={(event) => setSettingsDraft((current) => ({ ...current, displayMode: event.target.value as SimulatorSettings['displayMode'] }))}>
                    <option value="windowed">Windowed</option><option value="fullscreen">Browser fullscreen</option>
                  </select>
                </div>
                <p className="simulator-settings-hint">Fullscreen is requested when you press Apply. Browsers require a user click; it cannot be forced silently after a restart.</p>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-quality">Graphics performance preset</label>
                  <select id="settings-quality" value={settingsDraft.qualityPreset} onChange={(event) => {
                    const preset = event.target.value as SettingsQualityPreset;
                    setSettingsDraft((current) => ({ ...current, qualityPreset: preset, ...QUALITY_PRESET_VALUES[preset] }));
                  }}>
                    <option value="performance">Low · Performance</option>
                    <option value="balanced">Balanced</option>
                    <option value="quality">High · Quality</option>
                    <option value="ultra">Ultra · Maximum detail</option>
                  </select>
                </div>
                <p className="simulator-settings-hint">The preset changes terrain detail, terrain cache, render resolution and FPS. Each value can still be adjusted separately below.</p>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-fps">Frame-rate limit</label>
                  <select id="settings-fps" value={String(settingsDraft.fpsLimit)} onChange={(event) => setSettingsDraft((current) => ({ ...current, fpsLimit: Number(event.target.value) as SimulatorSettings['fpsLimit'] }))}>
                    <option value="30">30 FPS</option><option value="40">40 FPS</option><option value="60">60 FPS</option><option value="0">Unlimited · browser limit</option>
                  </select>
                </div>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-resolution">3D resolution scale <strong>{Math.round(settingsDraft.resolutionScale)}%</strong></label>
                  <input id="settings-resolution" type="range" min="50" max="100" step="1" value={settingsDraft.resolutionScale} onChange={(event) => setSettingsDraft((current) => ({ ...current, resolutionScale: Number(event.target.value) }))}/>
                  <p className="simulator-settings-hint">Lower values reduce the Cesium canvas render resolution and GPU load.</p>
                </div>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-brightness">Scene brightness <strong>{settingsDraft.brightness.toFixed(2)}×</strong></label>
                  <input id="settings-brightness" type="range" min="0.7" max="1.5" step="0.01" value={settingsDraft.brightness} onChange={(event) => setSettingsDraft((current) => ({ ...current, brightness: Number(event.target.value) }))}/>
                </div>
                <div className="simulator-settings-static-row"><span>Vertical sync (VSync)</span><strong>Managed by the browser / GPU driver</strong></div>
                <p className="simulator-settings-hint">A web page cannot reliably switch the operating system's VSync setting. The browser compositor controls it.</p>
              </section>

              <section className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>02</span><h3>CESIUM WORLD &amp; ENVIRONMENT</h3></div>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-terrain-quality">3D terrain detail</label>
                  <select id="settings-terrain-quality" value={settingsDraft.terrainQuality} onChange={(event) => setSettingsDraft((current) => ({ ...current, terrainQuality: event.target.value as SettingsTerrainQuality }))}>
                    <option value="performance">Low · faster streaming</option><option value="balanced">Medium</option><option value="quality">High</option><option value="ultra">Epic · maximum detail</option>
                  </select>
                </div>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-cache">Terrain tile cache</label>
                  <select id="settings-cache" value={String(settingsDraft.cacheTiles)} onChange={(event) => setSettingsDraft((current) => ({ ...current, cacheTiles: Number(event.target.value) as SimulatorSettings['cacheTiles'] }))}>
                    <option value="256">256 tiles · lower memory</option><option value="512">512 tiles · standard</option><option value="768">768 tiles · gaming PC</option><option value="1024">1024 tiles · high memory</option>
                  </select>
                </div>
                <p className="simulator-settings-hint">Cesium's terrain cache is configured in tiles, not MB. Larger values retain more recently used terrain tiles in memory.</p>
                <div className="simulator-settings-row">
                  <label htmlFor="settings-cloud-quality">NASA cloud imagery detail</label>
                  <select id="settings-cloud-quality" value={settingsDraft.cloudQuality} onChange={(event) => setSettingsDraft((current) => ({ ...current, cloudQuality: event.target.value as SettingsCloudQuality, cloudsVisible: event.target.value === 'off' ? false : current.cloudsVisible }))}>
                    <option value="off">Off</option><option value="low">Low · faster tiles</option><option value="balanced">Balanced</option><option value="high">High · detailed tiles</option>
                  </select>
                </div>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-cloud-opacity">Cloud layer opacity <strong>{Math.round(settingsDraft.cloudOpacity * 100)}%</strong></label>
                  <input id="settings-cloud-opacity" type="range" min="0.1" max="1" step="0.01" value={settingsDraft.cloudOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, cloudOpacity: Number(event.target.value) }))}/>
                </div>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.cloudsVisible && settingsDraft.cloudQuality !== 'off'} disabled={settingsDraft.cloudQuality === 'off'} onChange={(event) => setSettingsDraft((current) => ({ ...current, cloudsVisible: event.target.checked }))}/><span>Show NASA VIIRS cloud imagery on startup</span></label>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.enableLighting} onChange={(event) => setSettingsDraft((current) => ({ ...current, enableLighting: event.target.checked }))}/><span>Planetary lighting</span></label>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.groundAtmosphere} onChange={(event) => setSettingsDraft((current) => ({ ...current, groundAtmosphere: event.target.checked }))}/><span>Ground atmosphere</span></label>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.waterEffect} onChange={(event) => setSettingsDraft((current) => ({ ...current, waterEffect: event.target.checked }))}/><span>Ocean water effect (when terrain provides a water mask)</span></label>

                <div className="simulator-settings-token">
                  <label htmlFor="settings-cesium-token">Cesium ion access token</label>
                  <div className="simulator-settings-token-input">
                    <input id="settings-cesium-token" type={settingsShowToken ? 'text' : 'password'} autoComplete="off" spellCheck={false} placeholder="Leave empty to use VITE_CESIUM_ION_TOKEN" value={settingsDraft.cesiumIonToken} onChange={(event) => setSettingsDraft((current) => ({ ...current, cesiumIonToken: event.target.value }))}/>
                    <button type="button" onClick={() => setSettingsShowToken((visible) => !visible)}>{settingsShowToken ? 'HIDE' : 'SHOW'}</button>
                  </div>
                  <a href="https://ion.cesium.com/" target="_blank" rel="noreferrer">Get or manage a token on Cesium ion</a>
                  <p className="simulator-settings-hint">The token is stored in this browser's localStorage. Changing it reloads the app so imagery and terrain can initialise with the new token.</p>
                </div>
              </section>

              <section className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>03</span><h3>FLIGHT, CAMERA &amp; INTERFACE</h3></div>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.showDrone} onChange={(event) => setSettingsDraft((current) => ({ ...current, showDrone: event.target.checked }))}/><span>Show drone model and marker</span></label>
                <label className="simulator-settings-check"><input type="checkbox" checked={settingsDraft.hideUi} onChange={(event) => setSettingsDraft((current) => ({ ...current, hideUi: event.target.checked }))}/><span>Hide simulator interface (a SHOW UI button remains)</span></label>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-sensitivity">Mouse-look sensitivity <strong>{settingsDraft.mouseSensitivity.toFixed(2)}×</strong></label>
                  <input id="settings-sensitivity" type="range" min="0.25" max="2.5" step="0.05" value={settingsDraft.mouseSensitivity} onChange={(event) => setSettingsDraft((current) => ({ ...current, mouseSensitivity: Number(event.target.value) }))}/>
                </div>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-fov">Default camera FOV <strong>{settingsDraft.defaultFov.toFixed(1)}°</strong></label>
                  <input id="settings-fov" type="range" min="35" max="115" step="1" value={settingsDraft.defaultFov} onChange={(event) => setSettingsDraft((current) => ({ ...current, defaultFov: Number(event.target.value) }))}/>
                </div>
              </section>

              <section className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>04</span><h3>FLIGHT START LOCATION</h3></div>
                <div className="simulator-settings-coordinate-grid">
                  <label>Latitude
                    <input type="number" min="-89.9" max="89.9" step="0.00001" value={settingsDraft.startLatitude} onChange={(event) => setSettingsDraft((current) => ({ ...current, startLatitude: Number(event.target.value) }))}/>
                  </label>
                  <label>Longitude
                    <input type="number" min="-180" max="180" step="0.00001" value={settingsDraft.startLongitude} onChange={(event) => setSettingsDraft((current) => ({ ...current, startLongitude: Number(event.target.value) }))}/>
                  </label>
                </div>
                <div className="simulator-settings-slider-row">
                  <label htmlFor="settings-start-altitude">Drone height above ground <strong>{Math.round(settingsDraft.startAltitudeOffset)} m</strong></label>
                  <input id="settings-start-altitude" type="range" min="1" max="12000" step="1" value={settingsDraft.startAltitudeOffset} onChange={(event) => setSettingsDraft((current) => ({ ...current, startAltitudeOffset: Number(event.target.value) }))}/>
                </div>
                <div className="simulator-settings-button-row">
                  <button type="button" className="settings-secondary-button" onClick={() => {
                    const current = droneStateRef.current;
                    if (!current) { setSettingsMessage('Drone telemetry is not ready yet.'); return; }
                    setSettingsDraft((draft) => ({ ...draft, startLatitude: current.latitude, startLongitude: current.longitude, startAltitudeOffset: Math.max(0.6, current.altitude - droneReferenceElevationRef.current) }));
                    setSettingsMessage('Current drone position copied. Press APPLY SETTINGS to save it as the next launch point.');
                  }}>USE CURRENT DRONE POSITION</button>
                  <button type="button" className="settings-map-button" onClick={() => {
                    settingsPickStartModeRef.current = true;
                    lastSettingsMapPickRef.current = null;
                    setSettingsPickMode(true);
                    setSettingsOpen(false);
                    setMainMenuOpen(false);
                    selectCameraPerspective('overhead');
                    setMapNotice('START LOCATION PICKER · Click the Earth once. This will not teleport the drone.');
                  }}>PICK ON 3D GLOBE</button>
                </div>
                <p className="simulator-settings-hint">The selected coordinates and altitude are saved for the next application start; they do not move the drone immediately.</p>
              </section>

              <section className="simulator-settings-section simulator-settings-unavailable">
                <div className="simulator-settings-section-title"><span>05</span><h3>UMBRA / PENUMBRA &amp; GROUND PROJECTION</h3></div>
                <p>The current browser frontend does not yet create the Unreal umbra/penumbra cone meshes or the 2D ground-projection geometry. Therefore this panel does not expose colour or visibility sliders that would only change saved values without changing the 3D scene. Those controls can be enabled after the shadow renderer itself is ported to Cesium.</p>
              </section>

              <section className="simulator-settings-section">
                <div className="simulator-settings-section-title"><span>06</span><h3>CREDITS &amp; LICENSES</h3></div>
                <button type="button" className="settings-secondary-button settings-credits-toggle" onClick={() => setSettingsCreditsOpen((open) => !open)}>{settingsCreditsOpen ? 'HIDE CREDITS' : 'VIEW CREDITS & LICENSES'}</button>
                {settingsCreditsOpen && (
                  <div className="simulator-settings-credits">
                    <p><strong>CesiumJS / Cesium ion</strong> — 3D globe rendering, World Imagery and World Terrain. <a href="https://cesium.com/" target="_blank" rel="noreferrer">Cesium</a></p>
                    <p><strong>NASA GIBS / VIIRS</strong> — optional observed cloud and satellite imagery layer. <a href="https://www.earthdata.nasa.gov/data/tools/gibs" target="_blank" rel="noreferrer">NASA GIBS</a></p>
                    <p><strong>OpenStreetMap</strong> — fallback map tiles. <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap attribution</a></p>
                    <p><strong>Skyfield / JPL DE440</strong> — astronomical ephemeris calculations supplied by the simulator backend. <a href="https://rhodesmill.org/skyfield/" target="_blank" rel="noreferrer">Skyfield</a> · <a href="https://ssd.jpl.nasa.gov/planets/eph_export.html" target="_blank" rel="noreferrer">JPL ephemerides</a></p>
                    <p className="simulator-settings-hint">Third-party data and libraries retain their own terms and attribution requirements. Check the dependency licence files and the provider terms when redistributing the project.</p>
                  </div>
                )}
              </section>
            </div>

            <footer className="simulator-settings-footer">
              <div className="simulator-settings-feedback" role="status">{settingsMessage || 'Settings are saved locally in this browser when you apply them.'}</div>
              <div className="simulator-settings-actions">
                <button type="button" className="settings-reset-button" onClick={() => {
                  setSettingsDraft(DEFAULT_SIMULATOR_SETTINGS);
                  setSettingsMessage('Defaults restored in the editor. Press APPLY SETTINGS to save them.');
                }}>RESET TO DEFAULT</button>
                <button type="button" className="settings-apply-button" onClick={() => void applySimulatorSettings(settingsDraft)}>APPLY SETTINGS</button>
              </div>
            </footer>
          </div>
        </section>
      )}

      {settingsPickMode && (
        <div className="settings-map-pick-banner" role="status">
          <span>CLICK THE EARTH TO SET THE NEXT LAUNCH LOCATION · THE DRONE WILL NOT MOVE</span>
          <button type="button" onClick={() => {
            settingsPickStartModeRef.current = false;
            lastSettingsMapPickRef.current = null;
            setSettingsPickMode(false);
            setSettingsOpen(true);
            setMapNotice('Map selection cancelled.');
          }}>CANCEL</button>
        </div>
      )}

'''


def build_settings_css() -> str:
    return r'''/* ECLIPSE_SIMULATOR_SETTINGS_V1 */
.simulator-settings-overlay {
  position: fixed;
  inset: 0;
  z-index: 120;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  background: rgba(3, 7, 16, .46);
  backdrop-filter: blur(5px);
}
.simulator-settings-window {
  display: flex;
  flex-direction: column;
  width: min(660px, calc(100vw - 28px));
  max-height: min(88vh, 960px);
  overflow: hidden;
  border: 1px solid rgba(152, 187, 219, .28);
  border-radius: 7px;
  background: rgba(29, 31, 49, .985);
  color: #edf2fb;
  box-shadow: 0 22px 70px rgba(0, 0, 0, .56);
  font-family: "DM Sans", sans-serif;
}
.simulator-settings-header {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 14px 18px 13px;
  background: #555664;
  border-bottom: 1px solid rgba(255,255,255,.12);
}
.simulator-settings-kicker {
  display: block;
  margin-bottom: 3px;
  color: #b7d4ee;
  font-size: 9px;
  font-weight: 800;
  letter-spacing: .16em;
}
.simulator-settings-header h2 {
  margin: 0;
  color: #fff;
  font-size: 15px;
  font-weight: 900;
  letter-spacing: .035em;
}
.simulator-settings-close {
  width: 32px;
  height: 32px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #ff6268;
  font-size: 25px;
  line-height: 1;
  cursor: pointer;
}
.simulator-settings-close:hover { background: rgba(0,0,0,.2); }
.simulator-settings-scroll {
  min-height: 0;
  overflow: auto;
  padding: 8px 18px 12px;
  scrollbar-width: thin;
  scrollbar-color: #9aa3b5 #262839;
}
.simulator-settings-section {
  padding: 15px 3px 17px;
  border-bottom: 1px solid rgba(177, 191, 215, .16);
}
.simulator-settings-section:last-child { border-bottom: 0; }
.simulator-settings-section-title {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-bottom: 13px;
}
.simulator-settings-section-title > span {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 23px;
  height: 23px;
  border: 1px solid rgba(107, 195, 234, .35);
  border-radius: 4px;
  color: #72d0eb;
  font-size: 10px;
  font-weight: 900;
}
.simulator-settings-section-title h3 {
  margin: 0;
  color: #c9d5e8;
  font-size: 11px;
  font-weight: 900;
  letter-spacing: .08em;
}
.simulator-settings-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(190px, 48%);
  align-items: center;
  gap: 14px;
  min-height: 43px;
  border-bottom: 1px solid rgba(177, 191, 215, .10);
}
.simulator-settings-row > label,
.simulator-settings-slider-row > label,
.simulator-settings-token > label,
.simulator-settings-coordinate-grid label {
  color: #f0f3f9;
  font-size: 11px;
  font-weight: 700;
}
.simulator-settings-row select,
.simulator-settings-coordinate-grid input,
.simulator-settings-token input {
  width: 100%;
  min-width: 0;
  height: 32px;
  padding: 0 9px;
  border: 1px solid rgba(177, 191, 215, .25);
  border-radius: 4px;
  outline: none;
  background: #4a4b59;
  color: #fff;
  font: 600 11px "DM Sans", sans-serif;
}
.simulator-settings-row select:focus,
.simulator-settings-coordinate-grid input:focus,
.simulator-settings-token input:focus { border-color: #6bc7ed; }
.simulator-settings-hint {
  margin: 7px 0 9px;
  color: #aeb8c9;
  font-size: 10px;
  line-height: 1.5;
}
.simulator-settings-static-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  min-height: 39px;
  color: #eef2fa;
  font-size: 11px;
  font-weight: 700;
}
.simulator-settings-static-row strong {
  color: #9ab4c8;
  font-size: 10px;
  font-weight: 600;
  text-align: right;
}
.simulator-settings-slider-row {
  padding: 12px 0 7px;
  border-bottom: 1px solid rgba(177, 191, 215, .10);
}
.simulator-settings-slider-row > label {
  display: flex;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 8px;
}
.simulator-settings-slider-row strong { color: #9ee3a8; font-variant-numeric: tabular-nums; }
.simulator-settings-slider-row input[type="range"] {
  display: block;
  width: 100%;
  accent-color: #6dc7eb;
  cursor: pointer;
}
.simulator-settings-slider-row .simulator-settings-hint { margin-bottom: 0; }
.simulator-settings-check {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 37px;
  padding: 4px 0;
  border-bottom: 1px solid rgba(177, 191, 215, .09);
  color: #ecf1f8;
  font-size: 11px;
  font-weight: 650;
  cursor: pointer;
}
.simulator-settings-check input {
  width: 15px;
  height: 15px;
  margin: 0;
  accent-color: #58bd73;
}
.simulator-settings-check input:disabled { cursor: not-allowed; }
.simulator-settings-token { padding-top: 15px; }
.simulator-settings-token > label { display: block; margin-bottom: 7px; }
.simulator-settings-token-input { display: flex; gap: 7px; }
.simulator-settings-token-input button {
  flex: 0 0 62px;
  border: 1px solid rgba(177, 191, 215, .25);
  border-radius: 4px;
  background: #555968;
  color: #fff;
  font-size: 10px;
  font-weight: 800;
  cursor: pointer;
}
.simulator-settings-token > a,
.simulator-settings-credits a {
  color: #7bc8f1;
  font-size: 10px;
  text-decoration: none;
}
.simulator-settings-token > a:hover,
.simulator-settings-credits a:hover { text-decoration: underline; }
.simulator-settings-coordinate-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin: 6px 0 7px;
}
.simulator-settings-coordinate-grid label { display: flex; flex-direction: column; gap: 6px; }
.simulator-settings-button-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 9px;
  margin-top: 12px;
}
.settings-secondary-button,
.settings-map-button,
.settings-reset-button,
.settings-apply-button {
  min-height: 36px;
  padding: 8px 11px;
  border: 1px solid rgba(201, 218, 237, .25);
  border-radius: 4px;
  color: #fff;
  font: 800 10px "DM Sans", sans-serif;
  letter-spacing: .02em;
  cursor: pointer;
}
.settings-secondary-button { background: #4d596f; }
.settings-map-button { background: #2f6790; }
.settings-secondary-button:hover,
.settings-map-button:hover,
.settings-reset-button:hover,
.settings-apply-button:hover { filter: brightness(1.13); }
.simulator-settings-unavailable {
  padding: 14px;
  border: 1px solid rgba(221, 175, 91, .3);
  border-radius: 5px;
  background: rgba(135, 98, 38, .12);
}
.simulator-settings-unavailable .simulator-settings-section-title { margin-bottom: 8px; }
.simulator-settings-unavailable .simulator-settings-section-title > span { border-color: rgba(221, 175, 91, .45); color: #e6bc73; }
.simulator-settings-unavailable p {
  margin: 0;
  color: #d3c7ac;
  font-size: 10px;
  line-height: 1.6;
}
.settings-credits-toggle { margin-top: 2px; }
.simulator-settings-credits {
  margin-top: 10px;
  padding: 12px;
  border-radius: 5px;
  background: rgba(6, 13, 25, .48);
}
.simulator-settings-credits p {
  margin: 0 0 10px;
  color: #d4ddeb;
  font-size: 10px;
  line-height: 1.55;
}
.simulator-settings-credits p:last-child { margin-bottom: 0; }
.simulator-settings-credits strong { color: #fff; }
.simulator-settings-credits .simulator-settings-hint { color: #9ba9bd; }
.simulator-settings-footer {
  flex: 0 0 auto;
  padding: 10px 18px 13px;
  border-top: 1px solid rgba(177, 191, 215, .16);
  background: rgba(19, 21, 35, .98);
}
.simulator-settings-feedback {
  min-height: 16px;
  margin-bottom: 8px;
  color: #aebbd0;
  font-size: 10px;
  line-height: 1.4;
}
.simulator-settings-actions { display: flex; justify-content: space-between; gap: 12px; }
.settings-reset-button { min-width: 170px; background: #823e43; }
.settings-apply-button { min-width: 190px; background: #34864a; }
.settings-map-pick-banner {
  position: fixed;
  z-index: 115;
  top: 16px;
  left: 50%;
  display: flex;
  align-items: center;
  gap: 14px;
  max-width: calc(100vw - 28px);
  padding: 10px 13px;
  transform: translateX(-50%);
  border: 1px solid rgba(115, 206, 239, .5);
  border-radius: 5px;
  background: rgba(22, 32, 50, .95);
  color: #eef7ff;
  box-shadow: 0 8px 24px rgba(0,0,0,.35);
  font: 800 10px "DM Sans", sans-serif;
}
.settings-map-pick-banner button {
  flex: 0 0 auto;
  border: 0;
  border-radius: 3px;
  padding: 7px 10px;
  background: #823e43;
  color: #fff;
  font: 800 9px "DM Sans", sans-serif;
  cursor: pointer;
}
.ui-restore-button {
  position: absolute;
  z-index: 150;
  top: 14px;
  left: 14px;
  min-height: 36px;
  padding: 0 15px;
  border: 1px solid rgba(230, 242, 255, .5);
  border-radius: 4px;
  background: rgba(53, 65, 103, .96);
  color: #fff;
  font: 900 12px "DM Sans", sans-serif;
  cursor: pointer;
}
.simulator-shell.simulator-ui-hidden > :not(.globe-stage):not(.ui-restore-button) {
  display: none !important;
}
@media (max-width: 620px) {
  .simulator-settings-overlay { align-items: flex-start; padding: 8px; }
  .simulator-settings-window { width: calc(100vw - 16px); max-height: calc(100dvh - 16px); }
  .simulator-settings-scroll { padding: 5px 12px 9px; }
  .simulator-settings-header { padding: 12px; }
  .simulator-settings-row { grid-template-columns: 1fr; gap: 5px; padding: 8px 0; }
  .simulator-settings-coordinate-grid { grid-template-columns: 1fr 1fr; }
  .simulator-settings-button-row { grid-template-columns: 1fr; }
  .simulator-settings-actions { flex-direction: column; }
  .settings-reset-button, .settings-apply-button { width: 100%; }
  .simulator-settings-static-row { align-items: flex-start; flex-direction: column; justify-content: center; gap: 3px; padding: 8px 0; }
  .simulator-settings-static-row strong { text-align: left; }
  .settings-map-pick-banner { top: 8px; left: 8px; right: 8px; transform: none; justify-content: space-between; font-size: 9px; }
}
'''


def main() -> int:
    try:
        frontend = find_frontend_root()
        app_path = frontend / "src" / "App.tsx"
        css_path = frontend / "src" / "simulator-settings.css"
        app_source = app_path.read_text(encoding="utf-8")
        if MARKER in app_source:
            print("Patch-ul Settings & Performance pare deja instalat (marker gasit in App.tsx).")
            print("Nu am modificat nimic. Daca vrei reinstalare, restaureaza backup-ul si ruleaza din nou.")
            return 0

        patched = app_source

        # 1. Persistent settings model / localStorage loader.
        patched = replace_once(
            patched,
            "const DRONE_START_REFERENCE_OFFSET_M = 3;\n",
            "const DRONE_START_REFERENCE_OFFSET_M = 3;\n\n" + build_settings_helpers() + "\n",
            "settings model and localStorage loader",
        )

        # 2. Import the dedicated settings stylesheet.
        patched = replace_once(
            patched,
            "import './simulator-menus.css';\n",
            "import './simulator-menus.css';\nimport './simulator-settings.css';\n",
            "settings stylesheet import",
        )

        # 3. Settings state and mutable refs.
        patched = replace_once(
            patched,
            "  const videoExportTimelapseLockRef = useRef(false);\n\n\n  const [date, setDate] = useState(INITIAL_DATE);\n",
            "  const videoExportTimelapseLockRef = useRef(false);\n\n"
            "  const [simulatorSettings, setSimulatorSettings] = useState<SimulatorSettings>(() => loadSimulatorSettings());\n"
            "  const simulatorSettingsRef = useRef<SimulatorSettings>(simulatorSettings);\n"
            "  const mouseSensitivityRef = useRef(simulatorSettings.mouseSensitivity);\n"
            "  const settingsPickStartModeRef = useRef(false);\n"
            "  const lastSettingsMapPickRef = useRef<{ at: number; x: number; y: number } | null>(null);\n"
            "  const [settingsOpen, setSettingsOpen] = useState(false);\n"
            "  const [settingsDraft, setSettingsDraft] = useState<SimulatorSettings>(simulatorSettings);\n"
            "  const [settingsShowToken, setSettingsShowToken] = useState(false);\n"
            "  const [settingsMessage, setSettingsMessage] = useState('');\n"
            "  const [settingsPickMode, setSettingsPickMode] = useState(false);\n"
            "  const [settingsCreditsOpen, setSettingsCreditsOpen] = useState(false);\n\n"
            "  const [date, setDate] = useState(INITIAL_DATE);\n",
            "settings state and refs",
        )

        # 4. Use persisted launch coordinates for the readouts and start state.
        patched = replace_once(patched, "  const [latitude, setLatitude] = useState(String(INITIAL_LATITUDE));\n", "  const [latitude, setLatitude] = useState(String(simulatorSettings.startLatitude));\n", "latitude initial state")
        patched = replace_once(patched, "  const [longitude, setLongitude] = useState(String(INITIAL_LONGITUDE));\n", "  const [longitude, setLongitude] = useState(String(simulatorSettings.startLongitude));\n", "longitude initial state")
        patched = replace_once(patched, "  const [cloudsVisible, setCloudsVisible] = useState(false);\n", "  const [cloudsVisible, setCloudsVisible] = useState(simulatorSettings.cloudsVisible && simulatorSettings.cloudQuality !== 'off');\n", "cloud visibility initial state")
        patched = replace_once(
            patched,
            "    latitude: INITIAL_LATITUDE,\n    longitude: INITIAL_LONGITUDE,\n",
            "    latitude: simulatorSettings.startLatitude,\n    longitude: simulatorSettings.startLongitude,\n",
            "initial telemetry coordinates",
        )

        # 5. Cloud imagery detail is a real tile-level setting in the existing NASA layer.
        patched = replace_once(
            patched,
            "const setCloudImageryDateRef = useRef<((dateValue: string) => void) | null>(null);",
            "const setCloudImageryDateRef = useRef<((dateValue: string, forceReload?: boolean) => void) | null>(null);",
            "cloud installer ref signature",
        )
        patched = replace_once(
            patched,
            "function createNasaCloudImageryProvider(dateValue: string): WebMapServiceImageryProvider {",
            "function createNasaCloudImageryProvider(dateValue: string, maximumLevel = 9): WebMapServiceImageryProvider {",
            "NASA cloud provider quality argument",
        )
        patched = replace_once(
            patched,
            "    maximumLevel: 9,\n    credit: new Credit('NASA GIBS · Suomi NPP / VIIRS true-colour daily imagery'),",
            "    maximumLevel,\n    credit: new Credit('NASA GIBS · Suomi NPP / VIIRS true-colour daily imagery'),",
            "NASA cloud provider maximum level",
        )

        # 6. Read saved settings once at viewer startup and initialise Cesium's live controls.
        patched = replace_once(
            patched,
            "    const activeViewer = () => !cancelled && viewer && !viewer.isDestroyed() ? viewer : null;\n",
            "    const activeViewer = () => !cancelled && viewer && !viewer.isDestroyed() ? viewer : null;\n"
            "    const startupSettings = simulatorSettingsRef.current;\n"
            "    const runtimeIonToken = (startupSettings.cesiumIonToken || CESIUM_ION_TOKEN).trim();\n"
            "    cloudsVisibleRef.current = startupSettings.cloudsVisible && startupSettings.cloudQuality !== 'off';\n"
            "    setCloudsVisible(cloudsVisibleRef.current);\n",
            "startup settings / runtime token",
        )
        patched = replace_once(patched, "      if (CESIUM_ION_TOKEN) Ion.defaultAccessToken = CESIUM_ION_TOKEN;\n", "      if (runtimeIonToken) Ion.defaultAccessToken = runtimeIonToken;\n", "runtime Cesium token")
        patched = replace_once(
            patched,
            "      viewerRef.current = viewer;\n",
            "      viewerRef.current = viewer;\n"
            "      viewer.targetFrameRate = startupSettings.fpsLimit === 0 ? undefined : startupSettings.fpsLimit;\n"
            "      viewer.resolutionScale = startupSettings.resolutionScale / 100;\n"
            "      viewer.resize();\n"
            "      viewer.scene.globe.maximumScreenSpaceError = ({ performance: 12, balanced: 6, quality: 3.5, ultra: 2 } as const)[startupSettings.terrainQuality];\n"
            "      viewer.scene.globe.tileCacheSize = startupSettings.cacheTiles;\n"
            "      viewer.scene.globe.enableLighting = startupSettings.enableLighting;\n"
            "      viewer.scene.globe.showGroundAtmosphere = startupSettings.groundAtmosphere;\n"
            "      viewer.scene.globe.showWaterEffect = startupSettings.waterEffect;\n"
            "      host.style.filter = `brightness(${startupSettings.brightness})`;\n",
            "apply persisted renderer settings at viewer startup",
        )
        # These original hard-coded values run later in Viewer setup, so bind them
        # to the same persisted settings instead of letting them override the UI.
        patched = replace_once(patched, "      viewer.scene.globe.enableLighting = true;\n", "      viewer.scene.globe.enableLighting = startupSettings.enableLighting;\n", "saved globe lighting option")
        patched = replace_once(patched, "      viewer.scene.globe.tileCacheSize = 768;\n", "      viewer.scene.globe.tileCacheSize = startupSettings.cacheTiles;\n", "saved terrain cache setting")
        patched = replace_once(patched, "      viewer.scene.globe.maximumScreenSpaceError = 3.5;\n", "      viewer.scene.globe.maximumScreenSpaceError = ({ performance: 12, balanced: 6, quality: 3.5, ultra: 2 } as const)[startupSettings.terrainQuality];\n", "saved terrain detail setting")

        patched = replace_once(
            patched,
            "        const initialCameraFov = CesiumMath.toDegrees(initialCameraFrustum.fov);\n"
            "        opticsFovRef.current = initialCameraFov;\n"
            "        opticsSavedFovRef.current = initialCameraFov;\n"
            "        setOpticsFov(initialCameraFov);\n",
            "        const initialCameraFov = startupSettings.defaultFov;\n"
            "        initialCameraFrustum.fov = CesiumMath.toRadians(initialCameraFov);\n"
            "        opticsFovRef.current = initialCameraFov;\n"
            "        opticsSavedFovRef.current = initialCameraFov;\n"
            "        setOpticsFov(initialCameraFov);\n",
            "persisted default FOV",
        )

        # 7. Start at the saved location. The live terrain sample refines ground height after loading.
        patched = replace_once(
            patched,
            "      droneReferenceElevationRef.current = 227;\n"
            "      droneAltitudeOffsetRef.current = DRONE_START_REFERENCE_OFFSET_M;\n"
            "      droneStateRef.current = initialState;\n",
            "      const isOriginalLaunchPoint = Math.abs(startupSettings.startLatitude - INITIAL_LATITUDE) < 1e-8 && Math.abs(startupSettings.startLongitude - INITIAL_LONGITUDE) < 1e-8;\n"
            "      droneReferenceElevationRef.current = isOriginalLaunchPoint ? 227 : 0;\n"
            "      droneAltitudeOffsetRef.current = startupSettings.startAltitudeOffset;\n"
            "      droneStateRef.current = initialState;\n",
            "saved drone start reference",
        )
        patched = replace_once(
            patched,
            "      const initialState: DroneState = {\n"
            "        longitude: INITIAL_LONGITUDE,\n"
            "        latitude: INITIAL_LATITUDE,\n"
            "        altitude: 227 + DRONE_START_REFERENCE_OFFSET_M,\n",
            "      const initialState: DroneState = {\n"
            "        longitude: startupSettings.startLongitude,\n"
            "        latitude: startupSettings.startLatitude,\n"
            "        altitude: (Math.abs(startupSettings.startLatitude - INITIAL_LATITUDE) < 1e-8 && Math.abs(startupSettings.startLongitude - INITIAL_LONGITUDE) < 1e-8 ? 227 : 0) + startupSettings.startAltitudeOffset,\n",
            "initial drone state from saved start location",
        )
        patched = replace_once(
            patched,
            "              droneReferenceElevationRef.current = groundHeight;\n"
            "              liveState.altitude = groundHeight + droneAltitudeOffsetRef.current;\n"
            "              cameraAnchorTransformRef.current = null;\n"
            "              cameraAnchorInverseRef.current = null;\n",
            "              droneReferenceElevationRef.current = groundHeight;\n"
            "              liveState.altitude = groundHeight + droneAltitudeOffsetRef.current;\n"
            "              setElevation(groundHeight.toFixed(1));\n"
            "              cameraAnchorTransformRef.current = null;\n"
            "              cameraAnchorInverseRef.current = null;\n",
            "saved launch terrain elevation in observer controls",
        )
        patched = replace_once(
            patched,
            "      droneEntityRef.current = droneEntity;\n",
            "      droneEntity.show = simulatorSettingsRef.current.showDrone;\n"
            "      droneEntityRef.current = droneEntity;\n",
            "initial drone entity visibility",
        )
        patched = replace_once(
            patched,
            "          droneBillboardShowProperty.setValue(false);\n",
            "          droneBillboardShowProperty.setValue(false);\n"
            "          droneModel.show = simulatorSettingsRef.current.showDrone && !videoExportHideDroneRef.current;\n",
            "initial drone mesh visibility",
        )

        # 8. Rebuild the NASA cloud layer at the selected detail level.
        patched = replace_once(
            patched,
            "      const installNasaCloudImagery = (dateValue: string) => {\n",
            "      const installNasaCloudImagery = (dateValue: string, forceReload = false) => {\n",
            "cloud install force reload argument",
        )
        patched = replace_once(
            patched,
            "        if (cloudImageryDateRef.current === normalizedDate && satelliteCloudLayer) return;\n",
            "        if (!forceReload && cloudImageryDateRef.current === normalizedDate && satelliteCloudLayer) return;\n",
            "cloud install force reload condition",
        )
        patched = replace_once(
            patched,
            "        const provider = createNasaCloudImageryProvider(normalizedDate);\n"
            "        const nextLayer = current.imageryLayers.addImageryProvider(provider);\n"
            "        nextLayer.show = cloudsVisibleRef.current;\n",
            "        const cloudLevel = ({ off: 5, low: 5, balanced: 7, high: 9 } as const)[simulatorSettingsRef.current.cloudQuality];\n"
            "        const provider = createNasaCloudImageryProvider(normalizedDate, cloudLevel);\n"
            "        const nextLayer = current.imageryLayers.addImageryProvider(provider);\n"
            "        nextLayer.alpha = simulatorSettingsRef.current.cloudOpacity;\n"
            "        nextLayer.show = cloudsVisibleRef.current && simulatorSettingsRef.current.cloudQuality !== 'off';\n",
            "cloud layer quality and opacity",
        )

        # 9. Use the local Cesium token for imagery and terrain providers.
        patched = replace_once(patched, "      if (CESIUM_ION_TOKEN) {\n", "      if (runtimeIonToken) {\n", "ion providers use runtime token")
        ion_token_argument = "{ accessToken: CESIUM_ION_TOKEN }"
        ion_token_count = patched.count(ion_token_argument)
        if ion_token_count != 2:
            raise RuntimeError(f"Nu gasesc exact cele doua folosiri Cesium Ion token (imagery + terrain); am gasit {ion_token_count}. Nu am scris niciun fisier.")
        patched = patched.replace(ion_token_argument, "{ accessToken: runtimeIonToken }")

        # 10. Keep the existing toolbar cloud toggle consistent with the settings panel.
        patched = replace_once(
            patched,
            "    const next = !cloudsVisibleRef.current;\n",
            "    if (simulatorSettingsRef.current.cloudQuality === 'off') {\n"
            "      setMapNotice('NASA cloud imagery is disabled in Settings. Choose Low, Balanced or High to enable it.');\n"
            "      return;\n"
            "    }\n"
            "    const next = !cloudsVisibleRef.current;\n"
            "    layer.alpha = simulatorSettingsRef.current.cloudOpacity;\n",
            "cloud toggle respects quality and opacity",
        )

        # 11. Make mouse sensitivity a live preference for both yaw and pitch.
        patched = replace_once(
            patched,
            "orbitalMotion.lookYawOffsetRad += dronePointerRef.current.dx * 0.0025;",
            "orbitalMotion.lookYawOffsetRad += dronePointerRef.current.dx * 0.0025 * mouseSensitivityRef.current;",
            "orbital camera yaw sensitivity",
        )
        patched = replace_once(
            patched,
            "orbitalMotion.lookPitchRad - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY,",
            "orbitalMotion.lookPitchRad - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY * mouseSensitivityRef.current,",
            "orbital camera pitch sensitivity",
        )
        patched = replace_once(
            patched,
            "state.heading = (state.heading + dronePointerRef.current.dx * 0.0025) % (Math.PI * 2);",
            "state.heading = (state.heading + dronePointerRef.current.dx * 0.0025 * mouseSensitivityRef.current) % (Math.PI * 2);",
            "drone yaw sensitivity",
        )
        patched = replace_once(
            patched,
            "state.pitch - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY,",
            "state.pitch - dronePointerRef.current.dy * DRONE_LOOK_PITCH_SENSITIVITY * mouseSensitivityRef.current,",
            "drone pitch sensitivity",
        )

        # 12. Route the 3D globe click into the saved launch picker before the normal planet/teleport handlers.
        # The current frontend has a Cesium LEFT_CLICK handler plus native click/contextmenu fallbacks.
        map_picker_helper = r'''      const pickSettingsStartLocationAt = (position: Cartesian2): boolean => {
        const now = performance.now();
        const lastPick = lastSettingsMapPickRef.current;
        if (!settingsPickStartModeRef.current) {
          // Cesium and the native browser click can both fire for the same press.
          return Boolean(lastPick && now - lastPick.at < 500 && Math.hypot(position.x - lastPick.x, position.y - lastPick.y) < 8);
        }
        const current = activeViewer();
        if (!current) return true;
        const pickRay = current.camera.getPickRay(position);
        let picked: Cartesian3 | undefined;
        if (pickRay) picked = current.scene.globe.pick(pickRay, current.scene) ?? undefined;
        picked ??= current.camera.pickEllipsoid(position, current.scene.globe.ellipsoid);
        if (!picked) {
          setMapNotice('Click on the visible Earth surface to choose a launch point.');
          return true;
        }
        const cartographic = Cartographic.fromCartesian(picked);
        const pickedLatitude = CesiumMath.toDegrees(cartographic.latitude);
        const pickedLongitude = wrapLongitude(CesiumMath.toDegrees(cartographic.longitude));
        lastSettingsMapPickRef.current = { at: now, x: position.x, y: position.y };
        setSettingsDraft((draft) => ({ ...draft, startLatitude: pickedLatitude, startLongitude: pickedLongitude }));
        settingsPickStartModeRef.current = false;
        setSettingsPickMode(false);
        setSettingsOpen(true);
        setSettingsMessage(`Map point selected: ${pickedLatitude.toFixed(5)}°, ${pickedLongitude.toFixed(5)}°. Press APPLY SETTINGS to save it.`);
        setMapNotice('Launch location selected. The drone was not moved.');
        return true;
      };

'''
        patched = replace_once(
            patched,
            "      clickHandler = new ScreenSpaceEventHandler(viewer.scene.canvas);\n",
            map_picker_helper + "      clickHandler = new ScreenSpaceEventHandler(viewer.scene.canvas);\n",
            "settings globe picker helper",
        )
        patched = replace_once(
            patched,
            "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        if (selectAstronomicalBodyAt(movement.position)) return;\n",
            "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        if (pickSettingsStartLocationAt(movement.position)) return;\n        if (selectAstronomicalBodyAt(movement.position)) return;\n",
            "settings picker before Cesium left click handlers",
        )
        patched = replace_once(
            patched,
            "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        selectAstronomicalBodyAt(movement.position);\n      }, ScreenSpaceEventType.RIGHT_CLICK);\n",
            "      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {\n        if (!settingsPickStartModeRef.current) selectAstronomicalBodyAt(movement.position);\n      }, ScreenSpaceEventType.RIGHT_CLICK);\n",
            "ignore right-click while choosing start point",
        )
        patched = replace_once(
            patched,
            "      onNativeCanvasClick = (event) => {\n        if (event.button !== 0) return;\n        const position = positionFromMouseEvent(event);\n        if (isInsideCanvas(position)) selectAstronomicalBodyAt(position);\n      };\n",
            "      onNativeCanvasClick = (event) => {\n        if (event.button !== 0) return;\n        const position = positionFromMouseEvent(event);\n        if (!isInsideCanvas(position)) return;\n        if (pickSettingsStartLocationAt(position)) return;\n        selectAstronomicalBodyAt(position);\n      };\n",
            "native left click uses launch picker",
        )
        patched = replace_once(
            patched,
            "        event.preventDefault();\n        selectAstronomicalBodyAt(position);\n      };\n      onNativeCanvasAuxClick = (event) => {",
            "        event.preventDefault();\n        if (!settingsPickStartModeRef.current) selectAstronomicalBodyAt(position);\n      };\n      onNativeCanvasAuxClick = (event) => {",
            "native right click bypasses launch picker",
        )
        patched = replace_once(
            patched,
            "        event.preventDefault();\n        selectAstronomicalBodyAt(position);\n      };\n      // Listen on the host as well as Cesium's canvas: pointer capture can retarget",
            "        event.preventDefault();\n        if (!settingsPickStartModeRef.current) selectAstronomicalBodyAt(position);\n      };\n      // Listen on the host as well as Cesium's canvas: pointer capture can retarget",
            "native auxiliary click bypasses launch picker",
        )

        # 13. Escape cancels the map picker safely and reopens the settings panel.
        patched = replace_once(
            patched,
            "        if (event.key.toLowerCase() === 'escape') setEclipsePanelOpen(false);\n",
            "        if (event.key.toLowerCase() === 'escape') {\n"
            "          setEclipsePanelOpen(false);\n"
            "          if (settingsPickStartModeRef.current) {\n"
            "            settingsPickStartModeRef.current = false;\n"
            "            lastSettingsMapPickRef.current = null;\n"
            "            setSettingsPickMode(false);\n"
            "            setSettingsOpen(true);\n"
            "          }\n"
            "        }\n",
            "Escape cancels map selection",
        )

        # 14. Open the new settings panel from the existing main-menu entry.
        patched = replace_once(
            patched,
            "    if (entry.id === 'export') {\n"
            "      openVideoExport();\n"
            "      return;\n"
            "    }\n",
            "    if (entry.id === 'export') {\n"
            "      openVideoExport();\n"
            "      return;\n"
            "    }\n"
            "    if (entry.id === 'settings') {\n"
            "      setSettingsDraft(simulatorSettingsRef.current);\n"
            "      setSettingsMessage('');\n"
            "      setSettingsCreditsOpen(false);\n"
            "      setEclipsePanelOpen(false);\n"
            "      setEclipseCalculatorOpen(false);\n"
            "      setLocationPlacementOpen(false);\n"
            "      setTimeControlOpen(false);\n"
            "      setOpticsOpen(false);\n"
            "      opticsOpenRef.current = false;\n"
            "      setLocalCircumstancesOpen(false);\n"
            "      setVideoExportOpen(false);\n"
            "      setCameraPerspectivesOpen(false);\n"
            "      setSettingsOpen(true);\n"
            "      return;\n"
            "    }\n",
            "settings main-menu entry",
        )

        # 15. Add an Apply handler near the end of the component. All controls are live Cesium/browser APIs.
        apply_handler = r'''  const applySimulatorSettings = async (requested: SimulatorSettings) => {
    const next = normalizeSimulatorSettings(requested);
    const previousToken = simulatorSettingsRef.current.cesiumIonToken;
    let applyNotice = 'Settings applied and saved in this browser. The saved launch location is used the next time the simulator starts.';
    simulatorSettingsRef.current = next;
    mouseSensitivityRef.current = next.mouseSensitivity;
    setSimulatorSettings(next);
    setSettingsDraft(next);
    try {
      window.localStorage.setItem(SIMULATOR_SETTINGS_STORAGE_KEY, JSON.stringify(next));
    } catch (storageError) {
      console.error('[Settings] Could not persist browser settings:', storageError);
      applyNotice = 'Settings applied for this session, but browser storage is unavailable so they will not persist after closing this browser.';
    }

    const active = viewerRef.current;
    if (active && !active.isDestroyed()) {
      active.targetFrameRate = next.fpsLimit === 0 ? undefined : next.fpsLimit;
      active.resolutionScale = next.resolutionScale / 100;
      active.resize();
      active.scene.globe.maximumScreenSpaceError = ({ performance: 12, balanced: 6, quality: 3.5, ultra: 2 } as const)[next.terrainQuality];
      active.scene.globe.tileCacheSize = next.cacheTiles;
      active.scene.globe.enableLighting = next.enableLighting;
      active.scene.globe.showGroundAtmosphere = next.groundAtmosphere;
      active.scene.globe.showWaterEffect = next.waterEffect;
      active.scene.requestRender();
      const frustum = active.camera.frustum;
      if ('fov' in frustum && typeof frustum.fov === 'number') {
        frustum.fov = CesiumMath.toRadians(next.defaultFov);
        opticsFovRef.current = next.defaultFov;
        opticsSavedFovRef.current = next.defaultFov;
        setOpticsFov(next.defaultFov);
      }
    }

    if (globeHost.current) globeHost.current.style.filter = `brightness(${next.brightness})`;

    if (droneEntityRef.current) droneEntityRef.current.show = next.showDrone;
    const droneRig = droneModelRigRef.current;
    if (droneRig && !droneRig.model.isDestroyed()) {
      droneRig.model.show = next.showDrone && !videoExportHideDroneRef.current;
    }

    const shouldShowClouds = next.cloudsVisible && next.cloudQuality !== 'off';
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

    if (next.displayMode === 'fullscreen' && !document.fullscreenElement) {
      try {
        await document.documentElement.requestFullscreen();
      } catch (fullscreenError) {
        applyNotice += ' The browser refused fullscreen; use its fullscreen control.';
      }
    } else if (next.displayMode === 'windowed' && document.fullscreenElement) {
      try { await document.exitFullscreen(); } catch (fullscreenError) {
        applyNotice += ' The browser could not exit fullscreen.';
      }
    }

    setSettingsOpen(false);
    setSettingsPickMode(false);
    settingsPickStartModeRef.current = false;
    setMapNotice(applyNotice);

    if (next.cesiumIonToken !== previousToken) {
      setMapNotice('Cesium token saved. Reloading the simulator to initialise Cesium with the new token…');
      window.location.reload();
    }
  };

'''
        patched = replace_once(
            patched,
            "  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';\n",
            apply_handler + "  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';\n",
            "settings apply handler",
        )

        # 16. Give the app shell a class for the persistent Hide UI setting.
        patched = replace_once(
            patched,
            "    <main className=\"simulator-shell\">\n",
            "    <main className={`simulator-shell ${simulatorSettings.hideUi ? 'simulator-ui-hidden' : ''}`}>\n",
            "hide UI shell class",
        )
        patched = replace_once(
            patched,
            "      <div className=\"globe-stage\" ref={globeHost} />\n",
            "      <div className=\"globe-stage\" ref={globeHost} />\n"
            "      {simulatorSettings.hideUi && (\n"
            "        <button type=\"button\" className=\"ui-restore-button\" onClick={() => {\n"
            "          const restored = { ...simulatorSettingsRef.current, hideUi: false };\n"
            "          simulatorSettingsRef.current = restored;\n"
            "          setSimulatorSettings(restored);\n"
            "          setSettingsDraft(restored);\n"
            "          try { window.localStorage.setItem(SIMULATOR_SETTINGS_STORAGE_KEY, JSON.stringify(restored)); } catch (error) { console.warn('[Settings] UI visibility could not be saved.', error); }\n"
            "        }}>SHOW UI</button>\n"
            "      )}\n",
            "restore hidden UI button",
        )

        # 17. Insert the actual Settings & Performance panel before the camera-perspectives window.
        patched = replace_once(
            patched,
            "      {cameraPerspectivesOpen && (\n",
            build_settings_jsx() + "      {cameraPerspectivesOpen && (\n",
            "settings dialog JSX",
        )

        # 18. Keep the saved launch height when the drone model is first created.
        # The previous substitutions above already handle its first visibility assignment.

        # Stage a full, verified patch before writing any file.
        if MARKER not in patched:
            raise RuntimeError("Patch generation finished without the settings marker. No files written.")
        css_content = build_settings_css()
        if css_path.exists() and MARKER not in css_path.read_text(encoding="utf-8"):
            raise RuntimeError(f"{css_path} already exists and is not owned by this patch. No files written.")

        timestamp = _datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        app_backup = app_path.with_name(f"App.tsx.backup-settings-{timestamp}")
        shutil.copy2(app_path, app_backup)
        if css_path.exists():
            css_backup = css_path.with_name(f"simulator-settings.css.backup-{timestamp}")
            shutil.copy2(css_path, css_backup)

        app_path.write_text(patched, encoding="utf-8")
        css_path.write_text(css_content, encoding="utf-8")

        print("\nSETTINGS & PERFORMANCE PATCH INSTALLED")
        print(f"Frontend: {frontend}")
        print(f"Updated:  {app_path.relative_to(frontend)}")
        print(f"Created:  {css_path.relative_to(frontend)}")
        print(f"Backup:   {app_backup.name}")
        print("\nFunctional controls added:")
        print("  - browser fullscreen / windowed mode")
        print("  - FPS target, render resolution and terrain LOD quality")
        print("  - Cesium terrain tile cache size")
        print("  - NASA VIIRS cloud tile detail, visibility and opacity")
        print("  - brightness, globe lighting, ground atmosphere and water effect")
        print("  - drone visibility, mouse sensitivity, default camera FOV and Hide UI")
        print("  - Cesium ion token (saved locally; reloads the page when changed)")
        print("  - persistent launch coordinates and altitude, including one-click globe picking")
        print("  - credits and data-source links")
        print("\nNote: Umbra/penumbra cones and ground shadow projection are not rendered by the current web frontend.")
        print("Their controls are intentionally not shown as fake settings; the renderer must be ported first.")
        print("\nNext: run `npm run build` in this frontend, then `npm run dev`.")
        return 0

    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        print("Nu am scris modificarile partiale. Verifica daca App.tsx este din versiunea asteptata.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
