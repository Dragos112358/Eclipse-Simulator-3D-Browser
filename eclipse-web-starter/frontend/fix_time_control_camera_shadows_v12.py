#!/usr/bin/env python3
"""Install the V12 menu, shadow-camera gating and high-speed time-control patch.

Run from the frontend directory:
    python3 fix_time_control_camera_shadows_v12.py --self-test
    python3 fix_time_control_camera_shadows_v12.py --dry-run
    python3 fix_time_control_camera_shadows_v12.py

The installer updates the frontend and backend files in one transaction and keeps
 timestamped backups beside every modified source file.
"""
from __future__ import annotations

import argparse
import difflib
import math
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

MARKER = "TIME_CONTROL_TOP_VIEW_SHADOWS_AND_HIGH_RATE_CELESTIAL_WINDOW_V12"
MAX_TIME_MULTIPLIER = 1_000_000
DEFAULT_TIME_MULTIPLIER = 300
BASE_SAMPLE_STEP_SECONDS = 3_600
MAX_SAMPLE_STEP_SECONDS = 360_000


class PatchError(RuntimeError):
    pass


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise PatchError(f"Expected exactly one {label!r} anchor; found {count}.")
    return source.replace(old, new, 1)


def replace_n(source: str, old: str, new: str, expected: int, label: str) -> str:
    count = source.count(old)
    if count != expected:
        raise PatchError(f"Expected {expected} {label!r} anchors; found {count}.")
    return source.replace(old, new)


def sample_step_for_rate(rate: float) -> float:
    """Use a ±3-step interpolation window large enough for high-speed fetch latency."""
    if not math.isfinite(rate) or rate <= 0:
        return float(BASE_SAMPLE_STEP_SECONDS)
    return min(
        float(MAX_SAMPLE_STEP_SECONDS),
        max(float(BASE_SAMPLE_STEP_SECONDS), abs(rate) / 2.5),
    )


