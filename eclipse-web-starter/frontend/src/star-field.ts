// STELLAR_CATALOG_OVERLAY_V1
// User star catalogue (RA/Dec J2000) + camera-centred sky shell and constellation figures.
import {
  Cartesian2,
  Cartesian3,
  Cartographic,
  Color,
  Ellipsoid,
  JulianDate,
  LabelCollection,
  LabelStyle,
  Material,
  PointPrimitiveCollection,
  PolylineCollection,
  SceneTransforms,
  HorizontalOrigin,
  VerticalOrigin,
  type Label,
  type PointPrimitive,
  type Polyline,
  type Viewer,
} from 'cesium';

export const STAR_FIELD_SHELL_RADIUS_M = 50_000;
export const STAR_EXTRA_STORAGE_KEY = 'eclipse-simulator-extra-stars-v1';
export const CONSTELLATION_EXTRA_STORAGE_KEY = 'eclipse-simulator-extra-constellations-v1';

export type StarCatalogEntry = {
  name: string;
  raHours: number;
  decDegrees: number;
  magnitude: number;
  colorIndex: number;
};

export type StarConstellationSegment = {
  a: string;
  b: string;
  groupId: string;
};

export type StarConstellationGroup = {
  id: string;
  name: string;
  raHours?: number;
  decDegrees?: number;
};

export type StarCatalogStats = {
  stars: number;
  segments: number;
  groups: number;
};

const DEG = Math.PI / 180;
const HOUR = Math.PI / 12;
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
const normalizeHeader = (value: string) => value.toLowerCase().replace(/[^a-z0-9]/g, '');

function splitCsvRow(line: string): string[] {
  const fields: string[] = [];
  let value = '';
  let quoted = false;
  for (let i = 0; i < line.length; i += 1) {
    const character = line[i];
    if (character === '"') {
      if (quoted && line[i + 1] === '"') {
        value += '"';
        i += 1;
      } else {
        quoted = !quoted;
      }
    } else if (character === ',' && !quoted) {
      fields.push(value.trim());
      value = '';
    } else {
      value += character;
    }
  }
  fields.push(value.trim());
  return fields;
}

function csvRows(text: string): { headers: string[]; rows: string[][] } {
  const lines = text.replace(/^\uFEFF/, '').split(/\r?\n/).filter((line) => line.trim().length > 0);
  if (lines.length < 2) throw new Error('CSV must contain a header and at least one data row.');
  return { headers: splitCsvRow(lines[0]).map(normalizeHeader), rows: lines.slice(1).map(splitCsvRow) };
}

function findColumn(headers: string[], aliases: string[]): number {
  for (const alias of aliases) {
    const index = headers.indexOf(normalizeHeader(alias));
    if (index >= 0) return index;
  }
  return -1;
}

export function parseStarCatalogCsv(text: string): StarCatalogEntry[] {
  const { headers, rows } = csvRows(text);
  const nameIndex = findColumn(headers, ['Name', 'StarName', 'Designation']);
  const raIndex = findColumn(headers, ['RA', 'RightAscension', 'RAHours']);
  const decIndex = findColumn(headers, ['Dec', 'Declination', 'DEC']);
  const magnitudeIndex = findColumn(headers, ['Mag', 'Magnitude', 'VisualMagnitude']);
  const bvColumnIndex = findColumn(headers, ['ColorIndex', 'B-V', 'BV']);
  if (nameIndex < 0 || raIndex < 0 || decIndex < 0) {
    throw new Error('Star CSV needs Name, RA and Dec columns (RA in hours or degrees).');
  }

  const parsed: StarCatalogEntry[] = [];
  let largestRa = 0;
  for (const row of rows) {
    const name = (row[nameIndex] ?? '').trim();
    const ra = Number(row[raIndex]);
    const dec = Number(row[decIndex]);
    const magnitude = magnitudeIndex >= 0 ? Number(row[magnitudeIndex]) : 5.0;
    const colorIndex = bvColumnIndex >= 0 ? Number(row[bvColumnIndex]) : 0.65;
    if (!name || name.toLowerCase() === 'sol') continue;
    if (![ra, dec, magnitude, colorIndex].every(Number.isFinite) || Math.abs(dec) > 90) continue;
    largestRa = Math.max(largestRa, Math.abs(ra));
    parsed.push({ name, raHours: ra, decDegrees: dec, magnitude, colorIndex });
  }
  const raIsDegrees = largestRa > 24.0;
  const byName = new Map<string, StarCatalogEntry>();
  for (const star of parsed) {
    const raHours = ((raIsDegrees ? star.raHours / 15.0 : star.raHours) % 24.0 + 24.0) % 24.0;
    const entry = { ...star, raHours };
    const previous = byName.get(entry.name);
    if (!previous || entry.magnitude < previous.magnitude) byName.set(entry.name, entry);
  }
  return [...byName.values()];
}

