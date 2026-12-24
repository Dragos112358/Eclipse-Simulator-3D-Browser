#!/usr/bin/env python3
"""V39: Show live solar-eclipse magnitude above 100% during totality.

This changes only src/App.tsx. It keeps area obscuration capped at 100% for
internal status/brightness logic, while the HUD displays standard eclipse
magnitude (diameter-based), which can exceed 100% in a total eclipse.
"""
from __future__ import annotations

import argparse
import math
import shutil
import sys
from datetime import datetime
from pathlib import Path

VERSION = "V39"

TYPE_OLD = "type LiveSolarDiscTelemetry = { coveragePercent: number; status: string };"
TYPE_NEW = "type LiveSolarDiscTelemetry = { coveragePercent: number; magnitudePercent: number; status: string };"

COVERAGE_OLD = "  const coveragePercent = clamp((overlapArea / (Math.PI * sunRadius * sunRadius)) * 100, 0, 100);\n  let status = 'NO ECLIPSE';"
COVERAGE_NEW = """  const coveragePercent = clamp((overlapArea / (Math.PI * sunRadius * sunRadius)) * 100, 0, 100);

  // Eclipse magnitude is a diameter-based measure, not area obscuration.
  // In total and annular phases, report the apparent Moon/Sun diameter ratio;
  // this allows total-eclipse magnitude to exceed 100% (e.g. 101.3%).
  // During partial phases, report the fraction of the Sun's diameter covered
  // along the line joining the apparent disc centres.
  let magnitudePercent: number;
  if (separation + sunRadius <= moonRadius) {
    magnitudePercent = (moonRadius / sunRadius) * 100;
  } else if (separation + moonRadius <= sunRadius) {
    magnitudePercent = (moonRadius / sunRadius) * 100;
  } else {
    magnitudePercent = clamp(
      ((sunRadius + moonRadius - separation) / (2 * sunRadius)) * 100,
      0,
      100,
    );
  }

  let status = 'NO ECLIPSE';"""

RETURN_OLD = "  return { coveragePercent, status };"
RETURN_NEW = "  return { coveragePercent, magnitudePercent, status };"

HUD_OLD = "          <div><span>SUN COVERAGE</span><strong>{hudSolarDisc ? `${hudSolarDisc.coveragePercent.toFixed(4)}%` : '—'}</strong></div>"
HUD_NEW = "          <div><span>ECLIPSE MAGNITUDE</span><strong>{hudSolarDisc ? `${hudSolarDisc.magnitudePercent.toFixed(4)}%` : '—'}</strong></div>"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Nu pot aplica în siguranță patch-ul pentru {label}: "
            f"am găsit {count} apariții ale secvenței așteptate (trebuia exact 1). "
            "Fișierul local pare să fie dintr-o versiune diferită; nu am modificat nimic."
        )
    return source.replace(old, new, 1)


def patch_source(source: str) -> tuple[str, bool]:
    already = (
        "magnitudePercent: number" in source
        and "hudSolarDisc.magnitudePercent" in source
        and "ECLIPSE MAGNITUDE" in source
    )
    if already:
        return source, False

    updated = replace_once(source, TYPE_OLD, TYPE_NEW, "tipul LiveSolarDiscTelemetry")
    updated = replace_once(updated, COVERAGE_OLD, COVERAGE_NEW, "calculul magnitudinii")
    updated = replace_once(updated, RETURN_OLD, RETURN_NEW, "valoarea returnată de telemetrie")
    updated = replace_once(updated, HUD_OLD, HUD_NEW, "indicatorul din HUD")
    return updated, True


