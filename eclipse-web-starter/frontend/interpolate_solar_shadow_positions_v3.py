#!/usr/bin/env python3
"""Replace stepped terrain-shadow polygon rebuilds with a frame-updated depth shader.

Run from eclipse-web-starter/frontend:
    python3 interpolate_solar_shadow_positions_v3.py

The DE440 Sun/Moon positions are already interpolated by App.tsx every simulation
frame. This patch makes the terrain projection consume those exact per-frame
positions in a Cesium PostProcessStage, rather than rebuilding asynchronous
GroundPrimitives at intervals. The 3D cone renderer and its appearance controls
remain intact.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parent
MODULE = ROOT / "src" / "solar-eclipse-cones.ts"
MARKER = "SOLAR_SHADOW_FRAME_INTERPOLATION_V3"
REQUIRED_MARKER = "SOLAR_SHADOW_GROUND_PROJECTIONS_AND_STYLE_V1"


def fail(label: str, detail: str) -> RuntimeError:
    return RuntimeError(f"{label}: {detail}")


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise fail(label, f"expected exactly one matching source block, found {count}")
    return source.replace(old, new, 1)


IMPORT_BLOCK = """import {
  BoundingSphere,
  Cartesian3,
  Color,
  ColorGeometryInstanceAttribute,
  ComponentDatatype,
  Geometry,
  GeometryAttribute,
  GeometryInstance,
  PerInstanceColorAppearance,
  PostProcessStage,
  Primitive,
  PrimitiveType,
  type Viewer,
} from 'cesium';"""

GROUND_SHADER = r'''const GROUND_SHADOW_FRAGMENT_SHADER = String.raw`
uniform sampler2D colorTexture;
in vec2 v_textureCoordinates;

uniform vec3 u_sunEcef;
uniform vec3 u_moonEcef;
uniform float u_sunRadiusM;
uniform float u_moonRadiusM;
uniform vec4 u_umbraColor;
uniform vec4 u_penumbraColor;
uniform float u_showUmbra;
uniform float u_showPenumbra;

const float SHADOW_PI = 3.14159265358979323846;
const float SHADOW_WGS84_A = 6378137.0;
const float SHADOW_WGS84_B = 6356752.314245;

float circleOverlapArea(float r1, float r2, float separation)
{
    if (separation >= r1 + r2) return 0.0;
    if (separation <= abs(r1 - r2)) {
        float containedRadius = min(r1, r2);
        return SHADOW_PI * containedRadius * containedRadius;
    }

    float d2 = separation * separation;
    float r12 = r1 * r1;
    float r22 = r2 * r2;
    float angle1 = acos(clamp((d2 + r12 - r22) / (2.0 * separation * r1), -1.0, 1.0));
    float angle2 = acos(clamp((d2 + r22 - r12) / (2.0 * separation * r2), -1.0, 1.0));
    float radicand = max(0.0,
        (-separation + r1 + r2) * (separation + r1 - r2) *
        (separation - r1 + r2) * (separation + r1 + r2));
    return r12 * angle1 + r22 * angle2 - 0.5 * sqrt(radicand);
}

void main(void)
{
    vec4 sceneColor = texture(colorTexture, v_textureCoordinates);

    // Cesium's globe-depth buffer contains the visible globe surface depth.
    // It lets the shader reconstruct the exact terrain/surface point for this
    // pixel, so the shadow is evaluated at the current rendered location.
    vec2 depthUv = (gl_FragCoord.xy - czm_viewport.xy) / czm_viewport.zw;
    float globeDepth = czm_unpackDepth(texture(czm_globeDepthTexture, depthUv));
    if (globeDepth <= 0.0) {
        out_FragColor = sceneColor;
        return;
    }

    vec4 positionEC = czm_windowToEyeCoordinates(gl_FragCoord.xy, globeDepth);
    vec4 positionWC4 = czm_inverseView * positionEC;
    if (abs(positionWC4.w) < 1.0e-12) {
        out_FragColor = sceneColor;
        return;
    }
    vec3 surfaceEcef = positionWC4.xyz / positionWC4.w;

    vec3 sunVector = u_sunEcef - surfaceEcef;
    vec3 moonVector = u_moonEcef - surfaceEcef;
    float sunDistance = length(sunVector);
    float moonDistance = length(moonVector);
    if (sunDistance <= u_sunRadiusM || moonDistance <= u_moonRadiusM || moonDistance >= sunDistance) {
        out_FragColor = sceneColor;
        return;
    }

    vec3 sunDirection = sunVector / sunDistance;
    vec3 moonDirection = moonVector / moonDistance;

    // Only shade illuminated surface points. The geodetic ellipsoid normal is
    // stable on terrain and avoids shadows appearing on the night hemisphere.
    vec3 geodeticNormal = normalize(vec3(
        surfaceEcef.x / (SHADOW_WGS84_A * SHADOW_WGS84_A),
        surfaceEcef.y / (SHADOW_WGS84_A * SHADOW_WGS84_A),
        surfaceEcef.z / (SHADOW_WGS84_B * SHADOW_WGS84_B)
    ));
    if (dot(geodeticNormal, sunDirection) <= 0.0) {
        out_FragColor = sceneColor;
        return;
    }

    float sunAngularRadius = asin(clamp(u_sunRadiusM / sunDistance, 0.0, 0.999999));
    float moonAngularRadius = asin(clamp(u_moonRadiusM / moonDistance, 0.0, 0.999999));
    float separation = acos(clamp(dot(sunDirection, moonDirection), -1.0, 1.0));
    if (separation >= sunAngularRadius + moonAngularRadius) {
        out_FragColor = sceneColor;
        return;
    }

    float overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    float coverage = clamp(overlap / (SHADOW_PI * sunAngularRadius * sunAngularRadius), 0.0, 1.0);
    float coverageAA = max(fwidth(coverage), 1.0e-5);
    float smoothCoverage = smoothstep(0.0, coverageAA, coverage);

    // The total umbra exists only where the Moon's apparent disc fully
    // contains the Sun's disc. A derivative-sized edge keeps it anti-aliased.
    float containmentMargin = moonAngularRadius - separation - sunAngularRadius;
    float containmentAA = max(fwidth(containmentMargin), 1.0e-7);
    float umbraMask = smoothstep(-containmentAA, containmentAA, containmentMargin);

    vec3 shaded = sceneColor.rgb;
    if (u_showPenumbra > 0.5 && u_penumbraColor.a > 0.0) {
        float partialMask = smoothCoverage;
        if (u_showUmbra > 0.5) partialMask *= (1.0 - umbraMask);
        float alpha = clamp(u_penumbraColor.a * partialMask, 0.0, 1.0);
        shaded = mix(shaded, czm_gammaCorrect(u_penumbraColor.rgb), alpha);
    }
    if (u_showUmbra > 0.5 && u_umbraColor.a > 0.0) {
        float alpha = clamp(u_umbraColor.a * umbraMask, 0.0, 1.0);
        shaded = mix(shaded, czm_gammaCorrect(u_umbraColor.rgb), alpha);
    }

    out_FragColor = vec4(shaded, sceneColor.a);
}
`;'''


def replace_method(source: str, method_start: str, next_method_start: str, replacement: str, label: str) -> str:
    first = source.find(method_start)
    if first < 0:
        raise fail(label, "start anchor not found")
    second = source.find(next_method_start, first + len(method_start))
    if second < 0:
        raise fail(label, "end anchor not found")
    if source.find(method_start, first + len(method_start)) >= 0:
        raise fail(label, "multiple start anchors found")
    return source[:first] + replacement + source[second:]


def patch_module(source: str) -> str:
    if MARKER in source:
        return source
    if REQUIRED_MARKER not in source:
        raise fail("Shadow module version", f"expected marker {REQUIRED_MARKER} was not found")

    # Replace imports with the minimal Cesium API needed by the 3D mesh and the
    # new frame-updated post-process projection. This also removes the old
    # GroundPrimitive / PolygonGeometry dependencies entirely.
    match = re.search(r"^import \{\n.*?^\} from 'cesium';", source, re.MULTILINE | re.DOTALL)
    if not match:
        raise fail("Cesium imports", "could not locate the module import block")
    source = source[:match.start()] + IMPORT_BLOCK + source[match.end():]
    source = replace_once(
        source,
        " * Physical solar-eclipse volumes and independent terrain-clamped ground footprints.\n *\n"
        " * Inputs are physical, global ECEF positions from the frontend DE440 interpolation.\n"
        " * The 3D volumes are ordinary Cesium primitives; the 2D footprints are\n"
        " * GroundPrimitives classified against TERRAIN only, so they drape over the\n"
        " * terrain surface without colouring building roofs or other 3D Tiles.\n",
        " * Physical 3D eclipse volumes and frame-interpolated screen-space ground shadows.\n *\n"
        " * Inputs are physical ECEF positions interpolated from the frontend's DE440\n"
        " * sample window. The 2D projection is evaluated on every Cesium render using\n"
        " * the visible globe-depth buffer; the 3D cones retain their independent meshes.\n",
        "Update module documentation for shader-based ground projection",
    )

    # Remove obsolete CPU polygon-projection constants; the ground projection
    # is now evaluated directly against the current globe depth on every frame.
    source = re.sub(
        r"^const GROUND_(?:REBUILD_EPSILON_M|REBUILD_INTERVAL_MS|PROJECTION_SEGMENTS|PROJECTION_RADIAL_STEPS|PROJECTION_GRANULARITY) = .*?;\n",
        "",
        source,
        flags=re.MULTILINE,
    )

    source = replace_once(
        source,
        "const DEFAULT_PENUMBRA_CSS = '#33291B';\n",
        "const DEFAULT_PENUMBRA_CSS = '#33291B';\n\n" + GROUND_SHADER + "\n",
        "Insert frame-updated ground shadow shader",
    )

    # Remove the old Earth-ray polygon sampler. It was the source of the
    # asynchronous GroundPrimitive rebuild cadence and position stepping.
    start = source.find("function createGroundFootprint(")
    end = source.find("export class SolarEclipseShadowCones {", start)
    if start < 0 or end < 0:
        raise fail("Legacy footprint generator", "could not locate createGroundFootprint() and class boundary")
    source = source[:start] + source[end:]
    source = source.replace(
        """/**
 * Sample rays throughout the physical shadow cross-section and intersect them
 * with WGS84. A local azimuthal-equidistant chart + convex hull turns the hit
 * cloud into a closed terrain polygon. Unlike connecting only the outer tangent
 * rays, this also handles partial footprints clipped by the Earth's limb.
 */
