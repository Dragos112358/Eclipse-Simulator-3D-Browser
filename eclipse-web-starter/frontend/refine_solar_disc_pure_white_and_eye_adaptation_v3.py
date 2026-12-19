#!/usr/bin/env python3
"""Pure-white solar disc, camera-space lunar occultation and visible eye adaptation.

Run from eclipse-web-starter/frontend. Patches only src/App.tsx and
src/celestial-disc-renderer.ts. Creates timestamped backups and supports re-runs.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import sys

MARKER = "PURE_WHITE_SOLAR_DISC_AND_RELIABLE_EYE_ADAPTATION_V3"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def patch_white_sun_canvas(source: str) -> str:
    start = source.find("function createSunBallCanvas(): HTMLCanvasElement {")
    end = source.find("function createFallbackMoonCanvas(): HTMLCanvasElement {", start)
    if start < 0 or end < 0:
        raise RuntimeError("Pure-white solar disc: could not locate createSunBallCanvas() boundaries.")
    new = r'''function createSunBallCanvas(): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create the solar-disc canvas.');
  const centre = DISC_SIZE * 0.5;
  const radius = centre - 1;

  // Deliberately a featureless, pure-white photosphere: no texture, radial
  // gradient, shaded limb, outline, glow or corona. The transparent canvas
  // boundary is the exact apparent solar limb; billboard size comes from DE440.
  context.clearRect(0, 0, DISC_SIZE, DISC_SIZE);
  context.fillStyle = '#FFFFFF';
  context.beginPath();
  context.arc(centre, centre, radius, 0, TWO_PI);
  context.fill();
  return canvas;
}

'''
    return source[:start] + new + source[end:]


def patch_renderer(source: str) -> str:
    if MARKER in source:
        print("  Solar disc renderer already has V3 pure-white/exposure fix; skipped.")
        return source

    source = patch_white_sun_canvas(source)

    # Critical Cesium camera convention: directionWC points FORWARD from the
    # camera. The earlier helper negated it, causing every real Sun direction
    # to be classified as behind the camera (sunScreen=null), which hid both
    # discs and prevented eye adaptation from receiving a visible-Sun signal.
    source = replace_once(
        source,
        "  const forward = Cartesian3.normalize(Cartesian3.negate(camera.directionWC, new Cartesian3()), new Cartesian3());",
        "  const forward = Cartesian3.normalize(Cartesian3.clone(camera.directionWC, new Cartesian3()), new Cartesian3());",
        "Use the actual forward camera direction for screen projection",
    )

    # Physical radii are passed from the DE440 body records. Keep them optional
    # so projects that have not yet updated App.tsx still get a safe diameter fallback.
    if "sunRadiusKm?: number;" not in source:
        source = replace_once(
            source,
            "  sunAngularDiameterDeg: number;\n  moonAngularDiameterDeg: number;\n  visualDistanceM: number;",
            "  sunAngularDiameterDeg: number;\n  moonAngularDiameterDeg: number;\n  sunRadiusKm?: number;\n  moonRadiusKm?: number;\n  visualDistanceM: number;",
            "Add physical DE440 radii to celestial frame",
        )

    # A constant exposure of 1 is a no-op; keeping the stage enabled avoids
    # Cesium pipeline reconfiguration when the eye starts/stops adapting.
    disabled_stage = re.search(r"eyeStage\.enabled\s*=\s*false;", source)
    if disabled_stage:
        source = source[:disabled_stage.start()] + "eyeStage.enabled = true;" + source[disabled_stage.end():]
    elif not re.search(r"eyeStage\.enabled\s*=\s*true;", source):
        raise RuntimeError("Eye adaptation stage: could not find its enabled state in the constructor.")

    start = source.find("  update(frame: CelestialDiscFrame): void {")
    end = source.find("  private updateEyeAdaptation(", start)
    if start < 0 or end < 0:
        raise RuntimeError("Camera-space eclipse renderer: could not locate update()/updateEyeAdaptation() boundaries.")

    new_update = r'''  // PURE_WHITE_SOLAR_DISC_AND_RELIABLE_EYE_ADAPTATION_V3
  update(frame: CelestialDiscFrame): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    if (!(frame.visualDistanceM > 0) ||
        !(frame.sunAngularDiameterDeg > 0) || !(frame.moonAngularDiameterDeg > 0)) {
      this.hide();
      return;
    }

    // Use the real Cesium camera origin for both apparent directions and
    // occultation. The drone observer and camera can be at different places;
    // mixing those origins shifts the lunar silhouette away from the Sun.
    const cameraToSun = Cartesian3.subtract(frame.sunEcef, frame.cameraPositionEcef, new Cartesian3());
    const cameraToMoon = Cartesian3.subtract(frame.moonEcef, frame.cameraPositionEcef, new Cartesian3());
    const cameraSunDistance = Cartesian3.magnitude(cameraToSun);
    const cameraMoonDistance = Cartesian3.magnitude(cameraToMoon);
    if (!(cameraSunDistance > 0 && cameraMoonDistance > 0) ||
        !Number.isFinite(cameraSunDistance) || !Number.isFinite(cameraMoonDistance)) {
      this.hide();
      return;
    }
    Cartesian3.divideByScalar(cameraToSun, cameraSunDistance, cameraToSun);
    Cartesian3.divideByScalar(cameraToMoon, cameraMoonDistance, cameraToMoon);

    // Prefer physical DE440 radii and camera distances; the supplied angular
    // diameters are a fallback for older callers without radii in the frame.
    const sunRadiusM = Math.max(1, (frame.sunRadiusKm ?? 695_700) * 1000);
    const moonRadiusM = Math.max(1, (frame.moonRadiusKm ?? 1_737.4) * 1000);
    const sunAngularRadius = frame.sunRadiusKm
      ? Math.asin(clamp(sunRadiusM / cameraSunDistance, 0, 0.999999999))
      : frame.sunAngularDiameterDeg * PI / 360;
    const moonAngularRadius = frame.moonRadiusKm
      ? Math.asin(clamp(moonRadiusM / cameraMoonDistance, 0, 0.999999999))
      : frame.moonAngularDiameterDeg * PI / 360;
    const separation = Math.atan2(
      Cartesian3.magnitude(Cartesian3.cross(cameraToSun, cameraToMoon, new Cartesian3())),
      clamp(Cartesian3.dot(cameraToSun, cameraToMoon), -1, 1),
    );
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    const coverage = clamp(overlap / (PI * sunAngularRadius * sunAngularRadius), 0, 1);
    // The Moon is a foreground silhouette only when it is actually closer to
    // the camera and its apparent disc intersects the apparent solar disc.
    const eclipsing = cameraMoonDistance < cameraSunDistance && coverage > 1e-10;
    const sunAngularDiameterDeg = sunAngularRadius * 360 / PI;
    const moonAngularDiameterDeg = moonAngularRadius * 360 / PI;

    const sunPixels = angularDiameterPixels(frame.camera, this.viewer, sunAngularDiameterDeg);
    const moonPixels = angularDiameterPixels(frame.camera, this.viewer, moonAngularDiameterDeg);
    const sunRadiusPixels = sunPixels * 0.5;
    const moonRadiusPixels = moonPixels * 0.5;

    this.sunDisc.position = pointOnRay(
      frame.cameraPositionEcef,
      cameraToSun,
      frame.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M,
    );
    this.moonDisc.position = pointOnRay(
      frame.cameraPositionEcef,
      cameraToMoon,
      frame.visualDistanceM,
    );
    this.sunDisc.width = sunPixels;
    this.sunDisc.height = sunPixels;
    this.moonDisc.width = moonPixels;
    this.moonDisc.height = moonPixels;

    const focalPixels = focalLengthPixels(frame.camera, this.viewer);
    const sunScreen = projectDirectionToScreen(cameraToSun, frame.camera, focalPixels);
    const moonScreen = projectDirectionToScreen(cameraToMoon, frame.camera, focalPixels);
    if (!sunScreen) {
      this.updateEyeAdaptation(0, false, 0, 0);
      this.sunDisc.show = false;
      this.moonDisc.show = false;
      return;
    }

    const viewportWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const viewportHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const sunOnScreen =
      Math.abs(sunScreen.x) <= viewportWidth * 0.5 + sunRadiusPixels &&
      Math.abs(sunScreen.y) <= viewportHeight * 0.5 + sunRadiusPixels;
    this.updateEyeAdaptation(sunPixels, sunOnScreen, sunScreen.x, sunScreen.y);

    this.sunDisc.show = true;
    if (eclipsing && moonScreen) {
      // Never show a separately lit Moon over an eclipse. Composite a fully
      // opaque black lunar circle into the white solar disc and clip it to the
      // exact solar limb. Force the first composite immediately on entry.
      this.moonDisc.show = false;
      const deltaX = moonScreen.x - sunScreen.x;
      const deltaY = moonScreen.y - sunScreen.y;
      const key = [deltaX, deltaY, moonRadiusPixels, sunRadiusPixels]
        .map((value) => Math.round(value * 8) / 8).join(':');
      const now = performance.now();
      const enteringEclipse = this.lastSolarCompositeKey.length === 0 || this.sunDisc.image === this.sunImageUrl;
      if (key !== this.lastSolarCompositeKey &&
          (enteringEclipse || now - this.lastSolarCompositeUpdateAt >= 1000 / 30)) {
        drawSolarWithLunarSilhouette(
          this.solarCompositeContext,
          this.sunCanvas,
          deltaX,
          deltaY,
          sunRadiusPixels,
          moonRadiusPixels,
        );
        this.solarCompositeImageUrl = canvasToDataUrl(this.solarCompositeCanvas);
        this.sunDisc.image = this.solarCompositeImageUrl;
        this.lastSolarCompositeKey = key;
        this.lastSolarCompositeUpdateAt = now;
      } else if (this.sunDisc.image !== this.solarCompositeImageUrl) {
        this.sunDisc.image = this.solarCompositeImageUrl;
      }
    } else {
      this.moonDisc.show = Boolean(moonScreen);
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      this.lastSolarCompositeKey = '';
    }

    // The Moon's photographic phase is only used outside a solar eclipse.
    // During any overlap, the Moon remains an opaque black silhouette.
    if (!eclipsing && moonScreen && this.moonImage) {
      const moonToSun = Cartesian3.subtract(frame.sunEcef, frame.moonEcef, new Cartesian3());
      Cartesian3.normalize(moonToSun, moonToSun);
      const camera = frame.camera;
      const phaseKey = [
        Cartesian3.dot(moonToSun, camera.rightWC),
        Cartesian3.dot(moonToSun, camera.upWC),
        Cartesian3.dot(moonToSun, Cartesian3.negate(camera.directionWC, new Cartesian3())),
      ].map((value) => Math.round(value * 100)).join(':');
      const now = performance.now();
      if (phaseKey !== this.lastMoonPhaseKey && now - this.lastMoonPhaseUpdateAt >= 140) {
        this.lastMoonPhaseKey = phaseKey;
        this.lastMoonPhaseUpdateAt = now;
        this.moonCanvas = projectLitMoonDisc(this.moonBaseCanvas, camera, moonToSun);
        this.moonImageUrl = canvasToDataUrl(this.moonCanvas);
        this.moonDisc.image = this.moonImageUrl;
      }
    }

    this.viewer.scene.requestRender();
  }

'''
    source = source[:start] + new_update + source[end:]

    # Replace either the V1 (two arguments) or V2 (four arguments) eye method.
    eye_start = source.find("  private updateEyeAdaptation(")
    hide_start = source.find("  hide(): void {", eye_start)
    if eye_start < 0 or hide_start < 0:
        raise RuntimeError("Eye adaptation: could not locate updateEyeAdaptation()/hide() boundaries.")

    new_eye_and_hide = r'''  private updateEyeAdaptation(
    sunDiameterPixels: number,
    sunVisible: boolean,
    sunScreenX: number,
    sunScreenY: number,
  ): void {
    const now = performance.now();
    const dt = this.lastEyeAdaptationAt > 0
      ? clamp((now - this.lastEyeAdaptationAt) / 1000, 0, 0.15)
      : 1 / 60;
    this.lastEyeAdaptationAt = now;

    const width = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const height = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const viewportMin = Math.max(1, Math.min(width, height));
    const halfDiagonal = Math.max(1, Math.hypot(width * 0.5, height * 0.5));
    const centreOffset = sunVisible ? Math.hypot(sunScreenX, sunScreenY) / halfDiagonal : 1;

    // Strong, visible adaptation whenever the camera looks toward the Sun.
    // Apparent size adds more exposure reduction during a tight close-up.
    const gaze = 1 - clamp((centreOffset - 0.04) / 0.78, 0, 1);
    const smoothGaze = gaze * gaze * (3 - 2 * gaze);
    const solarFraction = sunVisible ? sunDiameterPixels / viewportMin : 0;
    const size = clamp((solarFraction - 0.002) / 0.045, 0, 1);
    const smoothSize = size * size * (3 - 2 * size);
    const stimulus = sunVisible ? clamp(smoothGaze * (0.78 + 0.22 * smoothSize), 0, 1) : 0;
    const targetExposure = 1.0 - 0.78 * stimulus;

    // Adapt quickly to bright direct sunlight and recover more slowly after
    // looking away, like a simple camera/eye exposure response.
    const timeConstant = targetExposure < this.eyeExposure ? 0.12 : 1.05;
    const blend = 1 - Math.exp(-dt / timeConstant);
    this.eyeExposure += (targetExposure - this.eyeExposure) * blend;
    if (Math.abs(targetExposure - this.eyeExposure) < 0.001) this.eyeExposure = targetExposure;

    // Keep the post-process stage enabled at all times. At exposure 1.0 it is
    // a no-op; this avoids pipeline toggling and makes adaptation immediately
    // visible on the next render.
    this.eyeAdaptationStage.enabled = true;
  }

  hide(): void {
    if (this.destroyed) return;
    this.updateEyeAdaptation(0, false, 0, 0);
    this.sunDisc.show = false;
    this.moonDisc.show = false;
    this.viewer.scene.requestRender();
  }

'''
    source = source[:eye_start] + new_eye_and_hide + source[source.find("  destroy(): void {", hide_start):]

    if "this.eyeAdaptationStage.enabled = this.eyeExposure < 0.999;" in source:
        source = source.replace("this.eyeAdaptationStage.enabled = this.eyeExposure < 0.999;", "this.eyeAdaptationStage.enabled = true;")

    # Add a marker near imports for safe/idempotent future installation.
    source = source.replace("// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4", "// REALISTIC_SUN_BRIGHT_BALL_BLACK_MOON_V4\n// " + MARKER, 1)
    return source


def patch_app(source: str) -> str:
    marker = "// CELESTIAL_CAMERA_SPACE_PHYSICAL_RADII_V3"
    call_start = source.find("          celestialDiscRendererRef.current?.update({")
    if call_start < 0:
        raise RuntimeError("App.tsx: could not locate CelestialDiscRenderer.update() call.")
    call_end = source.find("          });", call_start)
    if call_end < 0:
        raise RuntimeError("App.tsx: could not locate end of CelestialDiscRenderer.update() call.")
    block = source[call_start:call_end + len("          });")]
    if marker in block or "sunRadiusKm:" in block:
        print("  App.tsx already passes physical Sun/Moon radii; skipped.")
    else:
        old = "            moonAngularDiameterDeg: celestialPositionsRef.current.Moon?.angular_diameter_deg ?? 0.52,\n            visualDistanceM: visualDistance,"
        new = "            moonAngularDiameterDeg: celestialPositionsRef.current.Moon?.angular_diameter_deg ?? 0.52,\n            sunRadiusKm: celestialPositionsRef.current.Sun?.physical_radius_km ?? 695_700,\n            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,\n            visualDistanceM: visualDistance,"
        source = replace_once(source, old, new, "Pass physical DE440 radii into the celestial-disc renderer")
        # Put the marker beside the camera-space update call; it does not affect execution.
        source = replace_once(
            source,
            "          celestialDiscRendererRef.current?.update({",
            "          " + marker + "\n          celestialDiscRendererRef.current?.update({",
            "Mark physical camera-space disc frame",
        )
    return source


def main() -> int:
    root = Path.cwd()
    app_path = root / "src" / "App.tsx"
    renderer_path = root / "src" / "celestial-disc-renderer.ts"
    missing = [str(p) for p in (app_path, renderer_path) if not p.is_file()]
    if missing:
        print("Run this script from eclipse-web-starter/frontend. Missing: " + ", ".join(missing), file=sys.stderr)
        return 2

    app_original = app_path.read_text(encoding="utf-8")
    renderer_original = renderer_path.read_text(encoding="utf-8")

    if MARKER in renderer_original:
        print("Pure-white solar disc and eye adaptation V3 are already installed.")
        return 0

    try:
        app_updated = patch_app(app_original)
        renderer_updated = patch_renderer(renderer_original)
    except Exception as exc:
        print(f"INSTALL FAILED: {exc}", file=sys.stderr)
        print("No source files were changed.", file=sys.stderr)
        return 1

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    for path, original in ((app_path, app_original), (renderer_path, renderer_original)):
        backup = path.with_name(path.name + f".backup-pure-white-eye-v3-{stamp}")
        backup.write_text(original, encoding="utf-8")
        backups.append((path, backup))

    app_path.write_text(app_updated, encoding="utf-8")
    renderer_path.write_text(renderer_updated, encoding="utf-8")

    print("Pure-white solar disc and reliable eye adaptation V3 installed successfully.")
    print("Changes:")
    print("  - Sun is a flat, pure-white circle with a transparent edge; no texture, gradient, glow or corona.")
    print("  - Sun/Moon directions and angular radii are calculated from the actual camera ECEF origin.")
    print("  - Moon overlap is composited as an opaque black silhouette, clipped to the exact solar circle.")
    print("  - Eye adaptation remains enabled in Cesium's post-process pipeline and reacts strongly to looking toward the Sun.")
    print("  - Physical DE440 radii are passed from App.tsx; fallback angular diameters remain for compatibility.")
    print("Backups:")
    for _, backup in backups:
        print(f"  - {backup.name}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
