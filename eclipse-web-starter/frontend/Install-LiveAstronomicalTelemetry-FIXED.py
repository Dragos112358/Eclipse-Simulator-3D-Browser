#!/usr/bin/env python3
"""Install click-to-select astronomical telemetry on the existing Cesium frontend.

Run from the WSL frontend directory:
    python3 Install-LiveAstronomicalTelemetry.py

Restore the exact App.tsx and simulator-menus.css files from the created backup:
    python3 Install-LiveAstronomicalTelemetry.py --restore
"""
from __future__ import annotations

import argparse
import codecs
import datetime as dt
import shutil
import sys
from pathlib import Path

MARKER = "LIVE_ASTRONOMICAL_TELEMETRY_V1"
BACKUP_DIR = ".live-astronomical-telemetry-backups"


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def locate_frontend(requested: str | None) -> Path:
    candidates: list[Path] = []
    if requested:
        candidates.append(Path(requested).expanduser())
    script_dir = Path(__file__).resolve().parent
    cwd = Path.cwd()
    candidates.extend((cwd, cwd / "frontend", script_dir, script_dir / "frontend"))
    checked: list[str] = []
    for candidate in candidates:
        resolved = candidate.resolve()
        checked.append(str(resolved))
        if (resolved / "src" / "App.tsx").is_file() and (resolved / "src" / "simulator-menus.css").is_file():
            return resolved
    fail("Nu gasesc src/App.tsx si src/simulator-menus.css. Ruleaza din frontend sau da --frontend /cale/frontend.\n" + "\n".join(checked))


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(f"Nu am gasit exact o potrivire pentru '{label}' (gasite: {count}). Niciun fisier nu a fost modificat.")
    return source.replace(old, new, 1)