export function parseConstellationCsv(
  text: string,
  knownStarNames: ReadonlySet<string>,
): { segments: StarConstellationSegment[]; groups: StarConstellationGroup[]; unresolved: number } {
  const { headers, rows } = csvRows(text);
  const aIndex = findColumn(headers, ['StarA_Name', 'StarA', 'From', 'Source', 'StartStar']);
  const bIndex = findColumn(headers, ['StarB_Name', 'StarB', 'To', 'Target', 'EndStar']);
  if (aIndex < 0 || bIndex < 0) throw new Error('Constellation CSV needs StarA_Name and StarB_Name columns.');
  let groupIndex = findColumn(headers, ['ConstellationName', 'Constellation', 'GroupName', 'Group']);
  if (groupIndex < 0) {
    const nameIndex = findColumn(headers, ['Name']);
    if (nameIndex >= 0 && rows.some((row) => (row[nameIndex] ?? '').trim() && !/^\d+$/.test((row[nameIndex] ?? '').trim()))) {
      groupIndex = nameIndex;
    }
  }

  const validRows: Array<{ a: string; b: string; explicitGroup: string }> = [];
  let unresolved = 0;
  for (const row of rows) {
    const a = (row[aIndex] ?? '').trim();
    const b = (row[bIndex] ?? '').trim();
    if (!a || !b || !knownStarNames.has(a) || !knownStarNames.has(b) || a === b) {
      unresolved += 1;
      continue;
    }
    validRows.push({ a, b, explicitGroup: groupIndex >= 0 ? (row[groupIndex] ?? '').trim() : '' });
  }

  const hasExplicitGroups = validRows.some((row) => row.explicitGroup.length > 0);
  if (hasExplicitGroups) {
    const groupNames = [...new Set(validRows.map((row) => row.explicitGroup).filter(Boolean))];
    const groups = groupNames.map((name, index) => ({ id: `custom-constellation-${index + 1}`, name }));
    const idByName = new Map(groups.map((group) => [group.name, group.id]));
    return {
      groups,
      segments: validRows.map((row, index) => ({
        a: row.a, b: row.b,
        groupId: idByName.get(row.explicitGroup) ?? `custom-unlabelled-${index + 1}`,
      })),
      unresolved,
    };
  }

  // When the CSV contains only edge pairs (as the supplied file does), group the
  // imported line network by connected components instead of making one group per row.
  const parent = new Map<string, string>();
  const find = (value: string): string => {
    const current = parent.get(value) ?? value;
    if (current === value) return value;
    const root = find(current);
    parent.set(value, root);
    return root;
  };
  const unite = (a: string, b: string) => {
    const ra = find(a), rb = find(b);
    if (ra !== rb) parent.set(rb, ra);
  };
  for (const row of validRows) {
    if (!parent.has(row.a)) parent.set(row.a, row.a);
    if (!parent.has(row.b)) parent.set(row.b, row.b);
    unite(row.a, row.b);
  }
  const componentIds = new Map<string, string>();
  for (const row of validRows) {
    const root = find(row.a);
    if (!componentIds.has(root)) componentIds.set(root, `custom-constellation-${componentIds.size + 1}`);
  }
  const groups = [...componentIds.values()].map((id, index) => ({ id, name: `Imported constellation ${index + 1}` }));
  return {
    groups,
    segments: validRows.map((row) => ({ a: row.a, b: row.b, groupId: componentIds.get(find(row.a)) ?? 'custom-constellation-1' })),
    unresolved,
  };
}

