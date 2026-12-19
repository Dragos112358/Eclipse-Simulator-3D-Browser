#!/usr/bin/env python3
"""Stabilize solar/lunar discs and remove an oversized solar aureole.

Targets eclipse-web-starter/frontend/src/celestial-disc-renderer.ts.

Changes:
- Replaces the repeatedly regenerated Sun+Moon composite data URL with two
  stable billboards: a sharp white Sun and an opaque black foreground Moon.
- Keeps the real DE440 angular diameters and the existing 250 km proxy-depth
  separation so the Moon remains in front of the Sun.
- Reduces Moon phase-texture churn while the camera is moving/zooming.
- Removes the optional oversized Solar Radiance halo from V1, when present.
- Adds a subtle, one-pixel-class solar limb so the white disc has a defined edge.
- Does not add or restore eye adaptation.

Safe to rerun. Creates a timestamped backup and rolls back on verification
failure. Run from frontend/ or put this script inside frontend/.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
import sys
from pathlib import Path

MARKER = "// STABLE_SOLAR_LUNAR_BILLBOARDS_V2"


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
            if (candidate / "src" / "celestial-disc-renderer.ts").is_file():
                return candidate
    fail(
        "Nu gasesc src/celestial-disc-renderer.ts. Pune scriptul in "
        "eclipse-web-starter/frontend/ si ruleaza-l de acolo."
    )



def remove_eye_adaptation_if_present(source: str) -> str:
    # Keep the requested no-eye-adaptation state even if the earlier V1 installer
    # was not applied to this local copy. The removal is idempotent.
    source = source.replace("  PostProcessStage,\n", "")
    shader_re = re.compile(
        r"// CELESTIAL_EYE_ADAPTATION_V1\n"
        r"[\s\S]*?const EYE_ADAPTATION_FRAGMENT_SHADER = `\n"
        r"[\s\S]*?\n`;\n?"
    )
    source, _ = shader_re.subn("", source, count=1)
    source = source.replace(
        "  private readonly eyeAdaptationStage: ReturnType<Viewer['scene']['postProcessStages']['add']>;\n"
        "  private eyeExposure = 1.0;\n"
        "  private lastEyeAdaptationAt = 0;\n",
        "",
    )
    constructor_re = re.compile(
        r"    const eyeStage = viewer\.scene\.postProcessStages\.add\(new PostProcessStage\(\{\n"
        r"[\s\S]*?"
        r"    this\.eyeAdaptationStage = eyeStage;\n"
    )
    source, _ = constructor_re.subn("", source, count=1)
    source = re.sub(
        r"^[ \t]*this\.updateEyeAdaptation\([^;\n]*\);\n",
        "",
        source,
        flags=re.MULTILINE,
    )
    source, _ = re.subn(
        r"  private updateEyeAdaptation\([\s\S]*?\n  hide\(\): void \{",
        "  hide(): void {",
        source,
        count=1,
    )
    source = re.sub(
        r"^[ \t]*this\.viewer\.scene\.postProcessStages\.remove\(this\.eyeAdaptationStage\);\n",
        "",
        source,
        flags=re.MULTILINE,
    )
    forbidden = (
        "PostProcessStage", "EYE_ADAPTATION_FRAGMENT_SHADER", "eyeAdaptationStage",
        "eyeExposure", "lastEyeAdaptationAt", "updateEyeAdaptation",
        "eclipse-simulator-solar-eye-adaptation", "CELESTIAL_EYE_ADAPTATION_V1",
    )
    leftovers = [token for token in forbidden if token in source]
    if leftovers:
        fail("Nu am putut elimina eye adaptation: " + ", ".join(leftovers))
    return source

def remove_optional_solar_halo(source: str) -> str:
    # Function injected by boost_solar_radiance_v1.py.
    source, _ = re.subn(
        r"// SOLAR_RADIANCE_HALO_V1[\s\S]*?(?=function createSunBallCanvas\(\): HTMLCanvasElement \{)",
        "",
        source,
        count=1,
    )

    # Fields injected for that halo billboard.
    source = source.replace(
        "  private readonly sunRadiance: DiscBillboard;\n"
        "  private readonly solarRadianceCanvas = createSolarRadianceCanvas();\n"
        "  private readonly solarRadianceImageUrl = canvasToDataUrl(this.solarRadianceCanvas);\n",
        "",
    )

    # Remove the independent radiance billboard from the constructor.
    source, _ = re.subn(
        r"    // Independent halo:[\s\S]*?    \}\);\n",
        "",
        source,
        count=1,
    )
    # Remove the billboard sizing/show block, if the earlier V1 installer was used.
    source, _ = re.subn(
        r"    // About 3\.85x solar diameter:[\s\S]*?    this\.sunRadiance\.show = true;\n",
        "",
        source,
        count=1,
    )
    source = source.replace("    this.sunRadiance.show = false;\n", "")
    source = source.replace("      this.sunRadiance.show = false;\n", "")

    leftovers = (
        "SOLAR_RADIANCE_HALO_V1",
        "createSolarRadianceCanvas",
        "sunRadiance",
        "solarRadianceCanvas",
        "solarRadianceImageUrl",
    )
    found = [token for token in leftovers if token in source]
    if found:
        fail(
            "Nu am putut elimina complet halo-ul V1: " + ", ".join(found)
            + ". Nu am scris fisierul."
        )
    return source


def patch_disc_renderer(source: str) -> tuple[str, bool]:
    original = source
    if MARKER in source:
        validate_patched(source)
        return source, False

    required = (
        "function createSunBallCanvas(): HTMLCanvasElement {",
        "function createFallbackMoonCanvas(): HTMLCanvasElement {",
        "  private readonly sunDisc: DiscBillboard;\n",
        "  private readonly moonDisc: DiscBillboard;\n",
        "    this.sunDisc.width = sunPixels;\n    this.sunDisc.height = sunPixels;\n",
        "    if (eclipsing && moonScreen) {",
        "    // The Moon's photographic phase is only used outside a solar eclipse.",
        "function projectLitMoonDisc(",
    )
    for token in required:
        if token not in source:
            fail(f"Versiune necunoscuta a rendererului; lipseste: {token[:100]!r}.")

    source = remove_eye_adaptation_if_present(source)
    source = remove_optional_solar_halo(source)

    # The disc is now a sharp, stable white circle with a very subtle limb.
    old_sun_canvas = """  context.fillStyle = '#FFFFFF';
  context.beginPath();
  context.arc(centre, centre, radius, 0, TWO_PI);
  context.fill();
  return canvas;
}"""
    new_sun_canvas = """  context.fillStyle = '#FFFFFF';
  context.beginPath();
  context.arc(centre, centre, radius, 0, TWO_PI);
  context.fill();
  // A restrained neutral limb defines the photosphere without making it glow.
  context.strokeStyle = 'rgba(125, 137, 158, 0.48)';
  context.lineWidth = 1.8;
  context.stroke();
  return canvas;
}"""
    if old_sun_canvas not in source:
        # Do not silently layer a second outline over an already patched disc.
        if "context.strokeStyle = 'rgba(125, 137, 158, 0.48)'" not in source:
            fail("Nu recunosc desenarea discului solar; refuz sa modific o varianta diferita.")

    else:
        source = source.replace(old_sun_canvas, new_sun_canvas, 1)

    # Stable pure-black lunar disc used only while the Moon overlaps the Sun.
    black_moon_fn = """function createBlackMoonCanvas(): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = DISC_SIZE;
  canvas.height = DISC_SIZE;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not create the black lunar-silhouette canvas.');
  const centre = DISC_SIZE * 0.5;
  const radius = centre - 1;
  context.clearRect(0, 0, DISC_SIZE, DISC_SIZE);
  context.fillStyle = '#010205';
  context.beginPath();
  context.arc(centre, centre, radius, 0, TWO_PI);
  context.fill();
  return canvas;
}

