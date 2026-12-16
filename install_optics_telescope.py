#!/usr/bin/env python3
"""
Install the Optics & Telescope panel into Eclipse Simulator Web.

Run from the repository root or eclipse-web-starter folder.
This updates:
  frontend/src/App.tsx
  frontend/src/simulator-menus.css

The installer checks every anchor before writing and creates timestamped backups
outside the repository. It intentionally does not fake live planetary tracking or
Fit Width/Height when the web app has no ephemeris/distance source yet.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys
import re


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one matching source block, found {count}. "
            "No project files were modified."
        )
    return source.replace(old, new, 1)


def locate_root() -> Path:
    candidates = [
        Path.cwd(),
        Path.cwd() / "eclipse-web-starter",
        Path(__file__).resolve().parent,
        Path(__file__).resolve().parent / "eclipse-web-starter",
    ]
    for root in candidates:
        if (root / "frontend/src/App.tsx").is_file() and (
            root / "frontend/src/simulator-menus.css"
        ).is_file():
            return root
    raise FileNotFoundError(
        "Cannot find frontend/src/App.tsx. Run from the repository root "
        "or from eclipse-web-starter."
    )


def main() -> int:
    root = locate_root()
    app_path = root / "frontend/src/App.tsx"
    css_path = root / "frontend/src/simulator-menus.css"
    app = app_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")

    if "const openOptics = useCallback(" in app or ".optics-panel" in css:
        print("Optics & Telescope appears to be installed already; nothing changed.")
        return 0

    # 1. React state.
    app = replace_once(
        app,
        "  const [timeError, setTimeError] = useState('');\n"
        "  const [localCircumstancesOpen, setLocalCircumstancesOpen] = useState(false);",
        """  const [timeError, setTimeError] = useState('');
  const [opticsOpen, setOpticsOpen] = useState(false);
  const [opticsTarget, setOpticsTarget] = useState('Free (None)');
  const [opticsFov, setOpticsFov] = useState(90);
  const [opticsAspectMode, setOpticsAspectMode] = useState<'width' | 'height'>('width');
  const [opticsMessage, setOpticsMessage] = useState('');
  const [opticsError, setOpticsError] = useState('');
  const [localCircumstancesOpen, setLocalCircumstancesOpen] = useState(false);""",
        "Optics state",
    )

    # 2. Cesium refs.
    app = replace_once(
        app,
        "  const clockPlayingRef = useRef(false);\n",
        """  const clockPlayingRef = useRef(false);
  const opticsModeRef = useRef(false);
  const opticsSavedFovRef = useRef(90);
  const opticsSavedPoseRef = useRef<{ position: Cartesian3; direction: Cartesian3; up: Cartesian3 } | null>(null);
  const opticsTargetRef = useRef('Free (None)');
  const opticsFovRef = useRef(90);
