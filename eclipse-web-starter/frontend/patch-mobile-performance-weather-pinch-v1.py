#!/usr/bin/env python3
"""Apply a targeted mobile performance, pinch-zoom, weather-ceiling and solar diagnostic patch.

Run from the HPC login node against the existing clone. Creates timestamped backups
for every touched file, aborts if the expected upstream snippets are not unique,
and never commits or pushes.
"""
from pathlib import Path
from datetime import datetime
import shutil
import sys

BASE = Path.home() / "eclipse_simulator"
REPO = BASE / "Eclipse-Simulator-3D-Browser"
if len(sys.argv) > 1:
    REPO = Path(sys.argv[1]).expanduser().resolve()

APP = REPO / "eclipse-web-starter/frontend/src/App.tsx"
WEATHER = REPO / "eclipse-web-starter/frontend/src/weather-system.ts"
STARS = REPO / "eclipse-web-starter/frontend/src/star-field.ts"
for path in (APP, WEATHER, STARS):
    if not path.is_file():
        raise SystemExit(f"FILE_NOT_FOUND: {path}")

MARKER = "MOBILE_PERFORMANCE_PINCH_WEATHER_V1"
contents = {p: p.read_text(encoding="utf-8") for p in (APP, WEATHER, STARS)}
if any(MARKER in value for value in contents.values()):
    raise SystemExit("PATCH_ALREADY_PRESENT: marker exists; no files changed.")

# Prepare all replacements in memory first. Every anchor must match exactly once.
def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"ANCHOR_MISMATCH [{label}]: expected 1, found {count}. No files changed.")
    return text.replace(old, new, 1)

app = contents[APP]
weather = contents[WEATHER]
stars = contents[STARS]

# 1) Mobile-aware runtime performance profile. This is intentionally NOT saved to localStorage;
#    user's desktop settings and browser preferences remain unchanged.
app = replace_once(
    app,
    """    const startupSettings = simulatorSettingsRef.current;
    const runtimeIonToken = (startupSettings.cesiumIonToken || CESIUM_ION_TOKEN).trim();""",
    """    // MOBILE_PERFORMANCE_PINCH_WEATHER_V1
    // Mobile-only runtime overrides: preserve saved settings and all desktop values.
    const isMobilePerformanceDevice =
      /Android|iPhone|iPad|iPod/i.test(navigator.userAgent) ||
      (navigator.maxTouchPoints > 1 && window.matchMedia('(max-width: 1024px)').matches);
    const savedStartupSettings = simulatorSettingsRef.current;
    const startupSettings = isMobilePerformanceDevice
      ? {
          ...savedStartupSettings,
          terrainQuality: 'performance' as const,
          cacheTiles: 256 as const,
          fpsLimit: 30 as const,
          resolutionScale: Math.min(savedStartupSettings.resolutionScale, 55),
          groundAtmosphere: false,
          waterEffect: false,
          // Keep enableLighting: DE441 day/night and eclipse illumination must remain active.
        }
      : savedStartupSettings;
    const runtimeIonToken = (startupSettings.cesiumIonToken || CESIUM_ION_TOKEN).trim();""",
    "mobile runtime settings",
)

# 2) Reduce Google photorealistic 3D Tiles memory and detail on mobile only.
app = replace_once(
    app,
    """              {
                maximumScreenSpaceError: 12,
                cacheBytes: 768 * 1024 * 1024,
                maximumCacheOverflowBytes: 256 * 1024 * 1024,
              },""",
    """              {
                maximumScreenSpaceError: isMobilePerformanceDevice ? 24 : 12,
                cacheBytes: isMobilePerformanceDevice ? 128 * 1024 * 1024 : 768 * 1024 * 1024,
                maximumCacheOverflowBytes: isMobilePerformanceDevice ? 64 * 1024 * 1024 : 256 * 1024 * 1024,
              },""",
    "mobile Google 3D Tiles options",
)

# 3) Pinch-to-zoom. Track two touch pointers on the globe host, bypass all UI panels,
#    and prevent the existing single-pointer flight-look handler from consuming a pinch.
app = replace_once(
    app,
    """    let onWheel: ((event: WheelEvent) => void) | null = null;
    let onClockTick: (() => void) | null = null;""",
    """    let onWheel: ((event: WheelEvent) => void) | null = null;
    // MOBILE_PERFORMANCE_PINCH_WEATHER_V1: pointer-pair state for native two-finger pinch.
    const touchPointers = new Map<number, { x: number; y: number }>();
    let previousPinchDistance = 0;
    let onClockTick: (() => void) | null = null;""",
    "pinch pointer state",
)