"""
    if "function createBlackMoonCanvas(): HTMLCanvasElement" not in source:
        source = source.replace(
            "function createFallbackMoonCanvas(): HTMLCanvasElement {",
            black_moon_fn + "function createFallbackMoonCanvas(): HTMLCanvasElement {",
            1,
        )

    # The composite solar canvas is no longer needed: no per-frame dataURL swaps.
    source = source.replace("  private readonly solarCompositeCanvas: HTMLCanvasElement;\n", "")
    source = source.replace("  private readonly solarCompositeContext: CanvasRenderingContext2D;\n", "")
    source = source.replace("  private solarCompositeImageUrl = this.sunImageUrl;\n", "")
    source = source.replace("  private lastSolarCompositeKey = '';\n", "")
    source = source.replace("  private lastSolarCompositeUpdateAt = 0;\n", "")

    # Reuse the same image object between frames; it is uploaded only once.
    moon_image_field = "  private moonImageUrl = canvasToDataUrl(this.moonCanvas);\n"
    if moon_image_field not in source:
        fail("Nu gasesc campul moonImageUrl pentru a inregistra silueta stabila.")
    source = source.replace(
        moon_image_field,
        moon_image_field
        + "  private readonly blackMoonCanvas = createBlackMoonCanvas();\n"
        + "  private readonly blackMoonImageUrl = canvasToDataUrl(this.blackMoonCanvas);\n",
        1,
    )

    # Remove the now-obsolete solar composite canvas allocation in constructor.
    source, _ = re.subn(
        r"    this\.solarCompositeCanvas = document\.createElement\('canvas'\);\n"
        r"    this\.solarCompositeCanvas\.width = DISC_SIZE;\n"
        r"    this\.solarCompositeCanvas\.height = DISC_SIZE;\n"
        r"    const context = this\.solarCompositeCanvas\.getContext\('2d'\);\n"
        r"    if \(!context\) throw new Error\('Could not create the Sun/Moon composite canvas\.'\);\n"
        r"    this\.solarCompositeContext = context;\n(?:\n)?",
        "",
        source,
        count=1,
    )

    # The old image-level clipping function is replaced by normal depth-tested
    # billboards. The foreground Moon remains black; the background stays clean.
    source, composite_fn_count = re.subn(
        r"(?:/\*\*[\s\S]*?\*/\n)?"
        r"function drawSolarWithLunarSilhouette\([\s\S]*?\n\}\n\n?",
        "",
        source,
        count=1,
    )
    if composite_fn_count != 1 and "function drawSolarWithLunarSilhouette(" in source:
        fail("Nu am putut elimina functia veche de compozitie Soare–Luna.")

    # Ensure asynchronous Moon texture loading does not overwrite the black
    # eclipse silhouette if it completes while an eclipse is already active.
    source = source.replace(
        "      this.moonDisc.image = this.moonImageUrl;\n      this.viewer.scene.requestRender();",
        "      if (this.moonDisc.image !== this.blackMoonImageUrl) {\n"
        "        this.moonDisc.image = this.moonImageUrl;\n"
        "      }\n"
        "      this.viewer.scene.requestRender();",
        1,
    )

    # Replace the 30-FPS canvas-to-dataURL composite with a foreground black
    # lunar billboard. Its depth is already set closer than the Sun proxy.
    eclipse_block_re = re.compile(
        r"    if \(eclipsing && moonScreen\) \{[\s\S]*?"
        r"\n    \}\n[ \t]*\n?[ \t]*"
        r"// The Moon's photographic phase is only used outside a solar eclipse\."
    )
    eclipse_replacement = """    if (eclipsing && moonScreen) {
      // The Moon proxy is closer than the Sun proxy (see SOLAR_PROXY_DEPTH_OFFSET_M).
      // A stable black image avoids re-decoding a freshly generated composite texture
      // at 30 FPS, which caused visible flashes during zoom and close-up tracking.
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      if (this.moonDisc.image !== this.blackMoonImageUrl) {
        this.moonDisc.image = this.blackMoonImageUrl;
      }
      this.moonDisc.show = true;
    } else {
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      this.moonDisc.show = Boolean(moonScreen);
    }

    // The Moon's photographic phase is only used outside a solar eclipse."""
    source, n_eclipse = eclipse_block_re.subn(eclipse_replacement, source, count=1)
    if n_eclipse != 1:
        fail("Nu am recunoscut blocul de compozitie al eclipsei; niciun fisier nu a fost scris.")

    # Camera orientation changes while the user tracks/zooms the Moon. Quantize
    # more coarsely and update at most twice per second to avoid rapid texture churn.
    source = source.replace(
        "].map((value) => Math.round(value * 100)).join(':');",
        "].map((value) => Math.round(value * 40)).join(':');",
        1,
    )
    source = source.replace(
        "if (phaseKey !== this.lastMoonPhaseKey && now - this.lastMoonPhaseUpdateAt >= 140) {",
        "if (phaseKey !== this.lastMoonPhaseKey && now - this.lastMoonPhaseUpdateAt >= 500) {",
        1,
    )

    # Remove stale references to the old composite mechanism, if any.
    stale = (
        "solarCompositeCanvas",
        "solarCompositeContext",
        "solarCompositeImageUrl",
        "lastSolarCompositeKey",
        "lastSolarCompositeUpdateAt",
        "drawSolarWithLunarSilhouette",
        "SOLAR_RADIANCE_HALO_V1",
        "sunRadiance",
    )
    remnants = [token for token in stale if token in source]
    if remnants:
        fail("Au ramas referinte din vechile straturi vizuale: " + ", ".join(remnants))

    source = source.replace(
        "  update(frame: CelestialDiscFrame): void {",
        f"  {MARKER}\n  update(frame: CelestialDiscFrame): void {{",
        1,
    )
    validate_patched(source)
    return source, source != original


