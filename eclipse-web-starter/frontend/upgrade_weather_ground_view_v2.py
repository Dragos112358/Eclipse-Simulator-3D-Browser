#!/usr/bin/env python3
"""Gate volumetric weather to low-altitude ground view and connect the left menu."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

MARKER = "WEATHER_GROUND_VIEW_ONLY_V2"
MAX_AGL_M = 120.0


def fail(message: str) -> None:
    print(f"EROARE: {message}", file=sys.stderr)
    raise SystemExit(1)


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(f"Nu pot identifica unic '{label}' (aparitii: {count}); nu am modificat proiectul.")
    return source.replace(old, new, 1)


def patch_weather_system(source: str) -> tuple[str, bool]:
    if MARKER in source:
        return source, False
    if "export class WeatherSystem" not in source:
        fail("src/weather-system.ts nu contine clasa WeatherSystem asteptata.")

    changed = False

    # Keep the exported AGL threshold shared with App.tsx.
    if "WEATHER_GROUND_VIEW_MAX_AGL_M" not in source:
        anchor = "export const DEFAULT_WEATHER_SETTINGS: WeatherSettings = {"
        source = replace_once(
            source,
            anchor,
            f"export const WEATHER_GROUND_VIEW_MAX_AGL_M = {MAX_AGL_M:.0f}; // {MARKER}\n\n" + anchor,
            "constanta limitei AGL",
        )
        changed = True

    # Cesium 1.140: `Scene.context` is runtime-accessible but absent from the public Scene type.
    old_depth = """    if (!viewer.scene.context.depthTexture) {
      console.warn('[Weather] Volumetric clouds and height fog require depth-texture support. Weather controls will remain available but rendering is disabled.');
      this.stage = null;
      return;
    }

"""
    new_depth = """    // Cesium 1.140 exposes the rendering context at runtime, but Scene's
    // public TypeScript declaration does not include `context`.
    const sceneContext = (viewer.scene as unknown as { context?: { depthTexture?: boolean } }).context;
    if (!sceneContext?.depthTexture) {
      console.warn('[Weather] Volumetric clouds and height fog require depth-texture support. Weather controls will remain available but rendering is disabled.');
      this.stage = null;
      return;
    }

"""
    if old_depth in source:
        source = replace_once(source, old_depth, new_depth, "verificarea depthTexture")
        changed = True
    elif "const sceneContext = (viewer.scene as unknown as { context?: { depthTexture?: boolean } }).context;" not in source:
        fail("Nu recunosc verificarea depthTexture; nu modific automat.")

    # Avoid assigning the union returned by PostProcessStageCollection.add().
    old_stage_start = "    this.stage = viewer.scene.postProcessStages.add(new PostProcessStage({\n"
    new_stage_start = "    const weatherStage = new PostProcessStage({\n"
    old_stage_end = """      },
    }));
    this.applyStageVisibility();
"""
    new_stage_end = """      },
    });
    // Keep the concrete PostProcessStage instance; add() has a wider union type.
    viewer.scene.postProcessStages.add(weatherStage);
    this.stage = weatherStage;
    this.applyStageVisibility();
"""
    if old_stage_start in source:
        source = replace_once(source, old_stage_start, new_stage_start, "initializarea stage-ului meteo")
        source = replace_once(source, old_stage_end, new_stage_end, "finalul stage-ului meteo")
        changed = True
    elif not all(x in source for x in (
        "const weatherStage = new PostProcessStage({",
        "viewer.scene.postProcessStages.add(weatherStage);",
        "this.stage = weatherStage;",
    )):
        fail("Nu recunosc initializarea PostProcessStage; nu modific automat.")

    # Add an explicit per-frame visibility gate. It defaults closed until App reports ground-level mode.
    settings_anchor = "  private settings: WeatherSettings = { ...DEFAULT_WEATHER_SETTINGS };\n"
    if "private groundViewEnabled = false;" not in source:
        source = replace_once(
            source,
            settings_anchor,
            settings_anchor + "  private groundViewEnabled = false;\n",
            "starea groundViewEnabled",
        )
        changed = True

    method_marker = "  setViewContext(groundViewEnabled: boolean): void { // " + MARKER
    if method_marker not in source:
        set_settings_anchor = "  setSettings(settings: WeatherSettings): void {\n"
        method = f"""  setViewContext(groundViewEnabled: boolean): void {{ // {MARKER}
    if (this.destroyed || this.viewer.isDestroyed()) return;
    const next = Boolean(groundViewEnabled);
    if (this.groundViewEnabled === next) return;
    this.groundViewEnabled = next;
    this.applyStageVisibility();
    this.viewer.scene.requestRender();
  }}

"""
        source = replace_once(source, set_settings_anchor, method + set_settings_anchor, "metoda setViewContext")
        changed = True

    old_visibility = """    const visible = this.settings.cloudCoverage > 0.001 ||
      this.settings.fogDensity > 0.00001 ||
      this.settings.enableRain ||
      this.settings.enableSnow;
