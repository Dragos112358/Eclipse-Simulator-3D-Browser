#!/usr/bin/env python3
"""Install the first Eclipse Simulator browser shadow-cone controls.

Run from eclipse-web-starter/frontend:
    python3 install_eclipse_shadow_cones_menu_v1.py

The installer modifies only src/App.tsx and src/simulator-menus.css and writes
UTC-timestamped backups before changing either file.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import sys

APP_MARKER = "// ECLIPSE_SHADOW_CONES_MENU_V1"
CSS_MARKER = "/* ECLIPSE_SHADOW_CONES_MENU_V1 */"

IMPORT_OLD = """  Cartesian2,
  Cartesian3,
  CallbackPositionProperty,"""
IMPORT_NEW = """  BoundingSphere,
  Cartesian2,
  Cartesian3,
  CallbackPositionProperty,
  ColorGeometryInstanceAttribute,
  ComponentDatatype,
  Geometry,
  GeometryAttribute,
  GeometryInstance,"""

IMPORT_OLD_2 = """  Matrix4,
  Model,
  Quaternion,
  Math as CesiumMath,"""
IMPORT_NEW_2 = """  Matrix3,
  Matrix4,
  Model,
  PerInstanceColorAppearance,
  Primitive,
  PrimitiveType,
  Quaternion,
  Math as CesiumMath,"""

HELPER_ANCHOR = """function getCelestialFarPlane(mode: CameraMode, overheadHeightM: number): number {
  const visualDistance = getCelestialVisualDistance(mode, overheadHeightM);
  if (mode === 'geo') return 75_000_000;
  if (mode === 'leo') return 20_000_000;
  if (mode === 'overhead') return Math.max(visualDistance * 1.5, overheadHeightM + 12_000_000);
  return visualDistance * 1.6;
}
"""

HELPERS = r'''

// ECLIPSE_SHADOW_CONES_MENU_V1
// Open conical side-surface. The cone is a visual proxy: its axis follows the
// real DE440 ECEF Sun->Moon direction, while its scale matches the simulator's
// 5,000 km / 50,000 km celestial proxy distances so it can be seen with the
// existing camera/depth range. This does not replace the later WGS84 footprint.
const UMBRA_CONE_COLOR = new Color(0.32, 0.12, 0.10, 0.34);
const PENUMBRA_CONE_COLOR = new Color(0.95, 0.48, 0.14, 0.20);

function createOpenConeGeometry(length: number, baseRadius: number, tipRadius: number, segments = 72): Geometry {
  const safeLength = Math.max(1, length);
  const safeBase = Math.max(0.01, baseRadius);
  const safeTip = Math.max(0, tipRadius);
  const vertexCount = (segments + 1) * 2;
  const positions = new Float64Array(vertexCount * 3);
  const normals = new Float32Array(vertexCount * 3);
  const indices = new Uint16Array(segments * 6);
  const halfLength = safeLength * 0.5;
  const slope = (safeTip - safeBase) / safeLength;
  const normalLength = Math.hypot(1, slope);

  for (let i = 0; i <= segments; i += 1) {
    const angle = (i / segments) * Math.PI * 2;
    const cosine = Math.cos(angle);
    const sine = Math.sin(angle);
    const offset = i * 6;
    positions[offset] = cosine * safeBase;
    positions[offset + 1] = sine * safeBase;
    positions[offset + 2] = -halfLength;
    positions[offset + 3] = cosine * safeTip;
    positions[offset + 4] = sine * safeTip;
    positions[offset + 5] = halfLength;

    const nx = cosine / normalLength;
    const ny = sine / normalLength;
    const nz = -slope / normalLength;
    normals[offset] = nx;
    normals[offset + 1] = ny;
    normals[offset + 2] = nz;
    normals[offset + 3] = nx;
    normals[offset + 4] = ny;
    normals[offset + 5] = nz;

    if (i < segments) {
      const bottom = i * 2;
      const top = bottom + 1;
      const nextBottom = bottom + 2;
      const nextTop = bottom + 3;
      const indexOffset = i * 6;
      // Winding faces the outside of the open conical shell.
      indices[indexOffset] = bottom;
      indices[indexOffset + 1] = nextBottom;
      indices[indexOffset + 2] = top;
      indices[indexOffset + 3] = nextBottom;
      indices[indexOffset + 4] = nextTop;
      indices[indexOffset + 5] = top;
    }
  }

  return new Geometry({
    attributes: {
      position: new GeometryAttribute({
        componentDatatype: ComponentDatatype.DOUBLE,
        componentsPerAttribute: 3,
        values: positions,
      }),
      normal: new GeometryAttribute({
        componentDatatype: ComponentDatatype.FLOAT,
        componentsPerAttribute: 3,
        values: normals,
      }),
    },
    indices,
    primitiveType: PrimitiveType.TRIANGLES,
    boundingSphere: BoundingSphere.fromVertices(positions),
  });
}

function makeConeModelMatrix(start: Cartesian3, end: Cartesian3): Matrix4 {
  const axis = Cartesian3.subtract(end, start, new Cartesian3());
  const length = Cartesian3.magnitude(axis);
  if (!Number.isFinite(length) || length < 1) return Matrix4.clone(Matrix4.IDENTITY);
  Cartesian3.divideByScalar(axis, length, axis);
  const reference = Math.abs(axis.z) < 0.92 ? Cartesian3.UNIT_Z : Cartesian3.UNIT_Y;
  const right = Cartesian3.normalize(Cartesian3.cross(reference, axis, new Cartesian3()), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.cross(axis, right, new Cartesian3()), new Cartesian3());
  const rotation = new Matrix3();
  Matrix3.setColumn(rotation, 0, right, rotation);
  Matrix3.setColumn(rotation, 1, up, rotation);
  Matrix3.setColumn(rotation, 2, axis, rotation);
  const midpoint = Cartesian3.midpoint(start, end, new Cartesian3());
  return Matrix4.fromRotationTranslation(rotation, midpoint, new Matrix4());
}

function addOpenConePrimitive(
  viewer: Viewer,
  start: Cartesian3,
  end: Cartesian3,
  baseRadius: number,
  tipRadius: number,
  color: Color,
): Primitive {
  const length = Cartesian3.distance(start, end);
  const instance = new GeometryInstance({
    geometry: createOpenConeGeometry(length, baseRadius, tipRadius),
    attributes: { color: ColorGeometryInstanceAttribute.fromColor(color) },
  });
  const primitive = new Primitive({
    geometryInstances: instance,
    appearance: new PerInstanceColorAppearance({ translucent: true, closed: false, flat: true }),
    modelMatrix: makeConeModelMatrix(start, end),
    asynchronous: false,
  });
  viewer.scene.primitives.add(primitive);
  return primitive;
}

function relativeGeometryChange(previous: number, next: number): number {
  if (!Number.isFinite(previous) || previous <= 0) return Number.POSITIVE_INFINITY;
  return Math.abs(next - previous) / previous;
}
'''

STATE_ANCHOR = """  const viewerRef = useRef<Viewer | null>(null);
  const eclipsePathDataSourceRef = useRef<GeoJsonDataSource | null>(null);"""
STATE_NEW = """  const viewerRef = useRef<Viewer | null>(null);
  const umbraConePrimitiveRef = useRef<Primitive | null>(null);
  const penumbraConePrimitiveRef = useRef<Primitive | null>(null);
  const umbraConeGeometryRef = useRef({ length: 0, baseRadius: 0, tipRadius: 0 });
  const penumbraConeGeometryRef = useRef({ length: 0, baseRadius: 0, tipRadius: 0 });
  const showUmbraConeRef = useRef(false);
  const showPenumbraConeRef = useRef(false);
  const eclipsePathDataSourceRef = useRef<GeoJsonDataSource | null>(null);"""

STATE_UI_ANCHOR = """  const [mainMenuOpen, setMainMenuOpen] = useState(false);
  const [locationPlacementOpen, setLocationPlacementOpen] = useState(false);"""
STATE_UI_NEW = """  const [mainMenuOpen, setMainMenuOpen] = useState(false);
  const [overlaysVisualsOpen, setOverlaysVisualsOpen] = useState(false);
  const [showUmbraCone, setShowUmbraCone] = useState(false);
  const [showPenumbraCone, setShowPenumbraCone] = useState(false);
  const [locationPlacementOpen, setLocationPlacementOpen] = useState(false);"""

PRE_RENDER_ANCHOR = """        // Saturn's ring billboard shares exactly the same per-frame proxy centre as Saturn.
        const saturnPosition = celestialRenderPositionsRef.current.Saturn;"""

PRE_RENDER_CODE = r'''        // ECLIPSE_SHADOW_CONES_MENU_V1
        // The real celestial ECEF targets are used for axis and physical cone
        // ratios. Their centres are then mapped to the same camera-relative
        // visual distance used by the existing Sun/Moon proxy entities.
        const sunTargetEcef = targets.Sun;
        const moonTargetEcef = targets.Moon;
        if (sunTargetEcef && moonTargetEcef) {
          const sunMoonVector = Cartesian3.subtract(moonTargetEcef, sunTargetEcef, new Cartesian3());
          const sunMoonDistanceM = Cartesian3.magnitude(sunMoonVector);
          const cameraToMoonDistanceM = Cartesian3.distance(cameraWorldPosition, moonTargetEcef);
          const moonProxyPosition = celestialRenderPositionsRef.current.Moon;
          const sunData = celestialPositionsRef.current.Sun;
          const moonData = celestialPositionsRef.current.Moon;

          if (sunMoonDistanceM > 1 && cameraToMoonDistanceM > 1 && moonProxyPosition && sunData && moonData) {
            Cartesian3.divideByScalar(sunMoonVector, sunMoonDistanceM, sunMoonVector);
            const visualScale = visualDistance / cameraToMoonDistanceM;
            const sunRadiusM = Math.max(1, sunData.physical_radius_km * 1000);
            const moonRadiusM = Math.max(1, moonData.physical_radius_km * 1000);
            const umbraLengthM = moonRadiusM * sunMoonDistanceM / Math.max(1, sunRadiusM - moonRadiusM);
            const umbraVisualLength = Math.min(umbraLengthM * visualScale, getCelestialFarPlane(cameraModeRef.current, overheadCameraHeightRef.current) * 0.82);
            const moonVisualRadius = moonRadiusM * visualScale;
            const umbraEnd = Cartesian3.add(
              moonProxyPosition,
              Cartesian3.multiplyByScalar(sunMoonVector, umbraVisualLength, new Cartesian3()),
              new Cartesian3(),
            );

            const updateCone = (
              primitiveRef: { current: Primitive | null },
              geometryRef: { current: { length: number; baseRadius: number; tipRadius: number } },
              enabled: boolean,
              start: Cartesian3,
              end: Cartesian3,
              baseRadius: number,
              tipRadius: number,
              color: Color,
            ) => {
              const coneLength = Cartesian3.distance(start, end);
              if (!enabled || !Number.isFinite(coneLength) || coneLength < 1) {
                if (primitiveRef.current) primitiveRef.current.show = false;
                return;
              }

              const previous = geometryRef.current;
              const rebuild = !primitiveRef.current ||
                relativeGeometryChange(previous.length, coneLength) > 0.015 ||
                relativeGeometryChange(previous.baseRadius, baseRadius) > 0.015 ||
                relativeGeometryChange(Math.max(previous.tipRadius, 0.01), Math.max(tipRadius, 0.01)) > 0.015;

              if (rebuild) {
                if (primitiveRef.current) current.scene.primitives.remove(primitiveRef.current);
                primitiveRef.current = addOpenConePrimitive(current, start, end, baseRadius, tipRadius, color);
                geometryRef.current = { length: coneLength, baseRadius, tipRadius };
              } else {
                primitiveRef.current.modelMatrix = makeConeModelMatrix(start, end);
                primitiveRef.current.show = true;
              }
            };

            updateCone(
              umbraConePrimitiveRef,
              umbraConeGeometryRef,
              showUmbraConeRef.current,
              moonProxyPosition,
              umbraEnd,
              moonVisualRadius,
              0,
              UMBRA_CONE_COLOR,
            );

            // Match the Unreal penumbra cone's extent: terminate near the Earth
            // when the axis points toward it; otherwise show a bounded deep-space
            // segment. The virtual apex controls the correct diverging slope.
            const earthToMoonProxy = Cartesian3.negate(moonProxyPosition, new Cartesian3());
            const earthAlongAxis = Cartesian3.dot(earthToMoonProxy, sunMoonVector);
            const earthPerpendicular = Cartesian3.subtract(
              earthToMoonProxy,
              Cartesian3.multiplyByScalar(sunMoonVector, earthAlongAxis, new Cartesian3()),
              new Cartesian3(),
            );
            const earthRadiusM = Ellipsoid.WGS84.maximumRadius;
            const axisHitsEarth = earthAlongAxis > 0 && Cartesian3.magnitudeSquared(earthPerpendicular) <= earthRadiusM * earthRadiusM;
            const rawPenumbraLength = earthAlongAxis > 0
              ? earthAlongAxis + earthRadiusM * (axisHitsEarth ? 0.5 : 1.0)
              : 400_000_000 * visualScale;
            const penumbraMaxLength = getCelestialFarPlane(cameraModeRef.current, overheadCameraHeightRef.current) * 0.82;
            const penumbraVisualLength = clamp(rawPenumbraLength, 1, penumbraMaxLength);
            const virtualPenumbraLength = moonRadiusM * sunMoonDistanceM / (sunRadiusM + moonRadiusM) * visualScale;
            const penumbraTipRadius = moonVisualRadius * ((virtualPenumbraLength + penumbraVisualLength) / Math.max(1, virtualPenumbraLength));
            const penumbraEnd = Cartesian3.add(
              moonProxyPosition,
              Cartesian3.multiplyByScalar(sunMoonVector, penumbraVisualLength, new Cartesian3()),
              new Cartesian3(),
            );

            updateCone(
              penumbraConePrimitiveRef,
              penumbraConeGeometryRef,
              showPenumbraConeRef.current,
              moonProxyPosition,
              penumbraEnd,
              moonVisualRadius,
              penumbraTipRadius,
              PENUMBRA_CONE_COLOR,
            );
          }
        }

'''

TOOLBAR_ANCHOR = """          <button type="button" className=\"tool-button camera-perspectives-launch\" onClick={() => { setCameraPerspectivesOpen(true); setMainMenuOpen(false); }} title=\"Choose one of six camera perspectives\">
            <span className=\"tool-icon\">◉</span>
            <span className=\"tool-caption\">CAMERAS</span>
          </button>
