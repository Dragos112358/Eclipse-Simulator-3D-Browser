#!/usr/bin/env python3
"""Restore Sun/Moon labels and add smooth solar eye adaptation to Cesium renderer.

Targets the current Eclipse-Simulator-3D-Browser frontend source layout.
Creates timestamped backups and is safe to run more than once.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import hashlib
import sys

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
APP = SRC / "App.tsx"
RENDERER = SRC / "celestial-disc-renderer.ts"
APP_MARKER = "CELESTIAL_BODY_LABELS_VISIBLE_V1"
RENDERER_MARKER = "CELESTIAL_EYE_ADAPTATION_V1"


def fail(message: str) -> None:
    raise RuntimeError(message)


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def write_backup(path: Path, content: str, stamp: str) -> Path:
    backup = path.with_name(f"{path.name}.backup-eye-adaptation-{stamp}")
    backup.write_text(content, encoding="utf-8")
    return backup


def patch_app(source: str) -> tuple[str, bool]:
    if APP_MARKER in source:
        return source, False

    source = replace_once(
        source,
        """              label: {
                text: name,
                show: name !== 'Sun' && name !== 'Moon',
                font: 'bold 14px sans-serif',""",
        """              label: {
                text: name,
                show: true,
                font: 'bold 14px sans-serif',""",
        "Create Sun/Moon labels visibly",
    )
    source = replace_once(
        source,
        """          if ((name === 'Sun' || name === 'Moon') && entity.label) {
            entity.label.show = new ConstantProperty(false);
          }""",
        """          if ((name === 'Sun' || name === 'Moon') && entity.label) {
            entity.label.show = new ConstantProperty(true);
            entity.label.disableDepthTestDistance = new ConstantProperty(Number.POSITIVE_INFINITY);
          }""",
        "Restore Sun/Moon labels on existing entities",
    )
    source = replace_once(
        source,
        """            restoredLabel.show = new ConstantProperty(name !== 'Sun' && name !== 'Moon');""",
        """            restoredLabel.show = new ConstantProperty(true);""",
        "Restore Sun/Moon labels when recreating a missing label",
    )

    marker = "// CELESTIAL_BODY_LABELS_VISIBLE_V1: Sun and Moon names remain visible above their screen-space discs.\n"
    anchor = "// CELESTIAL_PROXY_CAMERA_ORIGIN_ECEF_V1"
    source = replace_once(source, anchor, marker + anchor, "Mark visible celestial labels")
    return source, True


def patch_renderer(source: str) -> tuple[str, bool]:
    if RENDERER_MARKER in source:
        return source, False

    source = replace_once(
        source,
        """  HorizontalOrigin,
  VerticalOrigin,
  type Camera,""",
        """  HorizontalOrigin,
  PostProcessStage,
  VerticalOrigin,
  type Camera,""",
        "Import Cesium PostProcessStage",
    )

    shader_anchor = """type ScreenPoint = { x: number; y: number; depth: number };
"""
    shader_block = """type ScreenPoint = { x: number; y: number; depth: number };

// CELESTIAL_EYE_ADAPTATION_V1
// A scene-wide exposure compensation stage. It dims the rendered scene only
// when the solar disc occupies a substantial fraction of the camera viewport.
const EYE_ADAPTATION_FRAGMENT_SHADER = `
  uniform sampler2D colorTexture;
  in vec2 v_textureCoordinates;
  uniform float u_exposure;

  void main() {
    vec4 sceneColor = texture(colorTexture, v_textureCoordinates);
    vec3 adaptedColor = sceneColor.rgb * clamp(u_exposure, 0.08, 1.0);
    out_FragColor = vec4(adaptedColor, sceneColor.a);
  }
`;
"""
    source = replace_once(source, shader_anchor, shader_block, "Add eye-adaptation shader")

    source = replace_once(
        source,
        """  private lastSolarCompositeUpdateAt = 0;
  private destroyed = false;""",
        """  private lastSolarCompositeUpdateAt = 0;
  private destroyed = false;
  private readonly eyeAdaptationStage: ReturnType<Viewer['scene']['postProcessStages']['add']>;
  private eyeExposure = 1.0;
  private lastEyeAdaptationAt = 0;""",
        "Add adaptive-exposure state",
    )

    source = replace_once(
        source,
        """    this.viewer = viewer;
    this.solarCompositeCanvas = document.createElement('canvas');""",
        """    this.viewer = viewer;
    const eyeStage = viewer.scene.postProcessStages.add(new PostProcessStage({
      name: 'eclipse-simulator-solar-eye-adaptation',
      fragmentShader: EYE_ADAPTATION_FRAGMENT_SHADER,
      uniforms: {
        u_exposure: () => this.eyeExposure,
      },
    }));
    eyeStage.enabled = false;
    this.eyeAdaptationStage = eyeStage;

    this.solarCompositeCanvas = document.createElement('canvas');""",
        "Create adaptive-exposure post-process stage",
    )

    source = replace_once(
        source,
        """    if (!sunScreen) {
      this.sunDisc.show = false;
      this.moonDisc.show = false;
      return;
    }

    this.sunDisc.show = true;""",
        """    if (!sunScreen) {
      this.updateEyeAdaptation(0, false);
      this.sunDisc.show = false;
      this.moonDisc.show = false;
      return;
    }

    const viewportWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const viewportHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    const sunOnScreen =
      Math.abs(sunScreen.x) <= viewportWidth * 0.5 + sunRadiusPixels &&
      Math.abs(sunScreen.y) <= viewportHeight * 0.5 + sunRadiusPixels;
    this.updateEyeAdaptation(sunPixels, sunOnScreen);

    this.sunDisc.show = true;""",
        "Drive eye adaptation from visible solar disc size",
    )

    source = replace_once(
        source,
        """  hide(): void {
    if (this.destroyed) return;
    this.sunDisc.show = false;
    this.moonDisc.show = false;
  }

  destroy(): void {""",
        """  private updateEyeAdaptation(sunDiameterPixels: number, sunVisible: boolean): void {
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

  hide(): void {
    if (this.destroyed) return;
    this.updateEyeAdaptation(0, false);
    this.sunDisc.show = false;
    this.moonDisc.show = false;
  }

  destroy(): void {""",
        "Add smooth adaptive-exposure update",
    )

    source = replace_once(
        source,
        """    this.destroyed = true;
    if (!this.viewer.isDestroyed()) this.viewer.scene.primitives.remove(this.collection);
  }
}""",
        """    this.destroyed = true;
    if (!this.viewer.isDestroyed()) {
      this.viewer.scene.primitives.remove(this.collection);
      this.viewer.scene.postProcessStages.remove(this.eyeAdaptationStage);
    }
  }
}""",
        "Dispose adaptive-exposure post-process stage",
    )

    return source, True


def main() -> int:
    if not APP.exists() or not RENDERER.exists():
        fail("Run this script from eclipse-web-starter/frontend/; src/App.tsx and src/celestial-disc-renderer.ts must exist.")

    original_app = APP.read_text(encoding="utf-8")
    original_renderer = RENDERER.read_text(encoding="utf-8")

    updated_app, app_changed = patch_app(original_app)
    updated_renderer, renderer_changed = patch_renderer(original_renderer)

    if not app_changed and not renderer_changed:
        print("Sun/Moon labels and eye adaptation are already installed; no changes made.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[Path] = []
    if app_changed:
        backups.append(write_backup(APP, original_app, stamp))
    if renderer_changed:
        backups.append(write_backup(RENDERER, original_renderer, stamp))

    APP.write_text(updated_app, encoding="utf-8")
    RENDERER.write_text(updated_renderer, encoding="utf-8")

    print("Celestial labels and adaptive eye exposure installed successfully.")
    print("Changes:")
    print("  - Restored Sun and Moon labels for new and existing DE440 entities.")
    print("  - Labels remain visible independently of globe depth testing.")
    print("  - Added smooth scene-wide exposure adaptation when the solar disc fills the viewport.")
    print("  - Exposure darkens quickly on close-up and recovers gradually when zooming out.")
    print("  - Black lunar eclipse silhouette and real DE440 angular diameters are preserved.")
    print("Backups:")
    for backup in backups:
        print(f"  - {backup.name}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"INSTALL FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