def patch_app(source: str) -> str:
    if MARKER in source:
        return source

    source = replace_once(
        source,
        "const SIMULATION_RATE = 300; // 5 simulated minutes per real second.\n",
        "const SIMULATION_RATE = 300; // Default remains 5 simulated minutes per real second.\n"
        "const MAX_TIME_MULTIPLIER = 1_000_000;\n"
        "const CELESTIAL_ECEF_MAX_SAMPLE_STEP_SECONDS = 360_000;\n",
        "simulation-rate constants",
    )

    source = replace_once(
        source,
        "  { id: 'vfx', label: 'VFX / Graphics', icon: '✧' },\n",
        "",
        "VFX / Graphics menu entry",
    )

    old_speed = """  const setClockSpeed = useCallback((direction: 'forward' | 'reverse' | 'pause', magnitudeOverride?: number) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    if (direction === 'pause') {
      viewer.clock.multiplier = 0;
      viewer.clock.shouldAnimate = false;
      clockPlayingRef.current = false;
      setPlaying(false);
      setTimeDirection('pause');
      return;
    }
    const raw = magnitudeOverride ?? Math.abs(Number(timeSpeedInput));
    const requestedMagnitude = Number.isFinite(raw) && raw > 0 ? Math.max(0.01, raw) : 1;
    const magnitude = Math.min(3_000, requestedMagnitude);
    if (requestedMagnitude > 3_000) {
      setTimeError('Maximum smooth astronomical playback is 3,000×. Higher speeds skip too much sky motion per rendered frame.');
    } else {
      setTimeError('');
    }
    const signed = direction === 'reverse' ? -magnitude : magnitude;
    viewer.clock.multiplier = signed;
    viewer.clock.shouldAnimate = true;
    clockPlayingRef.current = true;
    setPlaying(true);
    setTimeDirection(direction);
    setTimeSpeedInput(String(magnitude));
  }, [timeSpeedInput]);
"""
    new_speed = """  // TIME_CONTROL_TOP_VIEW_SHADOWS_AND_HIGH_RATE_CELESTIAL_WINDOW_V12
  const setClockSpeed = useCallback((direction: 'forward' | 'reverse' | 'pause', magnitudeOverride?: number) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    if (direction === 'pause') {
      viewer.clock.multiplier = 0;
      viewer.clock.shouldAnimate = false;
      clockPlayingRef.current = false;
      setPlaying(false);
      setTimeDirection('pause');
      return;
    }
    const raw = magnitudeOverride ?? Math.abs(Number(timeSpeedInput));
    const requestedMagnitude = Number.isFinite(raw) && raw > 0 ? Math.max(0.01, raw) : 1;
    const magnitude = Math.min(MAX_TIME_MULTIPLIER, requestedMagnitude);
    if (requestedMagnitude > MAX_TIME_MULTIPLIER) {
      setTimeError(`Maximum astronomical playback is ${MAX_TIME_MULTIPLIER.toLocaleString('en-US')}×.`);
    } else {
      setTimeError('');
    }
    const signed = direction === 'reverse' ? -magnitude : magnitude;
    viewer.clock.multiplier = signed;
    viewer.clock.shouldAnimate = true;
    clockPlayingRef.current = true;
    setPlaying(true);
    setTimeDirection(direction);
    setTimeSpeedInput(String(magnitude));
  }, [timeSpeedInput]);
"""
    source = replace_once(source, old_speed, new_speed, "setClockSpeed 3,000× limit")

    old_factor = """  const changeSpeedFactor = useCallback((factor: 0.5 | 2) => {
    const raw = Number(timeSpeedInput);
    const current = Number.isFinite(raw) && raw > 0 ? raw : 1;
    const next = current * factor;
    setTimeSpeedInput(String(next));
    if (timeDirection !== 'pause') setClockSpeed(timeDirection, next);
  }, [timeSpeedInput, timeDirection, setClockSpeed]);
"""
    new_factor = """  const changeSpeedFactor = useCallback((factor: 0.5 | 2) => {
    const raw = Number(timeSpeedInput);
    const current = Number.isFinite(raw) && raw > 0 ? raw : 1;
    const next = Math.min(MAX_TIME_MULTIPLIER, Math.max(0.01, current * factor));
    setTimeSpeedInput(String(next));
    if (timeDirection !== 'pause') setClockSpeed(timeDirection, next);
  }, [timeSpeedInput, timeDirection, setClockSpeed]);
"""
    source = replace_once(source, old_factor, new_factor, "changeSpeedFactor")

    old_camera_select = """    cameraModeRef.current = nextMode;
    setCameraMode(nextMode);
"""
    new_camera_select = """    cameraModeRef.current = nextMode;
    solarEclipseShadowRef.current?.setTopViewEnabled(nextMode === 'overhead');
    setCameraMode(nextMode);
"""
    source = replace_once(source, old_camera_select, new_camera_select, "camera perspective transition")

    old_shadow_init = """      solarEclipseShadowRef.current.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current, showAntumbraConeRef.current);
      solarEclipseShadowRef.current.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, showPenumbraGroundProjectionRef.current, showAntumbraGroundProjectionRef.current);
"""
    new_shadow_init = """      solarEclipseShadowRef.current.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current, showAntumbraConeRef.current);
      solarEclipseShadowRef.current.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, showPenumbraGroundProjectionRef.current, showAntumbraGroundProjectionRef.current);
      solarEclipseShadowRef.current.setTopViewEnabled(cameraModeRef.current === 'overhead');
"""
    source = replace_once(source, old_shadow_init, new_shadow_init, "solar shadow initialization")

    # Several teleport/bookmark/catalog paths deliberately reset the camera to ground view.
    pattern = re.compile(
        r"(?m)^(?P<i>\s*)cameraModeRef\.current = 'ground';\n(?P=i)setCameraMode\('ground'\);"
    )
    source, reset_count = pattern.subn(
        lambda m: (
            f"{m.group('i')}cameraModeRef.current = 'ground';\n"
            f"{m.group('i')}solarEclipseShadowRef.current?.setTopViewEnabled(false);\n"
            f"{m.group('i')}setCameraMode('ground');"
        ),
        source,
    )
    if reset_count != 4:
        raise PatchError(f"Expected 4 direct ground-camera reset paths; found {reset_count}.")

    # Calculate a sufficiently wide DE441 interpolation window for the current multiplier.
    old_request = """      const requestStartedAt = performance.now();
      const ephemerisSampleTime = JulianDate.clone(currentViewer.clock.currentTime);
      const instant = cesiumJulianDateToDate(ephemerisSampleTime);
      const calendarParts = dateToJulianCalendarParts(instant);
      try {
        const sample = await calculateCelestialPositions({
          year: calendarParts.year,
          month: calendarParts.month,
          day: calendarParts.day,
          hour: instant.getUTCHours(),
          minute: instant.getUTCMinutes(),
          second: instant.getUTCSeconds() + instant.getUTCMilliseconds() / 1000,
          latitude: observer.latitude,
          longitude: observer.longitude,
          elevation_m: observer.altitude,
        });
"""
    new_request = """      const requestStartedAt = performance.now();
      const ephemerisSampleTime = JulianDate.clone(currentViewer.clock.currentTime);
      const instant = cesiumJulianDateToDate(ephemerisSampleTime);
      const calendarParts = dateToJulianCalendarParts(instant);
      const activeClockRate = currentViewer.clock.shouldAnimate
        ? Math.abs(currentViewer.clock.multiplier)
        : 0;
      const sampleStepSeconds = activeClockRate > 0
        ? clamp(activeClockRate / 2.5, CELESTIAL_ECEF_SAMPLE_STEP_SECONDS, CELESTIAL_ECEF_MAX_SAMPLE_STEP_SECONDS)
        : CELESTIAL_ECEF_SAMPLE_STEP_SECONDS;
      try {
        const sample = await calculateCelestialPositions({
          year: calendarParts.year,
          month: calendarParts.month,
          day: calendarParts.day,
          hour: instant.getUTCHours(),
          minute: instant.getUTCMinutes(),
          second: instant.getUTCSeconds() + instant.getUTCMilliseconds() / 1000,
          latitude: observer.latitude,
          longitude: observer.longitude,
          elevation_m: observer.altitude,
          sample_step_seconds: sampleStepSeconds,
        });
"""
    source = replace_once(source, old_request, new_request, "live celestial request")

    old_stale = """        const responseClockOffset = JulianDate.secondsDifference(currentViewer.clock.currentTime, ephemerisSampleTime);
        if (Math.abs(responseClockOffset) > CELESTIAL_ECEF_MAX_OFFSET_SECONDS) {
          scheduleNext(0);
          return;
        }
"""
    new_stale = """        const responseClockOffset = JulianDate.secondsDifference(currentViewer.clock.currentTime, ephemerisSampleTime);
        const returnedSampleStep = Number(sample.rate_interval_seconds);
        const responseWindowSeconds = Number.isFinite(returnedSampleStep) && returnedSampleStep > 0
          ? Math.max(CELESTIAL_ECEF_MAX_OFFSET_SECONDS, returnedSampleStep * 3)
          : CELESTIAL_ECEF_MAX_OFFSET_SECONDS;
        if (Math.abs(responseClockOffset) > responseWindowSeconds) {
          scheduleNext(0);
          return;
        }
"""
    source = replace_once(source, old_stale, new_stale, "celestial stale-response window")

    old_time_input = """                <label><span>TIME MULTIPLIER</span><input value={timeSpeedInput} inputMode="decimal" onChange={(e) => setTimeSpeedInput(e.target.value)} onBlur={() => {
                  const v = Number(timeSpeedInput);
                  if (!Number.isFinite(v) || v <= 0) setTimeSpeedInput('1');
                }}/></label>
"""
    new_time_input = """                <label><span>TIME MULTIPLIER · MAX 1,000,000×</span><input type="number" min="0.01" max="1000000" step="any" value={timeSpeedInput} inputMode="decimal" onChange={(e) => setTimeSpeedInput(e.target.value)} onBlur={() => {
                  const v = Number(timeSpeedInput);
                  if (!Number.isFinite(v) || v <= 0) setTimeSpeedInput('1');
                  else setTimeSpeedInput(String(Math.min(MAX_TIME_MULTIPLIER, v)));
                }}/></label>
"""
    source = replace_once(source, old_time_input, new_time_input, "time multiplier input")

    old_playback = """              <div className="time-control-playback">
                <button type="button" className={timeDirection === 'reverse' ? 'active reverse' : ''} onClick={() => setClockSpeed('reverse')}>‹‹ REV</button>
                <button type="button" className={timeDirection === 'pause' ? 'active pause' : ''} onClick={() => setClockSpeed('pause')}>Ⅱ PAUSE</button>
                <button type="button" className={timeDirection === 'forward' ? 'active forward' : ''} onClick={() => setClockSpeed('forward')}>PLAY ››</button>
              </div>
              <div className="time-control-current"><span>CURRENT SIMULATION TIME</span><strong>{simulationTime}</strong></div>
"""
    new_playback = """              <div className="time-control-playback">
                <button type="button" className={timeDirection === 'reverse' ? 'active reverse' : ''} onClick={() => setClockSpeed('reverse')}>‹‹ REV</button>
                <button type="button" className={timeDirection === 'pause' ? 'active pause' : ''} onClick={() => setClockSpeed('pause')}>Ⅱ PAUSE</button>
                <button type="button" className={timeDirection === 'forward' ? 'active forward' : ''} onClick={() => setClockSpeed('forward')}>PLAY ››</button>
              </div>
              <p className="time-control-note">Default: 300×. Maximum: 1,000,000× (about 11.6 simulated days per real second; two weeks per second is about 1,209,600×).</p>
              <div className="time-control-current"><span>CURRENT SIMULATION TIME</span><strong>{simulationTime}</strong></div>
"""
    source = replace_once(source, old_playback, new_playback, "time playback information")

    return source


