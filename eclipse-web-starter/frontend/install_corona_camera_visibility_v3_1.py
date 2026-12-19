#!/usr/bin/env python3
"""Install V3.1 camera visibility without relying on a brittle Moon phase-gate text match.

Place this script together with eclipse-corona-unreal-mask-v3.png in frontend/,
then run: python3 install_corona_camera_visibility_v3_1.py

Changes:
- Uses the user's exported Unreal corona image with opacity derived from RGB
  luminance (Subtract 0.01 -> Clamp), eliminating the opaque square background.
- Maps the source image's actual inner dark-disc scale to a 1.30-lunar-radius
  bright-corona extent (the faint radial tails remain softer and farther out).
- Uses one shared viewport-intersection test for the Sun/Moon screen overlays and
  the 3D corona/diamond/Bailey billboards. The black Moon overlay no longer stays
  on screen when the camera is looking away from the Sun.
- Preserves DE440 positions, Moon phase logic, twilight gradient, and contact thresholds.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
TEXTURE_NAME = "eclipse-corona-unreal-mask-v3.png"
TEXTURE_URL = f"/textures/{TEXTURE_NAME}"
MARKER = "CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1"


def fail(message: str) -> None:
    print(f"EROARE: {message}", file=sys.stderr)
    raise SystemExit(1)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def locate_frontend() -> Path:
    candidates = [SCRIPT_DIR, Path.cwd().resolve(), SCRIPT_DIR / "frontend", SCRIPT_DIR.parent / "frontend"]
    seen: set[Path] = set()
    for item in candidates:
        try:
            item = item.resolve()
        except OSError:
            continue
        if item in seen:
            continue
        seen.add(item)
        if (item / "src" / "celestial-disc-renderer.ts").is_file() and (item / "src" / "eclipse-optical-effects.ts").is_file():
            return item
    fail("Nu gasesc ambele fisiere src/celestial-disc-renderer.ts si src/eclipse-optical-effects.ts. Pune scriptul in frontend/.")
    raise AssertionError("unreachable")


def validate_png(path: Path) -> tuple[int, int]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        fail(f"Nu pot citi textura {path}: {exc}")
    if len(data) < 100_000 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        fail(f"{TEXTURE_NAME} lipseste sau nu este un PNG valid. Pune PNG-ul langa installer.")
    width, height = struct.unpack(">II", data[16:24])
    bit_depth = data[24]
    color_type = data[25]
    if width < 1000 or height < 1000 or color_type != 6 or bit_depth != 8:
        fail(f"Textura trebuie sa fie RGBA 8-bit, minimum 1000x1000. Detectat: {width}x{height}, depth={bit_depth}, type={color_type}.")
    return width, height


def patch_celestial_discs(source: str) -> tuple[str, bool]:
    if MARKER in source:
        required = [
            "const moonOnScreen = Boolean(moonScreen)",
            "this.sunDisc.show = sunOnScreen;",
            "if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen)",
            "this.moonDisc.show = moonOnScreen;",
        ]
        missing = [x for x in required if x not in source]
        if missing:
            fail("Patchul V3 pare partial in celestial-disc-renderer.ts; lipsesc: " + ", ".join(missing))
        return source, False

    if "const sunOnScreen =" not in source or "if (eclipsing && moonScreen && sunScreen)" not in source:
        fail("celestial-disc-renderer.ts nu contine blocul cunoscut de proiectie Sun/Moon; nu il modific automat.")

    # The old early return hid the Moon whenever the Sun was behind the camera.
    early_return = re.compile(
        r"(?m)^[ \t]*if\s*\(!sunScreen\)\s*\{\s*"
        r"^[ \t]*this\.sunDisc\.show\s*=\s*false;\s*"
        r"^[ \t]*this\.moonDisc\.show\s*=\s*false;\s*"
        r"^[ \t]*return;\s*^[ \t]*\}\s*\n?"
    )
    source, early_count = early_return.subn("", source, count=1)
    if early_count != 1:
        fail("Nu am gasit exact early-return-ul vechi pentru Sun. Nu am modificat rendererul.")

    start_anchor = "const viewportWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);"
    end_anchor = "    // The Moon's photographic phase is only used outside a solar eclipse."
    if source.count(start_anchor) != 1 or source.count(end_anchor) != 1:
        fail("Nu pot delimita unic blocul de vizibilitate din celestial-disc-renderer.ts.")
    start = source.index(start_anchor)
    end = source.index(end_anchor, start)
    if end <= start:
        fail("Ordinea blocurilor de vizibilitate este invalida in celestial-disc-renderer.ts.")

    replacement = r'''    const viewportWidth = Math.max(1, this.viewer.scene.drawingBufferWidth);
    const viewportHeight = Math.max(1, this.viewer.scene.drawingBufferHeight);
    // CORONA_CAMERA_VISIBILITY_AND_LUMINANCE_MASK_V3_1:
    // A projected direction is not enough: its disc must intersect the viewport.
    const sunOnScreen = Boolean(sunScreen) &&
      Math.abs(sunScreen!.x) <= viewportWidth * 0.5 + sunRadiusPixels &&
      Math.abs(sunScreen!.y) <= viewportHeight * 0.5 + sunRadiusPixels;
    const moonOnScreen = Boolean(moonScreen) &&
      Math.abs(moonScreen!.x) <= viewportWidth * 0.5 + moonRadiusPixels &&
      Math.abs(moonScreen!.y) <= viewportHeight * 0.5 + moonRadiusPixels;

    this.sunDisc.show = sunOnScreen;
    if (eclipsing && sunOnScreen && moonOnScreen && moonScreen && sunScreen) {
      // The Moon texture is drawn in screen space only while both bodies are visible.
      if (this.sunDisc.image !== this.sunImageUrl) this.sunDisc.image = this.sunImageUrl;
      this.moonDisc.show = false;
      this.drawTexturedEclipseMoon(sunScreen, moonScreen, sunPixels, moonPixels);
    } else {
      this.clearTexturedEclipseMoon();
      if (this.moonDisc.image !== this.moonImageUrl) this.moonDisc.image = this.moonImageUrl;
      // A black eclipse overlay is never left behind after the Sun leaves the frame.
      this.moonDisc.show = moonOnScreen;
    }

'''
    source = source[:start] + replacement + source[end:]

    # The phase-texture refresh is not a visibility gate: the actual billboard
    # visibility is controlled by moonDisc.show below. Older local versions used
    # different but equivalent phase-refresh conditions, so do not abort when the
    # optional condition differs. Tighten it only when the exact known form exists.
    old_phase = "    if (!eclipsing && moonScreen && this.moonImage) {"
    new_phase = "    if (!eclipsing && moonOnScreen && moonScreen && this.moonImage) {"
    if source.count(old_phase) == 1:
        source = source.replace(old_phase, new_phase, 1)
    else:
        phase_gate_pattern = re.compile(
            r"(?m)^(?P<indent>[ \t]*)if\s*\(\s*!eclipsing\s*&&\s*moonScreen\s*&&\s*this\.moonImage\s*\)\s*\{"
        )
        phase_matches = list(phase_gate_pattern.finditer(source))
        if len(phase_matches) == 1:
            match = phase_matches[0]
            replacement = match.group(0).replace("&& moonScreen", "&& moonOnScreen && moonScreen", 1)
            source = source[:match.start()] + replacement + source[match.end():]
        # If no matching phase-refresh condition exists, leave lunar phase math
        # untouched. The viewport visibility gate still prevents off-screen discs
        # and black overlays from being displayed.

    if source.count("this.sunDisc.show = sunOnScreen;") != 1 or source.count("this.moonDisc.show = moonOnScreen;") != 1:
        fail("Verificarea patchului de vizibilitate a esuat.")
    source = source.replace(
        "    this.sunDisc.show = sunOnScreen;",
        f"    this.sunDisc.show = sunOnScreen; // {MARKER}",
        1,
    )
    return source, True


def patch_optical_effects(source: str) -> tuple[str, bool]:
    if "function angularDiscIntersectsViewport(" in source and MARKER in source:
        required = [
            "const CORONA_TEXTURE_URL = \"/textures/eclipse-corona-unreal-mask-v3.png\";",
            "const CORONA_BILLBOARD_RADIUS_IN_MOON_RADII = 1.90;",
            "angularDiscIntersectsViewport(cameraToSun",
            "angularDiscIntersectsViewport(cameraToMoon",
        ]
        missing = [x for x in required if x not in source]
        if missing:
            fail("Patchul V3 pare partial in eclipse-optical-effects.ts; lipsesc: " + ", ".join(missing))
        return source, False

    if "class EclipseOpticalEffects" not in source or "this.updateTotalitySkyAmbience(coverage);" not in source:
        fail("eclipse-optical-effects.ts nu pare versiunea V6/V1 cunoscuta; nu il modific automat.")
    if "type Camera" not in source[:1200]:
        fail("Tipul Camera nu este importat in eclipse-optical-effects.ts; nu pot calcula sigur proiectia.")

    # Point the billboard at the real Unreal-exported texture processed into a luminance alpha mask.
    url_pattern = re.compile(r"(?m)^(?P<indent>[ \t]*)const\s+CORONA_TEXTURE_URL\s*=\s*['\"][^'\"]+['\"];[^\n]*$")
    urls = list(url_pattern.finditer(source))
    if len(urls) != 1:
        fail(f"Nu pot identifica unic CORONA_TEXTURE_URL in eclipse-optical-effects.ts (aparitii: {len(urls)}).")
    if "CORONA_TEXTURE_URL" in source and not re.search(r"/textures/(?:eclipse-corona-reference-v4|eclipse-corona-reference-v5|eclipse-corona-crisp-v7|eclipse-corona-unreal-clean-v2|eclipse-corona-unreal-mask-v3)\.png", urls[0].group(0)):
        fail("URL-ul actual al coroanei este necunoscut; refuz sa il suprascriu.")
    source = source[:urls[0].start()] + f'{urls[0].group("indent")}const CORONA_TEXTURE_URL = "{TEXTURE_URL}"; // {MARKER}' + source[urls[0].end():]

    # The source texture contains a black central disc and a dark outer field.
    # Its bright corona occupies about 0.68 of the texture half-width. A 1.90R
    # billboard radius maps the visible bright edge to about 1.30 lunar radii;
    # the Moon proxy masks the transparent/inner part naturally.
    old_radius_name = "CORONA_TEXTURE_OUTER_RADIUS_IN_MOON_RADII"
    new_radius_name = "CORONA_BILLBOARD_RADIUS_IN_MOON_RADII"
    decl = re.compile(r"(?m)^const\s+" + old_radius_name + r"\s*=\s*[0-9.]+;[^\n]*$")
    matches = list(decl.finditer(source))
    if len(matches) != 1:
        fail("Nu gasesc unic constanta de scala a coroanei pentru calibrarea texturii Unreal.")
    new_decl = f"const {new_radius_name} = 1.90; // bright corona edge maps to ~1.30 lunar radii; faint streamers fade beyond."
    source = source[:matches[0].start()] + new_decl + source[matches[0].end():]
    if source.count(old_radius_name) != 1:
        fail("Referintele la constanta veche de scala nu sunt cele asteptate.")
    source = source.replace(old_radius_name, new_radius_name)

    # Add a view-frustum intersection helper after focalLengthPixels.
    helper_anchor = "/**\n * Adds screen-faithful, metre-sized optical details"
    if source.count(helper_anchor) != 1:
        fail("Nu gasesc ancora unica pentru helperul de viewport din eclipse-optical-effects.ts.")
    helper = r'''/**
 * True only when the angular disc is in front of the active Cesium camera and
 * at least part of it intersects the actual drawing buffer. This prevents a
 * camera-facing corona billboard from appearing as a floating black hole while
 * the user is looking down at the terrain or away from the Sun.
 */
function angularDiscIntersectsViewport(
  direction: Cartesian3,
  angularRadius: number,
  camera: Camera,
  viewer: Viewer,
): boolean {
  const forward = Cartesian3.normalize(Cartesian3.clone(camera.directionWC), new Cartesian3());
  const depth = Cartesian3.dot(direction, forward);
  if (!(depth > 1e-8)) return false;

  const right = Cartesian3.normalize(Cartesian3.clone(camera.rightWC), new Cartesian3());
  const up = Cartesian3.normalize(Cartesian3.clone(camera.upWC), new Cartesian3());
  const focal = focalLengthPixels(camera, viewer);
  const width = Math.max(1, viewer.scene.drawingBufferWidth);
  const height = Math.max(1, viewer.scene.drawingBufferHeight);
  const centreX = width * 0.5 + focal * Cartesian3.dot(direction, right) / depth;
  const centreY = height * 0.5 - focal * Cartesian3.dot(direction, up) / depth;
  const radiusPixels = focal * Math.tan(Math.max(0, angularRadius));

  return centreX + radiusPixels >= 0 && centreX - radiusPixels <= width &&
    centreY + radiusPixels >= 0 && centreY - radiusPixels <= height;
}

'''
    source = source.replace(helper_anchor, helper + helper_anchor, 1)

    # Gate all world-space eclipse optics with the same camera visibility test.
    old_update = "    this.updateTotalitySkyAmbience(coverage);\n\n    if (coverage < DIAMOND_START_COVERAGE || !totalityCapable) {"
    new_update = f'''    this.updateTotalitySkyAmbience(coverage);

    // {MARKER}: do not render eclipse billboards when the camera does not see the Sun/Moon.
    const activeCamera = this.viewer.scene.camera;
    const sunVisible = angularDiscIntersectsViewport(cameraToSun, sunAngularRadius, activeCamera, this.viewer);
    const moonVisible = angularDiscIntersectsViewport(cameraToMoon, moonAngularRadius, activeCamera, this.viewer);
    if (!sunVisible || !moonVisible) {{
      this.hideOpticalBillboards();
      this.viewer.scene.requestRender();
      return;
    }}

    if (coverage < DIAMOND_START_COVERAGE || !totalityCapable) {{'''
    if source.count(old_update) != 1:
        fail("Nu gasesc exact punctul de update unde trebuie aplicata verificarea camerei.")
    source = source.replace(old_update, new_update, 1)

    for token in [
        f'const CORONA_TEXTURE_URL = "{TEXTURE_URL}";',
        "const CORONA_BILLBOARD_RADIUS_IN_MOON_RADII = 1.90;",
        "function angularDiscIntersectsViewport(",
        "angularDiscIntersectsViewport(cameraToSun",
        "angularDiscIntersectsViewport(cameraToMoon",
    ]:
        if token not in source:
            fail(f"Verificare finala esuata in eclipse-optical-effects.ts: {token}")
    return source, True


def atomic_write(path: Path, data: bytes) -> None:
    temp = path.with_name(path.name + ".v3tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def main() -> None:
    frontend = locate_frontend()
    texture_source = SCRIPT_DIR / TEXTURE_NAME
    width, height = validate_png(texture_source)
    celestial_path = frontend / "src" / "celestial-disc-renderer.ts"
    optical_path = frontend / "src" / "eclipse-optical-effects.ts"
    texture_target = frontend / "public" / "textures" / TEXTURE_NAME

    try:
        celestial_original = celestial_path.read_text(encoding="utf-8")
        optical_original = optical_path.read_text(encoding="utf-8")
    except OSError as exc:
        fail(f"Nu pot citi fisierele TypeScript: {exc}")

    celestial_updated, celestial_changed = patch_celestial_discs(celestial_original)
    optical_updated, optical_changed = patch_optical_effects(optical_original)

    texture_target.parent.mkdir(parents=True, exist_ok=True)
    texture_bytes = texture_source.read_bytes()
    texture_changed = not texture_target.exists() or sha256(texture_target.read_bytes()) != sha256(texture_bytes)

    if not celestial_changed and not optical_changed and not texture_changed:
        print("V3 este deja instalat complet; nu am modificat nimic.")
        print(f"Textura: {texture_target}")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, bytes | None]] = []
    targets: list[tuple[Path, bytes]] = []
    if celestial_changed:
        backups.append((celestial_path, celestial_original.encode("utf-8")))
        targets.append((celestial_path, celestial_updated.encode("utf-8")))
    if optical_changed:
        backups.append((optical_path, optical_original.encode("utf-8")))
        targets.append((optical_path, optical_updated.encode("utf-8")))
    if texture_changed:
        old_texture = texture_target.read_bytes() if texture_target.exists() else None
        backups.append((texture_target, old_texture))
        targets.append((texture_target, texture_bytes))

    backup_paths: list[Path] = []
    try:
        for path, old_data in backups:
            if old_data is None:
                continue
            backup = path.with_name(f"{path.name}.backup-corona-camera-v3-{stamp}")
            backup.write_bytes(old_data)
            backup_paths.append(backup)
        for path, data in targets:
            atomic_write(path, data)
    except OSError as exc:
        # Roll back every target written so far.
        for path, old_data in reversed(backups):
            try:
                if old_data is None:
                    if path.exists(): path.unlink()
                else:
                    atomic_write(path, old_data)
            except OSError:
                pass
        fail(f"Nu am putut salva toate modificarile; am incercat rollback complet: {exc}")

    # Read-after-write verification; rollback all if any invariant failed.
    try:
        written_celestial = celestial_path.read_text(encoding="utf-8")
        written_optical = optical_path.read_text(encoding="utf-8")
        written_texture = texture_target.read_bytes()
    except OSError as exc:
        fail(f"Scrierea s-a facut, dar verificarea ulterioara a esuat: {exc}")

    invariants = [
        MARKER in written_celestial,
        "this.sunDisc.show = sunOnScreen;" in written_celestial,
        "if (eclipsing && sunOnScreen && moonOnScreen" in written_celestial,
        MARKER in written_optical,
        f'const CORONA_TEXTURE_URL = "{TEXTURE_URL}";' in written_optical,
        "const CORONA_BILLBOARD_RADIUS_IN_MOON_RADII = 1.90;" in written_optical,
        sha256(written_texture) == sha256(texture_bytes),
    ]
    if not all(invariants):
        for path, old_data in reversed(backups):
            try:
                if old_data is None:
                    if path.exists(): path.unlink()
                else:
                    atomic_write(path, old_data)
            except OSError:
                pass
        fail("Verificarea dupa scriere a esuat; am incercat rollback la backupurile anterioare.")

    print("Corona + camera visibility V3.1 instalate cu succes.")
    print(f"Frontend: {frontend}")
    print(f"Textura RGBA: {texture_target} ({width}x{height}, SHA-256 {sha256(texture_bytes)})")
    print("Renderer discuri: Sun/Moon sunt randate numai cand discul intersecteaza viewport-ul; overlay-ul negru este sters cand Soarele iese din cadru.")
    print("Efecte Cesium: coroana, Diamond Ring si Bailey Beads sunt ascunse cand camera priveste in alta directie.")
    print("Coroana: RGB-ul sursei Unreal pastreaza detaliile; Opacity este derivata din luminanta - 0.01, cu exterior transparent si centru decupat.")
    print("Scara billboard: 1.90 raza Lunii; marginea luminoasa principala a texturii cade la aproximativ 1.30 raza Lunii, cu streamere fade in exterior.")
    print("Neschimbate: pozitiile DE440, fazele Lunii, twilight V6, pragurile Diamond/Bailey si eye adaptation dezactivat.")
    if backup_paths:
        print("Backup-uri:")
        for item in backup_paths:
            print(f"  {item}")
    print("Acum ruleaza: npm run build; daca reuseste, npm run dev.")


if __name__ == "__main__":
    main()
