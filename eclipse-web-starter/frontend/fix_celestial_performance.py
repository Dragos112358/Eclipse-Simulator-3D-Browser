#!/usr/bin/env python3
from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path


def fail(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr)
    raise SystemExit(1)


def find_root() -> Path:
    bases = [Path.cwd(), Path(__file__).resolve().parent, *Path.cwd().parents]
    for base in bases:
        for root in (base, base / "eclipse-web-starter"):
            if (
                (root / "frontend/src/App.tsx").is_file()
                and (root / "backend/app/celestial.py").is_file()
            ):
                return root.resolve()
    fail(
        "Nu gasesc simultan frontend/src/App.tsx si backend/app/celestial.py. "
        "Pune installer-ul in frontend/ si ruleaza-l de acolo."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(
            f"Nu pot identifica fragmentul '{label}' (aparitii gasite: {count}). "
            "Nu am modificat niciun fisier. Actualizeaza local repository-ul."
        )
    return source.replace(old, new, 1)


def patch_frontend(path: Path) -> str:
    source = path.read_text(encoding="utf-8")

    # Guard for this specific DE440 + global optical FOV branch.
    for marker, label in (
        ("const celestialPositionsRef = useRef<Record<string, CelestialBodyPosition>>({});", "DE440 cache"),
        ("const trackedBody = opticsModeRef.current", "celestial camera tracking"),
        ("Wheel zoom always changes FOV", "global FOV wheel handler"),
        ("scheduleNext(clockRate > 0 ? clamp(30_000 / clockRate, 50, 500) : 500);", "current DE440 polling cadence"),
    ):
        if marker not in source:
            fail(f"App.tsx nu contine componenta asteptata: {label}.")

    # Limit astronomical playback so that the sky does not advance by many
    # minutes/hours in a single rendered frame, which cannot look smooth.
    old_speed = "    const magnitude = Number.isFinite(raw) && raw > 0 ? Math.min(1_000_000, Math.max(0.01, raw)) : 1;"
    new_speed = """    const requestedMagnitude = Number.isFinite(raw) && raw > 0 ? Math.max(0.01, raw) : 1;
    const magnitude = Math.min(3_000, requestedMagnitude);
    if (requestedMagnitude > 3_000) {
      setTimeError('Maximum smooth astronomical playback is 3,000×. Higher speeds skip too much sky motion per rendered frame.');
    } else {
      setTimeError('');
    }"""
    source = replace_once(source, old_speed, new_speed, "maximum simulation speed")

    old_schedule = "        scheduleNext(clockRate > 0 ? clamp(30_000 / clockRate, 50, 500) : 500);"
    new_schedule = """        // Target roughly 250 simulated seconds between DE440 samples.
        // This caps the API load at 4 requests/s while the animation loop
        // continuously evaluates the local quadratic ephemeris between samples.
        scheduleNext(clockRate > 0 ? clamp(250_000 / clockRate, 250, 1500) : 1500);"""
    source = replace_once(source, old_schedule, new_schedule, "adaptive low-load ephemeris cadence")

    # Do not let a long browser/CPU stall extrapolate the old sample for an
    # entire day. At the 3,000x playback cap, normal sample spacing is <=750s.
    old_delta = "            ? clamp(JulianDate.secondsDifference(current.clock.currentTime, celestialSampleTimeRef.current), -3600, 3600)"
    new_delta = "              ? clamp(JulianDate.secondsDifference(current.clock.currentTime, celestialSampleTimeRef.current), -1800, 1800)"
    source = replace_once(source, old_delta, new_delta, "bounded ephemeris extrapolation")

    # The body info panel is not visible while the Optics panel is closed.
    # Updating its React state needlessly rerenders the entire large App tree.
    old_body_update = """        const selectedTarget = opticsTargetRef.current;
        setOpticsBodyInfo(selectedTarget === 'Free (None)' ? null : sample.bodies[selectedTarget] ?? null);
        currentViewer.scene.requestRender();"""
    new_body_update = """        const selectedTarget = opticsTargetRef.current;
        if (opticsOpenRef.current && selectedTarget !== 'Free (None)') {
          const uiNow = performance.now();
          if (uiNow - lastOpticsInfoUpdateRef.current >= 750) {
            setOpticsBodyInfo(sample.bodies[selectedTarget] ?? null);
            lastOpticsInfoUpdateRef.current = uiNow;
          }
        }
        currentViewer.scene.requestRender();"""
    source = replace_once(source, old_body_update, new_body_update, "throttle React optics info updates")

    # Add refs and synchronize them in the Optics panel open/close callbacks.
    source = replace_once(
        source,
        "  const opticsTargetRef = useRef('Free (None)');\n",
        "  const opticsTargetRef = useRef('Free (None)');\n  const opticsOpenRef = useRef(false);\n  const lastOpticsInfoUpdateRef = useRef(0);\n",
        "Optics panel visibility refs",
    )
    old_close = """  const closeOptics = useCallback(() => {
    // The panel is only a control surface. Keep the selected DE440 target locked.
    setOpticsOpen(false);
    setOpticsMessage('Tracking is still active; closing this panel does not release the target.');
  }, []);"""
    new_close = """  const closeOptics = useCallback(() => {
    // The panel is only a control surface. Keep the selected DE440 target locked.
    opticsOpenRef.current = false;
    setOpticsOpen(false);
    setOpticsMessage('Tracking is still active; closing this panel does not release the target.');
  }, []);"""
    source = replace_once(source, old_close, new_close, "Optics close callback visibility ref")

    old_open_set = "    setOpticsOpen(true);\n    setOpticsError('');"
    new_open_set = """    opticsOpenRef.current = true;
    setOpticsOpen(true);
    const currentTarget = opticsTargetRef.current;
    setOpticsBodyInfo(currentTarget === 'Free (None)' ? null : celestialPositionsRef.current[currentTarget] ?? null);
    setOpticsError('');"""
    source = replace_once(source, old_open_set, new_open_set, "Optics open callback visibility ref")

    # The catalogue branch also closes Optics without using closeOptics().
    old_catalog = """    if (entry.id === 'catalog') {
      setLocalCircumstancesOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);"""
    new_catalog = """    if (entry.id === 'catalog') {
      setLocalCircumstancesOpen(false);
      setTimeControlOpen(false);
      opticsOpenRef.current = false;
      setOpticsOpen(false);"""
    source = replace_once(source, old_catalog, new_catalog, "catalogue closes Optics ref")

    required = (
        "Math.min(3_000, requestedMagnitude)",
        "clamp(250_000 / clockRate, 250, 1500)",
        "lastOpticsInfoUpdateRef.current >= 750",
        "opticsOpenRef.current = false;",
    )
    missing = [item for item in required if item not in source]
    if missing:
        fail("Verificarea finala frontend a esuat: " + "; ".join(missing))
    return source


def patch_backend(path: Path) -> str:
    source = path.read_text(encoding="utf-8")

    if "RATE_INTERVAL_SECONDS = 60.0" in source and "centuries_next2" in source:
        print("[INFO] Backend celestial.py pare deja optimizat cu diferente centrate.")
        return source

    source = replace_once(
        source,
        "RATE_INTERVAL_SECONDS = 1.0",
        "RATE_INTERVAL_SECONDS = 60.0",
        "DE440 finite-difference interval",
    )

    # Re-use the existing third sample slot for a symmetric t-h sample.
    old_prev = "    t_next2 = module.ts.tt_jd(float(t.tt) + 2.0 * RATE_INTERVAL_SECONDS / 86400.0)"
    new_prev = "    t_next2 = module.ts.tt_jd(float(t.tt) - RATE_INTERVAL_SECONDS / 86400.0)"
    source = replace_once(source, old_prev, new_prev, "symmetric previous sample")
    source = replace_once(
        source,
        "        future2_apparent = observer_at_next2.observe(body).apparent()",
        "        # The legacy future2 variable now carries the symmetric t-h sample.\\n        future2_apparent = observer_at_next2.observe(body).apparent()",
        "previous sample note",
    )

    # The variable names future2_* remain for minimal diff, but now hold the
    # t-h values; future_* hold t+h. Add the previous angular diameter.
    old_distance_line = "        future2_distance_km = float(future2_distance.km)"
    new_distance_line = """        future2_distance_km = float(future2_distance.km)
        previous_angular_diameter_deg = math.degrees(
            2.0 * math.asin(min(1.0, radius_km / future2_distance_km))
        )"""
    source = replace_once(source, old_distance_line, new_distance_line, "previous angular diameter")

    replacements = (
        (
            """                (future_direction_enu[index] - direction_enu[index]) / RATE_INTERVAL_SECONDS
                for index in range(3)""",
            """                (future_direction_enu[index] - future2_direction_enu[index]) / (2.0 * RATE_INTERVAL_SECONDS)
                for index in range(3)""",
            "centred direction rate",
        ),
        (
            """                (future2_direction_enu[index] - 2.0 * future_direction_enu[index] + direction_enu[index]) / (RATE_INTERVAL_SECONDS ** 2)
                for index in range(3)""",
            """                (future_direction_enu[index] - 2.0 * direction_enu[index] + future2_direction_enu[index]) / (RATE_INTERVAL_SECONDS ** 2)
                for index in range(3)""",
            "centred direction acceleration",
        ),
        (
            '"altitude_rate_deg_per_s": (float(future_altitude.degrees) - altitude_deg) / RATE_INTERVAL_SECONDS,',
            '"altitude_rate_deg_per_s": (float(future_altitude.degrees) - float(future2_altitude.degrees)) / (2.0 * RATE_INTERVAL_SECONDS),',
            "centred altitude rate",
        ),
        (
            '"altitude_acceleration_deg_per_s2": (float(future2_altitude.degrees) - 2.0 * float(future_altitude.degrees) + altitude_deg) / (RATE_INTERVAL_SECONDS ** 2),',
            '"altitude_acceleration_deg_per_s2": (float(future_altitude.degrees) - 2.0 * altitude_deg + float(future2_altitude.degrees)) / (RATE_INTERVAL_SECONDS ** 2),',
            "centred altitude acceleration",
        ),
        (
            '"azimuth_rate_deg_per_s": _wrap_degrees_delta(float(future_azimuth.degrees) - azimuth_deg) / RATE_INTERVAL_SECONDS,',
            '"azimuth_rate_deg_per_s": _wrap_degrees_delta(float(future_azimuth.degrees) - float(future2_azimuth.degrees)) / (2.0 * RATE_INTERVAL_SECONDS),',
            "centred azimuth rate",
        ),
        (
            '"distance_rate_km_per_s": (future_distance_km - distance_km) / RATE_INTERVAL_SECONDS,',
            '"distance_rate_km_per_s": (future_distance_km - future2_distance_km) / (2.0 * RATE_INTERVAL_SECONDS),',
            "centred distance rate",
        ),
        (
            '"distance_acceleration_km_per_s2": (future2_distance_km - 2.0 * future_distance_km + distance_km) / (RATE_INTERVAL_SECONDS ** 2),',
            '"distance_acceleration_km_per_s2": (future_distance_km - 2.0 * distance_km + future2_distance_km) / (RATE_INTERVAL_SECONDS ** 2),',
            "centred distance acceleration",
        ),
        (
            '"angular_diameter_rate_arcsec_per_s": (future_angular_diameter_deg - angular_diameter_deg) * 3600.0 / RATE_INTERVAL_SECONDS,',
            '"angular_diameter_rate_arcsec_per_s": (future_angular_diameter_deg - previous_angular_diameter_deg) * 3600.0 / (2.0 * RATE_INTERVAL_SECONDS),',
            "centred angular diameter rate",
        ),
    )
    for old, new, label in replacements:
        source = replace_once(source, old, new, label)

    old_centuries = "    centuries_next = (float(t_next.tt) - 2_451_545.0) / 36_525.0"
    new_centuries = """    centuries_next = (float(t_next.tt) - 2_451_545.0) / 36_525.0
    centuries_next2 = (float(t_next2.tt) - 2_451_545.0) / 36_525.0"""
    source = replace_once(source, old_centuries, new_centuries, "Saturn previous pole epoch")

    old_saturn_pole = "    pole_altitude_next_deg, pole_azimuth_next_deg = observe_saturn_pole(centuries_next, observer_at_next)"
    new_saturn_pole = """    pole_altitude_next_deg, pole_azimuth_next_deg = observe_saturn_pole(centuries_next, observer_at_next)
    pole_altitude_next2_deg, pole_azimuth_next2_deg = observe_saturn_pole(centuries_next2, observer_at_next2)"""
    source = replace_once(source, old_saturn_pole, new_saturn_pole, "Saturn previous pole sample")

    source = replace_once(
        source,
        '"saturn_pole_altitude_rate_deg_per_s": (pole_altitude_next_deg - pole_altitude_deg) / RATE_INTERVAL_SECONDS,',
        '"saturn_pole_altitude_rate_deg_per_s": (pole_altitude_next_deg - pole_altitude_next2_deg) / (2.0 * RATE_INTERVAL_SECONDS),',
        "centred Saturn pole altitude rate",
    )
    source = replace_once(
        source,
        '"saturn_pole_azimuth_rate_deg_per_s": _wrap_degrees_delta(pole_azimuth_next_deg - pole_azimuth_deg) / RATE_INTERVAL_SECONDS,',
        '"saturn_pole_azimuth_rate_deg_per_s": _wrap_degrees_delta(pole_azimuth_next_deg - pole_azimuth_next2_deg) / (2.0 * RATE_INTERVAL_SECONDS),',
        "centred Saturn pole azimuth rate",
    )

    # A previous sample is now stored in the legacy future2 variables by design.
    compile(source, str(path), "exec")
    return source


def main() -> None:
    root = find_root()
    frontend_path = root / "frontend/src/App.tsx"
    backend_path = root / "backend/app/celestial.py"

    frontend_source = patch_frontend(frontend_path)
    backend_source = patch_backend(backend_path)

    # Backup both files first, then replace atomically.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = Path.home() / ".eclipse-simulator-backups" / f"celestial-performance-{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(frontend_path, backup_dir / "App.tsx")
    shutil.copy2(backend_path, backup_dir / "celestial.py")

    frontend_tmp = frontend_path.with_name("App.tsx.performance.tmp")
    backend_tmp = backend_path.with_name("celestial.py.performance.tmp")
    frontend_tmp.write_text(frontend_source, encoding="utf-8")
    backend_tmp.write_text(backend_source, encoding="utf-8")
    frontend_tmp.replace(frontend_path)
    backend_tmp.replace(backend_path)

    print("[OK] Frontend DE440 polling reduced to a maximum of 4 requests/second.")
    print("[OK] Ephemeris interpolation now uses centred 60-second finite differences.")
    print("[OK] Large extrapolation jumps are bounded to 1,800 simulation seconds.")
    print("[OK] React optics telemetry updates are throttled while the panel is open.")
    print("[OK] Maximum playback speed is capped at 3,000× to prevent huge per-frame sky jumps.")
    print("[OK] Both files were backed up before modification.")
    print(f"[OK] Repository: {root}")
    print(f"[OK] Backup:     {backup_dir}")
    print()
    print("Frontend:")
    print(f"  cd {root / 'frontend'}")
    print("  npm run build")
    print()
    print("Backend (in another terminal, with .venv active):")
    print(f"  cd {root / 'backend'}")
    print("  python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000")


if __name__ == "__main__":
    main()
