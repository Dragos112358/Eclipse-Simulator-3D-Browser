#!/usr/bin/env python3
"""Fix camera-relative solar occultation and make eye adaptation perceptible.

Run from eclipse-web-starter/frontend. Only patches src/App.tsx and
src/celestial-disc-renderer.ts. A timestamped backup is made before writing.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import sys

MARKER = "CELESTIAL_ECLIPSE_CAMERA_SPACE_AND_EYE_ADAPTATION_V2"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def patch_renderer(source: str) -> str:
    if MARKER in source:
        print("  Celestial disc renderer already has V2 camera-space fix; skipped.")
        return source

    source = replace_once(
        source,
        "  sunAngularDiameterDeg: number;\n  moonAngularDiameterDeg: number;\n  visualDistanceM: number;",
        "  sunAngularDiameterDeg: number;\n  moonAngularDiameterDeg: number;\n  sunRadiusKm?: number;\n  moonRadiusKm?: number;\n  visualDistanceM: number;",
        "Add physical radii to camera-space disc frame",
    )

    # Keep the stage active at all times. A uniform of 1.0 is a no-op, and this
    # avoids rebuilding Cesium's post-process pipeline when exposure crosses 1.
    source = replace_once(
        source,
        "    eyeStage.enabled = false;\n    this.eyeAdaptationStage = eyeStage;",
        "    eyeStage.enabled = true;\n    this.eyeAdaptationStage = eyeStage;",
        "Keep adaptive exposure stage active",
    )

    start = source.find("  update(frame: CelestialDiscFrame): void {")
    end = source.find("  private updateEyeAdaptation(", start)
    if start < 0 or end < 0:
        raise RuntimeError("Replace celestial frame update: expected update() and updateEyeAdaptation() methods.")
    new_update = r'''  // CELESTIAL_ECLIPSE_CAMERA_SPACE_AND_EYE_ADAPTATION_V2
  update(frame: CelestialDiscFrame): void {
    if (this.destroyed || this.viewer.isDestroyed()) return;
    if (!(frame.visualDistanceM > 0) || !(frame.sunAngularDiameterDeg > 0) || !(frame.moonAngularDiameterDeg > 0)) {
      this.hide();
      return;
    }

    // Use the actual camera origin for every visual direction and apparent size.
    // The observer position remains useful for ephemeris/HUD calculations, but
    // can differ from an orbit/track camera by hundreds or thousands of metres.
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

    // Calculate angular radii from physical radii and camera-to-body distances.
    // This keeps the visible discs and the occultation mask in the same camera
    // geometry even when the camera is not exactly at the drone observer point.
    const sunRadiusM = Math.max(1, (frame.sunRadiusKm ?? 695_700) * 1000);
    const moonRadiusM = Math.max(1, (frame.moonRadiusKm ?? 1_737.4) * 1000);
    const sunAngularRadius = Math.asin(clamp(sunRadiusM / cameraSunDistance, 0, 0.999999999));
    const moonAngularRadius = Math.asin(clamp(moonRadiusM / cameraMoonDistance, 0, 0.999999999));
    const cameraDot = clamp(Cartesian3.dot(cameraToSun, cameraToMoon), -1, 1);
    const cameraCross = Cartesian3.cross(cameraToSun, cameraToMoon, new Cartesian3());
    const separation = Math.atan2(Cartesian3.magnitude(cameraCross), cameraDot);
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    const coverage = clamp(overlap / (PI * sunAngularRadius * sunAngularRadius), 0, 1);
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
      // Do not render a second Moon billboard over the photosphere. Composite
      // its opaque black silhouette into the solar disc, clipped exactly to
      // the solar limb. Force the first composite immediately on eclipse entry;
      // then refresh at up to 30 Hz as camera/ephemeris positions change.
      this.moonDisc.show = false;
      const deltaX = moonScreen.x - sunScreen.x;
      const deltaY = moonScreen.y - sunScreen.y;
      const key = [deltaX, deltaY, moonRadiusPixels, sunRadiusPixels]
        .map((value) => Math.round(value * 4) / 4).join(':');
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
        // If a Cesium image refresh or a prior state change reset the billboard,
        // restore the last valid occultation composite instead of a bare Sun.
        this.sunDisc.image = this.solarCompositeImageUrl;
      }
    } else {
      this.moonDisc.show = Boolean(moonScreen);
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      this.lastSolarCompositeKey = '';
    }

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

    old_eye = r'''  private updateEyeAdaptation(
    sunDiameterPixels: number,
    sunVisible: boolean,
    sunScreenX: number,
    sunScreenY: number,
  ): void {
    const now = performance.now();
    const dt = this.lastEyeAdaptationAt > 0
      ? clamp((now - this.lastEyeAdaptationAt) / 1000, 0, 0.12)
      : 1 / 60;
    this.lastEyeAdaptationAt = now;

    const viewportMin = Math.max(1, Math.min(
      this.viewer.scene.drawingBufferWidth,
      this.viewer.scene.drawingBufferHeight,
    ));
    const solarScreenFraction = sunVisible
      ? clamp(sunDiameterPixels / viewportMin, 0, 1.5)
      : 0;

    // Below ~0.8% of the viewport, keep normal scene exposure. As the user
    // zooms tightly onto the Sun, smoothly reduce exposure to reveal the
    // black lunar silhouette and surface contrast instead of a white washout.
    const adaptationAmount = clamp((solarScreenFraction - 0.008) / 0.42, 0, 1);
    const targetExposure = 1.0 - 0.88 * Math.pow(adaptationAmount, 0.82);
    const timeConstant = targetExposure < this.eyeExposure ? 0.22 : 0.95;
    const blend = 1 - Math.exp(-dt / timeConstant);
    this.eyeExposure += (targetExposure - this.eyeExposure) * blend;
    if (Math.abs(targetExposure - this.eyeExposure) < 0.001) this.eyeExposure = targetExposure;

    this.eyeAdaptationStage.enabled = this.eyeExposure < 0.999;
  }
'''
    new_eye = r'''  private updateEyeAdaptation(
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
    const solarScreenFraction = sunVisible ? clamp(sunDiameterPixels / viewportMin, 0, 1.5) : 0;
    const halfDiagonal = Math.max(1, Math.hypot(width * 0.5, height * 0.5));
    const centreOffset = sunVisible ? Math.hypot(sunScreenX, sunScreenY) / halfDiagonal : 1;

    // The eye responds both to the Sun being near the gaze centre and to its
    // apparent size. The former makes adaptation visible even at normal solar
    // angular size; the latter strengthens it during a close-up.
    const aimT = clamp((centreOffset - 0.08) / (0.78 - 0.08), 0, 1);
    const aimFactor = 1 - aimT * aimT * (3 - 2 * aimT);
    const sizeT = clamp((solarScreenFraction - 0.004) / (0.085 - 0.004), 0, 1);
    const sizeFactor = sizeT * sizeT * (3 - 2 * sizeT);
    const stimulus = sunVisible ? clamp(Math.max(0.62 * aimFactor, sizeFactor), 0, 1) : 0;
    const targetExposure = 1.0 - 0.82 * stimulus;
    const timeConstant = targetExposure < this.eyeExposure ? 0.16 : 1.15;
    const blend = 1 - Math.exp(-dt / timeConstant);
    this.eyeExposure += (targetExposure - this.eyeExposure) * blend;
    if (Math.abs(targetExposure - this.eyeExposure) < 0.001) this.eyeExposure = targetExposure;

    // Keep the stage enabled (exposure=1 is a no-op) and let the scene pipeline
    // apply the same adaptation to the terrain, Sun and lunar silhouette.
    this.eyeAdaptationStage.enabled = true;
  }
'''
    source = replace_once(source, old_eye, new_eye, "Replace weak screen-size-only eye adaptation")

    source = replace_once(
        source,
        "    this.updateEyeAdaptation(0, false);\n    this.sunDisc.show = false;",
        "    this.updateEyeAdaptation(0, false, 0, 0);\n    this.eyeExposure = 1.0;\n    this.sunDisc.show = false;",
        "Restore exposure after hiding celestial discs",
    )
    return source


def patch_app(source: str) -> str:
    if MARKER in source:
        print("  App.tsx already passes physical body radii to V2 renderer; skipped.")
        return source
    call = """            sunAngularDiameterDeg: celestialPositionsRef.current.Sun?.angular_diameter_deg ?? 0.533,
            moonAngularDiameterDeg: celestialPositionsRef.current.Moon?.angular_diameter_deg ?? 0.52,
            visualDistanceM: visualDistance,"""
    replacement = """            sunAngularDiameterDeg: celestialPositionsRef.current.Sun?.angular_diameter_deg ?? 0.533,
            moonAngularDiameterDeg: celestialPositionsRef.current.Moon?.angular_diameter_deg ?? 0.52,
            sunRadiusKm: celestialPositionsRef.current.Sun?.physical_radius_km ?? 695_700,
            moonRadiusKm: celestialPositionsRef.current.Moon?.physical_radius_km ?? 1_737.4,
            visualDistanceM: visualDistance,"""
    source = replace_once(source, call, replacement, "Pass DE440 physical radii into camera-space solar renderer")
    # The marker is put near the renderer call and is used only for idempotence.
    source = replace_once(
        source,
        "          celestialDiscRendererRef.current?.update({",
        "          // CELESTIAL_ECLIPSE_CAMERA_SPACE_AND_EYE_ADAPTATION_V2\n          celestialDiscRendererRef.current?.update({",
        "Mark App camera-space renderer input",
    )
    return source


def main() -> int:
    root = Path(__file__).resolve().parent
    app_path = root / "src" / "App.tsx"
    renderer_path = root / "src" / "celestial-disc-renderer.ts"
    missing = [p for p in (app_path, renderer_path) if not p.is_file()]
    if missing:
        print("INSTALL FAILED: run this script from eclipse-web-starter/frontend. Missing:")
        for p in missing:
            print(f" - {p}")
        return 2

    app_original = app_path.read_text(encoding="utf-8")
    renderer_original = renderer_path.read_text(encoding="utf-8")
    try:
        app_updated = patch_app(app_original)
        renderer_updated = patch_renderer(renderer_original)
    except Exception as exc:
        print(f"INSTALL FAILED: {exc}")
        print("No source files were changed.")
        return 1

    if app_updated == app_original and renderer_updated == renderer_original:
        print("Camera-space eclipse silhouette and adaptive eye exposure V2 are already installed.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups = []
    try:
        for path, original in ((app_path, app_original), (renderer_path, renderer_original)):
            backup = path.with_name(path.name + f".backup-eye-eclipse-v2-{stamp}")
            backup.write_text(original, encoding="utf-8")
            backups.append(backup)
        app_path.write_text(app_updated, encoding="utf-8")
        renderer_path.write_text(renderer_updated, encoding="utf-8")
    except Exception as exc:
        # Best-effort restore if writing any patched file fails midway.
        app_path.write_text(app_original, encoding="utf-8")
        renderer_path.write_text(renderer_original, encoding="utf-8")
        print(f"INSTALL FAILED while writing source files: {exc}")
        return 1

    print("Camera-space eclipse silhouette and adaptive eye exposure V2 installed successfully.")
    print("Changes:")
    print("  - Uses the actual Cesium camera ECEF origin for Sun/Moon screen projection and proxy positions.")
    print("  - Computes apparent angular radii from physical DE440 body radii and camera distances.")
    print("  - Rebuilds the black lunar silhouette into the solar disc immediately on eclipse entry, then refreshes at up to 30 Hz.")
    print("  - Keeps the Moon billboard hidden during overlap so no bright lunar texture can cover the silhouette.")
    print("  - Eye adaptation responds to gaze-centre alignment and apparent solar disc size, with fast dimming and slower recovery.")
    print("  - Exposure stage remains enabled with neutral exposure outside Sun-directed viewing.")
    print("Backups:")
    for backup in backups:
        print(f"  - {backup.name}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    sys.exit(main())