"""
    new_visibility = """    const hasWeather = this.settings.cloudCoverage > 0.001 ||
      this.settings.fogDensity > 0.00001 ||
      this.settings.enableRain ||
      this.settings.enableSnow;
    // Clouds, fog and precipitation are entirely suppressed in top/overhead views
    // and whenever the drone is above the ground-level AGL limit.
    const visible = this.groundViewEnabled && hasWeather;
"""
    if old_visibility in source:
        source = replace_once(source, old_visibility, new_visibility, "gate-ul de vizibilitate")
        changed = True
    elif "const visible = this.groundViewEnabled && hasWeather;" not in source:
        fail("Nu recunosc calculul vizibilitatii weather stage.")

    # Stronger default height fog and a wider practical range for user tuning.
    if "  fogDensity: 0," in source:
        source = replace_once(source, "  fogDensity: 0,", "  fogDensity: 0.12,", "densitatea implicita a cetii")
        changed = True
    elif "  fogDensity: 0.12," not in source:
        fail("Nu recunosc valoarea implicita fogDensity.")

    if "  fogHeightFalloff: 0.65," in source:
        source = replace_once(source, "  fogHeightFalloff: 0.65,", "  fogHeightFalloff: 0.35,", "falloff-ul implicit al cetii")
        changed = True
    elif "  fogHeightFalloff: 0.35," not in source:
        fail("Nu recunosc valoarea implicita fogHeightFalloff.")

    old_clamp = "fogDensity: Math.min(0.2, Math.max(0, Number(settings.fogDensity) || 0)),"
    new_clamp = "fogDensity: Math.min(0.8, Math.max(0, Number(settings.fogDensity) || 0)),"
    if old_clamp in source:
        source = replace_once(source, old_clamp, new_clamp, "limita maxima a cetii")
        changed = True
    elif new_clamp not in source:
        fail("Nu recunosc clamp-ul fogDensity.")

    if MARKER not in source:
        source += f"\n// {MARKER}\n"
        changed = True
    return source, changed


def patch_weather_panel(source: str) -> tuple[str, bool]:
    changed = False
    old_max = "            max={0.2}\n            step={0.001}"
    new_max = "            max={0.8}\n            step={0.005}"
    if old_max in source:
        source = replace_once(source, old_max, new_max, "intervalul slider-ului Fog Density")
        changed = True
    elif new_max not in source:
        fail("Nu recunosc slider-ul Fog Density din WeatherPanel.tsx.")

    if "WEATHER_GROUND_VIEW_ONLY_V2" not in source:
        anchor = "          <div className=\"weather-panel-actions\">"
        note = """          <div className="weather-ground-note">CLOUDS &amp; FOG ARE ACTIVE ONLY IN GROUND / FPV VIEW BELOW 120 m AGL.</div>

"""
        source = replace_once(source, anchor, note + anchor, "nota modului de vizualizare")
        source += "\n// WEATHER_GROUND_VIEW_ONLY_V2\n"
        changed = True
    return source, changed


def patch_app(source: str) -> tuple[str, bool]:
    changed = False
    if "WEATHER_PANEL_VOLUMETRIC_CLOUDS_V1" not in source:
        fail("Weather System V1 nu este instalat in App.tsx.")

    # Share the AGL threshold with the weather renderer.
    old_import = "import { WeatherSystem, DEFAULT_WEATHER_SETTINGS, type WeatherSettings } from './weather-system';"
    new_import = "import { WeatherSystem, DEFAULT_WEATHER_SETTINGS, WEATHER_GROUND_VIEW_MAX_AGL_M, type WeatherSettings } from './weather-system';"
    if old_import in source:
        source = replace_once(source, old_import, new_import, "importul WeatherSystem")
        changed = True
    elif new_import not in source:
        fail("Nu recunosc importul WeatherSystem din App.tsx.")

    # The menu item already exists in the project; route its id instead of showing the fallback notice.
    if "{ id: 'weather', label: 'Weather Conditions'" not in source:
        fail("Nu gasesc intrarea Weather Conditions in MAIN_MENU_ENTRIES.")

    select_start = "  const selectMainMenuEntry = useCallback((entry: MainMenuEntry) => {\n    setActiveMainMenuEntry(entry.id);\n    setMainMenuOpen(false);\n"
    select_new = select_start + "    if (entry.id !== 'weather') setWeatherOpen(false);\n"
    if "if (entry.id !== 'weather') setWeatherOpen(false);" not in source:
        if select_start not in source:
            fail("Nu recunosc handler-ul selectMainMenuEntry.")
        source = replace_once(source, select_start, select_new, "inceputul handler-ului meniului")
        changed = True

    menu_anchor = "    setOverlaysPanelOpen(false);\n    // LOCATION_PLACEMENT_MENU_FIX_V1"
    menu_branch = """    if (entry.id === 'weather') {
      setWeatherOpen(true);
      setEclipsePanelOpen(false);
      setEclipseCalculatorOpen(false);
      setLocationPlacementOpen(false);
      setTimeControlOpen(false);
      setOpticsOpen(false);
      opticsOpenRef.current = false;
      setLocalCircumstancesOpen(false);
      setVideoExportOpen(false);
      setCameraPerspectivesOpen(false);
      setEclipsePathOpen(false);
      setSettingsOpen(false);
      setSettingsCreditsOpen(false);
      setSettingsLocationPickerOpen(false);
      setBookmarksOpen(false);
      astronomicalTelemetryOpenRef.current = false;
      setAstronomicalTelemetryOpen(false);
      setHelpSearchOpen(false);
      return;
    }

