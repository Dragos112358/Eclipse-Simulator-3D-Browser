#!/usr/bin/env python3
"""Install the 2D Eclipse Path Map and Cesium ground band.
Run from eclipse-web-starter/frontend with: python3 install_eclipse_path_map.py
Backups are made automatically. The script never writes to GitHub.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
if not (ROOT / "src" / "App.tsx").is_file():
    candidates = [ROOT / "eclipse-web-starter" / "frontend", ROOT]
    ROOT = next((p for p in candidates if (p / "src" / "App.tsx").is_file()), ROOT)

APP = ROOT / "src" / "App.tsx"
API = ROOT / "src" / "api.ts"
CSS = ROOT / "src" / "eclipse-path-map.css"
BACKEND = ROOT.parent / "backend" / "app" / "engine.py"

for path in (APP, API):
    if not path.is_file():
        raise SystemExit(f"Nu găsesc fișierul necesar: {path}\nRulează scriptul din frontend.")

app = APP.read_text(encoding="utf-8")
api = API.read_text(encoding="utf-8")
engine = BACKEND.read_text(encoding="utf-8") if BACKEND.is_file() else None

if "ECLIPSE_PATH_MAP_V1" in app and "ECLIPSE_PATH_MAP_V1" in api:
    print("Patch-ul Eclipse Path Map este deja instalat. Nu am modificat fișiere.")
    raise SystemExit(0)

# Validate the actual project version before preparing any writes.
app_anchors = {
    "API import": "import { calculateCelestialPositions, calculateLocal, calculatePath, type CelestialBodyPosition, type EclipseResult } from './api';",
    "viewer reference": "  const viewerRef = useRef<Viewer | null>(null);",
    "eclipse result state": "  const [result, setResult] = useState<EclipseResult | null>(null);",
    "map menu branch insertion": "    if (entry.id === 'export') {\n      openVideoExport();\n      return;\n    }",
    "menu callback dependencies": "  }, [openTimeControl, openOptics, openVideoExport]);",
    "settings modal insertion": "      {settingsOpen && (",
    "main menu path entry": "  { id: 'map', label: '2D Eclipse Path Map', icon: '▱' },",
    "old data source cleanup": "          viewer.dataSources.removeAll(true);\n          if (path.features.length > 0) {",
}
for label, anchor in app_anchors.items():
    count = app.count(anchor)
    if count != 1:
        raise SystemExit(f"Nu pot aplica patch-ul: ancora '{label}' trebuia să apară o dată, dar apare de {count} ori. Nu am scris fișiere.")

api_type_anchor = "export type FeatureCollection = {\n  type: 'FeatureCollection';\n  features: Array<{ type: string; geometry: { type: string; coordinates: number[][] }; properties: Record<string, unknown> }>;\n  properties?: Record<string, unknown>;\n};"
api_path_anchor = "export const calculatePath = (payload: Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>) =>\n  postJson<FeatureCollection>('/api/v1/eclipse/path', payload);"
for label, anchor in (("GeoJSON type", api_type_anchor), ("path API function", api_path_anchor)):
    if api.count(anchor) != 1:
        raise SystemExit(f"Nu pot aplica patch-ul: ancora API '{label}' nu este unică. Nu am scris fișiere.")

backend_changes = engine is not None
engine_anchor = "    def calculate_path(self, *, year: int, month: int, day,"
if backend_changes:
    # The actual annotation has day: int; allow the precise full signature used by this backend.
    engine_anchor = "    def calculate_path(self, *, year: int, month: int, day: int,\n                       hour: int = 12, minute: int = 0, second: float = 0.0) -> dict[str, Any]:"
    if engine.count(engine_anchor) != 1 or engine.count("\n\nengine = EclipseEngine()") != 1:
        raise SystemExit("Nu pot identifica unic funcția calculate_path din backend. Nu am scris fișiere.")
else:
    print("ATENȚIE: backend/app/engine.py nu a fost găsit. Patch-ul UI nu va putea genera poligonul exact al benzii.")

# ---------------- API types ----------------
api_new = api.replace(
    api_type_anchor,
    """export type FeatureCollection = {
  type: 'FeatureCollection';
  features: Array<{ type: string; geometry: { type: string; coordinates: number[][] | number[][][] }; properties: Record<string, unknown> }>;
  properties?: Record<string, unknown>;
};