export class SolarEclipseShadowCones {""",
        """/**
 * Physical 3D eclipse volumes plus continuous screen-space terrain projection.
 * Ground-shadow coverage is evaluated from the interpolated DE440 ECEF positions
 * on every Cesium render, using the visible globe-depth buffer for surface points.
 */
export class SolarEclipseShadowCones {""",
        1,
    )

    source = replace_once(
        source,
        "  private conePrimitives: Primitive[] = [];\n"
        "  private groundPrimitives: GroundPrimitive[] = [];\n"
        "  private pendingGroundPrimitives: GroundPrimitive[] = [];\n"
        "  private pendingGroundReadyHandler: (() => void) | null = null;\n"
        "  private pendingGroundGeneration = 0;\n",
        "  private conePrimitives: Primitive[] = [];\n"
        "  private groundProjectionStage: PostProcessStage | null = null;\n",
        "Replace terrain polygon collections with one continuous post-process stage",
    )

    source = replace_once(
        source,
        "  private lastGroundSun: Cartesian3 | null = null;\n"
        "  private lastGroundMoon: Cartesian3 | null = null;\n"
        "  private lastGroundSunRadiusKm = 0;\n"
        "  private lastGroundMoonRadiusKm = 0;\n"
        "  private lastGroundBuildAt = 0;\n\n",
        "",
        "Remove stepped ground-rebuild snapshots",
    )

    source = replace_once(
        source,
        "  constructor(viewer: Viewer) {\n"
        "    this.viewer = viewer;\n"
        "  }",
        "  constructor(viewer: Viewer) {\n"
        "    this.viewer = viewer;\n"
        "    const groundStage = viewer.scene.postProcessStages.add(new PostProcessStage({\n"
        "      name: 'solar-eclipse-ground-projection-live',\n"
        "      fragmentShader: GROUND_SHADOW_FRAGMENT_SHADER,\n"
        "      uniforms: {\n"
        "        u_sunEcef: () => this.latestSun ?? Cartesian3.ZERO,\n"
        "        u_moonEcef: () => this.latestMoon ?? Cartesian3.ZERO,\n"
        "        u_sunRadiusM: () => this.latestSunRadiusKm * 1000,\n"
        "        u_moonRadiusM: () => this.latestMoonRadiusKm * 1000,\n"
        "        u_umbraColor: () => this.umbraColor,\n"
        "        u_penumbraColor: () => this.penumbraColor,\n"
        "        u_showUmbra: () => this.showUmbraGroundProjection ? 1.0 : 0.0,\n"
        "        u_showPenumbra: () => this.showPenumbraGroundProjection ? 1.0 : 0.0,\n"
        "      },\n"
        "    }));\n"
        "    groundStage.enabled = false;\n"
        "    this.groundProjectionStage = groundStage;\n"
        "  }",
        "Create the continuous Cesium post-process projection",
    )

    source = replace_method(
        source,
        "  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean): void {",
        "  setAppearance(settings: SolarShadowAppearance): void {",
        "  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean): void {\n"
        "    this.showUmbraGroundProjection = showUmbra;\n"
        "    this.showPenumbraGroundProjection = showPenumbra;\n"
        "    this.updateGroundProjectionStage();\n"
        "    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();\n"
        "  }\n\n",
        "Make ground projection toggles enable the live shader immediately",
    )

    source = replace_method(
        source,
        "  setAppearance(settings: SolarShadowAppearance): void {",
        "  update(\n    sunEcef:",
        "  setAppearance(settings: SolarShadowAppearance): void {\n"
        "    const nextUmbra = parseAppearanceColor(settings.umbraColor, settings.umbraOpacity, DEFAULT_UMBRA_CSS);\n"
        "    const nextPenumbra = parseAppearanceColor(settings.penumbraColor, settings.penumbraOpacity, DEFAULT_PENUMBRA_CSS);\n"
        "    const changed = !Color.equals(this.umbraColor, nextUmbra) || !Color.equals(this.penumbraColor, nextPenumbra);\n"
        "    if (!changed) return;\n"
        "    this.umbraColor = nextUmbra;\n"
        "    this.penumbraColor = nextPenumbra;\n"
        "    // Ground-stage uniforms read these colour objects every rendered frame.\n"
        "    // Only the comparatively small 3D cone meshes need rebuilding here.\n"
        "    this.rebuildCones();\n"
        "    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();\n"
        "  }\n\n",
        "Make appearance controls update shader uniforms without rebuilding terrain",
    )

    update_method = """  update(
    sunEcef: Cartesian3 | undefined,
    moonEcef: Cartesian3 | undefined,
    sunRadiusKm: number,
    moonRadiusKm: number,
  ): void {
    if (this.viewer.isDestroyed()) return;
    const anyVisible = this.showUmbraCone || this.showPenumbraCone ||
      this.showUmbraGroundProjection || this.showPenumbraGroundProjection;

    if (!finiteCartesian(sunEcef) || !finiteCartesian(moonEcef)) {
      this.latestSun = null;
      this.latestMoon = null;
      this.updateGroundProjectionStage();
      this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      return;
    }

    // App.tsx supplies Sun/Moon ECEF positions interpolated from the DE440
    // sample window on every simulation frame. Keep the newest frame snapshot;
    // the PostProcessStage reads it on every Cesium render, without quantising
    // the ground projection into asynchronous polygon rebuild steps.
    this.latestSun = Cartesian3.clone(sunEcef, new Cartesian3());
    this.latestMoon = Cartesian3.clone(moonEcef, new Cartesian3());
    this.latestSunRadiusKm = Number.isFinite(sunRadiusKm) && sunRadiusKm > 0 ? sunRadiusKm : 695_700;
    this.latestMoonRadiusKm = Number.isFinite(moonRadiusKm) && moonRadiusKm > 0 ? moonRadiusKm : 1_737.4;
    this.updateGroundProjectionStage();

    if (!anyVisible) return;
    if (!this.showUmbraCone && !this.showPenumbraCone) {
      if (this.conePrimitives.length > 0) this.removeConePrimitives();
      this.lastConeSun = null;
      this.lastConeMoon = null;
      return;
    }

    const now = performance.now();
    const coneMoved = !this.lastConeSun || !this.lastConeMoon ||
      Cartesian3.distance(this.lastConeSun, this.latestSun) >= CONE_REBUILD_EPSILON_M ||
      Cartesian3.distance(this.lastConeMoon, this.latestMoon) >= CONE_REBUILD_EPSILON_M ||
      this.lastConeSunRadiusKm !== this.latestSunRadiusKm || this.lastConeMoonRadiusKm !== this.latestMoonRadiusKm;
    if (coneMoved && (this.lastConeBuildAt === 0 || now - this.lastConeBuildAt >= CONE_REBUILD_INTERVAL_MS)) {
      this.rebuildCones(now);
    }
  }

