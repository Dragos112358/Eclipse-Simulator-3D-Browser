#!/usr/bin/env python3
"""Repair the Optics & Telescope TypeScript errors in an already-patched project."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys


def locate_frontend() -> Path:
    candidates = [Path.cwd(), *Path.cwd().parents, Path(__file__).resolve().parent, *Path(__file__).resolve().parents]
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        # Running from the frontend directory itself.
        if (candidate / "src/App.tsx").is_file():
            return candidate
        # Running from the repository root or eclipse-web-starter directory.
        if (candidate / "frontend/src/App.tsx").is_file():
            return candidate / "frontend"
    raise FileNotFoundError(
        "Nu gasesc frontend/src/App.tsx. Ruleaza scriptul din frontend, "
        "eclipse-web-starter sau radacina repository-ului."
    )


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: asteptam un singur bloc, am gasit {count}.")
    return source.replace(old, new, 1)


def main() -> int:
    frontend = locate_frontend()
    app_path = frontend / "src/App.tsx"
    app = app_path.read_text(encoding="utf-8")

    start_marker = "  const setOpticsFovValue = useCallback("
    end_marker = "  const refreshLocalCircumstances = useCallback(async () => {"
    start = app.find(start_marker)
    if start < 0:
        raise RuntimeError("Nu gasesc blocul Optics instalat. Nu am modificat niciun fisier.")
    end = app.find(end_marker, start)
    if end < 0:
        raise RuntimeError("Nu gasesc sfarsitul blocului Optics. Nu am modificat niciun fisier.")

    block = app[start:end]
    if "const openOptics = useCallback(" not in block:
        raise RuntimeError("Blocul Optics este incomplet. Nu am modificat niciun fisier.")

    # Narrow Cesium's frustum union before accessing the perspective-only `fov` field.
    old_fov_set = """    const safeFov = clamp(value, 0.001, 135);
    opticsFovRef.current = safeFov;
    setOpticsFov(safeFov);
    // Cesium PerspectiveFrustum.fov is horizontal when aspect ratio >= 1.
    const frustum = viewer.camera.frustum;
    if ('fov' in frustum) frustum.fov = CesiumMath.toRadians(safeFov);
    viewer.scene.requestRender();"""
    new_fov_set = """    const safeFov = clamp(value, 0.001, 135);
    const frustum = viewer.camera.frustum;
    if (!('fov' in frustum) || typeof frustum.fov !== 'number') {
      setOpticsError('The active Cesium camera frustum does not support perspective FOV controls.');
      return;
    }
    opticsFovRef.current = safeFov;
    setOpticsFov(safeFov);
    // Cesium PerspectiveFrustum.fov is horizontal when aspect ratio >= 1.
    frustum.fov = CesiumMath.toRadians(safeFov);
    setOpticsError('');
    viewer.scene.requestRender();"""
    block = replace_once(block, old_fov_set, new_fov_set, "FOV setter")

    block = replace_once(
        block,
        "    opticsSavedFovRef.current = CesiumMath.toDegrees(camera.frustum.fov);",
        """    const savedFrustum = camera.frustum;
    if ('fov' in savedFrustum && typeof savedFrustum.fov === 'number') {
      opticsSavedFovRef.current = CesiumMath.toDegrees(savedFrustum.fov);
    } else {
      opticsSavedFovRef.current = opticsFovRef.current;
    }""",
        "Save camera FOV",
    )

    block = replace_once(
        block,
        "    viewer.camera.frustum.fov = CesiumMath.toRadians(opticsSavedFovRef.current);",
        """    const restoreFrustum = viewer.camera.frustum;
    if ('fov' in restoreFrustum && typeof restoreFrustum.fov === 'number') {
      restoreFrustum.fov = CesiumMath.toRadians(opticsSavedFovRef.current);
    }""",
        "Restore camera FOV",
    )

    block = replace_once(
        block,
        """    opticsFovRef.current = CesiumMath.toDegrees(viewer.camera.frustum.fov);
    setOpticsFov(opticsFovRef.current);""",
        """    const currentFrustum = viewer.camera.frustum;
    if ('fov' in currentFrustum && typeof currentFrustum.fov === 'number') {
      opticsFovRef.current = CesiumMath.toDegrees(currentFrustum.fov);
      setOpticsFov(opticsFovRef.current);
    } else {
      setOpticsError('The active Cesium camera frustum is not perspective.');
    }""",
        "Read camera FOV on open",
    )

    # Move the callbacks before selectMainMenuEntry, which references openOptics.
    app_without_block = app[:start] + app[end:]
    menu_marker = "  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {"
    if app_without_block.count(menu_marker) != 1:
        raise RuntimeError("Nu pot identifica unic selectMainMenuEntry. Nu am modificat niciun fisier.")
    app = app_without_block.replace(menu_marker, block + menu_marker, 1)

    # Verify declaration order and that no unsafe perspective-only fov accesses remain.
    menu_pos = app.index(menu_marker)
    open_pos = app.index("  const openOptics = useCallback(")
    if open_pos > menu_pos:
        raise RuntimeError("Ordinea callback-urilor Optics nu a fost reparata.")
    forbidden = (
        "camera.frustum.fov",
        "viewer.camera.frustum.fov",
    )
    for token in forbidden:
        if token in app:
            raise RuntimeError(f"A ramas acces direct nesigur: {token}. Nu am modificat niciun fisier.")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = Path.home() / ".eclipse-simulator-backups" / f"optics-typescript-fix-{stamp}" / "src/App.tsx"
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(app_path, backup)
    app_path.write_text(app, encoding="utf-8")

    print("Corectiile Optics & Telescope au fost aplicate.")
    print(f"Frontend: {frontend}")
    print(f"Backup: {backup}")
    print("Repara:")
    print("  - openOptics este declarat inainte de selectMainMenuEntry;")
    print("  - citirea/scrierea fov verifica daca frustum-ul Cesium este perspective.")
    print("Urmatorul pas: npm run build  (din acest folder frontend)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"EROARE: {exc}", file=sys.stderr)
        raise SystemExit(1)
