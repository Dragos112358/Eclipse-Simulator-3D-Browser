#!/usr/bin/env python3
"""Remove solar eye-adaptation post-processing and activate eclipse contact FX.

Targets the current Eclipse-Simulator-3D-Browser frontend source:
  src/celestial-disc-renderer.ts
  src/eclipse-optical-effects.ts

The optical patch makes contact effects use the same camera-relative ECEF
origin as the solar/lunar disc renderer. The Diamond Ring (99.700%-99.925%)
and six Bailey beads (99.925%-99.999%) retain the values and placement pattern
from the supplied Unreal C++ implementation.

Safe to rerun. Makes timestamped backups and rolls both files back on failure.
"""
from __future__ import annotations

import datetime as _dt
import re
import shutil
import sys
from pathlib import Path


EYE_IMPORT = "  PostProcessStage,\n"
EYE_FIELDS = (
    "  private readonly eyeAdaptationStage: ReturnType<Viewer['scene']['postProcessStages']['add']>;\n"
    "  private eyeExposure = 1.0;\n"
    "  private lastEyeAdaptationAt = 0;\n"
)


def fail(message: str) -> "NoReturn":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def find_frontend() -> Path:
    here = Path(__file__).resolve().parent
    roots = [here, *here.parents, Path.cwd(), *Path.cwd().resolve().parents]
    seen: set[Path] = set()
    for root in roots:
        for candidate in (
            root,
            root / "frontend",
            root / "eclipse-web-starter" / "frontend",
        ):
            candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if (
                (candidate / "src" / "celestial-disc-renderer.ts").is_file()
                and (candidate / "src" / "eclipse-optical-effects.ts").is_file()
            ):
                return candidate
    fail(
        "Nu gasesc src/celestial-disc-renderer.ts si src/eclipse-optical-effects.ts. "
        "Pune scriptul in eclipse-web-starter/frontend/ si ruleaza-l de acolo."
    )


def patch_remove_eye_adaptation(source: str) -> tuple[str, bool]:
    original = source
    source = source.replace("// PURE_WHITE_SOLAR_DISC_AND_RELIABLE_EYE_ADAPTATION_V3",
                            "// PURE_WHITE_SOLAR_DISC_WITHOUT_ADAPTIVE_EXPOSURE_V4")

    # Remove the Cesium PostProcessStage import used only by the adaptation pass.
    source = source.replace(EYE_IMPORT, "")

    # Remove the full shader and its explanatory comments.
    shader_re = re.compile(
        r"// CELESTIAL_EYE_ADAPTATION_V1\n"
        r"[\s\S]*?const EYE_ADAPTATION_FRAGMENT_SHADER = `\n"
        r"[\s\S]*?\n`;\n?"
    )
    source, shader_count = shader_re.subn("", source, count=1)

    # Remove exposure-stage state from the renderer.
    source = source.replace(EYE_FIELDS, "")

    # Remove construction and registration of the post-processing stage.
    constructor_re = re.compile(
        r"    const eyeStage = viewer\.scene\.postProcessStages\.add\(new PostProcessStage\(\{\n"
        r"[\s\S]*?"
        r"    this\.eyeAdaptationStage = eyeStage;\n"
    )
    source, constructor_count = constructor_re.subn("", source, count=1)

    # Remove all calls (sun off-screen, normal update, and hide path).
    source, call_count = re.subn(
        r"^[ \t]*this\.updateEyeAdaptation\([^;\n]*\);\n",
        "",
        source,
        flags=re.MULTILINE,
    )

    # Remove the complete adaptation method, leaving hide() intact.
    method_re = re.compile(
        r"  private updateEyeAdaptation\([\s\S]*?\n  hide\(\): void \{"
    )
    source, method_count = method_re.subn("  hide(): void {", source, count=1)

    # Remove stage cleanup from destroy().
    source = source.replace(
        "      this.viewer.scene.postProcessStages.remove(this.eyeAdaptationStage);\n", ""
    )

    forbidden = (
        "PostProcessStage",
        "EYE_ADAPTATION_FRAGMENT_SHADER",
        "eyeAdaptationStage",
        "eyeExposure",
        "lastEyeAdaptationAt",
        "updateEyeAdaptation",
        "eclipse-simulator-solar-eye-adaptation",
        "CELESTIAL_EYE_ADAPTATION_V1",
        "PURE_WHITE_SOLAR_DISC_AND_RELIABLE_EYE_ADAPTATION_V3",
    )
    leftovers = [token for token in forbidden if token in source]
    if leftovers:
        fail(
            "Nu am putut elimina complet eye adaptation din renderer. "
            f"Referinte ramase: {', '.join(leftovers)}. Niciun fisier nu a fost scris."
        )

    # Current repository version must contain the adaptation method or already be patched.
    had_eye_code = any((shader_count, constructor_count, call_count, method_count))
    if not had_eye_code and original == source:
        return source, False
    if "drawSolarWithLunarSilhouette(" not in source:
        fail("Nu mai gasesc compozitia discului solar cu silueta Lunii; refuz modificarea.")
    if "this.sunDisc.width = sunPixels;" not in source:
        fail("Nu mai gasesc dimensiunea fizica DE440 a discului solar; refuz modificarea.")
    return source, source != original


