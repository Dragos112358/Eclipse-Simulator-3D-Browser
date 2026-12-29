// STELLAR_CATALOG_OVERLAY_V1
// User star catalogue (RA/Dec J2000) on an effectively infinite, Earth-centred celestial sphere.
// STELLAR_INFINITE_SKY_SPHERE_V2
// STELLAR_PHOTOMETRY_BILLBOARD_GLOW_V3
import {
  Cartesian2,
  Cartesian3,
  BillboardCollection,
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
  type Billboard,
  type Label,
  type PointPrimitive,
  type Polyline,
  type Viewer,
} from 'cesium';

// 100,000,000 km: visually infinite at every supported Earth/orbit camera distance.
// The observer-centred shell preserves celestial directions without camera parallax.
export const STAR_FIELD_SHELL_RADIUS_M = 100_000_000_000;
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
  // Exact four-band palette used by the Unreal M_StarReal instance data.
  const hex = bv < 0.0 ? '#80b3ff'
    : bv < 0.5 ? '#ffe6cc'
      : bv < 1.0 ? '#ffb366'
        : '#ff6633';
  return Color.fromCssColorString(hex).withAlpha(alpha);
}

function createStarGlowTexture(): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 64;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create the star-glow texture canvas.');
  const glow = context.createRadialGradient(32, 32, 0, 32, 32, 32);
  glow.addColorStop(0.00, 'rgba(255,255,255,0.82)');
  glow.addColorStop(0.08, 'rgba(255,255,255,0.52)');
  glow.addColorStop(0.22, 'rgba(255,255,255,0.22)');
  glow.addColorStop(0.48, 'rgba(255,255,255,0.08)');
  glow.addColorStop(0.76, 'rgba(255,255,255,0.025)');
  glow.addColorStop(1.00, 'rgba(255,255,255,0)');
  context.fillStyle = glow;
  context.fillRect(0, 0, 64, 64);
  return canvas;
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

type StarHandle = {
  star: StarCatalogEntry;
  point: PointPrimitive;
  glowBillboard: Billboard;
  position: Cartesian3;
  direction: Cartesian3;
  baseColor: Color;
  brightnessMultiplier: number;
  twinklePhase: number;
  twinkleRate: number;
};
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

export type StarFieldObserverContext = {
  latitudeDegrees: number;
  longitudeDegrees: number;
  altitudeMeters: number;
  isOrbital: boolean;

  // Allow the celestial background in Top View, regardless of daylight.
  forceCelestialBackground?: boolean;

  // Full local solar coverage by the Moon.
  totalSolarEclipse?: boolean;
};

export class StarFieldOverlay {
  private readonly viewer: Viewer;
  private readonly getObserverContext: (() => StarFieldObserverContext | null) | undefined;
  private readonly lineCollection: PolylineCollection;
  private readonly pointCollection: PointPrimitiveCollection;
  private readonly glowCollection: BillboardCollection;
  private readonly glowTexture: HTMLCanvasElement;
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
  private readonly originalTerrainDepthTest: boolean;
  private destroyed = false;
  private starsVisible = true;
  private twinkleEnabled = true;
  private starGlowMultiplier = 1000;
  private lastSolarDiagnosticAt = 0;
  private starNamesVisible = false;
  private catalogueIdsVisible = false;
  private constellationLinesVisible = true;
  private constellationNamesVisible = false;
  private readonly onPreUpdate = (_scene: unknown, time: JulianDate) => this.update(time);

