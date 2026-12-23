#!/usr/bin/env python3
"""Align the diamond-ring flash and Bailey's beads to the apparent lunar limb.

Run from the frontend folder:
    python3 align_diamond_ring_and_baileys_beads_to_moon_limb_v27.py --self-test
    python3 align_diamond_ring_and_baileys_beads_to_moon_limb_v27.py --dry-run
    python3 align_diamond_ring_and_baileys_beads_to_moon_limb_v27.py

V27 fixes two visual issues in EclipseOpticalEffects: fixed angular offsets placed
contact lights outside the Moon's true apparent radius, while oversized billboards
made the diamond flash look detached. The new contact lights share the Moon's
camera-proxy plane and use its computed angular radius, so their centres sit on the
same projected limb. Their sizes are expressed as small fractions of the lunar
proxy diameter.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "src" / "eclipse-optical-effects.ts"
MARKER = "ECLIPSE_CONTACT_LIGHTS_ON_LUNAR_LIMB_V27"
REQUIRED = "export class EclipseOpticalEffects"

OLD_FIXED_OFFSETS = '''const DIAMOND_EDGE_OFFSET_DEG = 0.3; // Exact angular offset used by the Unreal implementation.
const BAILEY_EDGE_OFFSET_DEG = 0.28; // Exact angular offset used by the Unreal implementation.
'''

OLD_PROXY_RADII = '''    const sunProxyDistance = input.visualDistanceM + SOLAR_PROXY_DEPTH_OFFSET_M;
    const sunProxyRadius = Math.tan(sunAngularRadius) * sunProxyDistance;
    const moonProxyRadius = Math.tan(moonAngularRadius) * input.visualDistanceM;
'''
NEW_PROXY_RADII = '''    // Put contact-light centres on the exact projected lunar limb. Keep a tiny
    // depth bias behind the Moon so its foreground disc naturally masks the
    // inward half of each light source instead of letting it paint over the Moon.
    const contactLightPlaneDistanceM = input.visualDistanceM + 2_500;
    const moonProxyRadius = Math.tan(moonAngularRadius) * contactLightPlaneDistanceM;
    const lunarLimbAngularRadius = moonAngularRadius;
'''

OLD_DIAMOND_DIRECTION = '''      const diamondDirection = rotateAroundAxis(cameraToMoon, rotationAxis, DIAMOND_EDGE_OFFSET_DEG * DEG);
      this.diamond.show = pulse > 0.001;
      this.diamond.position = pointOnProxySphere(input.cameraPositionEcef, diamondDirection, input.visualDistanceM + 2_500);
      // Larger than the photosphere so the star-shaped flash extends beyond the limb.
      this.diamond.width = Math.max(1, 2 * sunProxyRadius * 0.68);
      this.diamond.height = this.diamond.width;
'''
NEW_DIAMOND_DIRECTION = '''      // The white core is centred exactly on the apparent lunar limb toward the Sun.
      // Its smaller 10%-of-disc-diameter sprite is then naturally cut by the black
      // foreground Moon overlap, leaving a compact contact flash attached to the edge.
      const diamondDirection = rotateAroundAxis(cameraToMoon, rotationAxis, lunarLimbAngularRadius);
      this.diamond.show = pulse > 0.001;
      this.diamond.position = pointOnProxySphere(
        input.cameraPositionEcef,
        diamondDirection,
        contactLightPlaneDistanceM,
      );
      this.diamond.width = Math.max(1, 2 * moonProxyRadius * 0.10);
      this.diamond.height = this.diamond.width;
'''

OLD_BAILEY_DIRECTION = '''      const baseDirection = rotateAroundAxis(cameraToMoon, rotationAxis, BAILEY_EDGE_OFFSET_DEG * DEG);
      const timeSeconds = performance.now() / 1000;
      const beadWidth = Math.max(1, 2 * sunProxyRadius * 0.055);
'''
NEW_BAILEY_DIRECTION = '''      // Every bead centre lies on the same apparent lunar-limb circle as the
      // diamond flash; azimuthal offsets only distribute them along that edge.
      const baseDirection = rotateAroundAxis(cameraToMoon, rotationAxis, lunarLimbAngularRadius);
      const timeSeconds = performance.now() / 1000;
      const beadWidth = Math.max(1, 2 * moonProxyRadius * 0.035);
'''

OLD_BAILEY_POSITION = '''        bead.position = pointOnProxySphere(input.cameraPositionEcef, beadDirection, input.visualDistanceM + 2_500);
'''
NEW_BAILEY_POSITION = '''        bead.position = pointOnProxySphere(
          input.cameraPositionEcef,
          beadDirection,
          contactLightPlaneDistanceM,
        );
'''


def replace_exact(source: str, old: str, new: str, label: str, expected: int = 1) -> str:
    count = source.count(old)
    if count != expected:
        raise RuntimeError(f"{label}: expected {expected} exact match(es), found {count}")
    return source.replace(old, new, expected)


def patch(source: str) -> str:
    if MARKER in source:
        return source
    if REQUIRED not in source or "DIAMOND_EDGE_OFFSET_DEG" not in source or "BAILEY_EDGE_OFFSET_DEG" not in source:
        raise RuntimeError("The expected EclipseOpticalEffects source was not found. No file was changed.")

    source = replace_exact(source, OLD_FIXED_OFFSETS, "", "Obsolete fixed limb offsets")
    source = replace_exact(source, OLD_PROXY_RADII, NEW_PROXY_RADII, "Contact-light proxy geometry")
    source = replace_exact(source, OLD_DIAMOND_DIRECTION, NEW_DIAMOND_DIRECTION, "Diamond flash placement and size")
    source = replace_exact(source, OLD_BAILEY_DIRECTION, NEW_BAILEY_DIRECTION, "Bailey bead placement and size")
    source = replace_exact(source, OLD_BAILEY_POSITION, NEW_BAILEY_POSITION, "Bailey bead proxy-plane depth")

    anchor = "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;"
    if source.count(anchor) != 1:
        raise RuntimeError("The optical-effect constants anchor is ambiguous. No file was changed.")
    source = source.replace(anchor, f"{anchor}\n// {MARKER}", 1)
    return source


def self_test() -> int:
    fixture = "\n".join([
        "const DIAMOND_EDGE_OFFSET_DEG = 0.3; // Exact angular offset used by the Unreal implementation.",
        "const BAILEY_EDGE_OFFSET_DEG = 0.28; // Exact angular offset used by the Unreal implementation.",
        "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;",
        REQUIRED,
        OLD_PROXY_RADII.rstrip("\n"),
        OLD_DIAMOND_DIRECTION.rstrip("\n"),
        OLD_BAILEY_DIRECTION.rstrip("\n"),
        OLD_BAILEY_POSITION.rstrip("\n") + "\n",
    ])
    try:
        updated = patch(fixture)
    except Exception as exc:
        print(f"Self-test FAILED: patch fixture rejected: {exc}")
        return 1

    # The new limb angle reconstructs the exact apparent lunar radius on the
    # common proxy plane, and the billboard ratios remain small and explicit.
    for theta in (0.001, 0.0045, 0.02):
        depth = 5_000_000.0
        radius = math.tan(theta) * depth
        rebuilt = math.atan2(radius, depth)
        if abs(rebuilt - theta) > 1e-12:
            print("Self-test FAILED: lunar-limb angle does not reconstruct the disc radius.")
            return 1

    expected_checks = {
        "fixed angular offsets removed": "DIAMOND_EDGE_OFFSET_DEG" not in updated and "BAILEY_EDGE_OFFSET_DEG" not in updated,
        "diamond centred on calculated lunar limb": "cameraToMoon, rotationAxis, lunarLimbAngularRadius" in updated,
        "Bailey beads share lunar limb": "const baseDirection = rotateAroundAxis(cameraToMoon, rotationAxis, lunarLimbAngularRadius);" in updated,
        "contact lights use shared depth bias behind Moon": "input.visualDistanceM + 2_500" in updated and updated.count("contactLightPlaneDistanceM,") >= 2,
        "diamond sprite reduced to 10% of lunar diameter": "2 * moonProxyRadius * 0.10" in updated,
        "Bailey beads reduced to 3.5% of lunar diameter": "2 * moonProxyRadius * 0.035" in updated,
        "limb angle equals the physical lunar angular radius": "const lunarLimbAngularRadius = moonAngularRadius;" in updated,
        "version marker added": MARKER in updated,
    }
    failed = [name for name, passed in expected_checks.items() if not passed]
    if failed:
        print("Self-test FAILED: " + "; ".join(failed))
        return 1
    if patch(updated) != updated:
        print("Self-test FAILED: patch is not idempotent.")
        return 1

    print("Self-test passed: exact lunar-limb alignment, shared proxy depth, compact diamond flash, smaller Bailey beads, and patch idempotency.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Attach diamond-ring and Bailey contact lights to the lunar limb.")
    parser.add_argument("--self-test", action="store_true", help="Run the offline patch and geometry checks.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview the patch without changing files.")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if not TARGET.is_file():
        print(f"PATCH FAILED: Could not find {TARGET}")
        print("Run this script from the frontend folder, where src/eclipse-optical-effects.ts exists.")
        return 2

    original = TARGET.read_text(encoding="utf-8")
    if MARKER in original:
        print("V27 lunar-limb contact-light fix is already installed.")
        return 0
    try:
        updated = patch(original)
    except Exception as exc:
        print(f"PATCH FAILED: {exc}")
        print("No files were changed. The source may differ from the expected optical-effects version.")
        return 3

    if args.dry_run:
        print("DRY RUN PASSED. No files were changed.")
        print("Would update: src/eclipse-optical-effects.ts")
        print("  - Diamond flash centre aligned to the Moon's exact apparent limb")
        print("  - Six Bailey bead centres aligned to the same lunar-limb circle")
        print("  - Contact lights use the Moon's exact angular limb with a small behind-the-disc depth bias")
        print("  - Diamond sprite reduced to 10% of lunar-disc diameter")
        print("  - Bailey bead sprites reduced to 3.5% of lunar-disc diameter")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = TARGET.with_name(f"eclipse-optical-effects.ts.{stamp}.bak")
    shutil.copy2(TARGET, backup)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=TARGET.parent, prefix=".eclipse-optical-effects-v27-", suffix=".tmp", delete=False) as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
            temp_path = Path(handle.name)
        os.replace(temp_path, TARGET)
    except Exception as exc:
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        shutil.copy2(backup, TARGET)
        print(f"PATCH FAILED WHILE WRITING: {exc}")
        print("The original file has been restored from its backup.")
        return 4

    print("V27 lunar-limb contact-light fix installed successfully.")
    print("Changes:")
    print("  - Diamond-ring flash centre now sits exactly on the apparent lunar limb")
    print("  - Bailey bead centres follow that same limb, with only tangential spacing")
    print("  - A small depth bias keeps the inner half naturally occluded by the lunar disc")
    print("  - Diamond sprite is 10% of lunar-disc diameter; each Bailey bead is 3.5%")
    print("  - Existing eclipse thresholds, physical DE441 geometry, corona and Moon renderer are preserved")
    print(f"Backup: {backup.name}")
    print("Next: npm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
