#!/usr/bin/env python3
"""
Apply the one-click city teleport feature to Eclipse Simulator.

Run from the repository root:
    python3 apply_city_teleport.py

The script creates backups outside the repository, then updates three frontend files.
It does not change backend code or any astronomical data.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one matching source block, found {count}. "
            "No files have been modified."
        )
    return source.replace(old, new, 1)


def locate_web_root() -> Path:
    cwd = Path.cwd()
    script_dir = Path(__file__).resolve().parent
    candidates = [
        cwd,
        cwd / "eclipse-web-starter",
        script_dir,
        script_dir / "eclipse-web-starter",
    ]
    for candidate in candidates:
        if (
            candidate / "frontend/src/App.tsx"
        ).is_file() and (
            candidate / "frontend/src/components/eclipse-catalog/EclipseCatalog.tsx"
        ).is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate frontend/src/App.tsx. Run this script from "
        "Proiect_Eclipsa_desktop or eclipse-web-starter."
    )


def main() -> int:
    web_root = locate_web_root()
    app_path = web_root / "frontend/src/App.tsx"
    catalog_path = web_root / "frontend/src/components/eclipse-catalog/EclipseCatalog.tsx"
    css_path = web_root / "frontend/src/components/eclipse-catalog/eclipse-catalog.css"

    app = app_path.read_text(encoding="utf-8")
    catalog = catalog_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")

    if "const handleCityTeleport = useCallback(" in app or "city-teleport-button" in catalog:
        print("The city teleport feature appears to be already installed. No files changed.")
        return 0

    # App.tsx: import the city row type.
    app = replace_once(
        app,
        "import type { EclipseCatalogEvent } from './components/eclipse-catalog/types';",
        "import type { EclipseCatalogEvent, EclipseCityRow } from './components/eclipse-catalog/types';",
        "App type import",
    )

    # App.tsx: calculate the Sun's horizontal direction for the selected city/time.
    app = replace_once(
        app,
        """function formatUtc(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.toISOString().replace('T', ' ').replace('Z', '')} UTC`;
}
""",
        """function formatUtc(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.toISOString().replace('T', ' ').replace('Z', '')} UTC`;
}

