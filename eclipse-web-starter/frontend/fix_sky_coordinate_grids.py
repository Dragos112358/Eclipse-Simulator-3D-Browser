#!/usr/bin/env python3
"""Install camera-centred Stellarium-style horizontal/equatorial sky grids.

Place this file in eclipse-web-starter/frontend/ and run:
    python fix_sky_coordinate_grids.py

The installer modifies only src/App.tsx and creates src/sky-grid.ts.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

APP_MARKER = "SKY_COORDINATE_GRIDS_STELLARIUM_V1"
MODULE_MARKER = "SKY_COORDINATE_GRIDS_MODULE_V1"

SKY_GRID_TS = r'''// SKY_COORDINATE_GRIDS_MODULE_V1
// Camera-centred 50 km sky-coordinate reference shell.
// Horizontal grid: local azimuth/altitude (ENU).
// Equatorial grid: right ascension/declination, rotated by local apparent sidereal time.

import {
  ArcType,
  CallbackPositionProperty,
  CallbackProperty,
  Cartesian2,
  Cartesian3,
  Cartographic,
  Color,
  Ellipsoid,
  HorizontalOrigin,
  JulianDate,
  LabelStyle,
  VerticalOrigin,
  type Entity,
  type Viewer,
} from 'cesium';

export const SKY_GRID_SHELL_RADIUS_M = 50_000;

// A direction expressed in either local horizontal or equatorial coordinates.
type GridCoordinate =
  | { system: 'horizontal'; azimuthRad: number; altitudeRad: number }
  | { system: 'equatorial'; rightAscensionRad: number; declinationRad: number };

type GridGroup = 'azimuthal' | 'equatorial';

type GridLine = {
  group: GridGroup;
  coordinates: GridCoordinate[];
  positions: Cartesian3[];
  entity: Entity;
};

type GridLabel = {
  group: GridGroup;
  coordinate: GridCoordinate;
  position: Cartesian3;
  entity: Entity;
};

const DEG = Math.PI / 180;
const HOUR = Math.PI / 12;

function horizontal(azimuthDegrees: number, altitudeDegrees: number): GridCoordinate {
  return {
    system: 'horizontal',
    azimuthRad: azimuthDegrees * DEG,
    altitudeRad: altitudeDegrees * DEG,
  };
}

function equatorial(rightAscensionHours: number, declinationDegrees: number): GridCoordinate {
  return {
    system: 'equatorial',
    rightAscensionRad: rightAscensionHours * HOUR,
    declinationRad: declinationDegrees * DEG,
  };
}

function sampleRange(start: number, end: number, step: number): number[] {
  const values: number[] = [];
  for (let value = start; value < end - 1e-8; value += step) values.push(value);
  values.push(end);
  return values;
}

/** Greenwich apparent sidereal angle, in radians, at the simulated UTC time.
 * GMST uses the IAU polynomial; the leading nutation terms add the equation of
equinoxes so RA labels track the apparent equatorial frame to visual accuracy.
 */
function greenwichApparentSiderealRadians(time: JulianDate): number {
  const date = JulianDate.toDate(time);
  const jd = date.getTime() / 86_400_000 + 2_440_587.5;
  const days = jd - 2_451_545.0;
  const centuries = days / 36_525.0;

  const gmstDegrees = 280.46061837
    + 360.98564736629 * days
    + 0.000387933 * centuries * centuries
    - (centuries * centuries * centuries) / 38_710_000.0;

  // Four-term nutation approximation (arcseconds), sufficient for a sky-grid overlay.
  const radians = (degrees: number) => degrees * DEG;
  const meanSunLongitude = radians(280.4665 + 36_000.7698 * centuries);
  const meanMoonLongitude = radians(218.3165 + 481_267.8813 * centuries);
  const ascendingNode = radians(125.04452 - 1_934.136261 * centuries);
  const deltaPsiArcsec = -17.20 * Math.sin(ascendingNode)
    - 1.32 * Math.sin(2 * meanSunLongitude)
    - 0.23 * Math.sin(2 * meanMoonLongitude)
    + 0.21 * Math.sin(2 * ascendingNode);
  const meanObliquityDegrees = 23.0
    + (26.0 + (21.448 - 46.8150 * centuries - 0.00059 * centuries ** 2
      + 0.001813 * centuries ** 3) / 60.0) / 60.0;
  const equationOfEquinoxesDegrees = (deltaPsiArcsec / 3_600.0)
    * Math.cos(radians(meanObliquityDegrees));
  const apparentDegrees = gmstDegrees + equationOfEquinoxesDegrees;
  return ((apparentDegrees % 360.0) + 360.0) % 360.0 * DEG;
}

export class SkyGridOverlay {
  private readonly viewer: Viewer;
  private readonly lines: GridLine[] = [];
  private readonly labels: GridLabel[] = [];
  private readonly entities: Entity[] = [];
  private azimuthalVisible = false;
  private equatorialVisible = false;
  private destroyed = false;

  // Camera-centred local tangent frame, refreshed once per Cesium preUpdate.
  private origin = new Cartesian3();
  private east = new Cartesian3(0, 1, 0);
  private north = new Cartesian3(0, 0, 1);
  private up = new Cartesian3(1, 0, 0);
  private latitudeRadians = 0;
  private longitudeRadians = 0;
  private localSiderealRadians = 0;

  private readonly onPreUpdate = (_scene: unknown, time: JulianDate) => {
    this.update(time);
  };

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.createAzimuthalGrid();
    this.createEquatorialGrid();
    this.viewer.scene.preUpdate.addEventListener(this.onPreUpdate);
  }

  setAzimuthalVisible(visible: boolean): void {
    this.azimuthalVisible = visible;
    for (const line of this.lines) {
      if (line.group === 'azimuthal') line.entity.show = visible;
    }
    for (const label of this.labels) {
      if (label.group === 'azimuthal') label.entity.show = visible;
    }
    this.requestRender();
  }

  setEquatorialVisible(visible: boolean): void {
    this.equatorialVisible = visible;
    for (const line of this.lines) {
      if (line.group === 'equatorial') line.entity.show = visible;
    }
    for (const label of this.labels) {
      if (label.group === 'equatorial') label.entity.show = visible;
    }
    this.requestRender();
  }

  isVisible(): boolean {
    return this.azimuthalVisible || this.equatorialVisible;
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.preUpdate.removeEventListener(this.onPreUpdate);
      for (const entity of this.entities) this.viewer.entities.remove(entity);
    }
    this.lines.length = 0;
    this.labels.length = 0;
    this.entities.length = 0;
  }

  private requestRender(): void {
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  private addLine(group: GridGroup, coordinates: GridCoordinate[], color: Color, width = 1): void {
    const positions: Cartesian3[] = [];
    const entity = this.viewer.entities.add({
      id: `sky-grid-${group}-line-${this.lines.length}`,
      show: false,
      polyline: {
        positions: new CallbackProperty(() => positions, false),
        width,
        material: color,
        arcType: ArcType.NONE,
      },
    });
    this.lines.push({ group, coordinates, positions, entity });
    this.entities.push(entity);
  }

  private addLabel(group: GridGroup, text: string, coordinate: GridCoordinate, color: Color): void {
    const position = new Cartesian3();
    const entity = this.viewer.entities.add({
      id: `sky-grid-${group}-label-${this.labels.length}`,
      show: false,
      position: new CallbackPositionProperty(() => position, false),
      label: {
        text,
        font: 'bold 12px sans-serif',
        style: LabelStyle.FILL_AND_OUTLINE,
        fillColor: color,
        outlineColor: Color.BLACK.withAlpha(0.92),
        outlineWidth: 3,
        showBackground: true,
        backgroundColor: Color.BLACK.withAlpha(0.26),
        backgroundPadding: new Cartesian2(4, 2),
        horizontalOrigin: HorizontalOrigin.CENTER,
        verticalOrigin: VerticalOrigin.CENTER,
        pixelOffset: new Cartesian2(0, -2),
        // Keep normal depth testing enabled: the Earth must occlude the far-side grid.
      },
    });
    this.labels.push({ group, coordinate, position, entity });
    this.entities.push(entity);
  }

  private createAzimuthalGrid(): void {
    const ringColor = Color.fromCssColorString('#8be8f2').withAlpha(0.34);
    const meridianColor = Color.fromCssColorString('#65ddeb').withAlpha(0.56);
    const horizonColor = Color.fromCssColorString('#c4f6fb').withAlpha(0.78);

    // Altitude parallels, every 10 degrees from the horizon to 80 degrees.
    for (const altitude of [0, 10, 20, 30, 40, 50, 60, 70, 80]) {
      const color = altitude === 0 ? horizonColor : ringColor;
      const points = sampleRange(0, 360, 5).map((azimuth) => horizontal(azimuth, altitude));
      this.addLine('azimuthal', points, color, altitude === 0 ? 1.8 : 1.0);
    }

    // Vertical azimuth circles, every 30 degrees.
    for (const azimuth of sampleRange(0, 330, 30)) {
      const points = sampleRange(0, 90, 2.5).map((altitude) => horizontal(azimuth, altitude));
      this.addLine('azimuthal', points, meridianColor, azimuth % 90 === 0 ? 1.5 : 1.0);
    }

    const directions = [
      ['N 000°', 0], ['NE 045°', 45], ['E 090°', 90], ['SE 135°', 135],
      ['S 180°', 180], ['SW 225°', 225], ['W 270°', 270], ['NW 315°', 315],
    ] as const;
    const labelColor = Color.fromCssColorString('#c7f7ff');
    for (const [text, azimuth] of directions) {
      this.addLabel('azimuthal', text, horizontal(azimuth, 2), labelColor);
    }
    for (const altitude of [10, 20, 30, 40, 50, 60, 70]) {
      this.addLabel(
        'azimuthal',
        `${altitude}°`,
        horizontal(270, altitude),
        Color.fromCssColorString('#9feef5'),
      );
    }
  }

  private createEquatorialGrid(): void {
    const parallelColor = Color.fromCssColorString('#ffd99b').withAlpha(0.37);
    const meridianColor = Color.fromCssColorString('#ffc979').withAlpha(0.56);
    const equatorColor = Color.fromCssColorString('#fff0c7').withAlpha(0.78);

    // Declination parallels, every 15 degrees; the equator is emphasized.
    for (const declination of [-75, -60, -45, -30, -15, 0, 15, 30, 45, 60, 75]) {
      const color = declination === 0 ? equatorColor : parallelColor;
      const points = sampleRange(0, 24, 1 / 3).map((ra) => equatorial(ra, declination));
      this.addLine('equatorial', points, color, declination === 0 ? 1.8 : 1.0);
    }

    // Right-ascension semicircles every two hours.
    for (const ra of sampleRange(0, 22, 2)) {
      const points = sampleRange(-85, 85, 2.5).map((declination) => equatorial(ra, declination));
      this.addLine('equatorial', points, meridianColor, ra % 6 === 0 ? 1.5 : 1.0);
    }

    const raLabelColor = Color.fromCssColorString('#ffdfa8');
    for (const ra of sampleRange(0, 22, 2)) {
      this.addLabel('equatorial', `${String(ra).padStart(2, '0')}h`, equatorial(ra, 0), raLabelColor);
    }
    const decLabelColor = Color.fromCssColorString('#ffe9c2');
    for (const declination of [-60, -45, -30, -15, 15, 30, 45, 60]) {
      const prefix = declination > 0 ? '+' : '−';
      this.addLabel(
        'equatorial',
        `${prefix}${Math.abs(declination)}°`,
        equatorial(18, declination),
        decLabelColor,
      );
    }
  }

  private update(time: JulianDate): void {
    if (this.destroyed || !this.isVisible() || this.viewer.isDestroyed()) return;

    const cameraPosition = this.viewer.camera.positionWC;
    const cartographic = Cartographic.fromCartesian(cameraPosition, Ellipsoid.WGS84);
    if (!cartographic || !Number.isFinite(cartographic.latitude) || !Number.isFinite(cartographic.longitude)) return;

    Cartesian3.clone(cameraPosition, this.origin);
    this.latitudeRadians = cartographic.latitude;
    this.longitudeRadians = cartographic.longitude;

    const sinLat = Math.sin(this.latitudeRadians);
    const cosLat = Math.cos(this.latitudeRadians);
    const sinLon = Math.sin(this.longitudeRadians);
    const cosLon = Math.cos(this.longitudeRadians);

    // WGS84 geodetic East/North/Up basis at the current camera subpoint.
    this.east.x = -sinLon; this.east.y = cosLon; this.east.z = 0;
    this.north.x = -sinLat * cosLon; this.north.y = -sinLat * sinLon; this.north.z = cosLat;
    this.up.x = cosLat * cosLon; this.up.y = cosLat * sinLon; this.up.z = sinLat;

    this.localSiderealRadians = greenwichApparentSiderealRadians(time) + this.longitudeRadians;

    for (const line of this.lines) {
      const enabled = line.group === 'azimuthal' ? this.azimuthalVisible : this.equatorialVisible;
      if (!enabled) {
        line.positions.length = 0;
        continue;
      }
      for (let index = 0; index < line.coordinates.length; index += 1) {
        const direction = this.toLocalDirection(line.coordinates[index]);
        const target = line.positions[index] ?? (line.positions[index] = new Cartesian3());
        const distance = SKY_GRID_SHELL_RADIUS_M;
        target.x = this.origin.x + distance * (
          this.east.x * direction[0] + this.north.x * direction[1] + this.up.x * direction[2]
        );
        target.y = this.origin.y + distance * (
          this.east.y * direction[0] + this.north.y * direction[1] + this.up.y * direction[2]
        );
        target.z = this.origin.z + distance * (
          this.east.z * direction[0] + this.north.z * direction[1] + this.up.z * direction[2]
        );
      }
      line.positions.length = line.coordinates.length;
    }

    for (const label of this.labels) {
      const enabled = label.group === 'azimuthal' ? this.azimuthalVisible : this.equatorialVisible;
      if (!enabled) continue;
      const direction = this.toLocalDirection(label.coordinate);
      const distance = SKY_GRID_SHELL_RADIUS_M;
      label.position.x = this.origin.x + distance * (
        this.east.x * direction[0] + this.north.x * direction[1] + this.up.x * direction[2]
      );
      label.position.y = this.origin.y + distance * (
        this.east.y * direction[0] + this.north.y * direction[1] + this.up.y * direction[2]
      );
      label.position.z = this.origin.z + distance * (
        this.east.z * direction[0] + this.north.z * direction[1] + this.up.z * direction[2]
      );
    }
  }

  private toLocalDirection(coordinate: GridCoordinate): [number, number, number] {
    if (coordinate.system === 'horizontal') {
      const cosAltitude = Math.cos(coordinate.altitudeRad);
      return [
        cosAltitude * Math.sin(coordinate.azimuthRad),
        cosAltitude * Math.cos(coordinate.azimuthRad),
        Math.sin(coordinate.altitudeRad),
      ];
    }

    // Equatorial -> local ENU using hour angle H = local apparent sidereal time - RA.
    const hourAngle = this.localSiderealRadians - coordinate.rightAscensionRad;
    const sinDec = Math.sin(coordinate.declinationRad);
    const cosDec = Math.cos(coordinate.declinationRad);
    const sinLat = Math.sin(this.latitudeRadians);
    const cosLat = Math.cos(this.latitudeRadians);
    return [
      -cosDec * Math.sin(hourAngle),
      sinDec * cosLat - cosDec * sinLat * Math.cos(hourAngle),
      sinDec * sinLat + cosDec * cosLat * Math.cos(hourAngle),
    ];
  }
}
'''


def replace_once(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{description}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def main() -> int:
    frontend = Path(__file__).resolve().parent
    src = frontend / "src"
    app_path = src / "App.tsx"
    module_path = src / "sky-grid.ts"
    if not app_path.is_file():
        print("ERROR: src/App.tsx not found. Put this installer inside eclipse-web-starter/frontend/.", file=sys.stderr)
        return 2

    app = app_path.read_text(encoding="utf-8")
    module_exists = module_path.exists()
    if APP_MARKER in app:
        if not module_exists or MODULE_MARKER not in module_path.read_text(encoding="utf-8"):
            print("ERROR: App.tsx has the sky-grid marker, but src/sky-grid.ts is missing or does not match.", file=sys.stderr)
            return 3
        print("Sky coordinate grids are already installed. No files changed.")
        return 0

    if module_exists:
        existing_module = module_path.read_text(encoding="utf-8")
        if MODULE_MARKER not in existing_module:
            print("ERROR: src/sky-grid.ts already exists and is not this installer's module. Nothing was overwritten.", file=sys.stderr)
            return 4

    original_app = app
    app = replace_once(
        app,
        "import { SolarEclipseShadowCones } from './solar-eclipse-cones';\n",
        "import { SolarEclipseShadowCones } from './solar-eclipse-cones';\n"
        "import { SkyGridOverlay, SKY_GRID_SHELL_RADIUS_M } from './sky-grid';\n",
        "Import SkyGridOverlay",
    )

    app = replace_once(
        app,
        "  const [showUmbraCone, setShowUmbraCone] = useState(false);\n"
        "  const [showPenumbraCone, setShowPenumbraCone] = useState(false);\n",
        "  const [showUmbraCone, setShowUmbraCone] = useState(false);\n"
        "  const [showPenumbraCone, setShowPenumbraCone] = useState(false);\n"
        "  // SKY_COORDINATE_GRIDS_STELLARIUM_V1\n"
        "  const [showAzimuthalSkyGrid, setShowAzimuthalSkyGrid] = useState(false);\n"
        "  const [showEquatorialSkyGrid, setShowEquatorialSkyGrid] = useState(false);\n"
        "  const showAzimuthalSkyGridRef = useRef(false);\n"
        "  const showEquatorialSkyGridRef = useRef(false);\n"
        "  const skyGridOverlayRef = useRef<SkyGridOverlay | null>(null);\n",
        "Add grid state and manager ref",
    )

    app = replace_once(
        app,
        "      onDronePreUpdate = stepDrone;\n"
        "      viewer.scene.preUpdate.addEventListener(stepDrone);\n",
        "      onDronePreUpdate = stepDrone;\n"
        "      viewer.scene.preUpdate.addEventListener(stepDrone);\n"
        "\n"
        "      // SKY_COORDINATE_GRIDS_STELLARIUM_V1: create after the drone update so\n"
        "      // each frame uses the camera pose that was just written by stepDrone.\n"
        "      skyGridOverlayRef.current = new SkyGridOverlay(viewer);\n"
        "      skyGridOverlayRef.current.setAzimuthalVisible(showAzimuthalSkyGridRef.current);\n"
        "      skyGridOverlayRef.current.setEquatorialVisible(showEquatorialSkyGridRef.current);\n",
        "Attach dynamic sky grid to Cesium scene",
    )

    app = replace_once(
        app,
        "        const farPlane = (showUmbraConeRef.current || showPenumbraConeRef.current)\n"
        "          ? Math.max(baseFarPlane, 450_000_000)\n"
        "          : baseFarPlane;\n",
        "        const skyGridVisible = skyGridOverlayRef.current?.isVisible() ?? false;\n"
        "        const farPlane = (showUmbraConeRef.current || showPenumbraConeRef.current)\n"
        "          ? Math.max(baseFarPlane, 450_000_000)\n"
        "          : skyGridVisible\n"
        "            ? Math.max(baseFarPlane, SKY_GRID_SHELL_RADIUS_M * 1.25)\n"
        "            : baseFarPlane;\n",
        "Extend Cesium far plane for 50 km grid shell",
    )

    app = replace_once(
        app,
        "      solarEclipseShadowRef.current?.destroy();\n"
        "      solarEclipseShadowRef.current = null;\n",
        "      solarEclipseShadowRef.current?.destroy();\n"
        "      solarEclipseShadowRef.current = null;\n"
        "      skyGridOverlayRef.current?.destroy();\n"
        "      skyGridOverlayRef.current = null;\n",
        "Destroy sky-grid entities and scene listener",
    )

    app = replace_once(
        app,
        "          <div className=\"astronomical-telemetry-rule\" />\n"
        "          <div className=\"solar-shadow-section-title\">SOLAR ECLIPSE SHADOW VOLUMES</div>\n",
        "          <div className=\"astronomical-telemetry-rule\" />\n"
        "          <div className=\"solar-shadow-section-title\">SKY COORDINATE GRIDS · 50 KM CAMERA SHELL</div>\n"
        "          <label className=\"solar-shadow-toggle\">\n"
        "            <span className=\"solar-shadow-copy\">\n"
        "              <strong>Sky Grid (Azimuthal)</strong>\n"
        "              <small>Local horizon · azimuth and altitude · N / NE / E / SE / S / SW / W / NW.</small>\n"
        "            </span>\n"
        "            <input\n"
        "              type=\"checkbox\"\n"
        "              checked={showAzimuthalSkyGrid}\n"
        "              onChange={(event) => {\n"
        "                const enabled = event.target.checked;\n"
        "                showAzimuthalSkyGridRef.current = enabled;\n"
        "                setShowAzimuthalSkyGrid(enabled);\n"
        "                skyGridOverlayRef.current?.setAzimuthalVisible(enabled);\n"
        "              }}\n"
        "            />\n"
        "          </label>\n"
        "          <label className=\"solar-shadow-toggle\">\n"
        "            <span className=\"solar-shadow-copy\">\n"
        "              <strong>Sky Grid (Equatorial Z)</strong>\n"
        "              <small>Right ascension and declination · 2-hour RA lines · 15° declination circles.</small>\n"
        "            </span>\n"
        "            <input\n"
        "              type=\"checkbox\"\n"
        "              checked={showEquatorialSkyGrid}\n"
        "              onChange={(event) => {\n"
        "                const enabled = event.target.checked;\n"
        "                showEquatorialSkyGridRef.current = enabled;\n"
        "                setShowEquatorialSkyGrid(enabled);\n"
        "                skyGridOverlayRef.current?.setEquatorialVisible(enabled);\n"
        "              }}\n"
        "            />\n"
        "          </label>\n"
        "          <div className=\"solar-shadow-note\">\n"
        "            Both grids are drawn on a 50 km spherical shell centred on the live camera. The Earth occludes the far side;\n"
        "            the azimuthal grid follows local ENU north and horizon, while Equatorial Z follows simulated UTC and local apparent sidereal time.\n"
        "          </div>\n"
        "          <div className=\"solar-shadow-section-title\">SOLAR ECLIPSE SHADOW VOLUMES</div>\n",
        "Add both sky-grid toggles to Overlays & Visuals",
    )

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = app_path.with_name(f"App.tsx.backup-sky-grids-{timestamp}")
    shutil.copy2(app_path, backup_path)

    if module_exists:
        module_backup = module_path.with_name(f"sky-grid.ts.backup-sky-grids-{timestamp}")
        shutil.copy2(module_path, module_backup)
    else:
        module_backup = None

    try:
        module_path.write_text(SKY_GRID_TS, encoding="utf-8", newline="\n")
        app_path.write_text(app, encoding="utf-8", newline="\n")
    except Exception:
        app_path.write_text(original_app, encoding="utf-8", newline="\n")
        if module_backup is None:
            module_path.unlink(missing_ok=True)
        else:
            shutil.copy2(module_backup, module_path)
        raise

    # Post-install structural checks; these catch partial or malformed replacements.
    installed_app = app_path.read_text(encoding="utf-8")
    installed_module = module_path.read_text(encoding="utf-8")
    checks = {
        "App marker": APP_MARKER in installed_app,
        "Azimuthal toggle": "checked={showAzimuthalSkyGrid}" in installed_app,
        "Equatorial toggle": "checked={showEquatorialSkyGrid}" in installed_app,
        "Far plane extension": "SKY_GRID_SHELL_RADIUS_M * 1.25" in installed_app,
        "PreUpdate scene listener": "this.viewer.scene.preUpdate.addEventListener(this.onPreUpdate)" in installed_module,
        "50 km shell": "SKY_GRID_SHELL_RADIUS_M = 50_000" in installed_module,
        "RA/Dec conversion": "local apparent sidereal time - RA" in installed_module,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        print("ERROR: post-install validation failed: " + ", ".join(failed), file=sys.stderr)
        print(f"Backup: {backup_path}", file=sys.stderr)
        return 5

    print("Sky coordinate grids installed successfully.")
    print(f"Updated: {app_path}")
    print(f"Created: {module_path}")
    print(f"Backup: {backup_path}")
    print("Grid shell: 50,000 m from current Cesium camera position")
    print("Overlays: Sky Grid (Azimuthal) and Sky Grid (Equatorial Z)")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
