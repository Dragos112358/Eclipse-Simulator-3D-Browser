#!/usr/bin/env python3
"""Install independent umbra, penumbra and antumbra appearance channels.

Targets the current Eclipse-Simulator-3D-Browser frontend source layout.
The patch is intentionally exact-match and transactional: all files are fully
patched in memory before any source file is written. Timestamped backups are
created before replacement. Safe to run a second time.
"""
from __future__ import annotations

import datetime as _dt
import os
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "SOLAR_SHADOW_DISTINCT_UMBRA_PENUMBRA_ANTUMBRA_V1"


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return source.replace(old, new, 1)


def patch_cones(source: str) -> str:
    if MARKER in source:
        return source

    source = replace_once(
        source,
        """export type SolarShadowAppearance = {
  umbraColor: string;
  umbraOpacity: number;
  penumbraColor: string;
  penumbraOpacity: number;
};""",
        """// SOLAR_SHADOW_DISTINCT_UMBRA_PENUMBRA_ANTUMBRA_V1
export type SolarShadowAppearance = {
  umbraColor: string;
  umbraOpacity: number;
  penumbraColor: string;
  penumbraOpacity: number;
  antumbraColor: string;
  antumbraOpacity: number;
};""",
        "SolarShadowAppearance type",
    )

    source = replace_once(
        source,
        """const DEFAULT_UMBRA_CSS = '#080D19';
const DEFAULT_PENUMBRA_CSS = '#33291B';""",
        """const DEFAULT_UMBRA_CSS = '#080D19';
const DEFAULT_PENUMBRA_CSS = '#33291B';
const DEFAULT_ANTUMBRA_CSS = '#49306A';""",
        "Default shadow palette",
    )

    source = replace_once(
        source,
        """uniform vec4 u_umbraColor;
uniform vec4 u_penumbraColor;
uniform float u_showUmbra;
uniform float u_showPenumbra;""",
        """uniform vec4 u_umbraColor;
uniform vec4 u_penumbraColor;
uniform vec4 u_antumbraColor;
uniform float u_showUmbra;
uniform float u_showPenumbra;
uniform float u_showAntumbra;""",
        "Ground shader colour uniforms",
    )

    source = replace_once(
        source,
        """    // The total umbra exists only where the Moon's apparent disc fully
    // contains the Sun's apparent disc. Antialias only that signed boundary.
    float containmentMargin = moonAngularRadius - separation - sunAngularRadius;
    float containmentAA = max(fwidth(containmentMargin), 2.0e-7);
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
    }""",
        """    // Total umbra: the Moon fully contains the apparent solar disc.
    float umbraContainmentMargin = moonAngularRadius - separation - sunAngularRadius;
    float umbraContainmentAA = max(fwidth(umbraContainmentMargin), 2.0e-7);
    float umbraMask = smoothstep(-umbraContainmentAA, umbraContainmentAA, umbraContainmentMargin);

    // Antumbra: the apparent solar disc fully contains the Moon. It is a
    // different physical region from total umbra and receives its own colour.
    float antumbraContainmentMargin = sunAngularRadius - separation - moonAngularRadius;
    float antumbraContainmentAA = max(fwidth(antumbraContainmentMargin), 2.0e-7);
    float antumbraMask = smoothstep(-antumbraContainmentAA, antumbraContainmentAA, antumbraContainmentMargin);

    // The penumbra channel owns only the partial-overlap annulus outside the
    // umbra/antumbra cores, regardless of which individual layers are visible.
    float penumbraMask = smoothCoverage * (1.0 - umbraMask) * (1.0 - antumbraMask);

    vec3 shaded = sceneColor.rgb;
    if (u_showPenumbra > 0.5 && u_penumbraColor.a > 0.0) {
        float alpha = clamp(u_penumbraColor.a * penumbraMask, 0.0, 1.0);
        shaded = mix(shaded, czm_gammaCorrect(u_penumbraColor.rgb), alpha);
    }
    if (u_showUmbra > 0.5 && u_umbraColor.a > 0.0) {
        float alpha = clamp(u_umbraColor.a * umbraMask, 0.0, 1.0);
        shaded = mix(shaded, czm_gammaCorrect(u_umbraColor.rgb), alpha);
    }
    if (u_showAntumbra > 0.5 && u_antumbraColor.a > 0.0) {
        float alpha = clamp(u_antumbraColor.a * smoothCoverage * antumbraMask, 0.0, 1.0);
        shaded = mix(shaded, czm_gammaCorrect(u_antumbraColor.rgb), alpha);
    }""",
        "Ground shader umbra/penumbra/antumbra masks",
    )

    source = replace_once(
        source,
        """  private showUmbraCone = false;
  private showPenumbraCone = false;
  private showUmbraGroundProjection = false;
  private showPenumbraGroundProjection = false;""",
        """  private showUmbraCone = false;
  private showPenumbraCone = false;
  private showAntumbraCone = false;
  private showUmbraGroundProjection = false;
  private showPenumbraGroundProjection = false;
  private showAntumbraGroundProjection = false;""",
        "Shadow visibility fields",
    )

    source = replace_once(
        source,
        """  private umbraColor = parseAppearanceColor(DEFAULT_UMBRA_CSS, 0.54, DEFAULT_UMBRA_CSS);
  private penumbraColor = parseAppearanceColor(DEFAULT_PENUMBRA_CSS, 0.17, DEFAULT_PENUMBRA_CSS);""",
        """  private umbraColor = parseAppearanceColor(DEFAULT_UMBRA_CSS, 0.54, DEFAULT_UMBRA_CSS);
  private penumbraColor = parseAppearanceColor(DEFAULT_PENUMBRA_CSS, 0.17, DEFAULT_PENUMBRA_CSS);
  private antumbraColor = parseAppearanceColor(DEFAULT_ANTUMBRA_CSS, 0.46, DEFAULT_ANTUMBRA_CSS);""",
        "Shadow colour fields",
    )

    source = replace_once(
        source,
        """        u_umbraColor: () => this.umbraColor,
        u_penumbraColor: () => this.penumbraColor,
        u_showUmbra: () => this.showUmbraGroundProjection ? 1.0 : 0.0,
        u_showPenumbra: () => this.showPenumbraGroundProjection ? 1.0 : 0.0,""",
        """        u_umbraColor: () => this.umbraColor,
        u_penumbraColor: () => this.penumbraColor,
        u_antumbraColor: () => this.antumbraColor,
        u_showUmbra: () => this.showUmbraGroundProjection ? 1.0 : 0.0,
        u_showPenumbra: () => this.showPenumbraGroundProjection ? 1.0 : 0.0,
        u_showAntumbra: () => this.showAntumbraGroundProjection ? 1.0 : 0.0,""",
        "Ground shader uniform bindings",
    )

    source = replace_once(
        source,
        """  setVisibility(showUmbra: boolean, showPenumbra: boolean): void {
    if (this.showUmbraCone === showUmbra && this.showPenumbraCone === showPenumbra) return;
    this.showUmbraCone = showUmbra;
    this.showPenumbraCone = showPenumbra;
    this.rebuildCones();
  }

  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean): void {
    this.showUmbraGroundProjection = showUmbra;
    this.showPenumbraGroundProjection = showPenumbra;
    this.updateGroundProjectionStage();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }""",
        """  setVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {
    if (this.showUmbraCone === showUmbra && this.showPenumbraCone === showPenumbra &&
        this.showAntumbraCone === showAntumbra) return;
    this.showUmbraCone = showUmbra;
    this.showPenumbraCone = showPenumbra;
    this.showAntumbraCone = showAntumbra;
    this.rebuildCones();
  }

  setGroundProjectionVisibility(showUmbra: boolean, showPenumbra: boolean, showAntumbra: boolean): void {
    this.showUmbraGroundProjection = showUmbra;
    this.showPenumbraGroundProjection = showPenumbra;
    this.showAntumbraGroundProjection = showAntumbra;
    this.updateGroundProjectionStage();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }""",
        "Independent 3D and ground visibility methods",
    )

    source = replace_once(
        source,
        """  setAppearance(settings: SolarShadowAppearance): void {
    const nextUmbra = parseAppearanceColor(settings.umbraColor, settings.umbraOpacity, DEFAULT_UMBRA_CSS);
    const nextPenumbra = parseAppearanceColor(settings.penumbraColor, settings.penumbraOpacity, DEFAULT_PENUMBRA_CSS);
    const changed = !Color.equals(this.umbraColor, nextUmbra) || !Color.equals(this.penumbraColor, nextPenumbra);
    if (!changed) return;
    this.umbraColor = nextUmbra;
    this.penumbraColor = nextPenumbra;
    // Ground-stage uniforms read these colour objects every rendered frame.
    // Only the comparatively small 3D cone meshes need rebuilding here.
    this.rebuildCones();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }""",
        """  setAppearance(settings: SolarShadowAppearance): void {
    const nextUmbra = parseAppearanceColor(settings.umbraColor, settings.umbraOpacity, DEFAULT_UMBRA_CSS);
    const nextPenumbra = parseAppearanceColor(settings.penumbraColor, settings.penumbraOpacity, DEFAULT_PENUMBRA_CSS);
    const nextAntumbra = parseAppearanceColor(settings.antumbraColor, settings.antumbraOpacity, DEFAULT_ANTUMBRA_CSS);
    const changed = !Color.equals(this.umbraColor, nextUmbra) ||
      !Color.equals(this.penumbraColor, nextPenumbra) || !Color.equals(this.antumbraColor, nextAntumbra);
    if (!changed) return;
    this.umbraColor = nextUmbra;
    this.penumbraColor = nextPenumbra;
    this.antumbraColor = nextAntumbra;
    // Ground-stage uniforms read these colour objects every rendered frame.
    // Only the comparatively small 3D cone meshes need rebuilding here.
    this.rebuildCones();
    if (!this.viewer.isDestroyed()) this.viewer.scene.requestRender();
  }""",
        "Three-channel shadow appearance",
    )

    source = replace_once(
        source,
        """    const anyVisible = this.showUmbraCone || this.showPenumbraCone ||
      this.showUmbraGroundProjection || this.showPenumbraGroundProjection;""",
        """    const anyVisible = this.showUmbraCone || this.showPenumbraCone || this.showAntumbraCone ||
      this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection;""",
        "Any-visible shadow layer check",
    )

    source = replace_once(
        source,
        """      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection)
    );""",
        """      (this.showUmbraGroundProjection || this.showPenumbraGroundProjection || this.showAntumbraGroundProjection)
    );""",
        "Ground-stage visibility check",
    )

    source = replace_once(
        source,
        """      (!this.showUmbraCone && !this.showPenumbraCone)) {""",
        """      (!this.showUmbraCone && !this.showPenumbraCone && !this.showAntumbraCone)) {""",
        "Cone visibility guard",
    )

    source = replace_once(
        source,
        """    if (!this.showUmbraCone && !this.showPenumbraCone) {
      if (this.conePrimitives.length > 0) this.removeConePrimitives();""",
        """    if (!this.showUmbraCone && !this.showPenumbraCone && !this.showAntumbraCone) {
      if (this.conePrimitives.length > 0) this.removeConePrimitives();""",
        "No-3D-cone cleanup guard",
    )

    old_cones = """    if (this.showUmbraCone && this.umbraColor.alpha > 0) {
      this.addCone({
        start: this.latestMoon,
        end: umbraTip,
        startRadiusM: moonRadiusM,
        endRadiusM: 0,
        segments: 64,
        clipToEarth: true,
        color: this.umbraColor,
      });

      // Antumbra is the continuation of the central shadow beyond the umbral apex.
      if (earthAxisHit !== null && umbraLengthM < earthAxisHit) {
        const antumbraEndFromMoon = distanceToEarthCentrePlane + ANTUMBRA_EXTRA_BEYOND_EARTH_M;
        const antumbraLengthM = antumbraEndFromMoon - umbraLengthM;
        if (antumbraLengthM > 1) {
          const antumbraEnd = new Cartesian3(
            this.latestMoon.x + direction.x * antumbraEndFromMoon,
            this.latestMoon.y + direction.y * antumbraEndFromMoon,
            this.latestMoon.z + direction.z * antumbraEndFromMoon,
          );
          const antumbraEndRadiusM = antumbraLengthM * (moonRadiusM / umbraLengthM);
          this.addCone({
            start: umbraTip,
            end: antumbraEnd,
            startRadiusM: 0,
            endRadiusM: antumbraEndRadiusM,
            segments: 64,
            clipToEarth: true,
            color: withScaledAlpha(this.umbraColor, 0.76),
          });
        }
      }
    }"""
    new_cones = """    if (this.showUmbraCone && this.umbraColor.alpha > 0) {
      this.addCone({
        start: this.latestMoon,
        end: umbraTip,
        startRadiusM: moonRadiusM,
        endRadiusM: 0,
        segments: 64,
        clipToEarth: true,
        color: this.umbraColor,
      });
    }

    // Antumbra is a separate continuation beyond the umbral apex. It has its
    // own visibility and colour, rather than inheriting a dimmed umbra tint.
    if (this.showAntumbraCone && this.antumbraColor.alpha > 0 &&
        earthAxisHit !== null && umbraLengthM < earthAxisHit) {
      const antumbraEndFromMoon = distanceToEarthCentrePlane + ANTUMBRA_EXTRA_BEYOND_EARTH_M;
      const antumbraLengthM = antumbraEndFromMoon - umbraLengthM;
      if (antumbraLengthM > 1) {
        const antumbraEnd = new Cartesian3(
          this.latestMoon.x + direction.x * antumbraEndFromMoon,
          this.latestMoon.y + direction.y * antumbraEndFromMoon,
          this.latestMoon.z + direction.z * antumbraEndFromMoon,
        );
        const antumbraEndRadiusM = antumbraLengthM * (moonRadiusM / umbraLengthM);
        this.addCone({
          start: umbraTip,
          end: antumbraEnd,
          startRadiusM: 0,
          endRadiusM: antumbraEndRadiusM,
          segments: 64,
          clipToEarth: true,
          color: this.antumbraColor,
        });
      }
    }"""
    source = replace_once(source, old_cones, new_cones, "Separate 3D umbra and antumbra cones")

    # The helper is no longer needed: antumbra has a full independent alpha.
    source = replace_once(
        source,
        """function withScaledAlpha(color: Color, factor: number): Color {
  return new Color(color.red, color.green, color.blue, clamp(color.alpha * factor, 0, 1));
}

""",
        "",
        "Remove inherited antumbra alpha helper",
    )

    return source


