#!/usr/bin/env python3
"""Reconnect the existing Location Placement menu item to its existing React UI.

Run from the frontend folder:
    python3 fix_location_placement_menu.py

This intentionally changes only src/App.tsx. It does not recreate or modify the
LocationPlacement component or its map implementation.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import os
import shutil
import sys

ROOT = Path(__file__).resolve().parent
APP = ROOT / "src" / "App.tsx"

HANDLER = "const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {"
CATALOG_BRANCH = "    if (entry.id === 'catalog') {"
TIME_BRANCH = "    if (entry.id === 'time') {"
FALLBACK = "setMapNotice(`${entry.label} is listed in the original simulator menu. Its dedicated web controls have not been ported yet.`);"

LOCATION_BRANCH = """    // LOCATION_PLACEMENT_MENU_FIX_V1
    // Reuse the already implemented LocationPlacement component and handler.
    if (entry.id === 'location') {
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocalCircumstancesOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setSettingsOpen(false);
      setSettingsLocationPickerOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      setLocationPlacementOpen(true);
      setMapNotice('');
      return;
    }

"""


def fail(message: str) -> None:
    print(f"ERROR: {message}")
    print("Nu am modificat niciun fisier.")
    raise SystemExit(1)


def main() -> None:
    if not APP.is_file():
        fail(f"Nu gasesc {APP}. Pune scriptul direct in eclipse-web-starter/frontend si ruleaza-l de acolo.")

    try:
        source = APP.read_text(encoding="utf-8")
    except OSError as exc:
        fail(f"Nu pot citi App.tsx: {exc}")

    # Verify the existing implementation is actually present before touching the menu.
    required = {
        "main menu handler": HANDLER,
        "catalog branch": CATALOG_BRANCH,
        "time branch": TIME_BRANCH,
        "existing LocationPlacement state": "const [locationPlacementOpen, setLocationPlacementOpen] = useState(false);",
        "existing LocationPlacement component": "{locationPlacementOpen && (",
        "existing location apply handler": "onApply={handleApplyLocationPlacement}",
        "existing LocationPlacement import": "import { LocationPlacement } from './components/location-placement/LocationPlacement';",
        "generic fallback": FALLBACK,
    }
    for label, marker in required.items():
        count = source.count(marker)
        if count != 1:
            fail(f"Nu gasesc unic '{label}' (aparitii: {count}). App.tsx pare sa aiba o alta versiune; nu aplic un patch riscant.")

    if "// LOCATION_PLACEMENT_MENU_FIX_V1" in source or "if (entry.id === 'location')" in source:
        print("OK: intrarea Location Placement este deja conectata in meniul principal.")
        print("Nu este nevoie de modificari.")
        return

    # Insert exactly once, in the main-menu handler, before the first menu route.
    handler_start = source.index(HANDLER)
    catalog_index = source.index(CATALOG_BRANCH, handler_start)
    time_index = source.index(TIME_BRANCH, handler_start)
    if not (handler_start < catalog_index < time_index):
        fail("Structura handlerului meniului nu este cea asteptata; nu aplic patch-ul.")

    updated = source[:catalog_index] + LOCATION_BRANCH + source[catalog_index:]

    # Defensive post-write validation, before creating the backup or writing.
    if updated.count("// LOCATION_PLACEMENT_MENU_FIX_V1") != 1:
        fail("Validarea interna a patch-ului a esuat.")
    if updated.count("if (entry.id === 'location')") != 1:
        fail("Validarea interna a ramurii Location Placement a esuat.")
    if updated.count(FALLBACK) != 1:
        fail("Mesajul generic de fallback a fost modificat neasteptat.")

    backup_dir = APP.parent / ".location-menu-fix-backups"
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = backup_dir / f"App.tsx.{stamp}.bak"
        shutil.copy2(APP, backup)

        temp = APP.with_suffix(".tsx.location-fix.tmp")
        temp.write_text(updated, encoding="utf-8", newline="\n")
        os.replace(temp, APP)
    except OSError as exc:
        try:
            temp_path = APP.with_suffix(".tsx.location-fix.tmp")
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass
        fail(f"Nu am putut salva patch-ul: {exc}")

    # Re-read the actual target to confirm the installed route and original component remain.
    installed = APP.read_text(encoding="utf-8")
    checks = [
        "// LOCATION_PLACEMENT_MENU_FIX_V1",
        "if (entry.id === 'location')",
        "setLocationPlacementOpen(true);",
        "{locationPlacementOpen && (",
        "onApply={handleApplyLocationPlacement}",
    ]
    if not all(token in installed for token in checks):
        try:
            shutil.copy2(backup, APP)
        except OSError:
            pass
        fail("Verificarea dupa scriere a esuat. Am incercat restaurarea backup-ului.")

    print("SUCCES: Location Placement este reconectat in meniul principal.")
    print(f"Fisier modificat: {APP}")
    print(f"Backup: {backup}")
    print("Componenta LocationPlacement si handleApplyLocationPlacement au fost pastrate; nu au fost rescrise.")
    print("Ruleaza acum: npm run build")


if __name__ == "__main__":
    main()
