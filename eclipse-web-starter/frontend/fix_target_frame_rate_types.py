#!/usr/bin/env python3
"""Fix Cesium targetFrameRate TypeScript typing in the settings patch.

Run from the frontend directory:
    python3 fix_target_frame_rate_types.py

Or place this script in the frontend directory and run it there.
The runtime behavior is preserved: 0 means browser-managed requestAnimationFrame.
"""

from pathlib import Path
import sys

def find_app_file() -> Path | None:
    candidates = (
        Path.cwd() / "src" / "App.tsx",
        Path(__file__).resolve().parent / "src" / "App.tsx",
    )
    return next((candidate for candidate in candidates if candidate.is_file()), None)

REPLACEMENTS = (
    (
        "      viewer.targetFrameRate = startupSettings.fpsLimit === 0 ? undefined : startupSettings.fpsLimit;",
        "      // Cesium uses undefined to let the browser choose the requestAnimationFrame rate.\n"
        "      (viewer as unknown as { targetFrameRate: number | undefined }).targetFrameRate =\n"
        "        startupSettings.fpsLimit === 0 ? undefined : startupSettings.fpsLimit;",
    ),
    (
        "      active.targetFrameRate = next.fpsLimit === 0 ? undefined : next.fpsLimit;",
        "      // Cesium uses undefined to let the browser choose the requestAnimationFrame rate.\n"
        "      (active as unknown as { targetFrameRate: number | undefined }).targetFrameRate =\n"
        "        next.fpsLimit === 0 ? undefined : next.fpsLimit;",
    ),
)


def main() -> int:
    app_file = find_app_file()
    if app_file is None:
        print("ERROR: Nu gasesc src/App.tsx. Ruleaza scriptul din radacina frontend-ului (langa package.json).")
        return 1

    source = app_file.read_text(encoding="utf-8")
    updated = source
    changed = 0

    for old, new in REPLACEMENTS:
        count = updated.count(old)
        if count == 1:
            updated = updated.replace(old, new, 1)
            changed += 1
        elif count == 0 and new in updated:
            continue  # already fixed; safe to run again
        else:
            print("ERROR: Structura App.tsx nu corespunde patch-ului asteptat.")
            print(f"Secventa veche gasita de {count} ori; nu am modificat fisierul.")
            return 1

    if changed:
        backup = app_file.with_suffix(".tsx.before-fps-type-fix.bak")
        if not backup.exists():
            backup.write_text(source, encoding="utf-8")
        app_file.write_text(updated, encoding="utf-8")
        print(f"OK: Am corectat ambele atribuiri in {app_file}.")
        print(f"Backup: {backup}")
    else:
        print("OK: Ambele atribuiri sunt deja corectate. Nu am schimbat nimic.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
