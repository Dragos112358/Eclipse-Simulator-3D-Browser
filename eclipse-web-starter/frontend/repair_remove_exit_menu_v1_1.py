#!/usr/bin/env python3
"""Recover App.tsx from the pre-removal backup and hide Exit Application safely.

Run from eclipse-web-starter/frontend:
    python3 repair_remove_exit_menu_v1_1.py

The previous removal patch appears to have left App.tsx syntactically incomplete.
This recovery script restores the latest known pre-removal App.tsx backup, then
removes only the Exit menu entry. Keeping the now-unreachable Exit handlers and
JSX in place avoids risky text-based deletion of nested TSX expressions.
A fresh backup of the current (possibly broken) App.tsx is created first.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

MENU_LINE = "  { id: 'exit', label: 'Exit Application', icon: '↪' },\n"


def main() -> int:
    root = Path.cwd()
    src = root / "src"
    app_path = src / "App.tsx"
    css_path = src / "simulator-menus.css"
    if not app_path.is_file():
        print("ERROR: src/App.tsx not found. Run this script from eclipse-web-starter/frontend.")
        return 2

    # Prefer the exact backup made by remove_simulator_exit_menu_v1.py.
    candidates = list(src.glob("App.tsx.backup_remove_exit_*"))
    # Fall back to the known good backups made by the Exit installers.
    if not candidates:
        candidates = list(src.glob("App.tsx.backup_exit_v1_2_*"))
    if not candidates:
        candidates = list(src.glob("App.tsx.backup_exit_v1_*"))
    if not candidates:
        print("ERROR: No pre-removal App.tsx backup was found.")
        print("Do not edit App.tsx manually; send me the file and I will prepare a targeted repair.")
        return 3

    # Timestamp suffixes are sortable; mtime is a fallback for unusual filesystems.
    source_backup = max(candidates, key=lambda p: (p.name, p.stat().st_mtime))
    restored_source = source_backup.read_text(encoding="utf-8")
    count = restored_source.count(MENU_LINE)
    if count != 1:
        print(f"ERROR: The selected backup does not contain exactly one known Exit menu entry (found {count}).")
        print(f"Backup checked: {source_backup.name}")
        print("No files have been changed.")
        return 4
    if "const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {" not in restored_source:
        print("ERROR: The selected backup is not a recognized App.tsx source. No files have been changed.")
        return 5
    if "\n    </main>\n  );\n}" not in restored_source:
        print("ERROR: The selected backup does not have the expected complete TSX ending. No files have been changed.")
        return 6

    # Remove only the menu option from the restored known-good TSX. The related
    # handlers/render branch remain unreachable, avoiding fragile JSX surgery.
    updated_app = restored_source.replace(MENU_LINE, "", 1)
    if MENU_LINE in updated_app:
        print("ERROR: Exit menu entry removal validation failed. No files have been changed.")
        return 7

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    current_app = app_path.read_text(encoding="utf-8")
    recovery_backup = app_path.with_name(f"App.tsx.backup_exit_recovery_{stamp}")
    try:
        recovery_backup.write_text(current_app, encoding="utf-8")
        app_path.write_text(updated_app, encoding="utf-8")
    except Exception as exc:
        try:
            app_path.write_text(current_app, encoding="utf-8")
        except Exception:
            pass
        recovery_backup.unlink(missing_ok=True)
        print(f"ERROR: Could not write repaired App.tsx; original current file restored: {exc}")
        return 8

    print("SUCCESS: App.tsx restored from a known pre-removal backup; Exit Application removed from the menu.")
    print(f"Restored source: {source_backup.name}")
    print(f"Safety backup of previous App.tsx: {recovery_backup.name}")
    print("Note: The old Exit implementation is now unreachable from the main menu; no other simulator features were changed.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(10)