TELEMETRY_TYPES = '''

type AstronomicalTelemetry = {
  name: string;
  classification: string;
  distanceKm: number;
  distanceAu: number;
  lightMinutes: number;
  angularDiameterDeg: number;
  angularDiameterArcsec: number;
  magnitude: number | null;
  altitudeDeg: number;
  azimuthDeg: number;
  illuminationPercent: number;
  elongationDeg: number;
  phaseName: string;
  radiusKm: number;
};

const ASTRONOMICAL_RADII_KM: Record<string, number> = {
  Sun: 696340, Moon: 1737.4, Mercury: 2439.7, Venus: 6051.8,
  Mars: 3389.5, Jupiter: 71492, Saturn: 58232, Uranus: 25362, Neptune: 24622,
};
const ASTRONOMICAL_V10_MAGNITUDES: Record<string, number> = {
  Mercury: -0.60, Venus: -4.40, Mars: -1.52, Jupiter: -9.40,
  Saturn: -8.88, Uranus: -7.19, Neptune: -6.87,
};
const ASTRONOMICAL_NAMES: Record<string, string> = {
  Sun: 'SUN', Moon: 'MOON', Mercury: 'MERCURY', Venus: 'VENUS', Mars: 'MARS',
  Jupiter: 'JUPITER', Saturn: 'SATURN', Uranus: 'URANUS', Neptune: 'NEPTUNE',
};

function formatAstronomicalDistance(distanceKm: number): string {
  if (distanceKm >= 1e9) return `${(distanceKm / 1e9).toFixed(3)} billion km`;
  if (distanceKm >= 1e6) return `${(distanceKm / 1e6).toFixed(3)} million km`;
  return `${Math.round(distanceKm).toLocaleString()} km`;
}

function buildAstronomicalTelemetry(
  name: string,
  bodies: Record<string, CelestialBodyPosition>,
  sunCoveragePercent: number,
): AstronomicalTelemetry | null {
  const body = bodies[name];
  const sun = bodies.Sun;
  if (!body) return null;
  const radiusKm = ASTRONOMICAL_RADII_KM[name] ?? body.physical_radius_km;
  const distanceKm = body.distance_km;
  const angularDiameterDeg = body.angular_diameter_deg;
  const angularDiameterArcsec = body.angular_diameter_arcsec;
  const AU_KM = 149597870.7;
  const sunDistanceKm = sun?.distance_km ?? AU_KM;
  const separationCos = sun && body
    ? clamp(
        body.direction_enu[0] * sun.direction_enu[0] +
        body.direction_enu[1] * sun.direction_enu[1] +
        body.direction_enu[2] * sun.direction_enu[2], -1, 1,
      )
    : 1;
  const elongationDeg = CesiumMath.toDegrees(Math.acos(separationCos));
  const observerToSunKm = sunDistanceKm;
  const observerToBodyKm = distanceKm;
  const sunBodyDistanceKm = Math.sqrt(Math.max(0,
    observerToSunKm ** 2 + observerToBodyKm ** 2 - 2 * observerToSunKm * observerToBodyKm * separationCos,
  ));
  let illumination = 100;
  let magnitude: number | null = null;
  let phaseName = 'FULL PHASE';

  if (name === 'Sun') {
    const coverage = clamp(sunCoveragePercent, 0, 100);
    const flux = Math.max(1 - coverage / 100, 0.00001);
    magnitude = -26.74 - 2.5 * Math.log10(flux);
    phaseName = coverage > 0 ? `ECLIPSE · ${coverage.toFixed(2)}% COVERED` : 'G2V MAIN-SEQUENCE STAR';
  } else {
    const phaseCos = name === 'Moon' ? separationCos :
      (observerToBodyKm ** 2 + sunBodyDistanceKm ** 2 - observerToSunKm ** 2) /
      Math.max(2 * observerToBodyKm * sunBodyDistanceKm, 1e-12);
    illumination = name === 'Moon'
      ? clamp((1 - separationCos) * 50, 0, 100)
      : clamp((1 + phaseCos) * 50, 0, 100);
    if (name === 'Moon') {
      const phaseFlux = Math.max((1 - separationCos) / 2, 0.001);
      magnitude = -12.74 + 5 * Math.log10(distanceKm / 384400) - 2.5 * Math.log10(phaseFlux);
    } else {
      const v10 = ASTRONOMICAL_V10_MAGNITUDES[name];
      if (Number.isFinite(v10)) {
        const deltaAu = distanceKm / AU_KM;
        const rAu = sunBodyDistanceKm / AU_KM;
        magnitude = v10 + 5 * Math.log10(Math.max(deltaAu * rAu, 1e-12));
      }
    }
    phaseName = illumination >= 99 ? 'FULL / NEAR FULL' : illumination <= 1 ? 'NEW / NEAR NEW' :
      illumination < 50 ? 'CRESCENT / GIBBOUS' : 'GIBBOUS / CRESCENT';
  }

  return {
    name,
    classification: name === 'Sun' ? 'G2V STAR' : name === 'Moon' ? 'NATURAL SATELLITE' : 'PLANET',
    distanceKm,
    distanceAu: distanceKm / AU_KM,
    lightMinutes: distanceKm * 1000 / 299792458 / 60,
    angularDiameterDeg,
    angularDiameterArcsec,
    magnitude,
    altitudeDeg: body.altitude_deg,
    azimuthDeg: body.azimuth_deg,
    illuminationPercent: illumination,
    elongationDeg,
    phaseName,
    radiusKm,
  };
}
'''


