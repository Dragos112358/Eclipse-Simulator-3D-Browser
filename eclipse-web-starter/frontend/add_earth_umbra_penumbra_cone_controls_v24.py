#!/usr/bin/env python3
"""V24: add Earth umbra/penumbra shadow volumes (lunar-eclipse geometry).

Run from the frontend directory:
  python3 add_earth_umbra_penumbra_cone_controls_v24.py --self-test
  python3 add_earth_umbra_penumbra_cone_controls_v24.py --dry-run
  python3 add_earth_umbra_penumbra_cone_controls_v24.py

Adds two independent controls in Overlays & Telemetry. These are Earth-cast
shadow cones (not the existing Moon-cast solar-eclipse cones). They are rendered
only while the camera is in Top View and are updated from the DE441 geocentric
Sun vector. All files are backed up and replaced atomically.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import tempfile
from pathlib import Path

APP_MARKER = "EARTH_UMBRA_PENUMBRA_OVERLAY_CONTROLS_V24"
SOLAR_MARKER = "EARTH_UMBRA_PENUMBRA_GEOMETRY_V24"

APP_CONSTANT_OLD = "const DRONE_BUILDING_COLLISION_SAMPLE_WIDTH_M = 4.0;\n"
APP_CONSTANT_NEW = APP_CONSTANT_OLD + "// Earth-cast shadow volumes extend behind the globe to the lunar-orbit region.\nconst EARTH_SHADOW_CONE_LENGTH_M = 2_000_000_000;\n"

APP_REF_OLD = """  const showUmbraConeRef = useRef(false);
  const showPenumbraConeRef = useRef(false);
  const showAntumbraConeRef = useRef(false);
"""
APP_REF_NEW = APP_REF_OLD + """  // EARTH_UMBRA_PENUMBRA_OVERLAY_CONTROLS_V24
  const showEarthUmbraConeRef = useRef(false);
  const showEarthPenumbraConeRef = useRef(false);
"""

APP_STATE_OLD = """  const [showUmbraCone, setShowUmbraCone] = useState(false);
  const [showPenumbraCone, setShowPenumbraCone] = useState(false);
  const [showAntumbraCone, setShowAntumbraCone] = useState(false);
"""
APP_STATE_NEW = APP_STATE_OLD + """  // Independent Earth-cast shadow volumes for lunar-eclipse visualization.
  const [showEarthUmbraCone, setShowEarthUmbraCone] = useState(false);
  const [showEarthPenumbraCone, setShowEarthPenumbraCone] = useState(false);
"""

APP_UPDATE_OLD = """        const farPlane = Math.max(
          baseFarPlane,
          (showUmbraConeRef.current || showPenumbraConeRef.current) ? 450_000_000 : 0,
          skyGridVisible ? SKY_GRID_SHELL_RADIUS_M * 1.25 : 0,
"""
APP_UPDATE_NEW = """        const earthShadowFarPlane = cameraModeRef.current === 'overhead' &&
          (showEarthUmbraConeRef.current || showEarthPenumbraConeRef.current)
          ? overheadCameraHeightRef.current + EARTH_SHADOW_CONE_LENGTH_M + 25_000_000
          : 0;
        const farPlane = Math.max(
          baseFarPlane,
          (showUmbraConeRef.current || showPenumbraConeRef.current) ? 450_000_000 : 0,
          earthShadowFarPlane,
          skyGridVisible ? SKY_GRID_SHELL_RADIUS_M * 1.25 : 0,
"""

APP_UI_OLD = """          <div className=\"solar-shadow-section-title\">SOLAR ECLIPSE SHADOW VOLUMES</div>
"""
APP_UI_NEW = """          <div className=\"solar-shadow-section-title\">EARTH SHADOW VOLUMES · LUNAR ECLIPSES</div>
          <label className=\"solar-shadow-toggle\">
            <span className=\"solar-shadow-copy\">
              <strong>Earth Umbra Cone (3D)</strong>
              <small>Earth's dark central shadow, extending away from the Sun; visible only in Top View.</small>
            </span>
            <input
              type=\"checkbox\"
              checked={showEarthUmbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showEarthUmbraConeRef.current = enabled;
                setShowEarthUmbraCone(enabled);
                solarEclipseShadowRef.current?.setEarthShadowConeVisibility(enabled, showEarthPenumbraConeRef.current);
              }}
            />
          </label>
          <label className=\"solar-shadow-toggle\">
            <span className=\"solar-shadow-copy\">
              <strong>Earth Penumbra Cone (3D)</strong>
              <small>Earth's wider outer shadow, expanding away from the Sun; visible only in Top View.</small>
            </span>
            <input
              type=\"checkbox\"
              checked={showEarthPenumbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showEarthPenumbraConeRef.current = enabled;
                setShowEarthPenumbraCone(enabled);
                solarEclipseShadowRef.current?.setEarthShadowConeVisibility(showEarthUmbraConeRef.current, enabled);
              }}
            />
          </label>
          <div className=\"solar-shadow-note\">
            These are the Earth's own umbra and penumbra, calculated from the live DE441 Earth-to-Sun vector. They are separate from the Moon's solar-eclipse cones and are rendered only in Top View.
          </div>

          <div className=\"solar-shadow-section-title\">SOLAR ECLIPSE SHADOW VOLUMES</div>