""",
        "Optics refs",
    )

    # 3. Callbacks inserted before the menu callback, so the callback can depend on them.
    optics_callbacks = """  const setOpticsFovValue = useCallback((value: number) => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed() || !Number.isFinite(value)) return;
    const safeFov = clamp(value, 0.001, 135);
    opticsFovRef.current = safeFov;
    setOpticsFov(safeFov);
    // Cesium PerspectiveFrustum.fov is horizontal when aspect ratio >= 1.
    const frustum = viewer.camera.frustum;
    if ('fov' in frustum) frustum.fov = CesiumMath.toRadians(safeFov);
    viewer.scene.requestRender();
  }, []);

  const setOpticsZoom = useCallback((direction: -1 | 1) => {
    // Decrease FOV to zoom in; increase FOV to zoom out.
    setOpticsFovValue(opticsFovRef.current * (direction < 0 ? 0.8 : 1.25));
  }, [setOpticsFovValue]);

  const saveOpticsCamera = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return false;
    const camera = viewer.camera;
    opticsSavedPoseRef.current = {
      position: Cartesian3.clone(camera.position),
      direction: Cartesian3.clone(camera.direction),
      up: Cartesian3.clone(camera.up),
    };
    opticsSavedFovRef.current = CesiumMath.toDegrees(camera.frustum.fov);
    return true;
  }, []);

  const restoreOpticsCamera = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) return;
    const pose = opticsSavedPoseRef.current;
    opticsModeRef.current = false;
    opticsTargetRef.current = 'Free (None)';
    if (pose) {
      viewer.camera.setView({
        destination: Cartesian3.clone(pose.position),
        orientation: {
          direction: Cartesian3.clone(pose.direction),
          up: Cartesian3.clone(pose.up),
        },
      });
      opticsSavedPoseRef.current = null;
    }
    viewer.camera.frustum.fov = CesiumMath.toRadians(opticsSavedFovRef.current);
    opticsFovRef.current = opticsSavedFovRef.current;
    setOpticsFov(opticsSavedFovRef.current);
    viewer.scene.requestRender();
  }, []);

  const setOpticsTargetState = useCallback((target: string) => {
    const allowed = ['Free (None)', 'Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune'];
    if (!allowed.includes(target)) {
      setOpticsError('Only the Sun, Moon and eight planets are available.');
      return;
    }
    opticsTargetRef.current = target;
    setOpticsTarget(target);
    setOpticsError('');
    if (target === 'Free (None)') {
      restoreOpticsCamera();
      setOpticsMessage('Free view selected. Live planetary tracking is not connected in this web build yet.');
      return;
    }
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setOpticsError('The 3D camera is not ready yet.');
      return;
    }
    if (!opticsModeRef.current) {
      if (!saveOpticsCamera()) return;
      opticsModeRef.current = true;
    }
    setOpticsMessage(`${target} selected. Optical FOV is active; accurate live tracking needs a planetary ephemeris source.`);
    viewer.scene.requestRender();
  }, [restoreOpticsCamera, saveOpticsCamera]);

  const fitSelectedBody = useCallback((fit: 'width' | 'height') => {
    const target = opticsTargetRef.current;
    if (target === 'Free (None)') {
      setOpticsError('Select the Sun, Moon or a planet before using Fit.');
      return;
    }
    setOpticsError('');
    setOpticsAspectMode(fit);
    setOpticsMessage(`Target ${target} is selected. Fit ${fit === 'width' ? 'Width' : 'Height'} needs its current real distance. This web build has no ephemeris source yet, so no synthetic FOV was applied.`);
  }, []);

  const resetOptics = useCallback(() => {
    setOpticsError('');
    setOpticsAspectMode('width');
    setOpticsTargetState('Free (None)');
    setOpticsFovValue(90);
    setOpticsMessage('Optics reset to 90° · Free view.');
  }, [setOpticsTargetState, setOpticsFovValue]);

  const closeOptics = useCallback(() => {
    setOpticsOpen(false);
    if (opticsModeRef.current) restoreOpticsCamera();
  }, [restoreOpticsCamera]);

  const openOptics = useCallback(() => {
    const viewer = viewerRef.current;
    if (!viewer || viewer.isDestroyed()) {
      setOpticsError('The 3D camera is not ready yet.');
      return;
    }
    setOpticsOpen(true);
    setOpticsError('');
    setOpticsMessage('Choose a target and adjust optical FOV. Fit controls activate once ephemeris distances are connected.');
    setActiveMainMenuEntry('optics');
    setMainMenuOpen(false);
    opticsFovRef.current = CesiumMath.toDegrees(viewer.camera.frustum.fov);
    setOpticsFov(opticsFovRef.current);
  }, []);

