#!/usr/bin/env python3
"""Update the installed Eclipse Simulator Exit flow.

Run from eclipse-web-starter/frontend:
    python3 add_simulator_exit_menu_v1_2.py

Changes only src/App.tsx and creates a timestamped backup. The existing
confirmation dialog remains; YES now attempts window.close() immediately.
If the browser blocks script-driven closing, the existing fallback exit screen
appears with manual tab-closing instructions.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

APP_MARKER = "// SIMULATOR_EXIT_MENU_V1"
PATCH_MARKER = "// SIMULATOR_EXIT_MENU_V1_2"


def replace_exactly_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(
            f"Anchor mismatch for {label}: expected exactly 1 match, found {count}. "
            "No files have been changed."
        )
    return text.replace(old, new, 1)


def main() -> int:
    app_path = Path.cwd() / "src" / "App.tsx"
    if not app_path.is_file():
        print("ERROR: Run this script from eclipse-web-starter/frontend (src/App.tsx was not found).")
        return 2

    app = app_path.read_text(encoding="utf-8")
    if PATCH_MARKER in app:
        print("Exit flow V1.2 is already installed. No changes made.")
        return 0
    if APP_MARKER not in app:
        print("ERROR: Exit menu V1 was not found. Install the compatible Exit menu patch first.")
        return 3

    callback_start_token = "  const confirmExitApplication = useCallback(() => {"
    callback_end_token = "\n\n  const returnToSimulator = useCallback(() => {"
    if app.count(callback_start_token) != 1:
        print("ERROR: Could not identify confirmExitApplication exactly once. No files have been changed.")
        return 4
    start = app.index(callback_start_token)
    end = app.find(callback_end_token, start)
    if end < 0:
        print("ERROR: Could not find the end of confirmExitApplication. No files have been changed.")
        return 5

    callback = app[start:end]
    old_tail = (
        "    exitScreenOpenRef.current = true;\n"
        "    setExitDialogOpen(false);\n"
        "    setExitScreenOpen(true);\n"
        "    setMainMenuOpen(false);\n"
        "  }, []);"
    )
    new_tail = (
        "    exitScreenOpenRef.current = true;\n"
        "    setExitDialogOpen(false);\n"
        "    setMainMenuOpen(false);\n\n"
        "    // SIMULATOR_EXIT_MENU_V1_2: try to close the current tab as soon as the user confirms.\n"
        "    // Browsers usually block this when the user opened the URL manually.\n"
        "    try {\n"
        "      window.close();\n"
        "    } catch (closeError) {\n"
        "      console.debug('[Exit] Browser prevented automatic tab closing.', closeError);\n"
        "    }\n"
        "    window.setTimeout(() => {\n"
        "      if (!window.closed) {\n"
        "        setExitCloseNotice('Browserul a blocat închiderea automată a filei. O poți închide manual din bara browserului.');\n"
        "        setExitScreenOpen(true);\n"
        "      }\n"
        "    }, 250);\n"
        "  }, []);"
    )
    callback = replace_exactly_once(callback, old_tail, new_tail, "confirmExitApplication close attempt")
    patched = app[:start] + callback + app[end:]

    # Make the custom confirmation read exactly like the requested prompt.
    patched = replace_exactly_once(
        patched,
        "<h2 id=\"simulator-exit-title\">Exit application?</h2>",
        "<h2 id=\"simulator-exit-title\">Do you want to exit?</h2>",
        "confirmation dialog title",
    )
    patched = replace_exactly_once(
        patched,
        "<p>The simulation will be paused. You can return to the same observation session if you change your mind.</p>",
        "<p>Are you sure you want to close Eclipse Simulator? The simulation will be paused.</p>",
        "confirmation dialog message",
    )
    patched = replace_exactly_once(
        patched,
        ">EXIT APPLICATION</button>",
        ">YES, EXIT</button>",
        "confirmation button label",
    )

    # Validate that the intended behavior is present before writing anything.
    validations = {
        "v1.2 close-attempt marker": PATCH_MARKER in patched,
        "immediate close attempt": "      window.close();" in patched,
        "blocked-close fallback": "setExitScreenOpen(true);" in callback,
        "confirmation title": "Do you want to exit?" in patched,
        "confirmation YES button": ">YES, EXIT</button>" in patched,
    }
    failures = [name for name, ok in validations.items() if not ok]
    if failures:
        print("ERROR: Internal validation failed: " + ", ".join(failures))
        print("No files have been changed.")
        return 6

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = app_path.with_name(f"App.tsx.backup_exit_v1_2_{stamp}")
    backup.write_text(app, encoding="utf-8")
    try:
        app_path.write_text(patched, encoding="utf-8")
    except Exception as exc:
        app_path.write_text(app, encoding="utf-8")
        backup.unlink(missing_ok=True)
        print(f"ERROR: Write failed; original App.tsx restored: {exc}")
        return 7

    print("SUCCESS: Exit confirmation updated to V1.2.")
    print(f"Backup: {backup.name}")
    print("Changed file: src/App.tsx")
    print("Behaviour: Exit -> 'Do you want to exit?' -> YES tries to close this tab immediately.")
    print("If Chrome blocks it, the fallback screen appears. A normal website cannot force-close the whole browser.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(10)