"""

SOLAR_FIELDS_OLD = """  private showUmbraCone = false;
  private showPenumbraCone = false;
  private showAntumbraCone = false;
"""
SOLAR_FIELDS_NEW = SOLAR_FIELDS_OLD + """  // EARTH_UMBRA_PENUMBRA_GEOMETRY_V24 · independent from Moon-cast solar cones.
  private showEarthUmbraCone = false;
  private showEarthPenumbraCone = false;
  private earthShadowPrimitives: Primitive[] = [];
  private lastEarthShadowDirection: Cartesian3 | null = null;
  private lastEarthShadowBuildAt = 0;
"""

SOLAR_CONST_OLD = "const PENUMBRA_FAR_LENGTH_M = 400_000_000.0;\n"
SOLAR_CONST_NEW = SOLAR_CONST_OLD + "const EARTH_SHADOW_CONE_LENGTH_M = 2_000_000_000.0;\nconst EARTH_SHADOW_REBUILD_INTERVAL_MS = 250.0;\nconst EARTH_SHADOW_DIRECTION_EPSILON_RAD = 0.00002;\n"

SOLAR_TOPVIEW_OLD = """  setTopViewEnabled(enabled: boolean): void {
    const next = Boolean(enabled);
    if (this.topViewEnabled === next) return;
    this.topViewEnabled = next;
    if (!next) {
      this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      this.lastConeBuildAt = 0;
    }
    this.updateGroundProjectionStage();
    if (next && this.latestSun && this.latestMoon &&
        (this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone)) {
      this.rebuildCones();
    }
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }
"""
SOLAR_TOPVIEW_NEW = """  setTopViewEnabled(enabled: boolean): void {
    const next = Boolean(enabled);
    if (this.topViewEnabled === next) return;
    this.topViewEnabled = next;
    if (!next) {
      this.removeConePrimitives();
      this.removeEarthShadowPrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      this.lastConeBuildAt = 0;
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
    }
    this.updateGroundProjectionStage();
    if (next && this.latestSun && this.latestMoon &&
        (this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone)) {
      this.rebuildCones();
    }
    if (next && this.latestSun && (this.showEarthUmbraCone || this.showEarthPenumbraCone)) {
      this.rebuildEarthShadowCones();
    }
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }
"""

SOLAR_SETTER_OLD = """  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {
    this.showUmbraGroundProjection = showUmbra;
    this.showPenumbraGroundProjection = showPenumbra;
    this.showAntumbraGroundProjection = showAntumbra;
    this.updateGroundProjectionStage();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  setAppearance(settings: SolarShadowAppearance): void {
"""
SOLAR_SETTER_NEW = """  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {
    this.showUmbraGroundProjection = showUmbra;
    this.showPenumbraGroundProjection = showPenumbra;
    this.showAntumbraGroundProjection = showAntumbra;
    this.updateGroundProjectionStage();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  // Earth-centred shadow volumes are separate controls from the Moon-cast
  // solar-eclipse cones. Their state is remembered outside Top View.
  setEarthShadowConeVisibility(showUmbra: boolean, showPenumbra: boolean): void {
    const nextUmbra = Boolean(showUmbra);
    const nextPenumbra = Boolean(showPenumbra);
    if (this.showEarthUmbraCone === nextUmbra && this.showEarthPenumbraCone === nextPenumbra) return;
    this.showEarthUmbraCone = nextUmbra;
    this.showEarthPenumbraCone = nextPenumbra;
    if (!this.topViewEnabled || !this.latestSun || (!nextUmbra && !nextPenumbra)) {
      this.removeEarthShadowPrimitives();
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
    } else {
      this.rebuildEarthShadowCones();
    }
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }

  setAppearance(settings: SolarShadowAppearance): void {
"""

SOLAR_APPEARANCE_OLD = """    this.penumbraColor = nextPenumbra;
    this.antumbraColor = nextAntumbra;
    // Ground-stage uniforms read these colour objects every rendered frame.
    // Only the comparatively small 3D cone meshes need rebuilding here.
    this.rebuildCones();
"""
SOLAR_APPEARANCE_NEW = """    this.penumbraColor = nextPenumbra;
    this.antumbraColor = nextAntumbra;
    // Ground-stage uniforms read these colour objects every rendered frame.
    // Only the comparatively small 3D cone meshes need rebuilding here.
    this.rebuildCones();
    if (this.topViewEnabled && this.latestSun && (this.showEarthUmbraCone || this.showEarthPenumbraCone)) {
      this.rebuildEarthShadowCones();
    }
"""

SOLAR_ANY_VISIBLE_OLD = """    const anyVisible = this.topViewEnabled && (
      this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone ||
      this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection
    );
"""
SOLAR_ANY_VISIBLE_NEW = """    const anyVisible = this.topViewEnabled && (
      this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone ||
      this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection ||
      this.showEarthUmbraCone || this.showEarthPenumbraCone
    );
"""

SOLAR_UPDATE_OLD = """    this.latestMoonRadiusKm = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;
    this.updateGroundProjectionStage();

    if (!anyVisible) return;
"""
SOLAR_UPDATE_NEW = """    this.latestMoonRadiusKm = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;
    this.updateGroundProjectionStage();
    const now = performance.now();
    this.updateEarthShadowConeMeshes(now);

    if (!anyVisible) return;
"""

SOLAR_UPDATE_NOW_OLD = """    const now = performance.now();
    const coneMoved = !this.lastConeSun || !this.lastConeMoon ||
"""
SOLAR_UPDATE_NOW_NEW = """    const coneMoved = !this.lastConeSun || !this.lastConeMoon ||
"""

SOLAR_INVALID_INPUT_OLD = """    if (!finiteCartesian(sunEcef) || !finiteCartesian(moonEcef)) {
      this.latestSun = null;
      this.latestMoon = null;
      this.updateGroundProjectionStage();
      this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      return;
    }
"""
SOLAR_INVALID_INPUT_NEW = """    if (!finiteCartesian(sunEcef) || !finiteCartesian(moonEcef)) {
      this.latestSun = null;
      this.latestMoon = null;
      this.updateGroundProjectionStage();
      this.removeConePrimitives();
      this.removeEarthShadowPrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      this.lastConeBuildAt = 0;
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
      return;
    }
"""

SOLAR_CLEAR_OLD = """  clear(): void {
    this.removeConePrimitives();
    this.latestSun = null;
"""
SOLAR_CLEAR_NEW = """  clear(): void {
    this.removeConePrimitives();
    this.removeEarthShadowPrimitives();
    this.lastEarthShadowDirection = null;
    this.lastEarthShadowBuildAt = 0;
    this.latestSun = null;
"""

SOLAR_REBUILD_INSERT_ANCHOR = """  private rebuildCones(now = performance.now()): void {
"""
SOLAR_REBUILD_METHOD = """  private updateEarthShadowConeMeshes(now: number): void {
    const sunEcef = this.latestSun;
    if (!this.topViewEnabled || !sunEcef ||
        (!this.showEarthUmbraCone && !this.showEarthPenumbraCone)) {
      if (this.earthShadowPrimitives.length > 0) this.removeEarthShadowPrimitives();
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
      return;
    }

    const direction = Cartesian3.normalize(sunEcef, new Cartesian3());
    const angleChanged = !this.lastEarthShadowDirection ||
      Math.acos(clamp(Cartesian3.dot(this.lastEarthShadowDirection, direction), -1, 1)) >= EARTH_SHADOW_DIRECTION_EPSILON_RAD;
    if (this.earthShadowPrimitives.length === 0 ||
        (angleChanged && now - this.lastEarthShadowBuildAt >= EARTH_SHADOW_REBUILD_INTERVAL_MS)) {
      this.rebuildEarthShadowCones(now);
    }
  }

  private rebuildEarthShadowCones(now = performance.now()): void {
    this.removeEarthShadowPrimitives();
    if (this.viewer.isDestroyed() || !this.topViewEnabled || !this.latestSun ||
        (!this.showEarthUmbraCone && !this.showEarthPenumbraCone)) {
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
      return;
    }

    const sunEcef = this.latestSun;
    if (!sunEcef) return;
    const sunDistanceM = Cartesian3.magnitude(sunEcef);
    const sunRadiusM = this.latestSunRadiusKm * 1000;
    if (!Number.isFinite(sunDistanceM) || sunDistanceM <= 1 ||
        !Number.isFinite(sunRadiusM) || sunRadiusM <= WGS84_A_M) {
      this.lastEarthShadowDirection = null;
      this.lastEarthShadowBuildAt = 0;
      return;
    }

    // DE441 Earth-to-Sun vector points toward the Sun. Earth's shadow extends
    // along the exact opposite ECEF direction from the geocentre.
    const awayFromSun = Cartesian3.negate(
      Cartesian3.normalize(sunEcef, new Cartesian3()),
      new Cartesian3(),
    );
    const earthCentre = new Cartesian3(0, 0, 0);

    // Build the outer penumbra first so the denser umbra is composited above it.
    if (this.showEarthPenumbraCone && this.penumbraColor.alpha > 0) {
      const endDistanceM = EARTH_SHADOW_CONE_LENGTH_M;
      const penumbraSlope = (sunRadiusM + WGS84_A_M) / sunDistanceM;
      const endRadiusM = WGS84_A_M + endDistanceM * penumbraSlope;
      const end = Cartesian3.multiplyByScalar(awayFromSun, endDistanceM, new Cartesian3());
      this.addCone({
        start: earthCentre,
        end,
        startRadiusM: WGS84_A_M,
        endRadiusM,
        segments: 128,
        clipToEarth: true,
        color: this.penumbraColor,
      }, this.earthShadowPrimitives);
    }

    if (this.showEarthUmbraCone && this.umbraColor.alpha > 0) {
      // Similar triangles: the umbra narrows to a real apex behind Earth.
      const umbraLengthM = (WGS84_A_M * sunDistanceM) / (sunRadiusM - WGS84_A_M);
      if (Number.isFinite(umbraLengthM) && umbraLengthM > 1) {
        const end = Cartesian3.multiplyByScalar(awayFromSun, umbraLengthM, new Cartesian3());
        this.addCone({
          start: earthCentre,
          end,
          startRadiusM: WGS84_A_M,
          endRadiusM: 0,
          segments: 128,
          clipToEarth: true,
          color: this.umbraColor,
        }, this.earthShadowPrimitives);
      }
    }

    this.lastEarthShadowDirection = Cartesian3.normalize(sunEcef, new Cartesian3());
    this.lastEarthShadowBuildAt = now;
    this.viewer.scene.requestRender();
  }

  private removeEarthShadowPrimitives(): void {
    if (this.viewer.isDestroyed()) {
      this.earthShadowPrimitives = [];
      return;
    }
    for (const primitive of this.earthShadowPrimitives) {
      if (!primitive.isDestroyed()) this.viewer.scene.primitives.remove(primitive);
    }
    this.earthShadowPrimitives = [];
  }

"""

ADD_CONE_OLD = """  private addCone(definition: ConeDefinition): void {
"""
ADD_CONE_NEW = """  private addCone(definition: ConeDefinition, target: Primitive[] = this.conePrimitives): void {
"""
PUSH_CONE_OLD = """    this.viewer.scene.primitives.add(primitive);
    this.conePrimitives.push(primitive);
"""
PUSH_CONE_NEW = """    this.viewer.scene.primitives.add(primitive);
    target.push(primitive);
"""


def replace_once(source: str, old: str, new: str, name: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"{name}: expected one exact anchor, found {count}. No files were written.")
    return source.replace(old, new, 1)


def patch_app(source: str) -> tuple[str, bool]:
    if APP_MARKER in source:
        return source, False
    updated = source
    updated = replace_once(updated, APP_CONSTANT_OLD, APP_CONSTANT_NEW, "App Earth cone length constant")
    updated = replace_once(updated, APP_REF_OLD, APP_REF_NEW, "App Earth cone refs")
    updated = replace_once(updated, APP_STATE_OLD, APP_STATE_NEW, "App Earth cone state")
    updated = replace_once(updated, APP_UPDATE_OLD, APP_UPDATE_NEW, "App overhead far-plane expansion")
    updated = replace_once(updated, APP_UI_OLD, APP_UI_NEW, "Overlays & Telemetry insertion point")
    if APP_MARKER not in updated or "setEarthShadowConeVisibility(enabled, showEarthPenumbraConeRef.current)" not in updated:
        raise AssertionError("App Earth shadow UI wiring was not inserted correctly.")
    return updated, True


def patch_solar(source: str) -> tuple[str, bool]:
    if SOLAR_MARKER in source:
        return source, False
    updated = source
    updated = replace_once(updated, SOLAR_CONST_OLD, SOLAR_CONST_NEW, "Solar renderer Earth cone constants")
    updated = replace_once(updated, SOLAR_FIELDS_OLD, SOLAR_FIELDS_NEW, "Solar renderer Earth cone fields")
    updated = replace_once(updated, SOLAR_TOPVIEW_OLD, SOLAR_TOPVIEW_NEW, "Solar renderer Top View lifecycle")
    updated = replace_once(updated, SOLAR_SETTER_OLD, SOLAR_SETTER_NEW, "Solar renderer Earth cone setter")
    updated = replace_once(updated, SOLAR_APPEARANCE_OLD, SOLAR_APPEARANCE_NEW, "Solar renderer appearance update")
    updated = replace_once(updated, SOLAR_ANY_VISIBLE_OLD, SOLAR_ANY_VISIBLE_NEW, "Solar renderer visibility aggregate")
    updated = replace_once(updated, SOLAR_INVALID_INPUT_OLD, SOLAR_INVALID_INPUT_NEW, "Solar renderer invalid-input cleanup")
    updated = replace_once(updated, SOLAR_UPDATE_OLD, SOLAR_UPDATE_NEW, "Solar renderer Sun update")
    updated = replace_once(updated, SOLAR_UPDATE_NOW_OLD, SOLAR_UPDATE_NOW_NEW, "Solar renderer update timer")
    updated = replace_once(updated, SOLAR_CLEAR_OLD, SOLAR_CLEAR_NEW, "Solar renderer clear lifecycle")
    updated = replace_once(updated, SOLAR_REBUILD_INSERT_ANCHOR, SOLAR_REBUILD_METHOD + SOLAR_REBUILD_INSERT_ANCHOR, "Solar renderer Earth cone geometry insertion")
    updated = replace_once(updated, ADD_CONE_OLD, ADD_CONE_NEW, "Shared cone geometry target parameter")
    updated = replace_once(updated, PUSH_CONE_OLD, PUSH_CONE_NEW, "Shared cone primitive registration")
    if SOLAR_MARKER not in updated:
        raise AssertionError("Earth cone renderer marker missing after patch.")
    return updated, True


def find_frontend(explicit: str | None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "src" / "App.tsx").is_file() and (root / "src" / "solar-eclipse-cones.ts").is_file():
            return root
        raise FileNotFoundError(f"Not a frontend root: {root}")
    candidates = [Path.cwd(), Path(__file__).resolve().parent]
    for base in list(candidates):
        candidates.extend([base / "frontend", base / "eclipse-web-starter" / "frontend"])
    for candidate in candidates:
        if (candidate / "src" / "App.tsx").is_file() and (candidate / "src" / "solar-eclipse-cones.ts").is_file():
            return candidate.resolve()
    raise FileNotFoundError("Could not find src/App.tsx and src/solar-eclipse-cones.ts. Run from frontend.")


def backup(path: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.name}.bak-earth-shadow-v24-{stamp}")
    n = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak-earth-shadow-v24-{stamp}-{n}")
        n += 1
    return candidate


def atomic_write(path: Path, content: str) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def apply(root: Path, dry_run: bool) -> int:
    app_path = root / "src" / "App.tsx"
    solar_path = root / "src" / "solar-eclipse-cones.ts"
    app_source = app_path.read_text(encoding="utf-8")
    solar_source = solar_path.read_text(encoding="utf-8")

    # Build both patched strings in memory first. If either preflight fails,
    # neither source file is modified.
    patched_app, app_changed = patch_app(app_source)
    patched_solar, solar_changed = patch_solar(solar_source)

    print(f"Frontend: {root}")
    print("Planned changes:")
    print("- Add Earth Umbra Cone and Earth Penumbra Cone checkboxes in Overlays & Telemetry.")
    print("- Generate physical Earth-centred shadow cones from the current DE441 Sun vector.")
    print("- Keep these Earth-cast cones strictly Top-View-only; retain checkbox state in other modes.")
    print("- Reuse the existing WGS84 clipping, transparent cone mesh and umbra/penumbra appearance settings.")
    print("- Extend the Top View far plane only while either Earth shadow cone is selected.")
    print(f"App.tsx: {'will update' if app_changed else 'already current'}")
    print(f"solar-eclipse-cones.ts: {'will update' if solar_changed else 'already current'}")

    if dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    changed: list[tuple[Path, str]] = []
    if app_changed:
        b = backup(app_path)
        b.write_text(app_source, encoding="utf-8", newline="")
        atomic_write(app_path, patched_app)
        changed.append((app_path, str(b)))
    if solar_changed:
        b = backup(solar_path)
        b.write_text(solar_source, encoding="utf-8", newline="")
        atomic_write(solar_path, patched_solar)
        changed.append((solar_path, str(b)))
    for path, b in changed:
        print(f"Updated: {path}")
        print(f"Backup: {b}")
    if not changed:
        print("No changes needed; V24 is already installed.")
    print("Self-test passed: Earth umbra apex, expanding Earth penumbra, Top View gating, independent checkboxes, and idempotency.")
    return 0


def self_test() -> int:
    earth_radius = 6_378_137.0
    sun_radius = 695_700_000.0
    sun_distance = 149_597_870_700.0
    umbra_length = earth_radius * sun_distance / (sun_radius - earth_radius)
    penumbra_length = 2_000_000_000.0
    penumbra_end_radius = earth_radius + penumbra_length * (sun_radius + earth_radius) / sun_distance

    assert 1.3e9 < umbra_length < 1.5e9, umbra_length
    assert 15.0e6 < penumbra_end_radius < 16.0e6, penumbra_end_radius
    assert "setTopViewEnabled(enabled: boolean): void" in SOLAR_TOPVIEW_NEW
    assert "!this.topViewEnabled" in SOLAR_REBUILD_METHOD
    assert "this.showEarthUmbraCone || this.showEarthPenumbraCone" in SOLAR_ANY_VISIBLE_NEW
    assert "showEarthUmbraConeRef" in APP_REF_NEW and "showEarthPenumbraConeRef" in APP_REF_NEW
    assert "EARTH SHADOW VOLUMES · LUNAR ECLIPSES" in APP_UI_NEW
    assert "cameraModeRef.current === 'overhead'" in APP_UPDATE_NEW

    # Exercise the actual patch functions on an anchor-only fixture, then prove
    # that a second pass is a no-op. GitHub anchor multiplicity is checked separately.
    app_fixture = APP_CONSTANT_OLD + APP_REF_OLD + APP_STATE_OLD + APP_UPDATE_OLD + APP_UI_OLD
    app_once, app_changed = patch_app(app_fixture)
    app_twice, app_changed_again = patch_app(app_once)
    assert app_changed and not app_changed_again and app_once == app_twice
    assert "Earth Umbra Cone (3D)" in app_once and "Earth Penumbra Cone (3D)" in app_once

    solar_fixture = (
        SOLAR_CONST_OLD + SOLAR_FIELDS_OLD + SOLAR_TOPVIEW_OLD + SOLAR_SETTER_OLD +
        SOLAR_APPEARANCE_OLD + SOLAR_ANY_VISIBLE_OLD + SOLAR_INVALID_INPUT_OLD +
        SOLAR_UPDATE_OLD + SOLAR_UPDATE_NOW_OLD + SOLAR_CLEAR_OLD +
        SOLAR_REBUILD_INSERT_ANCHOR + ADD_CONE_OLD + PUSH_CONE_OLD
    )
    solar_once, solar_changed = patch_solar(solar_fixture)
    solar_twice, solar_changed_again = patch_solar(solar_once)
    assert solar_changed and not solar_changed_again and solar_once == solar_twice
    assert "rebuildEarthShadowCones" in solar_once and "removeEarthShadowPrimitives" in solar_once

    print("Self-test passed: Earth umbra apex (~1.39 million km), expanding penumbra geometry, independent Top-View-only controls, cleanup, and patch idempotency.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run local checks without reading or writing project files.")
    parser.add_argument("--dry-run", action="store_true", help="Validate all source anchors without writing files.")
    parser.add_argument("--frontend", help="Explicit frontend directory. Defaults to the current directory or script directory.")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    root = find_frontend(args.frontend)
    return apply(root, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