"""
    app = replace_once(
        app,
        "  const refreshLocalCircumstances = useCallback(async () => {",
        optics_callbacks + "  const refreshLocalCircumstances = useCallback(async () => {",
        "Optics callbacks",
    )

    # 4. Main menu routing: replace only the existing callback body.
    menu_re = re.compile(
        r"  const selectMainMenuEntry = useCallback\(\(entry: MainMenuEntry\) => \{[\s\S]*?\n  \}, \[openTimeControl\]\);"
    )
    matches = list(menu_re.finditer(app))
    if len(matches) != 1:
        raise RuntimeError("Cannot locate the one current main menu callback; no files changed.")
    menu_callback = """  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {
    setActiveMainMenuEntry(entry.id);
    setMainMenuOpen(false);
    if (entry.id === 'catalog') {
      setLocalCircumstancesOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      setEclipseCalculatorOpen(false);
      setEclipsePanelOpen(true);
      setMapNotice('');
      return;
    }
    if (entry.id === 'time') {
      openTimeControl();
      return;
    }
    if (entry.id === 'optics') {
      openOptics();
      return;
    }
    if (entry.id === 'exit') {
      setMapNotice('Close this browser tab to exit the web application.');
      return;
    }
    setMapNotice(`${entry.label} is listed in the original simulator menu. Its dedicated web controls have not been ported yet.`);
  }, [openTimeControl, openOptics]);"""
    app = app[:matches[0].start()] + menu_callback + app[matches[0].end():]

    # 5. Optics panel UI.
    optics_jsx = """      {opticsOpen && (
        <aside className="optics-panel" role="dialog" aria-label="Optics and telescope">
          <header className="optics-header">
            <div>
              <span className="optics-kicker">OBSERVATION SYSTEM</span>
              <h2>OPTICS & TELESCOPE</h2>
              <p>Optical zoom · Field of view · Target selection</p>
            </div>
            <button type="button" className="optics-close" onClick={closeOptics} aria-label="Close optics">×</button>
          </header>
          <div className="optics-content">
            <section className="optics-card">
              <div className="optics-section-title"><span>01</span> TRACKING TARGET</div>
              <label className="optics-label" htmlFor="optics-target">CELESTIAL BODY</label>
              <select id="optics-target" value={opticsTarget} onChange={(e) => setOpticsTargetState(e.target.value)}>
                <option value="Free (None)">Free (None)</option>
                <option value="Sun">Sun</option>
                <option value="Moon">Moon</option>
                <option value="Mercury">Mercury</option>
                <option value="Venus">Venus</option>
                <option value="Mars">Mars</option>
                <option value="Jupiter">Jupiter</option>
                <option value="Saturn">Saturn</option>
                <option value="Uranus">Uranus</option>
                <option value="Neptune">Neptune</option>
              </select>
              <p className="optics-hint">Only the Sun, Moon and the eight planets are selectable.</p>
            </section>
            <section className="optics-card">
              <div className="optics-section-title"><span>02</span> OPTICAL ZOOM · FOV</div>
              <div className="optics-fov-heading"><span>HORIZONTAL FIELD OF VIEW</span><strong>{opticsFov.toFixed(5)}°</strong></div>
              <input className="optics-fov-slider" aria-label="Optical field of view" type="range" min="0.001" max="135" step="0.001" value={opticsFov} onChange={(e) => setOpticsFovValue(Number(e.target.value))}/>
              <div className="optics-fov-entry"><label htmlFor="optics-fov-number">FOV (DEGREES)</label><input id="optics-fov-number" type="number" min="0.001" max="135" step="0.001" value={opticsFov} onChange={(e) => setOpticsFovValue(Number(e.target.value))}/></div>
              <div className="optics-zoom-buttons">
                <button type="button" onClick={() => setOpticsZoom(-1)}><span>＋</span> ZOOM IN</button>
                <button type="button" onClick={() => setOpticsZoom(1)}><span>－</span> ZOOM OUT</button>
              </div>
              <div className="optics-fit-label">AUTO FIT SELECTED TARGET</div>
              <div className="optics-fit-buttons">
                <button type="button" className={opticsAspectMode === 'width' ? 'active' : ''} onClick={() => fitSelectedBody('width')}>FIT WIDTH</button>
                <button type="button" className={opticsAspectMode === 'height' ? 'active' : ''} onClick={() => fitSelectedBody('height')}>FIT HEIGHT</button>
              </div>
              <button type="button" className="optics-reset" onClick={resetOptics}>RESET TO DEFAULT · 90°</button>
            </section>
            {opticsMessage && <div className="optics-message" role="status">{opticsMessage}</div>}
            {opticsError && <div className="optics-error" role="alert">{opticsError}</div>}
          </div>
          <footer className="optics-footer"><span>CESIUM CAMERA · PERSPECTIVE FRUSTUM</span><button type="button" onClick={closeOptics}>CLOSE</button></footer>
        </aside>
      )}