def validate_patched(source: str) -> None:
    required = (
        MARKER,
        "function createBlackMoonCanvas(): HTMLCanvasElement",
        "private readonly blackMoonImageUrl = canvasToDataUrl(this.blackMoonCanvas);",
        "if (this.moonDisc.image !== this.blackMoonImageUrl)",
        "this.moonDisc.show = true;",
        "this.moonDisc.width = moonPixels;",
        "this.sunDisc.width = sunPixels;",
        "context.strokeStyle = 'rgba(125, 137, 158, 0.48)'",
        "now - this.lastMoonPhaseUpdateAt >= 500",
    )
    missing = [token for token in required if token not in source]
    if missing:
        fail("Validarea V2 a esuat; lipsesc: " + ", ".join(missing))

    forbidden = (
        "PostProcessStage",
        "EYE_ADAPTATION_FRAGMENT_SHADER",
        "eyeAdaptationStage",
        "eyeExposure",
        "lastEyeAdaptationAt",
        "updateEyeAdaptation",
        "solarCompositeCanvas",
        "solarCompositeContext",
        "solarCompositeImageUrl",
        "lastSolarCompositeKey",
        "drawSolarWithLunarSilhouette",
        "sunRadiance",
    )
    leftovers = [token for token in forbidden if token in source]
    if leftovers:
        fail("Au ramas componente nedorite: " + ", ".join(leftovers))