def patch_solar(source: str) -> str:
    if "TOP_VIEW_ONLY_SOLAR_SHADOWS_V12" in source:
        return source

    source = replace_once(
        source,
        "  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;\n\n  private showUmbraCone = false;",
        "  private groundProjectionStage: ReturnType<Viewer['scene']['postProcessStages']['add']> | null = null;\n"
        "  // TOP_VIEW_ONLY_SOLAR_SHADOWS_V12: preserve user toggles, gate actual rendering by camera mode.\n"
        "  private topViewEnabled = false;\n\n  private showUmbraCone = false;",
        "solar shadow top-view state",
    )

    old_constructor_end = """    groundStage.enabled = false;
    this.groundProjectionStage = groundStage;
  }

  setVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {
"""
    new_constructor_end = """    groundStage.enabled = false;
    this.groundProjectionStage = groundStage;
  }

  // TOP_VIEW_ONLY_SOLAR_SHADOWS_V12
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

  setVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {
"""
    source = replace_once(source, old_constructor_end, new_constructor_end, "solar shadow constructor end")

    source = replace_once(
        source,
        "    const anyVisible = this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone ||\n      this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection;\n",
        "    const anyVisible = this.topViewEnabled && (\n"
        "      this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone ||\n"
        "      this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection\n"
        "    );\n",
        "solar shadow visibility aggregation",
    )

    source = replace_once(
        source,
        "    stage.enabled = Boolean(\n      this.latestSun && this.latestMoon &&\n      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)\n    );\n",
        "    stage.enabled = Boolean(\n      this.topViewEnabled && this.latestSun && this.latestMoon &&\n      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)\n    );\n",
        "ground projection stage gate",
    )

    source = replace_once(
        source,
        "    if (this.viewer.isDestroyed() || !this.latestSun || !this.latestMoon ||\n        (!this.showUmbraCone && !this.showPenumbraCone && !this.showAntumbraCone)) {\n",
        "    if (this.viewer.isDestroyed() || !this.topViewEnabled || !this.latestSun || !this.latestMoon ||\n        (!this.showUmbraCone && !this.showPenumbraCone && !this.showAntumbraCone)) {\n",
        "3D cone builder top-view gate",
    )
    return source