</nav>"""
TOOLBAR_NEW = """          <button type=\"button\" className=\"tool-button camera-perspectives-launch\" onClick={() => { setCameraPerspectivesOpen(true); setMainMenuOpen(false); setOverlaysVisualsOpen(false); }} title=\"Choose one of six camera perspectives\">
            <span className=\"tool-icon\">◉</span>
            <span className=\"tool-caption\">CAMERAS</span>
          </button>
          <button
            type=\"button\"
            className={`tool-button overlays-visuals-launch ${overlaysVisualsOpen ? 'selected' : ''}`}
            onClick={() => { setOverlaysVisualsOpen((value) => !value); setMainMenuOpen(false); }}
            aria-expanded={overlaysVisualsOpen}
            aria-controls=\"overlays-visuals-panel\"
            title=\"Show or hide eclipse shadow cones\"
          >
            <span className=\"tool-icon\">◌</span>
            <span className=\"tool-caption\">VISUALS</span>
          </button>
</nav>"""

PANEL_ANCHOR = """      {mainMenuOpen && (
        <aside className=\"main-menu-panel\" id=\"simulator-main-menu\" aria-label=\"Main simulator menu\">"""
PANEL_NEW = """      {overlaysVisualsOpen && (
        <aside className=\"overlays-visuals-panel\" id=\"overlays-visuals-panel\" aria-label=\"Overlays and visuals\" role=\"dialog\">
          <header className=\"overlays-visuals-header\">
            <span>OVERLAYS &amp; VISUALS</span>
            <button type=\"button\" onClick={() => setOverlaysVisualsOpen(false)} aria-label=\"Close overlays and visuals\">×</button>
          </header>
          <div className=\"overlays-visuals-content\">
            <section className=\"overlays-visuals-section\" aria-labelledby=\"umbra-cone-heading\">
              <h3 id=\"umbra-cone-heading\">UMBRA CONE SETTINGS</h3>
              <label className=\"overlays-visuals-row\">
                <span>Full Umbra Cone (3D)</span>
                <input
                  type=\"checkbox\"
                  checked={showUmbraCone}
                  onChange={(event) => {
                    const enabled = event.target.checked;
                    showUmbraConeRef.current = enabled;
                    setShowUmbraCone(enabled);
                    const active = viewerRef.current;
                    if (active && !active.isDestroyed()) active.scene.requestRender();
                  }}
                />
              </label>
            </section>
            <section className=\"overlays-visuals-section\" aria-labelledby=\"penumbra-cone-heading\">
              <h3 id=\"penumbra-cone-heading\">PENUMBRA CONE SETTINGS</h3>
              <label className=\"overlays-visuals-row\">
                <span>Full Penumbra Cone (3D)</span>
                <input
                  type=\"checkbox\"
                  checked={showPenumbraCone}
                  onChange={(event) => {
                    const enabled = event.target.checked;
                    showPenumbraConeRef.current = enabled;
                    setShowPenumbraCone(enabled);
                    const active = viewerRef.current;
                    if (active && !active.isDestroyed()) active.scene.requestRender();
                  }}
                />
              </label>
            </section>
            <p className=\"overlays-visuals-note\">Live DE440 geometry · camera-scaled 3D cone display. WGS84 surface projections are a separate next step.</p>
          </div>
        </aside>
      )}

      {mainMenuOpen && (
        <aside className=\"main-menu-panel\" id=\"simulator-main-menu\" aria-label=\"Main simulator menu\">"""

MAIN_MENU_BUTTON_OLD = """          onClick={() => setMainMenuOpen((value) => !value)}
          aria-expanded={mainMenuOpen}"""
MAIN_MENU_BUTTON_NEW = """          onClick={() => { setMainMenuOpen((value) => !value); setOverlaysVisualsOpen(false); }}
          aria-expanded={mainMenuOpen}"""

CLEANUP_ANCHOR = """      if (viewer && !viewer.isDestroyed()) viewer.destroy();
      viewerRef.current = null;"""
CLEANUP_NEW = """      if (viewer && !viewer.isDestroyed()) viewer.destroy();
      umbraConePrimitiveRef.current = null;
      penumbraConePrimitiveRef.current = null;
      umbraConeGeometryRef.current = { length: 0, baseRadius: 0, tipRadius: 0 };
      penumbraConeGeometryRef.current = { length: 0, baseRadius: 0, tipRadius: 0 };
      viewerRef.current = null;"""

CSS = r'''

/* ECLIPSE_SHADOW_CONES_MENU_V1 */
.overlays-visuals-panel {
  position: absolute;
  z-index: 21;
  top: 0;
  left: clamp(210px, 34vw, 570px);
  display: flex;
  flex-direction: column;
  width: min(402px, calc(100vw - 230px));
  max-height: min(82dvh, 760px);
  overflow: hidden;
  border: 1px solid rgba(147, 190, 213, .52);
  border-radius: 0 0 5px 5px;
  background: rgba(26, 31, 57, .94);
  color: #eef4fa;
  box-shadow: 0 18px 48px rgba(0,0,0,.42);
  backdrop-filter: blur(12px);
  font-family: 'DM Sans', sans-serif;
}
.overlays-visuals-header {
  min-height: 39px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 13px;
  border-bottom: 1px solid rgba(190, 209, 229, .18);
  background: rgba(92, 96, 111, .88);
  color: #fff;
  font: 800 12px/1 'DM Sans', sans-serif;
  letter-spacing: .06em;
}
.overlays-visuals-header button {
  width: 25px;
  height: 25px;
  border: 0;
  background: transparent;
  color: #ff2638;
  font: 900 20px/1 Arial, sans-serif;
  cursor: pointer;
}
.overlays-visuals-content {
  min-height: 0;
  overflow-y: auto;
  padding: 0 12px 12px;
  scrollbar-width: thin;
  scrollbar-color: #68758a rgba(0,0,0,.12);
}
.overlays-visuals-section { margin: 0; }
.overlays-visuals-section h3 {
  margin: 0 -12px;
  padding: 8px 13px 7px;
  background: rgba(111, 116, 132, .78);
  color: #f0f3f8;
  font: 800 10px/1.2 'DM Sans', sans-serif;
  letter-spacing: .03em;
}
.overlays-visuals-row {
  min-height: 43px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid rgba(212, 219, 231, .23);
  color: #e4e9f1;
  font: 500 12px/1.35 'DM Sans', sans-serif;
  cursor: pointer;
}
.overlays-visuals-row input {
  width: 14px;
  height: 14px;
  margin: 0 2px 0 0;
  accent-color: #66d85e;
  cursor: pointer;
}
.overlays-visuals-note {
  margin: 10px 2px 0;
  color: #9eafc2;
  font: 9px/1.5 ui-monospace, monospace;
}
.overlays-visuals-launch.selected .tool-icon { color: #63e35d; }
@media (max-width: 760px) {
  .overlays-visuals-panel {
    top: 76px;
    left: 10px;
    width: min(402px, calc(100vw - 20px));
    max-height: calc(100dvh - 88px);
    border-radius: 5px;
  }
  .overlays-visuals-row { min-height: 42px; font-size: 11px; }
}
@media (max-width: 480px) {
  .overlays-visuals-panel { top: 68px; max-height: calc(100dvh - 78px); }
  .overlays-visuals-header { min-height: 35px; }
}
'''


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"Anchor '{label}' expected exactly once; found {count}.")
    return text.replace(old, new, 1)


def patch_app(text: str) -> str:
    if APP_MARKER in text:
        return text
    text = replace_once(text, IMPORT_OLD, IMPORT_NEW, "Cesium geometry imports A")
    text = replace_once(text, IMPORT_OLD_2, IMPORT_NEW_2, "Cesium geometry imports B")
    text = replace_once(text, HELPER_ANCHOR, HELPER_ANCHOR + HELPERS, "celestial visual helper insertion")
    text = replace_once(text, STATE_ANCHOR, STATE_NEW, "viewer primitive refs")
    text = replace_once(text, STATE_UI_ANCHOR, STATE_UI_NEW, "overlay panel state")
    text = replace_once(text, PRE_RENDER_ANCHOR, PRE_RENDER_CODE + PRE_RENDER_ANCHOR, "celestial preRender cone updater")
    text = replace_once(text, TOOLBAR_ANCHOR, TOOLBAR_NEW, "toolbar visuals button")
    text = replace_once(text, PANEL_ANCHOR, PANEL_NEW, "overlays visuals panel JSX")
    text = replace_once(text, MAIN_MENU_BUTTON_OLD, MAIN_MENU_BUTTON_NEW, "main menu closes visuals panel")
    text = replace_once(text, CLEANUP_ANCHOR, CLEANUP_NEW, "viewer cleanup for cone primitives")
    # The helper is deliberately placed before component state, and its marker
    # is also our idempotence check for the App file.
    return text


def patch_css(text: str) -> str:
    if CSS_MARKER in text:
        return text
    return text.rstrip() + "\n" + CSS + "\n"


def main() -> int:
    root = Path.cwd()
    app_path = root / "src" / "App.tsx"
    css_path = root / "src" / "simulator-menus.css"
    if not app_path.is_file() or not css_path.is_file():
        print("ERROR: Run this script from eclipse-web-starter/frontend (src/App.tsx and src/simulator-menus.css must exist).", file=sys.stderr)
        return 2

    app_original = app_path.read_text(encoding="utf-8-sig")
    css_original = css_path.read_text(encoding="utf-8-sig")
    app_done = APP_MARKER in app_original
    css_done = CSS_MARKER in css_original
    if app_done and css_done:
        print("Eclipse shadow-cone menu V1 is already installed. No changes made.")
        return 0
    if app_done != css_done:
        print("ERROR: Partial V1 installation detected. Restore the matching backups before retrying.", file=sys.stderr)
        return 3

    try:
        app_updated = patch_app(app_original)
        css_updated = patch_css(css_original)
    except RuntimeError as error:
        print(f"ERROR: {error}\nNo files were changed.", file=sys.stderr)
        return 4

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    app_backup = app_path.with_name(f"App.tsx.backup_shadow_cones_v1_{timestamp}")
    css_backup = css_path.with_name(f"simulator-menus.css.backup_shadow_cones_v1_{timestamp}")
    app_backup.write_text(app_original, encoding="utf-8", newline="")
    css_backup.write_text(css_original, encoding="utf-8", newline="")

    try:
        app_path.write_text(app_updated, encoding="utf-8", newline="")
        css_path.write_text(css_updated, encoding="utf-8", newline="")
    except Exception:
        # Best-effort restore if writing either target fails.
        app_path.write_text(app_original, encoding="utf-8", newline="")
        css_path.write_text(css_original, encoding="utf-8", newline="")
        raise

    print("SUCCESS: Eclipse shadow-cone controls installed.")
    print(f"Backup: {app_backup.name}")
    print(f"Backup: {css_backup.name}")
    print("Added: Full Umbra Cone (3D) and Full Penumbra Cone (3D).")
    print("The cone axes use live DE440 Sun->Moon ECEF directions and follow the existing camera-scaled celestial proxies.")
    print("WGS84 surface projections and antumbra are intentionally not included in this first step.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