def patch_app(source: str) -> str:
    if MARKER in source:
        return source

    # Persisted settings schema + defaults + backward-compatible normalisation.
    source = replace_once(source,
        """  umbraShadowColor: string;
  umbraShadowOpacity: number;
  penumbraShadowColor: string;
  penumbraShadowOpacity: number;
};""",
        """  umbraShadowColor: string;
  umbraShadowOpacity: number;
  penumbraShadowColor: string;
  penumbraShadowOpacity: number;
  antumbraShadowColor: string;
  antumbraShadowOpacity: number;
};""",
        "Settings schema")

    source = replace_once(source,
        """  umbraShadowColor: '#080D19',
  umbraShadowOpacity: 0.54,
  penumbraShadowColor: '#33291B',
  penumbraShadowOpacity: 0.17,
};""",
        """  umbraShadowColor: '#080D19',
  umbraShadowOpacity: 0.54,
  penumbraShadowColor: '#33291B',
  penumbraShadowOpacity: 0.17,
  antumbraShadowColor: '#49306A',
  antumbraShadowOpacity: 0.46,
};""",
        "Settings default palette")

    source = replace_once(source,
        """    umbraShadowColor: normalizeHexColor(value.umbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.umbraShadowColor),
    umbraShadowOpacity: clampNumber(value.umbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.umbraShadowOpacity, 0, 1),
    penumbraShadowColor: normalizeHexColor(value.penumbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.penumbraShadowColor),
    penumbraShadowOpacity: clampNumber(value.penumbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.penumbraShadowOpacity, 0, 1),
  };""",
        """    umbraShadowColor: normalizeHexColor(value.umbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.umbraShadowColor),
    umbraShadowOpacity: clampNumber(value.umbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.umbraShadowOpacity, 0, 1),
    penumbraShadowColor: normalizeHexColor(value.penumbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.penumbraShadowColor),
    penumbraShadowOpacity: clampNumber(value.penumbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.penumbraShadowOpacity, 0, 1),
    antumbraShadowColor: normalizeHexColor(value.antumbraShadowColor, DEFAULT_SIMULATOR_SETTINGS.antumbraShadowColor),
    antumbraShadowOpacity: clampNumber(value.antumbraShadowOpacity, DEFAULT_SIMULATOR_SETTINGS.antumbraShadowOpacity, 0, 1),
  };""",
        "Settings normalisation")

    # Add independent Antumbra toggles in both the refs and React state.
    source = replace_once(source,
        """  const showUmbraConeRef = useRef(false);
  const showPenumbraConeRef = useRef(false);
  const showUmbraGroundProjectionRef = useRef(false);
  const showPenumbraGroundProjectionRef = useRef(false);""",
        """  // SOLAR_SHADOW_DISTINCT_UMBRA_PENUMBRA_ANTUMBRA_V1
  const showUmbraConeRef = useRef(false);
  const showPenumbraConeRef = useRef(false);
  const showAntumbraConeRef = useRef(false);
  const showUmbraGroundProjectionRef = useRef(false);
  const showPenumbraGroundProjectionRef = useRef(false);
  const showAntumbraGroundProjectionRef = useRef(false);""",
        "Shadow visibility refs")

    source = replace_once(source,
        """  const [showUmbraCone, setShowUmbraCone] = useState(false);
  const [showPenumbraCone, setShowPenumbraCone] = useState(false);
  const [showUmbraGroundProjection, setShowUmbraGroundProjection] = useState(false);
  const [showPenumbraGroundProjection, setShowPenumbraGroundProjection] = useState(false);""",
        """  const [showUmbraCone, setShowUmbraCone] = useState(false);
  const [showPenumbraCone, setShowPenumbraCone] = useState(false);
  const [showAntumbraCone, setShowAntumbraCone] = useState(false);
  const [showUmbraGroundProjection, setShowUmbraGroundProjection] = useState(false);
  const [showPenumbraGroundProjection, setShowPenumbraGroundProjection] = useState(false);
  const [showAntumbraGroundProjection, setShowAntumbraGroundProjection] = useState(false);""",
        "Shadow visibility states")

    source = replace_once(source,
        """      solarEclipseShadowRef.current.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current);
      solarEclipseShadowRef.current.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, showPenumbraGroundProjectionRef.current);""",
        """      solarEclipseShadowRef.current.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current, showAntumbraConeRef.current);
      solarEclipseShadowRef.current.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, showPenumbraGroundProjectionRef.current, showAntumbraGroundProjectionRef.current);""",
        "Initial shadow visibility")

    # Startup appearance is applied before the first scene frame.
    source = replace_once(source,
        """        umbraColor: startupSettings.umbraShadowColor,
        umbraOpacity: startupSettings.umbraShadowOpacity,
        penumbraColor: startupSettings.penumbraShadowColor,
        penumbraOpacity: startupSettings.penumbraShadowOpacity,
      });""",
        """        umbraColor: startupSettings.umbraShadowColor,
        umbraOpacity: startupSettings.umbraShadowOpacity,
        penumbraColor: startupSettings.penumbraShadowColor,
        penumbraOpacity: startupSettings.penumbraShadowOpacity,
        antumbraColor: startupSettings.antumbraShadowColor,
        antumbraOpacity: startupSettings.antumbraShadowOpacity,
      });""",
        "Startup shadow appearance")

    # The Apply button updates all three appearance channels live and persists them.
    source = replace_once(source,
        """      umbraColor: next.umbraShadowColor,
      umbraOpacity: next.umbraShadowOpacity,
      penumbraColor: next.penumbraShadowColor,
      penumbraOpacity: next.penumbraShadowOpacity,
    });""",
        """      umbraColor: next.umbraShadowColor,
      umbraOpacity: next.umbraShadowOpacity,
      penumbraColor: next.penumbraShadowColor,
      penumbraOpacity: next.penumbraShadowOpacity,
      antumbraColor: next.antumbraShadowColor,
      antumbraOpacity: next.antumbraShadowOpacity,
    });""",
        "Applied shadow appearance")

    # Replace the two-style Settings panel with three truly independent style cards.
    old_cards = """                <div className="shadow-style-settings">
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>UMBRA / ANTUMBRA</strong><small>Central shadow · 3D volume + ground footprint</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-umbra-shadow-color">COLOUR</label><input id="settings-umbra-shadow-color" type="color" value={settingsDraft.umbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, umbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.umbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-umbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.umbraShadowOpacity * 100)}%</strong></label><input id="settings-umbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.umbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, umbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>PENUMBRA</strong><small>Outer shadow · 3D volume + ground footprint</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-penumbra-shadow-color">COLOUR</label><input id="settings-penumbra-shadow-color" type="color" value={settingsDraft.penumbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, penumbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.penumbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-penumbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.penumbraShadowOpacity * 100)}%</strong></label><input id="settings-penumbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.penumbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, penumbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                </div>"""
    new_cards = """                <div className="shadow-style-settings">
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>UMBRA</strong><small>Total central shadow · 3D cone + ground core</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-umbra-shadow-color">COLOUR</label><input id="settings-umbra-shadow-color" type="color" value={settingsDraft.umbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, umbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.umbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-umbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.umbraShadowOpacity * 100)}%</strong></label><input id="settings-umbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.umbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, umbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>ANTUMBRA</strong><small>Annular central shadow · 3D continuation + ground core</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-antumbra-shadow-color">COLOUR</label><input id="settings-antumbra-shadow-color" type="color" value={settingsDraft.antumbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, antumbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.antumbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-antumbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.antumbraShadowOpacity * 100)}%</strong></label><input id="settings-antumbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.antumbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, antumbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                  <div className="shadow-style-card">
                    <div className="shadow-style-card-title"><strong>PENUMBRA</strong><small>Partial outer shadow · 3D cone + ground transition</small></div>
                    <div className="shadow-style-color-row"><label htmlFor="settings-penumbra-shadow-color">COLOUR</label><input id="settings-penumbra-shadow-color" type="color" value={settingsDraft.penumbraShadowColor} onChange={(event) => setSettingsDraft((current) => ({ ...current, penumbraShadowColor: event.target.value.toUpperCase() }))}/><output>{settingsDraft.penumbraShadowColor}</output></div>
                    <div className="simulator-settings-slider-row"><label htmlFor="settings-penumbra-shadow-opacity">Opacity <strong>{Math.round(settingsDraft.penumbraShadowOpacity * 100)}%</strong></label><input id="settings-penumbra-shadow-opacity" type="range" min="0" max="1" step="0.01" value={settingsDraft.penumbraShadowOpacity} onChange={(event) => setSettingsDraft((current) => ({ ...current, penumbraShadowOpacity: Number(event.target.value) }))}/></div>
                  </div>
                </div>"""
    source = replace_once(source, old_cards, new_cards, "Three independent Settings colour cards")
    source = replace_once(source,
        "<h3>UMBRA / PENUMBRA &amp; GROUND PROJECTION</h3>",
        "<h3>UMBRA / PENUMBRA / ANTUMBRA</h3>",
        "Shadow Settings heading")

    # Add a new independent Antumbra 3D visibility toggle and update both existing calls.
    source = replace_once(source,
        """                solarEclipseShadowRef.current?.setVisibility(enabled, showPenumbraConeRef.current);""",
        """                solarEclipseShadowRef.current?.setVisibility(enabled, showPenumbraConeRef.current, showAntumbraConeRef.current);""",
        "Umbra cone visibility callback")
    source = replace_once(source,
        """                solarEclipseShadowRef.current?.setVisibility(showUmbraConeRef.current, enabled);""",
        """                solarEclipseShadowRef.current?.setVisibility(showUmbraConeRef.current, enabled, showAntumbraConeRef.current);""",
        "Penumbra cone visibility callback")

    antumbra_cone_toggle = """          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Full Penumbra Cone (3D)</strong>"""
    antumbra_cone_insert = """          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Antumbra Cone (3D)</strong>
              <small>Diverging continuation beyond the umbral apex; visible for annular/hybrid geometry.</small>
            </span>
            <input
              type="checkbox"
              checked={showAntumbraCone}
              onChange={(event) => {
                const enabled = event.target.checked;
                showAntumbraConeRef.current = enabled;
                setShowAntumbraCone(enabled);
                solarEclipseShadowRef.current?.setVisibility(showUmbraConeRef.current, showPenumbraConeRef.current, enabled);
              }}
            />
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Full Penumbra Cone (3D)</strong>"""
    source = replace_once(source, antumbra_cone_toggle, antumbra_cone_insert, "Insert Antumbra 3D toggle")
    source = replace_once(source,
        "<small>Umbra; antumbra appears automatically for annular/hybrid cases</small>",
        "<small>Converging central shadow cone, terminating at its physical apex.</small>",
        "Update umbra cone description")

    # Give the ground antumbra its own switch and preserve the other two independently.
    source = replace_once(source,
        """              solarEclipseShadowRef.current?.setGroundProjectionVisibility(enabled, showPenumbraGroundProjectionRef.current);""",
        """              solarEclipseShadowRef.current?.setGroundProjectionVisibility(enabled, showPenumbraGroundProjectionRef.current, showAntumbraGroundProjectionRef.current);""",
        "Umbra ground visibility callback")
    source = replace_once(source,
        """              solarEclipseShadowRef.current?.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, enabled);""",
        """              solarEclipseShadowRef.current?.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, enabled, showAntumbraGroundProjectionRef.current);""",
        "Penumbra ground visibility callback")

    source = replace_once(source,
        """              <strong>Umbra / Antumbra on Ground (2D)</strong>
              <small>Central shadow footprint, draped over World Terrain; independent of the 3D umbra cone.</small>""",
        """              <strong>Umbra on Ground (2D)</strong>
              <small>Total central shadow footprint, draped over World Terrain.</small>""",
        "Rename Umbra ground toggle")

    ground_antumbra_insert = """          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Antumbra on Ground (2D)</strong>
              <small>Annular central footprint, using its own colour and opacity.</small>
            </span>
            <input type="checkbox" checked={showAntumbraGroundProjection} onChange={(event) => {
              const enabled = event.target.checked;
              showAntumbraGroundProjectionRef.current = enabled;
              setShowAntumbraGroundProjection(enabled);
              solarEclipseShadowRef.current?.setGroundProjectionVisibility(showUmbraGroundProjectionRef.current, showPenumbraGroundProjectionRef.current, enabled);
            }}/>
          </label>
          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Penumbra on Ground (2D)</strong>"""
    source = replace_once(source,
        """          <label className="solar-shadow-toggle">
            <span className="solar-shadow-copy">
              <strong>Penumbra on Ground (2D)</strong>""",
        ground_antumbra_insert,
        "Insert Antumbra ground toggle")

    source = source.replace(
        "3D volumes and 2D ground footprints have independent visibility. Ground footprints use the physical tangent rays from the DE440 Sun/Moon positions, intersect WGS84, then classify only terrain so the colours follow slopes and valleys rather than floating above the ground.",
        "Umbra, antumbra and penumbra have separate visibility and appearance controls. The 2D shader classifies the local visible surface from the apparent Sun/Moon discs, while the 3D cones use the physical DE440 ECEF geometry."
    )
    source = source.replace(
        "Physical ECEF positions · DE440 radii · WGS84 ray/ellipsoid clipping.",
        "Physical ECEF positions · DE440 radii · separate umbra, antumbra and penumbra appearance."
    )
    return source