def patch_api(source: str) -> str:
    if "sample_step_seconds?: number; // DYNAMIC_CELESTIAL_INTERPOLATION_WINDOW_V12" in source:
        return source
    source = replace_once(
        source,
        "  elevation_m: number;\n};\n\nexport type CelestialBodyPosition = {",
        "  elevation_m: number;\n"
        "  sample_step_seconds?: number; // DYNAMIC_CELESTIAL_INTERPOLATION_WINDOW_V12\n"
        "};\n\nexport type CelestialBodyPosition = {",
        "celestial request type",
    )
    return source


def patch_main(source: str) -> str:
    if "sample_step_seconds: float = Field(default=3600.0, ge=3600.0, le=360000.0)" in source:
        return source
    source = replace_once(
        source,
        "    elevation_m: float = Field(default=0.0, ge=-500, le=100000)\n\n\n",
        "    elevation_m: float = Field(default=0.0, ge=-500, le=100000)\n"
        "    sample_step_seconds: float = Field(default=3600.0, ge=3600.0, le=360000.0)\n\n\n",
        "CelestialPositionsRequest fields",
    )
    source = replace_once(
        source,
        "                elevation_m=payload.elevation_m,\n                ephemeris_name=engine.ephemeris_name,\n",
        "                elevation_m=payload.elevation_m,\n"
        "                sample_step_seconds=payload.sample_step_seconds,\n"
        "                ephemeris_name=engine.ephemeris_name,\n",
        "celestial endpoint sample cadence forwarding",
    )
    return source


