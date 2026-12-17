#!/usr/bin/env python3
"""Remove the Exit Application menu item and its custom exit UI from the browser app.

Run from eclipse-web-starter/frontend:
    python3 remove_simulator_exit_menu_v1.py

Only src/App.tsx and src/simulator-menus.css are changed. Timestamped backups
are created before writing. Supports both the original unpatched state and
previous V1/V1.2 exit patches.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import sys

APP_MARKER = "// SIMULATOR_EXIT_MENU_V1"
CSS_MARKER = "/* SIMULATOR_EXIT_MENU_V1 */"


def require_once(text: str, old: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"Anchor mismatch for {label}: expected 1, found {count}. No files have been changed.")
    return text.replace(old, "", 1)


def remove_callback_block(app: str) -> str:
    start_token = "  // SIMULATOR_EXIT_MENU_V1\n  const requestExitApplication = useCallback(() => {"
    if start_token not in app:
        # Unpatched project has no callbacks to remove.
        if "const requestExitApplication = useCallback" not in app:
            return app
        raise RuntimeError("Found exit callbacks without the expected start marker. No files have been changed.")

    start = app.index(start_token)
    end_token = "\n  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {"
    end = app.find(end_token, start)
    if end < 0:
        raise RuntimeError("Could not locate end of exit callback block. No files have been changed.")
    block = app[start:end]
    expected = [
        "const requestExitApplication = useCallback",
        "const confirmExitApplication = useCallback",
        "const returnToSimulator = useCallback",
        "const tryCloseBrowserTab = useCallback",
    ]
    for token in expected:
        if block.count(token) != 1:
            raise RuntimeError(f"Exit callback block is incomplete ({token}). No files have been changed.")
    return app[:start] + app[end + 1:]


def remove_exit_jsx(app: str) -> str:
    start_token = "      {/* SIMULATOR_EXIT_MENU_V1 */}\n      {exitDialogOpen && ("
    if start_token not in app:
        if "simulator-exit-backdrop" not in app:
            return app
        raise RuntimeError("Found exit UI without its expected marker. No files have been changed.")
    start = app.index(start_token)
    end_token = "\n    </main>\n  );\n}"
    end = app.find(end_token, start)
    if end < 0:
        raise RuntimeError("Could not locate end of exit JSX block. No files have been changed.")
    block = app[start:end]
    if block.count("simulator-exit-backdrop") != 2 or "RETURN TO SIMULATOR" not in block:
        raise RuntimeError("Exit JSX does not match the known installer output. No files have been changed.")
    return app[:start] + app[end:]


def main() -> int:
    root = Path.cwd()
    app_path = root / "src" / "App.tsx"
    css_path = root / "src" / "simulator-menus.css"
    if not app_path.is_file() or not css_path.is_file():
        print("ERROR: Run this script from eclipse-web-starter/frontend (src/App.tsx and src/simulator-menus.css are required).")
        return 2

    app_original = app_path.read_text(encoding="utf-8")
    css_original = css_path.read_text(encoding="utf-8")

    # Build all changes in memory first; no file is touched unless all checks pass.
    app = app_original
    css = css_original

    # Remove the existing menu item, regardless of whether its action is still the old stub or V1.
    menu_line = "  { id: 'exit', label: 'Exit Application', icon: '↪' },\n"
    if menu_line not in app:
        if "label: 'Exit Application'" in app or "id: 'exit'" in app:
            raise RuntimeError("Exit menu entry exists but does not match the known source line. No files have been changed.")
        print("INFO: Exit menu entry is already absent.")
    else:
        app = require_once(app, menu_line, "Exit Application menu entry")

    # Remove the old non-functional stub if this is the original repository state.
    action_stub = "    if (entry.id === 'exit') {\n      setMapNotice('Close this browser tab to exit the web application.');\n      return;\n    }"
    if action_stub in app:
        app = require_once(app, action_stub, "Exit menu stub")

    # If the V1/V1.2 patch is installed, remove its callbacks, action branch, refs/states, JSX and frame-loop guard.
    has_exit_patch = APP_MARKER in app_original or "const requestExitApplication = useCallback" in app_original or "simulator-exit-backdrop" in app_original
    if has_exit_patch:
        app = remove_callback_block(app)

        action_v1 = "    if (entry.id === 'exit') {\n      requestExitApplication();\n      return;\n    }"
        if action_v1 in app:
            app = require_once(app, action_v1, "patched Exit menu action")
            dep_old = "  }, [openTimeControl, openOptics, openVideoExport, loadEclipsePathForCurrentTime, requestExitApplication]);"
            app = require_once(app, dep_old, "Exit callback dependency")

        # Remove state/ref declarations only if present.
        declarations = [
            "  // SIMULATOR_EXIT_MENU_V1 · freeze the simulation while the exit screen is active.\n"
            "  const exitScreenOpenRef = useRef(false);\n"
            "  const exitClockSnapshotRef = useRef<{ multiplier: number; shouldAnimate: boolean } | null>(null);\n",
            "  // SIMULATOR_EXIT_MENU_V1\n"
            "  const [exitDialogOpen, setExitDialogOpen] = useState(false);\n"
            "  const [exitScreenOpen, setExitScreenOpen] = useState(false);\n"
            "  const [exitCloseNotice, setExitCloseNotice] = useState('');\n",
        ]
        for declaration in declarations:
            if declaration in app:
                app = require_once(app, declaration, "exit state/ref declarations")

        # Remove the frame-loop guard from the stepDrone function only.
        guard = (
            "        // Keep frame timing current while the exit view is shown; prevent hidden simulation drift.\n"
            "        if (exitScreenOpenRef.current) {\n"
            "          lastDroneFrameTimestamp = timestamp;\n"
            "          return;\n"
            "        }\n"
        )
        if guard in app:
            app = require_once(app, guard, "exit frame-loop guard")
        elif "exitScreenOpenRef.current" in app:
            raise RuntimeError("Found a non-standard exit frame-loop guard. No files have been changed.")

        app = remove_exit_jsx(app)

    # Remove V1 CSS block if present; if absent leave the stylesheet untouched.
    if CSS_MARKER in css:
        css_start = css.index(CSS_MARKER)
        # The block was appended at EOF by the installer.
        block = css[css_start:]
        if ".simulator-exit-backdrop" not in block or ".simulator-exit-card" not in block:
            raise RuntimeError("Exit CSS marker exists but block contents are unexpected. No files have been changed.")
        css = css[:css_start].rstrip() + "\n"
    elif ".simulator-exit-backdrop" in css:
        raise RuntimeError("Exit CSS exists without its marker. No files have been changed.")

    # Reject leftovers that could indicate partial removal.
    leftovers = [
        token for token in (
            "Exit Application", "exitDialogOpen", "exitScreenOpen", "exitScreenOpenRef",
            "confirmExitApplication", "returnToSimulator", "tryCloseBrowserTab",
            "simulator-exit-backdrop", "SIMULATOR_EXIT_MENU_V1",
        ) if token in app
    ]
    if leftovers:
        raise RuntimeError("Exit-related code remains after removal: " + ", ".join(leftovers) + ". No files have been changed.")
    css_leftovers = [t for t in ("SIMULATOR_EXIT_MENU_V1", ".simulator-exit-backdrop", ".simulator-exit-card") if t in css]
    if css_leftovers:
        raise RuntimeError("Exit styles remain after removal: " + ", ".join(css_leftovers) + ". No files have been changed.")

    changed = []
    if app != app_original:
        changed.append((app_path, app_original, app))
    if css != css_original:
        changed.append((css_path, css_original, css))
    if not changed:
        print("SUCCESS: Exit Application is already completely removed. No files changed.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backups = []
    try:
        for path, original, _ in changed:
            backup = path.with_name(f"{path.name}.backup_remove_exit_{stamp}")
            backup.write_text(original, encoding="utf-8")
            backups.append((path, backup))
        for path, _, updated in changed:
            path.write_text(updated, encoding="utf-8")
    except Exception as exc:
        for path, original, _ in changed:
            try:
                # Restore using the original in-memory content.
                path.write_text(original, encoding="utf-8")
            except Exception:
                pass
        for _, backup in backups:
            backup.unlink(missing_ok=True)
        print(f"ERROR: Write failed; attempted to restore original files: {exc}")
        return 7

    print("SUCCESS: Exit Application completely removed from the browser menu.")
    for path, backup in backups:
        print(f"Backup: {backup.name}")
        print(f"Changed: {path.relative_to(root)}")
    print("The original Unreal Engine desktop repository was not touched.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(10)
