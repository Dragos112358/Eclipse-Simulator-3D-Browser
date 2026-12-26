#!/usr/bin/env python3
"""Repair the duplicate lunar totality-duration property introduced by V57.

This focused hotfix only edits:
  frontend/src/components/eclipse-catalog/types.ts

It preserves the newly added lunar contact-offset fields and keeps exactly one
`totality_duration_minutes` declaration. A backup is made outside the repo.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import shutil
import sys

PROPERTY = "totality_duration_minutes?: number | null;"
CONTACT_FIELDS = ("p1", "u1", "u2", "u3", "u4", "p4")


def transform(source: str) -> tuple[str, bool]:
    lines = source.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.strip() == PROPERTY]
    if len(matches) == 1:
        changed = False
    elif len(matches) == 2:
        # V57 replaced the original comment but left the original property line
        # in place. The two adjacent declarations are identical; remove only
        # the latter, leaving the V57 insertion and the original type contract.
        del lines[matches[1]]
        changed = True
    else:
        raise RuntimeError(
            f"Expected one or two '{PROPERTY}' declarations, found {len(matches)}. "
            "No file was modified. Inspect types.ts before proceeding."
        )

    result = "".join(lines)
    remaining = sum(1 for line in result.splitlines() if line.strip() == PROPERTY)
    if remaining != 1:
        raise RuntimeError("Repair validation failed: expected exactly one totality_duration_minutes declaration.")

    missing = [field for field in CONTACT_FIELDS if not any(
        line.strip().startswith(f"{field}?:") for line in result.splitlines()
    )]
    if missing:
        raise RuntimeError(
            "The lunar contact fields expected from V57 are missing: " + ", ".join(missing) +
            ". No file was modified."
        )
    return result, changed


def locate_types_file(root: Path | None) -> Path:
    candidates: list[Path] = []
    if root is not None:
        candidates.append(root.expanduser().resolve())
    here = Path.cwd().resolve()
    script_dir = Path(__file__).resolve().parent
    candidates.extend([here, here.parent, here.parent.parent, script_dir, script_dir.parent, script_dir.parent.parent])
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        direct = candidate / "src/components/eclipse-catalog/types.ts"
        nested = candidate / "frontend/src/components/eclipse-catalog/types.ts"
        if direct.is_file():
            return direct
        if nested.is_file():
            return nested
    raise FileNotFoundError(
        "Could not locate src/components/eclipse-catalog/types.ts. Run from the frontend "
        "directory or the eclipse-web-starter workspace, or pass --root."
    )


def self_test() -> None:
    fixture = """export type EclipseCatalogEvent = {\n  p1?: number | null;\n  u1?: number | null;\n  u2?: number | null;\n  u3?: number | null;\n  u4?: number | null;\n  p4?: number | null;\n  totality_duration_minutes?: number | null;\n  totality_duration_minutes?: number | null;\n  delta_t_seconds: number;\n};\n"""
    fixed, changed = transform(fixture)
    assert changed
    assert sum(1 for line in fixed.splitlines() if line.strip() == PROPERTY) == 1
    assert all(any(line.strip().startswith(f"{field}?:") for line in fixed.splitlines()) for field in CONTACT_FIELDS)
    fixed_again, changed_again = transform(fixed)
    assert not changed_again and fixed_again == fixed
    print("V58 self-test: PASS (duplicate removed, lunar contact fields preserved, second run is safe).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Repair the V57 duplicate lunar TypeScript property.")
    parser.add_argument("--self-test", action="store_true", help="Test the repair logic without touching project files.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview the target without writing.")
    parser.add_argument("--root", type=Path, help="Frontend directory or eclipse-web-starter workspace root.")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    target = locate_types_file(args.root)
    original = target.read_text(encoding="utf-8")
    repaired, changed = transform(original)

    print(f"Target: {target}")
    if not changed:
        print("Already repaired: exactly one totality_duration_minutes declaration remains. No files changed.")
        return 0
    print("Validation: duplicate declaration found; six lunar contact fields are present.")
    if args.dry_run:
        print("DRY RUN: types.ts would be updated. No files written.")
        return 0

    backup_root = Path.home() / "EclipseSimulatorBackups"
    stamp = datetime.now().strftime("V58_%Y%m%d_%H%M%S")
    backup_dir = backup_root / stamp
    backup_dir.mkdir(parents=True, exist_ok=False)
    backup_path = backup_dir / "types.ts"
    shutil.copy2(target, backup_path)

    target.write_text(repaired, encoding="utf-8", newline="")
    # Read-after-write verification; if it fails, restore the backup immediately.
    try:
        written = target.read_text(encoding="utf-8")
        transform(written)
        if sum(1 for line in written.splitlines() if line.strip() == PROPERTY) != 1:
            raise RuntimeError("Post-write validation found a duplicate declaration.")
    except Exception:
        shutil.copy2(backup_path, target)
        raise

    print("V58 repair applied successfully.")
    print(f"Backup: {backup_path}")
    print("Next: cd frontend && npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