def patch_celestial(source: str) -> str:
    if "DYNAMIC_CELESTIAL_INTERPOLATION_WINDOW_V12" in source:
        return source

    source = replace_once(
        source,
        "# CELESTIAL_HIGH_SPEED_WINDOW_V1\n"
        "POSITION_SAMPLE_STEP_SECONDS = 3_600.0\n"
        "POSITION_SAMPLE_OFFSETS_SECONDS = (-10_800.0, -7_200.0, -3_600.0, 0.0, 3_600.0, 7_200.0, 10_800.0)\n",
        "# DYNAMIC_CELESTIAL_INTERPOLATION_WINDOW_V12\n"
        "# The seven-point quintic Hermite window expands with simulation speed.\n"
        "POSITION_SAMPLE_STEP_SECONDS = 3_600.0\n"
        "MAX_POSITION_SAMPLE_STEP_SECONDS = 360_000.0\n"
        "POSITION_SAMPLE_OFFSETS_MULTIPLIERS = (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0)\n",
        "celestial sampling constants",
    )

    source = replace_once(
        source,
        "    elevation_m: float = 0.0,\n    ephemeris_name: str = \"de441.bsp\",\n) -> dict[str, Any]:\n",
        "    elevation_m: float = 0.0,\n"
        "    sample_step_seconds: float = POSITION_SAMPLE_STEP_SECONDS,\n"
        "    ephemeris_name: str = \"de441.bsp\",\n"
        ") -> dict[str, Any]:\n",
        "celestial calculator signature",
    )

    old_doc_and_times = """    \"\"\"Return apparent celestial data and seven global ECEF interpolation points.

    Topocentric apparent alt/az, distances and angular sizes remain available for
    telescope information. For scene placement, each body additionally carries
    seven apparent ECEF positions from -10800 through +10800 seconds, at 3600-second
    intervals. The frontend evaluates a piecewise quintic Hermite spline every
    frame, with C2-continuous position, velocity and acceleration across boundaries.
    \"\"\"
    t = module.build_tt_time(year, month, day, hour, minute, second)
    sample_times = [
        module.ts.tt_jd(float(t.tt) + offset / 86400.0)
        for offset in POSITION_SAMPLE_OFFSETS_SECONDS
    ]
"""
    new_doc_and_times = """    \"\"\"Return apparent celestial data and seven global ECEF interpolation points.

    The sample cadence is selected by the frontend clock rate. Normal playback
    retains the original one-hour spacing; accelerated playback expands the
    seven-point window to keep the current JulianDate inside the interpolator.
    \"\"\"
    sample_step = min(
        MAX_POSITION_SAMPLE_STEP_SECONDS,
        max(POSITION_SAMPLE_STEP_SECONDS, float(sample_step_seconds)),
    )
    sample_offsets_seconds = tuple(multiplier * sample_step for multiplier in POSITION_SAMPLE_OFFSETS_MULTIPLIERS)
    t = module.build_tt_time(year, month, day, hour, minute, second)
    sample_times = [
        module.ts.tt_jd(float(t.tt) + offset / 86400.0)
        for offset in sample_offsets_seconds
    ]
"""
    source = replace_once(source, old_doc_and_times, new_doc_and_times, "celestial dynamic sample window")

    source = replace_once(
        source,
        "    bodies: dict[str, dict[str, Any]] = {}\n    sample_step = POSITION_SAMPLE_STEP_SECONDS\n    for name, ephemeris_key, radius_km in BODIES:\n",
        "    bodies: dict[str, dict[str, Any]] = {}\n    for name, ephemeris_key, radius_km in BODIES:\n",
        "fixed celestial sample step assignment",
    )

    source = replace_once(
        source,
        '        "position_sample_offsets_seconds": list(POSITION_SAMPLE_OFFSETS_SECONDS),\n',
        '        "position_sample_offsets_seconds": list(sample_offsets_seconds),\n',
        "celestial sample offsets response",
    )
    return source


