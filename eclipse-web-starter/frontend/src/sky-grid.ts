// SKY_COORDINATE_GRIDS_MODULE_V1
// SKY_COORDINATE_GRIDS_REFINEMENT_V2 · lighter strokes and exact zenith/celestial-pole joins.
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
    // REFINED_STROKE_WEIGHT_V2: lower opacity keeps the grid readable without dominating terrain/sky.
    const ringColor = Color.fromCssColorString('#8be8f2').withAlpha(0.20);
    const meridianColor = Color.fromCssColorString('#65ddeb').withAlpha(0.32);
    const horizonColor = Color.fromCssColorString('#c4f6fb').withAlpha(0.48);

    // Altitude parallels, every 10 degrees from the horizon to 80 degrees.
    for (const altitude of [0, 10, 20, 30, 40, 50, 60, 70, 80]) {
      const color = altitude === 0 ? horizonColor : ringColor;
      const points = sampleRange(0, 360, 5).map((azimuth) => horizontal(azimuth, altitude));
      this.addLine('azimuthal', points, color, altitude === 0 ? 1.15 : 0.85);
    }

    // Vertical azimuth circles, every 30 degrees.
    for (const azimuth of sampleRange(0, 330, 30)) {
      const points = sampleRange(0, 90, 2.5).map((altitude) => horizontal(azimuth, altitude));
      this.addLine('azimuthal', points, meridianColor, azimuth % 90 === 0 ? 1.05 : 0.85);
    }

    const directions = [
      ['N 000°', 0], ['NE 045°', 45], ['E 090°', 90], ['SE 135°', 135],
      ['S 180°', 180], ['SW 225°', 225], ['W 270°', 270], ['NW 315°', 315],
    ] as const;
    const labelColor = Color.fromCssColorString('#c7f7ff');
    this.addLabel('azimuthal', 'ZENITH · 90°', horizontal(0, 90), labelColor);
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
    // Softer warm equatorial reference lines, visually distinct from the horizontal grid.
    const parallelColor = Color.fromCssColorString('#ffd99b').withAlpha(0.19);
    const meridianColor = Color.fromCssColorString('#ffc979').withAlpha(0.31);
    const equatorColor = Color.fromCssColorString('#fff0c7').withAlpha(0.48);

    // Declination parallels, every 15 degrees; the equator is emphasized.
    for (const declination of [-75, -60, -45, -30, -15, 0, 15, 30, 45, 60, 75]) {
      const color = declination === 0 ? equatorColor : parallelColor;
      const points = sampleRange(0, 24, 1 / 3).map((ra) => equatorial(ra, declination));
      this.addLine('equatorial', points, color, declination === 0 ? 1.1 : 0.85);
    }

    // Right-ascension semicircles every two hours.
    for (const ra of sampleRange(0, 22, 2)) {
      // Reach both celestial poles. All RA meridians now meet precisely at Dec +/-90°.
      const points = sampleRange(-90, 90, 2.5).map((declination) => equatorial(ra, declination));
      this.addLine('equatorial', points, meridianColor, ra % 6 === 0 ? 1.05 : 0.85);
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
      // Azimuth is undefined at zenith. Snap every azimuthal meridian to
      // exactly the same unit vector so the lines visibly join, not nearly join.
      if (Math.abs(coordinate.altitudeRad - Math.PI / 2) < 1e-10) return [0, 0, 1];
      const cosAltitude = Math.cos(coordinate.altitudeRad);
      return [
        cosAltitude * Math.sin(coordinate.azimuthRad),
        cosAltitude * Math.cos(coordinate.azimuthRad),
        Math.sin(coordinate.altitudeRad),
      ];
    }

    // Equatorial -> local ENU using hour angle H = local apparent sidereal time - RA.
    // At Dec +/-90°, RA is undefined: snap every meridian to the same exact
    // celestial-pole direction to close the polar intersections cleanly.
    if (Math.abs(Math.abs(coordinate.declinationRad) - Math.PI / 2) < 1e-10) {
      const poleSign = coordinate.declinationRad >= 0 ? 1 : -1;
      return [0, poleSign * Math.cos(this.latitudeRadians), poleSign * Math.sin(this.latitudeRadians)];
    }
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
