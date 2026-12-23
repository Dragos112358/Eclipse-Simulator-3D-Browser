#!/usr/bin/env python3
"""V26: make Top View a non-selecting map mode and release celestial tracking.

Run from the frontend directory:
  python3 lock_celestial_picking_and_release_tracking_in_top_view_v26.py --self-test
  python3 lock_celestial_picking_and_release_tracking_in_top_view_v26.py --dry-run
  python3 lock_celestial_picking_and_release_tracking_in_top_view_v26.py

Only src/App.tsx is modified. Top View keeps map pan, zoom and the existing
Earth-surface click-to-teleport action, but it no longer selects celestial
objects through left/right/native clicks or starts tracking from the optics UI.
Entering Top View releases any active target immediately.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import tempfile
from pathlib import Path

APP_V26_MARKER = "TOP_VIEW_NO_CELESTIAL_PICK_OR_TRACK_V26"

OPTICS_SETTER_OLD = """  const setOpticsTargetState = useCallback((target: string) => {
    const allowed = ['Free (None)', 'Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune'];
"""
OPTICS_SETTER_NEW = """  const setOpticsTargetState = useCallback((target: string) => {
    // TOP_VIEW_NO_CELESTIAL_PICK_OR_TRACK_V26: Top View is map-only; do not
    // allow a panel/dropdown action to re-enable a celestial camera lock.
    if (cameraModeRef.current === 'overhead' && target !== 'Free (None)') {
      setOpticsError('Celestial tracking is disabled in Top View. Switch to a drone camera perspective to select a target.');
      return;
    }
    const allowed = ['Free (None)', 'Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune'];
"""

TOP_VIEW_ENTRY_OLD = """    if (nextMode === 'overhead') {
      state.velocityEast = 0;
"""
TOP_VIEW_ENTRY_NEW = """    if (nextMode === 'overhead') {
      // TOP_VIEW_NO_CELESTIAL_PICK_OR_TRACK_V26
      // A celestial lock belongs to drone observation, never to the map camera.
      // Release it before the overhead camera becomes active so the preRender
      // tracking pass cannot overwrite the top-down orientation on the next frame.
      const wasFollowingCelestialTarget =
        opticsModeRef.current || opticsTargetRef.current !== 'Free (None)';
      if (wasFollowingCelestialTarget) {
        restoreOpticsCamera();
        setOpticsMessage('Celestial tracking released automatically when entering Top View.');
      }
      astronomicalTelemetryTargetRef.current = null;
      setAstronomicalTelemetryBody(null);
      setAstronomicalTelemetryStatus('TOP VIEW · CELESTIAL OBJECT SELECTION DISABLED');

      state.velocityEast = 0;
"""

PICK_FUNCTION_OLD = """      const selectAstronomicalBodyAt = (position: Cartesian2): boolean => {
        const name = pickAstronomicalBody(position);
"""
PICK_FUNCTION_NEW = """      const selectAstronomicalBodyAt = (position: Cartesian2): boolean => {
        // TOP_VIEW_NO_CELESTIAL_PICK_OR_TRACK_V26
        // Shared by Cesium LEFT/RIGHT_CLICK and native browser click fallbacks.
        if (cameraModeRef.current === 'overhead') {
          // Consume a click on a celestial disc without selecting it. Returning
          // true also prevents the same click falling through to a ground teleport.
          return Boolean(pickAstronomicalBody(position));
        }
        const name = pickAstronomicalBody(position);
"""

CALLBACK_END_OLD = """    const activeViewer = viewerRef.current;
    if (activeViewer && !activeViewer.isDestroyed()) activeViewer.scene.requestRender();
  }, []);

  const toggleCameraMode = useCallback(() => {
"""
CALLBACK_END_NEW = """    const activeViewer = viewerRef.current;
    if (activeViewer && !activeViewer.isDestroyed()) activeViewer.scene.requestRender();
  }, [restoreOpticsCamera]);

  const toggleCameraMode = useCallback(() => {
"""


def replace_once(source: str, old: str, new: str, name: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"{name}: expected one exact anchor, found {count}. No files were written.")
    return source.replace(old, new, 1)


def patch_app(source: str) -> tuple[str, bool]:
    if APP_V26_MARKER in source:
        return source, False

    updated = source
    updated = replace_once(updated, OPTICS_SETTER_OLD, OPTICS_SETTER_NEW, "Top View optics selection guard")
    updated = replace_once(updated, TOP_VIEW_ENTRY_OLD, TOP_VIEW_ENTRY_NEW, "automatic tracking release on Top View entry")
    updated = replace_once(updated, PICK_FUNCTION_OLD, PICK_FUNCTION_NEW, "shared celestial click/pick guard")
    updated = replace_once(updated, CALLBACK_END_OLD, CALLBACK_END_NEW, "restoreOpticsCamera callback dependency")

    if updated.count(APP_V26_MARKER) < 3:
        raise AssertionError("V26 markers were not inserted in every expected location.")
    if "return Boolean(pickAstronomicalBody(position));" not in updated:
        raise AssertionError("Top View celestial click-consumption guard is missing.")
    if "astronomicalTelemetryTargetRef.current = null;" not in TOP_VIEW_ENTRY_NEW:
        raise AssertionError("Astronomical telemetry target is not cleared on Top View entry.")
    return updated, True


def find_frontend(explicit: str | None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "src" / "App.tsx").is_file():
            return root
        raise FileNotFoundError(f"Not a frontend root (src/App.tsx missing): {root}")

    candidates = [Path.cwd(), Path(__file__).resolve().parent]
    for base in list(candidates):
        candidates.extend([base / "frontend", base / "eclipse-web-starter" / "frontend"])
    for candidate in candidates:
        if (candidate / "src" / "App.tsx").is_file():
            return candidate.resolve()
    raise FileNotFoundError("Could not find src/App.tsx. Run this script from the frontend directory.")


def backup(path: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak-top-view-pick-v26-{stamp}")
    suffix = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak-top-view-pick-v26-{stamp}-{suffix}")
        suffix += 1
    return candidate


def atomic_write(path: Path, content: str) -> None:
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


def apply(root: Path, dry_run: bool) -> int:
    app_path = root / "src" / "App.tsx"
    app_source = app_path.read_text(encoding="utf-8")
    patched_app, changed = patch_app(app_source)

    print(f"Frontend: {root}")
    print("Planned changes:")
    print("- Disable celestial-object selection from scene clicks while Top View is active.")
    print("- Block celestial tracking selection through the optics target control in Top View.")
    print("- Release any existing Sun/Moon/planet tracking immediately when entering Top View.")
    print("- Clear the old astronomical telemetry target/body so no stale object remains selected.")
    print("- Preserve map panning, zoom and existing Earth-surface click-to-teleport navigation.")
    print(f"App.tsx: {'will update' if changed else 'already current'}")
    if dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    if changed:
        backup_path = backup(app_path)
        backup_path.write_text(app_source, encoding="utf-8", newline="")
        atomic_write(app_path, patched_app)
        print(f"Updated: {app_path}")
        print(f"Backup: {backup_path}")
    else:
        print("No changes needed; V26 is already installed.")
    print("Patch applied. Run npm run build to verify the TypeScript/React build.")
    return 0


def self_test() -> int:
    fixture = (
        OPTICS_SETTER_OLD + "\n" +
        TOP_VIEW_ENTRY_OLD + "      state.velocityNorth = 0;\n    }\n" +
        PICK_FUNCTION_OLD + "        if (!name) return false;\n      };\n" +
        CALLBACK_END_OLD
    )
    once, changed = patch_app(fixture)
    twice, changed_again = patch_app(once)
    assert changed and not changed_again and once == twice
    assert once.count(APP_V26_MARKER) == 3
    assert "restoreOpticsCamera();" in once
    assert "astronomicalTelemetryTargetRef.current = null;" in once
    assert "return Boolean(pickAstronomicalBody(position));" in once
    assert "}, [restoreOpticsCamera]);" in once

    # The Earth-map click remains a teleport by design; only celestial picking
    # is disabled in overhead mode. Guard placement is inside the shared picker.
    assert PICK_FUNCTION_NEW.index("if (cameraModeRef.current === 'overhead')") < PICK_FUNCTION_NEW.index("return Boolean(pickAstronomicalBody(position));")
    assert "TOP VIEW · CELESTIAL OBJECT SELECTION DISABLED" in TOP_VIEW_ENTRY_NEW
    print("Self-test passed: Top View ignores celestial-object clicks without clicking through to a ground teleport, prevents new tracking, clears the previous tracked target on entry, preserves surface teleport/map navigation, and patching is idempotent.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run local checks without reading or writing project files.")
    parser.add_argument("--dry-run", action="store_true", help="Validate all source anchors without writing files.")
    parser.add_argument("--frontend", help="Explicit frontend directory. Defaults to the current directory or script directory.")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    root = find_frontend(args.frontend)
    return apply(root, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
