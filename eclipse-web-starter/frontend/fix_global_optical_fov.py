#!/usr/bin/env python3
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path


def fail(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr)
    raise SystemExit(1)


def find_app_file() -> Path:
    candidates = [Path.cwd(), Path(__file__).resolve().parent, *Path.cwd().parents]
    for base in candidates:
        for candidate in (
            base / "src" / "App.tsx",
            base / "frontend" / "src" / "App.tsx",
            base / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
        ):
            if candidate.is_file():
                return candidate.resolve()
    fail(
        "Nu gasesc frontend/src/App.tsx. Copiaza installer-ul in frontend/ "
        "si ruleaza-l de acolo."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(
            f"Nu pot identifica fragmentul '{label}' (aparitii gasite: {count}). "
            "Nu am modificat niciun fisier. Verifica daca App.tsx este versiunea "
            "actuala din GitHub si daca nu contine modificari manuale incompatibile."
        )
    return source.replace(old, new, 1)


def main() -> None:
    app_path = find_app_file()
    source = app_path.read_text(encoding="utf-8")

    required = (
        "const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});",
        "const setOpticsFovValue = useCallback((value: number) => {",
        "const trackedBody = opticsModeRef.current",
        "onWheel = (event) => {",
        "const zoomBy = useCallback((direction: -1 | 1) => {",
    )
    missing = [marker for marker in required if marker not in source]
    if missing:
        fail("App.tsx nu este versiunea DE440 asteptata. Lipsesc: " + "; ".join(missing))

    already_installed = (
        "Global zoom is optical in every camera mode" in source
        and "Wheel zoom always changes FOV" in source
        and "const initialCameraFrustum = viewer.camera.frustum;" in source
    )
    if already_installed:
        print("[OK] Zoom FOV global este deja instalat.")
        return

    updated = source

    # Initialize the shared FOV state from Cesium's actual camera frustum.
    updated = replace_once(
        updated,
        "      viewerRef.current = viewer;\n",
        '''      viewerRef.current = viewer;
      // The optical FOV is global, including the free drone-camera mode.
      // Start from Cesium's actual frustum value so the first wheel movement
      // never jumps from a hard-coded 90 degrees.
      const initialCameraFrustum = viewer.camera.frustum;
      if ('fov' in initialCameraFrustum && typeof initialCameraFrustum.fov === 'number') {
        const initialCameraFov = CesiumMath.toDegrees(initialCameraFrustum.fov);
        opticsFovRef.current = initialCameraFov;
        opticsSavedFovRef.current = initialCameraFov;
        setOpticsFov(initialCameraFov);
      }
''',
        "synchronise initial Cesium FOV",
    )

    # Releasing tracking must not reset the current FOV or restore a stale
    # camera pose; the preUpdate loop naturally returns to the live drone pose.
    old_restore = '''  const restoreOpticsCamera = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    const pose = opticsSavedPoseRef.current;
    opticsModeRef.current = false;
    opticsTargetRef.current = 'Free (None)';
    setOpticsTarget('Free (None)');
    setOpticsBodyInfo(null);
    if (pose) {
      viewer.camera.setView({
        destination: Cartesian3.clone(pose.position),
        orientation: {
          direction: Cartesian3.clone(pose.direction),
          up: Cartesian3.clone(pose.up),
        },
      });
      opticsSavedPoseRef.current = null;
    }
    const restoreFrustum = viewer.camera.frustum;
    if ('fov' in restoreFrustum && typeof restoreFrustum.fov === 'number') {
      restoreFrustum.fov = CesiumMath.toRadians(opticsSavedFovRef.current);
    }
    opticsFovRef.current = opticsSavedFovRef.current;
    setOpticsFov(opticsSavedFovRef.current);
    viewer.scene.requestRender();
  }, []);'''
    new_restore = '''  const restoreOpticsCamera = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    // Release only the celestial lock. The scene preUpdate loop will put the
    // camera back on the drone's current live chase pose; restoring a saved
    // pose here would jump backwards if the drone moved while tracking.
    opticsModeRef.current = false;
    opticsTargetRef.current = 'Free (None)';
    opticsSavedPoseRef.current = null;
    setOpticsTarget('Free (None)');
    setOpticsBodyInfo(null);
    // Keep the current optical FOV. Zoom is global and remains active in free
    // drone mode, not only while an astronomical target is selected.
    viewer.scene.requestRender();
  }, []);'''
    updated = replace_once(
        updated, old_restore, new_restore, "release tracking without resetting FOV/pose"
    )

    old_zoom = '''  const zoomBy = useCallback((direction: -1 | 1) => {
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
    new_zoom = '''  const zoomBy = useCallback((direction: -1 | 1) => {
    // Global zoom is optical in every camera mode, with or without a target.
    // FOV changes only; camera position, chase distance and drone altitude stay put.
    setOpticsFovValue(
      clamp(opticsFovRef.current * (direction > 0 ? 1.25 : 0.8), 0.00001, 135),
    );
  }, [setOpticsFovValue]);'''
    updated = replace_once(updated, old_zoom, new_zoom, "global +/- always changes FOV")

    old_wheel = '''      onWheel = (event) => {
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
    new_wheel = '''      onWheel = (event) => {
        const target = event.target as HTMLElement | null;
        if (target?.closest(
          '.optics-panel, .time-control-panel, .main-menu-panel, .eclipse-panel, .local-circumstances-panel, .location-placement-panel, input, textarea, select'
        )) return;

        event.preventDefault();
        const multiplier = Math.exp(event.deltaY * 0.0012);
        // Wheel zoom always changes FOV, in ground/overhead mode and whether
        // a celestial target is selected or not. It never translates the camera.
        const currentViewer = activeViewer();
        const frustum = currentViewer?.camera.frustum;
        const actualFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
          ? CesiumMath.toDegrees(frustum.fov)
          : opticsFovRef.current;
        setOpticsFovValue(clamp(actualFov * multiplier, 0.00001, 135));
      };'''
    updated = replace_once(updated, old_wheel, new_wheel, "mouse wheel always changes FOV")

    checks = (
        "Global zoom is optical in every camera mode",
        "Wheel zoom always changes FOV",
        "const initialCameraFrustum = viewer.camera.frustum;",
        "setOpticsFovValue(clamp(actualFov * multiplier, 0.00001, 135));",
    )
    missing_after = [marker for marker in checks if marker not in updated]
    if missing_after:
        fail("Verificarea finala a esuat: " + "; ".join(missing_after))

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = Path.home() / ".eclipse-simulator-backups" / f"global-optical-fov-{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(app_path, backup_dir / "App.tsx")

    temp_path = app_path.with_name("App.tsx.global-fov.tmp")
    temp_path.write_text(updated, encoding="utf-8")
    temp_path.replace(app_path)

    print("[OK] Mouse wheel always changes optical FOV.")
    print("[OK] +/- buttons always change optical FOV.")
    print("[OK] Applies in free drone mode, overhead mode and celestial tracking.")
    print("[OK] Camera position, chase distance and drone altitude are not changed by zoom.")
    print("[OK] FOV is initialized from Cesium's actual frustum to avoid a first-scroll jump.")
    print("[OK] Releasing a celestial target preserves the current FOV and returns to the live drone camera.")
    print(f"[OK] Updated: {app_path}")
    print(f"[OK] Backup:  {backup_dir}")
    print()
    print("Next:")
    print(f"  cd {app_path.parent.parent}")
    print("  npm run build")


if __name__ == "__main__":
    main()
