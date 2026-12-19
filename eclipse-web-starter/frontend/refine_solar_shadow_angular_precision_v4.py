#!/usr/bin/env python3
"""Fix solar ground-shadow appearance in the live Cesium post-process shader.

Run from eclipse-web-starter/frontend:
    python3 refine_solar_shadow_angular_precision_v4.py

V3 accidentally converted the physical solar-disc coverage fraction into an
almost-binary mask with smoothstep(0, fwidth(coverage), coverage). This made
most of the penumbra receive nearly full opacity and look like broad cloud-like
blotches. V4 preserves the actual overlap fraction, antialiases only the outer
contact boundary, and computes small angular separations with atan(cross, dot)
to avoid acos(dot) precision loss near 1.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "solar-eclipse-cones.ts"
MARKER = "SOLAR_SHADOW_ANGULAR_COVERAGE_PRECISION_V4"
REQUIRED = "SOLAR_SHADOW_GROUND_PROJECTIONS_AND_STYLE_V1"

OLD_OVERLAP = '''float circleOverlapArea(float r1, float r2, float separation)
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
}'''

NEW_OVERLAP = '''// Stable circle-lens area. The atan(h, x) form avoids acos values close
// to +/-1 at the contact/tangency boundaries, where float precision is poor.
float circleOverlapArea(float r1, float r2, float separation)
{
    if (separation >= r1 + r2) return 0.0;
    if (separation <= abs(r1 - r2)) {
        float containedRadius = min(r1, r2);
        return SHADOW_PI * containedRadius * containedRadius;
    }

    float d = max(separation, 1.0e-12);
    float r12 = r1 * r1;
    float r22 = r2 * r2;
    float x1 = (d * d + r12 - r22) / (2.0 * d);
    float x2 = d - x1;
    float h = sqrt(max(0.0, r12 - x1 * x1));
    float angle1 = atan(h, x1);
    float angle2 = atan(h, x2);
    return max(0.0, r12 * angle1 + r22 * angle2 - d * h);
}'''

OLD_SEPARATION = '    float separation = acos(clamp(dot(sunDirection, moonDirection), -1.0, 1.0));'
NEW_SEPARATION = '''    // acos(dot) loses angular precision when the Sun and Moon directions
    // are nearly parallel (the exact regime of an eclipse). atan(|cross|, dot)
    // remains well-conditioned for these very small angular separations.
    float directionDot = clamp(dot(sunDirection, moonDirection), -1.0, 1.0);
    float directionCross = length(cross(sunDirection, moonDirection));
    float separation = atan(directionCross, directionDot);'''

OLD_COVERAGE = '''    float overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    float coverage = clamp(overlap / (SHADOW_PI * sunAngularRadius * sunAngularRadius), 0.0, 1.0);
    float coverageAA = max(fwidth(coverage), 1.0e-5);
    float smoothCoverage = smoothstep(0.0, coverageAA, coverage);

    // The total umbra exists only where the Moon's apparent disc fully
    // contains the Sun's disc. A derivative-sized edge keeps it anti-aliased.
    float containmentMargin = moonAngularRadius - separation - sunAngularRadius;
    float containmentAA = max(fwidth(containmentMargin), 1.0e-7);
    float umbraMask = smoothstep(-containmentAA, containmentAA, containmentMargin);'''

NEW_COVERAGE = '''    float overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
    float coverage = clamp(overlap / (SHADOW_PI * sunAngularRadius * sunAngularRadius), 0.0, 1.0);

    // Preserve the real overlap fraction throughout the penumbra. Do NOT use
    // smoothstep(0, fwidth(coverage), coverage): that turns almost every
    // non-zero partial eclipse into a full-strength flat patch.
    float outerContactMargin = sunAngularRadius + moonAngularRadius - separation;
    float outerContactAA = max(fwidth(outerContactMargin), 2.0e-7);
    float outerContactMask = smoothstep(-outerContactAA, outerContactAA, outerContactMargin);
    float smoothCoverage = coverage * outerContactMask;

    // The total umbra exists only where the Moon's apparent disc fully
    // contains the Sun's apparent disc. Antialias only that signed boundary.
    float containmentMargin = moonAngularRadius - separation - sunAngularRadius;
    float containmentAA = max(fwidth(containmentMargin), 2.0e-7);
    float umbraMask = smoothstep(-containmentAA, containmentAA, containmentMargin);'''


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching block, found {count}")
    return source.replace(old, new, 1)


def patch(source: str) -> str:
    if MARKER in source:
        return source
    if REQUIRED not in source or "GROUND_SHADOW_FRAGMENT_SHADER" not in source:
        raise RuntimeError("The V3 continuous ground-shadow shader was not found. No file was changed.")
    source = replace_exact(source, OLD_OVERLAP, NEW_OVERLAP, "Stable circle-overlap calculation")
    source = replace_exact(source, OLD_SEPARATION, NEW_SEPARATION, "Stable angular separation")
    source = replace_exact(source, OLD_COVERAGE, NEW_COVERAGE, "Penumbra coverage gradient")
    # Put the marker beside the shader declaration, without touching runtime data.
    anchor = "const GROUND_SHADOW_FRAGMENT_SHADER = String.raw`"
    if source.count(anchor) != 1:
        raise RuntimeError("Ground shadow shader declaration anchor is ambiguous. No file was changed.")
    source = source.replace(anchor, f"// {MARKER}\n{anchor}", 1)
    return source


def main() -> int:
    if not TARGET.is_file():
        print(f"PATCH FAILED: Could not find {TARGET}")
        return 2
    original = TARGET.read_text(encoding="utf-8")
    if MARKER in original:
        print("V4 angular precision and penumbra-gradient fix is already installed.")
        return 0
    try:
        updated = patch(original)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed. Ensure V3 and its type correction are installed first.")
        return 3

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"solar-eclipse-cones.ts.{stamp}.bak")
    shutil.copy2(TARGET, backup)
    try:
        TARGET.write_text(updated, encoding="utf-8")
    except Exception as exc:
        shutil.copy2(backup, TARGET)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("The original file has been restored from its backup.")
        return 4

    print("Solar-shadow angular precision V4 installed successfully.")
    print("Changes:")
    print("  - Penumbra opacity now follows the true solar-disc overlap fraction (not a near-binary mask)")
    print("  - Small Sun/Moon angular separations use atan(|cross|, dot), avoiding acos(dot) precision loss")
    print("  - Circle-lens area uses a stable atan-based intersection formula")
    print("  - Only the outer contact and total-umbra boundaries are antialiased")
    print("  - Existing DE440 interpolation, 3D cones, colour and opacity controls are preserved")
    print(f"Backup: {backup.name}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
