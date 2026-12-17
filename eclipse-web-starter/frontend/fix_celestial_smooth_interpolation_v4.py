#!/usr/bin/env python3
"""Install C2 celestial interpolation and smooth ephemeris-sample handovers.

Run from eclipse-web-starter/frontend:
    python3 fix_celestial_smooth_interpolation_v4.py

This patch updates the React/Cesium render path and Python sample window. It is
compatible with the original 5-sample implementation and the previous V3 patch.
It does not change astronomical units, physical radii, ephemeris sources, or the
camera's selected target. It makes the frontend use the actual sample spacing
reported by the backend, interpolates each segment with a C2 quintic Hermite
spline, and blends successive backend sample windows over a short smoothstep.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

APP_MARKER = "// CELESTIAL_SMOOTH_INTERPOLATION_V4"
BACKEND_MARKER = "# CELESTIAL_SMOOTH_INTERPOLATION_V4"
API_MARKER = "// CELESTIAL_SMOOTH_INTERPOLATION_V4"


def find_frontend_root(explicit: str | None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if not (root / "src" / "App.tsx").is_file():
            raise FileNotFoundError(f"Nu găsesc {root / 'src' / 'App.tsx'}")
        return root

    candidates = [Path.cwd().resolve(), Path(__file__).resolve().parent]
    for candidate in candidates:
        if (candidate / "src" / "App.tsx").is_file():
            return candidate
        for rel in (Path("eclipse-web-starter/frontend"), Path("frontend")):
            nested = candidate / rel
            if nested.joinpath("src", "App.tsx").is_file():
                return nested
    raise FileNotFoundError(
        "Nu găsesc src/App.tsx. Pune scriptul în eclipse-web-starter/frontend "
        "sau folosește --root /cale/către/frontend."
    )


def atomic_write(path: Path, content: str) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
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


def require_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"Ancora '{label}' trebuie să apară o dată; apare de {count}. Nu am scris fișiere.")
    return source.replace(old, new, 1)


def replace_regex_once(source: str, pattern: str, replacement: str, label: str, flags: int = 0) -> str:
    updated, count = re.subn(pattern, replacement, source, count=1, flags=flags)
    if count != 1:
        raise ValueError(f"Nu am găsit exact o dată secțiunea '{label}'. Nu am scris fișiere.")
    return updated


NEW_INTERPOLATOR = r'''// CELESTIAL_SMOOTH_INTERPOLATION_V4
const CELESTIAL_FIRST_DERIVATIVE_WEIGHTS: number[][] = [
  [-25 / 12, 4, -3, 4 / 3, -1 / 4],
  [-1 / 4, -5 / 6, 3 / 2, -1 / 2, 1 / 12],
  [1 / 12, -2 / 3, 0, 2 / 3, -1 / 12],
  [-1 / 12, 1 / 2, -3 / 2, 5 / 6, 1 / 4],
  [1 / 4, -4 / 3, 3, -4, 25 / 12],
];
const CELESTIAL_SECOND_DERIVATIVE_WEIGHTS: number[][] = [
  [35 / 12, -26 / 3, 19 / 2, -14 / 3, 11 / 12],
  [11 / 12, -5 / 3, 1 / 2, 1 / 3, -1 / 12],
  [-1 / 12, 4 / 3, -5 / 2, 4 / 3, -1 / 12],
  [-1 / 12, 1 / 3, 1 / 2, -5 / 3, 11 / 12],
  [11 / 12, -14 / 3, 19 / 2, -26 / 3, 35 / 12],
];

// Piecewise quintic Hermite interpolation. Position, velocity and acceleration
// are shared at every node, so adjacent segments join with C2 continuity.
// The sample cadence is read from the backend response; frontend/backend
// version skew can therefore no longer reinterpret 30-minute data as 20-minute data.
function interpolateCelestialEcefKm(
  samples: CelestialEcefSamples | undefined,
  deltaSeconds: number,
  sampleStepSeconds = CELESTIAL_ECEF_SAMPLE_STEP_SECONDS,
): Cartesian3 | null {
  if (!samples || samples.length < 5 || samples.length % 2 === 0) return null;
  if (!Number.isFinite(deltaSeconds) || !Number.isFinite(sampleStepSeconds) || sampleStepSeconds <= 0) return null;
  const count = samples.length;
  const halfSpan = (count - 1) / 2;
  const x = clamp(deltaSeconds / sampleStepSeconds, -halfSpan, halfSpan);
  const segment = Math.min(count - 2, Math.max(0, Math.floor(x + halfSpan)));
  const t = clamp(x - (segment - halfSpan), 0, 1);
  const t2 = t * t;
  const t3 = t2 * t;
  const t4 = t3 * t;
  const t5 = t4 * t;

  const h00 = 1 - 10 * t3 + 15 * t4 - 6 * t5;
  const h01 = 10 * t3 - 15 * t4 + 6 * t5;
  const h10 = t - 6 * t3 + 8 * t4 - 3 * t5;
  const h11 = -4 * t3 + 7 * t4 - 3 * t5;
  const h20 = 0.5 * (t2 - 3 * t3 + 3 * t4 - t5);
  const h21 = 0.5 * (t3 - 2 * t4 + t5);

  const evaluateAxis = (axis: 0 | 1 | 2): number => {
    const p = (index: number) => samples[index][axis];
    // Five-point finite-difference stencils are shared by all bodies/frames.
    const derivativeAt = (index: number, weights: number[][]): number => {
      const stencilStart = Math.max(0, Math.min(count - 5, index - 2));
      const stencilPosition = index - stencilStart;
      return weights[stencilPosition].reduce(
        (sum, weight, offset) => sum + weight * p(stencilStart + offset),
        0,
      );
    };

    const p0 = p(segment);
    const p1 = p(segment + 1);
    const v0 = derivativeAt(segment, CELESTIAL_FIRST_DERIVATIVE_WEIGHTS);
    const v1 = derivativeAt(segment + 1, CELESTIAL_FIRST_DERIVATIVE_WEIGHTS);
    const a0 = derivativeAt(segment, CELESTIAL_SECOND_DERIVATIVE_WEIGHTS);
    const a1 = derivativeAt(segment + 1, CELESTIAL_SECOND_DERIVATIVE_WEIGHTS);
    return h00 * p0 + h01 * p1 + h10 * v0 + h11 * v1 + h20 * a0 + h21 * a1;
  };

  return new Cartesian3(evaluateAxis(0), evaluateAxis(1), evaluateAxis(2));
}'''


def patch_app(source: str) -> str:
    if APP_MARKER in source:
        return source

    # Keep the sample cadence at 20 minutes but widen the supported interval to
    # +/- 60 minutes (seven nodes). Also allow the backend's returned cadence
    # to be authoritative at runtime.
    source = replace_regex_once(
        source,
        r"const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS\s*=\s*[0-9_]+;\s*\nconst CELESTIAL_ECEF_MAX_OFFSET_SECONDS\s*=\s*[0-9_]+;",
        "const CELESTIAL_ECEF_SAMPLE_STEP_SECONDS = 1_200;\nconst CELESTIAL_ECEF_MAX_OFFSET_SECONDS = 3_600;",
        "frontend ECEF sample constants",
    )

    # Replace the current 4th-degree global Lagrange function (works whether
    # the user's tree has V2 or V3 visual-distance changes).
    source = replace_regex_once(
        source,
        r"function interpolateCelestialEcefKm\([\s\S]*?\n\}\n(?=\n/\*\* Samples only the terrain provider)",
        NEW_INTERPOLATOR,
        "celestial ECEF interpolator",
    )

    refs_anchor = "  const celestialSampleTimeRef = useRef<JulianDate | null>(null);\n"
    refs_new = '''  const celestialSampleTimeRef = useRef<JulianDate | null>(null);
  // Use the cadence that came with the active payload, not a hard-coded frontend guess.
  const celestialSampleStepSecondsRef = useRef(CELESTIAL_ECEF_SAMPLE_STEP_SECONDS);
  // Keep the previous ephemeris window briefly so a new response cannot snap the rendered sky.
  const celestialPreviousPositionsRef = useRef<Record<string, CelestialBodyPosition> | null>(null);
  const celestialPreviousSampleTimeRef = useRef<JulianDate | null>(null);
  const celestialPreviousSampleStepSecondsRef = useRef(CELESTIAL_ECEF_SAMPLE_STEP_SECONDS);
  const celestialSampleBlendStartRef = useRef(0);
'''
    source = require_once(source, refs_anchor, refs_new, "celestial interpolation refs")

    # Capture one simulation instant for every body's ECEF interpolation in this frame,
    # then blend the previous and current ephemeris windows with a C2 quintic smoothstep.
    old_delta = '''          const celestialDeltaSeconds = celestialSampleTimeRef.current
            ? clamp(
                JulianDate.secondsDifference(current.clock.currentTime, celestialSampleTimeRef.current),
                -CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
                CELESTIAL_ECEF_MAX_OFFSET_SECONDS,
              )
            : 0;
          const celestialDirectionsEnu: Record<string, Cartesian3> = {};
          const celestialTargetsEcef: Record<string, Cartesian3> = {};
          if (celestialSampleTimeRef.current) {
            const fixedToEnu = Matrix4.inverseTransformation(droneEnuFrame, new Matrix4());
            for (const [bodyName, body] of Object.entries(celestialPositionsRef.current)) {
              const ecefKm = interpolateCelestialEcefKm(body.position_ecef_samples_km, celestialDeltaSeconds);
              if (!ecefKm) continue;'''
    new_delta = '''          const celestialFrameTime = JulianDate.clone(current.clock.currentTime);
          const celestialDeltaSeconds = celestialSampleTimeRef.current
            ? JulianDate.secondsDifference(celestialFrameTime, celestialSampleTimeRef.current)
            : 0;
          const previousCelestialPositions = celestialPreviousPositionsRef.current;
          const previousCelestialSampleTime = celestialPreviousSampleTimeRef.current;
          const previousCelestialStep = celestialPreviousSampleStepSecondsRef.current;
          const sampleBlendT = clamp((timestamp - celestialSampleBlendStartRef.current) / 450, 0, 1);
          const sampleBlendWeight = sampleBlendT * sampleBlendT * sampleBlendT *
            (sampleBlendT * (sampleBlendT * 6 - 15) + 10);
          const blendPreviousSample = Boolean(
            previousCelestialPositions && previousCelestialSampleTime && sampleBlendT < 1,
          );
          if (!blendPreviousSample) {
            celestialPreviousPositionsRef.current = null;
            celestialPreviousSampleTimeRef.current = null;
          }
          const celestialDirectionsEnu: Record<string, Cartesian3> = {};
          const celestialTargetsEcef: Record<string, Cartesian3> = {};
          if (celestialSampleTimeRef.current) {
            const fixedToEnu = Matrix4.inverseTransformation(droneEnuFrame, new Matrix4());
            for (const [bodyName, body] of Object.entries(celestialPositionsRef.current)) {
              let ecefKm = interpolateCelestialEcefKm(
                body.position_ecef_samples_km,
                celestialDeltaSeconds,
                celestialSampleStepSecondsRef.current,
              );
              if (!ecefKm) continue;
              const previousBody = previousCelestialPositions?.[bodyName];
              if (blendPreviousSample && previousBody && previousCelestialSampleTime) {
                const previousDeltaSeconds = JulianDate.secondsDifference(
                  celestialFrameTime,
                  previousCelestialSampleTime,
                );
                const previousWindowSeconds = previousCelestialStep * ((previousBody.position_ecef_samples_km.length - 1) / 2);
                if (Math.abs(previousDeltaSeconds) <= previousWindowSeconds) {
                  const previousEcefKm = interpolateCelestialEcefKm(
                    previousBody.position_ecef_samples_km,
                    previousDeltaSeconds,
                    previousCelestialStep,
                  );
                  if (previousEcefKm) {
                    ecefKm = Cartesian3.lerp(previousEcefKm, ecefKm, sampleBlendWeight, new Cartesian3());
                  }
                }
              }'''
    source = require_once(source, old_delta, new_delta, "per-frame sample blend block")

    # On a backend response, preserve the prior window and its exact timestamp
    # before switching to the new one. The render loop will crossfade them.
    old_accept = '''        celestialPositionsRef.current = sample.bodies;
        celestialSampleTimeRef.current = ephemerisSampleTime;
        if (opticsTargetRef.current !== 'Free (None)') setOpticsError('');'''
    new_accept = '''        const previousPositions = celestialPositionsRef.current;
        const previousSampleTime = celestialSampleTimeRef.current;
        if (previousSampleTime && Object.keys(previousPositions).length > 0) {
          celestialPreviousPositionsRef.current = previousPositions;
          celestialPreviousSampleTimeRef.current = previousSampleTime;
          celestialPreviousSampleStepSecondsRef.current = celestialSampleStepSecondsRef.current;
          celestialSampleBlendStartRef.current = performance.now();
        } else {
          celestialPreviousPositionsRef.current = null;
          celestialPreviousSampleTimeRef.current = null;
        }
        celestialSampleStepSecondsRef.current =
          Number.isFinite(sample.rate_interval_seconds) && sample.rate_interval_seconds > 0
            ? sample.rate_interval_seconds
            : CELESTIAL_ECEF_SAMPLE_STEP_SECONDS;
        celestialPositionsRef.current = sample.bodies;
        celestialSampleTimeRef.current = ephemerisSampleTime;
        if (opticsTargetRef.current !== 'Free (None)') setOpticsError('');'''
    source = require_once(source, old_accept, new_accept, "new sample acceptance and handover")

    # The asynchronous entity seeding path must use the backend-provided cadence too.
    old_async_interp = "const ecefKm = interpolateCelestialEcefKm(body.position_ecef_samples_km, sampleDeltaSeconds);"
    new_async_interp = "const ecefKm = interpolateCelestialEcefKm(body.position_ecef_samples_km, sampleDeltaSeconds, sample.rate_interval_seconds);"
    source = require_once(source, old_async_interp, new_async_interp, "async entity seeding cadence")

    # Reset old window buffers when the Cesium viewer is destroyed.
    cleanup_anchor = "      celestialRenderPositionsRef.current = {};\n      celestialRenderRadiiRef.current = {};\n      cameraAnchorTransformRef.current = null;"
    cleanup_new = '''      celestialRenderPositionsRef.current = {};
      celestialRenderRadiiRef.current = {};
      celestialPositionsRef.current = {};
      celestialSampleTimeRef.current = null;
      celestialPreviousPositionsRef.current = null;
      celestialPreviousSampleTimeRef.current = null;
      celestialSampleBlendStartRef.current = 0;
      cameraAnchorTransformRef.current = null;'''
    source = require_once(source, cleanup_anchor, cleanup_new, "viewer cleanup buffers")

    if source.count(APP_MARKER) != 1:
        raise ValueError("Markerul frontend V4 nu a fost instalat exact o dată.")
    return source


def patch_backend(source: str) -> str:
    if BACKEND_MARKER in source:
        return source

    # Replace the old V2 or V3 sample-window header without relying on its wording.
    header_pattern = r"(?:# [^\n]*\n)+POSITION_SAMPLE_STEP_SECONDS\s*=\s*[^\n]+\nPOSITION_SAMPLE_OFFSETS_SECONDS\s*=\s*[^\n]+"
    new_header = '''# CELESTIAL_SMOOTH_INTERPOLATION_V4
# Seven equally spaced ECEF samples cover +/- 60 minutes around the requested instant.
# Piecewise quintic Hermite interpolation gives continuous position, velocity and acceleration.
POSITION_SAMPLE_STEP_SECONDS = 1_200.0
POSITION_SAMPLE_OFFSETS_SECONDS = (-3_600.0, -2_400.0, -1_200.0, 0.0, 1_200.0, 2_400.0, 3_600.0)'''
    source = replace_regex_once(source, header_pattern, new_header, "backend ECEF sample grid", flags=re.MULTILINE)

    # Keep the function documentation aligned with the actual seven-point data.
    doc_pattern = r"    Topocentric apparent alt/az, distances and angular sizes remain available for\n    telescope information\. For scene placement, each body additionally carries\n    five apparent ECEF positions at [^\n]+\n    The frontend evaluates a bounded 4th-degree Lagrange interpolant every frame;\n    [^\n]+"
    new_doc = '''    Topocentric apparent alt/az, distances and angular sizes remain available for
    telescope information. For scene placement, each body additionally carries
    seven apparent ECEF positions at -3600, -2400, -1200, 0, +1200, +2400 and +3600 seconds.
    The frontend evaluates a piecewise quintic Hermite spline every frame, with
    C2-continuous position, velocity and acceleration across segment boundaries.'''
    source = replace_regex_once(source, doc_pattern, new_doc, "backend interpolation documentation", flags=re.MULTILINE)

    if source.count(BACKEND_MARKER) != 1:
        raise ValueError("Markerul backend V4 nu a fost instalat exact o dată.")
    return source


def patch_api_types(source: str) -> str:
    if API_MARKER in source:
        return source
    old = "/** Five global ECEF points at -3600, -1800, 0, +1800 and +3600 simulated seconds. */"
    new = "/** Seven global ECEF points at -3600…+3600 simulated seconds, spaced by rate_interval_seconds. */"
    if old in source:
        source = source.replace(old, new, 1)
    # Some working trees already use a generic comment; don't fail on that.
    source = source.replace("export type CelestialPositionsResponse = {", f"{API_MARKER}\nexport type CelestialPositionsResponse = {{", 1)
    return source


def main() -> int:
    parser = argparse.ArgumentParser(description="Install smooth C2 celestial interpolation and sample handover.")
    parser.add_argument("--root", help="Frontend folder containing src/App.tsx")
    args = parser.parse_args()

    try:
        frontend = find_frontend_root(args.root)
        app_path = frontend / "src" / "App.tsx"
        api_path = frontend / "src" / "api.ts"
        backend_path = frontend.parent / "backend" / "app" / "celestial.py"
        if not backend_path.is_file():
            raise FileNotFoundError(f"Nu găsesc backend-ul așteptat: {backend_path}")
        if not api_path.is_file():
            raise FileNotFoundError(f"Nu găsesc tipurile API: {api_path}")

        original = {
            app_path: app_path.read_text(encoding="utf-8"),
            api_path: api_path.read_text(encoding="utf-8"),
            backend_path: backend_path.read_text(encoding="utf-8"),
        }
        updated = {
            app_path: patch_app(original[app_path]),
            api_path: patch_api_types(original[api_path]),
            backend_path: patch_backend(original[backend_path]),
        }
        changed = [path for path in original if updated[path] != original[path]]
        if not changed:
            print("Patch V4 este deja instalat. Nu am modificat fișiere.")
            return 0

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backups: list[tuple[Path, Path]] = []
        for path in changed:
            if path.read_text(encoding="utf-8") != original[path]:
                raise RuntimeError(f"Fișierul s-a schimbat în timpul verificării: {path}")
            backup = path.with_name(f"{path.name}.backup_celestial_smooth_v4_{timestamp}")
            shutil.copy2(path, backup)
            backups.append((path, backup))

        written: list[Path] = []
        try:
            for path in changed:
                atomic_write(path, updated[path])
                written.append(path)
        except Exception:
            for path in written:
                atomic_write(path, original[path])
            raise

        print("PATCH V4 APLICAT CU SUCCES")
        print("Fișiere modificate:")
        for path in changed:
            print(f"  • {path}")
        print("Backup-uri:")
        for _, backup in backups:
            print(f"  • {backup}")
        print("\nCe face V4:")
        print("  • Înlocuiește Lagrange global cu spline quintic Hermite, C2 continuu.")
        print("  • Folosește rate_interval_seconds primit efectiv de la backend.")
        print("  • Extinde eșantioanele ECEF la 7 puncte, pe intervalul +/- 60 minute.")
        print("  • Face crossfade quintic de 450 ms între ferestrele vechi și noi, cu derivată și accelerație nule la capete.")
        print("  • Camera și proxy-urile citesc aceeași poziție interpolată în același frame.")
        print("\nRepornește backend-ul Python și frontend-ul. Apoi rulează npm run build.")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Nu am scris niciun fișier.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