  constructor(viewer: Viewer, getObserverContext?: () => StarFieldObserverContext | null) {
    this.viewer = viewer;
    this.getObserverContext = getObserverContext;
    this.originalTerrainDepthTest = viewer.scene.globe.depthTestAgainstTerrain;
    this.glowTexture = createStarGlowTexture();
    this.lineCollection = viewer.scene.primitives.add(new PolylineCollection()) as PolylineCollection;
    // Draw the translucent halo before the sharp point core.
    this.glowCollection = viewer.scene.primitives.add(new BillboardCollection()) as BillboardCollection;
    this.pointCollection = viewer.scene.primitives.add(new PointPrimitiveCollection()) as PointPrimitiveCollection;
    this.labelCollection = viewer.scene.primitives.add(new LabelCollection()) as LabelCollection;
    this.viewer.scene.preUpdate.addEventListener(this.onPreUpdate);
    this.applyTerrainOcclusion();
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

  setStarsVisible(visible: boolean): void { this.starsVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setTwinkleEnabled(enabled: boolean): void { this.twinkleEnabled = enabled; this.requestRender(); }
  // STAR_GLOW_RANGE_1_TO_500K_V1
  setStarGlowMultiplier(value: number): void {
    if (!Number.isFinite(value)) return;
    this.starGlowMultiplier = clamp(value, 1, 500_000);
    this.requestRender();
  }
  setStarNamesVisible(visible: boolean): void { this.starNamesVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setCatalogueIdsVisible(visible: boolean): void { this.catalogueIdsVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setConstellationLinesVisible(visible: boolean): void { this.constellationLinesVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setConstellationNamesVisible(visible: boolean): void { this.constellationNamesVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }

  isVisible(): boolean {
    return this.starsVisible || this.starNamesVisible || this.catalogueIdsVisible
      || this.constellationLinesVisible || this.constellationNamesVisible;
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.preUpdate.removeEventListener(this.onPreUpdate);
      this.viewer.scene.globe.depthTestAgainstTerrain = this.originalTerrainDepthTest;
      this.viewer.scene.primitives.remove(this.lineCollection);
      this.viewer.scene.primitives.remove(this.pointCollection);
      this.viewer.scene.primitives.remove(this.glowCollection);
      this.viewer.scene.primitives.remove(this.labelCollection);
    }
    this.starHandles.length = 0;
    this.lineHandles.length = 0;
    this.labelHandles.length = 0;
    this.starPositions.clear();
  }

  private applyTerrainOcclusion(): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    // Cesium's default is false in this simulator to protect near-ground drone
    // overlays. Turn it on while celestial primitives are active so globe and
    // World Terrain depth correctly hide the far side and mountain-blocked lines.
    const overlayActive = this.isVisible();
    this.viewer.scene.globe.depthTestAgainstTerrain = overlayActive
      ? true
      : this.originalTerrainDepthTest;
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
    this.glowCollection.removeAll();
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
      // Port the exact per-instance photometry used by the Unreal ISMC:
      // brightness = clamp(2.512 ^ -visualMagnitude, 0, 20).
      const brightnessMultiplier = clamp(Math.pow(2.512, -star.magnitude), 0, 20);
      const baseColor = colorForBv(star.colorIndex, 1.0);
      const position = new Cartesian3();
      const direction = new Cartesian3();
      const initialExposure = 1000.0 / 200.0;
      const initialDisplayBrightness = 1.0 - Math.exp(-brightnessMultiplier * initialExposure);
      const coreSize = clamp(0.72 + 1.85 * Math.sqrt(initialDisplayBrightness), 0.72, 2.7);
      const point = this.pointCollection.add({
        position,
        pixelSize: coreSize,
        color: baseColor.withAlpha(0),
        outlineColor: Color.WHITE.withAlpha(0.18),
        outlineWidth: 0.22,
        disableDepthTestDistance: 0.0,
        show: this.starsVisible,
      });
      // A single shared radial texture is instanced by Cesium for all 5,069
      // stars. The glow remains a real billboard sprite rather than a larger dot.
      const glowBillboard = this.glowCollection.add({
        position,
        image: this.glowTexture,
        width: 64,
        height: 64,
        scale: 0.12 + 0.9 * Math.sqrt(initialDisplayBrightness),
        color: baseColor.withAlpha(0),
        disableDepthTestDistance: 0.0,
        show: this.starsVisible,
      });
      // Stable per-star phase/rate: no random jumps when the catalogue rebuilds.
      let hash = 2166136261;
      for (let index = 0; index < star.name.length; index += 1) {
        hash ^= star.name.charCodeAt(index);
        hash = Math.imul(hash, 16777619) >>> 0;
      }
      const phase = ((hash >>> 0) / 0xffffffff) * Math.PI * 2;
      const rate = 1.35 + (((hash >>> 8) % 1000) / 1000) * 2.25;
      this.starHandles.push({
        star, point, glowBillboard, position, direction, baseColor, brightnessMultiplier,
        twinklePhase: phase, twinkleRate: rate,
      });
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
      disableDepthTestDistance: 0.0,
      show: false,
    });
    this.labelHandles.push({ kind, text, label, raHours, decDegrees, starName, magnitude });
  }

  private update(time: JulianDate): void {
    if (this.destroyed || !this.isVisible() || this.viewer.isDestroyed()) return;

    // Use the simulator's physical observer as the source of truth. The
    // Cesium camera can be expressed through a moving local ENU transform;
    // classifying day/night from camera.positionWC can therefore misclassify
    // a ground observer as being in space on some mobile WebGL/browser paths.
    const observerContext = this.getObserverContext?.() ?? null;
    const hasObserverContext = Boolean(
      observerContext && Number.isFinite(observerContext.latitudeDegrees) &&
      Number.isFinite(observerContext.longitudeDegrees) && Number.isFinite(observerContext.altitudeMeters),
    );
    const cameraPosition = this.viewer.camera.positionWC;
    const cameraCartographic = Cartographic.fromCartesian(cameraPosition, Ellipsoid.WGS84);
    const hasCameraGeodeticPosition = Boolean(
      cameraCartographic && Number.isFinite(cameraCartographic.latitude) && Number.isFinite(cameraCartographic.longitude),
    );
    const hasGeodeticPosition = hasObserverContext || hasCameraGeodeticPosition;
    const latitudeDegrees = hasObserverContext
      ? observerContext!.latitudeDegrees
      : hasCameraGeodeticPosition ? cameraCartographic!.latitude / DEG : 0;
    const longitudeDegrees = hasObserverContext
      ? observerContext!.longitudeDegrees
      : hasCameraGeodeticPosition ? cameraCartographic!.longitude / DEG : 0;
    const cameraHeight = hasCameraGeodeticPosition ? cameraCartographic!.height : Number.POSITIVE_INFINITY;
    const observerAltitude = hasObserverContext ? observerContext!.altitudeMeters : cameraHeight;
    const date = JulianDate.toDate(time);
    const inSpaceCamera = hasObserverContext
      ? observerContext!.isOrbital || observerContext!.altitudeMeters > 100_000
      : cameraHeight > 100_000;

    // The solar altitude is always calculated at the simulated observer,
    // not at a transformed/render camera position. Orbital observers retain
    // the intentional always-visible celestial background.
    const sunAltitude = hasGeodeticPosition
      ? solarAltitudeDegrees(date, latitudeDegrees, longitudeDegrees)
      : -90;
    const forceCelestialBackground =
      observerContext?.forceCelestialBackground === true;

    const totalSolarEclipse =
      observerContext?.totalSolarEclipse === true;

    // Normal night/day visibility, or forced visibility in Top View.
    const astronomicalNightFactor =
      (inSpaceCamera || forceCelestialBackground)
        ? 1
        : clamp((-sunAltitude - 3.0) / 12.0, 0, 1);

    // During totality, reveal the stars without making the scene
    // as bright as a normal astronomical night.
    const eclipseVisibilityFloor = totalSolarEclipse ? 0.55 : 0;

    const nightFactor = Math.max(
      astronomicalNightFactor,
      eclipseVisibilityFloor,
    );

    const starLayerVisible = nightFactor > 0.015;
    // MOBILE_PERFORMANCE_PINCH_WEATHER_V1: sparse diagnostics for reports of an
    // incorrect day/night appearance on phones. Uses simulation UTC, not device timezone.
    const diagnosticNow = performance.now();
    if (/Android|iPhone|iPad|iPod/i.test(navigator.userAgent) && diagnosticNow - this.lastSolarDiagnosticAt > 10_000) {
      this.lastSolarDiagnosticAt = diagnosticNow;
      console.info('[Solar visibility diagnostic]', {
        simulationUtc: date.toISOString(),
        latitudeDeg: Number(latitudeDegrees.toFixed(5)),
        longitudeDeg: Number(longitudeDegrees.toFixed(5)),
        cameraHeightM: Number.isFinite(cameraHeight) ? Math.round(cameraHeight) : null,
        observerAltitudeM: Number.isFinite(observerAltitude) ? Math.round(observerAltitude) : null,
        observerContextUsed: hasObserverContext,
        orbitalMode: observerContext?.isOrbital ?? false,
        sunAltitudeDeg: Number(sunAltitude.toFixed(3)),
        nightFactor: Number(nightFactor.toFixed(3)),
        starsVisible: starLayerVisible,
      });
    }

    // RA/Dec are precessed from the catalogue's J2000 frame, then rotated by
    // Greenwich apparent sidereal time into ECEF. This gives one stable set of
    // celestial directions in every camera mode; camera translation creates no
    // artificial parallax because every point lies on the same distant sphere.
    const gst = greenwichApparentSiderealRadians(time);
    const precession = precessionAngles(time);
    const radius = STAR_FIELD_SHELL_RADIUS_M;
    const wallSeconds = performance.now() / 1000.0;

    for (const handle of this.starHandles) {
      const ra = handle.star.raHours * HOUR;
      const dec = handle.star.decDegrees * DEG;
      const alpha = ra + precession.zeta;
      const A = Math.cos(dec) * Math.sin(alpha);
      const B = Math.cos(precession.theta) * Math.cos(dec) * Math.cos(alpha)
        - Math.sin(precession.theta) * Math.sin(dec);
      const C = Math.sin(precession.theta) * Math.cos(dec) * Math.cos(alpha)
        + Math.cos(precession.theta) * Math.sin(dec);
      const apparentRa = Math.atan2(A, B) + precession.z;
      const apparentDec = Math.asin(clamp(C, -1, 1));
      const hourAngleFromGreenwich = apparentRa - gst;
      const cosDec = Math.cos(apparentDec);
      const direction = handle.direction;
      direction.x = cosDec * Math.cos(hourAngleFromGreenwich);
      direction.y = cosDec * Math.sin(hourAngleFromGreenwich);
      direction.z = Math.sin(apparentDec);

      // ECEF is Earth-centred; the star sphere does not follow camera translation.
      handle.position.x = radius * direction.x;
      handle.position.y = radius * direction.y;
      handle.position.z = radius * direction.z;
      // Both primitives share this Earth-centred ECEF point.
      handle.point.position = handle.position;
      handle.glowBillboard.position = handle.position;

      const wave = 0.5 + 0.5 * Math.sin(wallSeconds * handle.twinkleRate + handle.twinklePhase);
      const shimmer = this.twinkleEnabled ? (0.84 + 0.16 * wave) : 1.0;
      const sizePulse = this.twinkleEnabled ? (0.92 + 0.12 * wave) : 1.0;
      // Keep the catalogue's linear 2.512^-magnitude ratio. Only the final
      // display conversion is tone-mapped, like an emissive HDR material.
      // The UI exposes a logarithmic 1..500,000 range; 1,000 remains the
      // reference exposure and larger values deliberately exaggerate the glow.
      const exposure = this.starGlowMultiplier / 200.0;
      const photometricResponse = 1.0 - Math.exp(-handle.brightnessMultiplier * exposure);
      const coreAlpha = clamp(0.015 + 0.98 * photometricResponse, 0.015, 0.995);
      const glowAlpha = clamp(0.88 * photometricResponse, 0.002, 0.82);
      handle.point.show = this.starsVisible && starLayerVisible;
      handle.point.pixelSize = (0.72 + 1.85 * Math.sqrt(photometricResponse)) * sizePulse;
      handle.point.color = handle.baseColor.withAlpha(coreAlpha * nightFactor * shimmer);
      handle.glowBillboard.show = this.starsVisible && starLayerVisible;
      handle.glowBillboard.scale = (0.12 + 0.9 * Math.sqrt(photometricResponse)) * (this.twinkleEnabled ? (0.88 + 0.24 * wave) : 1.0);
      handle.glowBillboard.color = handle.baseColor.withAlpha(glowAlpha * nightFactor * shimmer);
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

    // STAR_LABELS_DAYLIGHT_VISIBILITY_V1
    // Labels are annotations, not emitted star light. Show them whenever
    // their individual UI toggles are enabled, including during daytime.
    const candidates = this.labelHandles.filter((item) => {
      if (item.kind === 'star') return this.starNamesVisible;
      if (item.kind === 'catalog-id') return this.catalogueIdsVisible;
      return this.constellationNamesVisible;
    }).sort((a, b) => {
      const priority = (item: LabelHandle) => item.kind === 'star' ? 0 : item.kind === 'constellation' ? 1 : 2;
      return priority(a) - priority(b) || (a.magnitude ?? 99) - (b.magnitude ?? 99);
    });
    for (const item of this.labelHandles) item.label.show = false;
    for (const item of candidates) {
      let worldPosition: Cartesian3 | undefined;
      const starPosition = item.kind === 'star' || item.kind === 'catalog-id'
        ? this.starPositions.get(item.starName ?? '')
        : undefined;
      if (starPosition) {
        worldPosition = starPosition;
      } else {
        const ra = item.raHours * HOUR;
        const dec = item.decDegrees * DEG;
        const alpha = ra + precession.zeta;
        const A = Math.cos(dec) * Math.sin(alpha);
        const B = Math.cos(precession.theta) * Math.cos(dec) * Math.cos(alpha)
          - Math.sin(precession.theta) * Math.sin(dec);
        const C = Math.sin(precession.theta) * Math.cos(dec) * Math.cos(alpha)
          + Math.cos(precession.theta) * Math.sin(dec);
        const apparentRa = Math.atan2(A, B) + precession.z;
        const apparentDec = Math.asin(clamp(C, -1, 1));
        const hourAngleFromGreenwich = apparentRa - gst;
        const cosDec = Math.cos(apparentDec);
        const x = cosDec * Math.cos(hourAngleFromGreenwich);
        const y = cosDec * Math.sin(hourAngleFromGreenwich);
        const z = Math.sin(apparentDec);
        worldPosition = new Cartesian3(
          radius * x,
          radius * y,
          radius * z,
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
