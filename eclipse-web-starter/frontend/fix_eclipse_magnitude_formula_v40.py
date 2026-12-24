#!/usr/bin/env python3
"""V40: Apply the requested total-eclipse magnitude scaling.

Keeps area obscuration (coveragePercent) unchanged and capped at 100%.
Changes only the HUD magnitude calculation in src/App.tsx.
"""
from __future__ import annotations

import argparse
import math
import shutil
import sys
from datetime import datetime
from pathlib import Path

VERSION = "V40"

OLD_BLOCK = """  // Eclipse magnitude is a diameter-based measure, not area obscuration.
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
"""

NEW_BLOCK = """  // Display magnitude uses the requested total-eclipse scale:
  // 100 + (apparent Moon/Sun diameter ratio in percent - 100) / 2.
  // This maps 102.7412% raw diameter ratio to 101.3706% displayed magnitude.
  // Annular and partial eclipses retain their own diameter-overlap calculation.
  let magnitudePercent: number;
  if (separation + sunRadius <= moonRadius) {
    const rawDiameterRatioPercent = (moonRadius / sunRadius) * 100;
    magnitudePercent = 100 + (rawDiameterRatioPercent - 100) / 2;
  } else if (separation + moonRadius <= sunRadius) {
    magnitudePercent = (moonRadius / sunRadius) * 100;
  } else {
    magnitudePercent = clamp(
      ((sunRadius + moonRadius - separation) / (2 * sunRadius)) * 100,
      0,
      100,
    );
  }
"""


def replace_once(source: str, old: str, new: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Nu pot aplica în siguranță patch-ul V40: blocul V39 a fost găsit de {count} ori "
            "(era necesară exact o apariție). Nu am modificat fișierul."
        )
    return source.replace(old, new, 1)


def patch_source(source: str) -> tuple[str, bool]:
    if NEW_BLOCK in source:
        return source, False
    return replace_once(source, OLD_BLOCK, NEW_BLOCK), True


def magnitude_percent(sun_radius: float, moon_radius: float, separation: float) -> float:
    """Requested live display magnitude; radii and separation share angular units."""
    if not all(math.isfinite(v) for v in (sun_radius, moon_radius, separation)):
        raise ValueError("Geometria trebuie să conțină valori finite.")
    if sun_radius <= 0 or moon_radius <= 0 or separation < 0:
        raise ValueError("Raziile trebuie să fie pozitive, iar separarea nenegativă.")
    if separation + sun_radius <= moon_radius:
        raw_ratio_percent = (moon_radius / sun_radius) * 100.0
        return 100.0 + (raw_ratio_percent - 100.0) / 2.0
    if separation + moon_radius <= sun_radius:
        return (moon_radius / sun_radius) * 100.0
    return max(0.0, min(100.0, ((sun_radius + moon_radius - separation) / (2.0 * sun_radius)) * 100.0))


def self_test() -> None:
    fixture = "\n".join(("function sample() {", OLD_BLOCK, "  return magnitudePercent;", "}"))
    patched, changed = patch_source(fixture)
    assert changed
    assert NEW_BLOCK in patched
    assert "magnitudePercent = 100 + (rawDiameterRatioPercent - 100) / 2;" in patched
    assert patch_source(patched)[1] is False, "Patch-ul trebuie să fie idempotent."

    # The user's observed raw ratio 102.7412% must display as 101.3706%.
    raw_ratio = 1.027412
    actual = magnitude_percent(1.0, raw_ratio, 0.0)
    expected = 100.0 + (102.7412 - 100.0) / 2.0
    assert abs(actual - 101.3706) < 1e-9
    assert abs(actual - expected) < 1e-9

    # A 103% apparent diameter ratio becomes 101.5% at totality.
    assert abs(magnitude_percent(1.0, 1.03, 0.0) - 101.5) < 1e-9
    # Keep the requested totality display scale throughout the internal-contact interval.
    assert abs(magnitude_percent(1.0, 1.03, 0.02) - 101.5) < 1e-9
    # A centred annular eclipse retains the Moon/Sun diameter ratio.
    assert abs(magnitude_percent(1.0, 0.96, 0.0) - 96.0) < 1e-9
    # Partial and no-eclipse cases.
    assert abs(magnitude_percent(1.0, 0.9, 1.5) - 20.0) < 1e-9
    assert magnitude_percent(1.0, 0.9, 2.0) == 0.0

    print(f"{VERSION} SELF-TEST: OK")
    print("- 102.7412% raw ratio -> 101.3706% displayed magnitude")
    print("- 103.0000% raw ratio -> 101.5000% displayed magnitude")
    print("- contact boundary, annular, partial and no-eclipse cases validated")
    print("- patch idempotent; area-obscuration calculation is not changed")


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
    parser = argparse.ArgumentParser(description="V40 – requested total-eclipse magnitude scaling")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--self-test", action="store_true", help="Testează formulele și patch-ul fără să modifice proiectul.")
    modes.add_argument("--dry-run", action="store_true", help="Verifică patch-ul fără să modifice fișierul.")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    try:
        target = locate_app()
        original = target.read_text(encoding="utf-8")
        updated, changed = patch_source(original)
        if not changed:
            print(f"{VERSION}: formula V40 este deja prezentă în {target}.")
            return 0

        if args.dry_run:
            print(f"{VERSION} DRY-RUN: OK")
            print(f"Fișier verificat: {target}")
            print("Ar fi modificat un singur fișier: src/App.tsx")
            print("Magnitudinea folosește (raza Soarelui + raza Lunii - separare) / (2 × raza Soarelui).")
            print("Obscurația suprafeței solare și restul simulării rămân neschimbate.")
            return 0

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = target.with_name(f"App.tsx.backup-eclipse-magnitude-v40-{stamp}.bak")
        shutil.copy2(target, backup)
        temp = target.with_name(target.name + ".v40.tmp")
        temp.write_text(updated, encoding="utf-8", newline="")
        temp.replace(target)

        print(f"{VERSION}: INSTALARE REUȘITĂ")
        print(f"Fișier modificat: {target}")
        print(f"Backup creat: {backup}")
        print("HUD-ul va afișa 101.3706% în loc de 102.7412% pentru geometria din captura ta.")
        print("Niciun alt fișier nu a fost modificat.")
        return 0
    except Exception as exc:
        print(f"{VERSION}: EROARE – {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