CAMERA_RELATIVE_GEOMETRY = """    // Use the actual camera origin for angular geometry and screen-space placement.
    // This is the same origin used by CelestialDiscRenderer; using the drone observer
    // here introduces parallax when the camera and observer positions differ.
    const cameraToSun = Cartesian3.subtract(input.sunEcef, input.cameraPositionEcef, new Cartesian3());
    const cameraToMoon = Cartesian3.subtract(input.moonEcef, input.cameraPositionEcef, new Cartesian3());
    const sunDistance = Cartesian3.magnitude(cameraToSun);
    const moonDistance = Cartesian3.magnitude(cameraToMoon);
    const sunRadiusM = input.sunRadiusKm * 1000;
    const moonRadiusM = input.moonRadiusKm * 1000;
    if (!(sunDistance > sunRadiusM && moonDistance > moonRadiusM && moonDistance < sunDistance)) {
      this.hide();
      return;
    }

    Cartesian3.divideByScalar(cameraToSun, sunDistance, cameraToSun);
    Cartesian3.divideByScalar(cameraToMoon, moonDistance, cameraToMoon);
    const separation = Math.atan2(
      Cartesian3.magnitude(Cartesian3.cross(cameraToSun, cameraToMoon, new Cartesian3())),
      clamp(Cartesian3.dot(cameraToSun, cameraToMoon), -1, 1),
    );
    const sunAngularRadius = Math.asin(clamp(sunRadiusM / sunDistance, 0, 0.999999999));
    const moonAngularRadius = Math.asin(clamp(moonRadiusM / moonDistance, 0, 0.999999999));
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
"""

OLD_OBSERVER_GEOMETRY = """    const observerToSun = Cartesian3.subtract(input.sunEcef, input.observerPositionEcef, new Cartesian3());
    const observerToMoon = Cartesian3.subtract(input.moonEcef, input.observerPositionEcef, new Cartesian3());
    const sunDistance = Cartesian3.magnitude(observerToSun);
    const moonDistance = Cartesian3.magnitude(observerToMoon);
    const sunRadiusM = input.sunRadiusKm * 1000;
    const moonRadiusM = input.moonRadiusKm * 1000;
    if (!(sunDistance > sunRadiusM && moonDistance > moonRadiusM && moonDistance < sunDistance)) {
      this.hide();
      return;
    }

    Cartesian3.divideByScalar(observerToSun, sunDistance, observerToSun);
    Cartesian3.divideByScalar(observerToMoon, moonDistance, observerToMoon);
    const separation = Math.atan2(
      Cartesian3.magnitude(Cartesian3.cross(observerToSun, observerToMoon, new Cartesian3())),
      clamp(Cartesian3.dot(observerToSun, observerToMoon), -1, 1),
    );
    const sunAngularRadius = Math.asin(clamp(sunRadiusM / sunDistance, 0, 0.999999999));
    const moonAngularRadius = Math.asin(clamp(moonRadiusM / moonDistance, 0, 0.999999999));
    const overlap = circleOverlapArea(sunAngularRadius, moonAngularRadius, separation);
"""