"""
    weather_branch_marker = "if (entry.id === 'weather') {\n      setWeatherOpen(true);"
    if weather_branch_marker not in source:
        if menu_anchor not in source:
            fail("Nu pot insera ruta Weather Conditions in selectMainMenuEntry.")
        source = replace_once(source, menu_anchor, menu_branch + menu_anchor, "ruta Weather Conditions din meniul principal")
        changed = True

    # Report the rendering context in the per-frame callback before other early returns.
    old_pre_render = """        const current = activeViewer();
        if (!current) return;
        const targets = celestialFrameTargetsEcefRef.current;
"""
    new_pre_render = """        const current = activeViewer();
        if (!current) return;
        const weatherGroundViewEnabled =
          (cameraModeRef.current === 'ground' || cameraModeRef.current === 'fpv') &&
          droneAltitudeOffsetRef.current <= WEATHER_GROUND_VIEW_MAX_AGL_M;
        weatherSystemRef.current?.setViewContext(weatherGroundViewEnabled);
        const targets = celestialFrameTargetsEcefRef.current;
"""
    if old_pre_render in source:
        source = replace_once(source, old_pre_render, new_pre_render, "actualizarea vizibilitatii meteo la fiecare frame")
        changed = True
    elif "weatherSystemRef.current?.setViewContext(weatherGroundViewEnabled);" not in source:
        fail("Nu gasesc callback-ul onCelestialPreRender asteptat pentru gating-ul meteo.")

    if MARKER not in source:
        source += f"\n// {MARKER}\n"
        changed = True
    return source, changed


def read_text(path: Path) -> tuple[str, str, bytes]:
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    return raw.decode("utf-8"), newline, raw


def write_text(path: Path, text: str, newline: str) -> None:
    path.write_bytes(text.replace("\r\n", "\n").replace("\n", newline).encode("utf-8"))


def main() -> None:
    root = Path(__file__).resolve().parent
    app_path = root / "src" / "App.tsx"
    weather_path = root / "src" / "weather-system.ts"
    panel_path = root / "src" / "components" / "weather" / "WeatherPanel.tsx"

    for path in (app_path, weather_path, panel_path):
        if not path.is_file():
            fail(f"Lipseste {path.relative_to(root)}. Ruleaza din frontend si verifica instalarea Weather System V1.")

    app, app_nl, app_raw = read_text(app_path)
    weather, weather_nl, weather_raw = read_text(weather_path)
    panel, panel_nl, panel_raw = read_text(panel_path)

    next_weather, weather_changed = patch_weather_system(weather)
    next_panel, panel_changed = patch_weather_panel(panel)
    next_app, app_changed = patch_app(app)

    if not (weather_changed or panel_changed or app_changed):
        print("Weather Ground View V2 este deja instalat. Nu am modificat fisierele.")
        return

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups = []
    for path, raw, changed in (
        (weather_path, weather_raw, weather_changed),
        (panel_path, panel_raw, panel_changed),
        (app_path, app_raw, app_changed),
    ):
        if changed:
            backup = path.with_name(f"{path.name}.backup-weather-ground-v2-{timestamp}")
            backup.write_bytes(raw)
            backups.append(backup.name)

    if weather_changed:
        write_text(weather_path, next_weather, weather_nl)
    if panel_changed:
        write_text(panel_path, next_panel, panel_nl)
    if app_changed:
        write_text(app_path, next_app, app_nl)

    print("Weather Ground View V2 instalat cu succes.")
    for name in backups:
        print(f"Backup: {name}")
    print("- Nori, ceata, ploaie si ninsoare sunt randate numai in Ground/FPV si sub 120 m AGL.")
    print("- In Top View/Overhead si la altitudine mare, post-process-ul meteo este oprit complet (dispare si gaura circulara).")
    print("- Weather Conditions din meniul principal deschide panoul ATMOSPHERIC CONDITIONS.")
    print("- Ceata: densitate implicita 0.12, falloff 0.35; slider extins pana la 0.8.")
    print("- Include si compatibilitatea de tipuri Cesium 1.140 pentru depthTexture/PostProcessStage, daca reparatia anterioara nu fusese rulata.")


if __name__ == "__main__":
    main()