def apply_app(source: str) -> str:
    if MARKER in source:
        fail("Live Astronomical Telemetry este deja instalat. Nu am modificat nimic.")
    required = [
        "type CameraMode =",
        "const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});",
        "clickHandler = new ScreenSpaceEventHandler(viewer.scene.canvas);",
        "const selectedTarget = opticsTargetRef.current;",
        "const [opticsBodyInfo, setOpticsBodyInfo] = useState<CelestialBodyPosition | null>(null);",
        "{opticsOpen && (",
    ]
    for anchor in required:
        if source.count(anchor) != 1:
            fail(f"Sursa App.tsx nu se potriveste: anchor '{anchor}' gasit {source.count(anchor)} ori. Niciun fisier nu a fost modificat.")

    # 1. Add telemetry data model and calculations based on the same DE440 body samples as the scene.
    source = replace_once(
        source,
        "const DRONE_ICON = makeDroneIcon();",
        "const DRONE_ICON = makeDroneIcon();\n" + TELEMETRY_TYPES,
        "DRONE_ICON insertion point",
    )

    # 2. Add independent panel state to React and ref to keep the canvas handler current.
    source = replace_once(
        source,
        "  const [opticsBodyInfo, setOpticsBodyInfo] = useState<CelestialBodyPosition | null>(null);",
        "  const [opticsBodyInfo, setOpticsBodyInfo] = useState<CelestialBodyPosition | null>(null);\n"
        "  const [astronomicalTelemetryOpen, setAstronomicalTelemetryOpen] = useState(false);\n"
        "  const [astronomicalTelemetryBody, setAstronomicalTelemetryBody] = useState<AstronomicalTelemetry | null>(null);\n"
        "  const [astronomicalTelemetryStatus, setAstronomicalTelemetryStatus] = useState('CLICK A PLANET, THE SUN OR THE MOON');\n"
        "  const astronomicalTelemetryOpenRef = useRef(false);\n  const astronomicalTelemetryTargetRef = useRef<string | null>(null);",
        "astronomical telemetry state",
    )

    # 3. Insert angular hit-test picker before the existing scene click handler. This mirrors Unreal's
    #    physical disc hit plus minimum screen-angle tier, avoiding tiny visible click targets.
    click_anchor = "      clickHandler = new ScreenSpaceEventHandler(viewer.scene.canvas);\n"
    picker = '''      const pickAstronomicalBody = (screenPosition: Cartesian2): string | null => {
        const current = activeViewer();
        if (!current) return null;
        const bodies = celestialPositionsRef.current;
        const ray = current.camera.getPickRay(screenPosition);
        if (!ray) return null;
        const direction = Cartesian3.normalize(ray.direction, new Cartesian3());
        const clickFrustum = current.camera.frustum;
        const clickFovDegrees = 'fov' in clickFrustum && typeof clickFrustum.fov === 'number'
          ? CesiumMath.toDegrees(clickFrustum.fov)
          : 90;
        const minimumScreenAngleDeg = clickFovDegrees / Math.max(1, current.canvas.clientHeight) * 10;
        let best: { name: string; tier: number; angle: number; distance: number; radius: number } | null = null;
        for (const [name, body] of Object.entries(bodies)) {
          if (!(name in ASTRONOMICAL_RADII_KM)) continue;
          const renderPosition = celestialRenderPositionsRef.current[name];
          if (!renderPosition) continue;
          const cameraToBody = Cartesian3.subtract(renderPosition, current.camera.positionWC, new Cartesian3());
          const distance = Cartesian3.magnitude(cameraToBody);
          if (!(distance > 0)) continue;
          Cartesian3.divideByScalar(cameraToBody, distance, cameraToBody);
          const angle = CesiumMath.toDegrees(Math.acos(clamp(Cartesian3.dot(direction, cameraToBody), -1, 1)));
          const physicalRadiusDeg = Math.atan2(body.physical_radius_km, Math.max(body.distance_km, 1)) * CesiumMath.DEGREES_PER_RADIAN;
          const effectiveRadiusDeg = Math.max(physicalRadiusDeg, minimumScreenAngleDeg);
          if (angle > effectiveRadiusDeg) continue;
          const tier = angle <= physicalRadiusDeg ? 1 : 2;
          const candidate = { name, tier, angle, distance, radius: body.physical_radius_km };
          if (!best || tier < best.tier || (tier === best.tier && (tier === 1
            ? distance < best.distance
            : angle < best.angle - 0.0001 || (Math.abs(angle - best.angle) <= 0.0001 && candidate.radius < best.radius)))) {
            best = candidate;
          }
        }
        return best?.name ?? null;
      };

      const selectAstronomicalBody = (name: string) => {
        const body = buildAstronomicalTelemetry(name, celestialPositionsRef.current, 0);
        if (!body) {
          setAstronomicalTelemetryStatus(`Waiting for DE440 ephemeris data for ${name}…`);
          return;
        }
        astronomicalTelemetryTargetRef.current = name;
        setAstronomicalTelemetryBody(body);
        setAstronomicalTelemetryStatus('LIVE EPHEMERIS · SKYFIELD / JPL DE440');
        astronomicalTelemetryOpenRef.current = true;
        setAstronomicalTelemetryOpen(true);
      };

'''
    source = replace_once(source, click_anchor, picker + click_anchor, "astronomical canvas picker insertion")

    # 4. In the existing ScreenSpaceEventHandler, detect celestial discs first. Only proceed to the
    #    old terrain teleport click when the click did not hit a body and overhead mode is active.
    old_click = """      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        if (cameraModeRef.current !== 'overhead') return;
        const current = activeViewer();"""
    new_click = """      clickHandler.setInputAction((movement: { position: Cartesian2 }) => {
        const astronomicalHit = pickAstronomicalBody(movement.position);
        if (astronomicalHit) {
          selectAstronomicalBody(astronomicalHit);
          return;
        }
        if (cameraModeRef.current !== 'overhead') return;
        const current = activeViewer();"""
    source = replace_once(source, old_click, new_click, "screen-space click handler")

    # 5. Refresh current selected-body values whenever new DE440 samples arrive.
    old_update = """        const selectedTarget = opticsTargetRef.current;
        if (opticsOpenRef.current && selectedTarget !== 'Free (None)') {"""
    new_update = """        if (astronomicalTelemetryOpenRef.current) {
          const selectedTelemetryName = astronomicalTelemetryTargetRef.current;
          if (selectedTelemetryName) {
            const liveTelemetry = buildAstronomicalTelemetry(selectedTelemetryName, sample.bodies, 0);
            if (liveTelemetry) setAstronomicalTelemetryBody(liveTelemetry);
          }
        }

        const selectedTarget = opticsTargetRef.current;
        if (opticsOpenRef.current && selectedTarget !== 'Free (None)') {"""
    source = replace_once(source, old_update, new_update, "DE440 live telemetry refresh")

    # 6. Keep the scene picker from overriding clicks on the telemetry panel.
    source = replace_once(
        source,
        "'.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'",
        "'.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .astronomical-telemetry-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'",
        "pointer UI exclusion list",
    )

    # 7. Make the menu item actually open the telemetry control panel.
    # Do not assume the export route is immediately followed by the exit route.
    # Other camera/menu patches may insert additional branches (for example `camera`)
    # between them. The exit branch is the stable insertion point in selectMainMenuEntry.
    if "    if (entry.id === 'live') {" in source:
        fail("Ruta Live Telemetry exista deja in App.tsx. Nu am modificat nimic.")
    live_route = """    if (entry.id === 'live') {
      astronomicalTelemetryOpenRef.current = true;
      setAstronomicalTelemetryOpen(true);
      if (!astronomicalTelemetryTargetRef.current) {
        setAstronomicalTelemetryStatus('CLICK A PLANET, THE SUN OR THE MOON');
      }
      setMainMenuOpen(false);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      return;
    }

"""
    source = replace_once(
        source,
        "    if (entry.id === 'exit') {",
        live_route + "    if (entry.id === 'exit') {",
        "live telemetry main-menu route (before exit branch)",
    )

    # 8. Add a polished right-side telemetry panel in the style of the supplied Unreal screenshot.
    panel = '''
      {astronomicalTelemetryOpen && (
        <aside className="astronomical-telemetry-panel" role="dialog" aria-label="Astronomical telemetry" aria-live="polite">
          <header className="astronomical-telemetry-header">
            <div>
              <span className="astronomical-telemetry-kicker">LIVE CELESTIAL TRACKING</span>
              <h2>ASTRONOMICAL TELEMETRY</h2>
            </div>
            <button type="button" className="astronomical-telemetry-close" onClick={() => { astronomicalTelemetryOpenRef.current = false; setAstronomicalTelemetryOpen(false); }} aria-label="Close astronomical telemetry">×</button>
          </header>
          <div className="astronomical-telemetry-rule" />
          {astronomicalTelemetryBody ? (
            <>
              <div className="astronomical-telemetry-target">
                <span>TARGET SELECTED</span>
                <strong>{ASTRONOMICAL_NAMES[astronomicalTelemetryBody.name] ?? astronomicalTelemetryBody.name.toUpperCase()}</strong>
                <small>{astronomicalTelemetryBody.classification} · {astronomicalTelemetryBody.phaseName}</small>
              </div>
              <div className="astronomical-telemetry-grid">
                <div><span>Distance</span><strong>{formatAstronomicalDistance(astronomicalTelemetryBody.distanceKm)}</strong></div>
                <div><span>Distance (AU)</span><strong>{astronomicalTelemetryBody.distanceAu.toFixed(3)} AU</strong></div>
                <div><span>Light Time</span><strong>{astronomicalTelemetryBody.lightMinutes < 1 ? `${(astronomicalTelemetryBody.lightMinutes * 60).toFixed(2)} sec` : `${astronomicalTelemetryBody.lightMinutes.toFixed(2)} min`}</strong></div>
                <div><span>Angular Size</span><strong>{astronomicalTelemetryBody.angularDiameterArcsec >= 3600 ? `${astronomicalTelemetryBody.angularDiameterDeg.toFixed(4)}°` : `${astronomicalTelemetryBody.angularDiameterArcsec.toFixed(2)} arcsec`}</strong></div>
                <div><span>Magnitude</span><strong>{astronomicalTelemetryBody.magnitude === null ? '—' : astronomicalTelemetryBody.magnitude.toFixed(2)}</strong></div>
                <div><span>Altitude / Azimuth</span><strong>Alt: {astronomicalTelemetryBody.altitudeDeg.toFixed(1)}° / Az: {astronomicalTelemetryBody.azimuthDeg.toFixed(1)}°</strong></div>
                <div><span>Disc Illumination</span><strong>{astronomicalTelemetryBody.illuminationPercent.toFixed(1)}%</strong></div>
                <div><span>Solar Elongation</span><strong>{astronomicalTelemetryBody.elongationDeg.toFixed(1)}°</strong></div>
                <div><span>Physical Radius</span><strong>{astronomicalTelemetryBody.radiusKm.toLocaleString()} km</strong></div>
              </div>
              <footer className="astronomical-telemetry-footnote">APPARENT TOPOCENTRIC POSITION · JPL DE440</footer>
            </>
          ) : (
            <div className="astronomical-telemetry-empty">
              <span className="astronomical-telemetry-orbit-icon">◎</span>
              <strong>SELECT A CELESTIAL BODY</strong>
              <p>{astronomicalTelemetryStatus}</p>
              <small>Sun · Moon · Mercury · Venus · Mars · Jupiter · Saturn · Uranus · Neptune</small>
            </div>
          )}
        </aside>
      )}

'''
    source = replace_once(source, "      {opticsOpen && (", panel + "      {opticsOpen && (", "astronomical telemetry panel insertion")

    # 9. Update the right side when the selected entity is visible already and DE440 data refreshes.
    # The effect above closes over current React render state; panel remains responsive even when
    # the current body changes because it is selected through the current callback.
    source = source.replace("type CameraMode =", f"// {MARKER}\ntype CameraMode =", 1)
    return source