app = replace_once(
    app,
    """      onPointerDown = (event) => {
        if (event.button !== 0) return;
        if ((event.target as HTMLElement | null)?.closest(""",
    """      onPointerDown = (event) => {
        const pointerTarget = event.target as HTMLElement | null;
        const isGlobeSurface = Boolean(pointerTarget?.closest('.cesium-viewer, .cesium-widget, canvas'));
        const isInteractiveUi = Boolean(pointerTarget?.closest(
          '.top-controls-row, .toolbar, .main-menu-panel, .eclipse-panel, .zoom-controls, .virtual-joysticks, .optics-panel, .astronomical-telemetry-panel, .time-control-panel, .video-export-panel, .local-circumstances-panel, .location-placement-panel, input, textarea, select, button'
        ));
        if (event.pointerType === 'touch' && isGlobeSurface && !isInteractiveUi) {
          touchPointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
          if (touchPointers.size === 2) {
            const pair = [...touchPointers.values()];
            previousPinchDistance = Math.hypot(pair[1].x - pair[0].x, pair[1].y - pair[0].y);
            dronePointerRef.current.active = false;
            dronePointerRef.current.dx = 0;
            dronePointerRef.current.dy = 0;
            overheadPanRef.current.active = false;
            overheadPanRef.current.moved = false;
            event.preventDefault();
            return;
          }
        }
        if (event.button !== 0) return;
        if ((event.target as HTMLElement | null)?.closest(""",
    "pinch pointerdown",
)

app = replace_once(
    app,
    """      onPointerMove = (event) => {
        if (overheadPanRef.current.active) {""",
    """      onPointerMove = (event) => {
        if (touchPointers.has(event.pointerId) && touchPointers.size >= 2) {
          touchPointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
          const pair = [...touchPointers.values()];
          const nextDistance = Math.hypot(pair[1].x - pair[0].x, pair[1].y - pair[0].y);
          if (previousPinchDistance > 0 && nextDistance > 0) {
            const ratio = previousPinchDistance / nextDistance;
            if (Math.abs(Math.log(ratio)) > 0.002) {
              if (cameraModeRef.current === 'overhead') {
                scaleOverheadCameraHeight(ratio);
              } else {
                const currentViewer = activeViewer();
                const frustum = currentViewer?.camera.frustum;
                const currentFov = frustum && 'fov' in frustum && typeof frustum.fov === 'number'
                  ? CesiumMath.toDegrees(frustum.fov)
                  : opticsFovRef.current;
                setOpticsFovValue(clamp(currentFov * ratio, 0.00001, 135));
              }
            }
          }
          previousPinchDistance = nextDistance;
          event.preventDefault();
          return;
        }
        if (overheadPanRef.current.active) {""",
    "pinch pointermove",
)

app = replace_once(
    app,
    """      onPointerUp = () => {
        dronePointerRef.current.active = false;""",
    """      onPointerUp = (event) => {
        if (event && touchPointers.has(event.pointerId)) {
          touchPointers.delete(event.pointerId);
          if (touchPointers.size < 2) previousPinchDistance = 0;
          if (touchPointers.size === 0) {
            dronePointerRef.current.active = false;
            overheadPanRef.current.active = false;
          }
        }
        dronePointerRef.current.active = false;""",
    "pinch pointerup",
)

app = replace_once(
    app,
    """      host.addEventListener('pointerdown', onPointerDown);
      window.addEventListener('pointermove', onPointerMove);
      window.addEventListener('pointerup', onPointerUp);

      onWheel = (event) => {""",
    """      host.addEventListener('pointerdown', onPointerDown);
      window.addEventListener('pointermove', onPointerMove, { passive: false });
      window.addEventListener('pointerup', onPointerUp);
      window.addEventListener('pointercancel', onPointerUp);
      const touchCanvases = host.querySelectorAll('canvas');
      const previousCanvasTouchActions = Array.from(touchCanvases, (canvas) => canvas.style.touchAction);
      touchCanvases.forEach((canvas) => { canvas.style.touchAction = 'none'; });

      onWheel = (event) => {""",
    "pinch listeners setup",
)

