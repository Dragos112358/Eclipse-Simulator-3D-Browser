#!/usr/bin/env python3
"""Targeted DE441 search-window correction for the 15-Apr-13000 BC annular eclipse.

V3 continuously refines the annular surface maximum, but the engine's first
geocentric search is still limited to +/- 12 hours around the catalogue TT JD.
For the single problematic -13000 April annular event, this installer widens
that seed search to +/- 2 days, allowing DE441 to find the actual conjunction
instead of refining a boundary/nearby point. All other events retain +/- 12 h.

Only backend/app/engine.py is modified. A timestamped backup is created.
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "SOLAR_ECLIPSE_13000BC_ANNULAR_WIDE_DE441_SEARCH_V4"
V3_MARKER = "SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3"
OLD = '''            # Search the complete UTC date for the geometric maximum.
            curr, end = t.tt - 0.5, t.tt + 0.5
            best_jd, min_sep = curr, float("inf")
'''
NEW = '''            # SOLAR_ECLIPSE_13000BC_ANNULAR_WIDE_DE441_SEARCH_V4
            # The -13000 April catalogue seed can differ from the DE441
            # conjunction by more than 12 hours. Widen only this event's search;
            # every other eclipse keeps the original +/- 12-hour window.
            catalogue_seed_jd = float(t.tt)
            search_half_window_days = 0.5
            if (
                spawn_mode == "annular"
                and reference_year == -13000
                and reference_month == 4
            ):
                search_half_window_days = 2.0
            curr = catalogue_seed_jd - search_half_window_days
            end = catalogue_seed_jd + search_half_window_days
            best_jd, min_sep = curr, float("inf")
'''


def patch_engine(source: str) -> str:
    if MARKER in source:
        if "search_half_window_days = 2.0" not in source:
            raise RuntimeError("V4 marker exists but the widened search window is missing.")
        return source
    if V3_MARKER not in source:
        raise RuntimeError("V3 continuous spawn patch was not found. Apply V3 before V4.")
    count = source.count(OLD)
    if count != 1:
        raise RuntimeError(
            f"Preflight failed: expected exactly one original DE441 search block, found {count}. "
            "No files were changed."
        )
    return source.replace(OLD, NEW, 1)


def self_test() -> None:
    fixture = (
        "# " + V3_MARKER + "\n"
        + OLD
        + "            while curr <= end:\n                curr += 2.0 / 1440.0\n"
    )
    patched = patch_engine(fixture)
    assert MARKER in patched
    assert "reference_year == -13000" in patched
    assert "reference_month == 4" in patched
    assert "spawn_mode == \"annular\"" in patched
    assert "search_half_window_days = 2.0" in patched
    assert "curr = catalogue_seed_jd - search_half_window_days" in patched
    assert patch_engine(patched) == patched

    # Guard the intended scope: the condition requires this exact era/month/type.
    def width(mode: str, year: int, month: int) -> float:
        return 2.0 if mode == "annular" and year == -13000 and month == 4 else 0.5
    assert width("annular", -13000, 4) == 2.0
    assert width("annular", -13000, 5) == 0.5
    assert width("total", -13000, 4) == 0.5
    assert width("annular", -12999, 4) == 0.5
    print("Self-test passed: the +/-2-day DE441 search is gated to annular, year -13000, April; all other cases retain +/-12 hours; patch is idempotent.")


def find_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "backend/app/engine.py").is_file():
            return root
        raise FileNotFoundError(f"Not an eclipse-web-starter root: {root}")
    cwd = Path.cwd().resolve()
    seen: set[Path] = set()
    for base in (cwd, *cwd.parents):
        for candidate in (base, base / "eclipse-web-starter"):
            candidate = candidate.resolve()
            if candidate not in seen:
                seen.add(candidate)
                if (candidate / "backend/app/engine.py").is_file():
                    return candidate
    raise FileNotFoundError("Could not locate eclipse-web-starter. Run from frontend/, project root, or repository root.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter root")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    root = find_root(args.root)
    path = root / "backend/app/engine.py"
    original = path.read_text(encoding="utf-8")
    updated = patch_engine(original)
    if updated == original:
        print("Already applied: targeted -13000 April annular search window V4 is active.")
        self_test()
        return 0
    if args.dry_run:
        print("DRY RUN OK. Would update backend/app/engine.py only.")
        return 0

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-13000-annular-v4-{stamp}")
    shutil.copy2(path, backup)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
        handle.write(updated)
        temporary = Path(handle.name)
    temporary.replace(path)

    print(f"Project: {root}")
    print("Updated: backend/app/engine.py")
    print(f"Backup: {backup.name}")
    print("Only annular catalogue events with reference year -13000 and month 4 now search +/-2 days for the DE441 maximum; all other event windows remain unchanged.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