CSS = r'''

/* LIVE_ASTRONOMICAL_TELEMETRY_V1 — Unreal-inspired floating telemetry. */
.astronomical-telemetry-panel {
  position: absolute;
  z-index: 24;
  top: 50%;
  right: 18px;
  width: min(390px, calc(100vw - 28px));
  max-height: min(72vh, 590px);
  overflow: auto;
  transform: translateY(-50%);
  padding: 14px 15px 12px;
  border: 1px solid rgba(112, 218, 222, .34);
  border-radius: 3px;
  background: rgba(15, 35, 51, .93);
  color: #e8f2f5;
  box-shadow: 0 16px 48px rgba(0, 0, 0, .38), inset 0 1px 0 rgba(255,255,255,.06);
  backdrop-filter: blur(12px);
  font-family: 'DM Sans', sans-serif;
  scrollbar-width: thin;
  scrollbar-color: #477889 rgba(0,0,0,.12);
}
.astronomical-telemetry-header { display:flex; align-items:center; justify-content:space-between; gap:12px; min-height:34px; }
.astronomical-telemetry-kicker { color:#73d8d1; font:800 7px var(--mono,monospace); letter-spacing:.16em; }
.astronomical-telemetry-header h2 { margin:4px 0 0; color:#8ff0dc; font:800 13px 'DM Sans',sans-serif; letter-spacing:.045em; }
.astronomical-telemetry-close { width:42px; min-width:42px; height:37px; border:1px solid #e34f4f; border-radius:3px; background:#c90e16; color:white; font:900 25px/1 Arial,sans-serif; cursor:pointer; }
.astronomical-telemetry-close:hover { background:#e3262d; }
.astronomical-telemetry-rule { height:3px; margin:11px 0 13px; background:linear-gradient(90deg,#56cfc5,#3d8e9b 78%,rgba(61,142,155,.12)); }
.astronomical-telemetry-target { display:flex; flex-direction:column; gap:3px; padding:2px 4px 12px; border-bottom:1px solid rgba(166,198,211,.13); }
.astronomical-telemetry-target span { color:#7f9baa; font:800 7px var(--mono,monospace); letter-spacing:.13em; }
.astronomical-telemetry-target strong { color:#f5fbff; font:800 19px 'Space Grotesk','DM Sans',sans-serif; letter-spacing:.035em; }
.astronomical-telemetry-target small { color:#80dcd1; font:700 8px var(--mono,monospace); letter-spacing:.045em; }
.astronomical-telemetry-grid { display:flex; flex-direction:column; gap:0; padding:7px 2px 4px; }
.astronomical-telemetry-grid > div { min-height:31px; display:flex; align-items:center; justify-content:space-between; gap:12px; padding:5px 3px; border-bottom:1px solid rgba(166,198,211,.10); }
.astronomical-telemetry-grid > div span { color:#aabdc7; font:500 10px 'DM Sans',sans-serif; }
.astronomical-telemetry-grid > div strong { color:#f4f8fa; text-align:right; font:700 10px 'DM Sans',sans-serif; font-variant-numeric:tabular-nums; }
.astronomical-telemetry-footnote { padding:9px 3px 1px; color:#648494; font:700 6px var(--mono,monospace); letter-spacing:.12em; }
.astronomical-telemetry-empty { min-height:220px; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:9px; text-align:center; }
.astronomical-telemetry-orbit-icon { color:#70ddd5; font:normal 45px/1 Arial,sans-serif; text-shadow:0 0 18px rgba(112,221,213,.3); }
.astronomical-telemetry-empty strong { color:#e4f7f8; font:800 11px var(--mono,monospace); letter-spacing:.1em; }
.astronomical-telemetry-empty p { max-width:280px; margin:0; color:#87a5b4; font:8px/1.5 var(--mono,monospace); }
.astronomical-telemetry-empty small { max-width:290px; color:#628292; font:7px/1.6 var(--mono,monospace); }
@media (max-width: 700px) {
  .astronomical-telemetry-panel { top:auto; right:8px; bottom:54px; width:min(340px,calc(100vw - 16px)); max-height:50vh; transform:none; padding:10px; }
  .astronomical-telemetry-grid > div { min-height:28px; }
}
'''


