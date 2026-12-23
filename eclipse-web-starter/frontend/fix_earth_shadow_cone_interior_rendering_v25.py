#!/usr/bin/env python3
"""V25: remove Earth-shadow cone spokes when the camera is inside the volume.

Run from the frontend directory:
  python3 fix_earth_shadow_cone_interior_rendering_v25.py --self-test
  python3 fix_earth_shadow_cone_interior_rendering_v25.py --dry-run
  python3 fix_earth_shadow_cone_interior_rendering_v25.py

This patches only src/solar-eclipse-cones.ts. The existing Moon-cast solar
shadow cones keep their original clipping and mesh generation behaviour.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import tempfile
from pathlib import Path

APP_V24_MARKER = "EARTH_UMBRA_PENUMBRA_OVERLAY_CONTROLS_V24"
SOLAR_V24_MARKER = "EARTH_UMBRA_PENUMBRA_GEOMETRY_V24"
SOLAR_V25_MARKER = "EARTH_SHADOW_INTERIOR_RENDER_FIX_V25"

SOLAR_CONSTANT_OLD = "const EARTH_SHADOW_CONE_LENGTH_M = 2_000_000_000.0;\n"
SOLAR_CONSTANT_NEW = SOLAR_CONSTANT_OLD + (
    "// Keep the shadow sidewall outside WGS84 so an interior camera sees one continuous shell.\n"
    "const EARTH_SHADOW_START_OFFSET_M = 250_000.0;\n"
)

CONE_TYPE_OLD = """type ConeDefinition = {
  start: Cartesian3;
  end: Cartesian3;
  startRadiusM: number;
  endRadiusM: number;
  segments: number;
  clipToEarth: boolean;
  color: Color;
};
"""
CONE_TYPE_NEW = """type ConeDefinition = {
  start: Cartesian3;
  end: Cartesian3;
  startRadiusM: number;
  endRadiusM: number;
  segments: number;
  clipToEarth: boolean;
  color: Color;
  /** Scale the cross-section to the projected WGS84 silhouette ellipse. */
  wgs84SilhouetteScale?: boolean;
  /** Earth-shadow shells have no flat start cap. */
  closeStartCap?: boolean;
};
"""

FINITE_CARTESIAN_OLD = """function finiteCartesian(value: Cartesian3 | undefined): value is Cartesian3 {
  return Boolean(value) && Number.isFinite(value!.x) && Number.isFinite(value!.y) && Number.isFinite(value!.z);
}
"""
FINITE_CARTESIAN_NEW = FINITE_CARTESIAN_OLD + """
// EARTH_SHADOW_INTERIOR_RENDER_FIX_V25
// The orthographic silhouette of an oblate WGS84 ellipsoid is an ellipse in
// the plane normal to the shadow axis. Return its radial scale relative to A.
function wgs84ShadowSilhouetteScale(radial: Cartesian3): number {
  const projectedRadiusSquared =
    WGS84_A_M * WGS84_A_M * (radial.x * radial.x + radial.y * radial.y) +
    WGS84_B_M * WGS84_B_M * radial.z * radial.z;
  return Math.sqrt(Math.max(0, projectedRadiusSquared)) / WGS84_A_M;
}
"""

RAY_START_OLD = """    const rayStart = new Cartesian3(
      definition.start.x + radial.x * definition.startRadiusM,
      definition.start.y + radial.y * definition.startRadiusM,
      definition.start.z + radial.z * definition.startRadiusM,
    );
    const theoreticalEnd = new Cartesian3(
      definition.end.x + radial.x * definition.endRadiusM,
      definition.end.y + radial.y * definition.endRadiusM,
      definition.end.z + radial.z * definition.endRadiusM,
    );
"""
RAY_START_NEW = """    const silhouetteScale = definition.wgs84SilhouetteScale
      ? wgs84ShadowSilhouetteScale(radial)
      : 1.0;
    const localStartRadiusM = definition.startRadiusM * silhouetteScale;
    const localEndRadiusM = definition.endRadiusM * silhouetteScale;
    const rayStart = new Cartesian3(
      definition.start.x + radial.x * localStartRadiusM,
      definition.start.y + radial.y * localStartRadiusM,
      definition.start.z + radial.z * localStartRadiusM,
    );
    const theoreticalEnd = new Cartesian3(
      definition.end.x + radial.x * localEndRadiusM,
      definition.end.y + radial.y * localEndRadiusM,
      definition.end.z + radial.z * localEndRadiusM,
    );
"""

NORMAL_OLD = """      const normal = new Cartesian3(
        radial.x - axis.x * slope,
        radial.y - axis.y * slope,
        radial.z - axis.z * slope,
      );
"""
NORMAL_NEW = """      const localSlope = slope * (definition.wgs84SilhouetteScale
        ? wgs84ShadowSilhouetteScale(radial)
        : 1.0);
      const normal = new Cartesian3(
        radial.x - axis.x * localSlope,
        radial.y - axis.y * localSlope,
        radial.z - axis.z * localSlope,
      );
