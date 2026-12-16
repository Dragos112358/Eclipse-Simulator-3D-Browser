#!/usr/bin/env python3
"""Install the six-camera menu in the Eclipse Simulator frontend.

Designed for Linux/WSL. Run from frontend with:
    python3 Install-CameraPerspectives.py

Or specify the frontend directory:
    python3 Install-CameraPerspectives.py --frontend /path/to/frontend

Restore the newest automatic backup:
    python3 Install-CameraPerspectives.py --restore
"""
from __future__ import annotations

import argparse
import codecs
import datetime as _dt
import re
import shutil
import sys
from pathlib import Path
from typing import Callable

MARKER = "CAMERA_PERSPECTIVES_WSL_PATCH_V1"
BACKUP_DIR_NAME = ".camera-perspectives-backups"


def fail(message: str, code: int = 1) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(code)


def read_utf8(path: Path) -> tuple[str, bool]:
    raw = path.read_bytes()
    has_bom = raw.startswith(codecs.BOM_UTF8)
    try:
        return raw.decode("utf-8-sig"), has_bom
    except UnicodeDecodeError as exc:
        fail(f"{path} is not valid UTF-8 ({exc}). No files were changed.")


def write_utf8(path: Path, text: str, had_bom: bool) -> None:
    data = text.encode("utf-8")
    if had_bom:
        data = codecs.BOM_UTF8 + data
    path.write_bytes(data)


def locate_frontend(requested: str | None) -> Path:
    candidates: list[Path] = []
    if requested:
        candidates.append(Path(requested).expanduser())
    script_dir = Path(__file__).resolve().parent
    cwd = Path.cwd()
    candidates.extend([script_dir, cwd, cwd / "frontend", script_dir / "frontend"])
    for candidate in candidates:
        candidate = candidate.resolve()
        if (candidate / "src" / "App.tsx").is_file() and (candidate / "src" / "simulator-menus.css").is_file():
            return candidate
    searched = "\n  - ".join(str(p.resolve()) for p in candidates)
    fail(
        "Could not locate frontend/src/App.tsx and frontend/src/simulator-menus.css. "
        "Run this script from the frontend folder, or pass --frontend PATH.\nSearched:\n  - " + searched
    )


def replace_regex_once(text: str, pattern: str, replacement: str, description: str,
                       flags: int = 0) -> str:
    updated, count = re.subn(pattern, replacement, text, count=1, flags=flags)
    if count != 1:
        fail(
            f"Could not identify {description} in App.tsx (matches: {count}). "
            "Your local source differs from the supported layout; no files were changed."
        )
    return updated