function colorForBv(bv: number, alpha: number): Color {
  const hex = bv < -0.15 ? '#9ebaff'
    : bv < 0.15 ? '#cbdcff'
      : bv < 0.45 ? '#edf1ff'
        : bv < 0.75 ? '#fff1dc'
          : bv < 1.10 ? '#ffd4a5'
            : bv < 1.50 ? '#ffb77f' : '#ff925e';
  return Color.fromCssColorString(hex).withAlpha(alpha);
}

function precessionAngles(time: JulianDate): { zeta: number; z: number; theta: number } {
  const date = JulianDate.toDate(time);
  const jd = date.getTime() / 86_400_000 + 2_440_587.5;
  const t = (jd - 2_451_545.0) / 36_525.0;
  const arcsec = DEG / 3600.0;
  return {
    zeta: (2306.2181 * t + 0.30188 * t * t + 0.017998 * t * t * t) * arcsec,
    z: (2306.2181 * t + 1.09468 * t * t + 0.018203 * t * t * t) * arcsec,
    theta: (2004.3109 * t - 0.42665 * t * t - 0.041833 * t * t * t) * arcsec,
  };
}

function greenwichApparentSiderealRadians(time: JulianDate): number {
  const date = JulianDate.toDate(time);
  const jd = date.getTime() / 86_400_000 + 2_440_587.5;
  const days = jd - 2_451_545.0;
  const centuries = days / 36_525.0;
  const gmstDegrees = 280.46061837 + 360.98564736629 * days
    + 0.000387933 * centuries * centuries - (centuries * centuries * centuries) / 38_710_000.0;
  const radians = (degrees: number) => degrees * DEG;
  const meanSunLongitude = radians(280.4665 + 36_000.7698 * centuries);
  const meanMoonLongitude = radians(218.3165 + 481_267.8813 * centuries);
  const node = radians(125.04452 - 1_934.136261 * centuries);
  const deltaPsi = -17.20 * Math.sin(node) - 1.32 * Math.sin(2 * meanSunLongitude)
    - 0.23 * Math.sin(2 * meanMoonLongitude) + 0.21 * Math.sin(2 * node);
  const meanObliquity = 23.0 + (26.0 + (21.448 - 46.8150 * centuries
    - 0.00059 * centuries * centuries + 0.001813 * centuries * centuries * centuries) / 60.0) / 60.0;
  const apparentDegrees = gmstDegrees + (deltaPsi / 3600.0) * Math.cos(radians(meanObliquity));
  return (((apparentDegrees % 360.0) + 360.0) % 360.0) * DEG;
}

function solarAltitudeDegrees(date: Date, latitude: number, longitude: number): number {
  const radians = (degrees: number) => degrees * DEG;
  const normalize = (degrees: number) => ((degrees % 360.0) + 360.0) % 360.0;
  const jd = date.getTime() / 86_400_000 + 2_440_587.5;
  const t = (jd - 2_451_545.0) / 36_525.0;
  const meanLongitude = normalize(280.46646 + t * (36_000.76983 + t * 0.0003032));
  const meanAnomaly = radians(normalize(357.52911 + t * (35_999.05029 - 0.0001537 * t)));
  const eccentricity = 0.016708634 - t * (0.000042037 + 0.0000001267 * t);
  const centre = Math.sin(meanAnomaly) * (1.914602 - t * (0.004817 + 0.000014 * t))
    + Math.sin(2 * meanAnomaly) * (0.019993 - 0.000101 * t)
    + Math.sin(3 * meanAnomaly) * 0.000289;
  const omega = radians(125.04 - 1934.136 * t);
  const apparentLongitude = radians(meanLongitude + centre - 0.00569 - 0.00478 * Math.sin(omega));
  const meanObliquitySeconds = 21.448 - t * (46.8150 + t * (0.00059 - t * 0.001813));
  const meanObliquity = 23 + (26 + meanObliquitySeconds / 60) / 60;
  const obliquity = radians(meanObliquity + 0.00256 * Math.cos(omega));
  const declination = Math.asin(Math.sin(obliquity) * Math.sin(apparentLongitude));
  const y = Math.tan(obliquity / 2) ** 2;
  const meanLongitudeRad = radians(meanLongitude);
  const equationOfTime = 4 * (180 / Math.PI) * (
    y * Math.sin(2 * meanLongitudeRad) - 2 * eccentricity * Math.sin(meanAnomaly)
    + 4 * eccentricity * y * Math.sin(meanAnomaly) * Math.cos(2 * meanLongitudeRad)
    - 0.5 * y * y * Math.sin(4 * meanLongitudeRad)
    - 1.25 * eccentricity * eccentricity * Math.sin(2 * meanAnomaly)
  );
  const utcMinutes = date.getUTCHours() * 60 + date.getUTCMinutes() + date.getUTCSeconds() / 60;
  const solarMinutes = ((utcMinutes + equationOfTime + 4 * longitude) % 1440 + 1440) % 1440;
  const hourAngle = radians(solarMinutes / 4 - 180);
  const lat = radians(latitude);
  const cosZenith = Math.sin(lat) * Math.sin(declination)
    + Math.cos(lat) * Math.cos(declination) * Math.cos(hourAngle);
  return Math.asin(clamp(cosZenith, -1, 1)) / DEG;
}