OLD_DIRECTION_CLONES = """    // Reuse the same observer-based DE440 directions as the Sun/Moon discs.
    // Camera-relative vectors would create a parallax mismatch between the photosphere,
    // lunar silhouette, Bailey beads and diamond-ring flash.
    const cameraToSun = Cartesian3.clone(observerToSun, new Cartesian3());
    const cameraToMoon = Cartesian3.clone(observerToMoon, new Cartesian3());
"""

NEW_DIRECTION_COMMENT = """    // cameraToSun/cameraToMoon are the normalized vectors used by the solar-disc
    // renderer too, so the diamond flash and Bailey beads stay locked to the lunar limb.
"""


def patch_contact_effects(source: str) -> tuple[str, bool]:
    original = source
    thresholds = (
        "const DIAMOND_START_COVERAGE = 0.997;",
        "const BEADS_START_COVERAGE = 0.99925;",
        "const OPTICAL_EFFECTS_END_COVERAGE = 0.99999;",
    )
    if not all(token in source for token in thresholds):
        fail("Pragurile Diamond Ring/Bailey din renderer nu corespund versiunii asteptate.")
    if "BEAD_POSITION_ANGLES_DEG = [10, -5, 22, -23, 32, -31]" not in source:
        fail("Nu gasesc configuratia celor sase margele Bailey; refuz patch-ul.")
    if "this.diamond.width = Math.max(1, 2 * sunProxyRadius * 1.75);" not in source:
        fail("Nu gasesc billboard-ul Diamond Ring in versiunea curenta.")
    if "const beadWidth = Math.max(1, 2 * sunProxyRadius * 0.12);" not in source:
        fail("Nu gasesc billboards pentru margelele Bailey in versiunea curenta.")

    if OLD_OBSERVER_GEOMETRY in source:
        source = source.replace(OLD_OBSERVER_GEOMETRY, CAMERA_RELATIVE_GEOMETRY, 1)
        if OLD_DIRECTION_CLONES not in source:
            fail("Geometria veche a fost gasita, dar blocul de directii nu corespunde; refuz patch-ul.")
        source = source.replace(OLD_DIRECTION_CLONES, NEW_DIRECTION_COMMENT, 1)
    elif "const cameraToSun = Cartesian3.subtract(input.sunEcef, input.cameraPositionEcef" in source:
        # Already camera-relative: retain it and make the installer idempotent.
        pass
    else:
        fail("Nu recunosc originea coordonatelor din EclipseOpticalEffects.update().")

    # This position was calculated but never consumed; removing it avoids an unused local.
    source = re.sub(
        r"^[ \t]*const moonProxyCenter = pointOnProxySphere\([^;]+;\n",
        "",
        source,
        count=1,
        flags=re.MULTILINE,
    )

    # Verify both contact effects remain enabled with the supplied Unreal thresholds.
    required_after = (
        "const showDiamond = coverage >= DIAMOND_START_COVERAGE && coverage < BEADS_START_COVERAGE && !isTotality;",
        "const showBeads = coverage >= BEADS_START_COVERAGE && coverage <= OPTICAL_EFFECTS_END_COVERAGE && !isTotality;",
        "this.diamond.show = pulse > 0.001;",
        "const beadWidth = Math.max(1, 2 * sunProxyRadius * 0.12);",
        "const beadWidth = Math.max(1, 2 * sunProxyRadius * 0.12);",
        "const flicker = 0.8 + 0.2 * Math.abs(Math.sin(timeSeconds * (10 + i * 2)));",
        "this.viewer.scene.requestRender();",
    )
    for token in required_after:
        if token not in source:
            fail(f"Verificare post-patch: lipseste {token!r}.")
    if "observerToSun" in source or "observerToMoon" in source:
        fail("Au ramas vectori bazati pe observer in rendererul efectelor optice.")
    if "Cartesian3.subtract(input.sunEcef, input.cameraPositionEcef" not in source:
        fail("Efectele nu folosesc originea camerei.")
    return source, source != original


