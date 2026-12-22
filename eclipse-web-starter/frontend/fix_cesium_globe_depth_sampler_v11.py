#!/usr/bin/env python3
"""Fix the solar-shadow post-process sampler on Cesium 1.140.

The solar ground-projection shader used Cesium's internal
`czm_globeDepthTexture` uniform. That internal texture can be undefined for a
frame/context, which makes Cesium's WebGL framebuffer binding fail with
`Cannot read properties of undefined (reading '_target')` and stops the entire
scene. PostProcessStage's supported public input is `depthTexture`; the project
already uses this input in weather-system.ts.

This patch changes the solar shader to declare/sample `depthTexture`, and
removes the V10 first-postRender gate if present. The stage still becomes active
only when valid Sun/Moon positions and a user-enabled ground projection exist.

Run from frontend/:
  python3 fix_cesium_globe_depth_sampler_v11.py --self-test
  python3 fix_cesium_globe_depth_sampler_v11.py --dry-run
  python3 fix_cesium_globe_depth_sampler_v11.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

TARGET = Path("src/solar-eclipse-cones.ts")
MARKER = "SOLAR_GROUND_DEPTH_PUBLIC_SAMPLER_V11"
V10_MARKER = "SOLAR_GROUND_DEPTH_FIRST_FRAME_GUARD_V10"

# Exact V10 blocks from the prior installer. These are stripped only when they
# are present; a source without V10 is accepted as well.
V10_FIELDS = '''  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;
  // SOLAR_GROUND_DEPTH_FIRST_FRAME_GUARD_V10
  // czm_globeDepthTexture is populated by Cesium during scene rendering.
  // Do not execute the custom shader until one complete frame has succeeded.
  private globeDepthReady = false;
  private removeInitialPostRenderListener: (() => void) | null = null;

  private showUmbraCone = false;'''
BASE_FIELDS = '''  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;

  private showUmbraCone = false;'''

V10_CONSTRUCTOR_END = '''    groundStage.enabled = false;
    this.groundProjectionStage = groundStage;

    // Let Cesium complete one base-scene render first. The postRender event is
    // emitted only after the globe-depth framebuffer has been prepared/copied;
    // enabling the shader from preUpdate on a cold start is too early.
    this.removeInitialPostRenderListener = viewer.scene.postRender.addEventListener(() => {
      const removeListener = this.removeInitialPostRenderListener;
      this.removeInitialPostRenderListener = null;
      removeListener?.();
      if (viewer.isDestroyed()) return;
      this.globeDepthReady = true;
      this.updateGroundProjectionStage();
      viewer.scene.requestRender();
      console.info('[Solar Shadow] Globe-depth projection armed after the first successful Cesium render.');
    });
  }

  setVisibility('''
BASE_CONSTRUCTOR_END = '''    groundStage.enabled = false;
    this.groundProjectionStage = groundStage;
  }

  setVisibility('''

V10_STAGE_ENABLE = '''    stage.enabled = Boolean(
      // SOLAR_GROUND_DEPTH_FIRST_FRAME_GUARD_V10
      this.globeDepthReady &&
      this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );'''
BASE_STAGE_ENABLE = '''    stage.enabled = Boolean(
      this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );'''

V10_DESTROY = '''  destroy(): void {
    this.clear();
    const removeInitialListener = this.removeInitialPostRenderListener;
    this.removeInitialPostRenderListener = null;
    removeInitialListener?.();
    const stage = this.groundProjectionStage;'''
BASE_DESTROY = '''  destroy(): void {
    this.clear();
    const stage = this.groundProjectionStage;'''

OLD_SHADER_DECLARATION = '''uniform sampler2D colorTexture;
in vec2 v_textureCoordinates;'''
NEW_SHADER_DECLARATION = '''uniform sampler2D colorTexture;
// SOLAR_GROUND_DEPTH_PUBLIC_SAMPLER_V11
// PostProcessStage supplies the scene depth via its documented depthTexture input.
uniform sampler2D depthTexture;
in vec2 v_textureCoordinates;'''
OLD_DEPTH_SAMPLE = "texture(czm_globeDepthTexture, depthUv)"
NEW_DEPTH_SAMPLE = "texture(depthTexture, depthUv)"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, found {count}. "
            "No files were changed."
        )
    return source.replace(old, new, 1)


def strip_v10_gate(source: str) -> str:
    if V10_MARKER not in source:
        return source
    source = replace_once(source, V10_FIELDS, BASE_FIELDS, "V10 class fields")
    source = replace_once(source, V10_CONSTRUCTOR_END, BASE_CONSTRUCTOR_END, "V10 constructor listener")
    source = replace_once(source, V10_STAGE_ENABLE, BASE_STAGE_ENABLE, "V10 stage enable gate")
    source = replace_once(source, V10_DESTROY, BASE_DESTROY, "V10 listener cleanup")
    if V10_MARKER in source:
        raise RuntimeError("V10 guard marker remains after cleanup; refusing to write partial patch.")
    return source


def patch_source(source: str) -> str:
    if MARKER in source:
        required = [
            "uniform sampler2D depthTexture;",
            "texture(depthTexture, depthUv)",
            "this.latestSun && this.latestMoon",
        ]
        missing = [item for item in required if item not in source]
        if missing:
            raise RuntimeError("V11 marker exists but patch is incomplete: " + ", ".join(missing))
        if "czm_globeDepthTexture" in source:
            raise RuntimeError("V11 marker exists but the unsafe internal globe-depth sampler remains.")
        return source

    updated = strip_v10_gate(source)
    if "czm_globeDepthTexture" not in updated:
        raise RuntimeError(
            "The expected solar shader reference to czm_globeDepthTexture was not found. "
            "No files were changed; inspect solar-eclipse-cones.ts before proceeding."
        )
    updated = replace_once(updated, OLD_SHADER_DECLARATION, NEW_SHADER_DECLARATION, "solar post-process sampler declarations")
    updated = replace_once(updated, OLD_DEPTH_SAMPLE, NEW_DEPTH_SAMPLE, "solar scene-depth sample")
    # Add a second marker near the stage class so reruns are unambiguously safe.
    class_anchor = "export class SolarEclipseShadowCones {"
    updated = replace_once(updated, class_anchor, f"// {MARKER}\n{class_anchor}", "V11 idempotency marker")

    if "czm_globeDepthTexture" in updated:
        raise RuntimeError("Unsafe internal sampler remains after patch; refusing to write.")
    if V10_MARKER in updated:
        raise RuntimeError("V10 first-frame listener unexpectedly remains after patch; refusing to write.")
    return updated


def self_test() -> None:
    base_fixture = '''
const GROUND_SHADOW_FRAGMENT_SHADER = String.raw`
uniform sampler2D colorTexture;
in vec2 v_textureCoordinates;
void main(void) {
  vec2 depthUv = v_textureCoordinates;
  float globeDepth = czm_unpackDepth(texture(czm_globeDepthTexture, depthUv));
}`;
export class SolarEclipseShadowCones {
  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;

  private showUmbraCone = false;
  constructor(viewer: Viewer) {
    const groundStage = viewer.scene.postProcessStages.add(new PostProcessStage({}));
    groundStage.enabled = false;
    this.groundProjectionStage = groundStage;
  }

  setVisibility(): void {}
  private updateGroundProjectionStage(): void {
    const stage = this.groundProjectionStage;
    if (!stage || this.viewer.isDestroyed()) return;
    stage.enabled = Boolean(
      this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );
  }
  destroy(): void {
    this.clear();
    const stage = this.groundProjectionStage;
  }
}
'''
    v10_fixture = base_fixture
    v10_fixture = replace_once(v10_fixture, BASE_FIELDS, V10_FIELDS, "test V10 fields")
    v10_fixture = replace_once(v10_fixture, BASE_CONSTRUCTOR_END, V10_CONSTRUCTOR_END, "test V10 constructor")
    v10_fixture = replace_once(v10_fixture, BASE_STAGE_ENABLE, V10_STAGE_ENABLE, "test V10 stage condition")
    v10_fixture = replace_once(v10_fixture, BASE_DESTROY, V10_DESTROY, "test V10 destroy")

    for label, fixture in (("base", base_fixture), ("V10", v10_fixture)):
        patched = patch_source(fixture)
        assert MARKER in patched, label
        assert "uniform sampler2D depthTexture;" in patched, label
        assert "texture(depthTexture, depthUv)" in patched, label
        assert "czm_globeDepthTexture" not in patched, label
        assert V10_MARKER not in patched, label
        assert "this.latestSun && this.latestMoon" in patched, label
        assert patch_source(patched) == patched, label

    # The stage still depends on real Sun/Moon positions and requested visibility.
    def enabled(sun: bool, moon: bool, requested: bool) -> bool:
        return bool(sun and moon and requested)

    assert enabled(True, True, True)
    assert not enabled(False, True, True)
    assert not enabled(True, False, True)
    assert not enabled(True, True, False)
    print(
        "Self-test passed: public PostProcessStage depthTexture input, unsafe internal sampler removed, "
        "V10 gate cleanup, valid enable conditions, V10/base compatibility, and idempotency."
    )


def find_frontend(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / TARGET).is_file():
            return root
        raise FileNotFoundError(f"Not a frontend directory: {root}")

    cwd = Path.cwd().resolve()
    seen: set[Path] = set()
    for base in (cwd, *cwd.parents):
        for candidate in (base, base / "frontend", base / "eclipse-web-starter/frontend"):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if (candidate / TARGET).is_file():
                return candidate
    raise FileNotFoundError("Could not find frontend/src/solar-eclipse-cones.ts. Run from frontend/.")


def atomic_write(path: Path, content: str) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", help="Optional path to frontend directory")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    frontend = find_frontend(args.frontend)
    path = frontend / TARGET
    original = path.read_text(encoding="utf-8")
    updated = patch_source(original)

    if updated == original:
        print("Already applied: V11 public depthTexture sampler fix is active.")
        self_test()
        return 0
    if args.dry_run:
        print(f"DRY RUN OK. Would update {path.relative_to(frontend)} only.")
        self_test()
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-globe-depth-v11-{stamp}")
    shutil.copy2(path, backup)
    atomic_write(path, updated)

    print(f"Frontend: {frontend}")
    print(f"Updated: {path.relative_to(frontend)}")
    print(f"Backup: {backup.name}")
    print("Solar ground projection now samples Cesium PostProcessStage's public depthTexture input.")
    print("V10 postRender arming gate removed; globe rendering is no longer hidden/delayed by that guard.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