type StarHandle = { star: StarCatalogEntry; point: PointPrimitive; position: Cartesian3; baseColor: Color };
type LineHandle = { segment: StarConstellationSegment; polyline: Polyline };
type LabelHandle = {
  kind: 'star' | 'catalog-id' | 'constellation';
  text: string;
  label: Label;
  raHours: number;
  decDegrees: number;
  starName?: string;
  magnitude?: number;
};

export class StarFieldOverlay {
  private readonly viewer: Viewer;
  private readonly lineCollection: PolylineCollection;
  private readonly pointCollection: PointPrimitiveCollection;
  private readonly labelCollection: LabelCollection;
  private baseStars: StarCatalogEntry[] = [];
  private baseSegments: StarConstellationSegment[] = [];
  private baseGroups: StarConstellationGroup[] = [];
  private extraStars: StarCatalogEntry[] = [];
  private extraSegments: StarConstellationSegment[] = [];
  private extraGroups: StarConstellationGroup[] = [];
  private starHandles: StarHandle[] = [];
  private lineHandles: LineHandle[] = [];
  private labelHandles: LabelHandle[] = [];
  private starPositions = new Map<string, Cartesian3>();
  private destroyed = false;
  private starsVisible = true;
  private starNamesVisible = false;
  private catalogueIdsVisible = false;
  private constellationLinesVisible = true;
  private constellationNamesVisible = false;
  private readonly onPreUpdate = (_scene: unknown, time: JulianDate) => this.update(time);

  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.lineCollection = viewer.scene.primitives.add(new PolylineCollection()) as PolylineCollection;
    this.pointCollection = viewer.scene.primitives.add(new PointPrimitiveCollection()) as PointPrimitiveCollection;
    this.labelCollection = viewer.scene.primitives.add(new LabelCollection()) as LabelCollection;
    this.viewer.scene.preUpdate.addEventListener(this.onPreUpdate);
  }

  async loadCatalog(starsUrl: string, constellationsUrl: string): Promise<StarCatalogStats> {
    const [starsResponse, constellationsResponse] = await Promise.all([fetch(starsUrl), fetch(constellationsUrl)]);
    if (!starsResponse.ok) throw new Error(`Star catalogue request failed (HTTP ${starsResponse.status}).`);
    if (!constellationsResponse.ok) throw new Error(`Constellation catalogue request failed (HTTP ${constellationsResponse.status}).`);
    const [starsData, constellationsData] = await Promise.all([starsResponse.json(), constellationsResponse.json()]);
    this.baseStars = Array.isArray(starsData?.stars) ? starsData.stars : [];
    this.baseSegments = Array.isArray(constellationsData?.segments) ? constellationsData.segments : [];
    this.baseGroups = Array.isArray(constellationsData?.groups) ? constellationsData.groups : [];
    this.rebuildCatalog();
    return { stars: this.starHandles.length, segments: this.lineHandles.length, groups: this.baseGroups.length + this.extraGroups.length };
  }

  setAdditionalStars(stars: StarCatalogEntry[]): void {
    this.extraStars = stars.filter((star) => this.isValidStar(star));
    this.rebuildCatalog();
  }

  setAdditionalConstellations(segments: StarConstellationSegment[], groups: StarConstellationGroup[]): void {
    this.extraSegments = segments.filter((segment) => segment.a && segment.b && segment.a !== segment.b);
    this.extraGroups = groups.filter((group) => group.id && group.name);
    this.rebuildCatalog();
  }

  getStarNames(): string[] {
    return [...this.starPositions.keys()];
  }

  setStarsVisible(visible: boolean): void { this.starsVisible = visible; this.requestRender(); }
  setStarNamesVisible(visible: boolean): void { this.starNamesVisible = visible; this.requestRender(); }
  setCatalogueIdsVisible(visible: boolean): void { this.catalogueIdsVisible = visible; this.requestRender(); }
  setConstellationLinesVisible(visible: boolean): void { this.constellationLinesVisible = visible; this.requestRender(); }
  setConstellationNamesVisible(visible: boolean): void { this.constellationNamesVisible = visible; this.requestRender(); }

  isVisible(): boolean {
    return this.starsVisible || this.starNamesVisible || this.catalogueIdsVisible
      || this.constellationLinesVisible || this.constellationNamesVisible;
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.preUpdate.removeEventListener(this.onPreUpdate);
      this.viewer.scene.primitives.remove(this.lineCollection);
      this.viewer.scene.primitives.remove(this.pointCollection);
      this.viewer.scene.primitives.remove(this.labelCollection);
    }
    this.starHandles.length = 0;
    this.lineHandles.length = 0;
    this.labelHandles.length = 0;
    this.starPositions.clear();
  }

  private isValidStar(star: StarCatalogEntry): boolean {
    return Boolean(star?.name) && Number.isFinite(star.raHours) && Number.isFinite(star.decDegrees)
      && Math.abs(star.decDegrees) <= 90 && Number.isFinite(star.magnitude) && Number.isFinite(star.colorIndex);
  }

  private requestRender(): void {
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  private rebuildCatalog(): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    this.lineCollection.removeAll();
    this.pointCollection.removeAll();
    this.labelCollection.removeAll();
    this.starHandles = [];
    this.lineHandles = [];
    this.labelHandles = [];
    this.starPositions.clear();

    const starMap = new Map<string, StarCatalogEntry>();
    for (const star of this.baseStars) if (this.isValidStar(star)) starMap.set(star.name, star);
    for (const star of this.extraStars) if (this.isValidStar(star)) starMap.set(star.name, star);
    const stars = [...starMap.values()].sort((a, b) => a.magnitude - b.magnitude || a.name.localeCompare(b.name));

    for (const star of stars) {
      const alpha = clamp(0.92 - Math.max(0, star.magnitude) * 0.105, 0.30, 0.94);
      const baseColor = colorForBv(star.colorIndex, alpha);
      const pixelSize = clamp(2.75 - (star.magnitude + 1.5) * 0.28, 0.85, 3.8);
      const position = new Cartesian3();
      const point = this.pointCollection.add({
        position,
        pixelSize,
        color: baseColor,
        outlineColor: Color.WHITE.withAlpha(0.28),
        outlineWidth: 0.25,
        show: this.starsVisible,
      });
      this.starHandles.push({ star, point, position, baseColor });
      this.starPositions.set(star.name, position);
    }

    const allGroups = new Map<string, StarConstellationGroup>();
    for (const group of [...this.baseGroups, ...this.extraGroups]) allGroups.set(group.id, group);
    const allSegments = new Map<string, StarConstellationSegment>();
    for (const segment of [...this.baseSegments, ...this.extraSegments]) {
      if (!starMap.has(segment.a) || !starMap.has(segment.b) || segment.a === segment.b) continue;
      const key = [segment.a, segment.b].sort().join('|');
      if (!allSegments.has(key)) allSegments.set(key, segment);
    }

    // STELLAR_LINE_MATERIAL_OWNERSHIP_FIX_V1
    // PolylineCollection destroys a polyline's Material when that polyline is
    // removed. Never share one Material instance across multiple polylines.
    const groupMembers = new Map<string, Set<string>>();
    for (const segment of allSegments.values()) {
      const polyline = this.lineCollection.add({
        positions: [new Cartesian3(), new Cartesian3()],
        width: 1.05,
        material: Material.fromType(Material.ColorType, {
          color: Color.fromCssColorString('#8ac9ff').withAlpha(0.52),
        }),
        show: this.constellationLinesVisible,
      });
      this.lineHandles.push({ segment, polyline });
      const members = groupMembers.get(segment.groupId) ?? new Set<string>();
      members.add(segment.a); members.add(segment.b);
      groupMembers.set(segment.groupId, members);
      if (!allGroups.has(segment.groupId)) allGroups.set(segment.groupId, { id: segment.groupId, name: 'Imported constellation' });
    }

    // Bright, named stars get labels; generic catalogue IDs are optional and limited
    // Optional catalogue IDs are available for the full unnamed subset; screen-space collision filtering declutters them.
    for (const handle of this.starHandles) {
      const isGeneric = /^Star_\d+$/i.test(handle.star.name);
      if (!isGeneric) {
        this.addLabel('star', handle.star.name, handle.star.raHours, handle.star.decDegrees, handle.star.name, handle.star.magnitude);
      }
    }
    for (const handle of this.starHandles) {
      if (!/^Star_\d+$/i.test(handle.star.name)) continue;
      this.addLabel('catalog-id', handle.star.name.replace(/^Star_/i, ''), handle.star.raHours, handle.star.decDegrees, handle.star.name, handle.star.magnitude);
    }

    for (const group of allGroups.values()) {
      const members = [...(groupMembers.get(group.id) ?? [])];
      let raHours = group.raHours;
      let decDegrees = group.decDegrees;
      if ((!Number.isFinite(raHours) || !Number.isFinite(decDegrees)) && members.length > 0) {
        let x = 0, y = 0, z = 0;
        for (const name of members) {
          const star = starMap.get(name);
          if (!star) continue;
          const ra = star.raHours * HOUR, dec = star.decDegrees * DEG;
          x += Math.cos(dec) * Math.cos(ra);
          y += Math.cos(dec) * Math.sin(ra);
          z += Math.sin(dec);
        }
        raHours = (Math.atan2(y, x) / HOUR + 24) % 24;
        decDegrees = Math.atan2(z, Math.hypot(x, y)) / DEG;
      }
      if (Number.isFinite(raHours) && Number.isFinite(decDegrees)) {
        this.addLabel('constellation', group.name, raHours!, decDegrees!);
      }
    }
    this.requestRender();
  }

  private addLabel(
    kind: LabelHandle['kind'], text: string, raHours: number, decDegrees: number,
    starName?: string, magnitude?: number,
  ): void {
    const label = this.labelCollection.add({
      position: new Cartesian3(),
      text,
      font: kind === 'constellation' ? 'bold 14px sans-serif' : (magnitude !== undefined && magnitude < 1.5 ? 'bold 12px sans-serif' : '10px sans-serif'),
      style: LabelStyle.FILL_AND_OUTLINE,
      fillColor: kind === 'constellation' ? Color.fromCssColorString('#b9dcff') : Color.fromCssColorString('#f0f5ff'),
      outlineColor: Color.BLACK.withAlpha(0.94),
      outlineWidth: kind === 'constellation' ? 3 : 2,
      horizontalOrigin: HorizontalOrigin.CENTER,
      verticalOrigin: VerticalOrigin.BOTTOM,
      pixelOffset: new Cartesian2(0, -7),
      show: false,
    });
    this.labelHandles.push({ kind, text, label, raHours, decDegrees, starName, magnitude });
  }

  private update(time: JulianDate): void {
    if (this.destroyed || !this.isVisible() || this.viewer.isDestroyed()) return;
    const cameraPosition = this.viewer.camera.positionWC;
    const cartographic = Cartographic.fromCartesian(cameraPosition, Ellipsoid.WGS84);
    if (!cartographic || !Number.isFinite(cartographic.latitude) || !Number.isFinite(cartographic.longitude)) return;

    const latitude = cartographic.latitude;
    const longitude = cartographic.longitude;
    const sinLat = Math.sin(latitude), cosLat = Math.cos(latitude);
    const sinLon = Math.sin(longitude), cosLon = Math.cos(longitude);
    // WGS84 geodetic ENU basis at the current camera location.
    const east = new Cartesian3(-sinLon, cosLon, 0);
    const north = new Cartesian3(-sinLat * cosLon, -sinLat * sinLon, cosLat);
    const up = new Cartesian3(cosLat * cosLon, cosLat * sinLon, sinLat);
    const lst = greenwichApparentSiderealRadians(time) + longitude;
    const precession = precessionAngles(time);
    const date = JulianDate.toDate(time);
    const sunAltitude = solarAltitudeDegrees(date, latitude / DEG, longitude / DEG);
    // Stars fade in after civil twilight and reach full visibility at astronomical twilight.
    const nightFactor = clamp((-sunAltitude - 3.0) / 12.0, 0, 1);
    const starLayerVisible = nightFactor > 0.015;

    for (const handle of this.starHandles) {
      const ra = handle.star.raHours * HOUR;
      const dec = handle.star.decDegrees * DEG;
      const alpha = ra + precession.zeta;
      const A = Math.cos(dec) * Math.sin(alpha);
      const B = Math.cos(precession.theta) * Math.cos(dec) * Math.cos(alpha) - Math.sin(precession.theta) * Math.sin(dec);
      const C = Math.sin(precession.theta) * Math.cos(dec) * Math.cos(alpha) + Math.cos(precession.theta) * Math.sin(dec);
      const apparentRa = Math.atan2(A, B) + precession.z;
      const apparentDec = Math.asin(clamp(C, -1, 1));
      const hourAngle = lst - apparentRa;
      const sinDec = Math.sin(apparentDec), cosDec = Math.cos(apparentDec);
      const eastComponent = -cosDec * Math.sin(hourAngle);
      const northComponent = sinDec * cosLat - cosDec * sinLat * Math.cos(hourAngle);
      const upComponent = sinDec * sinLat + cosDec * cosLat * Math.cos(hourAngle);
      const radius = STAR_FIELD_SHELL_RADIUS_M;
      handle.position.x = cameraPosition.x + radius * (east.x * eastComponent + north.x * northComponent + up.x * upComponent);
      handle.position.y = cameraPosition.y + radius * (east.y * eastComponent + north.y * northComponent + up.y * upComponent);
      handle.position.z = cameraPosition.z + radius * (east.z * eastComponent + north.z * northComponent + up.z * upComponent);
      handle.point.show = this.starsVisible && starLayerVisible;
      handle.point.color = handle.baseColor.withAlpha(handle.baseColor.alpha * nightFactor);
    }

    for (const line of this.lineHandles) {
      const a = this.starPositions.get(line.segment.a);
      const b = this.starPositions.get(line.segment.b);
      line.polyline.show = this.constellationLinesVisible && starLayerVisible && Boolean(a && b);
      if (a && b) line.polyline.positions = [a, b];
    }

    const canvasWidth = this.viewer.scene.canvas.clientWidth;
    const canvasHeight = this.viewer.scene.canvas.clientHeight;
    type ScreenBox = { x: number; y: number; halfWidth: number; halfHeight: number };
    const occupied = new Map<string, ScreenBox[]>();
    const cellSize = 56;
    const cellKey = (column: number, row: number) => `${column}:${row}`;
    const overlaps = (candidate: ScreenBox): boolean => {
      const minColumn = Math.floor((candidate.x - candidate.halfWidth) / cellSize);
      const maxColumn = Math.floor((candidate.x + candidate.halfWidth) / cellSize);
      const minRow = Math.floor((candidate.y - candidate.halfHeight) / cellSize);
      const maxRow = Math.floor((candidate.y + candidate.halfHeight) / cellSize);
      const examined = new Set<ScreenBox>();
      for (let column = minColumn; column <= maxColumn; column += 1) {
        for (let row = minRow; row <= maxRow; row += 1) {
          for (const existing of occupied.get(cellKey(column, row)) ?? []) {
            if (examined.has(existing)) continue;
            examined.add(existing);
            if (Math.abs(existing.x - candidate.x) < existing.halfWidth + candidate.halfWidth + 3
                && Math.abs(existing.y - candidate.y) < existing.halfHeight + candidate.halfHeight + 3) return true;
          }
        }
      }
      return false;
    };
    const occupy = (box: ScreenBox) => {
      const minColumn = Math.floor((box.x - box.halfWidth) / cellSize);
      const maxColumn = Math.floor((box.x + box.halfWidth) / cellSize);
      const minRow = Math.floor((box.y - box.halfHeight) / cellSize);
      const maxRow = Math.floor((box.y + box.halfHeight) / cellSize);
      for (let column = minColumn; column <= maxColumn; column += 1) {
        for (let row = minRow; row <= maxRow; row += 1) {
          const key = cellKey(column, row);
          const bucket = occupied.get(key) ?? [];
          bucket.push(box);
          occupied.set(key, bucket);
        }
      }
    };
    // Names are prioritized by brightness, then constellation labels, then numeric IDs.

    const candidates = this.labelHandles.filter((item) => {
      if (!starLayerVisible) return false;
      if (item.kind === 'star') return this.starNamesVisible;
      if (item.kind === 'catalog-id') return this.catalogueIdsVisible;
      return this.constellationNamesVisible;
    }).sort((a, b) => {
      const priority = (item: LabelHandle) => item.kind === 'star' ? 0 : item.kind === 'constellation' ? 1 : 2;
      return priority(a) - priority(b) || (a.magnitude ?? 99) - (b.magnitude ?? 99);
    });
    for (const item of this.labelHandles) item.label.show = false;
    for (const item of candidates) {
      const handlePosition = item.kind === 'star' || item.kind === 'catalog-id'
        ? this.starPositions.get(item.starName ?? '')
        : undefined;
      let worldPosition: Cartesian3;
      if (handlePosition) {
        worldPosition = handlePosition;
      } else {
        const ra = item.raHours * HOUR;
        const dec = item.decDegrees * DEG;
        const alpha = ra + precession.zeta;
        const A = Math.cos(dec) * Math.sin(alpha);
        const B = Math.cos(precession.theta) * Math.cos(dec) * Math.cos(alpha) - Math.sin(precession.theta) * Math.sin(dec);
        const C = Math.sin(precession.theta) * Math.cos(dec) * Math.cos(alpha) + Math.cos(precession.theta) * Math.sin(dec);
        const apparentRa = Math.atan2(A, B) + precession.z;
        const apparentDec = Math.asin(clamp(C, -1, 1));
        const hourAngle = lst - apparentRa;
        const sinDec = Math.sin(apparentDec), cosDec = Math.cos(apparentDec);
        const e = -cosDec * Math.sin(hourAngle);
        const n = sinDec * cosLat - cosDec * sinLat * Math.cos(hourAngle);
        const u = sinDec * sinLat + cosDec * cosLat * Math.cos(hourAngle);
        worldPosition = new Cartesian3(
          cameraPosition.x + STAR_FIELD_SHELL_RADIUS_M * (east.x * e + north.x * n + up.x * u),
          cameraPosition.y + STAR_FIELD_SHELL_RADIUS_M * (east.y * e + north.y * n + up.y * u),
          cameraPosition.z + STAR_FIELD_SHELL_RADIUS_M * (east.z * e + north.z * n + up.z * u),
        );
      }
      item.label.position = worldPosition;
      const windowPosition = SceneTransforms.worldToWindowCoordinates(this.viewer.scene, worldPosition, new Cartesian2());
      if (!windowPosition || windowPosition.x < 4 || windowPosition.y < 4
          || windowPosition.x > canvasWidth - 4 || windowPosition.y > canvasHeight - 4) continue;
      const halfWidth = Math.min(95, Math.max(12, item.text.length * (item.kind === 'constellation' ? 4.1 : 3.2)));
      const halfHeight = item.kind === 'constellation' ? 9 : 7;
      const box = { x: windowPosition.x, y: windowPosition.y, halfWidth, halfHeight };
      if (overlaps(box)) continue;
      item.label.show = true;
      occupy(box);
    }
  }
}