export type EclipsePathResponse = FeatureCollection & {
  properties?: {
    message?: string;
    eclipse_type?: 'total' | 'annular' | 'partial' | 'none' | string;
    maximum_tt_jd?: number;
    points?: number;
    source_function?: string;
    band_width_km_min?: number;
    band_width_km_max?: number;
    [key: string]: unknown;
  };
};"""
)
api_new = api_new.replace(
    api_path_anchor,
    "// ECLIPSE_PATH_MAP_V1\nexport const calculatePath = (payload: Pick<EclipsePayload, 'date' | 'hour' | 'minute' | 'second'>) =>\n  postJson<EclipsePathResponse>('/api/v1/eclipse/path', payload);"
)

# ---------------- Backend geometry ----------------
engine_new = engine
if backend_changes:
    start = engine.index(engine_anchor)
    end = engine.index("\n\nengine = EclipseEngine()", start)
    engine_method = r'''    def calculate_path(self, *, year: int, month: int, day: int,
                       hour: int = 12, minute: int = 0, second: float = 0.0) -> dict[str, Any]:
        # Return the original Skyfield centreline plus a WGS84 ground corridor.
        import math
        m = self._get_module()
        with self._lock:
            t = m.build_tt_time(year, month, day, hour, minute, second)
            m.global_best_jd = None

            # Search the complete UTC date for the geometric maximum.
            curr, end = t.tt - 0.5, t.tt + 0.5
            best_jd, min_sep = curr, float("inf")
            while curr <= end:
                trial = m.ts.tt_jd(curr)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()
                ).degrees
                if sep < min_sep:
                    min_sep, best_jd = sep, curr
                curr += 2.0 / 1440.0

            if min_sep >= 1.5:
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "No central solar eclipse path intersects Earth on this date.",
                                   "eclipse_type": "none", "maximum_tt_jd": float(best_jd)},
                }

            # Find the interval used by the original path solver.
            m.global_best_jd = best_jd
            limit_deg = 1.5
            t_start = t_end = best_jd
            while t_start > best_jd - 0.25:
                trial = m.ts.tt_jd(t_start)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()).degrees
                if sep > limit_deg:
                    break
                t_start -= 0.1 / 1440.0
            while t_end < best_jd + 0.25:
                trial = m.ts.tt_jd(t_end)
                sep = m.earth.at(trial).observe(m.sun).apparent().separation_from(
                    m.earth.at(trial).observe(m.moon).apparent()).degrees
                if sep > limit_deg:
                    break
                t_end += 1.0 / 1440.0

            points = m.calculate_path_for_udp(t_start, t_end)
            if len(points) < 3:
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "The eclipse has no central path on the Earth.",
                                   "eclipse_type": "partial", "maximum_tt_jd": float(best_jd)},
                }

            # Distinguish total and annular path at the geometric maximum.
            maximum_time = m.ts.tt_jd(best_jd)
            sun_apparent = m.earth.at(maximum_time).observe(m.sun).apparent()
            moon_apparent = m.earth.at(maximum_time).observe(m.moon).apparent()
            sun_distance_km = float(sun_apparent.distance().km)
            moon_distance_km = float(moon_apparent.distance().km)
            sun_radius_km = float(getattr(m, "RADIUS_SUN_KM", 696000.0))
            moon_radius_km = float(getattr(m, "RADIUS_MOON_VISUAL", getattr(m, "RADIUS_MOON_XAVIER", 1737.93)))
            sun_radius_deg = math.degrees(math.asin(min(1.0, sun_radius_km / sun_distance_km)))
            moon_radius_deg = math.degrees(math.asin(min(1.0, moon_radius_km / moon_distance_km)))
            separation_deg = float(sun_apparent.separation_from(moon_apparent).degrees)
            is_central = separation_deg <= abs(moon_radius_deg - sun_radius_deg) + 1e-6
            eclipse_type = "total" if is_central and moon_radius_deg >= sun_radius_deg else "annular" if is_central else "partial"
            if eclipse_type not in ("total", "annular"):
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "This date has no totality/annularity central band.",
                                   "eclipse_type": eclipse_type, "maximum_tt_jd": float(best_jd)},
                }

            # Vincenty direct: offset the central axis by half the local path width.
            # This creates an actual geodetic polygon suitable for Cesium terrain clamping.
            a = 6378137.0
            flattening = 1.0 / 298.257223563
            b = (1.0 - flattening) * a

            def direct(lat_deg: float, lon_deg: float, bearing_deg: float, distance_m: float) -> list[float]:
                alpha1 = math.radians(bearing_deg)
                phi1 = math.radians(lat_deg)
                tan_u1 = (1.0 - flattening) * math.tan(phi1)
                cos_u1 = 1.0 / math.sqrt(1.0 + tan_u1 * tan_u1)
                sin_u1 = tan_u1 * cos_u1
                sigma1 = math.atan2(tan_u1, math.cos(alpha1))
                sin_alpha = cos_u1 * math.sin(alpha1)
                cos_sq_alpha = 1.0 - sin_alpha * sin_alpha
                u_sq = cos_sq_alpha * (a*a - b*b) / (b*b)
                coeff_a = 1.0 + u_sq/16384.0*(4096.0 + u_sq*(-768.0 + u_sq*(320.0 - 175.0*u_sq)))
                coeff_b = u_sq/1024.0*(256.0 + u_sq*(-128.0 + u_sq*(74.0 - 47.0*u_sq)))
                sigma = distance_m / (b * coeff_a)
                for _ in range(100):
                    two_sigma_m = 2.0*sigma1 + sigma
                    sin_sigma, cos_sigma = math.sin(sigma), math.cos(sigma)
                    cos_two_sigma_m = math.cos(two_sigma_m)
                    delta_sigma = coeff_b*sin_sigma*(cos_two_sigma_m + coeff_b/4.0*(
                        cos_sigma*(-1.0 + 2.0*cos_two_sigma_m*cos_two_sigma_m) -
                        coeff_b/6.0*cos_two_sigma_m*(-3.0 + 4.0*sin_sigma*sin_sigma)*(-3.0 + 4.0*cos_two_sigma_m*cos_two_sigma_m)))
                    next_sigma = distance_m/(b*coeff_a) + delta_sigma
                    if abs(next_sigma - sigma) < 1e-12:
                        sigma = next_sigma
                        break
                    sigma = next_sigma
                sin_sigma, cos_sigma = math.sin(sigma), math.cos(sigma)
                two_sigma_m = 2.0*sigma1 + sigma
                tmp = sin_u1*sin_sigma - cos_u1*cos_sigma*math.cos(alpha1)
                phi2 = math.atan2(
                    sin_u1*cos_sigma + cos_u1*sin_sigma*math.cos(alpha1),
                    (1.0-flattening)*math.sqrt(sin_alpha*sin_alpha + tmp*tmp),
                )
                lam = math.atan2(
                    sin_sigma*math.sin(alpha1),
                    cos_u1*cos_sigma - sin_u1*sin_sigma*math.cos(alpha1),
                )
                coeff_c = flattening/16.0*cos_sq_alpha*(4.0 + flattening*(4.0 - 3.0*cos_sq_alpha))
                longitude_delta = lam - (1.0-coeff_c)*flattening*sin_alpha*(
                    sigma + coeff_c*sin_sigma*(math.cos(two_sigma_m) + coeff_c*cos_sigma*(-1.0 + 2.0*math.cos(two_sigma_m)**2)))
                lon2 = (math.degrees(math.radians(lon_deg) + longitude_delta) + 180.0) % 360.0 - 180.0
                return [lon2, math.degrees(phi2)]

            centreline = [[float(point[0]), float(point[1])] for point in points]
            widths_km = [max(0.0, float(point[2])) for point in points]
            left_edge: list[list[float]] = []
            right_edge: list[list[float]] = []
            for index, (longitude, latitude) in enumerate(centreline):
                previous = centreline[max(0, index - 1)]
                following = centreline[min(len(centreline) - 1, index + 1)]
                lat0, lat1 = math.radians(previous[1]), math.radians(following[1])
                delta_lon = math.radians((following[0] - previous[0] + 180.0) % 360.0 - 180.0)
                east = math.cos((lat0 + lat1) / 2.0) * delta_lon
                north = lat1 - lat0
                bearing = math.degrees(math.atan2(east, north))
                half_width_m = min(widths_km[index] * 500.0, 500000.0)
                left_edge.append(direct(latitude, longitude, bearing - 90.0, half_width_m))
                right_edge.append(direct(latitude, longitude, bearing + 90.0, half_width_m))

            ring = left_edge + list(reversed(right_edge))
            ring.append(ring[0])
            features = [
                {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
                 "properties": {"kind": "central_shadow_band", "eclipse_type": eclipse_type,
                                "width_km": widths_km}},
                {"type": "Feature", "geometry": {"type": "LineString", "coordinates": centreline},
                 "properties": {"kind": "central_shadow_axis", "eclipse_type": eclipse_type,
                                "width_km": widths_km}},
            ]
            return {
                "type": "FeatureCollection", "features": features,
                "properties": {"eclipse_type": eclipse_type, "maximum_tt_jd": float(best_jd),
                               "points": len(points), "source_function": "calculate_path_for_udp",
                               "band_width_km_min": min(widths_km), "band_width_km_max": max(widths_km)},
            }
'''
    engine_new = engine[:start] + engine_method + engine[end:]

# ---------------- Frontend App.tsx ----------------
app_new = app
app_new = app_new.replace(app_anchors["API import"], app_anchors["API import"] + "\nimport './eclipse-path-map.css';")
app_new = app_new.replace(
    app_anchors["viewer reference"],
    app_anchors["viewer reference"] + "\n  const eclipsePathDataSourceRef = useRef<GeoJsonDataSource | null>(null);"
)
app_new = app_new.replace(
    app_anchors["eclipse result state"],
    app_anchors["eclipse result state"] + """
  // ECLIPSE_PATH_MAP_V1
  const [eclipsePathOpen, setEclipsePathOpen] = useState(false);
  const [eclipsePathLoading, setEclipsePathLoading] = useState(false);
  const [eclipsePathError, setEclipsePathError] = useState('');
  const [eclipsePathData, setEclipsePathData] = useState<Awaited<ReturnType<typeof calculatePath>> | null>(null);
  const [showEclipseBand, setShowEclipseBand] = useState(true);
  const [showEclipseAxis, setShowEclipseAxis] = useState(true);
  const [showEclipsePathOnGlobe, setShowEclipsePathOnGlobe] = useState(false);
