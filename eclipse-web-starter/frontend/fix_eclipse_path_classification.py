#!/usr/bin/env python3
"""Fix total/annular eclipse path classification for the web simulator.

Run from eclipse-web-starter/frontend:
    python3 fix_eclipse_path_classification.py

This only edits ../backend/app/engine.py. It keeps the original Skyfield
centreline solver and changes the total/annular decision to use the signed
shadow-cone radius where the central axis meets the WGS84 reference ellipsoid.
"""
from __future__ import annotations

import ast
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

START = "            # Distinguish total and annular path at the geometric maximum."
END = "            # Vincenty direct: offset the central axis by half the local path width."
MARKER = "ECLIPSE_PATH_CLASSIFICATION_SURFACE_GEOMETRY_V2"

REPLACEMENT = '''            # ECLIPSE_PATH_CLASSIFICATION_SURFACE_GEOMETRY_V2
            # Classify the eclipse from the signed umbra/antumbra cone radius
            # where the shadow axis reaches the WGS84 Earth surface. Do NOT
            # compare geocentric angular radii here: lunar parallax means that
            # a total eclipse at the surface can look only partial from Earth's
            # centre (notably the 2026-08-12 eclipse).
            maximum_time = m.ts.tt_jd(best_jd)
            sun_pos = np.asarray(
                m.earth.at(maximum_time).observe(m.sun).apparent().frame_xyz(m.itrs).km,
                dtype=float,
            )
            moon_pos = np.asarray(
                m.earth.at(maximum_time).observe(m.moon).apparent().frame_xyz(m.itrs).km,
                dtype=float,
            )
            shadow_direction = moon_pos - sun_pos
            sun_moon_distance_km = float(np.linalg.norm(shadow_direction))
            if not math.isfinite(sun_moon_distance_km) or sun_moon_distance_km <= 0.0:
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "Could not determine the Sun–Moon shadow axis.",
                                   "eclipse_type": "unknown", "maximum_tt_jd": float(best_jd)},
                }
            shadow_direction /= sun_moon_distance_km

            # Intersect the ray from the Moon, away from the Sun, with the
            # oblate WGS84 reference ellipsoid (same axes as the upstream path solver).
            earth_a_km, earth_c_km = 6378.137, 6356.752314
            ox, oy, oz = moon_pos
            dx, dy, dz = shadow_direction
            qa = (dx * dx + dy * dy) / (earth_a_km * earth_a_km) + (dz * dz) / (earth_c_km * earth_c_km)
            qb = 2.0 * (
                (ox * dx + oy * dy) / (earth_a_km * earth_a_km)
                + (oz * dz) / (earth_c_km * earth_c_km)
            )
            qc = (ox * ox + oy * oy) / (earth_a_km * earth_a_km) + (oz * oz) / (earth_c_km * earth_c_km) - 1.0
            discriminant = qb * qb - 4.0 * qa * qc
            surface_hit = None
            direct_axis_hit = False
            if discriminant >= 0.0 and qa > 0.0:
                root = math.sqrt(discriminant)
                positive_roots = [value for value in ((-qb - root) / (2.0 * qa), (-qb + root) / (2.0 * qa)) if value > 0.0]
                if positive_roots:
                    surface_hit = moon_pos + min(positive_roots) * shadow_direction
                    direct_axis_hit = True

            # Match the original solver's tiny near-miss projection fallback.
            # This also handles a numerically marginal tangent contact.
            if surface_hit is None and qa > 0.0:
                closest_k = -qb / (2.0 * qa)
                if closest_k > 0.0:
                    closest_point = moon_pos + closest_k * shadow_direction
                    ellipsoid_scale = math.sqrt(
                        (closest_point[0] / earth_a_km) ** 2
                        + (closest_point[1] / earth_a_km) ** 2
                        + (closest_point[2] / earth_c_km) ** 2
                    )
                    if 0.0 < ellipsoid_scale < 1.002:
                        surface_hit = closest_point / ellipsoid_scale

            if surface_hit is None:
                return {
                    "type": "FeatureCollection", "features": [],
                    "properties": {"message": "The calculated shadow axis does not reach the Earth surface at greatest eclipse.",
                                   "eclipse_type": "none", "maximum_tt_jd": float(best_jd)},
                }

            moon_radius_km = float(getattr(m, "RADIUS_MOON_XAVIER", 1736.65))
            sun_radius_km = float(getattr(m, "RADIUS_SUN_KM", 696000.0))
            moon_to_surface_km = float(np.linalg.norm(surface_hit - moon_pos))
            cone_taper = (sun_radius_km - moon_radius_km) / sun_moon_distance_km
            signed_shadow_radius_km = moon_radius_km - moon_to_surface_km * cone_taper

            # Positive cone radius is umbra (totality); negative is antumbra
            # (annularity). The path solver reports absolute widths for drawing.
            eclipse_type = "total" if signed_shadow_radius_km >= 0.0 else "annular"
'''


def main() -> int:
    frontend = Path(__file__).resolve().parent
    target = (frontend.parent / "backend" / "app" / "engine.py").resolve()
    if not target.is_file():
        print(f"ERROR: Nu găsesc backend-ul: {target}")
        print("Pune scriptul în eclipse-web-starter/frontend și rulează-l de acolo.")
        return 2

    source = target.read_text(encoding="utf-8")
    if MARKER in source:
        print("Patch-ul de clasificare este deja instalat. Nu am modificat fișiere.")
        return 0

    if source.count(START) != 1 or source.count(END) != 1:
        print("ERROR: Structura engine.py diferă de versiunea așteptată.")
        print(f"  început bloc găsit: {source.count(START)} (așteptat 1)")
        print(f"  sfârșit bloc găsit: {source.count(END)} (așteptat 1)")
        print("Nu am scris niciun fișier.")
        return 3

    start = source.index(START)
    end = source.index(END, start)
    if end <= start:
        print("ERROR: Delimitarea blocului de clasificare este invalidă. Nu am scris nimic.")
        return 4

    updated = source[:start] + REPLACEMENT + source[end:]
    try:
        ast.parse(updated, filename=str(target))
    except SyntaxError as exc:
        print(f"ERROR: Patch-ul rezultat nu este Python valid: {exc}")
        print("Nu am scris niciun fișier.")
        return 5

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = target.parent / ".eclipse-path-classification-backups" / timestamp
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / target.name
    shutil.copy2(target, backup)

    fd, temp_name = tempfile.mkstemp(prefix="engine.py.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        shutil.copy2(backup, target)
        raise

    check = target.read_text(encoding="utf-8")
    if MARKER not in check:
        shutil.copy2(backup, target)
        print("ERROR: Verificarea după scriere a eșuat; am restaurat backup-ul.")
        return 6

    print("SUCCESS: Clasificarea eclipsei folosește acum geometria conului de umbră la suprafața Pământului.")
    print("- Umbra (rază semnată pozitivă) => eclipsă totală.")
    print("- Antumbra (rază semnată negativă) => eclipsă inelară.")
    print(f"Backup: {backup}")
    print("Fișier modificat: backend/app/engine.py")
    print("Repornește backend-ul Python după aplicare.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