"""

CAP_OLD = """  // Close the Moon-facing/apex end so the translucent cone reads as a volume,
  // not as a loose ribbon. It is clipped with the same ellipsoid routine.
  const capNormal = new Cartesian3(-axis.x, -axis.y, -axis.z);
  const capCenter: ConeMeshVertex = {
    position: Cartesian3.clone(definition.start, new Cartesian3()),
    normal: capNormal,
  };
  const startRing = sideRings[0];
  for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
    const next = (angularIndex + 1) % angularSegments;
    const a: ConeMeshVertex = { position: startRing[angularIndex].position, normal: capNormal };
    const b: ConeMeshVertex = { position: startRing[next].position, normal: capNormal };
    appendClippedTriangle(capCenter, a, b);
  }
"""
CAP_NEW = """  if (definition.closeStartCap !== false) {
    // Close the Moon-facing/apex end for the existing solar-eclipse cones.
    // Earth-shadow shells intentionally omit this disk: the camera may be
    // inside the volume, and a clipped start cap creates radial wedge artifacts.
    const capNormal = new Cartesian3(-axis.x, -axis.y, -axis.z);
    const capCenter: ConeMeshVertex = {
      position: Cartesian3.clone(definition.start, new Cartesian3()),
      normal: capNormal,
    };
    const startRing = sideRings[0];
    for (let angularIndex = 0; angularIndex < angularSegments; angularIndex += 1) {
      const next = (angularIndex + 1) % angularSegments;
      const a: ConeMeshVertex = { position: startRing[angularIndex].position, normal: capNormal };
      const b: ConeMeshVertex = { position: startRing[next].position, normal: capNormal };
      appendClippedTriangle(capCenter, a, b);
    }
  }
