#!/usr/bin/env python3
"""Fix IAU abbreviation case matching in install_constellation_artwork.py and rerun it."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INSTALLER = ROOT / "install_constellation_artwork.py"

OLD_INDEX = '    by_iau = {item.get("iau"): item for item in index_data.get("constellations", []) if item.get("iau")}\n'
NEW_INDEX = """    # IAU abbreviations are case-sensitive by convention in Stellarium (e.g. "Tra"),
    # while the simulator's legacy table uses "TrA". Normalize both sides.
    by_iau = {str(item.get("iau") or "").casefold(): item for item in index_data.get("constellations", []) if item.get("iau")}
"""
OLD_LOOKUP = '        source_item = by_iau.get(iau, {})\n'
NEW_LOOKUP = '        source_item = by_iau.get(iau.casefold(), {})\n'


def main() -> int:
    if not INSTALLER.is_file():
        print("ERROR: install_constellation_artwork.py was not found next to this fixer.", file=sys.stderr)
        return 2

    source = INSTALLER.read_text(encoding="utf-8")
    changed = False

    if OLD_INDEX in source:
        source = source.replace(OLD_INDEX, NEW_INDEX, 1)
        changed = True
    elif NEW_INDEX not in source:
        print("ERROR: Could not identify the expected Stellarium IAU lookup block. No files changed.", file=sys.stderr)
        return 3

    if OLD_LOOKUP in source:
        source = source.replace(OLD_LOOKUP, NEW_LOOKUP, 1)
        changed = True
    elif NEW_LOOKUP not in source:
        print("ERROR: Could not identify the IAU lookup expression. No files changed.", file=sys.stderr)
        return 4

    if changed:
        backup = INSTALLER.with_name(INSTALLER.name + ".backup-iau-case")
        if not backup.exists():
            backup.write_text(INSTALLER.read_text(encoding="utf-8"), encoding="utf-8")
        INSTALLER.write_text(source, encoding="utf-8")
        print("Fixed Stellarium IAU case matching (Tra ↔ TrA).")
    else:
        print("IAU case matching is already fixed.")

    print("Rerunning the artwork installer. Previously downloaded files will be reused…")
    result = subprocess.run([sys.executable, str(INSTALLER)], cwd=ROOT, check=False)
    return int(result.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
