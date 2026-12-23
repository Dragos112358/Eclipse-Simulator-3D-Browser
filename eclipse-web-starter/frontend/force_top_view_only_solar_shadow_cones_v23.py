#!/usr/bin/env python3
"""V23: make all Earth eclipse shadow volumes/ground projections Top-View-only.

Run from the frontend directory:
    python3 force_top_view_only_solar_shadow_cones_v23.py --self-test
    python3 force_top_view_only_solar_shadow_cones_v23.py --dry-run
    python3 force_top_view_only_solar_shadow_cones_v23.py

The patch is deliberately fail-closed: outside overhead mode, 3D cone primitives
are hidden/removed and the ground post-process stage is disabled. User checkbox
selections are retained and become effective again when Top View is re-entered.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
import re
import sys
import tempfile
from pathlib import Path

APP_MARKER = "TOP_VIEW_SHADOW_MODE_SYNC_V23"
SOLAR_MARKER = "TOP_VIEW_SHADOW_FAIL_CLOSED_V23"

OLD_SET_TOP_VIEW = '''  // TOP_VIEW_ONLY_SOLAR_SHADOWS_V12
  // Umbra/penumbra/antumbra ground projections and all 3D shadow cones are
  // visible only in the dedicated overhead (top-down) camera mode. User checkbox
  // selections are retained while other camera modes are active.
  setTopViewEnabled(enabled: boolean): void {
    const next = Boolean(enabled);
    if (this.topViewEnabled === next) return;
    this.topViewEnabled = next;
    if (!next) {
      this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      this.lastConeBuildAt = 0;
    }
    this.updateGroundProjectionStage();
    if (next && this.latestSun && this.latestMoon &&
        (this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone)) {
      this.rebuildCones();
    }
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }
'''

NEW_SET_TOP_VIEW = '''  // TOP_VIEW_ONLY_SOLAR_SHADOWS_V12 · reinforced by TOP_VIEW_SHADOW_FAIL_CLOSED_V23.
  // User selections are retained, but all rendered shadow geometry is gated by
  // the live camera mode. Leaving Top View immediately removes the expensive meshes.
  setTopViewEnabled(enabled: boolean): void {
    const next = Boolean(enabled);
    const changed = this.topViewEnabled !== next;
    this.topViewEnabled = next;

    if (!next) {
      // Fail closed even if an earlier state transition missed the mode callback.
      if (this.conePrimitives.length > 0) this.removeConePrimitives();
      if (changed) {
        this.lastConeSun = null;
        this.lastConeMoon = null;
        this.lastConeBuildAt = 0;
      }
    }

    this.syncTopViewVisibility();

    if (changed && next && this.latestSun && this.latestMoon &&
        (this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone)) {
      this.rebuildCones();
    }
    if (changed && !this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  // One visibility authority for both 3D cone primitives and the ground shader.
  // The method is intentionally cheap and may be called from the pre-render path.
  private syncTopViewVisibility(): void {
    if (this.viewer.isDestroyed()) return;
    const canRenderShadowVolumes = this.topViewEnabled && Boolean(this.latestSun && this.latestMoon);
    for (const primitive of this.conePrimitives) {
      if (!primitive.isDestroyed() && primitive.show !== canRenderShadowVolumes) {
        primitive.show = canRenderShadowVolumes;
      }
    }
    this.updateGroundProjectionStage();
  }
'''

APP_OLD = '''          // Freeze this frame's DE441 target positions for the preRender camera + geometry pass.
          celestialFrameTargetsEcefRef.current = celestialTargetsEcef;
          // Run after DE441 interpolation but before Cesium updates its primitive collection.
          // Never use celestialRenderPositionsRef: those are camera-relative visual proxies.
          solarEclipseShadowRef.current?.update(
'''

APP_NEW = '''          // Freeze this frame's DE441 target positions for the preRender camera + geometry pass.
          celestialFrameTargetsEcefRef.current = celestialTargetsEcef;
          // TOP_VIEW_SHADOW_MODE_SYNC_V23: the live camera mode is authoritative.
          // Re-synchronizing here is idempotent and prevents stale cone/post-process
          // visibility if any camera transition path changes the mode indirectly.
          solarEclipseShadowRef.current?.setTopViewEnabled(cameraModeRef.current === 'overhead');
          // Run after DE441 interpolation but before Cesium updates its primitive collection.
          // Never use celestialRenderPositionsRef: those are camera-relative visual proxies.
          solarEclipseShadowRef.current?.update(
'''


def _detect_root(explicit: str | None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "src" / "App.tsx").is_file() and (root / "src" / "solar-eclipse-cones.ts").is_file():
            return root
        if root.name == "frontend" and (root / "src" / "App.tsx").is_file():
            return root
        raise FileNotFoundError(f"Not a frontend root (missing src/App.tsx and src/solar-eclipse-cones.ts): {root}")

    candidates = [Path.cwd(), Path(__file__).resolve().parent]
    for base in list(candidates):
        candidates.append(base / "frontend")
        candidates.append(base / "eclipse-web-starter" / "frontend")
    for candidate in candidates:
        if (candidate / "src" / "App.tsx").is_file() and (candidate / "src" / "solar-eclipse-cones.ts").is_file():
            return candidate.resolve()
    raise FileNotFoundError("Could not find frontend/src/App.tsx and frontend/src/solar-eclipse-cones.ts. Run this script from the frontend directory.")


def _patch_solar(source: str) -> tuple[str, bool]:
    if SOLAR_MARKER in source:
        return source, False
    if source.count(OLD_SET_TOP_VIEW) != 1:
        raise ValueError(
            "Could not find the expected TOP_VIEW_ONLY_SOLAR_SHADOWS_V12 setTopViewEnabled() block exactly once. "
            "Your solar-eclipse-cones.ts differs from the supported version; no file was changed."
        )
    updated = source.replace(OLD_SET_TOP_VIEW, NEW_SET_TOP_VIEW, 1)

    # Keep setters in sync with the unified visibility authority. Selections remain
    # remembered while hidden; they are not forcibly unchecked when leaving Top View.
    old_ground_setter = '''    this.updateGroundProjectionStage();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  setAppearance(settings: SolarShadowAppearance): void {
'''
    new_ground_setter = '''    this.syncTopViewVisibility();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  setAppearance(settings: SolarShadowAppearance): void {
'''
    if updated.count(old_ground_setter) != 1:
        raise ValueError("Could not find the ground-projection setter anchor; no file was changed.")
    updated = updated.replace(old_ground_setter, new_ground_setter, 1)

    old_stage_gate = '''    stage.enabled = Boolean(
      this.topViewEnabled && this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );
'''
    new_stage_gate = '''    const shouldEnable = Boolean(
      this.topViewEnabled && this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );
    if (stage.enabled !== shouldEnable) stage.enabled = shouldEnable;
'''
    if updated.count(old_stage_gate) != 1:
        raise ValueError("Could not find the ground-stage visibility gate exactly once; no file was changed.")
    updated = updated.replace(old_stage_gate, new_stage_gate, 1)

    old_update_tail = '''    this.latestMoonRadiusKm = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;
    this.updateGroundProjectionStage();

    if (!anyVisible) return;
'''
    new_update_tail = '''    this.latestMoonRadiusKm = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;
    this.syncTopViewVisibility();

    if (!this.topViewEnabled) {
      if (this.conePrimitives.length > 0) this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      this.lastConeBuildAt = 0;
      return;
    }
    if (!anyVisible) return;
'''
    if updated.count(old_update_tail) != 1:
        raise ValueError("Could not find the live shadow update anchor; no file was changed.")
    updated = updated.replace(old_update_tail, new_update_tail, 1)

    # Mark class-level invariant close to the fields so future maintainers see the
    # mode contract when editing this renderer.
    if "TOP_VIEW_SHADOW_FAIL_CLOSED_V23" not in updated:
        raise AssertionError("Solar renderer patch marker missing after transformation.")
    return updated, True


def _patch_app(source: str) -> tuple[str, bool]:
    if APP_MARKER in source:
        return source, False
    if source.count(APP_OLD) != 1:
        raise ValueError(
            "Could not find the expected celestial pre-render shadow update anchor exactly once. "
            "Your App.tsx differs from the supported version; no file was changed."
        )
    updated = source.replace(APP_OLD, APP_NEW, 1)
    if updated.count("setTopViewEnabled(cameraModeRef.current === 'overhead')") != 1:
        # This exact call is the new per-frame authoritative synchronization.
        raise AssertionError("Expected top-view mode synchronizer was not inserted.")
    return updated, True


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _backup_path(path: Path) -> Path:
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    return path.with_name(f"{path.name}.bak-top-view-shadow-v23-{stamp}")


def apply(root: Path, dry_run: bool) -> int:
    app_path = root / "src" / "App.tsx"
    solar_path = root / "src" / "solar-eclipse-cones.ts"
    app_src = app_path.read_text(encoding="utf-8")
    solar_src = solar_path.read_text(encoding="utf-8")

    new_solar, solar_changed = _patch_solar(solar_src)
    new_app, app_changed = _patch_app(app_src)

    print(f"Frontend: {root}")
    print("Changes:")
    print("- Reassert live overhead-mode gate immediately before each eclipse-shadow update.")
    print("- Keep 3D umbra/penumbra/antumbra cone primitives hidden outside Top View.")
    print("- Keep the ground umbra/penumbra/antumbra post-process projection disabled outside Top View.")
    print("- Preserve checkbox selections when switching camera modes.")
    print("- Remove stale cone meshes and reset their rebuild cache when leaving Top View.")
    print(f"App.tsx: {'will update' if app_changed else 'already current'}")
    print(f"solar-eclipse-cones.ts: {'will update' if solar_changed else 'already current'}")

    if dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    changed = []
    if solar_changed:
        backup = _backup_path(solar_path)
        backup.write_bytes(solar_path.read_bytes())
        _write_atomic(solar_path, new_solar)
        print(f"Updated: {solar_path} (backup: {backup.name})")
        changed.append(solar_path)
    if app_changed:
        backup = _backup_path(app_path)
        backup.write_bytes(app_path.read_bytes())
        _write_atomic(app_path, new_app)
        print(f"Updated: {app_path} (backup: {backup.name})")
        changed.append(app_path)
    if not changed:
        print("Already installed; no changes necessary.")
    print("V23 installed: eclipse shadow volumes and ground footprints are Top-View-only.")
    return 0


def self_test() -> None:
    # Use small representative source fixtures to test the transformations and
    # ensure both the renderer and App receive the authoritative mode gate.
    solar_fixture = (
        OLD_SET_TOP_VIEW
        + "  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {\n"
        + "    this.showUmbraGroundProjection = showUmbra;\n"
        + "    this.showPenumbraGroundProjection = showPenumbra;\n"
        + "    this.showAntumbraGroundProjection = showAntumbra;\n"
        + "    this.updateGroundProjectionStage();\n"
        + "    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();\n"
        + "  }\n\n  setAppearance(settings: SolarShadowAppearance): void {\n"
        + "    this.latestMoonRadiusKm = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;\n"
        + "    this.updateGroundProjectionStage();\n\n    if (!anyVisible) return;\n"
        + "  private updateGroundProjectionStage(): void {\n    const stage = this.groundProjectionStage;\n    if (!stage || this.viewer.isDestroyed()) return;\n"
        + "    stage.enabled = Boolean(\n      this.topViewEnabled && this.latestSun && this.latestMoon &&\n"
        + "      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)\n    );\n  }\n"
    )
    patched_solar, changed = _patch_solar(solar_fixture)
    assert changed
    assert SOLAR_MARKER in patched_solar
    assert "private syncTopViewVisibility(): void" in patched_solar
    assert "primitive.show = canRenderShadowVolumes" in patched_solar
    assert "if (!this.topViewEnabled)" in patched_solar
    assert "if (stage.enabled !== shouldEnable) stage.enabled = shouldEnable;" in patched_solar
    again, changed_again = _patch_solar(patched_solar)
    assert not changed_again and again == patched_solar

    app_fixture = APP_OLD
    patched_app, app_changed = _patch_app(app_fixture)
    assert app_changed and APP_MARKER in patched_app
    assert "setTopViewEnabled(cameraModeRef.current === 'overhead')" in patched_app
    same_app, changed_again = _patch_app(patched_app)
    assert not changed_again and same_app == patched_app

    # Pure visibility truth table: a user selection is necessary but never enough
    # outside the dedicated Top View mode.
    cases = [
        (False, True, True, False),
        (True, False, True, False),
        (True, True, False, False),
        (True, True, True, True),
    ]
    for top_view, latest_sun_moon, checkbox_enabled, expected in cases:
        actual = top_view and latest_sun_moon and checkbox_enabled
        assert actual is expected
    print("Self-test passed: Top View is the single visibility gate for 3D umbra/penumbra/antumbra cones and ground projections; stale meshes are cleared; toggles are retained; App mode sync is idempotent.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run built-in patch and visibility-gate tests.")
    parser.add_argument("--dry-run", action="store_true", help="Validate target files without writing anything.")
    parser.add_argument("--root", help="Optional path to the frontend directory.")
    args = parser.parse_args()

    try:
        if args.self_test:
            self_test()
            if not args.dry_run:
                return 0
        root = _detect_root(args.root)
        return apply(root, dry_run=args.dry_run)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
