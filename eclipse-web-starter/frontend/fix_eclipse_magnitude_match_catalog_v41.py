#!/usr/bin/env python3
"""V41: Make live eclipse magnitude use the same formula as the backend catalog.

Only src/App.tsx is modified. Area obscuration remains separate and capped at 100%.
"""
from __future__ import annotations

import argparse
import math
import shutil
import sys
from datetime import datetime
from pathlib import Path

VERSION = "V41"

TYPE_OLD = "type LiveSolarDiscTelemetry = { coveragePercent: number; status: string };"
TYPE_NEW = "type LiveSolarDiscTelemetry = { coveragePercent: number; magnitudePercent: number; status: string };"

RETURN_OLD = "  return { coveragePercent, status };"
RETURN_NEW = "  return { coveragePercent, magnitudePercent, status };"

HUD_OLD = "          <div><span>SUN COVERAGE</span><strong>{hudSolarDisc ? `${hudSolarDisc.coveragePercent.toFixed(4)}%` : '—'}</strong></div>"
HUD_NEW = "          <div><span>ECLIPSE MAGNITUDE</span><strong>{hudSolarDisc ? `${hudSolarDisc.magnitudePercent.toFixed(4)}%` : '—'}</strong></div>"

# What V40 inserted. Replace the whole branch so the separation is included
# during totality too, not just for partial contact phases.
V40_BLOCK = """  // Display magnitude uses the requested total-eclipse scale:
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

# Original V39 branch, supported in case a user runs V41 without installing V40.
V39_BLOCK = """  // Eclipse magnitude is a diameter-based measure, not area obscuration.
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

PRE_V39_BLOCK = "  const coveragePercent = clamp((overlapArea / (Math.PI * sunRadius * sunRadius)) * 100, 0, 100);\n  let status = 'NO ECLIPSE';"

CATALOG_MATCH_BLOCK = """  // Match backend/app/engine.py and the catalog's Local Mag. exactly:
  // magnitude = (lunar radius + solar radius - centre separation) / (2 * solar radius).
  // This is a diameter-based eclipse magnitude, not area obscuration, so it can
  // exceed 100% during totality. Keep coveragePercent separately capped at 100%.
  const magnitudePercent = Math.max(
    0,
    ((moonRadius + sunRadius - separation) / (2 * sunRadius)) * 100,
  );
  let status = 'NO ECLIPSE';"""


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Nu pot aplica V41 în siguranță: ancora '{label}' apare de {count} ori; "
            "era necesară exact o apariție. Nu am modificat fișierul."
        )
    return source.replace(old, new, 1)


def patch_source(source: str) -> tuple[str, bool]:
    # Idempotence: do not touch an already-correct source.
    if (
        "const magnitudePercent = Math.max(" in source
        and "((moonRadius + sunRadius - separation) / (2 * sunRadius)) * 100" in source
        and RETURN_NEW in source
        and "hudSolarDisc.magnitudePercent" in source
        and "ECLIPSE MAGNITUDE" in source
    ):
        return source, False

    updated = source

    # Accept both the V40 file and the previous V39 state.
    if V40_BLOCK in updated:
        updated = replace_once(updated, V40_BLOCK, CATALOG_MATCH_BLOCK, "formula V40")
    elif V39_BLOCK in updated:
        updated = replace_once(updated, V39_BLOCK, CATALOG_MATCH_BLOCK, "formula V39")
    elif PRE_V39_BLOCK in updated:
        updated = replace_once(updated, PRE_V39_BLOCK, CATALOG_MATCH_BLOCK, "calculul inițial al acoperirii")
    else:
        raise RuntimeError(
            "Nu recunosc formula magnitudinii din src/App.tsx. Fișierul pare să fie "
            "dintr-o versiune diferită; nu am modificat nimic."
        )

    if TYPE_OLD in updated:
        updated = replace_once(updated, TYPE_OLD, TYPE_NEW, "tipul LiveSolarDiscTelemetry")
    elif TYPE_NEW not in updated:
        raise RuntimeError("Tipul LiveSolarDiscTelemetry nu corespunde; nu am modificat nimic.")

    if RETURN_OLD in updated:
        updated = replace_once(updated, RETURN_OLD, RETURN_NEW, "valoarea returnată de telemetrie")
    elif RETURN_NEW not in updated:
        raise RuntimeError("Return-ul telemetriei nu corespunde; nu am modificat nimic.")

    if HUD_OLD in updated:
        updated = replace_once(updated, HUD_OLD, HUD_NEW, "indicatorul HUD")
    elif HUD_NEW not in updated:
        raise RuntimeError("Indicatorul HUD nu corespunde; nu am modificat nimic.")

    return updated, updated != source


