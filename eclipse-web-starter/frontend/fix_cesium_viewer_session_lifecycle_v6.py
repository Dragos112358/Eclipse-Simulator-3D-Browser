#!/usr/bin/env python3
"""Harden Cesium viewer teardown/re-entry after intermittent WebGL _target errors.

This targeted installer applies three defensive changes:
1. Avoid React.StrictMode's development-only setup/cleanup/setup replay for the
   imperative Cesium Viewer (one WebGL context is created per effect lifecycle).
2. Clear transient celestial camera/telemetry targets whenever a viewer session
   starts or ends, so no camera lock / saved camera pose crosses viewer sessions.
3. Dispose an asynchronously loaded planetary Material if its viewer session was
   destroyed before the texture finished loading.

It does not change planetary geometry, textures, simulation time, astronomy,
DE441 calculations, or persisted user settings/bookmarks.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "CESIUM_VIEWER_SESSION_LIFECYCLE_V6"
MAIN_MARKER = "CESIUM_SINGLE_VIEWER_LIFECYCLE_V6"
APP_MARKER = "CESIUM_SESSION_TARGET_RESET_V6"
PLANET_MARKER = "PLANETARY_ASYNC_MATERIAL_DISPOSE_V6"

MAIN_OLD = """import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import './style.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><App /></React.StrictMode>
);
"""
MAIN_NEW = """// CESIUM_SINGLE_VIEWER_LIFECYCLE_V6
// Cesium owns an imperative WebGL context and several asynchronous GPU resources.
// Do not replay its Viewer setup/cleanup in React's development StrictMode cycle.
import ReactDOM from 'react-dom/client';
import App from './App';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import './style.css';