  private updateGroundProjectionStage(): void {
    const stage = this.groundProjectionStage;
    if (!stage || this.viewer.isDestroyed()) return;
    stage.enabled = Boolean(
      this.latestSun && this.latestMoon &&
      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection)
    );
  }

"""
    source = replace_method(
        source,
        "  update(\n    sunEcef:",
        "  clear(): void {",
        update_method,
        "Replace sampled ground footprints with per-frame interpolated DE440 positions",
    )

    clear_destroy = """  clear(): void {
    this.removeConePrimitives();
    this.latestSun = null;
    this.latestMoon = null;
    this.lastConeSun = null;
    this.lastConeMoon = null;
    this.lastConeBuildAt = 0;
    if (this.groundProjectionStage) this.groundProjectionStage.enabled = false;
  }

  destroy(): void {
    this.clear();
    const stage = this.groundProjectionStage;
    if (stage && !this.viewer.isDestroyed()) {
      this.viewer.scene.postProcessStages.remove(stage);
    }
    this.groundProjectionStage = null;
  }

"""
    source = replace_method(
        source,
        "  clear(): void {",
        "  private rebuildCones(",
        clear_destroy,
        "Remove obsolete asynchronous ground primitive lifecycle",
    )

    start = source.find("  private rebuildGroundProjections(")
    end = source.find("  private addCone(", start)
    if start < 0 or end < 0:
        raise fail("Legacy GroundPrimitive methods", "could not locate rebuildGroundProjections() and addCone()")
    source = source[:start] + source[end:]

    # No stale GroundPrimitive identifiers/imports should remain. This catches
    # partial patches rather than letting an undefined class survive to build.
    forbidden = ["new GroundPrimitive", "GroundPrimitive[]", "PolygonGeometry", "PolygonHierarchy", "createGroundFootprint", "pendingGroundPrimitives", "lastGroundBuildAt"]
    leftovers = [name for name in forbidden if name in source]
    if leftovers:
        raise fail("Remove legacy terrain rebuild path", f"unexpected legacy references remain: {', '.join(leftovers)}")

    # Verify that both cone controls and both independent ground controls still
    # exist after the class rewrite.
    required = [
        "setVisibility(showUmbra: boolean, showPenumbra: boolean)",
        "setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean)",
        "u_showUmbra: () => this.showUmbraGroundProjection ? 1.0 : 0.0",
        "u_showPenumbra: () => this.showPenumbraGroundProjection ? 1.0 : 0.0",
        "this.viewer.scene.postProcessStages.remove(stage)",
        "circleOverlapArea",
    ]
    missing = [needle for needle in required if needle not in source]
    if missing:
        raise fail("Verify continuous projection module", f"missing required implementation markers: {missing}")

    source = source.replace(REQUIRED_MARKER, REQUIRED_MARKER + "\n * " + MARKER, 1)
    return source


def main() -> int:
    if not MODULE.is_file():
        print(f"PATCH FAILED: Required module not found: {MODULE}")
        return 2

    original = MODULE.read_text(encoding="utf-8")
    if MARKER in original:
        print("Continuous DE440 shadow interpolation V3 is already installed. No files changed.")
        return 0

    try:
        updated = patch_module(original)
    except Exception as error:
        print(f"PATCH FAILED: {error}")
        print("No files were changed. The installer expects the solar shadow ground-projection module from the previous installer.")
        return 3

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = MODULE.with_name(f"solar-eclipse-cones.ts.{stamp}.bak")
    shutil.copy2(MODULE, backup_path)
    try:
        MODULE.write_text(updated, encoding="utf-8")
    except Exception as error:
        shutil.copy2(backup_path, MODULE)
        print(f"PATCH FAILED WHILE WRITING: {error}")
        print("The original module has been restored from its backup.")
        return 4

    print("Continuous DE440 shadow interpolation V3 installed successfully.")
    print("Changes:")
    print("  - 2D umbra/penumbra no longer rebuild asynchronous GroundPrimitives")
    print("  - Ground projection is evaluated every Cesium render from the frame-interpolated DE440 ECEF positions")
    print("  - Visible globe depth reconstructs the exact surface point per pixel")
    print("  - Angular-disc overlap computes smooth partial penumbra and full umbra coverage")
    print("  - Umbra and penumbra use separate colour/opacity uniforms; no overlapping translucent polygon layers")
    print("  - Existing 3D cone controls, geometry and Settings appearance values are preserved")
    print(f"Backup: {backup_path.name}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