"""

EARTH_CENTRE_OLD = "    const earthCentre = new Cartesian3(0, 0, 0);\n"

PENUMBRA_OLD = """    if (this.showEarthPenumbraCone && this.penumbraColor.alpha > 0) {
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
"""
PENUMBRA_NEW = """    if (this.showEarthPenumbraCone && this.penumbraColor.alpha > 0) {
      const endDistanceM = EARTH_SHADOW_CONE_LENGTH_M;
      const penumbraSlope = (sunRadiusM + WGS84_A_M) / sunDistanceM;
      const startDistanceM = EARTH_SHADOW_START_OFFSET_M;
      const startRadiusM = WGS84_A_M + startDistanceM * penumbraSlope;
      const endRadiusM = WGS84_A_M + endDistanceM * penumbraSlope;
      const start = Cartesian3.multiplyByScalar(awayFromSun, startDistanceM, new Cartesian3());
      const end = Cartesian3.multiplyByScalar(awayFromSun, endDistanceM, new Cartesian3());
      this.addCone({
        start,
        end,
        startRadiusM,
        endRadiusM,
        segments: 128,
        // This shell starts outside the globe's projected silhouette; do not
        // feed Earth-origin generators through the Moon-cone first-hit clipper.
        clipToEarth: false,
        color: this.penumbraColor,
        wgs84SilhouetteScale: true,
        closeStartCap: false,
      }, this.earthShadowPrimitives);
    }
"""

UMBRA_OLD = """    if (this.showEarthUmbraCone && this.umbraColor.alpha > 0) {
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
"""
UMBRA_NEW = """    if (this.showEarthUmbraCone && this.umbraColor.alpha > 0) {
      // Similar triangles: the umbra narrows to a real apex behind Earth.
      const umbraLengthM = (WGS84_A_M * sunDistanceM) / (sunRadiusM - WGS84_A_M);
      if (Number.isFinite(umbraLengthM) && umbraLengthM > EARTH_SHADOW_START_OFFSET_M) {
        const startDistanceM = EARTH_SHADOW_START_OFFSET_M;
        const umbraSlope = (sunRadiusM - WGS84_A_M) / sunDistanceM;
        const startRadiusM = WGS84_A_M - startDistanceM * umbraSlope;
        const start = Cartesian3.multiplyByScalar(awayFromSun, startDistanceM, new Cartesian3());
        const end = Cartesian3.multiplyByScalar(awayFromSun, umbraLengthM, new Cartesian3());
        this.addCone({
          start,
          end,
          startRadiusM,
          endRadiusM: 0,
          segments: 128,
          clipToEarth: false,
          color: this.umbraColor,
          wgs84SilhouetteScale: true,
          closeStartCap: false,
        }, this.earthShadowPrimitives);
      }
    }
"""


def replace_once(source: str, old: str, new: str, name: str) -> str:
    count = source.count(old)
    if count != 1:
        raise ValueError(f"{name}: expected one exact anchor, found {count}. No files were written.")
    return source.replace(old, new, 1)


def patch_solar(source: str) -> tuple[str, bool]:
    if SOLAR_V25_MARKER in source:
        return source, False
    if SOLAR_V24_MARKER not in source:
        raise ValueError("V24 Earth shadow cones are not installed in solar-eclipse-cones.ts. No files were written.")

    updated = source
    updated = replace_once(updated, SOLAR_CONSTANT_OLD, SOLAR_CONSTANT_NEW, "Earth shadow start offset")
    updated = replace_once(updated, CONE_TYPE_OLD, CONE_TYPE_NEW, "optional silhouette/cap mesh settings")
    updated = replace_once(updated, FINITE_CARTESIAN_OLD, FINITE_CARTESIAN_NEW, "WGS84 silhouette helper")
    updated = replace_once(updated, RAY_START_OLD, RAY_START_NEW, "elliptical Earth shadow rings")
    updated = replace_once(updated, NORMAL_OLD, NORMAL_NEW, "elliptical cone normals")
    updated = replace_once(updated, CAP_OLD, CAP_NEW, "optional cone start cap")
    updated = replace_once(updated, PENUMBRA_OLD, PENUMBRA_NEW, "Earth penumbra start outside globe")
    updated = replace_once(updated, UMBRA_OLD, UMBRA_NEW, "Earth umbra start outside globe")
    updated = replace_once(updated, EARTH_CENTRE_OLD, "", "remove obsolete Earth-centre cap origin")

    if SOLAR_V25_MARKER not in updated or "clipToEarth: false" not in PENUMBRA_NEW or "closeStartCap: false" not in UMBRA_NEW:
        raise AssertionError("V25 Earth shadow rendering patch was not inserted correctly.")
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
    candidate = path.with_name(f"{path.name}.bak-earth-shadow-v25-{stamp}")
    n = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak-earth-shadow-v25-{stamp}-{n}")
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

    if APP_V24_MARKER not in app_source:
        raise ValueError("V24 Earth shadow checkboxes are not installed in App.tsx. No files were written.")

    patched_solar, changed = patch_solar(solar_source)
    print(f"Frontend: {root}")
    print("Planned changes:")
    print("- Start Earth umbra/penumbra shells just beyond the globe's tangent envelope.")
    print("- Use the WGS84 projected silhouette ellipse instead of a circular equatorial base.")
    print("- Disable first-impact Earth clipping only for the Earth-origin shadow shells.")
    print("- Remove the clipped start cap that can show as radial wedges from inside the volume.")
    print("- Leave the existing Moon-cast solar-eclipse cones unchanged.")
    print(f"solar-eclipse-cones.ts: {'will update' if changed else 'already current'}")
    if dry_run:
        print("Dry-run passed. No files were written.")
        return 0

    if changed:
        backup_path = backup(solar_path)
        backup_path.write_text(solar_source, encoding="utf-8", newline="")
        atomic_write(solar_path, patched_solar)
        print(f"Updated: {solar_path}")
        print(f"Backup: {backup_path}")
    else:
        print("No changes needed; V25 is already installed.")
    print("Patch applied. Run npm run build to verify the TypeScript/Cesium build.")
    return 0


def self_test() -> int:
    earth_a = 6_378_137.0
    earth_b = 6_356_752.314245
    sun_radius = 695_700_000.0
    sun_distance = 149_597_870_700.0
    offset = 250_000.0
    umbra_slope = (sun_radius - earth_a) / sun_distance
    penumbra_slope = (sun_radius + earth_a) / sun_distance
    umbra_start_radius = earth_a - offset * umbra_slope
    penumbra_start_radius = earth_a + offset * penumbra_slope
    umbra_apex = earth_a / umbra_slope
    penumbra_end_radius = earth_a + 2_000_000_000.0 * penumbra_slope

    assert 1.3e9 < umbra_apex < 1.5e9, umbra_apex
    assert umbra_start_radius < earth_a and umbra_start_radius > earth_b
    assert penumbra_start_radius > earth_a
    assert 15.0e6 < penumbra_end_radius < 16.0e6, penumbra_end_radius
    assert "wgs84ShadowSilhouetteScale(radial)" in RAY_START_NEW
    assert "localSlope" in NORMAL_NEW
    assert "clipToEarth: false" in PENUMBRA_NEW and "clipToEarth: false" in UMBRA_NEW
    assert "closeStartCap: false" in PENUMBRA_NEW and "closeStartCap: false" in UMBRA_NEW
    assert "if (definition.closeStartCap !== false)" in CAP_NEW

    # Exercise exact-anchor replacement and prove the operation is idempotent.
    fixture = (
        SOLAR_CONSTANT_OLD + CONE_TYPE_OLD + FINITE_CARTESIAN_OLD + RAY_START_OLD +
        NORMAL_OLD + CAP_OLD + EARTH_CENTRE_OLD + PENUMBRA_OLD + UMBRA_OLD + SOLAR_V24_MARKER
    )
    once, changed = patch_solar(fixture)
    twice, changed_again = patch_solar(once)
    assert changed and not changed_again and once == twice
    assert SOLAR_V25_MARKER in once
    print("Self-test passed: WGS84 elliptical silhouette, offset outside the globe, no Earth clipping/cap on Earth shells, physical umbra apex, and patch idempotency.")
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
