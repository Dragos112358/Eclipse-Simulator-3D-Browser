#!/usr/bin/env python3
"""Improve per-star glow/photometry and slow down extreme globe dragging.

Run from eclipse-web-starter/frontend:
    python3 tune_stellar_render_and_navigation_v3.py

Keeps the existing Earth-centred star sphere and its occlusion/twinkle support.
Adds a batched Cesium billboard halo for every catalogue star, ports the user's
Unreal magnitude/B-V response, exposes a Star Glow Multiplier control, and
normalizes pointer deltas plus caps top-view map pan at extreme zoom levels.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

STAR_MARKER = "STELLAR_PHOTOMETRY_BILLBOARD_GLOW_V3"
APP_MARKER = "STELLAR_GLOW_AND_DRAG_DAMPING_V3"
CSS_MARKER = "STELLAR_GLOW_CONTROL_V3"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def add_import(source: str, old: str, new: str, label: str) -> str:
    if new.strip() in source:
        return source
    return replace_once(source, old, new, label)


def patch_star_field(source: str) -> str:
    if STAR_MARKER in source:
        return source
    if "STELLAR_INFINITE_SKY_SPHERE_V2" not in source:
        raise RuntimeError(
            "star-field.ts is not the expected V2 Earth-centred renderer. "
            "Keep your current file unchanged and send me its first 30 lines."
        )

    source = add_import(
        source,
        "  Cartesian3,\n  Cartographic,",
        "  Cartesian3,\n  BillboardCollection,\n  Cartographic,",
        "Cesium BillboardCollection import",
    )
    source = add_import(
        source,
        "  type Label,\n  type PointPrimitive,",
        "  type Billboard,\n  type Label,\n  type PointPrimitive,",
        "Cesium Billboard type import",
    )

    # Match the B-V colour buckets used by M_StarReal in the user's Unreal code.
    source = replace_once(
        source,
        """function colorForBv(bv: number, alpha: number): Color {
  const hex = bv < -0.15 ? '#9ebaff'
    : bv < 0.15 ? '#cbdcff'
      : bv < 0.45 ? '#edf1ff'
        : bv < 0.75 ? '#fff1dc'
          : bv < 1.10 ? '#ffd4a5'
            : bv < 1.50 ? '#ffb77f' : '#ff925e';
  return Color.fromCssColorString(hex).withAlpha(alpha);
}""",
        """function colorForBv(bv: number, alpha: number): Color {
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
}""",
        "Unreal B-V palette and reusable radial star texture",
    )

    source = replace_once(
        source,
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
};""",
        """type StarHandle = {
  star: StarCatalogEntry;
  point: PointPrimitive;
  glowBillboard: Billboard;
  position: Cartesian3;
  direction: Cartesian3;
  baseColor: Color;
  brightnessMultiplier: number;
  twinklePhase: number;
  twinkleRate: number;
};""",
        "StarHandle photometry and glow billboard",
    )

    source = replace_once(
        source,
        """  private readonly lineCollection: PolylineCollection;
  private readonly pointCollection: PointPrimitiveCollection;
  private readonly labelCollection: LabelCollection;""",
        """  private readonly lineCollection: PolylineCollection;
  private readonly pointCollection: PointPrimitiveCollection;
  private readonly glowCollection: BillboardCollection;
  private readonly glowTexture: HTMLCanvasElement;
  private readonly labelCollection: LabelCollection;""",
        "Star glow collection fields",
    )

    source = replace_once(
        source,
        """  private starsVisible = true;
  private twinkleEnabled = true;""",
        """  private starsVisible = true;
  private twinkleEnabled = true;
  private starGlowMultiplier = 1000;""",
        "Star glow multiplier state",
    )

    source = replace_once(
        source,
        """    this.originalTerrainDepthTest = viewer.scene.globe.depthTestAgainstTerrain;
    this.lineCollection = viewer.scene.primitives.add(new PolylineCollection()) as PolylineCollection;
    this.pointCollection = viewer.scene.primitives.add(new PointPrimitiveCollection()) as PointPrimitiveCollection;
    this.labelCollection = viewer.scene.primitives.add(new LabelCollection()) as LabelCollection;""",
        """    this.originalTerrainDepthTest = viewer.scene.globe.depthTestAgainstTerrain;
    this.glowTexture = createStarGlowTexture();
    this.lineCollection = viewer.scene.primitives.add(new PolylineCollection()) as PolylineCollection;
    // Draw the translucent halo before the sharp point core.
    this.glowCollection = viewer.scene.primitives.add(new BillboardCollection()) as BillboardCollection;
    this.pointCollection = viewer.scene.primitives.add(new PointPrimitiveCollection()) as PointPrimitiveCollection;
    this.labelCollection = viewer.scene.primitives.add(new LabelCollection()) as LabelCollection;""",
        "Star glow collection initialization",
    )

    source = replace_once(
        source,
        """  setStarsVisible(visible: boolean): void { this.starsVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setTwinkleEnabled(enabled: boolean): void { this.twinkleEnabled = enabled; this.requestRender(); }""",
        """  setStarsVisible(visible: boolean): void { this.starsVisible = visible; this.applyTerrainOcclusion(); this.requestRender(); }
  setTwinkleEnabled(enabled: boolean): void { this.twinkleEnabled = enabled; this.requestRender(); }
  setStarGlowMultiplier(value: number): void {
    if (!Number.isFinite(value)) return;
    this.starGlowMultiplier = clamp(value, 10, 10_000);
    this.requestRender();
  }""",
        "Star glow multiplier setter",
    )

    source = replace_once(
        source,
        """      this.viewer.scene.primitives.remove(this.lineCollection);
      this.viewer.scene.primitives.remove(this.pointCollection);
      this.viewer.scene.primitives.remove(this.labelCollection);""",
        """      this.viewer.scene.primitives.remove(this.lineCollection);
      this.viewer.scene.primitives.remove(this.pointCollection);
      this.viewer.scene.primitives.remove(this.glowCollection);
      this.viewer.scene.primitives.remove(this.labelCollection);""",
        "Star glow collection cleanup",
    )

    source = replace_once(
        source,
        """    this.lineCollection.removeAll();
    this.pointCollection.removeAll();
    this.labelCollection.removeAll();""",
        """    this.lineCollection.removeAll();
    this.pointCollection.removeAll();
    this.glowCollection.removeAll();
    this.labelCollection.removeAll();""",
        "Star glow rebuild clear",
    )

    old_loop = """    for (const star of stars) {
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
    new_loop = """    for (const star of stars) {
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
    }"""
    source = replace_once(source, old_loop, new_loop, "Magnitude-driven star + glow instance loop")

    old_update = """      // PointPrimitive clones positions on assignment; refresh both the halo and core.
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
      }"""
    new_update = """      // Both primitives share this Earth-centred ECEF point.
      handle.point.position = handle.position;
      handle.glowBillboard.position = handle.position;

      const wave = 0.5 + 0.5 * Math.sin(wallSeconds * handle.twinkleRate + handle.twinklePhase);
      const shimmer = this.twinkleEnabled ? (0.84 + 0.16 * wave) : 1.0;
      const sizePulse = this.twinkleEnabled ? (0.92 + 0.12 * wave) : 1.0;
      // Keep the catalogue's linear 2.512^-magnitude ratio. Only the final
      // display conversion is tone-mapped, like an emissive HDR material.
      // 1,000 on the slider is the normal reference exposure; 10..10,000
      // spans subdued to deliberately exaggerated Unreal-style star glow.
      const exposure = this.starGlowMultiplier / 200.0;
      const photometricResponse = 1.0 - Math.exp(-handle.brightnessMultiplier * exposure);
      const coreAlpha = clamp(0.015 + 0.98 * photometricResponse, 0.015, 0.995);
      const glowAlpha = clamp(0.88 * photometricResponse, 0.002, 0.82);
      handle.point.show = this.starsVisible && starLayerVisible;
      handle.point.pixelSize = (0.72 + 1.85 * Math.sqrt(photometricResponse)) * sizePulse;
      handle.point.color = handle.baseColor.withAlpha(coreAlpha * nightFactor * shimmer);
      handle.glowBillboard.show = this.starsVisible && starLayerVisible;
      handle.glowBillboard.scale = (0.12 + 0.9 * Math.sqrt(photometricResponse)) * (this.twinkleEnabled ? (0.88 + 0.24 * wave) : 1.0);
      handle.glowBillboard.color = handle.baseColor.withAlpha(glowAlpha * nightFactor * shimmer);"""
    source = replace_once(source, old_update, new_update, "Photometric core and billboard glow update")

    # Mark the module so repeated installer runs are strictly idempotent.
    source = replace_once(
        source,
        "// STELLAR_INFINITE_SKY_SPHERE_V2",
        "// STELLAR_INFINITE_SKY_SPHERE_V2\n// " + STAR_MARKER,
        "Star-field V3 marker",
    )
    # Keep the catalogue's original name/ID/constellation filtering unchanged.
    return source


def insert_after_once(source: str, anchor: str, addition: str, label: str) -> str:
    count = source.count(anchor)
    if count != 1:
        raise RuntimeError(f"{label}: expected one anchor, found {count}.")
    return source.replace(anchor, anchor + addition, 1)


def patch_app(source: str) -> str:
    if APP_MARKER in source:
        return source
    if "showStarTwinkle" not in source or "starField.setTwinkleEnabled" not in source:
        raise RuntimeError("App.tsx does not contain the V2 Stellar Twinkle controls; install the V2 sphere patch first.")

    # New React state/ref for the same global glow multiplier exposed by Unreal.
    state_anchor = "  const [showStarTwinkle, setShowStarTwinkle] = useState(true);"
    source = insert_after_once(
        source,
        state_anchor,
        "\n  // " + APP_MARKER + "\n  const [starGlowMultiplier, setStarGlowMultiplier] = useState(1000);",
        "Star glow React state",
    )
    ref_anchor = "  const showStarTwinkleRef = useRef(true);"
    source = insert_after_once(
        source,
        ref_anchor,
        "\n  const starGlowMultiplierRef = useRef(1000);",
        "Star glow ref",
    )

    if "starField.setStarGlowMultiplier(" not in source:
        init_pattern = re.compile(
            r"^(?P<indent>[ \t]*)starField\.setTwinkleEnabled\(showStarTwinkleRef\.current\);[ \t]*$",
            re.MULTILINE,
        )
        init_matches = list(init_pattern.finditer(source))
        if len(init_matches) != 1:
            raise RuntimeError(f"Initial StarField glow multiplier: expected one twinkle initialization, found {len(init_matches)}.")
        init_match = init_matches[0]
        init_indent = init_match.group("indent")
        source = source[:init_match.end()] + f"\n{init_indent}starField.setStarGlowMultiplier(starGlowMultiplierRef.current);" + source[init_match.end():]

    # Insert slider immediately after the existing Stellar Twinkle row.
    if "Star Glow Multiplier" not in source:
        label_anchor = """          </label>
 <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy"><strong>Show Star Names</strong>"""
        if label_anchor not in source:
            # Formatting-independent fallback: insert before the Show Star Names label.
            label_pos = source.find("<strong>Show Star Names</strong>")
            if label_pos < 0:
                raise RuntimeError("Could not find the Show Star Names row for glow control placement.")
            label_start = source.rfind("<label", 0, label_pos)
            if label_start < 0:
                raise RuntimeError("Show Star Names row is not nested inside a label.")
        else:
            label_start = source.find(label_anchor)
        line_start = source.rfind("\n", 0, label_start) + 1
        indent = re.match(r"[ \t]*", source[line_start:label_start]).group(0)
        row = (
            f"{indent}<div className=\"star-glow-control\">\n"
            f"{indent}  <div className=\"star-glow-control-heading\"><strong>Star Glow Multiplier</strong><output>{{starGlowMultiplier.toLocaleString()}}</output></div>\n"
            f"{indent}  <input className=\"star-glow-range\" type=\"range\" min={{10}} max={{10000}} step={{10}} value={{starGlowMultiplier}} onChange={{(event) => {{\n"
            f"{indent}    const value = Number(event.target.value);\n"
            f"{indent}    starGlowMultiplierRef.current = value;\n"
            f"{indent}    setStarGlowMultiplier(value);\n"
            f"{indent}    starFieldOverlayRef.current?.setStarGlowMultiplier(value);\n"
            f"{indent}  }}}} />\n"
            f"{indent}  <small>Linear 2.512<sup>−Mag</sup> brightness · emissive tone mapping</small>\n"
            f"{indent}</div>\n"
        )
        source = source[:label_start] + row + source[label_start:]

    # Fix browser/device-specific movementX scaling. Use CSS-pixel deltas from
    # pointer coordinates, and a lower angular response for camera look.
    pointer_anchor = "  const dronePointerRef = useRef({ active: false, dx: 0, dy: 0 });"
    source = replace_once(
        source,
        pointer_anchor,
        "  const dronePointerRef = useRef({ active: false, dx: 0, dy: 0, lastX: 0, lastY: 0 });",
        "Pointer state CSS coordinates",
    )

    pitch_anchor = "const DRONE_LOOK_PITCH_SENSITIVITY = 0.0035;"
    source = replace_once(
        source,
        pitch_anchor,
        "const DRONE_LOOK_PITCH_SENSITIVITY = 0.0009;\nconst DRONE_LOOK_YAW_SENSITIVITY = 0.00065;\nconst OVERHEAD_MAP_MAX_METRES_PER_PIXEL = 1_000;",
        "Mouse and high-altitude map drag sensitivities",
    )

    down_anchor = """        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        host.setPointerCapture?.(event.pointerId);"""
    down_new = """        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        dronePointerRef.current.lastX = event.clientX;
        dronePointerRef.current.lastY = event.clientY;
        host.setPointerCapture?.(event.pointerId);"""
    source = replace_once(source, down_anchor, down_new, "Pointer-down CSS coordinate capture")

    movement_old = """        if (!dronePointerRef.current.active || event.buttons === 0) return;
        dronePointerRef.current.dx += event.movementX;
        dronePointerRef.current.dy += event.movementY;"""
    movement_new = """        if (!dronePointerRef.current.active || event.buttons === 0) return;
        // PointerEvent.movementX/Y can be reported in device pixels by some
        // browser/OS combinations. Deltas from clientX/Y are always CSS pixels.
        const pointerState = dronePointerRef.current;
        const cssDx = event.clientX - pointerState.lastX;
        const cssDy = event.clientY - pointerState.lastY;
        pointerState.lastX = event.clientX;
        pointerState.lastY = event.clientY;
        pointerState.dx += clamp(cssDx, -120, 120);
        pointerState.dy += clamp(cssDy, -120, 120);"""
    source = replace_once(source, movement_old, movement_new, "Pointer movement CSS-pixel normalization")

    source = source.replace("dronePointerRef.current.dx * 0.0025 * mouseSensitivityRef.current", "dronePointerRef.current.dx * DRONE_LOOK_YAW_SENSITIVITY * mouseSensitivityRef.current")
    if "dronePointerRef.current.dx * 0.0025 * mouseSensitivityRef.current" in source:
        raise RuntimeError("Could not replace all old yaw sensitivity multipliers.")

    # Clamp top-view pan speed once the camera is zoomed far beyond the Earth.
    mpp_old = """          const metresPerPixel = (2 * cameraHeight * Math.tan(verticalFov / 2)) / canvasHeight;"""
    mpp_new = """          const rawMetresPerPixel = (2 * cameraHeight * Math.tan(verticalFov / 2)) / canvasHeight;
          // At million-kilometre zoom, raw metres/pixel is astronomical and a
          // tiny mouse drag can sweep the observer around the whole Earth.
          const metresPerPixel = Math.min(rawMetresPerPixel, OVERHEAD_MAP_MAX_METRES_PER_PIXEL);"""
    source = replace_once(source, mpp_old, mpp_new, "High-altitude top-view pan cap")

    return source