app = replace_once(
    app,
    """      if (onPointerUp) window.removeEventListener('pointerup', onPointerUp);
      if (onWheel) host.removeEventListener('wheel', onWheel);""",
    """      if (onPointerUp) window.removeEventListener('pointerup', onPointerUp);
      if (onPointerUp) window.removeEventListener('pointercancel', onPointerUp);
      touchPointers.clear();
      host.querySelectorAll('canvas').forEach((canvas, index) => {
        canvas.style.touchAction = previousCanvasTouchActions[index] ?? '';
      });
      if (onWheel) host.removeEventListener('wheel', onWheel);""",
    "pinch listeners cleanup",
)

# 4) Increase the weather AGL ceiling to 10 km.
weather = replace_once(
    weather,
    "export const WEATHER_GROUND_VIEW_MAX_AGL_M = 120; // WEATHER_GROUND_VIEW_ONLY_V2",
    "export const WEATHER_GROUND_VIEW_MAX_AGL_M = 10_000; // MOBILE_PERFORMANCE_PINCH_WEATHER_V1",
    "weather AGL ceiling",
)

# 5) Add sparse diagnostics to explain mobile day/night rendering without changing astronomy.
stars = replace_once(
    stars,
    """  private starGlowMultiplier = 1000;
  private starNamesVisible = false;""",
    """  private starGlowMultiplier = 1000;
  private lastSolarDiagnosticAt = 0;
  private starNamesVisible = false;""",
    "solar diagnostic state",
)
stars = replace_once(
    stars,
    """    const nightFactor = inSpaceCamera ? 1 : clamp((-sunAltitude - 3.0) / 12.0, 0, 1);
    const starLayerVisible = nightFactor > 0.015;""",
    """    const nightFactor = inSpaceCamera ? 1 : clamp((-sunAltitude - 3.0) / 12.0, 0, 1);
    const starLayerVisible = nightFactor > 0.015;
    // MOBILE_PERFORMANCE_PINCH_WEATHER_V1: sparse diagnostics for reports of an
    // incorrect day/night appearance on phones. Uses simulation UTC, not device timezone.
    const diagnosticNow = performance.now();
    if (/Android|iPhone|iPad|iPod/i.test(navigator.userAgent) && diagnosticNow - this.lastSolarDiagnosticAt > 10_000) {
      this.lastSolarDiagnosticAt = diagnosticNow;
      console.info('[Solar visibility diagnostic]', {
        simulationUtc: date.toISOString(),
        latitudeDeg: Number(latitudeDegrees.toFixed(5)),
        longitudeDeg: Number(longitudeDegrees.toFixed(5)),
        cameraHeightM: Math.round(cameraHeight),
        sunAltitudeDeg: Number(sunAltitude.toFixed(3)),
        nightFactor: Number(nightFactor.toFixed(3)),
        starsVisible: starLayerVisible,
      });
    }""",
    "solar visibility diagnostic",
)

# Final safety checks on planned output before writing.
if "maximumScreenSpaceError: isMobilePerformanceDevice ? 24 : 12" not in app:
    raise SystemExit("POSTCHECK_FAILED: mobile tileset profile absent.")
if "touchPointers.size >= 2" not in app:
    raise SystemExit("POSTCHECK_FAILED: pinch handler absent.")
if "WEATHER_GROUND_VIEW_MAX_AGL_M = 10_000" not in weather:
    raise SystemExit("POSTCHECK_FAILED: weather ceiling not updated.")
if "Solar visibility diagnostic" not in stars:
    raise SystemExit("POSTCHECK_FAILED: solar diagnostic absent.")

# Back up and write all three files only after successful full validation.
backup_dir = BASE / "backups"
backup_dir.mkdir(parents=True, exist_ok=True)
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
for path in (APP, WEATHER, STARS):
    backup = backup_dir / f"{path.stem}.before-mobile-fix-{stamp}{path.suffix}"
    shutil.copy2(path, backup)
    print(f"BACKUP={backup}")

APP.write_text(app, encoding="utf-8")
WEATHER.write_text(weather, encoding="utf-8")
STARS.write_text(stars, encoding="utf-8")

print("MOBILE_PERFORMANCE_PINCH_WEATHER_V1=APPLIED")
print("FILES=App.tsx, weather-system.ts, star-field.ts")
print("MOBILE_PROFILE=30FPS, <=55% render scale, 256 terrain tiles, 128+64MB Google 3D cache, SSE 24")
print("PINCH_ZOOM=2_FINGERS_ON_GLOBE_ONLY")
print("WEATHER_MAX_AGL=10000m")
print("SOLAR_DIAGNOSTICS=mobile_console_every_10s; no astronomy formula changed")