"""
)

loader = r'''  // ECLIPSE_PATH_MAP_V1: request global path from the same Skyfield engine.
  const loadEclipsePathForCurrentTime = useCallback(async () => {
    const viewer = viewerRef.current;
    const instant = viewer && !viewer.isDestroyed()
      ? JulianDate.toDate(viewer.clock.currentTime)
      : new Date(`${date}T${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00Z`);
    if (Number.isNaN(instant.getTime())) {
      setEclipsePathError('The simulation clock does not contain a valid date/time.');
      return;
    }
    const dateValue = `${String(instant.getUTCFullYear()).padStart(4, '0')}-${String(instant.getUTCMonth()+1).padStart(2, '0')}-${String(instant.getUTCDate()).padStart(2, '0')}`;
    setEclipsePathLoading(true);
    setEclipsePathError('');
    setEclipsePathData(null);
    const previousSource = eclipsePathDataSourceRef.current;
    if (previousSource && viewer && !viewer.isDestroyed()) viewer.dataSources.remove(previousSource, true);
    eclipsePathDataSourceRef.current = null;
    setShowEclipsePathOnGlobe(false);
    try {
      const path = await calculatePath({ date: dateValue, hour: instant.getUTCHours(), minute: instant.getUTCMinutes(), second: instant.getUTCSeconds() + instant.getUTCMilliseconds()/1000 });
      setEclipsePathData(path);
      if (!path.features.length && path.properties?.message) setEclipsePathError(String(path.properties.message));
    } catch (error) {
      setEclipsePathError(errorMessage(error));
    } finally {
      setEclipsePathLoading(false);
    }
  }, [date, hour, minute]);

  const applyEclipsePathToGlobe = useCallback(async (enabled: boolean) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setEclipsePathError('Cesium globe is not ready yet.');
      return;
    }
    if (!enabled) {
      const existing = eclipsePathDataSourceRef.current;
      if (existing) viewer.dataSources.remove(existing, true);
      eclipsePathDataSourceRef.current = null;
      setShowEclipsePathOnGlobe(false);
      return;
    }
    if (!eclipsePathData || !eclipsePathData.features.length) {
      setEclipsePathError('No central totality/annularity band is available for this date. Calculate a valid eclipse path first.');
      return;
    }
    const selected = {
      type: 'FeatureCollection',
      features: eclipsePathData.features.filter((feature) => {
        const kind = String(feature.properties?.kind ?? '');
        return (kind === 'central_shadow_band' && showEclipseBand) || (kind === 'central_shadow_axis' && showEclipseAxis);
      }),
    };
    const old = eclipsePathDataSourceRef.current;
    if (old) viewer.dataSources.remove(old, true);
    eclipsePathDataSourceRef.current = null;
    if (!selected.features.length) {
      setShowEclipsePathOnGlobe(false);
      setEclipsePathError('Choose the band or centreline before displaying it on Cesium.');
      return;
    }
    try {
      const source = await GeoJsonDataSource.load(selected as unknown as object, {
        clampToGround: true,
        stroke: Color.fromCssColorString('#ff3b35'),
        strokeWidth: 3,
        fill: Color.fromCssColorString('#ff3030').withAlpha(0.30),
        markerSize: 0,
      });
      if (viewer.isDestroyed()) return;
      await viewer.dataSources.add(source);
      eclipsePathDataSourceRef.current = source;
      setShowEclipsePathOnGlobe(true);
      viewer.scene.requestRender();
      setEclipsePathError('');
    } catch (error) {
      setEclipsePathError(`Could not add the eclipse corridor to Cesium: ${errorMessage(error)}`);
    }
  }, [eclipsePathData, showEclipseBand, showEclipseAxis]);

'''
insert_at = app_new.index("  const selectMainMenuEntry = useCallback")
app_new = app_new[:insert_at] + loader + app_new[insert_at:]

menu_branch = app_anchors["map menu branch insertion"]
map_branch = menu_branch + """
    if (entry.id === 'map') {
      setEclipsePathOpen(true);
      setEclipsePathError('');
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setSettingsOpen(false);
      setSettingsLocationPickerOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      void loadEclipsePathForCurrentTime();
      return;
    }