def main() -> None:
    frontend = find_frontend()
    disc_path = frontend / "src" / "celestial-disc-renderer.ts"
    effects_path = frontend / "src" / "eclipse-optical-effects.ts"

    disc_original = disc_path.read_text(encoding="utf-8")
    effects_original = effects_path.read_text(encoding="utf-8")

    # Patch both in memory first: no source file is changed if either validation fails.
    disc_updated, disc_changed = patch_remove_eye_adaptation(disc_original)
    effects_updated, effects_changed = patch_contact_effects(effects_original)

    if not disc_changed and not effects_changed:
        print("Modificarile sunt deja instalate. Nu am schimbat fisierele.")
        print(f"Frontend: {frontend}")
        return

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    try:
        updates = (
            (disc_path, disc_original, disc_updated, disc_changed),
            (effects_path, effects_original, effects_updated, effects_changed),
        )
        for target, original, updated, changed in updates:
            if not changed:
                continue
            backup = target.with_name(target.name + f".backup-diamond-bailey-{stamp}")
            shutil.copy2(target, backup)
            backups.append((target, backup))
            temp = target.with_name(target.name + ".tmp-diamond-bailey")
            temp.write_text(updated, encoding="utf-8", newline="\n")
            temp.replace(target)

        # Re-read and validate the on-disk files before reporting success.
        disc_check = disc_path.read_text(encoding="utf-8")
        effects_check = effects_path.read_text(encoding="utf-8")
        forbidden = (
            "PostProcessStage",
            "EYE_ADAPTATION_FRAGMENT_SHADER",
            "eyeAdaptationStage",
            "eyeExposure",
            "lastEyeAdaptationAt",
            "updateEyeAdaptation",
            "eclipse-simulator-solar-eye-adaptation",
        )
        leftovers = [item for item in forbidden if item in disc_check]
        if leftovers:
            raise RuntimeError("Eye-adaptation code remains: " + ", ".join(leftovers))
        if "Cartesian3.subtract(input.sunEcef, input.cameraPositionEcef" not in effects_check:
            raise RuntimeError("Contact FX are not camera-relative after write.")
        if "const showDiamond = coverage >= DIAMOND_START_COVERAGE" not in effects_check:
            raise RuntimeError("Diamond Ring activation check is missing after write.")
        if "const showBeads = coverage >= BEADS_START_COVERAGE" not in effects_check:
            raise RuntimeError("Bailey beads activation check is missing after write.")
    except Exception as exc:
        for target, backup in reversed(backups):
            shutil.copy2(backup, target)
        fail(f"Scriere/verificare esuata; am restaurat backup-urile. Detalii: {exc}")

    print("Instalare reusita: Eye Adaptation eliminat complet; Diamond Ring + Bailey beads activate.")
    print(f"Frontend: {frontend}")
    for target, backup in backups:
        print(f"Modificat: {target}")
        print(f"Backup:    {backup}")
    print("\nEfecte implementate:")
    print("  - Diamond Ring: acoperire 99.700% pana la 99.925%, cu puls sinusoidal.")
    print("  - Bailey beads: 6 margele intre 99.925% si 99.999%, cu flicker independent.")
    print("  - Pozitionare: aceeasi origine ECEF a camerei ca discul Soarelui si al Lunii.")
    print("  - Eye adaptation: shader-ul, stage-ul, state-ul si toate apelurile au fost eliminate.")
    print("\nUrmatorul pas: npm run build")


if __name__ == "__main__":
    main()
