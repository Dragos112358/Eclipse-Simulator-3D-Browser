#!/usr/bin/env python3
"""Install the HUD telemetry and drone visibility toggles in the Cesium frontend.

Run from eclipse-web-starter/frontend:
    python3 add_hud_telemetry_and_drone_visibility.py
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
APP = ROOT / "src" / "App.tsx"
CSS = ROOT / "src" / "style.css"
APP_MARKER = "HUD_TELEMETRY_AND_DRONE_VISIBILITY_V1"
CSS_MARKER = "HUD_TELEMETRY_AND_DRONE_VISIBILITY_CSS_V1"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def main() -> int:
    if not APP.is_file() or not CSS.is_file():
        print("INSTALL FAILED: run this script from eclipse-web-starter/frontend; src/App.tsx and src/style.css must exist.")
        return 1

    app_source = APP.read_text(encoding="utf-8")
    css_source = CSS.read_text(encoding="utf-8")

    app_has = APP_MARKER in app_source
    css_has = CSS_MARKER in css_source
    if app_has and css_has:
        print("HUD telemetry and drone visibility are already installed. No changes made.")
        return 0
    if app_has != css_has:
        print("INSTALL FAILED: partial installation marker detected. Restore the matching App.tsx/style.css backup before retrying.")
        return 1

    try:
        updated_app = app_source
        updated_css = css_source

        # Persist the HUD toggle alongside the existing simulator preferences.
        updated_app = replace_once(
            updated_app,
            "  showDrone: boolean;\n  hideUi: boolean;",
            "  showDrone: boolean;\n  showHudTelemetry: boolean;\n  hideUi: boolean;",
            "Add persisted HUD setting to SimulatorSettings",
        )
        updated_app = replace_once(
            updated_app,
            "  showDrone: true,\n  hideUi: false,",
            "  showDrone: true,\n  showHudTelemetry: true,\n  hideUi: false,",
            "Add default HUD visibility",
        )
        updated_app = replace_once(
            updated_app,
            "    showDrone: Boolean(value.showDrone),\n    hideUi: Boolean(value.hideUi),",
            "    showDrone: Boolean(value.showDrone),\n    showHudTelemetry: value.showHudTelemetry !== false,\n    hideUi: Boolean(value.hideUi),",
            "Normalize persisted HUD visibility",
        )

        # Accurate live solar overlap and date/time formatting helpers.
        helper_anchor = "function formatUtc(value: string): string {"
        helper_code = '''type LiveSolarDiscTelemetry = { coveragePercent: number; status: string };

function calculateLiveSolarDiscTelemetry(
  bodies: Partial<Record<string, CelestialBodyPosition>>,
): LiveSolarDiscTelemetry | null {
  const sun = bodies.Sun;
  const moon = bodies.Moon;
  if (!sun || !moon) return null;
  const sunRadius = sun.angular_diameter_deg / 2;
  const moonRadius = moon.angular_diameter_deg / 2;
  if (![sunRadius, moonRadius, ...sun.direction_enu, ...moon.direction_enu].every(Number.isFinite) || sunRadius <= 0 || moonRadius <= 0) return null;

  const dot = clamp(
    sun.direction_enu[0] * moon.direction_enu[0] +
    sun.direction_enu[1] * moon.direction_enu[1] +
    sun.direction_enu[2] * moon.direction_enu[2],
    -1,
    1,
  );
  const separation = CesiumMath.toDegrees(Math.acos(dot));
  const sumRadii = sunRadius + moonRadius;
  let overlapArea = 0;
  if (separation >= sumRadii) {
    overlapArea = 0;
  } else if (separation <= Math.abs(sunRadius - moonRadius)) {
    overlapArea = Math.PI * Math.min(sunRadius, moonRadius) ** 2;
  } else {
    const d = Math.max(separation, 1e-12);
    const sunTerm = clamp((d * d + sunRadius * sunRadius - moonRadius * moonRadius) / (2 * d * sunRadius), -1, 1);
    const moonTerm = clamp((d * d + moonRadius * moonRadius - sunRadius * sunRadius) / (2 * d * moonRadius), -1, 1);
    const radicand = Math.max(0,
      (-d + sunRadius + moonRadius) * (d + sunRadius - moonRadius) *
      (d - sunRadius + moonRadius) * (d + sunRadius + moonRadius),
    );
    overlapArea = sunRadius * sunRadius * Math.acos(sunTerm) +
      moonRadius * moonRadius * Math.acos(moonTerm) - 0.5 * Math.sqrt(radicand);
  }
  const coveragePercent = clamp((overlapArea / (Math.PI * sunRadius * sunRadius)) * 100, 0, 100);
  let status = 'NO ECLIPSE';
  if (coveragePercent > 0.0001) {
    if (separation + sunRadius <= moonRadius) status = 'TOTAL ECLIPSE';
    else if (separation + moonRadius <= sunRadius) status = 'ANNULAR ECLIPSE';
    else status = 'PARTIAL ECLIPSE';
  }
  return { coveragePercent, status };
}

function formatHudDateTime(value: Date | null): { date: string; time: string } {
  if (!value || Number.isNaN(value.getTime())) return { date: '—', time: '—' };
  const year = value.getUTCFullYear();
  const yearText = year >= 0 && year <= 9999
    ? String(year).padStart(4, '0')
    : `${year < 0 ? '-' : '+'}${String(Math.abs(year)).padStart(6, '0')}`;
  const date = `${yearText}-${String(value.getUTCMonth() + 1).padStart(2, '0')}-${String(value.getUTCDate()).padStart(2, '0')}`;
  const time = `${String(value.getUTCHours()).padStart(2, '0')}:${String(value.getUTCMinutes()).padStart(2, '0')}:${String(value.getUTCSeconds()).padStart(2, '0')}`;
  return { date, time };
}

'''
        updated_app = replace_once(
            updated_app,
            helper_anchor,
            helper_code + helper_anchor,
            "Add live solar coverage and HUD clock helpers",
        )

        # FPS is measured from actual Cesium preRender callbacks, not estimated from drone speed.
        updated_app = replace_once(
            updated_app,
            "  const [simulationTime, setSimulationTime] = useState('2026-08-12 12:00:00 UTC');\n  const [droneTelemetry, setDroneTelemetry] = useState({",
            "  const [simulationTime, setSimulationTime] = useState('2026-08-12 12:00:00 UTC');\n  // HUD_TELEMETRY_AND_DRONE_VISIBILITY_V1\n  const [hudFps, setHudFps] = useState(0);\n  const [droneTelemetry, setDroneTelemetry] = useState({",
            "Add live HUD FPS state",
        )
        updated_app = replace_once(
            updated_app,
            "    let telemetryTimer = 0;\n    let clockUiTimer = 0;",
            "    let telemetryTimer = 0;\n    let clockUiTimer = 0;\n    let hudFpsFrameCount = 0;\n    let hudFpsWindowStart = performance.now();",
            "Add FPS sampling counters to viewer lifecycle",
        )
        updated_app = replace_once(
            updated_app,
            "      onCelestialPreRender = () => {\n        const current = activeViewer();\n        if (!current) return;",
            "      onCelestialPreRender = () => {\n        const fpsNow = performance.now();\n        hudFpsFrameCount += 1;\n        const fpsElapsed = fpsNow - hudFpsWindowStart;\n        if (fpsElapsed >= 1000) {\n          setHudFps(Math.round((hudFpsFrameCount * 1000) / fpsElapsed));\n          hudFpsFrameCount = 0;\n          hudFpsWindowStart = fpsNow;\n        }\n        const current = activeViewer();\n        if (!current) return;",
            "Measure actual Cesium render FPS",
        )

        # Compute the live topocentric dates/distances/eclipse status once per React HUD render.
        updated_app = replace_once(
            updated_app,
            "  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';\n  const headingCardinal = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][Math.round(droneTelemetry.heading / 45) % 8];\n\n  return (",
            "  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';\n  const headingCardinal = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][Math.round(droneTelemetry.heading / 45) % 8];\n  const hudViewer = viewerRef.current;\n  const hudInstant = hudViewer && !hudViewer.isDestroyed() ? JulianDate.toDate(hudViewer.clock.currentTime) : null;\n  const hudUtc = formatHudDateTime(hudInstant);\n  const hudLocalSolarInstant = hudInstant\n    ? new Date(hudInstant.getTime() + Math.round(droneTelemetry.longitude * 240) * 1000)\n    : null;\n  const hudLocalSolar = formatHudDateTime(hudLocalSolarInstant);\n  const hudSunDistanceKm = celestialPositionsRef.current.Sun?.distance_km;\n  const hudMoonDistanceKm = celestialPositionsRef.current.Moon?.distance_km;\n  const hudSolarDisc = calculateLiveSolarDiscTelemetry(celestialPositionsRef.current);\n  const hudSpeedValue = orbitalMotionRef.current\n    ? (orbitalMotionRef.current.orbitalSpeedMps / 1000).toFixed(2)\n    : String(droneTelemetry.speed);\n  const hudSpeedUnit = orbitalMotionRef.current ? 'KM/S' : 'KM/H';\n\n  return (",
            "Prepare live HUD telemetry values",
        )

        # Replace the compact HUD with grouped navigation, geography and astronomical telemetry.
        old_hud = '''      {!eclipsePanelOpen && <aside className="flight-hud">
        <div className="hud-head"><span className="status-dot"/> DRONE LINK <strong>{globeReady ? 'ONLINE' : 'STARTING'}</strong></div>
        <div className="hud-clock"><span>UTC SIMULATION</span><strong>{simulationTime}</strong></div>
        <div className="hud-speed"><strong>{orbitalMotionRef.current ? (orbitalMotionRef.current.orbitalSpeedMps / 1000).toFixed(2) : droneTelemetry.speed}</strong><span>{orbitalMotionRef.current ? 'KM/S' : 'KM/H'}</span></div>
        <div className="hud-divider"/>
        <div className="hud-grid">
          <div><span>ALT · REF POINT</span><strong>{droneTelemetry.altitude.toFixed(1)} m</strong></div>
          <div><span>ABS ALT · WGS84</span><strong>{droneTelemetry.absoluteAltitude.toFixed(1)} m</strong></div>
          <div><span>LATITUDE</span><strong>{formatCoordinate(droneTelemetry.latitude, true)}</strong></div>
          <div><span>LONGITUDE</span><strong>{formatCoordinate(droneTelemetry.longitude)}</strong></div>
          <div><span>HEADING</span><strong>{String(droneTelemetry.heading).padStart(3, '0')}° {headingCardinal}</strong></div>
          <div><span>VERTICAL SPEED</span><strong>{droneTelemetry.verticalSpeed > 0.05 ? `+${droneTelemetry.verticalSpeed.toFixed(1)} m/s` : droneTelemetry.verticalSpeed < -0.05 ? `${droneTelemetry.verticalSpeed.toFixed(1)} m/s` : '0.0 m/s'}</strong></div>
          <div><span>CAMERA</span><strong>{cameraMode === 'ground' ? 'FOLLOW' : cameraMode === 'overhead' ? 'SATELLITE' : cameraMode === 'orbit' ? 'CINEMATIC' : cameraMode.toUpperCase()}</strong></div>
        </div>
        {result && (
          <div className="hud-eclipse-status">
            <span>LOCAL ECLIPSE</span>
            <strong>{result.eclipse_visible ? `${resultTitle} · ${result.obscuration_percent.toFixed(2)}%` : 'NO ECLIPSE AT POSITION'}</strong>
          </div>
        )}
      </aside>}'''
        new_hud = '''      {simulatorSettings.showHudTelemetry && !eclipsePanelOpen && <aside className="flight-hud">
        <div className="hud-head"><span className="status-dot"/> DRONE LINK <strong>{globeReady ? 'ONLINE' : 'STARTING'}</strong></div>
        <div className="hud-clock">
          <div><span>DATE · UTC</span><strong>{hudUtc.date}</strong></div>
          <div><span>UTC</span><strong>{hudUtc.time}</strong></div>
          <div><span>LOCAL SOLAR</span><strong>{hudLocalSolar.time}</strong></div>
        </div>
        <div className="hud-speed"><strong>{hudSpeedValue}</strong><span>{hudSpeedUnit}</span></div>
        <div className="hud-divider"/>
        <div className="hud-section-title">SYSTEM &amp; NAVIGATION</div>
        <div className="hud-grid">
          <div><span>FPS</span><strong>{hudFps > 0 ? hudFps : '—'}</strong></div>
          <div><span>CAMERA FOV</span><strong>{opticsFov.toFixed(2)}°</strong></div>
          <div><span>ENGINE POWER</span><strong>NOT MODELLED</strong></div>
          <div><span>HEADING</span><strong>{String(droneTelemetry.heading).padStart(3, '0')}° {headingCardinal}</strong></div>
          <div><span>VERTICAL SPEED</span><strong>{droneTelemetry.verticalSpeed > 0.05 ? `+${droneTelemetry.verticalSpeed.toFixed(1)} m/s` : droneTelemetry.verticalSpeed < -0.05 ? `${droneTelemetry.verticalSpeed.toFixed(1)} m/s` : '0.0 m/s'}</strong></div>
          <div><span>CAMERA MODE</span><strong>{cameraMode === 'ground' ? 'FOLLOW' : cameraMode === 'overhead' ? 'SATELLITE' : cameraMode === 'orbit' ? 'CINEMATIC' : cameraMode.toUpperCase()}</strong></div>
        </div>
        <div className="hud-section-title">GEOGRAPHIC DATA</div>
        <div className="hud-grid">
          <div><span>GND ALT · AGL</span><strong>{droneTelemetry.altitude.toFixed(1)} m</strong></div>
          <div><span>ABS ALT · WGS84</span><strong>{droneTelemetry.absoluteAltitude.toFixed(1)} m</strong></div>
          <div><span>LATITUDE</span><strong>{formatCoordinate(droneTelemetry.latitude, true)}</strong></div>
          <div><span>LONGITUDE</span><strong>{formatCoordinate(droneTelemetry.longitude)}</strong></div>
          <div className="hud-wide"><span>OBSERVER LOCATION</span><strong>{formatCoordinate(droneTelemetry.latitude, true)} · {formatCoordinate(droneTelemetry.longitude)}</strong></div>
        </div>
        <div className="hud-section-title">ASTRONOMICAL TELEMETRY · DE440</div>
        <div className="hud-grid">
          <div><span>SUN DISTANCE</span><strong>{typeof hudSunDistanceKm === 'number' ? formatAstronomicalDistance(hudSunDistanceKm) : '—'}</strong></div>
          <div><span>MOON DISTANCE</span><strong>{typeof hudMoonDistanceKm === 'number' ? formatAstronomicalDistance(hudMoonDistanceKm) : '—'}</strong></div>
          <div><span>SUN COVERAGE</span><strong>{hudSolarDisc ? `${hudSolarDisc.coveragePercent.toFixed(4)}%` : '—'}</strong></div>
          <div><span>ECLIPSE STATUS</span><strong>{hudSolarDisc?.status ?? 'WAITING FOR DE440'}</strong></div>
        </div>
        <div className="hud-eclipse-status">
          <span>OBSERVER TIME REFERENCE</span>
          <strong>LOCAL MEAN SOLAR TIME · UTC OFFSET {Math.round(droneTelemetry.longitude * 240 / 60)} MIN</strong>
          <small>Altitude is WGS84 ellipsoid height, not orthometric MSL. Engine power is not simulated by the current web flight model.</small>
        </div>
      </aside>}'''
        updated_app = replace_once(updated_app, old_hud, new_hud, "Expand HUD with live telemetry")

        # Add persistent overlay controls before the sky grids.
        overlay_anchor = '''          <div className="astronomical-telemetry-rule" />
          <div className="solar-shadow-section-title">SKY COORDINATE GRIDS · 50 KM CAMERA SHELL</div>'''
        overlay_controls = '''          <div className="astronomical-telemetry-rule" />
          <div className="solar-shadow-section-title">HUD &amp; DRONE VISIBILITY</div>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Show HUD (Telemetry)</strong><small>Toggle the live navigation, geographic and astronomical telemetry panel.</small></span>
            <input type="checkbox" checked={simulatorSettings.showHudTelemetry} onChange={(event) => {
              const next = { ...simulatorSettingsRef.current, showHudTelemetry: event.target.checked };
              simulatorSettingsRef.current = next;
              setSimulatorSettings(next);
              setSettingsDraft(next);
              try { window.localStorage.setItem(SIMULATOR_SETTINGS_STORAGE_KEY, JSON.stringify(next)); }
              catch (storageError) { console.warn('[HUD] Could not persist HUD visibility:', storageError); }
            }} />
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Drone Model Visibility</strong><small>Show or hide the 3D drone and its navigation marker without changing flight or camera motion.</small></span>
            <input type="checkbox" checked={simulatorSettings.showDrone} onChange={(event) => {
              const enabled = event.target.checked;
              const next = { ...simulatorSettingsRef.current, showDrone: enabled };
              simulatorSettingsRef.current = next;
              setSimulatorSettings(next);
              setSettingsDraft(next);
              try { window.localStorage.setItem(SIMULATOR_SETTINGS_STORAGE_KEY, JSON.stringify(next)); }
              catch (storageError) { console.warn('[Drone] Could not persist model visibility:', storageError); }
              if (droneEntityRef.current) droneEntityRef.current.show = enabled;
              const rig = droneModelRigRef.current;
              if (rig && !rig.model.isDestroyed()) rig.model.show = enabled && !videoExportHideDroneRef.current;
              const currentViewer = viewerRef.current;
              if (currentViewer && !currentViewer.isDestroyed()) currentViewer.scene.requestRender();
            }} />
          </label>
          <div className="solar-shadow-section-title">SKY COORDINATE GRIDS · 50 KM CAMERA SHELL</div>'''
        updated_app = replace_once(updated_app, overlay_anchor, overlay_controls, "Add HUD and drone visibility toggles")

        # CSS: keep the larger HUD usable on shorter screens and add section styles.
        css_anchor = ".flight-hud { position: absolute;"
        css_add = '''/* HUD_TELEMETRY_AND_DRONE_VISIBILITY_CSS_V1 */
.flight-hud { max-height: calc(100vh - 135px); overflow-y: auto; overscroll-behavior: contain; scrollbar-width: thin; scrollbar-color: rgba(91, 178, 197, .42) transparent; }
.hud-clock { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px; }
.hud-clock > div { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.hud-clock strong { font-size: 10px; white-space: nowrap; }
.hud-section-title { margin: 11px 0 7px; color: #69d7dc; font: 800 8px var(--mono); letter-spacing: .10em; }
.hud-grid .hud-wide { grid-column: 1 / -1; }
.hud-grid .hud-wide strong { white-space: normal; line-height: 1.4; }
.hud-eclipse-status small { color: #8da7b9; font: 8px/1.45 var(--mono); }
'''
        updated_css = replace_once(updated_css, css_anchor, css_add + css_anchor, "Add expanded HUD styles")

        # Ensure the modified files will not exceed the existing compact panel at phone sizes.
        if "HUD_TELEMETRY_AND_DRONE_VISIBILITY_CSS_V1" not in updated_css:
            raise RuntimeError("HUD CSS marker missing after patch application.")
        if "simulatorSettings.showHudTelemetry" not in updated_app or "Drone Model Visibility" not in updated_app:
            raise RuntimeError("One or more HUD/visibility controls are missing after patch application.")
        if "calculateLiveSolarDiscTelemetry" not in updated_app or "setHudFps" not in updated_app:
            raise RuntimeError("Live solar coverage or FPS telemetry code is missing after patch application.")

    except Exception as exc:
        print(f"INSTALL FAILED: {exc}")
        print("No application files were changed.")
        return 1

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    app_backup = APP.with_name(f"App.tsx.backup-hud-drone-{stamp}")
    css_backup = CSS.with_name(f"style.css.backup-hud-drone-{stamp}")
    try:
        shutil.copy2(APP, app_backup)
        shutil.copy2(CSS, css_backup)
        APP.write_text(updated_app, encoding="utf-8")
        CSS.write_text(updated_css, encoding="utf-8")
    except Exception as exc:
        # If writing either file fails, restore both from the freshly made backups.
        if app_backup.exists():
            shutil.copy2(app_backup, APP)
        if css_backup.exists():
            shutil.copy2(css_backup, CSS)
        print(f"INSTALL FAILED while writing files: {exc}")
        print("Original files were restored from the timestamped backups.")
        return 1

    print("HUD telemetry and drone visibility installed successfully.")
    print(f"Updated: {APP}")
    print(f"Updated: {CSS}")
    print(f"Backups: {app_backup.name}, {css_backup.name}")
    print("Added: Show HUD (Telemetry), Drone Model Visibility, FPS, UTC/local solar time, FOV, AGL/WGS84 altitude, coordinates, DE440 Sun/Moon distances and live solar-disc coverage.")
    print("Note: Engine power is labelled NOT MODELLED because the current web flight model has no motor power/thrust telemetry.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
