#!/usr/bin/env python3
"""V42: Remove the duplicate `status` declaration introduced by V41.

Only src/App.tsx is modified. The V41 eclipse-magnitude formula is preserved.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

VERSION = "V42"
START = "type LiveSolarDiscTelemetry = {"
END = "type JulianCalendarParts = {"
STATUS_LINE = "  let status = 'NO ECLIPSE';"


def patch_source(source: str) -> tuple[str, bool, int]:
    start_count = source.count(START)
    end_count = source.count(END)
    if start_count != 1 or end_count != 1:
        raise RuntimeError(
            "Nu pot identifica unic funcția calculateLiveSolarDiscTelemetry. "
            "Nu am modificat fișierul."
        )

    start = source.index(START)
    end = source.index(END, start)
    if end <= start:
        raise RuntimeError("Structura funcției HUD este neașteptată; fișierul a rămas neatins.")

    region = source[start:end]
    if "hudSolarDisc.magnitudePercent" not in source:
        raise RuntimeError("Nu găsesc indicatorul V41; nu aplic reparația pe o versiune necunoscută.")
    if "const magnitudePercent = Math.max(" not in region:
        raise RuntimeError("Formula V41 nu este prezentă în funcția HUD; nu modific nimic.")

    # The V41 installer accidentally left its original declaration after inserting
    # a replacement block that already contained `let status`. Collapse only
    # consecutive duplicate declarations within this function.
    pattern = re.compile(
        r"(?m)^(?P<indent>[ \t]*)let status = 'NO ECLIPSE';\r?\n"
        r"[ \t]*let status = 'NO ECLIPSE';[ \t]*$"
    )
    matches = list(pattern.finditer(region))
    if len(matches) > 1:
        raise RuntimeError(
            f"Am găsit {len(matches)} perechi duplicate în funcția HUD; "
            "nu modific automat o structură ambiguă."
        )
    if not matches:
        # Do not silently report success if there are separated declarations.
        declarations = region.count(STATUS_LINE)
        if declarations == 1:
            return source, False, 0
        raise RuntimeError(
            f"Am găsit {declarations} declarații status, dar nu sunt duplicate consecutive. "
            "Nu am modificat fișierul."
        )

    fixed_region = pattern.sub(lambda m: f"{m.group('indent')}let status = 'NO ECLIPSE';", region, count=1)
    if fixed_region.count(STATUS_LINE) != 1:
        raise RuntimeError("Verificarea post-patch a eșuat; fișierul nu va fi scris.")

    updated = source[:start] + fixed_region + source[end:]
    return updated, updated != source, 1


def self_test() -> None:
    prefix = "const hudValue = hudSolarDisc.magnitudePercent;\n"
    header = START + "\n  const magnitudePercent = Math.max(0, 100);\n"
    duplicated = prefix + header + STATUS_LINE + "\n" + STATUS_LINE + "\n" + END
    fixed, changed, removed = patch_source(duplicated)
    assert changed and removed == 1
    assert fixed.count(STATUS_LINE) == 1
    assert patch_source(fixed)[1] is False

    already_fixed = prefix + header + STATUS_LINE + "\n" + END
    unchanged, changed, removed = patch_source(already_fixed)
    assert not changed and removed == 0 and unchanged == already_fixed

    # Verify unrelated status declarations outside the HUD function are untouched.
    with_extra = duplicated + "\nfunction unrelated() {\n  let status = 'NO ECLIPSE';\n}\n"
    fixed_extra, changed, _ = patch_source(with_extra)
    assert changed and fixed_extra.endswith("function unrelated() {\n  let status = 'NO ECLIPSE';\n}\n")

    print(f"{VERSION} SELF-TEST: OK")
    print("- removes exactly one adjacent duplicate status declaration in the HUD function")
    print("- preserves the V41 magnitude formula and HUD display")
    print("- leaves unrelated status variables untouched")
    print("- idempotent: a corrected file is left unchanged")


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
    parser = argparse.ArgumentParser(description="V42 – repair duplicate status declaration from V41")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--self-test", action="store_true", help="Testează reparația fără a modifica proiectul.")
    group.add_argument("--dry-run", action="store_true", help="Verifică reparația fără a modifica fișierul.")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    try:
        target = locate_app()
        original = target.read_text(encoding="utf-8")
        updated, changed, removed = patch_source(original)
        if not changed:
            print(f"{VERSION}: OK – nu există declarații duplicate în {target}.")
            print("Formula V41 a fost păstrată; nu este necesară nicio modificare.")
            return 0

        if args.dry_run:
            print(f"{VERSION} DRY-RUN: OK")
            print(f"Fișier verificat: {target}")
            print("Ar fi modificat un singur fișier: src/App.tsx")
            print(f"Declarații duplicate eliminate: {removed}")
            print("Formula magnitudinii V41 și indicatorul HUD rămân neschimbate.")
            return 0

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = target.with_name(f"App.tsx.backup-eclipse-magnitude-v42-{stamp}.bak")
        shutil.copy2(target, backup)
        temp = target.with_name(target.name + ".v42.tmp")
        temp.write_text(updated, encoding="utf-8", newline="")
        temp.replace(target)

        # Read-back verification after atomic replacement.
        written = target.read_text(encoding="utf-8")
        if written != updated or written.count(STATUS_LINE) < 1:
            shutil.copy2(backup, target)
            raise RuntimeError("Verificarea după scriere a eșuat; backup-ul a fost restaurat.")

        print(f"{VERSION}: REPARAȚIE REUȘITĂ")
        print(f"Fișier modificat: {target}")
        print(f"Backup creat: {backup}")
        print(f"Declarații duplicate eliminate: {removed}")
        print("Formula V41 pentru magnitudine a fost păstrată integral.")
        print("Niciun alt fișier nu a fost modificat.")
        return 0
    except Exception as exc:
        print(f"{VERSION}: EROARE – {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
