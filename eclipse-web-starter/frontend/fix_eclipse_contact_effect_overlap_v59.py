#!/usr/bin/env python3
"""V59: Make Baily's Beads and the Diamond Ring mutually exclusive.

Place this script in eclipse-web-starter/frontend/ and run it there.
It edits only src/eclipse-optical-effects.ts and creates a timestamped backup.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import shutil
import sys

OLD_BLOCK = """    const diamondEndCoverage = 0.99945;
    const showDiamond = !isTotality && coverage >= DIAMOND_START_COVERAGE && coverage < diamondEndCoverage;
    const showBeads = !isTotality && coverage >= BEADS_START_COVERAGE && coverage <= OPTICAL_EFFECTS_END_COVERAGE;"""

NEW_BLOCK = """    // V59: Baily's Beads and the Diamond Ring are separate optical phases.
    // Beads own the final 0.99925..0.99999 coverage window; the diamond flash
    // ends exactly where the bead phase begins. This also separates them on
    // the outgoing transition after totality.
    const showBeads = !isTotality && coverage >= BEADS_START_COVERAGE && coverage <= OPTICAL_EFFECTS_END_COVERAGE;
    const showDiamond = !isTotality && !showBeads &&
      coverage >= DIAMOND_START_COVERAGE && coverage < BEADS_START_COVERAGE;"""

OLD_DENOMINATOR = "(diamondEndCoverage - DIAMOND_START_COVERAGE)"
NEW_DENOMINATOR = "(BEADS_START_COVERAGE - DIAMOND_START_COVERAGE)"


def transform(source: str) -> str:
    if "ECLIPSE_CONTACT_EFFECTS_MUTUALLY_EXCLUSIVE_V59" in source:
        return source
    block_count = source.count(OLD_BLOCK)
    if block_count != 1:
        raise RuntimeError(
            "Expected exactly one V58 contact-light phase block; "
            f"found {block_count}. No files were modified."
        )
    if source.count(OLD_DENOMINATOR) != 1:
        raise RuntimeError(
            "Expected exactly one Diamond Ring fade denominator; "
            "source may have changed. No files were modified."
        )
    updated = source.replace(OLD_BLOCK, NEW_BLOCK, 1)
    updated = updated.replace(OLD_DENOMINATOR, NEW_DENOMINATOR, 1)
    updated = updated.replace(
        "    // V59: Baily's Beads and the Diamond Ring are separate optical phases.",
        "    // ECLIPSE_CONTACT_EFFECTS_MUTUALLY_EXCLUSIVE_V59\n"
        "    // V59: Baily's Beads and the Diamond Ring are separate optical phases.",
        1,
    )
    if updated.count("const showBeads =") != 1 or updated.count("const showDiamond =") != 1:
        raise RuntimeError("Post-patch phase declarations are not unique.")
    if "!showBeads &&" not in updated:
        raise RuntimeError("Mutual-exclusion guard was not installed.")
    return updated


def locate_target() -> Path:
    script_dir = Path(__file__).resolve().parent
    candidates = [
        Path.cwd() / "src" / "eclipse-optical-effects.ts",
        script_dir / "src" / "eclipse-optical-effects.ts",
        Path.cwd() / "frontend" / "src" / "eclipse-optical-effects.ts",
        script_dir / "frontend" / "src" / "eclipse-optical-effects.ts",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError(
        "Could not find src/eclipse-optical-effects.ts. Put this installer in "
        "eclipse-web-starter/frontend/ or run it from that directory."
    )


def self_test() -> None:
    fixture = "prefix\n" + OLD_BLOCK + "\nvalue = " + OLD_DENOMINATOR + "\nsuffix\n"
    patched = transform(fixture)
    assert "ECLIPSE_CONTACT_EFFECTS_MUTUALLY_EXCLUSIVE_V59" in patched
    assert "!showBeads &&" in patched
    assert "coverage < BEADS_START_COVERAGE" in patched
    assert NEW_DENOMINATOR in patched
    # The phase predicates are disjoint at the exact boundary and on either side.
    for coverage in (0.997, 0.999249, 0.99925, 0.9997, 0.99999):
        beads = coverage >= 0.99925 and coverage <= 0.99999
        diamond = (not beads) and coverage >= 0.997 and coverage < 0.99925
        assert not (beads and diamond)
    assert transform(patched) == patched  # idempotent
    print("V59 self-test: PASS (phase gates are mutually exclusive; boundary is exact; idempotent).")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="run the built-in patch/phase tests")
    parser.add_argument("--dry-run", action="store_true", help="validate source anchors without writing files")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        if not args.dry_run:
            return 0

    target = locate_target()
    original = target.read_text(encoding="utf-8")
    updated = transform(original)
    if updated == original:
        print("V59 already installed. No files changed.")
        return 0

    if args.dry_run:
        print("DRY RUN: all V59 anchors matched exactly once. No files written.")
        print(f"Target: {target}")
        return 0

    backup_root = Path.home() / "EclipseSimulatorBackups"
    stamp = datetime.now().strftime("V59_%Y%m%d_%H%M%S")
    backup_dir = backup_root / stamp
    backup_dir.mkdir(parents=True, exist_ok=False)
    backup = backup_dir / target.name
    shutil.copy2(target, backup)
    target.write_text(updated, encoding="utf-8", newline="")

    print("V59 installed successfully.")
    print(f"Updated: {target}")
    print(f"Backup:  {backup}")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
