#!/usr/bin/env python3
"""Install a browser-appropriate Exit Application flow in the Eclipse Simulator web UI.

Run from eclipse-web-starter/frontend:
    python3 add_simulator_exit_menu_v1.py

The installer modifies only src/App.tsx and src/simulator-menus.css and creates
(timestamped) backups before writing either file. It does not attempt to modify
GitHub. A website cannot reliably close a tab that was not opened by script, so
the exit screen offers a close-tab attempt plus a safe return-to-simulator path.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import sys

APP_MARKER = "// SIMULATOR_EXIT_MENU_V1"
CSS_MARKER = "/* SIMULATOR_EXIT_MENU_V1 */"


def replace_once(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"Anchor mismatch for {description}: expected exactly 1 match, found {count}. "
            "No files have been changed."
        )
    return source.replace(old, new, 1)


def replace_once_inside_step_drone(source: str, old: str, new: str) -> str:
    """Patch only the stepDrone function, not another loop with the same lines."""
    function_anchor = "const stepDrone = () => {"
    function_count = source.count(function_anchor)
    if function_count != 1:
        raise RuntimeError(
            "Anchor mismatch for stepDrone function: expected exactly 1 match, "
            f"found {function_count}. No files have been changed."
        )

    start = source.index(function_anchor)
    # The current component closes stepDrone with this indentation. Search from
    # the function start so identical checks elsewhere in App.tsx are ignored.
    closing_anchor = "\n      };"
    end = source.find(closing_anchor, start)
    if end < 0:
        raise RuntimeError(
            "Could not locate the end of stepDrone. No files have been changed."
        )

    function_body = source[start:end]
    count = function_body.count(old)
    if count != 1:
        raise RuntimeError(
            "Anchor mismatch inside stepDrone: expected exactly 1 match, "
            f"found {count}. No files have been changed."
        )
    patched_body = function_body.replace(old, new, 1)
    return source[:start] + patched_body + source[end:]


def main() -> int:
    frontend = Path.cwd()
    app_path = frontend / "src" / "App.tsx"
    css_path = frontend / "src" / "simulator-menus.css"
    if not app_path.is_file() or not css_path.is_file():
        print("ERROR: Run this script from eclipse-web-starter/frontend (src/App.tsx and src/simulator-menus.css must exist).")
        return 2

    app = app_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")

    if APP_MARKER in app or CSS_MARKER in css:
        if APP_MARKER in app and CSS_MARKER in css:
            print("Exit menu V1 is already installed. No changes made.")
            return 0
        print("ERROR: A partial Exit menu V1 installation marker was found. Restore the matching backup before retrying.")
        return 3

    # Verify this is the expected current project, including its existing menu entry.
    required_app_tokens = [
        "const videoExportTimelapseLockRef = useRef(false);",
        "const [mainMenuOpen, setMainMenuOpen] = useState(false);",
        "const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {",
        "if (entry.id === 'exit') {\n      setMapNotice('Close this browser tab to exit the web application.');\n      return;\n    }",
        "const stepDrone = () => {\n        const timestamp = performance.now();\n        const current = activeViewer();\n        const state = droneStateRef.current;\n        if (!current || !state) return;",
        "      {mainMenuOpen && (",
        "    </main>\n  );\n}",
        "{ id: 'exit', label: 'Exit Application', icon: '↪' },",
    ]
    for token in required_app_tokens:
        if token not in app:
            print(f"ERROR: The current App.tsx does not contain a required project anchor: {token[:90]!r}")
            print("No files have been changed. Update the source or use a compatible repository revision.")
            return 4
    if ".main-menu-panel" not in css:
        print("ERROR: simulator-menus.css is not the expected simulator stylesheet. No files have been changed.")
        return 5

    patched_app = app

    patched_app = replace_once(
        patched_app,
        "  const videoExportTimelapseLockRef = useRef(false);\n",
        "  const videoExportTimelapseLockRef = useRef(false);\n"
        "  // SIMULATOR_EXIT_MENU_V1 · freeze the simulation while the exit screen is active.\n"
        "  const exitScreenOpenRef = useRef(false);\n"
        "  const exitClockSnapshotRef = useRef<{ multiplier: number; shouldAnimate: boolean } | null>(null);\n",
        "exit lifecycle refs",
    )

    patched_app = replace_once(
        patched_app,
        "  const [mainMenuOpen, setMainMenuOpen] = useState(false);\n",
        "  const [mainMenuOpen, setMainMenuOpen] = useState(false);\n"
        "  // SIMULATOR_EXIT_MENU_V1\n"
        "  const [exitDialogOpen, setExitDialogOpen] = useState(false);\n"
        "  const [exitScreenOpen, setExitScreenOpen] = useState(false);\n"
        "  const [exitCloseNotice, setExitCloseNotice] = useState('');\n",
        "exit dialog state",
    )

    callback_block = r'''  // SIMULATOR_EXIT_MENU_V1
  const requestExitApplication = useCallback(() => {
    setMainMenuOpen(false);
    setExitCloseNotice('');
    setExitDialogOpen(true);
  }, []);

  const confirmExitApplication = useCallback(() => {
    const currentViewer = viewerRef.current;
    if (currentViewer && !currentViewer.isDestroyed()) {
      exitClockSnapshotRef.current = {
        multiplier: currentViewer.clock.multiplier,
        shouldAnimate: currentViewer.clock.shouldAnimate,
      };
      currentViewer.clock.multiplier = 0;
      currentViewer.clock.shouldAnimate = false;
      currentViewer.scene.requestRender();
    }

    // Stop physical movement/input but keep the observation state available for Return.
    const state = droneStateRef.current;
    if (state) {
      state.velocityEast = 0;
      state.velocityNorth = 0;
      state.velocityUp = 0;
    }
    droneKeysRef.current.clear();
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;
    clockPlayingRef.current = false;
    setPlaying(false);
    setTimeDirection('pause');

    // Do not leave an in-progress capture running behind the exit screen.
    if (videoExportSessionRef.current) videoExportStopRef.current?.(false);

    exitScreenOpenRef.current = true;
    setExitDialogOpen(false);
    setExitScreenOpen(true);
    setMainMenuOpen(false);
  }, []);

  const returnToSimulator = useCallback(() => {
    exitScreenOpenRef.current = false;
    droneKeysRef.current.clear();
    dronePointerRef.current.active = false;
    dronePointerRef.current.dx = 0;
    dronePointerRef.current.dy = 0;

    const currentViewer = viewerRef.current;
    const previousClock = exitClockSnapshotRef.current;
    if (currentViewer && !currentViewer.isDestroyed() && previousClock) {
      currentViewer.clock.multiplier = previousClock.multiplier;
      currentViewer.clock.shouldAnimate = previousClock.shouldAnimate;
      const resumed = previousClock.shouldAnimate && previousClock.multiplier !== 0;
      clockPlayingRef.current = resumed;
      setPlaying(resumed);
      setTimeDirection(resumed
        ? (previousClock.multiplier < 0 ? 'reverse' : 'forward')
        : 'pause');
      currentViewer.scene.requestRender();
    }
    exitClockSnapshotRef.current = null;
    setExitScreenOpen(false);
    setExitCloseNotice('');
  }, []);

  const tryCloseBrowserTab = useCallback(() => {
    try {
      // Browsers allow this only when the current tab/window was script-opened.
      window.close();
    } catch (closeError) {
      console.debug('[Exit] Browser prevented automatic tab closing.', closeError);
    }
    setExitCloseNotice('Browserul nu a permis închiderea automată a acestei file. O poți închide manual din bara browserului.');
  }, []);

'''
    patched_app = replace_once(
        patched_app,
        "  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {\n",
        callback_block + "  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {\n",
        "exit callbacks",
    )

    patched_app = replace_once(
        patched_app,
        "    if (entry.id === 'exit') {\n      setMapNotice('Close this browser tab to exit the web application.');\n      return;\n    }",
        "    if (entry.id === 'exit') {\n      requestExitApplication();\n      return;\n    }",
        "Exit menu action",
    )
    # Add callback to the existing useCallback dependency list.
    patched_app = replace_once(
        patched_app,
        "  }, [openTimeControl, openOptics, openVideoExport, loadEclipsePathForCurrentTime]);\n",
        "  }, [openTimeControl, openOptics, openVideoExport, loadEclipsePathForCurrentTime, requestExitApplication]);\n",
        "main menu callback dependencies",
    )

    patched_app = replace_once_inside_step_drone(
        patched_app,
        "        const state = droneStateRef.current;\n        if (!current || !state) return;\n",
        "        const state = droneStateRef.current;\n        if (!current || !state) return;\n"
        "        // Keep frame timing current while the exit view is shown; prevent hidden simulation drift.\n"
        "        if (exitScreenOpenRef.current) {\n"
        "          lastDroneFrameTimestamp = timestamp;\n"
        "          return;\n"
        "        }\n",
    )

    exit_ui = r'''      {/* SIMULATOR_EXIT_MENU_V1 */}
      {exitDialogOpen && (
        <div className="simulator-exit-backdrop">
          <section className="simulator-exit-card" role="dialog" aria-modal="true" aria-labelledby="simulator-exit-title">
            <div className="simulator-exit-mark" aria-hidden="true">↪</div>
            <div className="simulator-exit-kicker">ECLIPSE SIMULATOR · WEB EDITION</div>
            <h2 id="simulator-exit-title">Exit application?</h2>
            <p>The simulation will be paused. You can return to the same observation session if you change your mind.</p>
            <div className="simulator-exit-actions">
              <button type="button" className="simulator-exit-secondary" onClick={() => setExitDialogOpen(false)}>CANCEL</button>
              <button type="button" className="simulator-exit-primary" onClick={confirmExitApplication}>EXIT APPLICATION</button>
            </div>
          </section>
        </div>
      )}

      {exitScreenOpen && (
        <div className="simulator-exit-backdrop simulator-exit-complete">
          <section className="simulator-exit-card" role="dialog" aria-modal="true" aria-labelledby="simulator-exited-title">
            <div className="simulator-exit-mark" aria-hidden="true">☾</div>
            <div className="simulator-exit-kicker">SESSION PAUSED</div>
            <h2 id="simulator-exited-title">You have exited Eclipse Simulator.</h2>
            <p>The simulation has been stopped. Browsers may block websites from closing tabs they did not open. You can try closing this tab or return to the simulator.</p>
            {exitCloseNotice && <p className="simulator-exit-notice" role="status">{exitCloseNotice}</p>}
            <div className="simulator-exit-actions simulator-exit-actions-stacked">
              <button type="button" className="simulator-exit-primary" onClick={tryCloseBrowserTab}>CLOSE BROWSER TAB</button>
              <button type="button" className="simulator-exit-secondary" onClick={returnToSimulator}>RETURN TO SIMULATOR</button>
            </div>
          </section>
        </div>
      )}

'''
    patched_app = replace_once(
        patched_app,
        "    </main>\n  );\n}\n",
        exit_ui + "    </main>\n  );\n}\n",
        "exit dialog and exit screen JSX",
    )

    css_block = r'''

/* SIMULATOR_EXIT_MENU_V1 · confirmation, paused exit screen and browser-tab fallback. */
.simulator-exit-backdrop {
  position: absolute;
  inset: 0;
  z-index: 10000;
  display: grid;
  place-items: center;
  padding: 22px;
  background: radial-gradient(ellipse at 50% 35%, rgba(19, 53, 78, .68), rgba(3, 8, 17, .94) 72%);
  backdrop-filter: blur(9px);
  -webkit-backdrop-filter: blur(9px);
}
.simulator-exit-card {
  width: min(460px, 100%);
  padding: 30px 30px 25px;
  border: 1px solid rgba(133, 190, 218, .38);
  border-radius: 8px;
  background: linear-gradient(155deg, rgba(20, 38, 56, .98), rgba(9, 17, 29, .99));
  color: #edf6fc;
  box-shadow: 0 24px 80px rgba(0, 0, 0, .62), inset 0 1px 0 rgba(255,255,255,.07);
  text-align: center;
  font-family: 'DM Sans', sans-serif;
}
.simulator-exit-mark {
  display: grid;
  place-items: center;
  width: 58px;
  height: 58px;
  margin: 0 auto 17px;
  border: 1px solid rgba(112, 213, 221, .45);
  border-radius: 50%;
  background: rgba(57, 121, 145, .16);
  color: #8de5e7;
  font: 32px/1 Arial, sans-serif;
  box-shadow: 0 0 28px rgba(65, 195, 207, .12);
}
.simulator-exit-kicker {
  color: #80cbd4;
  font: 800 9px/1.4 var(--mono, monospace);
  letter-spacing: .19em;
}
.simulator-exit-card h2 {
  margin: 10px 0 11px;
  color: #f5fbff;
  font: 800 clamp(21px, 4vw, 27px)/1.15 'Space Grotesk', 'DM Sans', sans-serif;
}
.simulator-exit-card p {
  margin: 0 auto;
  max-width: 370px;
  color: #a9bfce;
  font: 13px/1.65 'DM Sans', sans-serif;
}
.simulator-exit-actions {
  display: flex;
  justify-content: center;
  gap: 10px;
  margin-top: 25px;
}
.simulator-exit-actions button {
  min-height: 42px;
  padding: 0 16px;
  border: 1px solid transparent;
  border-radius: 4px;
  font: 800 10px/1 'DM Sans', sans-serif;
  letter-spacing: .08em;
  cursor: pointer;
  transition: background .12s ease, border-color .12s ease, transform .12s ease;
}
.simulator-exit-actions button:hover { transform: translateY(-1px); }
.simulator-exit-primary {
  background: #a72d36;
  border-color: #e36a71 !important;
  color: #fff;
}
.simulator-exit-primary:hover { background: #c63a44; }
.simulator-exit-secondary {
  background: rgba(104, 132, 153, .16);
  border-color: rgba(175, 202, 220, .35) !important;
  color: #d7e6ef;
}
.simulator-exit-secondary:hover { background: rgba(104, 147, 173, .28); }
.simulator-exit-actions-stacked { flex-direction: column; }
.simulator-exit-actions-stacked button { width: 100%; }
.simulator-exit-notice {
  margin-top: 15px !important;
  padding: 10px 12px;
  border: 1px solid rgba(235, 184, 107, .35);
  border-radius: 4px;
  background: rgba(126, 79, 24, .16);
  color: #f1d2a4 !important;
  font-size: 11px !important;
}
@media (max-width: 520px) {
  .simulator-exit-card { padding: 24px 18px 20px; }
  .simulator-exit-actions:not(.simulator-exit-actions-stacked) { flex-direction: column-reverse; }
  .simulator-exit-actions:not(.simulator-exit-actions-stacked) button { width: 100%; }
}
'''
    patched_css = css.rstrip() + "\n" + CSS_MARKER + css_block + "\n"

    # Final sanity checks before creating any backup or writing.
    checks = {
        "single exit action": patched_app.count("requestExitApplication();") == 1,
        "confirmation view": patched_app.count("simulator-exit-title") >= 2,
        "exit screen view": patched_app.count("You have exited Eclipse Simulator.") == 1,
        "frame freeze guard": patched_app.count("if (exitScreenOpenRef.current)") == 1,
        "dependency updated": "loadEclipsePathForCurrentTime, requestExitApplication" in patched_app,
        "style marker": patched_css.count(CSS_MARKER) == 1,
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        print("ERROR: Internal patch validation failed: " + ", ".join(failed))
        print("No files have been changed.")
        return 6

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    app_backup = app_path.with_name(f"App.tsx.backup_exit_v1_{stamp}")
    css_backup = css_path.with_name(f"simulator-menus.css.backup_exit_v1_{stamp}")
    app_backup.write_text(app, encoding="utf-8")
    try:
        css_backup.write_text(css, encoding="utf-8")
    except Exception:
        app_backup.unlink(missing_ok=True)
        raise

    try:
        app_path.write_text(patched_app, encoding="utf-8")
        css_path.write_text(patched_css, encoding="utf-8")
    except Exception as error:
        # Restore both original files if either write fails.
        app_path.write_text(app, encoding="utf-8")
        css_path.write_text(css, encoding="utf-8")
        print(f"ERROR: Could not write patch; original files were restored: {error}")
        return 7

    print("SUCCESS: Exit Application flow installed.")
    print(f"Backup: {app_backup.name}")
    print(f"Backup: {css_backup.name}")
    print("Changed files: src/App.tsx, src/simulator-menus.css")
    print("Behaviour: Exit menu -> confirmation -> pause simulation -> exit screen.")
    print("The exit screen offers CLOSE BROWSER TAB (browser may block it) and RETURN TO SIMULATOR.")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(10)