def main() -> None:
    frontend = find_frontend()
    target = frontend / "src" / "celestial-disc-renderer.ts"
    original = target.read_text(encoding="utf-8")
    updated, changed = patch_disc_renderer(original)

    if not changed:
        print("Stabilization V2 este deja instalata; nu am modificat nimic.")
        print(f"Fisier: {target}")
        return

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(target.name + f".backup-stable-discs-v2-{stamp}")
    temp = target.with_name(target.name + ".tmp-stable-discs-v2")
    shutil.copy2(target, backup)
    try:
        temp.write_text(updated, encoding="utf-8", newline="\n")
        temp.replace(target)
        written = target.read_text(encoding="utf-8")
        validate_patched(written)
    except Exception as exc:
        if temp.exists():
            temp.unlink()
        shutil.copy2(backup, target)
        fail(f"Scriere/verificare esuata; am restaurat backup-ul. Detalii: {exc}")

    print("Solar/Lunar Disc Stabilization V2 instalat cu succes.")
    print(f"Fisier modificat: {target}")
    print(f"Backup:           {backup}")
    print("Soare: disc alb clar, cu contur subtil; aura supradimensionata eliminata daca exista.")
    print("Luna: billboard negru stabil in prim-plan in timpul eclipsei; fara compozitie dataURL la 30 FPS.")
    print("Textura/ faza Lunii: actualizare redusa la maximum 2 ori pe secunda si numai la schimbare detectata.")
    print("Eye adaptation: nu este instalat sau reactivat.")
    print("Urmatorul pas: npm run build")


if __name__ == "__main__":
    main()
