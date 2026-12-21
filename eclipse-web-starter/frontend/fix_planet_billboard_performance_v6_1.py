#!/usr/bin/env python3
"""Remove the per-frame CPU canvas bottleneck introduced by planet billboard V5.

V5 reprojected and relit seven 512px planet canvases about every 180 ms, then
encoded each to a PNG data URL. That work runs on the main thread and can crush
frame rate. V6.1 keeps the texture projection as a one-time load operation, passes
the HTMLCanvasElement directly to Cesium, and animates Billboard.rotation only.

This is a low-cost screen-space spin approximation, not a physically correct
3D globe rotation. The texture stays visible and the animation no longer rebuilds
pixel buffers every frame. The Moon/Sun renderer and DE441 positions are untouched.

Run from frontend/:
  python3 fix_planet_billboard_performance_v6_1.py --self-test
  python3 fix_planet_billboard_performance_v6_1.py --dry-run
  python3 fix_planet_billboard_performance_v6_1.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

RENDERER_V5_MARKER = "PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5"
APP_V5_MARKER = "PLANET_ELLIPSOIDS_HIDDEN_BILLBOARD_RENDERER_V5"
APP_FRAME_MARKER = "PLANET_BILLBOARD_FRAME_TARGETS_V5"
V6_MARKER = "PLANET_BILLBOARD_NO_PER_FRAME_CANVAS_V6_1"

NEW_STATE_TYPE = '''type PlanetDiscState = {
  billboard: DiscBillboard;
  sourceImage: HTMLImageElement | null;
  lastSpinAngle: number;
};

'''

NEW_UPDATE_METHOD = '''  private updatePlanetBillboards(frame: CelestialDiscFrame): void {
    // V6.1 performance path: never read/write canvas pixels or encode PNGs here.
    // Billboard position/size/rotation are small GPU attribute updates; the
    // projected texture canvas is generated once when each image loads.
    const visibleNames = new Set<string>();
    const now = performance.now();

    for (const target of frame.planetBodies ?? []) {
      const state = this.planetDiscs.get(target.name);
      if (!state?.sourceImage) continue;

      const angularDiameter = target.angularDiameterDeg;
      if (!Number.isFinite(angularDiameter) || angularDiameter <= 0) {
        if (state.billboard.show) state.billboard.show = false;
        continue;
      }

      const cameraToPlanet = Cartesian3.subtract(
        target.positionEcef,
        frame.cameraPositionEcef,
        new Cartesian3(),
      );
      const cameraDistance = Cartesian3.magnitude(cameraToPlanet);
      if (!Number.isFinite(cameraDistance) || cameraDistance <= 0) {
        if (state.billboard.show) state.billboard.show = false;
        continue;
      }
      Cartesian3.divideByScalar(cameraToPlanet, cameraDistance, cameraToPlanet);
      state.billboard.position = pointOnRay(
        frame.cameraPositionEcef,
        cameraToPlanet,
        frame.visualDistanceM,
      );

      // Avoid absurd pixel sizes at near-zero optical FOV while retaining the
      // apparent angular size for normal zoom levels.
      const requestedDiameter = angularDiameterPixels(frame.camera, this.viewer, angularDiameter);
      const viewportLimit = Math.max(
        32,
        Math.min(this.viewer.canvas.clientWidth || 1, this.viewer.canvas.clientHeight || 1) * 0.82,
      );
      const diameterPixels = Math.max(1, Math.min(
        Number.isFinite(requestedDiameter) ? requestedDiameter : 1,
        viewportLimit,
      ));
      if (Math.abs(state.billboard.width - diameterPixels) > 0.5) {
        state.billboard.width = diameterPixels;
        state.billboard.height = diameterPixels;
      }
      if (!state.billboard.show) state.billboard.show = true;
      visibleNames.add(target.name);

      // Cesium rotates the already-uploaded billboard texture on the GPU.
      // This is intentionally a screen-space disc spin; it avoids all CPU
      // reprojection, per-pixel lighting and canvas.toDataURL work per frame.
      const periodSeconds = PLANET_VISUAL_SPIN_PERIOD_SECONDS[target.name] ?? 60;
      const spinAngle = ((now / 1000) * TWO_PI / periodSeconds) % TWO_PI;
      const delta = Number.isFinite(state.lastSpinAngle)
        ? Math.atan2(
            Math.sin(spinAngle - state.lastSpinAngle),
            Math.cos(spinAngle - state.lastSpinAngle),
          )
        : Number.POSITIVE_INFINITY;
      if (!Number.isFinite(state.lastSpinAngle) || Math.abs(delta) >= 0.008) {
        state.billboard.rotation = spinAngle;
        state.lastSpinAngle = spinAngle;
      }
    }

    for (const [name, state] of this.planetDiscs) {
      if (!visibleNames.has(name) && state.billboard.show) state.billboard.show = false;
    }
  }

'''


def find_root(explicit: str | None = None) -> Path:
    required = (
        Path("frontend/src/App.tsx"),
        Path("frontend/src/celestial-disc-renderer.ts"),
        Path("frontend/src/celestial-textures.ts"),
    )
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if all((root / item).is_file() for item in required):
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter root: {root}")

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if all((candidate / item).is_file() for item in required):
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from repository root, "
        "eclipse-web-starter/, or frontend/."
    )


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed for {label}: expected exactly one matching block, "
            f"found {count}. No files were changed."
        )
    return source.replace(old, new, 1)


def patch_renderer(source: str) -> str:
    if V6_MARKER in source:
        return source
    if RENDERER_V5_MARKER not in source:
        raise RuntimeError(
            "celestial-disc-renderer.ts does not contain the V5 planet billboard renderer. "
            "V6 is a performance fix for V5 and will not guess how to patch another renderer. "
            "No files were changed."
        )

    # Replace the V5 state shape (which carried obsolete canvas-update timing).
    state_pattern = r"(?ms)^type PlanetDiscState = \{\n.*?^\};\n\n"
    source, state_count = re.subn(state_pattern, NEW_STATE_TYPE, source, count=1)
    if state_count != 1:
        raise RuntimeError(
            "Preflight failed: could not identify exactly one PlanetDiscState type. "
            "No files were changed."
        )

    # Delete the expensive full-canvas CPU lighting pass; it is not used in V6.
    # In the actual V5 file, PlanetDiscState is declared BEFORE this helper,
    # not after it. Match the top-level function terminator without assuming
    # declaration order. The old V6 look-ahead was inverted and never matched.
    shade_pattern = r"(?ms)^function projectLitPlanetDisc\(\n.*?^\}\n\n"
    source, shade_count = re.subn(shade_pattern, "", source, count=1)
    if shade_count != 1:
        raise RuntimeError(
            "Preflight failed: could not identify the V5 per-pixel lighting helper. "
            "No files were changed."
        )

    # Initial projection happens once at texture load, then Cesium receives the
    # canvas directly (supported by Billboard.image), avoiding base64 PNG encode.
    source = replace_exact(
        source,
        "state.billboard.image = canvasToDataUrl(initialCanvas);",
        "state.billboard.image = initialCanvas;",
        "one-time planet canvas assignment",
    )
    source = replace_exact(
        source,
        "        lastCanvasUpdateAt: 0,\n        lastSpinAngle: Number.NaN,",
        "        lastSpinAngle: Number.NaN,",
        "obsolete per-frame canvas timestamp",
    )

    update_pattern = r"(?ms)^  private updatePlanetBillboards\(frame: CelestialDiscFrame\): void \{\n.*?^  \}\n\n(?=  private async loadMoonTexture)"
    source, update_count = re.subn(
        update_pattern,
        NEW_UPDATE_METHOD,
        source,
        count=1,
    )
    if update_count != 1:
        raise RuntimeError(
            "Preflight failed: could not identify exactly one V5 updatePlanetBillboards method. "
            "No files were changed."
        )

    # Postconditions: the planet render/update path must not use expensive canvas APIs.
    method_match = re.search(
        r"(?ms)^  private updatePlanetBillboards\(frame: CelestialDiscFrame\): void \{\n.*?^  \}",
        source,
    )
    if not method_match:
        raise RuntimeError("Post-check failed: planet updater missing. No files were changed.")
    method = method_match.group(0)
    forbidden = ("getImageData(", "putImageData(", "projectEquirectangularToDisc(", "projectLitPlanetDisc(", "toDataURL(")
    found = [token for token in forbidden if token in method]
    if found:
        raise RuntimeError(
            f"Post-check failed: expensive canvas calls remain in planet updater: {found}. "
            "No files were changed."
        )
    if "state.billboard.rotation = spinAngle;" not in method:
        raise RuntimeError("Post-check failed: GPU billboard rotation missing. No files were changed.")
    if "state.billboard.image = initialCanvas;" not in source:
        raise RuntimeError("Post-check failed: direct cached canvas assignment missing. No files were changed.")

    source += f"\n// {V6_MARKER}\n"
    return source


def self_test() -> None:
    # Match the real V5 file: the state type is declared before the shading helper.
    fixture = "\n".join([
        "// PLANET_CANVAS_BILLBOARD_TEXTURE_RENDERER_V5",
        "type PlanetDiscState = {",
        "  billboard: DiscBillboard;",
        "  sourceImage: HTMLImageElement | null;",
        "  lastCanvasUpdateAt: number;",
        "  lastSpinAngle: number;",
        "};",
        "",
        "function projectLitPlanetDisc(\n  source: HTMLCanvasElement,\n): HTMLCanvasElement {",
        "  const pixels = context.getImageData(0, 0, 2, 2).data;",
        "  context.putImageData(image, 0, 0);",
        "  return canvas;",
        "}",
        "",
        "  state.billboard.image = canvasToDataUrl(initialCanvas);",
        "        lastCanvasUpdateAt: 0,",
        "        lastSpinAngle: Number.NaN,",
        "  private updatePlanetBillboards(frame: CelestialDiscFrame): void {",
        "    const canvas = projectEquirectangularToDisc(image);",
        "    const litCanvas = projectLitPlanetDisc(canvas, frame.camera, light);",
        "    state.billboard.image = canvasToDataUrl(litCanvas);",
        "  }",
        "",
        "  private async loadMoonTexture(): Promise<void> {",
        "    // Moon loader remains untouched.",
        "  }",
    ])
    patched = patch_renderer(fixture)
    assert V6_MARKER in patched
    assert "state.billboard.image = initialCanvas;" in patched
    assert "state.billboard.rotation = spinAngle;" in patched
    update = re.search(
        r"(?ms)^  private updatePlanetBillboards\(frame: CelestialDiscFrame\): void \{\n.*?^  \}",
        patched,
    )
    assert update
    assert "projectEquirectangularToDisc(" not in update.group(0)
    assert "projectLitPlanetDisc(" not in update.group(0)
    assert "toDataURL(" not in update.group(0)
    assert patch_renderer(patched) == patched
    print("Self-test passed: V5 CPU canvas work removed from per-frame updater; one-time canvas texture, GPU billboard rotation, Moon path preserved, and idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Test the patch without touching project files")
    parser.add_argument("--dry-run", action="store_true", help="Validate and list changes without writing files")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    renderer_path = root / "frontend/src/celestial-disc-renderer.ts"
    app = app_path.read_text(encoding="utf-8")
    renderer_original = renderer_path.read_text(encoding="utf-8")

    if APP_V5_MARKER not in app or APP_FRAME_MARKER not in app:
        raise RuntimeError(
            "App.tsx does not contain the V5 wiring markers. This script expects V5 to be installed; "
            "no files were changed."
        )
    renderer_updated = patch_renderer(renderer_original)

    if renderer_updated == renderer_original:
        print("Already applied: V6.1 no-per-frame-canvas performance path is active.")
        self_test()
        return 0

    if args.dry_run:
        print("DRY RUN OK. The following file would be updated:")
        print("  - frontend/src/celestial-disc-renderer.ts")
        print("No files were changed.")
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = renderer_path.with_name(
        f"celestial-disc-renderer.ts.bak-planet-performance-v6-1-{timestamp}"
    )
    shutil.copy2(renderer_path, backup)
    renderer_path.write_text(renderer_updated, encoding="utf-8")

    print(f"Project: {root}")
    print("Updated: frontend/src/celestial-disc-renderer.ts")
    print(f"Backup: {backup.name}")
    print("Planet textures are projected once on load; per-frame pixel processing and PNG encoding are removed.")
    print("Axial spin is approximated with Cesium GPU billboard rotation; Moon/Sun and DE441 positions are unchanged.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