def restore(frontend: Path) -> None:
    backups = sorted((p for p in (frontend / BACKUP_DIR).iterdir() if p.is_dir()), key=lambda p: p.name) if (frontend / BACKUP_DIR).is_dir() else []
    if not backups:
        fail(f"Nu exista backup in {frontend / BACKUP_DIR}.")
    latest = backups[-1]
    for name in ("App.tsx", "simulator-menus.css"):
        backup = latest / name
        if not backup.is_file():
            fail(f"Backup incomplet: {backup}")
        shutil.copy2(backup, frontend / "src" / name)
    print(f"RESTORED: {latest}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Install live click-to-select astronomical telemetry for the Cesium browser simulator.")
    parser.add_argument("--frontend", help="Frontend folder; defaults to this script's folder or current directory.")
    parser.add_argument("--restore", action="store_true", help="Restore App.tsx and CSS from the latest telemetry backup.")
    args = parser.parse_args()

    frontend = locate_frontend(args.frontend)
    app_path = frontend / "src" / "App.tsx"
    css_path = frontend / "src" / "simulator-menus.css"
    app_raw = app_path.read_bytes()
    css_raw = css_path.read_bytes()
    app_bom = app_raw.startswith(codecs.BOM_UTF8)
    css_bom = css_raw.startswith(codecs.BOM_UTF8)
    try:
        app = app_raw.decode("utf-8-sig")
        css = css_raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        fail(f"Fisierul nu este UTF-8: {exc}")

    if args.restore:
        restore(frontend)
        return

    patched_app = apply_app(app)
    if MARKER not in css:
        patched_css = css + CSS
    else:
        fail("CSS-ul pentru Live Astronomical Telemetry este deja instalat. Nu am modificat nimic.")

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = frontend / BACKUP_DIR / stamp
    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(app_path, backup / "App.tsx")
    shutil.copy2(css_path, backup / "simulator-menus.css")
    try:
        out_app = patched_app.encode("utf-8")
        out_css = patched_css.encode("utf-8")
        if app_bom:
            out_app = codecs.BOM_UTF8 + out_app
        if css_bom:
            out_css = codecs.BOM_UTF8 + out_css
        app_path.write_bytes(out_app)
        css_path.write_bytes(out_css)
    except Exception:
        shutil.copy2(backup / "App.tsx", app_path)
        shutil.copy2(backup / "simulator-menus.css", css_path)
        raise

    print("SUCCESS: Live Astronomical Telemetry installed.")
    print("Click any rendered Sun, Moon, Mercury, Venus, Mars, Jupiter, Saturn, Uranus or Neptune disc to inspect it.")
    print("The hit-test uses an Unreal-style angular hitbox with a small minimum screen target.")
    print("Telemetry: topocentric DE440 distance, AU, one-way light time, angular diameter, magnitude, alt/az, illumination and solar elongation.")
    print(f"Backup: {backup}")
    print("Run: npm run build && npm run dev")
    print("Undo: python3 Install-LiveAstronomicalTelemetry.py --restore")


if __name__ == "__main__":
    main()