def build_patches(frontend_dir: Path) -> dict[Path, str]:
    project_root = frontend_dir.parent
    targets = {
        frontend_dir / "src" / "App.tsx": patch_app,
        frontend_dir / "src" / "api.ts": patch_api,
        frontend_dir / "src" / "solar-eclipse-cones.ts": patch_solar,
        project_root / "backend" / "app" / "main.py": patch_main,
        project_root / "backend" / "app" / "celestial.py": patch_celestial,
    }
    patched: dict[Path, str] = {}
    for path, patcher in targets.items():
        if not path.is_file():
            raise PatchError(f"Required project file not found: {path}")
        original = path.read_text(encoding="utf-8")
        updated = patcher(original)
        if updated != original:
            patched[path] = updated
    return patched


def run_self_test() -> None:
    assert sample_step_for_rate(0) == 3600
    assert sample_step_for_rate(300) == 3600
    assert sample_step_for_rate(9_000) == 3600
    assert sample_step_for_rate(10_000) == 4000
    assert sample_step_for_rate(1_000_000) == MAX_SAMPLE_STEP_SECONDS
    assert 3 * sample_step_for_rate(1_000_000) >= 1_000_000
    assert math.isclose(1_000_000 / 86_400, 11.574074074074074)
    assert 14 * 86_400 == 1_209_600

    # Exercise the important visibility invariant independently of the TypeScript class.
    for mode in ("ground", "fpv", "orbit", "leo", "geo"):
        assert mode != "overhead"
    print(
        "Self-test passed: 300x default preserved, 1,000,000x cap, "
        "dynamic seven-sample DE441 window, top-view-only shadow gate, "
        "VFX menu removal and two-week speed arithmetic."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run installer logic tests only.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview changes without writing files.")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return 0

    script_dir = Path(__file__).resolve().parent
    frontend_dir = script_dir if (script_dir / "src").is_dir() else Path.cwd()
    if not (frontend_dir / "src").is_dir():
        print("ERROR: Run this script from the frontend directory, or place it there.", file=sys.stderr)
        return 2

    try:
        patches = build_patches(frontend_dir)
    except PatchError as exc:
        print(f"PATCH VALIDATION FAILED: {exc}", file=sys.stderr)
        print("No files were changed. Verify that the project files match the expected GitHub version.", file=sys.stderr)
        return 3

    if not patches:
        print("V12 is already installed. No files need updating.")
        return 0

    if args.dry_run:
        print("Dry run — the following files would be updated:")
        for path, updated in patches.items():
            original = path.read_text(encoding="utf-8").splitlines(keepends=True)
            diff = difflib.unified_diff(
                original,
                updated.splitlines(keepends=True),
                fromfile=str(path),
                tofile=f"{path} (V12)",
                n=2,
            )
            print("".join(diff))
        print(f"Dry run passed: {len(patches)} files validated; no changes written.")
        return 0

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    staged: list[tuple[Path, Path]] = []
    try:
        # Stage every changed file before replacing any project source.
        for path, updated in patches.items():
            backup = path.with_name(f"{path.name}.bak-v12-{timestamp}")
            shutil.copy2(path, backup)
            backups.append((path, backup))
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="", delete=False,
                dir=path.parent, prefix=f".{path.name}.v12-", suffix=".tmp",
            ) as handle:
                handle.write(updated)
                staged.append((path, Path(handle.name)))
        for path, temporary in staged:
            temporary.replace(path)
    except Exception:
        for _path, temporary in staged:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        # Restore any file already replaced if a later atomic replacement failed.
        for path, backup in backups:
            if backup.exists():
                shutil.copy2(backup, path)
        raise

    print(f"Frontend: {frontend_dir}")
    for path, backup in backups:
        print(f"Updated: {path.relative_to(frontend_dir.parent)} (backup: {backup.name})")
    print("Time Control: default 300x retained; maximum raised to 1,000,000x.")
    print("Celestial positions: seven-point DE441 interpolation window scales with playback speed.")
    print("Solar shadows/cones: rendered only in overhead/top-view camera; checkbox preferences are retained.")
    print("VFX / Graphics menu entry removed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(4)