ReactDOM.createRoot(document.getElementById('root')!).render(<App />);
"""

APP_SETUP_OLD = """  useEffect(() => {
    const host = globeHost.current;
    if (!host) return undefined;

    let cancelled = false;
"""
APP_SETUP_NEW = """  useEffect(() => {
    const host = globeHost.current;
    if (!host) return undefined;

    // CESIUM_SESSION_TARGET_RESET_V6
    // A tracked body and its saved camera pose belong to exactly one Viewer.
    // Never carry those references across a destroyed/recreated WebGL context.
    opticsModeRef.current = false;
    opticsTargetRef.current = 'Free (None)';
    opticsSavedPoseRef.current = null;
    opticsOpenRef.current = false;
    astronomicalTelemetryTargetRef.current = null;
    astronomicalTelemetryOpenRef.current = false;
    celestialFrameTargetsEcefRef.current = {};
    celestialPositionsRef.current = {};
    celestialRenderPositionsRef.current = {};
    celestialRenderRadiiRef.current = {};
    setOpticsTarget('Free (None)');
    setOpticsBodyInfo(null);
    setAstronomicalTelemetryBody(null);
    setAstronomicalTelemetryOpen(false);

    let cancelled = false;
"""

APP_CLEANUP_OLD = """      lastDroneFrameTimestamp = null;
      clearFlightKeys();
      if (clickHandler && !clickHandler.isDestroyed()) clickHandler.destroy();
"""
APP_CLEANUP_NEW = """      lastDroneFrameTimestamp = null;
      clearFlightKeys();
      // CESIUM_SESSION_TARGET_RESET_V6: detach session-owned camera target state
      // before destroying any renderer or the Viewer that owns its GPU context.
      opticsModeRef.current = false;
      opticsTargetRef.current = 'Free (None)';
      opticsSavedPoseRef.current = null;
      opticsOpenRef.current = false;
      astronomicalTelemetryTargetRef.current = null;
      astronomicalTelemetryOpenRef.current = false;
      if (clickHandler && !clickHandler.isDestroyed()) clickHandler.destroy();
"""

PLANET_OLD_START = """  ): Promise<void> {
    try {
      // Cesium loads the source image into a GPU texture once. The image is not
      // drawn into a canvas and is never re-encoded during animation.
      const material = await Material.fromTypeAsync('Image', {
        image: textureUrl,
        repeat: new Cartesian2(1, 1),
      });
      if (this.destroyed || this.viewer.isDestroyed()) return;
"""
PLANET_NEW_START = """  ): Promise<void> {
    // PLANETARY_ASYNC_MATERIAL_DISPOSE_V6
    // The image material can finish loading after the owning Viewer was destroyed.
    // Keep ownership explicit so that late completions cannot retain old-session
    // texture resources or hand them to a different WebGL context.
    let material: Material | null = null;
    let materialTransferredToPrimitive = false;
    try {
      // Cesium loads the source image into a GPU texture once. The image is not
      // drawn into a canvas and is never re-encoded during animation.
      material = await Material.fromTypeAsync('Image', {
        image: textureUrl,
        repeat: new Cartesian2(1, 1),
      });
      if (this.destroyed || this.viewer.isDestroyed()) {
        if (!material.isDestroyed()) material.destroy();
        return;
      }
"""

PLANET_ADD_OLD = """      state.primitive = this.viewer.scene.primitives.add(primitive);
      this.viewer.scene.requestRender();
"""
PLANET_ADD_NEW = """      state.primitive = this.viewer.scene.primitives.add(primitive);
      materialTransferredToPrimitive = true;
      this.viewer.scene.requestRender();
"""

PLANET_CATCH_OLD = """    } catch (error) {
      console.error(`[Planet GPU sphere] ${name}: texture/mesh creation failed for ${textureUrl}.`, error);
    }
"""
PLANET_CATCH_NEW = """    } catch (error) {
      if (material && !materialTransferredToPrimitive && !material.isDestroyed()) {
        material.destroy();
      }
      console.error(`[Planet GPU sphere] ${name}: texture/mesh creation failed for ${textureUrl}.`, error);
    }
"""


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"Preflight failed for {label}: expected one anchor, found {count}. No files changed.")
    return source.replace(old, new, 1)


def patch_main(source: str) -> str:
    if MAIN_MARKER in source:
        if "<React.StrictMode>" in source:
            raise RuntimeError("StrictMode marker exists but StrictMode wrapper is still present.")
        return source
    return replace_once(source, MAIN_OLD, MAIN_NEW, "main.tsx StrictMode entry point")


def patch_app(source: str) -> str:
    if APP_MARKER in source:
        if "opticsSavedPoseRef.current = null;" not in source:
            raise RuntimeError("Session marker exists but saved camera pose reset is missing.")
        return source
    updated = replace_once(source, APP_SETUP_OLD, APP_SETUP_NEW, "App.tsx Viewer setup")
    updated = replace_once(updated, APP_CLEANUP_OLD, APP_CLEANUP_NEW, "App.tsx Viewer cleanup")
    if updated.count(APP_MARKER) != 2:
        raise RuntimeError("Expected the session reset marker in both setup and cleanup.")
    return updated


def patch_planet_renderer(source: str) -> str:
    if PLANET_MARKER in source:
        if "materialTransferredToPrimitive = true;" not in source:
            raise RuntimeError("Planet material marker exists but ownership transfer is missing.")
        return source
    updated = replace_once(source, PLANET_OLD_START, PLANET_NEW_START, "planet material async load")
    updated = replace_once(updated, PLANET_ADD_OLD, PLANET_ADD_NEW, "planet primitive ownership transfer")
    updated = replace_once(updated, PLANET_CATCH_OLD, PLANET_CATCH_NEW, "planet material error cleanup")
    return updated


def patch_all(files: dict[str, str]) -> dict[str, str]:
    expected = {
        "main.tsx": "<React.StrictMode>",
        "App.tsx": "useEffect(() => {",
        "planetary-mesh-renderer.ts": "Material.fromTypeAsync('Image'",
    }
    for key, token in expected.items():
        if token not in files[key] and {
            "main.tsx": MAIN_MARKER,
            "App.tsx": APP_MARKER,
            "planetary-mesh-renderer.ts": PLANET_MARKER,
        }[key] not in files[key]:
            raise RuntimeError(f"Preflight failed: expected source token absent from {key}.")
    return {
        "main.tsx": patch_main(files["main.tsx"]),
        "App.tsx": patch_app(files["App.tsx"]),
        "planetary-mesh-renderer.ts": patch_planet_renderer(files["planetary-mesh-renderer.ts"]),
    }


def self_test() -> None:
    main = MAIN_OLD
    app = APP_SETUP_OLD + "    let viewer: Viewer | null = null;\n    return () => {\n" + APP_CLEANUP_OLD
    planet = PLANET_OLD_START + "      const appearance = new MaterialAppearance({ material });\n" + PLANET_ADD_OLD + PLANET_CATCH_OLD
    patched = patch_all({"main.tsx": main, "App.tsx": app, "planetary-mesh-renderer.ts": planet})
    assert MAIN_MARKER in patched["main.tsx"] and "<React.StrictMode>" not in patched["main.tsx"]
    assert patched["App.tsx"].count(APP_MARKER) == 2
    assert "opticsTargetRef.current = 'Free (None)';" in patched["App.tsx"]
    assert "astronomicalTelemetryTargetRef.current = null;" in patched["App.tsx"]
    assert "if (!material.isDestroyed()) material.destroy();" in patched["planetary-mesh-renderer.ts"]
    assert "materialTransferredToPrimitive = true;" in patched["planetary-mesh-renderer.ts"]
    assert patch_all(patched) == patched
    print("Self-test passed: StrictMode replay removed, camera/telemetry target reset on session setup+cleanup, late planetary materials disposed, and patch is idempotent.")


def find_frontend_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "src/main.tsx").is_file() and (root / "src/App.tsx").is_file():
            return root
        raise FileNotFoundError(f"Not a frontend root: {root}")
    cwd = Path.cwd().resolve()
    seen: set[Path] = set()
    for base in (cwd, *cwd.parents):
        for candidate in (base, base / "frontend", base / "eclipse-web-starter/frontend"):
            candidate = candidate.resolve()
            if candidate not in seen:
                seen.add(candidate)
                if (candidate / "src/main.tsx").is_file() and (candidate / "src/App.tsx").is_file():
                    return candidate
    raise FileNotFoundError("Could not locate frontend/. Run from the project's frontend directory or supply --root.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional frontend directory")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_frontend_root(args.root)
    paths = {
        "main.tsx": root / "src/main.tsx",
        "App.tsx": root / "src/App.tsx",
        "planetary-mesh-renderer.ts": root / "src/planetary-mesh-renderer.ts",
    }
    originals = {name: path.read_text(encoding="utf-8") for name, path in paths.items()}
    updated = patch_all(originals)
    changed = [name for name in paths if updated[name] != originals[name]]
    if not changed:
        print("Already applied: Cesium viewer session lifecycle V6 is active.")
        self_test()
        return 0
    if args.dry_run:
        print("DRY RUN OK. Would update:")
        for name in changed:
            print(f"  src/{name}")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    temps: list[tuple[Path, Path]] = []
    try:
        for name in changed:
            path = paths[name]
            backup = path.with_name(f"{path.name}.bak-cesium-session-v6-{stamp}")
            shutil.copy2(path, backup)
            backups.append((path, backup))
        for name in changed:
            path = paths[name]
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
                handle.write(updated[name])
                temporary = Path(handle.name)
            temps.append((temporary, path))
        for temporary, target in temps:
            temporary.replace(target)
    except Exception:
        for temporary, _target in temps:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        for original, backup in backups:
            try:
                shutil.copy2(backup, original)
            except OSError:
                pass
        raise

    print(f"Project frontend: {root}")
    print("Updated files:")
    for name in changed:
        print(f"  src/{name}")
    print("Backups:")
    for original, backup in backups:
        print(f"  {backup}")
    print("V6 applied. The Cesium Viewer no longer gets StrictMode replay in Vite development; transient camera targets are cleared at viewer session boundaries; late planetary image materials are disposed instead of lingering on a dead session.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
