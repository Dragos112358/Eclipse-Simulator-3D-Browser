#!/usr/bin/env python3
"""Move the custom star catalogue onto an effectively infinite celestial sphere.

Run from eclipse-web-starter/frontend (or put this script in that directory):
    python refine_stellar_sphere_and_occlusion_v2.py

Changes:
- Replaces the 50 km camera shell with a 100-billion-metre sky sphere.
- Uses apparent RA/Dec transformed directly to Earth-fixed ECEF directions,
  so star positions do not drift/parallax when the camera moves between modes.
- Enables Cesium terrain depth testing while the star/constellation overlay is active,
  then restores the previous setting when the overlay is hidden/destroyed.
- Draws a subtle, independently pulsing halo for bright stars and adds a twinkle toggle.
- Keeps stars visible in orbital/space-height camera positions even when the subpoint is in daylight.
- Updates the original installer template so a later reinstall does not restore the 50 km renderer.

The script edits local files only and creates timestamped backups.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

MODULE_MARKER = "STELLAR_INFINITE_SKY_SPHERE_V2"
APP_MARKER = "STELLAR_SKY_TWINKLE_AND_OCCLUSION_V2"


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return text.replace(old, new, 1)


def patch_star_field(source: str) -> str:
    if MODULE_MARKER in source:
        return source

    # Upgrade a module that was already transformed by the previous V1 installer.
    # V1 accidentally added the huge radius around cameraPosition instead of Earth
    # centre. Correct the origin in both stars and constellation-name anchors.
    if "STELLAR_INFINITE_SKY_SPHERE_V1" in source:
        source = re.sub(
            r"(?m)^\s*const cameraX = cameraPosition\.x;\n\s*const cameraY = cameraPosition\.y;\n\s*const cameraZ = cameraPosition\.z;\n",
            "", source, count=1,
        )
        source = source.replace("cameraX + radius * direction.x", "radius * direction.x")
        source = source.replace("cameraY + radius * direction.y", "radius * direction.y")
        source = source.replace("cameraZ + radius * direction.z", "radius * direction.z")
        source = source.replace("cameraX + radius * x", "radius * x")
        source = source.replace("cameraY + radius * y", "radius * y")
        source = source.replace("cameraZ + radius * z", "radius * z")
        source = source.replace("  private starDirections = new Map<string, Cartesian3>();\n", "")
        source = source.replace("    this.starDirections.clear();\n", "")
        source = source.replace("      this.starDirections.set(star.name, direction);\n", "")
        source = source.replace(
            "// STELLAR_INFINITE_SKY_SPHERE_V1",
            "// STELLAR_INFINITE_SKY_SPHERE_V1\n// " + MODULE_MARKER,
            1,
        )
        source = source.replace(
            "The observer-centred shell preserves celestial directions without camera parallax.",
            "The Earth-centred shell preserves a fixed celestial sphere across ground and orbital cameras.",
        )
        if "cameraX + radius" in source or "cameraY + radius" in source or "cameraZ + radius" in source:
            raise RuntimeError("Could not fully convert the V1 camera-centred star positions to Earth-centred ECEF.")
        return source

    source = replace_once(
        source,
        "// User star catalogue (RA/Dec J2000) + camera-centred sky shell and constellation figures.",
        "// User star catalogue (RA/Dec J2000) on an effectively infinite, Earth-centred celestial sphere.\n// " + MODULE_MARKER,
        "Star-field module header",
    )
    source = replace_once(
        source,
        "export const STAR_FIELD_SHELL_RADIUS_M = 50_000;",
        "// 100,000,000 km: visually infinite at every supported Earth/orbit camera distance.\n// The observer-centred shell preserves celestial directions without camera parallax.\nexport const STAR_FIELD_SHELL_RADIUS_M = 100_000_000_000;",
        "Star-field shell radius",
    )

    source = replace_once(
        source,
        "type StarHandle = { star: StarCatalogEntry; point: PointPrimitive; position: Cartesian3; baseColor: Color };\ntype LineHandle = { segment: StarConstellationSegment; polyline: Polyline };",
        """type StarHandle = {
  star: StarCatalogEntry;
  point: PointPrimitive;
  haloPoint?: PointPrimitive;
  position: Cartesian3;
  direction: Cartesian3;
  baseColor: Color;
  basePixelSize: number;
  twinklePhase: number;
  twinkleRate: number;
};
type LineHandle = { segment: StarConstellationSegment; polyline: Polyline };""",
        "Star and line handle types",
    )

    source = replace_once(
        source,
        "  private starPositions = new Map<string, Cartesian3>();\n  private destroyed = false;\n  private starsVisible = true;",
        "  private starPositions = new Map<string, Cartesian3>();\n  private readonly originalTerrainDepthTest: boolean;\n  private destroyed = false;\n  private starsVisible = true;\n  private twinkleEnabled = true;",
        "Star-field runtime state",
    )

    source = replace_once(
        source,
        """  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.lineCollection = viewer.scene.primitives.add(new PolylineCollection()) as PolylineCollection;
    this.pointCollection = viewer.scene.primitives.add(new PointPrimitiveCollection()) as PointPrimitiveCollection;
    this.labelCollection = viewer.scene.primitives.add(new LabelCollection()) as LabelCollection;
    this.viewer.scene.preUpdate.addEventListener(this.onPreUpdate);
  }""",
        """  constructor(viewer: Viewer) {
    this.viewer = viewer;
    this.originalTerrainDepthTest = viewer.scene.globe.depthTestAgainstTerrain;
    this.lineCollection = viewer.scene.primitives.add(new PolylineCollection()) as PolylineCollection;
    this.pointCollection = viewer.scene.primitives.add(new PointPrimitiveCollection()) as PointPrimitiveCollection;
    this.labelCollection = viewer.scene.primitives.add(new LabelCollection()) as LabelCollection;
    this.viewer.scene.preUpdate.addEventListener(this.onPreUpdate);
    this.applyTerrainOcclusion();
  }""",
        "Star-field constructor",
    )

    source = replace_once(
        source,
        """  setStarsVisible(visible: boolean): void { this.starsVisible = visible; this.requestRender(); }
  setStarNamesVisible(visible: boolean): void { this.starNamesVisible = visible; this.requestRender(); }
  setCatalogueIdsVisible(visible: boolean): void { this.catalogueIdsVisible = visible; this.requestRender(); }
  setConstellationLinesVisible(visible: boolean): void { this.constellationLinesVisible = visible; this.requestRender(); }
  setConstellationNamesVisible(visible: boolean): void { this.constellationNamesVisible = visible; this.requestRender(); }""",
        """  setStarsVisible(visible: boolean): void { this.starsVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setTwinkleEnabled(enabled: boolean): void { this.twinkleEnabled = enabled; this.requestRender(); }
  setStarNamesVisible(visible: boolean): void { this.starNamesVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setCatalogueIdsVisible(visible: boolean): void { this.catalogueIdsVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setConstellationLinesVisible(visible: boolean): void { this.constellationLinesVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setConstellationNamesVisible(visible: boolean): void { this.constellationNamesVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }""",
        "Star-field visibility setters",
    )

    source = replace_once(
        source,
        """      this.viewer.scene.preUpdate.removeEventListener(this.onPreUpdate);
      this.viewer.scene.primitives.remove(this.lineCollection);""",
        """      this.viewer.scene.preUpdate.removeEventListener(this.onPreUpdate);
      this.viewer.scene.globe.depthTestAgainstTerrain = this.originalTerrainDepthTest;
      this.viewer.scene.primitives.remove(this.lineCollection);""",
        "Star-field cleanup depth restore",
    )

    source = replace_once(
        source,
        """    this.starPositions.clear();
  }

  private isValidStar""",
        """    this.starPositions.clear();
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

  private isValidStar""",
        "Terrain-occlusion helper",
    )

    old_star_loop = """    for (const star of stars) {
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
    }"""
    new_star_loop = """    for (const star of stars) {
      const alpha = clamp(0.92 - Math.max(0, star.magnitude) * 0.105, 0.30, 0.94);
      const baseColor = colorForBv(star.colorIndex, alpha);
      const pixelSize = clamp(2.75 - (star.magnitude + 1.5) * 0.28, 0.85, 3.8);
      const position = new Cartesian3();
      const direction = new Cartesian3();
      // A soft low-alpha halo gives bright stars a visible stellar glow.
      // The core is added after its halo so it remains crisp.
      const haloPoint = star.magnitude <= 2.2
        ? this.pointCollection.add({
            position,
            pixelSize: pixelSize * 3.2,
            color: baseColor.withAlpha(alpha * 0.10),
            outlineWidth: 0,
            disableDepthTestDistance: 0.0,
            show: this.starsVisible,
          })
        : undefined;
      const point = this.pointCollection.add({
        position,
        pixelSize,
        color: baseColor,
        outlineColor: Color.WHITE.withAlpha(0.34),
        outlineWidth: 0.35,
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
        star, point, haloPoint, position, direction, baseColor,
        basePixelSize: pixelSize, twinklePhase: phase, twinkleRate: rate,
      });
      this.starPositions.set(star.name, position);
    }"""
    source = replace_once(source, old_star_loop, new_star_loop, "Star rendering loop")

    # The per-polyline material ownership fix must remain in place.
    shared_material = """    const lineMaterial = Material.fromType(Material.ColorType, {
      color: Color.fromCssColorString('#8ac9ff').withAlpha(0.52),
    });
    const groupMembers = new Map<string, Set<string>>();"""
    if shared_material in source:
        source = replace_once(
            source,
            shared_material,
            """    // STELLAR_LINE_MATERIAL_OWNERSHIP_FIX_V1
    // A PolylineCollection owns/destroys each polyline material independently.
    const groupMembers = new Map<string, Set<string>>();""",
            "Shared line material block",
        )
    old_per_line = """        width: 1.05,
        material: lineMaterial,
        show: this.constellationLinesVisible,
      });
      this.lineHandles.push({ segment, polyline });"""
    fixed_per_line = """        width: 1.05,
        material: Material.fromType(Material.ColorType, {
          color: Color.fromCssColorString('#8ac9ff').withAlpha(0.52),
        }),
        show: this.constellationLinesVisible,
      });
      this.lineHandles.push({ segment, polyline });"""
    if old_per_line in source:
        source = replace_once(source, old_per_line, fixed_per_line, "Per-polyline material ownership")
    elif fixed_per_line not in source:
        raise RuntimeError("Constellation line material block did not match a known safe version.")

    source = replace_once(
        source,
        """      pixelOffset: new Cartesian2(0, -7),
      show: false,""",
        """      pixelOffset: new Cartesian2(0, -7),
      disableDepthTestDistance: 0.0,
      show: false,""",
        "Label terrain depth testing",
    )

    # The old update() is the final class method; replace it as one bounded tail.
    update_start = source.find("  private update(time: JulianDate): void {")
    if update_start < 0:
        raise RuntimeError("Star-field update method anchor was not found.")
    replacement_update = r'''  private update(time: JulianDate): void {
    if (this.destroyed || !this.isVisible() || this.viewer.isDestroyed()) return;

    const cameraPosition = this.viewer.camera.positionWC;
    const cartographic = Cartographic.fromCartesian(cameraPosition, Ellipsoid.WGS84);
    const hasGeodeticPosition = Boolean(
      cartographic && Number.isFinite(cartographic.latitude) && Number.isFinite(cartographic.longitude),
    );
    const latitudeDegrees = hasGeodeticPosition ? cartographic!.latitude / DEG : 0;
    const longitudeDegrees = hasGeodeticPosition ? cartographic!.longitude / DEG : 0;
    const cameraHeight = hasGeodeticPosition ? cartographic!.height : Number.POSITIVE_INFINITY;
    const date = JulianDate.toDate(time);
    const inSpaceCamera = cameraHeight > 100_000;

    // Atmospheric ground observations keep the natural twilight fade. Above
    // 100 km the atmosphere is no longer the observing medium, so stars remain
    // visible even when the satellite's Earth subpoint is in daylight.
    const sunAltitude = hasGeodeticPosition
      ? solarAltitudeDegrees(date, latitudeDegrees, longitudeDegrees)
      : -90;
    const nightFactor = inSpaceCamera ? 1 : clamp((-sunAltitude - 3.0) / 12.0, 0, 1);
    const starLayerVisible = nightFactor > 0.015;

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
      // PointPrimitive clones positions on assignment; refresh both the halo and core.
      handle.point.position = handle.position;
      if (handle.haloPoint) handle.haloPoint.position = handle.position;

      const wave = 0.5 + 0.5 * Math.sin(wallSeconds * handle.twinkleRate + handle.twinklePhase);
      const shimmer = this.twinkleEnabled ? (0.72 + 0.28 * wave) : 1.0;
      const sizePulse = this.twinkleEnabled ? (0.90 + 0.24 * wave) : 1.0;
      handle.point.show = this.starsVisible && starLayerVisible;
      handle.point.pixelSize = handle.basePixelSize * sizePulse;
      handle.point.color = handle.baseColor.withAlpha(handle.baseColor.alpha * nightFactor * shimmer);
      if (handle.haloPoint) {
        handle.haloPoint.show = this.starsVisible && starLayerVisible;
        handle.haloPoint.pixelSize = handle.basePixelSize * (2.7 + 1.0 * wave);
        handle.haloPoint.color = handle.baseColor.withAlpha(
          this.twinkleEnabled ? nightFactor * (0.045 + 0.085 * wave) : nightFactor * 0.075,
        );
      }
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
'''
    source = source[:update_start] + replacement_update
    return source


def _insert_line_after_regex(source: str, pattern: str, insertion: str, label: str) -> str:
    matches = list(re.finditer(pattern, source, flags=re.MULTILINE))
    if len(matches) != 1:
        raise RuntimeError(f"{label}: expected one insertion anchor, found {len(matches)}.")
    match = matches[0]
    return source[:match.end()] + insertion + source[match.end():]


def _replace_const_statement(source: str, variable: str, replacement: str, label: str) -> str:
    lines = source.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if re.match(rf"^[ \t]*const\s+{re.escape(variable)}\s*=", line)]
    if len(starts) != 1:
        raise RuntimeError(f"{label}: expected one declaration of {variable}, found {len(starts)}.")
    start = starts[0]
    indent = re.match(r"^[ \t]*", lines[start]).group(0)
    end = start
    while end < len(lines) and not re.search(r";\s*(?://.*)?$", lines[end]):
        end += 1
    if end >= len(lines):
        raise RuntimeError(f"{label}: unterminated {variable} declaration.")
    replacement_lines = replacement.splitlines()
    replacement_block = "\n".join(indent + line if line else indent for line in replacement_lines) + "\n"
    lines[start:end + 1] = [replacement_block]
    return "".join(lines)


def patch_app(source: str) -> str:
    if APP_MARKER in source:
        return source

    # State and refs are inserted independently so variants with different
    # whitespace or nearby comments remain patchable.
    if "const [showStarTwinkle, setShowStarTwinkle]" not in source:
        pattern = r"^[ \t]*const \[showConstellationNames, setShowConstellationNames\] = useState\(false\);$"
        source = _insert_line_after_regex(
            source, pattern,
            "\n  // " + APP_MARKER + "\n  const [showStarTwinkle, setShowStarTwinkle] = useState(true);",
            "App stellar UI state",
        )
    elif "// " + APP_MARKER not in source:
        source = source.replace(
            "const [showStarTwinkle, setShowStarTwinkle] = useState(true);",
            "// " + APP_MARKER + "\n  const [showStarTwinkle, setShowStarTwinkle] = useState(true);", 1,
        )

    if "const showStarTwinkleRef = useRef(true);" not in source:
        pattern = r"^[ \t]*const showConstellationNamesRef = useRef\(false\);$"
        source = _insert_line_after_regex(
            source, pattern,
            "\n  const showStarTwinkleRef = useRef(true);",
            "App stellar UI refs",
        )

    # Place the initial twinkle state immediately after the overlay instance is
    # assigned. This is independent of the order/indentation of other setters.
    if "starField.setTwinkleEnabled(" not in source:
        pattern = r"^(?P<indent>[ \t]*)starFieldOverlayRef\.current = starField;[ \t]*$"
        matches = list(re.finditer(pattern, source, flags=re.MULTILINE))
        if len(matches) != 1:
            # Older variants can omit the ref assignment; the construction line is
            # still a safe, unique point at which to apply the initial setting.
            pattern = r"^(?P<indent>[ \t]*)const starField = new StarFieldOverlay\(viewer\);[ \t]*$"
            matches = list(re.finditer(pattern, source, flags=re.MULTILINE))
            if len(matches) != 1:
                raise RuntimeError(f"Star-field initialization: expected one StarFieldOverlay construction/ref line, found {len(matches)}.")
        match = matches[0]
        indent = match.group("indent")
        source = source[:match.end()] + f"\n{indent}starField.setTwinkleEnabled(showStarTwinkleRef.current);" + source[match.end():]

    # Rebuild the far-plane declaration as a max of every active overlay's need.
    if "STELLAR_SKY_FAR_PLANE_COMBINED_V2" not in source:
        far_plane = "\n".join([
            "// STELLAR_SKY_FAR_PLANE_COMBINED_V2",
            "const farPlane = Math.max(",
            "  baseFarPlane,",
            "  (showUmbraConeRef.current || showPenumbraConeRef.current) ? 450_000_000 : 0,",
            "  skyGridVisible ? SKY_GRID_SHELL_RADIUS_M * 1.25 : 0,",
            "  starFieldVisible ? STAR_FIELD_SHELL_RADIUS_M * 1.25 : 0,",
            ");",
        ])
        source = _replace_const_statement(source, "farPlane", far_plane, "Overlay far clipping")

    # Add a menu row before the Show Star Names row, unless it is already present.
    if "<strong>Stellar Twinkle</strong>" not in source:
        label_pos = source.find("<strong>Show Star Names</strong>")
        if label_pos < 0:
            raise RuntimeError("Overlays panel: could not find the Show Star Names control for twinkle toggle insertion.")
        label_start = source.rfind("<label", 0, label_pos)
        if label_start < 0:
            raise RuntimeError("Overlays panel: Show Star Names is not inside a label control.")
        # Match the indentation of the existing label.
        line_start = source.rfind("\n", 0, label_start) + 1
        indent = re.match(r"[ \t]*", source[line_start:label_start]).group(0)
        twinkle_ui = (
            f"{indent}<label className=\"solar-shadow-toggle\">\n"
            f"{indent}  <span className=\"solar-shadow-copy\"><strong>Stellar Twinkle</strong><small>Subtle independent scintillation and soft halos for bright stars.</small></span>\n"
            f"{indent}  <input type=\"checkbox\" checked={{showStarTwinkle}} onChange={{(event) => {{\n"
            f"{indent}    const enabled = event.target.checked;\n"
            f"{indent}    showStarTwinkleRef.current = enabled;\n"
            f"{indent}    setShowStarTwinkle(enabled);\n"
            f"{indent}    starFieldOverlayRef.current?.setTwinkleEnabled(enabled);\n"
            f"{indent}  }}}} />\n"
            f"{indent}</label>\n"
        )
        source = source[:label_start] + twinkle_ui + source[label_start:]

    # Update old explanatory copy without depending on exact line indentation.
    source = source.replace("50 KM SHELL", "100 MILLION KM EARTH-CENTRED SKY SPHERE")
    source = source.replace("50 KM camera-centred sky shell", "100 million km Earth-centred celestial sphere")
    source = source.replace("50 km camera-centred sky shell", "100 million km Earth-centred celestial sphere")
    source = source.replace(
        "Stars and constellation figures fade in after civil twilight; the Earth occludes the far side.",
        "Ground observers retain twilight fading; orbital cameras keep stars visible. Globe and World Terrain depth testing hide stars and constellation lines behind the Earth and terrain.",
    )
    source = source.replace(
        "USER STAR CATALOGUE · STELLARIUM-STYLE DISPLAY",
        "USER STAR CATALOGUE · EARTH-CENTRED CELESTIAL SPHERE",
    )
    return source


def patch_installer_template(source: str) -> str:
    # The installer embeds the TypeScript source in STAR_FIELD_TS. Update that
    # template too, so reinstalling the catalogue will not restore the old shell.
    pattern = re.compile(r"(STAR_FIELD_TS = r''')(.*?)(\n''')", re.DOTALL)
    match = pattern.search(source)
    if not match:
        raise RuntimeError("Could not locate STAR_FIELD_TS in install_stellar_catalog.py.")
    module_text = match.group(2)
    patched = patch_star_field(module_text)
    if patched == module_text:
        return source
    return source[:match.start(2)] + patched + source[match.end(2):]


def locate_frontend() -> Path:
    here = Path(__file__).resolve().parent
    cwd = Path.cwd().resolve()
    candidates = [
        cwd, cwd / "frontend", cwd / "eclipse-web-starter" / "frontend",
        here, here / "frontend", here.parent / "frontend",
        here.parent / "eclipse-web-starter" / "frontend",
    ]
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "src" / "star-field.ts").is_file() and (candidate / "src" / "App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate src/star-field.ts and src/App.tsx. Put this script in "
        "eclipse-web-starter/frontend/ or run it from that directory."
    )


def write_with_backup(path: Path, original: str, updated: str) -> str:
    if original == updated:
        return f"Already updated: {path}"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.backup-infinite-sky-{stamp}")
    shutil.copy2(path, backup)
    path.write_text(updated, encoding="utf-8")
    return f"Updated: {path}\nBackup: {backup}"


def main() -> None:
    frontend = locate_frontend()
    star_path = frontend / "src" / "star-field.ts"
    app_path = frontend / "src" / "App.tsx"
    installer_path = Path(__file__).resolve().with_name("install_stellar_catalog.py")

    original_star = star_path.read_text(encoding="utf-8")
    original_app = app_path.read_text(encoding="utf-8")
    updated_star = patch_star_field(original_star)
    updated_app = patch_app(original_app)

    original_installer = installer_path.read_text(encoding="utf-8") if installer_path.is_file() else None
    updated_installer = patch_installer_template(original_installer) if original_installer is not None else None

    # Validate that the three pieces agree before writing any file.
    if MODULE_MARKER not in updated_star:
        raise RuntimeError("Star-field patch marker missing after transformation.")
    if APP_MARKER not in updated_app:
        raise RuntimeError("App patch marker missing after transformation.")
    if "STAR_FIELD_SHELL_RADIUS_M = 100_000_000_000" not in updated_star:
        raise RuntimeError("Expected celestial-shell radius was not installed.")
    if "setTwinkleEnabled" not in updated_star or "setTwinkleEnabled" not in updated_app:
        raise RuntimeError("Twinkle control was not wired end-to-end.")

    print(write_with_backup(star_path, original_star, updated_star))
    print(write_with_backup(app_path, original_app, updated_app))
    if installer_path.is_file() and updated_installer is not None:
        print(write_with_backup(installer_path, original_installer, updated_installer))
    elif not installer_path.is_file():
        print("Original catalogue installer not found beside patch; runtime module and App were updated.")

    print("\nDone. Restart Vite and run npm run build.")
    print("The catalogue JSON, imported CSVs and localStorage keys were not changed.")
    print("Terrain depth testing is enabled only while the stellar overlay is active, then restored.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"PATCH FAILED: {exc}", file=sys.stderr)
        raise
