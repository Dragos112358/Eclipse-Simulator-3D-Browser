#!/usr/bin/env python3
"""Repair the two Cesium 1.140 TypeScript typing issues in weather-system.ts."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys


def fail(message: str) -> None:
    print(f"EROARE: {message}", file=sys.stderr)
    raise SystemExit(1)


def main() -> None:
    root = Path(__file__).resolve().parent
    app_path = root / "src" / "App.tsx"
    target = root / "src" / "weather-system.ts"

    if not app_path.is_file():
        fail("Nu gasesc src/App.tsx. Ruleaza scriptul din directorul frontend.")
    if not target.is_file():
        fail("Nu gasesc src/weather-system.ts. Ruleaza mai intai install_volumetric_weather_system_v1.py.")

    app = app_path.read_text(encoding="utf-8")
    if "WEATHER_PANEL_VOLUMETRIC_CLOUDS_V1" not in app:
        fail("Weather System V1 nu pare instalat in App.tsx; nu modific nimic.")

    raw = target.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    source = raw.decode("utf-8")

    old_depth = """    if (!viewer.scene.context.depthTexture) {
      console.warn('[Weather] Volumetric clouds and height fog require depth-texture support. Weather controls will remain available but rendering is disabled.');
      this.stage = null;
      return;
    }

"""
    new_depth = """    // Cesium 1.140 exposes the rendering context at runtime, but Scene's
    // public TypeScript declaration does not include `context`. Keep this
    // capability check without weakening the type of the rest of the scene.
    const sceneContext = (viewer.scene as unknown as { context?: { depthTexture?: boolean } }).context;
    if (!sceneContext?.depthTexture) {
      console.warn('[Weather] Volumetric clouds and height fog require depth-texture support. Weather controls will remain available but rendering is disabled.');
      this.stage = null;
      return;
    }

"""

    old_stage_start = "    this.stage = viewer.scene.postProcessStages.add(new PostProcessStage({\n"
    new_stage_start = "    const weatherStage = new PostProcessStage({\n"
    old_stage_end = """      },
    }));
    this.applyStageVisibility();
"""
    new_stage_end = """      },
    });
    // Collection.add() is typed as PostProcessStage | PostProcessStageComposite
    // in Cesium; keep our known concrete stage instead of assigning that union.
    viewer.scene.postProcessStages.add(weatherStage);
    this.stage = weatherStage;
    this.applyStageVisibility();
"""

    already_depth = "const sceneContext = (viewer.scene as unknown as { context?: { depthTexture?: boolean } }).context;"
    already_stage = "const weatherStage = new PostProcessStage({"

    changed = False
    if old_depth in source:
        if source.count(old_depth) != 1:
            fail(f"Gate-ul depthTexture apare de {source.count(old_depth)} ori; nu modific nimic.")
        source = source.replace(old_depth, new_depth, 1)
        changed = True
    elif already_depth not in source:
        fail("Nu recunosc verificarea depthTexture din weather-system.ts; nu modific nimic.")

    if old_stage_start in source:
        if source.count(old_stage_start) != 1:
            fail(f"Inițializarea stage apare de {source.count(old_stage_start)} ori; nu modific nimic.")
        if source.count(old_stage_end) != 1:
            fail(f"Finalul PostProcessStage nu este unic (aparitii: {source.count(old_stage_end)}); nu modific nimic.")
        source = source.replace(old_stage_start, new_stage_start, 1)
        source = source.replace(old_stage_end, new_stage_end, 1)
        changed = True
    elif already_stage not in source or "viewer.scene.postProcessStages.add(weatherStage);" not in source or "this.stage = weatherStage;" not in source:
        fail("Nu recunosc atribuirea PostProcessStage din weather-system.ts; nu modific nimic.")

    if not changed:
        print("Corectiile Cesium TypeScript sunt deja instalate. Nu am modificat fisierul.")
        return

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"weather-system.ts.backup-cesium-types-{timestamp}")
    backup.write_bytes(raw)
    target.write_bytes(source.replace("\r\n", "\n").replace("\n", newline).encode("utf-8"))

    print("Corectie Cesium TypeScript aplicata cu succes.")
    print(f"Backup: {backup.name}")
    print("Rezolvat: Scene.context lipsa din declaratia publica si tipul union returnat de PostProcessStageCollection.add().")
    print("App.tsx, WeatherPanel.tsx si logica shaderului nu au fost modificate.")


if __name__ == "__main__":
    main()