"""
app_new = app_new.replace(menu_branch, map_branch)
app_new = app_new.replace(
    app_anchors["menu callback dependencies"],
    "  }, [openTimeControl, openOptics, openVideoExport, loadEclipsePathForCurrentTime]);"
)

modal = r'''      {eclipsePathOpen && (
        <section className="eclipse-path-overlay" role="dialog" aria-modal="true" aria-label="Eclipse path map">
          <div className="eclipse-path-window">
            <header className="eclipse-path-header">
              <div><span className="eclipse-path-kicker">GLOBAL SHADOW GEOMETRY · SKYFIELD / JPL</span><h2>2D ECLIPSE PATH MAP</h2></div>
              <button type="button" className="eclipse-path-close" onClick={() => setEclipsePathOpen(false)} aria-label="Close eclipse path map">×</button>
            </header>
            <div className="eclipse-path-map-wrap">
              <div className="eclipse-path-world" role="img" aria-label="World map with calculated eclipse path">
                <svg viewBox="0 0 1200 560" preserveAspectRatio="none">
                  <defs><clipPath id="eclipse-path-map-clip"><rect x="0" y="0" width="1200" height="560"/></clipPath></defs>
                  <g clipPath="url(#eclipse-path-map-clip)">
                    {eclipsePathData?.features.map((feature, index) => {
                      const coords = feature.geometry.coordinates as number[][] | number[][][];
                      const points = feature.geometry.type === 'Polygon' ? ((coords as number[][][])[0] ?? []) : (coords as number[][]);
                      const pathD = points.map((point, pointIndex) => `${pointIndex ? 'L' : 'M'}${((point[0] + 180) / 360 * 1200).toFixed(2)},${((90 - point[1]) / 180 * 560).toFixed(2)}`).join(' ') + (feature.geometry.type === 'Polygon' ? ' Z' : '');
                      const isBand = feature.properties.kind === 'central_shadow_band';
                      if ((isBand && !showEclipseBand) || (!isBand && !showEclipseAxis)) return null;
                      return <path key={`${String(feature.properties.kind)}-${index}`} d={pathD} className={isBand ? 'eclipse-path-band' : 'eclipse-path-axis'}/>;
                    })}
                  </g>
                </svg>
                {!eclipsePathData?.features.length && <div className="eclipse-path-map-empty">{eclipsePathLoading ? 'CALCULATING GLOBAL ECLIPSE PATH…' : 'NO CENTRAL ECLIPSE PATH FOR THIS DATE'}</div>}
              </div>
              <div className="eclipse-path-map-caption">WORLD MAP · EQUIRECTANGULAR PROJECTION · WGS84 GROUND GEOMETRY</div>
            </div>
            <div className="eclipse-path-controls">
              <section className="eclipse-path-options">
                <h3>PATH VISIBILITY</h3>
                <label><input type="checkbox" checked={showEclipseBand} onChange={(event) => setShowEclipseBand(event.target.checked)}/><span>Show {eclipsePathData?.properties?.eclipse_type === 'annular' ? 'annularity' : 'totality'} band</span></label>
                <label><input type="checkbox" checked={showEclipseAxis} onChange={(event) => setShowEclipseAxis(event.target.checked)}/><span>Show central eclipse axis</span></label>
                <button type="button" className="eclipse-path-primary" disabled={eclipsePathLoading} onClick={() => void loadEclipsePathForCurrentTime()}>{eclipsePathLoading ? 'CALCULATING…' : 'RECALCULATE FOR SIMULATION DATE'}</button>
              </section>
              <section className="eclipse-path-actions">
                <h3>CESIUM GLOBE OVERLAY</h3>
                <button type="button" className="eclipse-path-toggle" onClick={() => void applyEclipsePathToGlobe(!showEclipsePathOnGlobe)} disabled={!eclipsePathData?.features.length}>{showEclipsePathOnGlobe ? 'REMOVE BAND FROM 3D GLOBE' : 'SHOW BAND ON 3D GLOBE'}</button>
                <p>The corridor is loaded as a dedicated GeoJSON data source and clamped to the Cesium terrain surface.</p>
              </section>
            </div>
            <footer className="eclipse-path-footer">
              <div className="eclipse-path-status" role="status">{eclipsePathError || (eclipsePathData?.features.length ? `ECLIPSE TYPE: ${String(eclipsePathData.properties?.eclipse_type ?? 'CENTRAL').toUpperCase()} · ${String(eclipsePathData.properties?.points ?? '—')} PATH SAMPLES` : 'Choose a simulation date with a central solar eclipse.')}</div>
              <div className="eclipse-path-footer-actions"><button type="button" onClick={() => setEclipsePathOpen(false)}>CLOSE</button></div>
            </footer>
          </div>
        </section>
      )}

'''
app_new = app_new.replace(app_anchors["settings modal insertion"], modal + app_anchors["settings modal insertion"], 1)

# Replace broad removeAll; never erase unrelated overlays/data sources.
app_new = app_new.replace(
    app_anchors["old data source cleanup"],
    "          const previousPathSource = eclipsePathDataSourceRef.current;\n          if (previousPathSource) viewer.dataSources.remove(previousPathSource, true);\n          eclipsePathDataSourceRef.current = null;\n          if (path.features.length > 0) {"
)
app_new = app_new.replace(
    "            if (requestId === requestIdRef.current && !viewer.isDestroyed()) await viewer.dataSources.add(source);",
    "            if (requestId === requestIdRef.current && !viewer.isDestroyed()) { await viewer.dataSources.add(source); eclipsePathDataSourceRef.current = source; }"
)

css = r'''/* ECLIPSE_PATH_MAP_V1 */
.eclipse-path-overlay{position:fixed;z-index:95;inset:0;display:flex;align-items:center;justify-content:center;padding:18px;background:rgba(3,8,20,.86);color:#eef3f8;font-family:'DM Sans','Segoe UI',sans-serif}
.eclipse-path-window{width:min(1280px,100%);max-height:calc(100dvh - 36px);display:flex;flex-direction:column;overflow:hidden;border:1px solid rgba(95,139,177,.65);border-radius:4px;background:#3d3d4c;box-shadow:0 24px 80px rgba(0,0,0,.62)}
.eclipse-path-header{min-height:54px;display:flex;align-items:center;justify-content:space-between;padding:9px 16px;background:#626272;border-bottom:1px solid rgba(255,255,255,.12)}
.eclipse-path-kicker{display:block;color:#9bd5ed;font:800 8px ui-monospace,monospace;letter-spacing:.14em}.eclipse-path-header h2{margin:3px 0 0;color:#fff;font-size:15px;letter-spacing:.05em}
.eclipse-path-close{width:29px;height:29px;border:1px solid #a34a50;border-radius:3px;background:#a72d36;color:#fff;font:800 20px/1 Arial;cursor:pointer}
.eclipse-path-map-wrap{padding:14px 16px 8px;background:#252536}.eclipse-path-world{position:relative;width:100%;height:clamp(280px,54vh,620px);overflow:hidden;border:1px solid #182a3d;background-color:#080c2a;background-image:url('https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a002900/a002915/bluemarble-1024.png');background-size:100% 100%;background-position:center;background-repeat:no-repeat}
.eclipse-path-world svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}.eclipse-path-band{fill:rgba(255,35,38,.44);stroke:#f32831;stroke-width:1.9;vector-effect:non-scaling-stroke}.eclipse-path-axis{fill:none;stroke:#ff3a34;stroke-width:2.5;stroke-linecap:round;stroke-linejoin:round;vector-effect:non-scaling-stroke}
.eclipse-path-map-empty{position:absolute;inset:0;display:grid;place-items:center;background:rgba(4,7,24,.34);color:#fff;font:800 12px ui-monospace,monospace;letter-spacing:.08em;text-shadow:0 2px 6px #000}.eclipse-path-map-caption{padding:5px 0 0;color:#aab8c5;text-align:center;font:700 7px ui-monospace,monospace;letter-spacing:.08em}
.eclipse-path-controls{display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:12px 16px;background:#30303e}.eclipse-path-options,.eclipse-path-actions{min-width:0;padding:10px 12px;border:1px solid rgba(171,183,199,.18);background:rgba(18,23,36,.48)}.eclipse-path-controls h3{margin:0 0 9px;color:#8fd5ec;font:800 9px ui-monospace,monospace;letter-spacing:.08em}.eclipse-path-options label{display:flex;align-items:center;gap:8px;margin:9px 0;color:#e5e9f0;font-size:11px}.eclipse-path-options input{width:14px;height:14px;accent-color:#e23c43}.eclipse-path-primary,.eclipse-path-toggle{width:100%;min-height:34px;margin-top:8px;border:1px solid #5586a1;border-radius:3px;background:#315d78;color:#fff;font:800 8px ui-monospace,monospace;cursor:pointer}.eclipse-path-toggle{background:#387d51;border-color:#4ca36c}.eclipse-path-primary:disabled,.eclipse-path-toggle:disabled{opacity:.45;cursor:not-allowed}.eclipse-path-actions p{margin:8px 0 0;color:#9aa8b8;font-size:9px;line-height:1.5}
.eclipse-path-footer{min-height:48px;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:7px 16px;background:#252536;border-top:1px solid rgba(255,255,255,.12)}.eclipse-path-status{color:#8ed6e7;font:800 8px ui-monospace,monospace;line-height:1.5}.eclipse-path-footer-actions button{min-width:90px;min-height:30px;border:1px solid #677b8d;border-radius:3px;background:#4b6175;color:#fff;font:800 8px ui-monospace,monospace;cursor:pointer}
@media(max-width:700px){.eclipse-path-overlay{padding:7px}.eclipse-path-window{max-height:calc(100dvh - 14px)}.eclipse-path-map-wrap{padding:8px}.eclipse-path-world{height:42vh;min-height:210px}.eclipse-path-controls{grid-template-columns:1fr;padding:8px}.eclipse-path-footer{align-items:flex-start;flex-direction:column}.eclipse-path-footer-actions{width:100%}.eclipse-path-footer-actions button{width:100%}}
'''

# Sanity checks before writing.
if app_new == app or api_new == api:
    raise SystemExit("Patch generation returned no frontend changes. No files written.")
if "GeoJsonDataSource" not in app or "GeoJsonDataSource" not in app_new:
    raise SystemExit("Cesium GeoJsonDataSource is not imported in this App.tsx version. No files written.")
if app_new.count("ECLIPSE_PATH_MAP_V1") < 2 or api_new.count("ECLIPSE_PATH_MAP_V1") != 1:
    raise SystemExit("Patch markers failed validation. No files written.")

changes: dict[Path, str] = {APP: app_new, API: api_new, CSS: css}
if backend_changes:
    changes[BACKEND] = engine_new

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
backup_root = ROOT / ".eclipse-path-map-backups" / stamp
written: list[Path] = []
try:
    for path in changes:
        if path.exists():
            backup = backup_root / path.relative_to(ROOT.parent.parent)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
    for path, content in changes.items():
        temp = path.with_suffix(path.suffix + ".eclipse-path.tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(path)
        written.append(path)
except Exception:
    for path in reversed(written):
        backup = backup_root / path.relative_to(ROOT.parent.parent)
        if backup.exists():
            shutil.copy2(backup, path)
        elif path.exists():
            path.unlink()
    raise

print("ECLIPSE_PATH_MAP_V1 installed successfully.")
print("Modified files:")
for path in changes:
    print(" -", path)
print("Backups:", backup_root)
print("Next: npm run build")