/** NOAA-style solar position used to point the observation camera at the Sun. */
function solarHorizontalPosition(
  date: Date,
  latitudeDegrees: number,
  longitudeDegrees: number,
): { azimuth: number; elevation: number } {
  const toRadians = (degrees: number) => degrees * Math.PI / 180;
  const normalizeDegrees = (degrees: number) => ((degrees % 360) + 360) % 360;
  const julianDay = date.getTime() / 86_400_000 + 2_440_587.5;
  const century = (julianDay - 2_451_545) / 36_525;

  const meanLongitude = normalizeDegrees(280.46646 + century * (36_000.76983 + century * 0.0003032));
  const meanAnomaly = toRadians(normalizeDegrees(357.52911 + century * (35_999.05029 - 0.0001537 * century)));
  const eccentricity = 0.016708634 - century * (0.000042037 + 0.0000001267 * century);
  const equationOfCenter =
    Math.sin(meanAnomaly) * (1.914602 - century * (0.004817 + 0.000014 * century)) +
    Math.sin(2 * meanAnomaly) * (0.019993 - 0.000101 * century) +
    Math.sin(3 * meanAnomaly) * 0.000289;
  const trueLongitude = meanLongitude + equationOfCenter;
  const omega = 125.04 - 1934.136 * century;
  const apparentLongitude = trueLongitude - 0.00569 - 0.00478 * Math.sin(toRadians(omega));
  const meanObliquitySeconds = 21.448 - century * (46.8150 + century * (0.00059 - century * 0.001813));
  const meanObliquity = 23 + (26 + meanObliquitySeconds / 60) / 60;
  const obliquity = toRadians(meanObliquity + 0.00256 * Math.cos(toRadians(omega)));
  const apparentLongitudeRadians = toRadians(apparentLongitude);
  const declination = Math.asin(Math.sin(obliquity) * Math.sin(apparentLongitudeRadians));

  const y = Math.tan(obliquity / 2) ** 2;
  const meanLongitudeRadians = toRadians(meanLongitude);
  const equationOfTime = 4 * (180 / Math.PI) * (
    y * Math.sin(2 * meanLongitudeRadians) -
    2 * eccentricity * Math.sin(meanAnomaly) +
    4 * eccentricity * y * Math.sin(meanAnomaly) * Math.cos(2 * meanLongitudeRadians) -
    0.5 * y * y * Math.sin(4 * meanLongitudeRadians) -
    1.25 * eccentricity * eccentricity * Math.sin(2 * meanAnomaly)
  );

  const utcMinutes = date.getUTCHours() * 60 + date.getUTCMinutes() + date.getUTCSeconds() / 60;
  const solarMinutes = ((utcMinutes + equationOfTime + 4 * longitudeDegrees) % 1440 + 1440) % 1440;
  let hourAngleDegrees = solarMinutes / 4 - 180;
  if (hourAngleDegrees < -180) hourAngleDegrees += 360;

  const latitude = toRadians(latitudeDegrees);
  const hourAngle = toRadians(hourAngleDegrees);
  const cosineZenith = Math.sin(latitude) * Math.sin(declination) +
    Math.cos(latitude) * Math.cos(declination) * Math.cos(hourAngle);
  const elevation = Math.asin(clamp(cosineZenith, -1, 1));
  const azimuth = (
    Math.atan2(
      Math.sin(hourAngle),
      Math.cos(hourAngle) * Math.sin(latitude) - Math.tan(declination) * Math.cos(latitude),
    ) + Math.PI + 2 * Math.PI
  ) % (2 * Math.PI);

  return { azimuth, elevation };
}
""",
        "solar position helper",
    )

    # App.tsx: request IDs prevent an old terrain response overriding a newer city teleport.
    app = replace_once(
        app,
        "  const droneStateRef = useRef<DroneState | null>(null);\n  const droneKeysRef = useRef<Set<string>>(new Set());",
        "  const droneStateRef = useRef<DroneState | null>(null);\n  const cityTeleportRequestIdRef = useRef(0);\n  const droneKeysRef = useRef<Set<string>>(new Set());",
        "city teleport request ref",
    )

    city_handler = """  const handleCityTeleport = useCallback((event: EclipseCatalogEvent, city: EclipseCityRow) => {
    const lat = Number(city.latitude);
    const lon = wrapLongitude(Number(city.longitude));
    if (!Number.isFinite(lat) || lat < -90 || lat > 90 || !Number.isFinite(lon)) {
      setMapNotice(`Cannot teleport to ${city.city}: the stored coordinates are invalid.`);
      return;
    }

    const currentViewer = viewerRef.current;
    const state = droneStateRef.current;
    if (!currentViewer || currentViewer.isDestroyed() || !state) {
      setMapNotice('The 3D simulator is not ready yet. Wait for the drone and globe to finish loading.');
      return;
    }

    // The city solver returns the local maximum as decimal UTC hours.
    const rawMaxUtcHour = Number.isFinite(city.max_utc_hour)
      ? city.max_utc_hour
      : event.hour_decimal_utc;
    const secondsOfDay = Math.round((((rawMaxUtcHour % 24) + 24) % 24) * 3600) % 86_400;
    const utcHour = Math.floor(secondsOfDay / 3600);
    const utcMinute = Math.floor((secondsOfDay % 3600) / 60);
    const utcSecond = secondsOfDay % 60;
    const eventDate = new Date(0);
    eventDate.setUTCFullYear(event.year, event.month - 1, event.day);
    eventDate.setUTCHours(utcHour, utcMinute, utcSecond, 0);

    currentViewer.clock.currentTime = JulianDate.fromDate(eventDate);
    currentViewer.clock.shouldAnimate = false;
    clockPlayingRef.current = false;
    setPlaying(false);
    if (event.year >= 1 && event.year <= 9999) {
      setDate(`${String(event.year).padStart(4, '0')}-${String(event.month).padStart(2, '0')}-${String(event.day).padStart(2, '0')}`);
    }
    setHour(String(utcHour));
    setMinute(String(utcMinute));

    const utcLabel = `${String(utcHour).padStart(2, '0')}:${String(utcMinute).padStart(2, '0')}:${String(utcSecond).padStart(2, '0')}`;
    const timeLabel = `${event.date_label} · ${utcLabel} UTC`;
    setSimulationTime(timeLabel);

    const groundFallback = Number.isFinite(city.altitude_m) ? city.altitude_m : 0;
    const retainedReferenceOffset = clamp(
      droneAltitudeOffsetRef.current,
      DRONE_MIN_REFERENCE_OFFSET_M,
      DRONE_MAX_REFERENCE_OFFSET_M,
    );
    const ticket = ++cityTeleportRequestIdRef.current;

    // Re-anchor the local camera frame at the selected city and stop all drift.
    cameraAnchorTransformRef.current = null;
    cameraAnchorInverseRef.current = null;
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;
    state.longitude = lon;
    state.latitude = lat;
    state.velocityEast = 0;
    state.velocityNorth = 0;
    state.velocityUp = 0;
    droneReferenceElevationRef.current = groundFallback;
    droneAltitudeOffsetRef.current = retainedReferenceOffset;
    state.altitude = groundFallback + retainedReferenceOffset;

    // Switch to the chase camera and aim it at the Sun at this city's local maximum.
    cameraModeRef.current = 'ground';
    setCameraMode('ground');
    if (event.kind === 'solar') {
      const sun = solarHorizontalPosition(eventDate, lat, lon);
      state.heading = sun.azimuth;
      state.pitch = clamp(
        sun.elevation - CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG),
        -1.15,
        1.15,
      );
    }

    const shownElevation = groundFallback.toFixed(1);
    setLatitude(lat.toFixed(5));
    setLongitude(lon.toFixed(5));
    setElevation(shownElevation);
    setResult(null);
    setLocalCircumstancesResult(null);
    setLocalCircumstancesOpen(false);
    setDroneTelemetry((current) => ({
      ...current,
      altitude: retainedReferenceOffset,
      absoluteAltitude: groundFallback + retainedReferenceOffset,
      speed: 0,
      verticalSpeed: 0,
      heading: (Math.round(CesiumMath.toDegrees(state.heading)) + 360) % 360,
      latitude: lat,
      longitude: lon,
    }));

    // Close the catalogue so the user immediately sees the 3D observation view.
    setEclipsePanelOpen(false);
    setEclipseCalculatorOpen(false);
    setMainMenuOpen(false);
    setMapNotice(`Teleported to ${city.city}, ${city.country}. Simulation set to local maximum at ${utcLabel} UTC; camera aimed at the Sun.`);

    currentViewer.entities.removeById('eclipse-observer');
    const provider = terrainProviderRef.current;
    if (provider) {
      void sampleGroundHeight(provider, lon, lat).then((groundHeight) => {
        const liveState = droneStateRef.current;
        if (
          ticket !== cityTeleportRequestIdRef.current ||
          viewerRef.current !== currentViewer ||
          currentViewer.isDestroyed() ||
          !liveState ||
          groundHeight === null
        ) return;
        if (Math.abs(liveState.longitude - lon) > 1e-9 || Math.abs(liveState.latitude - lat) > 1e-9) return;

        droneReferenceElevationRef.current = groundHeight;
        liveState.altitude = groundHeight + droneAltitudeOffsetRef.current;
        cameraAnchorTransformRef.current = null;
        cameraAnchorInverseRef.current = null;
        setElevation(groundFallback.toFixed(1));
        setDroneTelemetry((current) => ({
          ...current,
          absoluteAltitude: groundHeight + droneAltitudeOffsetRef.current,
        }));
        setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC · terrain ${groundHeight.toFixed(1)} m WGS84. Camera is aimed at the Sun.`);
        currentViewer.scene.requestRender();
      }).catch((sampleError) => {
        console.warn('[Drone] City teleport terrain refinement failed; using the city dataset elevation.', sampleError);
        if (ticket === cityTeleportRequestIdRef.current) {
          setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC. Terrain refinement unavailable; using the city elevation.`);
        }
      });
    } else {
      setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC. Detailed terrain is unavailable; using the city elevation.`);
    }
    currentViewer.scene.requestRender();
  }, []);

"""
    app = replace_once(
        app,
        "  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';",
        city_handler + "  const resultTitle = result?.eclipse_visible ? result.eclipse_type.toUpperCase() : 'NO LOCAL ECLIPSE';",
        "city teleport handler",
    )
    app = replace_once(
        app,
        "          onView={handleCatalogView}\n        />",
        "          onView={handleCatalogView}\n          onTeleportToCity={handleCityTeleport}\n        />",
        "App EclipseCatalog prop",
    )

    catalog = replace_once(
        catalog,
        "  onView: (event: EclipseCatalogEvent) => void;\n};",
        "  onView: (event: EclipseCatalogEvent) => void;\n  onTeleportToCity: (event: EclipseCatalogEvent, city: EclipseCityRow) => void;\n};",
        "catalog Props",
    )
    catalog = replace_once(
        catalog,
        "export function EclipseCatalog({ open, observer, onClose, onOpenCalculator, onView }: Props) {",
        "export function EclipseCatalog({ open, observer, onClose, onOpenCalculator, onView, onTeleportToCity }: Props) {",
        "catalog function parameters",
    )
    catalog = replace_once(
        catalog,
        "<th>MAX UTC</th><th>VISIBILITY</th>",
        "<th>MAX UTC</th><th>VISIBILITY</th><th>ACTION</th>",
        "city table header",
    )
    catalog = replace_once(
        catalog,
        """<td><span className={`city-visibility-badge ${row.total ? 'total' : row.central ? 'central' : 'partial'}`}>{row.total ? 'TOTAL' : row.central ? (kind === 'solar' ? 'CENTRAL' : 'PARTIAL') : kind === 'solar' ? 'PARTIAL' : 'MOON UP'}</span></td>
                          </tr>""",
        """<td><span className={`city-visibility-badge ${row.total ? 'total' : row.central ? 'central' : 'partial'}`}>{row.total ? 'TOTAL' : row.central ? (kind === 'solar' ? 'CENTRAL' : 'PARTIAL') : kind === 'solar' ? 'PARTIAL' : 'MOON UP'}</span></td>
                            <td className="city-action-cell">
                              <button
                                type="button"
                                className="city-teleport-button"
                                onClick={() => onTeleportToCity(selectedEvent!, row)}
                                title={`Teleport to ${row.city}, ${row.country} at its local eclipse maximum`}
                                aria-label={`Go to ${row.city}, ${row.country} and view the eclipse at ${formatUtcHour(row.max_utc_hour)} UTC`}
                              >
                                GO TO <span aria-hidden="true">↗</span>
                              </button>
                            </td>
                          </tr>""",
        "city table action button",
    )

    css += """

/* One-click city teleport from the eclipse visibility table. */
.catalog-city-table .city-action-cell {
  text-align: right;
}
.city-teleport-button {
  min-height: 25px;
  padding: 0 9px;
  border: 1px solid #385b72;
  border-radius: 3px;
  background: #1b3344;
  color: #d7ecf8;
  cursor: pointer;
  font: 800 8px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  letter-spacing: .06em;
  white-space: nowrap;
}
.city-teleport-button:hover {
  border-color: #59a4cf;
  background: #244b64;
  color: #fff;
}
.city-teleport-button:focus-visible {
  outline: 2px solid #62c6ed;
  outline-offset: 2px;
}
"""

    # All checks run before touching the local files.
    checks = [
        "EclipseCatalogEvent, EclipseCityRow" in app,
        "function solarHorizontalPosition(" in app,
        "const handleCityTeleport = useCallback(" in app,
        "onTeleportToCity={handleCityTeleport}" in app,
        "onTeleportToCity: (event: EclipseCatalogEvent, city: EclipseCityRow) => void;" in catalog,
        'className="city-teleport-button"' in catalog,
        "onTeleportToCity(selectedEvent!, row)" in catalog,
        ".city-teleport-button" in css,
    ]
    if not all(checks):
        raise RuntimeError("One or more source validation checks failed. No files have been modified.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = Path.home() / ".eclipse-simulator-backups" / stamp
    files = [
        (app_path, app),
        (catalog_path, catalog),
        (css_path, css),
    ]

    for path, _content in files:
        relative = path.relative_to(web_root)
        backup_path = backup_root / relative
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup_path)

    for path, content in files:
        path.write_text(content, encoding="utf-8")

    print("City teleport feature installed successfully.")
    print(f"Project frontend: {web_root}")
    print(f"Backups: {backup_root}")
    print("Changed files:")
    for path, _content in files:
        print(f"  - {path.relative_to(web_root)}")
    print()
    print("Next: run `npm run build` in the frontend directory, then commit and push.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