def patch_css(source: str) -> str:
    if MARKER in source:
        return source
    source = replace_once(
        source,
        ".shadow-style-settings { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }",
        f"/* {MARKER} */\n.shadow-style-settings {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }}",
        "Three-column shadow style grid",
    )
    source = replace_once(
        source,
        "@media (max-width: 560px) { .shadow-style-settings { grid-template-columns: 1fr; } }",
        "@media (max-width: 760px) { .shadow-style-settings { grid-template-columns: 1fr; } }",
        "Responsive shadow style cards",
    )
    return source


def main() -> int:
    root = Path(__file__).resolve().parent
    targets = {
        root / "src" / "solar-eclipse-cones.ts": patch_cones,
        root / "src" / "App.tsx": patch_app,
        root / "src" / "simulator-settings.css": patch_css,
    }
    missing = [p for p in targets if not p.is_file()]
    if missing:
        print("INSTALL FAILED: expected frontend source files were not found:")
        for path in missing:
            print(f" - {path}")
        return 2

    originals = {path: path.read_text(encoding="utf-8") for path in targets}
    try:
        updated = {path: patcher(originals[path]) for path, patcher in targets.items()}
    except Exception as exc:
        print(f"INSTALL FAILED: {exc}")
        print("No source files were changed.")
        return 1

    if all(updated[path] == originals[path] for path in targets):
        print("Distinct shadow colours are already installed. No changes were needed.")
        return 0

    timestamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    staged: list[tuple[Path, Path]] = []
    try:
        for path, content in updated.items():
            backup = path.with_name(f"{path.name}.backup-distinct-shadow-colours-{timestamp}")
            shutil.copy2(path, backup)
            backups.append((path, backup))

            fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
            temp_path = Path(temp_name)
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(content)
            staged.append((path, temp_path))

        for path, temp_path in staged:
            os.replace(temp_path, path)

    except Exception as exc:
        for _, temp_path in staged:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass
        for path, backup in backups:
            try:
                shutil.copy2(backup, path)
            except Exception:
                pass
        print(f"INSTALL FAILED while writing files: {exc}")
        if backups:
            print("Backups were retained:")
            for _, backup in backups:
                print(f" - {backup.name}")
        return 1

    print("Distinct shadow colours installed successfully.")
    print("Changes:")
    print("  - Umbra, antumbra and penumbra now have independent colour and opacity settings")
    print("  - 3D antumbra cone has its own visibility toggle and material colour")
    print("  - 2D antumbra ground projection has its own visibility toggle and shader colour")
    print("  - Ground shader uses mutually exclusive umbra / antumbra cores and a separate penumbra transition")
    print("  - Existing umbra and penumbra preferences remain intact; older settings migrate automatically")
    print("  - Settings apply live and persist in browser localStorage")
    print("Backups:")
    for _, backup in backups:
        print(f" - {backup.name}")
    print("Next: npm run build && npm run dev")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