def catalog_magnitude_percent(sun_radius: float, moon_radius: float, separation: float) -> float:
    """Exact backend engine.py formula; all geometry values use one angular unit."""
    if not all(math.isfinite(v) for v in (sun_radius, moon_radius, separation)):
        raise ValueError("Geometria trebuie să conțină valori finite.")
    if sun_radius <= 0.0 or moon_radius <= 0.0 or separation < 0.0:
        raise ValueError("Raziile trebuie să fie pozitive, iar separarea nenegativă.")
    return max(0.0, ((moon_radius + sun_radius - separation) / (2.0 * sun_radius)) * 100.0)


def self_test() -> None:
    # Test all supported source baselines: original Git, V39 and V40.
    base = "\n".join((
        TYPE_OLD,
        PRE_V39_BLOCK,
        RETURN_OLD,
        HUD_OLD,
    ))
    v39 = base.replace(PRE_V39_BLOCK, "  const coveragePercent = 100;\n" + V39_BLOCK.rstrip() + "\n  let status = 'NO ECLIPSE';")
    v40 = base.replace(PRE_V39_BLOCK, "  const coveragePercent = 100;\n" + V40_BLOCK.rstrip() + "\n  let status = 'NO ECLIPSE';")

    for fixture, label in ((base, "Git baseline"), (v39, "V39"), (v40, "V40")):
        patched, changed = patch_source(fixture)
        assert changed, f"{label}: expected a patch"
        assert "((moonRadius + sunRadius - separation) / (2 * sunRadius)) * 100" in patched
        assert RETURN_NEW in patched and HUD_NEW in patched and TYPE_NEW in patched
        assert patch_source(patched)[1] is False, f"{label}: patch must be idempotent"

    # Same geometry should produce the same Local Mag as the backend catalog.
    # Example chosen to represent a local maximum of 1.0145.
    local_mag = catalog_magnitude_percent(1000.0, 1040.0, 11.0)
    assert abs(local_mag - 101.45) < 1e-10

    # The earlier 102.7412% apparent diameter ratio at zero centre separation
    # correctly gives 101.3706% with the catalog equation.
    corrected = catalog_magnitude_percent(1000.0, 1027.412, 0.0)
    assert abs(corrected - 101.3706) < 1e-10

    # Separation matters: it must lower the magnitude instead of using a radius ratio.
    assert catalog_magnitude_percent(1000.0, 1040.0, 31.0) < local_mag

    # Annular, partial and non-eclipse values stay mathematically consistent
    # with the same backend definition; there is no artificial upper clamp.
    assert abs(catalog_magnitude_percent(1000.0, 960.0, 0.0) - 98.0) < 1e-10
    assert abs(catalog_magnitude_percent(1000.0, 1000.0, 1500.0) - 25.0) < 1e-10
    assert catalog_magnitude_percent(1000.0, 1000.0, 2000.0) == 0.0

    print(f"{VERSION} SELF-TEST: OK")
    print("- live HUD formula matches backend/app/engine.py Local Mag exactly")
    print("- 1.0145 catalog example -> 101.4500% live magnitude")
    print("- 102.7412% raw centred diameter ratio -> 101.3706% catalog magnitude")
    print("- centre separation, annular, partial and no-eclipse cases validated")
    print("- supports original Git, V39 and V40 source; patch is idempotent")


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
    raise FileNotFoundError("Nu găsesc src/App.tsx. Rulează scriptul din folderul frontend.")


def main() -> int:
    parser = argparse.ArgumentParser(description="V41 – match live eclipse magnitude with catalog Local Mag")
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
            print(f"{VERSION}: formula identică catalogului este deja instalată în {target}.")
            return 0

        if args.dry_run:
            print(f"{VERSION} DRY-RUN: OK")
            print(f"Fișier verificat: {target}")
            print("Ar fi modificat un singur fișier: src/App.tsx")
            print("Formula HUD va fi identică cu backend/app/engine.py: (rM + rS - separare) / (2 × rS).")
            print("Obscurația suprafeței solare rămâne separată și plafonată la 100%.")
            return 0

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = target.with_name(f"App.tsx.backup-eclipse-magnitude-v41-{stamp}.bak")
        shutil.copy2(target, backup)
        temp = target.with_name(target.name + ".v41.tmp")
        temp.write_text(updated, encoding="utf-8", newline="")
        temp.replace(target)

        print(f"{VERSION}: INSTALARE REUȘITĂ")
        print(f"Fișier modificat: {target}")
        print(f"Backup creat: {backup}")
        print("HUD-ul folosește acum aceeași magnitudine ca Local Mag. din catalog.")
        print("Niciun alt fișier nu a fost modificat.")
        return 0
    except Exception as exc:
        print(f"{VERSION}: EROARE – {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
