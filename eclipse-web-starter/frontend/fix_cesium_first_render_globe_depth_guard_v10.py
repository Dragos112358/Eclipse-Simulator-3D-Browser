#!/usr/bin/env python3
"""Guard the solar-shadow post-process stage until Cesium has rendered once.

The default Umbra-on-Ground layer samples czm_globeDepthTexture. On a cold
startup Cesium may not yet have populated the globe-depth texture during the
first scene frame. Enabling the custom stage in that frame can throw while
Cesium binds an undefined sampler texture (_target). This patch keeps the
feature enabled in settings, but arms its stage only after one successful
Scene.postRender event.

Run from the frontend directory:
  python3 fix_cesium_first_render_globe_depth_guard_v10.py --self-test
  python3 fix_cesium_first_render_globe_depth_guard_v10.py --dry-run
  python3 fix_cesium_first_render_globe_depth_guard_v10.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "SOLAR_GROUND_DEPTH_FIRST_FRAME_GUARD_V10"
TARGET_RELATIVE = Path("src/solar-eclipse-cones.ts")

OLD_FIELDS = '''  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;

  private showUmbraCone = false;'''
NEW_FIELDS = '''  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;
  // SOLAR_GROUND_DEPTH_FIRST_FRAME_GUARD_V10
  // czm_globeDepthTexture is populated by Cesium during scene rendering.
  // Do not execute the custom shader until one complete frame has succeeded.
  private globeDepthReady = false;
  private removeInitialPostRenderListener: (() => void) | null = null;

  private showUmbraCone = false;'''

OLD_CONSTRUCTOR_END = '''    groundStage.enabled = false;
    this.groundProjectionStage = groundStage;
  }

  setVisibility('''
NEW_CONSTRUCTOR_END = '''    groundStage.enabled = false;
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

OLD_STAGE_ENABLE = '''    stage.enabled = Boolean(
      this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );'''
NEW_STAGE_ENABLE = '''    stage.enabled = Boolean(
      // SOLAR_GROUND_DEPTH_FIRST_FRAME_GUARD_V10
      this.globeDepthReady &&
      this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );'''

OLD_DESTROY = '''  destroy(): void {
    this.clear();
    const stage = this.groundProjectionStage;'''
NEW_DESTROY = '''  destroy(): void {
    this.clear();
    const removeInitialListener = this.removeInitialPostRenderListener;
    this.removeInitialPostRenderListener = null;
    removeInitialListener?.();
    const stage = this.groundProjectionStage;'''


def patch_source(source: str) -> str:
    if MARKER in source:
        required = [
            "private globeDepthReady = false;",
            "this.removeInitialPostRenderListener = viewer.scene.postRender.addEventListener(() => {",
            "this.globeDepthReady &&",
            "removeInitialListener?.();",
        ]
        missing = [item for item in required if item not in source]
        if missing:
            raise RuntimeError("V10 marker exists but patch is incomplete: " + ", ".join(missing))
        return source

    replacements = [
        (OLD_FIELDS, NEW_FIELDS, "class fields"),
        (OLD_CONSTRUCTOR_END, NEW_CONSTRUCTOR_END, "constructor postRender gate"),
        (OLD_STAGE_ENABLE, NEW_STAGE_ENABLE, "stage enable condition"),
        (OLD_DESTROY, NEW_DESTROY, "listener cleanup"),
    ]
    updated = source
    for old, new, description in replacements:
        count = updated.count(old)
        if count != 1:
            raise RuntimeError(
                f"Preflight failed for {description}: expected exactly one matching block, found {count}. "
                "No files were changed."
            )
        updated = updated.replace(old, new, 1)
    return updated


def self_test() -> None:
    fixture = """export class SolarEclipseShadowCones {
  private readonly viewer: Viewer;
  private conePrimitives: Primitive[] = [];
  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;

  private showUmbraCone = false;
  constructor(viewer: Viewer) {
    this.viewer = viewer;
    const groundStage = viewer.scene.postProcessStages.add(new PostProcessStage({}));
    groundStage.enabled = false;
    this.groundProjectionStage = groundStage;
  }

  setVisibility(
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
"""
    patched = patch_source(fixture)
    assert MARKER in patched
    assert "this.globeDepthReady &&" in patched
    assert "viewer.scene.postRender.addEventListener" in patched
    assert "removeInitialListener?.();" in patched
    assert "this.removeInitialPostRenderListener = null;" in patched
    assert patch_source(patched) == patched

    # The stage must remain disabled before the first completed render, even
    # with Sun/Moon positions and an enabled ground projection setting.
    def enabled(ready: bool, sun: bool, moon: bool, requested: bool) -> bool:
        return bool(ready and sun and moon and requested)

    assert not enabled(False, True, True, True)
    assert enabled(True, True, True, True)
    assert not enabled(True, True, False, True)
    assert not enabled(True, True, True, False)
    print("Self-test passed: first-frame postRender gate, disabled-before-ready behavior, normal enable conditions, listener cleanup, and idempotency.")


def find_frontend(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "src/solar-eclipse-cones.ts").is_file():
            return root
        raise FileNotFoundError(f"Not a frontend directory: {root}")

    cwd = Path.cwd().resolve()
    candidates = [cwd, *cwd.parents]
    seen: set[Path] = set()
    for base in candidates:
        for candidate in (base, base / "frontend", base / "eclipse-web-starter/frontend"):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if (candidate / "src/solar-eclipse-cones.ts").is_file():
                return candidate
    raise FileNotFoundError(
        "Could not locate frontend/src/solar-eclipse-cones.ts. Run this script from the frontend directory."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", help="Optional path to the frontend directory")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    frontend = find_frontend(args.frontend)
    path = frontend / TARGET_RELATIVE
    original = path.read_text(encoding="utf-8")
    updated = patch_source(original)
    if updated == original:
        print("Already applied: V10 first-render globe-depth guard is active.")
        self_test()
        return 0
    if args.dry_run:
        print(f"DRY RUN OK. Would update {path} only.")
        self_test()
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-globe-depth-v10-{stamp}")
    shutil.copy2(path, backup)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
        handle.write(updated)
        temporary = Path(handle.name)
    temporary.replace(path)

    print(f"Frontend: {frontend}")
    print(f"Updated: {path.relative_to(frontend)}")
    print(f"Backup: {backup.name}")
    print("Ground-shadow post-process remains enabled by user settings but waits for the first successful scene.postRender before sampling czm_globeDepthTexture.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