def apply_app_patch(source: str) -> str:
    if MARKER in source:
        fail("The camera-perspectives patch marker is already present in App.tsx. Nothing was changed.")

    # 1. Extend the existing two-mode state without changing the existing modes.
    source = replace_regex_once(
        source,
        r"type\s+CameraMode\s*=\s*'ground'\s*\|\s*'overhead'\s*;",
        "type CameraMode = 'ground' | 'overhead' | 'fpv' | 'orbit' | 'leo' | 'geo';",
        "the CameraMode type",
    )

    # 2. Add React state for the dedicated six-camera chooser.
    source = replace_regex_once(
        source,
        r"(const\s+\[cameraMode,\s*setCameraMode\]\s*=\s*useState<CameraMode>\('ground'\);)",
        r"\1\n  const [cameraPerspectivesOpen, setCameraPerspectivesOpen] = useState(false);",
        "camera mode state",
    )

    # 3. Make the already-present Camera Perspectives main-menu item open a real panel.
    camera_branch = """    if (entry.id === 'camera') {
      setCameraPerspectivesOpen(true);
      setMainMenuOpen(false);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      return;
    }
"""
    source = replace_regex_once(
        source,
        r"(if\s*\(entry\.id\s*===\s*'export'\)\s*\{\s*openVideoExport\(\);\s*return;\s*\})",
        r"\1\n" + camera_branch,
        "the Camera Perspectives menu route",
    )

    # 4. Add a direct toolbar shortcut, locating the toolbar semantically rather
    #    than relying on a particular exact button's markup/attributes.
    toolbar_matches = list(re.finditer(
        r"(<nav\s+className=\"toolbar\"[^>]*>)(.*?)(</nav>)",
        source,
        flags=re.DOTALL,
    ))
    if len(toolbar_matches) != 1:
        fail(f"Expected one simulator toolbar, found {len(toolbar_matches)}. No files were changed.")
    toolbar = toolbar_matches[0]
    if "openCameraPerspectives" in toolbar.group(2) or "camera-perspectives-launch" in toolbar.group(2):
        fail("A camera-perspectives toolbar shortcut already exists. No files were changed.")
    toolbar_button = '''
          <button type="button" className="tool-button camera-perspectives-launch" onClick={() => { setCameraPerspectivesOpen(true); setMainMenuOpen(false); }} title="Choose one of six camera perspectives">
            <span className="tool-icon">◉</span>
            <span className="tool-caption">CAMERAS</span>
          </button>
'''
    new_toolbar = toolbar.group(1) + toolbar.group(2) + toolbar_button + toolbar.group(3)
    source = source[:toolbar.start()] + new_toolbar + source[toolbar.end():]

    # 5. Insert the actual six-option chooser after the main menu.
    panel_jsx = '''
      {cameraPerspectivesOpen && (
        <section className="camera-perspectives-panel" role="dialog" aria-modal="true" aria-label="Camera perspectives">
          <header className="camera-perspectives-header">
            <div>
              <span className="camera-perspectives-kicker">FLIGHT VIEW SYSTEM · 06 MODES</span>
              <h2>CAMERA PERSPECTIVES</h2>
              <p>Choose how you observe the Eclipse Simulator.</p>
            </div>
            <button type="button" className="camera-perspectives-close" onClick={() => setCameraPerspectivesOpen(false)} aria-label="Close camera perspectives">×</button>
          </header>
          <div className="camera-perspectives-grid">
            {([
              { id: 'ground', title: 'FOLLOW', subtitle: 'Third-person chase camera', symbol: '↗' },
              { id: 'fpv', title: 'FPV', subtitle: 'Drone cockpit / pilot view', symbol: '⊙' },
              { id: 'orbit', title: 'CINEMATIC ORBIT', subtitle: 'Automatic orbit around the drone', symbol: '⟳' },
              { id: 'overhead', title: 'SATELLITE', subtitle: 'Vertical top-down observation', symbol: '⌖' },
              { id: 'leo', title: 'LEO · 550 KM', subtitle: 'Low Earth orbit overview', symbol: '◉' },
              { id: 'geo', title: 'GEO · 35,786 KM', subtitle: 'Geostationary-distance overview', symbol: '◎' },
            ] as const).map((perspective) => (
              <button
                key={perspective.id}
                type="button"
                className={`camera-perspective-option ${cameraMode === perspective.id ? 'active' : ''}`}
                aria-pressed={cameraMode === perspective.id}
                onClick={() => {
                  const nextMode = perspective.id as CameraMode;
                  cameraModeRef.current = nextMode;
                  setCameraMode(nextMode);
                  setCameraPerspectivesOpen(false);
                }}
              >
                <span className="camera-perspective-symbol" aria-hidden="true">{perspective.symbol}</span>
                <span className="camera-perspective-copy"><strong>{perspective.title}</strong><small>{perspective.subtitle}</small></span>
                <span className="camera-perspective-check" aria-hidden="true">{cameraMode === perspective.id ? '✓' : '›'}</span>
              </button>
            ))}
          </div>
          <footer className="camera-perspectives-footer"><span>CESIUM CAMERA CONTROL</span><span>SELECT A VIEW TO ACTIVATE</span></footer>
        </section>
      )}
'''
    source = replace_regex_once(
        source,
        r"(\s*<div className=\"main-menu-foot\">ECLIPSE SIMULATOR · WEB EDITION</div>\s*</aside>\s*\)\}\s*)(\s*\{locationPlacementOpen && \()",
        r"\1" + panel_jsx + r"\2",
        "the main-menu insertion point for the camera chooser",
        flags=re.DOTALL,
    )

    # 6. Implement FPV/orbit/LEO/GEO poses in the existing Cesium preUpdate loop.
    advanced_pose = '''          } else if (cameraModeRef.current === 'fpv') {
            // FPV: put the camera just above the drone and use the pilot heading/pitch.
            cameraOffsetEnu = new Cartesian3(0, 0, 1.6);
            const fpvPitch = clamp(state.pitch, CesiumMath.toRadians(-80), CesiumMath.toRadians(80));
            const fpvCosPitch = Math.cos(fpvPitch);
            const fpvSinPitch = Math.sin(fpvPitch);
            directionEnu = new Cartesian3(
              Math.sin(state.heading) * fpvCosPitch,
              Math.cos(state.heading) * fpvCosPitch,
              fpvSinPitch,
            );
            upEnu = new Cartesian3(
              -Math.sin(state.heading) * fpvSinPitch,
              -Math.cos(state.heading) * fpvSinPitch,
              fpvCosPitch,
            );
          } else if (cameraModeRef.current === 'orbit') {
            // Cinematic orbit: continuously circle the drone while looking back at it.
            const orbitAngle = performance.now() * 0.00012;
            cameraOffsetEnu = new Cartesian3(
              Math.sin(orbitAngle) * 1_600,
              -Math.cos(orbitAngle) * 1_600,
              700,
            );
            directionEnu = Cartesian3.negate(cameraOffsetEnu, new Cartesian3());
            Cartesian3.normalize(directionEnu, directionEnu);
            const orbitRight = Cartesian3.cross(directionEnu, Cartesian3.UNIT_Z, new Cartesian3());
            if (Cartesian3.magnitudeSquared(orbitRight) < 1e-10) {
              Cartesian3.clone(Cartesian3.UNIT_X, orbitRight);
            } else {
              Cartesian3.normalize(orbitRight, orbitRight);
            }
            upEnu = Cartesian3.cross(orbitRight, directionEnu, new Cartesian3());
            Cartesian3.normalize(upEnu, upEnu);
          } else if (cameraModeRef.current === 'leo' || cameraModeRef.current === 'geo') {
            // Orbital observation positions are expressed in the drone's local ENU frame.
            const orbitalHeight = cameraModeRef.current === 'leo' ? 550_000 : 35_786_000;
            cameraOffsetEnu = new Cartesian3(0, 0, orbitalHeight);
            directionEnu = new Cartesian3(0, 0, -1);
            upEnu = new Cartesian3(0, 1, 0);
          } else {
            // Satellite / nadir view (the original overhead camera).
            cameraOffsetEnu = new Cartesian3(0, 0, overheadCameraHeightRef.current);
            directionEnu = new Cartesian3(0, 0, -1);
            upEnu = new Cartesian3(0, 1, 0);
          }
'''
    source = replace_regex_once(
        source,
        r"          \} else \{\s*cameraOffsetEnu = new Cartesian3\(0, 0, overheadCameraHeightRef\.current\);\s*directionEnu = new Cartesian3\(0, 0, -1\);\s*upEnu = new Cartesian3\(0, 1, 0\);\s*\}",
        advanced_pose.rstrip("\n"),
        "the existing overhead camera pose branch",
    )

    # 7. Make the camera telemetry label meaningful for every perspective.
    source = replace_regex_once(
        source,
        r"\{cameraMode\s*===\s*'ground'\s*\?\s*'SURFACE'\s*:\s*'NADIR\s*·\s*90°'\}",
        "{cameraMode === 'ground' ? 'FOLLOW' : cameraMode === 'overhead' ? 'SATELLITE' : cameraMode.toUpperCase()}",
        "the camera HUD label",
    )
    source = replace_regex_once(
        source,
        r"\{cameraMode\s*===\s*'ground'\s*\?\s*'GROUND VIEW'\s*:\s*'TOP VIEW'\}",
        "{cameraMode === 'ground' ? 'GROUND VIEW' : cameraMode === 'overhead' ? 'TOP VIEW' : cameraMode.toUpperCase()}",
        "the toolbar camera label",
    )

    # Put the marker into source so the operation is idempotent and detectable.
    source = source.replace("type CameraMode =", f"// {MARKER}\ntype CameraMode =", 1)
    return source