"""
    app = replace_once(app, "      {timeControlOpen && (", optics_jsx + "      {timeControlOpen && (", "Optics panel JSX")

    # 6. CSS.
    css += """

/* Optics & Telescope panel. */
.optics-panel {
  position:absolute; z-index:18; top:50%; left:50%; display:flex; flex-direction:column;
  width:min(475px,calc(100vw - 28px)); max-height:calc(100dvh - 34px);
  transform:translate(-50%,-50%); overflow:hidden; border:1px solid rgba(126,166,199,.68);
  border-radius:5px; background:rgba(13,20,30,.97); color:#eef4fa;
  box-shadow:0 22px 65px rgba(0,0,0,.60); backdrop-filter:blur(13px); font-family:'DM Sans',sans-serif;
}
.optics-header { min-height:67px; display:flex; align-items:flex-start; justify-content:space-between; gap:12px; padding:14px 17px 11px; border-bottom:1px solid rgba(155,190,218,.22); background:linear-gradient(110deg,rgba(26,52,77,.95),rgba(18,27,40,.98)); }
.optics-kicker { color:#78bada; font:800 8px ui-monospace,monospace; letter-spacing:.16em; }
.optics-header h2 { margin:4px 0 2px; font-size:17px; font-weight:850; letter-spacing:.06em; }
.optics-header p { margin:0; color:#94a8b8; font-size:9px; }
.optics-close { width:29px; min-width:29px; height:29px; border:1px solid #86434a; border-radius:3px; background:#9e252d; color:#fff; font:800 19px/1 Arial; cursor:pointer; }
.optics-content { min-height:0; flex:1 1 auto; overflow-y:auto; padding:12px 14px; display:flex; flex-direction:column; gap:10px; scrollbar-width:thin; scrollbar-color:#536b81 #111a24; }
.optics-card { padding:12px; border:1px solid rgba(119,151,177,.26); border-radius:4px; background:rgba(31,40,52,.78); }
.optics-section-title { display:flex; align-items:center; gap:9px; margin-bottom:10px; color:#e4edf4; font:800 9px ui-monospace,monospace; letter-spacing:.08em; }
.optics-section-title span { display:grid; place-items:center; width:19px; height:19px; border-radius:3px; background:#24465d; color:#82c9e8; font-size:8px; }
.optics-label,.optics-fov-entry label { display:block; margin-bottom:5px; color:#8fa3b3; font:800 7px ui-monospace,monospace; letter-spacing:.08em; }
.optics-card select { width:100%; min-height:37px; border:1px solid #3b5368; border-radius:3px; background:#101923; color:#f0f5f8; padding:0 10px; font:700 12px ui-monospace,monospace; }
.optics-hint { margin:7px 0 0; color:#7f909c; font-size:8px; line-height:1.4; }
.optics-fov-heading { display:flex; align-items:center; justify-content:space-between; gap:10px; margin-bottom:7px; color:#91a5b4; font:800 7px ui-monospace,monospace; letter-spacing:.06em; }
.optics-fov-heading strong { color:#72d3e2; font-size:15px; letter-spacing:0; }
.optics-fov-slider { width:100%; accent-color:#62bbd7; }
.optics-fov-entry { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-top:9px; }
.optics-fov-entry label { margin:0; }
.optics-fov-entry input { width:125px; height:32px; border:1px solid #3b4b5a; border-radius:3px; background:#101923; color:#f0f5f8; padding:0 8px; text-align:center; font:700 12px ui-monospace,monospace; }
.optics-zoom-buttons { display:grid; grid-template-columns:1fr 1fr; gap:7px; margin-top:11px; }
.optics-zoom-buttons button { min-height:36px; border:1px solid #3d6784; border-radius:3px; background:#24445b; color:#e2f1f8; font:800 9px ui-monospace,monospace; cursor:pointer; }
.optics-zoom-buttons button span { margin-right:5px; font-size:16px; vertical-align:-1px; }
.optics-fit-label { margin-top:13px; margin-bottom:6px; color:#8fa3b3; font:800 7px ui-monospace,monospace; letter-spacing:.08em; }
.optics-fit-buttons { display:grid; grid-template-columns:1fr 1fr; gap:7px; }
.optics-fit-buttons button { min-height:34px; border:1px solid #455d6d; border-radius:3px; background:#1b2b36; color:#bed1dc; font:800 8px ui-monospace,monospace; cursor:pointer; }
.optics-fit-buttons button.active { border-color:#65bad0; background:#204756; color:#e5fbff; }
.optics-reset { width:100%; min-height:32px; margin-top:9px; border:1px solid #805047; border-radius:3px; background:#582f30; color:#ffdfda; font:800 8px ui-monospace,monospace; cursor:pointer; }
.optics-message,.optics-error { padding:8px 10px; border-radius:3px; font:8px/1.45 ui-monospace,monospace; }
.optics-message { border:1px solid #315d70; background:rgba(22,69,87,.3); color:#a5dce9; }
.optics-error { border:1px solid #84434a; background:rgba(105,28,37,.22); color:#ffb6bc; }
.optics-footer { min-height:39px; display:flex; justify-content:space-between; align-items:center; gap:10px; padding:6px 12px; border-top:1px solid rgba(155,190,218,.18); background:#111b26; }
.optics-footer span { color:#647d90; font:6px ui-monospace,monospace; letter-spacing:.08em; }
.optics-footer button { min-width:78px; min-height:28px; border:1px solid #438565; border-radius:3px; background:#275b42; color:#fff; font:800 7px ui-monospace,monospace; cursor:pointer; }
@media (max-width:600px) {
  .optics-panel { width:calc(100vw - 14px); max-height:calc(100dvh - 14px); }
  .optics-fov-entry input { width:105px; }
}
"""

    checks = [
        "const openOptics = useCallback(" in app,
        "const fitSelectedBody = useCallback(" in app,
        "const setOpticsFovValue = useCallback(" in app,
        "if (entry.id === 'optics')" in app,
        'className="optics-panel"' in app,
        ".optics-panel" in css,
        len(re.findall(r"const selectMainMenuEntry = useCallback", app)) == 1,
    ]
    if not all(checks):
        raise RuntimeError(f"Optics validation failed: {checks}. No files were modified.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = Path.home() / ".eclipse-simulator-backups" / f"optics-telescope-{stamp}"
    for path in (app_path, css_path):
        target = backup / path.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)

    app_path.write_text(app, encoding="utf-8")
    css_path.write_text(css, encoding="utf-8")

    print("Optics & Telescope panel installed.")
    print(f"Frontend root: {root}")
    print(f"Backups: {backup}")
    print("Updated frontend/src/App.tsx and frontend/src/simulator-menus.css")
    print()
    print("Next: cd frontend && npm run build")
    print()
    print("Important: FOV and optical zoom are live. Target selection is present,")
    print("but real Sun/Moon/planet tracking and accurate Fit Width/Height require")
    print("an ephemeris source with each body's current geocentric distance and position.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