def patch_css(source: str) -> str:
    if CSS_MARKER in source:
        return source
    css = """
/* STELLAR_GLOW_CONTROL_V3 */
.star-glow-control {
  padding: 12px 3px 14px;
  border-bottom: 1px solid rgba(255,255,255,.12);
  color: #e8edf5;
}
.star-glow-control-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 7px;
}
.star-glow-control-heading strong { font-size: 13px; font-weight: 650; }
.star-glow-control-heading output {
  color: #9deafa;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.star-glow-range {
  display: block;
  width: 100% !important;
  height: 18px !important;
  margin: 0 !important;
  accent-color: #49d9ee;
  cursor: pointer;
}
.star-glow-control small {
  display: block;
  margin-top: 4px;
  color: rgba(224,235,247,.62);
  font-size: 10px;
  line-height: 1.4;
}
"""
    return source.rstrip() + "\n\n" + css


def main() -> int:
    root = Path(__file__).resolve().parent
    src = root / "src"
    star_path = src / "star-field.ts"
    app_path = src / "App.tsx"
    css_path = src / "simulator-menus.css"
    for path in (star_path, app_path, css_path):
        if not path.is_file():
            print(f"PATCH FAILED: Required file not found: {path}", file=sys.stderr)
            return 2

    originals = {p: p.read_text(encoding="utf-8") for p in (star_path, app_path, css_path)}
    try:
        updated_star = patch_star_field(originals[star_path])
        updated_app = patch_app(originals[app_path])
        updated_css = patch_css(originals[css_path])
    except Exception as exc:
        print(f"PATCH FAILED: {exc}", file=sys.stderr)
        return 2

    if all(updated == originals[path] for path, updated in ((star_path, updated_star), (app_path, updated_app), (css_path, updated_css))):
        print("Stellar photometry and drag controls are already installed.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups = []
    try:
        for path, updated in ((star_path, updated_star), (app_path, updated_app), (css_path, updated_css)):
            if updated == originals[path]:
                continue
            backup = path.with_name(path.name + f".backup-stellar-v3-{stamp}")
            shutil.copy2(path, backup)
            backups.append(backup)
        # Write only after all transformations have passed their source checks.
        for path, updated in ((star_path, updated_star), (app_path, updated_app), (css_path, updated_css)):
            if updated != originals[path]:
                path.write_text(updated, encoding="utf-8")
    except Exception as exc:
        for path, text in originals.items():
            path.write_text(text, encoding="utf-8")
        print(f"PATCH FAILED while writing files: {exc}", file=sys.stderr)
        return 2

    print("Stellar photometry + drag damping installed.")
    print(f"Updated: {star_path}")
    print(f"Updated: {app_path}")
    print(f"Updated: {css_path}")
    print("Star brightness: Unreal-style 2.512^(-Mag), capped at 20; B-V palette matched to M_StarReal.")
    print("New control: Overlays & Visuals > Star Glow Multiplier (10–10,000), default 1,000.")
    print("Map drag: capped at 1,000 m/CSS pixel at extreme zoom; camera look reduced to 0.00065 rad/pixel.")
    for backup in backups:
        print(f"Backup: {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