def apply_css_patch(source: str) -> str:
    if MARKER in source:
        fail("The camera-perspectives patch marker is already present in simulator-menus.css. Nothing was changed.")
    css = r'''

/* CAMERA_PERSPECTIVES_WSL_PATCH_V1 */
.camera-perspectives-panel {
  position: absolute; z-index: 31; top: 50%; left: 50%;
  width: min(660px, calc(100vw - 28px)); max-height: calc(100dvh - 28px);
  transform: translate(-50%, -50%); overflow: hidden;
  border: 1px solid rgba(111, 190, 218, .62); border-radius: 6px;
  background: linear-gradient(145deg, rgba(13, 24, 37, .985), rgba(22, 32, 46, .985));
  color: #edf6fb; box-shadow: 0 24px 80px rgba(0,0,0,.68);
  backdrop-filter: blur(16px); font-family: 'DM Sans', sans-serif;
}
.camera-perspectives-header {
  display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;
  padding: 18px 20px 15px; border-bottom: 1px solid rgba(145, 190, 216, .2);
  background: linear-gradient(110deg, rgba(32, 69, 94, .72), rgba(17, 29, 43, .45));
}
.camera-perspectives-kicker { color: #70d2e7; font: 800 8px ui-monospace, monospace; letter-spacing: .16em; }
.camera-perspectives-header h2 { margin: 5px 0 3px; color: #f3f8fc; font-size: 19px; font-weight: 900; letter-spacing: .055em; }
.camera-perspectives-header p { margin: 0; color: #91a8ba; font-size: 10px; }
.camera-perspectives-close {
  width: 31px; min-width: 31px; height: 31px; border: 1px solid #88464d; border-radius: 4px;
  background: #732b35; color: #fff; font: 800 21px/1 Arial, sans-serif; cursor: pointer;
}
.camera-perspectives-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; padding: 15px; }
.camera-perspective-option {
  min-width: 0; min-height: 78px; display: flex; align-items: center; gap: 11px; padding: 11px 12px;
  border: 1px solid rgba(116, 151, 178, .3); border-radius: 4px; background: rgba(31, 45, 60, .82);
  color: #dce8f0; text-align: left; cursor: pointer; transition: border-color .15s, background .15s, transform .15s;
}
.camera-perspective-option:hover { transform: translateY(-1px); border-color: rgba(99, 202, 226, .78); background: rgba(39, 68, 87, .95); }
.camera-perspective-option.active { border-color: #63cbe1; background: linear-gradient(115deg, rgba(34, 91, 112, .82), rgba(30, 55, 75, .9)); box-shadow: inset 0 0 0 1px rgba(99, 203, 225, .18); }
.camera-perspective-symbol { width: 35px; min-width: 35px; height: 35px; display: grid; place-items: center; border: 1px solid rgba(113, 183, 210, .35); border-radius: 4px; background: rgba(13, 29, 42, .78); color: #73d5e8; font: 22px/1 Arial, sans-serif; }
.camera-perspective-copy { min-width: 0; display: flex; flex: 1; flex-direction: column; gap: 5px; }
.camera-perspective-copy strong { color: #eaf5fb; font: 850 9px ui-monospace, monospace; letter-spacing: .045em; }
.camera-perspective-copy small { color: #8fa8b9; font-size: 9px; line-height: 1.35; }
.camera-perspective-check { color: #72d6e8; font: 900 17px/1 Arial, sans-serif; }
.camera-perspectives-footer { display: flex; justify-content: space-between; gap: 12px; padding: 10px 16px; border-top: 1px solid rgba(145, 190, 216, .16); background: rgba(6, 14, 23, .48); color: #6f8798; font: 700 7px ui-monospace, monospace; letter-spacing: .08em; }
.camera-perspectives-launch .tool-icon { color: #76d6e8; }
@media (max-width: 560px) {
  .camera-perspectives-panel { width: calc(100vw - 14px); max-height: calc(100dvh - 14px); }
  .camera-perspectives-grid { grid-template-columns: 1fr; gap: 7px; padding: 9px; }
  .camera-perspective-option { min-height: 65px; padding: 8px 10px; }
  .camera-perspectives-footer { font-size: 6px; }
}
'''
    return source.rstrip() + "\n" + css


