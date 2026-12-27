#!/usr/bin/env bash
set -euo pipefail

# Eclipse Simulator — refined mobile UI overrides.
# Run from any location; the script locates its own frontend directory.
FRONTEND_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CSS_FILE="$FRONTEND_DIR/src/style.css"
MARKER="/* ECLIPSE_MOBILE_POLISH_V2"

if [[ ! -f "$CSS_FILE" ]]; then
  echo "EROARE: Nu gasesc $CSS_FILE" >&2
  echo "Pune scriptul in directorul frontend si ruleaza-l de acolo." >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "EROARE: python3 nu este disponibil." >&2
  exit 1
fi

if grep -qF "$MARKER" "$CSS_FILE"; then
  echo "OK: Mobile polish V2 este deja instalat in src/style.css."
  exit 0
fi

BACKUP="$CSS_FILE.backup-mobile-polish-$(date +%Y%m%d-%H%M%S)"
cp -p "$CSS_FILE" "$BACKUP"

python3 - "$CSS_FILE" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
css = path.read_text(encoding="utf-8")
marker = "/* ECLIPSE_MOBILE_POLISH_V2 */"
if marker in css:
    print("OK: override-ul exista deja; nu am modificat fisierul.")
    raise SystemExit(0)

patch = r'''

/* ECLIPSE_MOBILE_POLISH_V2
   Dedicated phone layouts. Desktop styles remain untouched.
   The short-landscape query is intentional: phones rotated sideways often
   have a CSS width above 760px, so width-only mobile breakpoints miss them.
*/

/* Shared compact controls for narrow/touch-sized screens. */
@media (max-width: 760px) {
  .top-controls-row {
    top: max(5px, env(safe-area-inset-top));
    left: max(7px, env(safe-area-inset-left));
    right: max(7px, env(safe-area-inset-right));
    height: 42px;
    gap: 5px;
    align-items: center;
  }

  .main-menu-toggle {
    flex: 0 0 48px;
    min-width: 48px;
    width: 48px;
    height: 34px;
    padding: 0 4px;
    border-radius: 7px;
    font-size: 9px;
    letter-spacing: .02em;
  }

  .simulator-shell > .top-controls-row > nav.toolbar {
    flex: 1 1 auto;
    min-width: 0;
    width: auto;
    max-width: none;
    height: 40px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 3px;
    padding: 3px;
    overflow-x: auto;
    overflow-y: hidden;
    border-radius: 7px;
    scrollbar-width: none;
  }
  .simulator-shell > .top-controls-row > nav.toolbar::-webkit-scrollbar { display: none; }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-button {
    flex: 1 0 34px;
    min-width: 34px;
    width: auto;
    height: 32px;
    min-height: 32px;
    padding: 2px;
    gap: 0;
    border-radius: 5px;
  }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-icon {
    width: 20px;
    height: 20px;
  }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-icon svg {
    width: 18px;
    height: 18px;
  }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-caption { display: none; }

  .main-menu-panel {
    top: 52px;
    left: max(7px, env(safe-area-inset-left));
    bottom: max(8px, env(safe-area-inset-bottom));
    width: min(300px, calc(100vw - 14px));
    max-height: calc(100dvh - 64px);
    border-radius: 9px;
  }
  .main-menu-heading { min-height: 38px; font-size: 10px; }
  .main-menu-entry { min-height: 39px; grid-template-columns: 24px minmax(0,1fr) 14px; gap: 7px; padding: 4px 8px; font-size: 12px; }
  .main-menu-entry-icon { font-size: 17px; }

  /* Minimal telemetry pill. Detailed values remain available in the telemetry panel. */
  .flight-hud {
    top: 51px;
    left: max(7px, env(safe-area-inset-left));
    width: auto;
    max-width: min(185px, calc(100vw - 100px));
    max-height: none;
    padding: 6px 8px;
    border-radius: 7px;
  }
  .flight-hud .hud-clock,
  .flight-hud .hud-speed,
  .flight-hud .hud-divider,
  .flight-hud .hud-grid,
  .flight-hud .hud-section-title,
  .flight-hud .hud-eclipse-status { display: none !important; }
  .flight-hud .hud-head { gap: 6px; font-size: 7px; letter-spacing: .07em; }

  .brand-lockup, .bottom-hints, .scene-status { display: none !important; }
  .scene-notice {
    top: 91px;
    right: 7px;
    left: 7px;
    bottom: auto;
    max-width: none;
    padding: 6px 8px;
    font-size: 8px;
  }

  .compass-widget { top: 53px; right: 8px; margin: 0; gap: 2px; }
  .compass-ring { width: 43px; height: 43px; }
  .compass-ring span { font-size: 6px; }
  .compass-ring .north { top: 2px; }
  .compass-ring .east { right: 3px; }
  .compass-ring .south { bottom: 2px; }
  .compass-ring .west { left: 3px; }
  .compass-needle { height: 29px; }
  .compass-needle::before { left: -3px; border-left-width: 4px; border-right-width: 4px; border-bottom-width: 13px; }
  .compass-needle::after { top: 13px; left: -3px; border-left-width: 4px; border-right-width: 4px; border-top-width: 14px; }
  .compass-needle i { top: 12px; left: -2px; width: 5px; height: 5px; }
  .compass-ring b { width: 3px; height: 3px; }
  .compass-widget small { font-size: 6px; }

  .zoom-controls { top: 103px; right: 8px; bottom: auto; gap: 3px; }
  .zoom-controls button { width: 27px; height: 27px; border-radius: 6px; }
  .zoom-controls svg { width: 13px; height: 13px; }

  /* Touch sticks stay usable but stop dominating the scene. */
  .virtual-stick { width: 72px; height: 72px; bottom: calc(96px + env(safe-area-inset-bottom)); }
  .virtual-stick-left { left: max(8px, env(safe-area-inset-left)); }
  .virtual-stick-right { right: max(42px, calc(env(safe-area-inset-right) + 34px)); }
  .virtual-stick-base { border-width: 1px; box-shadow: inset 0 0 0 3px rgba(122,225,235,.13), inset 0 0 12px rgba(81,231,242,.20), 0 3px 12px rgba(0,0,0,.32); }
  .virtual-stick-base::before { inset: 17%; }
  .virtual-stick-direction { font-size: 6px; }
  .virtual-stick-direction-up { top: 5px; }
  .virtual-stick-direction-right { right: 5px; }
  .virtual-stick-direction-down { bottom: 5px; }
  .virtual-stick-direction-left { left: 5px; }
  .virtual-stick-knob { width: 29px; height: 29px; border-width: 1px; box-shadow: 0 2px 6px rgba(0,0,0,.4), 0 0 0 3px rgba(15,57,76,.48), inset 0 1px 3px rgba(255,255,255,.45); }

  /* Compact playback dock: clock above, essential transport below. */
  .simulation-playback-dock {
    left: 50%;
    right: auto;
    bottom: max(5px, env(safe-area-inset-bottom));
    transform: translateX(-50%);
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    grid-template-areas: "clock clock clock" "transport presets calendar";
    align-items: center;
    justify-content: stretch;
    gap: 4px;
    width: calc(100vw - 12px);
    max-width: calc(100vw - 12px);
    padding: 5px;
    border-radius: 8px;
  }
  .simulation-playback-clock { grid-area: clock; max-width: none; width: 100%; text-align: center; font-size: 8px; }
  .simulation-playback-transport { grid-area: transport; gap: 3px; }
  .simulation-playback-rate { display: none !important; }
  .simulation-playback-presets { grid-area: presets; display: flex; min-width: 0; gap: 3px; }
  .simulation-playback-dock .simulation-playback-calendar { grid-area: calendar; min-width: 31px; }
  .simulation-playback-dock button { min-width: 27px; min-height: 27px; padding: 4px 5px; border-radius: 5px; font-size: 8px; }
  .simulation-playback-dock .simulation-playback-toggle { min-width: 29px; font-size: 10px; }
  .simulation-playback-presets button { flex: 1 1 0; min-width: 0; padding-left: 3px; padding-right: 3px; font-size: 7px; }

  .eclipse-contact-timeline {
    left: 7px;
    right: 7px;
    bottom: calc(91px + env(safe-area-inset-bottom));
    transform: none;
    width: auto;
    max-width: none;
    max-height: 72px;
    overflow: hidden;
    padding: 4px 6px;
    border-radius: 7px;
  }
  .eclipse-contact-timeline-heading { gap: 6px; margin-bottom: 4px; }
  .eclipse-contact-timeline-heading > span { font-size: 7px; }
  .eclipse-contact-timeline-heading small { display: none; }
  .eclipse-contact-timeline-heading > button { width: 18px; height: 18px; font-size: 14px; }
  .eclipse-contact-timeline-track { gap: 4px; padding-bottom: 2px; }
  .eclipse-contact-marker { flex: 0 0 100px; min-width: 100px; gap: 2px; padding: 4px 6px; }
  .eclipse-contact-marker-key { font-size: 9px; }
  .eclipse-contact-marker-label { font-size: 7px; }
  .eclipse-contact-marker strong { font-size: 7px; }

  .astronomical-telemetry-panel {
    z-index: 40;
    top: auto;
    right: 7px;
    bottom: calc(96px + env(safe-area-inset-bottom));
    left: 7px;
    width: auto;
    max-width: none;
    max-height: min(42dvh, 300px);
    transform: none;
    padding: 8px 9px;
    border-radius: 8px;
  }
  .astronomical-telemetry-header { min-height: 28px; }
  .astronomical-telemetry-header h2 { font-size: 10px; }
  .astronomical-telemetry-close { width: 30px; min-width: 30px; height: 28px; font-size: 18px; }
  .astronomical-telemetry-rule { height: 2px; margin: 6px 0; }
  .astronomical-telemetry-target { padding: 1px 3px 6px; }
  .astronomical-telemetry-target strong { font-size: 14px; }
  .astronomical-telemetry-grid > div { min-height: 23px; padding: 3px 2px; }
  .astronomical-telemetry-grid > div span,
  .astronomical-telemetry-grid > div strong { font-size: 8px; }

  .time-control-panel, .optics-panel, .video-export-panel, .camera-perspectives-panel,
  .local-circumstances-panel, .eclipse-panel {
    z-index: 60;
    width: calc(100vw - 14px);
    max-width: none;
    max-height: calc(100dvh - 14px - env(safe-area-inset-top) - env(safe-area-inset-bottom));
    border-radius: 9px;
  }
  .time-control-content, .optics-content { padding: 8px; gap: 7px; }
  .time-control-card, .optics-card { padding: 8px; }
}

/* Portrait phones: keep the scene clear and stack only what must be stacked. */
@media (max-width: 760px) and (orientation: portrait) {
  .flight-hud { top: 51px; }
  .compass-widget { top: 54px; }
  .virtual-stick { width: 70px; height: 70px; bottom: calc(96px + env(safe-area-inset-bottom)); }
  .virtual-stick-right { right: 42px; }
  .simulation-playback-dock { max-height: 76px; }
  .eclipse-contact-timeline { bottom: calc(91px + env(safe-area-inset-bottom)); }
  .astronomical-telemetry-panel { max-height: min(40dvh, 290px); }
}

/* Landscape phones and short touch viewports (e.g. 852x393 / 915x412).
   This breakpoint catches phones whose landscape width is > 760px. */
@media (orientation: landscape) and (max-width: 1100px) and (max-height: 600px) {
  .top-controls-row {
    top: max(4px, env(safe-area-inset-top));
    left: max(7px, env(safe-area-inset-left));
    right: max(7px, env(safe-area-inset-right));
    height: 38px;
    gap: 5px;
  }
  .main-menu-toggle {
    flex: 0 0 46px;
    min-width: 46px;
    width: 46px;
    height: 30px;
    padding: 0 3px;
    font-size: 8px;
  }
  .simulator-shell > .top-controls-row > nav.toolbar {
    flex: 1 1 auto;
    width: auto;
    max-width: none;
    min-width: 0;
    height: 36px;
    gap: 3px;
    padding: 2px;
    overflow-x: auto;
    overflow-y: hidden;
    scrollbar-width: none;
  }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-button {
    flex: 1 0 34px;
    min-width: 34px;
    width: auto;
    height: 30px;
    min-height: 30px;
    padding: 1px;
    gap: 0;
  }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-icon { width: 18px; height: 18px; }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-icon svg { width: 16px; height: 16px; }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-caption { display: none; }

  .main-menu-panel { top: 44px; left: 7px; bottom: 7px; width: min(270px, calc(100vw - 14px)); max-height: calc(100dvh - 51px); }
  .main-menu-heading { min-height: 32px; font-size: 9px; }
  .main-menu-entry { min-height: 34px; font-size: 10px; }

  .flight-hud {
    top: 45px;
    left: 7px;
    max-width: 150px;
    padding: 4px 6px;
    border-radius: 6px;
  }
  .flight-hud .hud-head { font-size: 6px; }
  .brand-lockup, .bottom-hints, .scene-status { display: none !important; }
  .scene-notice { top: 84px; right: 7px; left: 7px; bottom: auto; max-width: none; padding: 4px 7px; font-size: 7px; }

  .compass-widget { top: 47px; right: 8px; margin: 0; gap: 1px; }
  .compass-ring { width: 38px; height: 38px; }
  .compass-ring span { font-size: 5px; }
  .compass-needle { height: 25px; }
  .compass-needle::before { left: -3px; border-left-width: 3px; border-right-width: 3px; border-bottom-width: 11px; }
  .compass-needle::after { top: 11px; left: -3px; border-left-width: 3px; border-right-width: 3px; border-top-width: 12px; }
  .compass-needle i { top: 10px; left: -2px; width: 4px; height: 4px; }
  .compass-widget small { font-size: 5px; }

  .zoom-controls { top: 91px; right: 8px; bottom: auto; gap: 2px; }
  .zoom-controls button { width: 24px; height: 24px; }
  .zoom-controls svg { width: 12px; height: 12px; }

  .virtual-stick { width: 58px; height: 58px; bottom: calc(49px + env(safe-area-inset-bottom)); }
  .virtual-stick-left { left: 8px; }
  .virtual-stick-right { right: 40px; }
  .virtual-stick-base { border-width: 1px; box-shadow: inset 0 0 0 2px rgba(122,225,235,.12), inset 0 0 9px rgba(81,231,242,.18), 0 2px 8px rgba(0,0,0,.3); }
  .virtual-stick-direction { font-size: 5px; }
  .virtual-stick-direction-up { top: 4px; }
  .virtual-stick-direction-right { right: 4px; }
  .virtual-stick-direction-down { bottom: 4px; }
  .virtual-stick-direction-left { left: 4px; }
  .virtual-stick-knob { width: 24px; height: 24px; border-width: 1px; box-shadow: 0 1px 4px rgba(0,0,0,.4), 0 0 0 2px rgba(15,57,76,.45), inset 0 1px 2px rgba(255,255,255,.4); }

  .simulation-playback-dock {
    left: 50%;
    right: auto;
    bottom: max(4px, env(safe-area-inset-bottom));
    transform: translateX(-50%);
    display: flex;
    flex-flow: row nowrap;
    align-items: center;
    justify-content: space-between;
    gap: 4px;
    width: calc(100vw - 14px);
    max-width: calc(100vw - 14px);
    min-height: 38px;
    padding: 4px 5px;
    border-radius: 7px;
  }
  .simulation-playback-clock { flex: 0 1 126px; min-width: 0; max-width: 126px; text-align: left; font-size: 7px; }
  .simulation-playback-transport { flex: 0 0 auto; gap: 2px; }
  .simulation-playback-rate { display: none !important; }
  .simulation-playback-presets { flex: 1 1 auto; min-width: 0; gap: 2px; }
  .simulation-playback-dock button { min-width: 23px; min-height: 27px; padding: 3px 4px; border-radius: 4px; font-size: 7px; }
  .simulation-playback-dock .simulation-playback-toggle { min-width: 25px; font-size: 9px; }
  .simulation-playback-presets button { flex: 1 1 0; min-width: 0; padding-left: 2px; padding-right: 2px; font-size: 6px; }
  .simulation-playback-dock .simulation-playback-calendar { flex: 0 0 31px; min-width: 31px; }

  .eclipse-contact-timeline {
    left: 7px;
    right: 7px;
    bottom: calc(48px + env(safe-area-inset-bottom));
    transform: none;
    width: auto;
    max-width: none;
    max-height: 66px;
    overflow: hidden;
    padding: 3px 5px;
    border-radius: 6px;
  }
  .eclipse-contact-timeline-heading { gap: 5px; margin-bottom: 2px; }
  .eclipse-contact-timeline-heading > span { font-size: 6px; }
  .eclipse-contact-timeline-heading small { display: none; }
  .eclipse-contact-timeline-heading > button { width: 16px; height: 16px; font-size: 12px; }
  .eclipse-contact-timeline-track { gap: 3px; padding-bottom: 1px; }
  .eclipse-contact-marker { flex: 0 0 90px; min-width: 90px; gap: 1px; padding: 3px 4px; }
  .eclipse-contact-marker-key { font-size: 8px; }
  .eclipse-contact-marker-label { font-size: 6px; }
  .eclipse-contact-marker strong { font-size: 6px; }

  .astronomical-telemetry-panel {
    top: 45px;
    right: 7px;
    left: auto;
    bottom: calc(48px + env(safe-area-inset-bottom));
    width: min(270px, 42vw);
    max-width: 270px;
    max-height: calc(100dvh - 100px - env(safe-area-inset-top) - env(safe-area-inset-bottom));
    transform: none;
    padding: 7px 8px;
    border-radius: 7px;
  }
  .astronomical-telemetry-header { min-height: 25px; }
  .astronomical-telemetry-kicker { font-size: 6px; }
  .astronomical-telemetry-header h2 { font-size: 9px; }
  .astronomical-telemetry-close { width: 25px; min-width: 25px; height: 24px; font-size: 16px; }
  .astronomical-telemetry-rule { height: 2px; margin: 5px 0; }
  .astronomical-telemetry-target { padding: 1px 2px 5px; }
  .astronomical-telemetry-target span { font-size: 6px; }
  .astronomical-telemetry-target strong { font-size: 12px; }
  .astronomical-telemetry-target small { font-size: 6px; }
  .astronomical-telemetry-grid > div { min-height: 21px; padding: 2px; gap: 5px; }
  .astronomical-telemetry-grid > div span,
  .astronomical-telemetry-grid > div strong { font-size: 7px; }
  .astronomical-telemetry-footnote { padding-top: 5px; font-size: 5px; }

  .time-control-panel, .optics-panel, .video-export-panel, .camera-perspectives-panel,
  .local-circumstances-panel, .eclipse-panel {
    top: 44px;
    bottom: 44px;
    left: 50%;
    width: min(520px, calc(100vw - 14px));
    max-height: calc(100dvh - 88px - env(safe-area-inset-top) - env(safe-area-inset-bottom));
    transform: translateX(-50%);
    border-radius: 8px;
  }
  .time-control-content, .optics-content { padding: 6px 8px; gap: 5px; }
  .time-control-card, .optics-card { padding: 7px 8px; }
  .camera-perspectives-grid { grid-template-columns: repeat(2, minmax(0,1fr)); gap: 5px; padding: 7px; }
  .camera-perspective-option { min-height: 48px; padding: 6px; gap: 6px; }
  .camera-perspective-symbol { width: 25px; min-width: 25px; height: 25px; font-size: 16px; }
  .camera-perspective-copy strong { font-size: 7px; }
  .camera-perspective-copy small { font-size: 7px; }
}

/* Very short landscape devices: remove nonessential chrome before sacrificing scene size. */
@media (orientation: landscape) and (max-width: 900px) and (max-height: 430px) {
  .simulation-playback-clock { flex-basis: 105px; max-width: 105px; }
  .eclipse-contact-timeline { max-height: 56px; }
  .eclipse-contact-marker { flex-basis: 78px; min-width: 78px; }
  .astronomical-telemetry-panel { width: min(245px, 38vw); }
}
'''

path.write_text(css.rstrip() + "\n" + patch + "\n", encoding="utf-8")
print("OK: mobile polish V2 adaugat in src/style.css")
PY

if ! grep -qF "$MARKER" "$CSS_FILE"; then
  echo "EROARE: markerul patch-ului nu a fost gasit dupa scriere." >&2
  cp -p "$BACKUP" "$CSS_FILE"
  exit 1
fi

echo "Backup: $BACKUP"
echo "Desktop CSS ramas nemodificat in afara override-urilor media mobile."
echo "Vite dev server va reincarca automat CSS-ul daca ruleaza."
