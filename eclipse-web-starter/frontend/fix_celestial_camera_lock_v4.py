#!/usr/bin/env python3
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path


def fail(message: str) -> "NoReturn":
    print(f"[ERROR] {message}", file=sys.stderr)
    raise SystemExit(1)


def find_app_file() -> Path:
    search_bases = [Path.cwd(), Path(__file__).resolve().parent, *Path.cwd().parents]
    seen: set[Path] = set()
    for base in search_bases:
        for candidate in (
            base / "src" / "App.tsx",
            base / "frontend" / "src" / "App.tsx",
            base / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
        ):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if candidate.is_file():
                return candidate
    fail(
        "Nu gasesc frontend/src/App.tsx. Copiaza installer-ul in frontend/ "
        "si ruleaza-l din acel director."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(
            f"Nu pot identifica fragmentul '{label}' (aparitii gasite: {count}). "
            "Nu am modificat niciun fisier. Repository-ul tau are alta versiune "
            "decat cea pentru care a fost pregatit patch-ul."
        )
    return source.replace(old, new, 1)


def main() -> None:
    app_path = find_app_file()
    source = app_path.read_text(encoding="utf-8")

    # Confirm that this is the current DE440-integrated version, not the older
    # optics-only build that used placeholder target selection.
    for marker, label in (
        ("const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});", "DE440 body cache"),
        ("const trackedBody = opticsModeRef.current", "live camera target branch"),
        ("const celestialSampleTimeRef = useRef<JulianDate | null>(null);", "DE440 sample clock"),
        ("const setOpticsFovValue = useCallback((value: number) => {", "optical FOV setter"),
    ):
        if marker not in source:
            fail(f"Fisierul nu contine componenta asteptata: {label}.")

    already_installed = (
        "Tracking is still active; closing this panel does not release the target." in source
        and "Optical zoom changes only the frustum" in source
        and "A click on the 3D scene is the explicit" in source
    )
    if already_installed:
        print("[OK] Camera lock / optical zoom V4 este deja instalat.")
        return

    updated = source

    # Closing the Optics UI must not turn off target tracking or restore the
    # pre-telescope camera pose. The selected celestial object remains locked.
    old_close = '''  const closeOptics = useCallback(() => {
    setOpticsOpen(false);
    if (opticsModeRef.current) restoreOpticsCamera();
  }, [restoreOpticsCamera]);'''
    new_close = '''  const closeOptics = useCallback(() => {
    // The panel is only a control surface. Keep the selected DE440 target locked.
    setOpticsOpen(false);
    setOpticsMessage('Tracking is still active; closing this panel does not release the target.');
  }, []);'''
    updated = replace_once(updated, old_close, new_close, "close Optics without releasing tracking")

    # Selecting Time Control, Catalog, or another menu entry is not a request
    # to unlock the target. Only a click on the 3D viewport or explicit Free
    # selection releases it.
    old_menu_release = '''    if (entry.id !== 'optics' && opticsModeRef.current) {
      setOpticsOpen(false);
      restoreOpticsCamera();
    }
'''
    updated = replace_once(updated, old_menu_release, "", "menu selection must preserve tracking")

    old_menu_deps = "  }, [openTimeControl, openOptics, restoreOpticsCamera]);"
    new_menu_deps = "  }, [openTimeControl, openOptics]);"
    updated = replace_once(updated, old_menu_deps, new_menu_deps, "menu callback dependencies")

    # The global +/- camera controls become telescope zoom while the target lock
    # is active. In free drone view they retain their original behaviour.
    old_zoom = '''  const zoomBy = useCallback((direction: -1 | 1) => {
    if (cameraModeRef.current === 'ground') {
      groundCameraDistanceRef.current = clamp(groundCameraDistanceRef.current * (direction > 0 ? 1.2 : 1 / 1.2), 5, 120);
    } else {
      overheadCameraHeightRef.current = clamp(
        overheadCameraHeightRef.current * (direction > 0 ? 1.3 : 1 / 1.3),
        OVERHEAD_CAMERA_MIN_HEIGHT_M,
        OVERHEAD_CAMERA_MAX_HEIGHT_M,
      );
    }
  }, []);'''
    new_zoom = '''  const zoomBy = useCallback((direction: -1 | 1) => {
    // Optical zoom changes only the frustum; it must not move the drone camera.
    if (opticsModeRef.current && opticsTargetRef.current !== 'Free (None)') {
      setOpticsFovValue(opticsFovRef.current * (direction > 0 ? 1.25 : 0.8));
      return;
    }
    if (cameraModeRef.current === 'ground') {
      groundCameraDistanceRef.current = clamp(groundCameraDistanceRef.current * (direction > 0 ? 1.2 : 1 / 1.2), 5, 120);
    } else {
      overheadCameraHeightRef.current = clamp(
        overheadCameraHeightRef.current * (direction > 0 ? 1.3 : 1 / 1.3),
        OVERHEAD_CAMERA_MIN_HEIGHT_M,
        OVERHEAD_CAMERA_MAX_HEIGHT_M,
      );
    }
  }, [setOpticsFovValue]);'''
    updated = replace_once(updated, old_zoom, new_zoom, "global +/- optical zoom")

    # A click in the actual 3D viewport explicitly unlocks the selected body,
    # restores the normal drone camera, and then passes through to normal
    # ground-look or overhead-teleport handling. UI clicks do not unlock.
    old_pointer = '''      onPointerDown = (event) => {
        if (cameraModeRef.current === 'overhead') return;
        if (event.button !== 0 || (event.target as HTMLElement | null)?.closest('.toolbar, .eclipse-panel, .zoom-controls')) return;
        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        host.setPointerCapture?.(event.pointerId);
      };'''
    new_pointer = '''      onPointerDown = (event) => {
        if (event.button !== 0) return;
        if ((event.target as HTMLElement | null)?.closest(
          '.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .optics-panel, .time-control-panel, .local-circumstances-panel, .location-placement-panel, .flight-hud, .compass-widget, .bottom-hints, .scene-status, .scene-notice, .brand-lockup'
        )) return;

        if (opticsModeRef.current && opticsTargetRef.current !== 'Free (None)') {
          // A click on the 3D scene is the explicit "unlock" gesture.
          setOpticsOpen(false);
          restoreOpticsCamera();
          setOpticsMessage('Tracking released. Free drone camera controls are active.');
        }

        if (cameraModeRef.current === 'overhead') return;
        dronePointerRef.current.active = true;
        dronePointerRef.current.dx = 0;
        dronePointerRef.current.dy = 0;
        host.setPointerCapture?.(event.pointerId);
      };'''
    updated = replace_once(updated, old_pointer, new_pointer, "viewport click releases target lock")

    # Mouse-wheel zoom must obey the same rule as the +/- buttons.
    old_wheel = '''      onWheel = (event) => {
        event.preventDefault();
        const multiplier = Math.exp(event.deltaY * 0.0012);
        if (cameraModeRef.current === 'ground') {
          groundCameraDistanceRef.current = clamp(groundCameraDistanceRef.current * multiplier, 5, 120);
        } else {
          overheadCameraHeightRef.current = clamp(
            overheadCameraHeightRef.current * multiplier,
            OVERHEAD_CAMERA_MIN_HEIGHT_M,
            OVERHEAD_CAMERA_MAX_HEIGHT_M,
          );
        }
      };'''
    new_wheel = '''      onWheel = (event) => {
        event.preventDefault();
        const multiplier = Math.exp(event.deltaY * 0.0012);
        if (opticsModeRef.current && opticsTargetRef.current !== 'Free (None)') {
          // Wheel zoom is optical while a celestial object is locked.
          setOpticsFovValue(clamp(opticsFovRef.current * multiplier, 0.00001, 135));
          return;
        }
        if (cameraModeRef.current === 'ground') {
          groundCameraDistanceRef.current = clamp(groundCameraDistanceRef.current * multiplier, 5, 120);
        } else {
          overheadCameraHeightRef.current = clamp(
            overheadCameraHeightRef.current * multiplier,
            OVERHEAD_CAMERA_MIN_HEIGHT_M,
            OVERHEAD_CAMERA_MAX_HEIGHT_M,
          );
        }
      };'''
    updated = replace_once(updated, old_wheel, new_wheel, "mouse wheel optical zoom")

    # Confirm all intended paths exist before making any change.
    checks = (
        "Tracking is still active; closing this panel does not release the target.",
        "Optical zoom changes only the frustum",
        "if (opticsModeRef.current && opticsTargetRef.current !== 'Free (None)')",
        "setOpticsMessage('Tracking released. Free drone camera controls are active.');",
        "setOpticsFovValue(clamp(opticsFovRef.current * multiplier, 0.00001, 135));",
    )
    missing = [item for item in checks if item not in updated]
    if missing:
        fail("Verificarea finala a patch-ului a esuat: " + "; ".join(missing))

    # Backup first; write to a temp file and atomically replace App.tsx.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = Path.home() / ".eclipse-simulator-backups" / f"celestial-camera-lock-v4-{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(app_path, backup_dir / "App.tsx")

    temp_path = app_path.with_name("App.tsx.camera-lock-v4.tmp")
    temp_path.write_text(updated, encoding="utf-8")
    temp_path.replace(app_path)

    print("[OK] DE440 target lock is independent of the Optics panel.")
    print("[OK] Play / Pause and menu changes preserve the selected target.")
    print("[OK] Global +/- buttons zoom optically while tracking.")
    print("[OK] Mouse-wheel zoom is optical while tracking.")
    print("[OK] A left click on the 3D viewport releases tracking.")
    print(f"[OK] Updated: {app_path}")
    print(f"[OK] Backup:  {backup_dir}")
    print()
    print("Next:")
    print(f"  cd {app_path.parent.parent}")
    print("  npm run build")


if __name__ == "__main__":
    main()