def restore(frontend: Path, requested: str | None) -> None:
    backup_root = frontend / BACKUP_DIR_NAME
    if not backup_root.is_dir():
        fail(f"No backup directory found at {backup_root}.")
    if requested:
        backup = Path(requested).expanduser()
        if not backup.is_absolute():
            backup = (backup_root / backup).resolve()
    else:
        backups = sorted((p for p in backup_root.iterdir() if p.is_dir()), key=lambda p: p.name)
        if not backups:
            fail(f"No backups available in {backup_root}.")
        backup = backups[-1]
    app_backup = backup / "App.tsx"
    css_backup = backup / "simulator-menus.css"
    if not app_backup.is_file() or not css_backup.is_file():
        fail(f"Backup {backup} is incomplete. No files were changed.")
    shutil.copy2(app_backup, frontend / "src" / "App.tsx")
    shutil.copy2(css_backup, frontend / "src" / "simulator-menus.css")
    print(f"Restored original files from: {backup}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Install or restore the six-camera menu in the Eclipse Simulator web frontend.")
    parser.add_argument("--frontend", help="Path to the frontend directory (defaults to this script's folder/current directory).")
    parser.add_argument("--restore", nargs="?", const="", metavar="BACKUP", help="Restore the latest backup, or the named backup folder.")
    args = parser.parse_args()

    frontend = locate_frontend(args.frontend)
    app_path = frontend / "src" / "App.tsx"
    css_path = frontend / "src" / "simulator-menus.css"

    if args.restore is not None:
        restore(frontend, args.restore or None)
        return

    app, app_bom = read_utf8(app_path)
    css, css_bom = read_utf8(css_path)

    # Prepare and validate both outputs completely before writing either one.
    patched_app = apply_app_patch(app)
    patched_css = apply_css_patch(css)

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = frontend / BACKUP_DIR_NAME / stamp
    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(app_path, backup / "App.tsx")
    shutil.copy2(css_path, backup / "simulator-menus.css")

    try:
        write_utf8(app_path, patched_app, app_bom)
        write_utf8(css_path, patched_css, css_bom)
    except Exception:
        # Roll back both files if either write fails.
        shutil.copy2(backup / "App.tsx", app_path)
        shutil.copy2(backup / "simulator-menus.css", css_path)
        raise

    print("SUCCESS: six camera perspectives installed.")
    print(f"Frontend: {frontend}")
    print(f"Backup:   {backup}")
    print("Modes: FOLLOW · FPV · CINEMATIC ORBIT · SATELLITE · LEO · GEO")
    print("Open MENU → Camera Perspectives, or click CAMERAS in the top toolbar.")
    print("Run the app with your existing npm run dev command.")
    print("To undo: python3 Install-CameraPerspectives.py --restore")


if __name__ == "__main__":
    main()