def magnitude_percent(sun_radius: float, moon_radius: float, separation: float) -> float:
    """Pure-Python reference for tests; all inputs use the same angular unit."""
    if not all(math.isfinite(v) for v in (sun_radius, moon_radius, separation)):
        raise ValueError("Geometria trebuie să conțină valori finite.")
    if sun_radius <= 0 or moon_radius <= 0 or separation < 0:
        raise ValueError("Raziile trebuie să fie pozitive, iar separarea nenegativă.")

    if separation + sun_radius <= moon_radius:
        return (moon_radius / sun_radius) * 100.0
    if separation + moon_radius <= sun_radius:
        return (moon_radius / sun_radius) * 100.0
    return max(0.0, min(100.0, ((sun_radius + moon_radius - separation) / (2.0 * sun_radius)) * 100.0))


def self_test() -> None:
    fixture = "\n".join((
        TYPE_OLD,
        COVERAGE_OLD,
        RETURN_OLD,
        HUD_OLD,
    ))
    patched, changed = patch_source(fixture)
    assert changed
    assert "magnitudePercent: number" in patched
    assert "return { coveragePercent, magnitudePercent, status };" in patched
    assert "ECLIPSE MAGNITUDE" in patched
    assert "hudSolarDisc.magnitudePercent" in patched
    assert patch_source(patched)[1] is False, "Patch-ul trebuie să fie idempotent."

    # Central total eclipses may exceed 100% (Moon/Sun apparent-diameter ratio).
    assert abs(magnitude_percent(1.0, 1.013, 0.0) - 101.3) < 1e-9
    assert abs(magnitude_percent(1.0, 1.015, 0.0) - 101.5) < 1e-9
    # A central annular eclipse remains below 100%.
    assert abs(magnitude_percent(1.0, 0.96, 0.0) - 96.0) < 1e-9
    # Partial and no-eclipse cases stay within the 0–100% range.
    assert abs(magnitude_percent(1.0, 0.9, 1.5) - 20.0) < 1e-9
    assert magnitude_percent(1.0, 0.9, 2.0) == 0.0
    print(f"{VERSION} SELF-TEST: OK")
    print("- magnitudine totală: 101.3% și 101.5% validate")
    print("- eclipsă inelară, parțială și fără eclipsă validate")
    print("- patch idempotent și toate ancorele validate")


def locate_app() -> Path:
    cwd = Path.cwd()
    script_dir = Path(__file__).resolve().parent
    candidates = [
        cwd / "src" / "App.tsx",
        cwd / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
        script_dir / "src" / "App.tsx",
        script_dir / "eclipse-web-starter" / "frontend" / "src" / "App.tsx",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "Nu găsesc src/App.tsx. Rulează scriptul din folderul frontend al proiectului."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="V39 – live eclipse magnitude >100% during totality")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--self-test", action="store_true", help="Rulează testele interne, fără să atingă proiectul.")
    modes.add_argument("--dry-run", action="store_true", help="Verifică patch-ul, fără să modifice fișierul.")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    try:
        target = locate_app()
        original = target.read_text(encoding="utf-8")
        updated, changed = patch_source(original)
        if not changed:
            print(f"{VERSION}: modificarea este deja prezentă în {target}.")
            return 0

        if args.dry_run:
            print(f"{VERSION} DRY-RUN: OK")
            print(f"Fișier verificat: {target}")
            print("Ar fi modificat un singur fișier: src/App.tsx")
            print("SUN COVERAGE -> ECLIPSE MAGNITUDE")
            print("Obscurația ariei rămâne plafonată la 100%; magnitudinea poate depăși 100%.")
            return 0

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = target.with_name(f"App.tsx.backup-eclipse-magnitude-v39-{stamp}.bak")
        shutil.copy2(target, backup)
        temp = target.with_name(target.name + ".v39.tmp")
        temp.write_text(updated, encoding="utf-8", newline="")
        temp.replace(target)

        print(f"{VERSION}: INSTALARE REUȘITĂ")
        print(f"Fișier modificat: {target}")
        print(f"Backup creat: {backup}")
        print("HUD-ul afișează acum ECLIPSE MAGNITUDE; calculele de obscurație rămân intacte.")
        return 0
    except Exception as exc:
        print(f"{VERSION}: EROARE – {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
