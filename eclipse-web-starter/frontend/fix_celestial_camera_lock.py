#!/usr/bin/env python3
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path


def fail(message: str) -> "NoReturn":
    print(f"[ERROR] {message}", file=sys.stderr)
    raise SystemExit(1)


def find_root() -> Path:
    candidates = [Path.cwd(), Path(__file__).resolve().parent, *Path.cwd().parents]
    for base in candidates:
        for root in (base, base / "eclipse-web-starter"):
            if (root / "backend/app/main.py").is_file() and (root / "frontend/src/App.tsx").is_file():
                return root.resolve()
    fail(
        "Nu gasesc radacina eclipse-web-starter. Ruleaza scriptul din "
        "frontend/, backend/ sau din radacina proiectului."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(
            f"Nu pot identifica exact fragmentul '{label}' (aparitii gasite: {count}). "
            "Nu am modificat niciun fisier. Verifica daca patch-ul DE440 V2 este instalat."
        )
    return source.replace(old, new, 1)


ROOT = find_root()
APP_PATH = ROOT / "frontend/src/App.tsx"
source = APP_PATH.read_text(encoding="utf-8")

# Safety gate: this patch upgrades the DE440 V2 tracking integration.
required_markers = (
    "const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});",
    "const celestialDeltaSeconds = celestialSampleTimeRef.current",
    "const calculateCelestialPositions",
    "const opticsModeRef = useRef(false);",
    "const closeOptics = useCallback(() => {",
    "const zoomBy = useCallback((direction: -1 | 1) => {",
    "onPointerDown = (event) => {",
    "onWheel = (event) => {",
)
missing = [marker for marker in required_markers if marker not in source]
if missing:
    fail(
        "App.tsx nu pare sa contina instalarea DE440 V2 sau are modificari incompatibile. "
        "Lipsesc ancorele: " + "; ".join(missing)
    )

if "Tracking released. Free drone camera controls are active." in source:
    print("[OK] Camera lock persistence / target zoom V3 este deja instalat.")
    raise SystemExit(0)

# 1) Release tracking only on a real click in the 3D viewport. Restore the
# pre-telescope FOV but not an old camera pose; the drone camera resumes from
# its own live preUpdate controller.
release_callback = r'''  const stopOpticsTrackingAtCurrentView = useCallback(() => {
    if (!opticsModeRef.current || opticsTargetRef.current === 'Free (None)') return;

    opticsModeRef.current = false;
    opticsTargetRef.current = 'Free (None)';
    opticsSavedPoseRef.current = null;
    setOpticsTarget('Free (None)');
    setOpticsBodyInfo(null);
    setOpticsError('');
    setOpticsMessage('Tracking released. Free drone camera controls are active.');

    const viewer = viewerRef.current;
    if (viewer && !viewer.isDestroyed()) {
      const frustum = viewer.camera.frustum;
      if ('fov' in frustum && typeof frustum.fov === 'number') {
        frustum.fov = CesiumMath.toRadians(opticsSavedFovRef.current);
      }
      opticsFovRef.current = opticsSavedFovRef.current;
      setOpticsFov(opticsSavedFovRef.current);
      viewer.scene.requestRender();
    }
  }, []);

'''
source = replace_once(
    source,
    "  const closeOptics = useCallback(() => {\n",
    release_callback + "  const closeOptics = useCallback(() => {\n",
    "tracking release callback",
)

# 2) Closing the panel hides only the panel. It must not clear the target lock.
old_close = '''  const closeOptics = useCallback(() => {
    setOpticsOpen(false);
    if (opticsModeRef.current) restoreOpticsCamera();
  }, [restoreOpticsCamera]);'''
new_close = '''  const closeOptics = useCallback(() => {
    // The telescope panel is UI only. The selected celestial target stays locked
    // and the live camera continues to follow it after the panel is hidden.
    setOpticsOpen(false);
  }, []);'''
source = replace_once(source, old_close, new_close, "close Optics without releasing tracking")

# 3) Global +/- controls act on the target's optical FOV while tracking.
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
    // With a celestial lock, zoom is optical: do not move the drone/chase camera.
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
source = replace_once(source, old_zoom, new_zoom, "global zoom controls use FOV during tracking")

# 4) A left click on the 3D world releases the lock. A click on a UI control
# must not release it. In overhead mode the normal click-to-teleport action
# still runs after the lock is released.
old_pointer = '''      onPointerDown = (event) => {
        if (cameraModeRef.current === 'overhead') return;
        if (event.button !== 0 || (event.target as HTMLElement | null)?.closest('.toolbar, .eclipse-panel, .zoom-controls')) return;
        dronePointerRef.current.active = true;'''
new_pointer = '''      onPointerDown = (event) => {
        if (event.button !== 0) return;
        if ((event.target as HTMLElement | null)?.closest(
          '.toolbar, .eclipse-panel, .zoom-controls, .optics-panel, .time-control-panel, .main-menu-panel, .local-circumstances-panel'
        )) return;

        // Only a click on the actual 3D viewport releases the selected body.
        // Closing Optics or starting/stopping the simulation clock does not.
        stopOpticsTrackingAtCurrentView();
        if (cameraModeRef.current === 'overhead') return;
        dronePointerRef.current.active = true;'''
source = replace_once(source, old_pointer, new_pointer, "viewport click releases celestial tracking")

# 5) Mouse-wheel zoom has the same semantics as +/-: telescope FOV while a
# body is locked, drone/chase distance only in ordinary free flight.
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
          const current = activeViewer();
          const frustum = current?.camera.frustum;
          if (frustum && 'fov' in frustum && typeof frustum.fov === 'number') {
            const nextFov = clamp(
              CesiumMath.toDegrees(frustum.fov) * multiplier,
              0.00001,
              135,
            );
            frustum.fov = CesiumMath.toRadians(nextFov);
            opticsFovRef.current = nextFov;
            setOpticsFov(nextFov);
            current?.scene.requestRender();
          }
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
source = replace_once(source, old_wheel, new_wheel, "mouse wheel optical zoom while tracking")

# Final invariants before writing.
if source.count("stopOpticsTrackingAtCurrentView();") != 1:
    fail("Verificarea apelului de eliberare a tracking-ului a esuat. Nu am scris fisierul.")
if "setOpticsOpen(false);\n  }, []);" not in source:
    fail("Verificarea closeOptics a esuat. Nu am scris fisierul.")

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
backup_root = Path.home() / ".eclipse-simulator-backups"
backup_dir = backup_root / f"celestial-camera-lock-{stamp}"
backup_dir.mkdir(parents=True, exist_ok=True)
shutil.copy2(APP_PATH, backup_dir / "App.tsx")

temp = APP_PATH.with_name(APP_PATH.name + ".camera-lock.tmp")
temp.write_text(source, encoding="utf-8")
temp.replace(APP_PATH)

print("[OK] DE440 camera lock / zoom behavior updated.")
print(f"[OK] Repository root: {ROOT}")
print(f"[OK] Backup: {backup_dir}")
print("[OK] Closing Optics keeps the selected celestial target locked.")
print("[OK] Play / Pause and accelerated simulation time do not release tracking.")
print("[OK] Global +/- buttons and mouse wheel change telescope FOV while locked.")
print("[OK] A left click on the 3D viewport releases tracking; drone camera resumes.")
print("[OK] Clicks on controls are not interpreted as viewport clicks.")
print()
print("Next:")
print(f"  cd {ROOT / 'frontend'}")
print("  npm run build")
