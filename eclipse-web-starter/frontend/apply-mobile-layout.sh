#!/usr/bin/env bash
set -Eeuo pipefail

# Run this script from anywhere. It edits ONLY this frontend's CSS source,
# the currently served dist CSS, and dist/index.html. It does not touch App.tsx,
# Python backend, astronomical data, or Cesium tokens.
FRONTEND_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_CSS="$FRONTEND_DIR/src/style.css"
DIST_DIR="$FRONTEND_DIR/dist"
HTML="$DIST_DIR/index.html"
MARKER="ECLIPSE_MOBILE_FIRST_LAYOUT_V2"

fail() { printf 'EROARE: %s\n' "$*" >&2; exit 1; }

[[ -f "$SRC_CSS" ]] || fail "Nu gasesc src/style.css. Pune scriptul direct in directorul frontend/ si ruleaza-l de acolo."
[[ -f "$HTML" ]] || fail "Nu gasesc dist/index.html. Frontend-ul trebuie sa fi fost construit cel putin o data."

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="$FRONTEND_DIR/.mobile-layout-backups/$STAMP"
mkdir -p "$BACKUP_DIR"
cp -p "$SRC_CSS" "$BACKUP_DIR/style.css"
cp -p "$HTML" "$BACKUP_DIR/index.html"

# Responsive overrides. Desktop (>900px and normal height) is intentionally untouched.
read -r -d '' PATCH <<'CSS' || true

/* ECLIPSE_MOBILE_FIRST_LAYOUT_V2
   Dedicated touch layouts for phone portrait, phone landscape and small tablets.
   Desktop layout is unchanged. */
@media screen and (max-width: 900px) {
  :root { --eclipse-mobile-edge: 8px; }
  html, body, #root { min-width: 0 !important; width: 100%; height: 100%; height: 100dvh; }
  body { overscroll-behavior: none; -webkit-text-size-adjust: 100%; }
  button { -webkit-tap-highlight-color: transparent; }

  /* One compact top bar: menu + horizontally scrollable icon navigation. */
  .top-controls-row {
    position: absolute;
    z-index: 100 !important;
    top: max(6px, env(safe-area-inset-top));
    left: var(--eclipse-mobile-edge);
    right: var(--eclipse-mobile-edge);
    width: auto;
    max-width: none;
    min-width: 0;
    height: 46px;
    display: flex;
    align-items: center;
    gap: 5px;
  }
  .main-menu-toggle {
    flex: 0 0 50px !important;
    width: 50px !important;
    min-width: 50px !important;
    height: 40px !important;
    padding: 0 4px !important;
    border-radius: 7px !important;
    font-size: 9px !important;
    letter-spacing: .02em !important;
  }
  .simulator-shell > .top-controls-row > nav.toolbar {
    position: relative !important;
    inset: auto !important;
    transform: none !important;
    flex: 1 1 0 !important;
    width: 0 !important;
    min-width: 0 !important;
    max-width: none !important;
    height: 44px;
    display: flex;
    flex-wrap: nowrap;
    align-items: center;
    gap: 3px !important;
    padding: 3px !important;
    overflow-x: auto !important;
    overflow-y: hidden !important;
    overscroll-behavior-x: contain;
    scrollbar-width: none;
    border-radius: 8px;
  }
  .simulator-shell > .top-controls-row > nav.toolbar::-webkit-scrollbar { display: none; }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-button {
    flex: 1 0 42px !important;
    width: 42px !important;
    min-width: 42px !important;
    height: 36px !important;
    min-height: 36px !important;
    gap: 0 !important;
    padding: 2px !important;
    border-radius: 6px !important;
  }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-icon,
  .simulator-shell > .top-controls-row > nav.toolbar .tool-icon svg {
    width: 21px !important;
    height: 21px !important;
  }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-caption { display: none !important; }
  .brand-lockup { display: none !important; }

  /* Keep only a small status chip; full telemetry remains available in the app. */
  .flight-hud {
    top: 57px !important;
    left: var(--eclipse-mobile-edge) !important;
    right: auto !important;
    width: 142px !important;
    max-width: calc(100vw - 110px) !important;
    max-height: 31px !important;
    overflow: hidden !important;
    padding: 7px 8px !important;
    border-radius: 7px !important;
    z-index: 8 !important;
  }
  .flight-hud > :not(.hud-head) { display: none !important; }
  .hud-head { gap: 6px !important; font-size: 7px !important; white-space: nowrap; }
  .status-dot { flex: 0 0 6px; }

  /* Small compass + zoom; do not compete with the toolbar. */
  .compass-widget {
    top: 58px !important;
    right: 9px !important;
    margin: 0 !important;
    gap: 2px !important;
    z-index: 8 !important;
  }
  .compass-ring { width: 43px !important; height: 43px !important; }
  .compass-ring span { font-size: 6px !important; }
  .compass-needle { height: 27px !important; }
  .compass-needle::before { left: -3px !important; border-left-width: 4px !important; border-right-width: 4px !important; border-bottom-width: 13px !important; }
  .compass-needle::after { top: 13px !important; left: -3px !important; border-left-width: 4px !important; border-right-width: 4px !important; border-top-width: 13px !important; }
  .compass-needle i { top: 11px !important; left: -2px !important; width: 5px !important; height: 5px !important; }
  .compass-widget small { font-size: 6px !important; }
  .zoom-controls {
    top: 111px !important;
    right: 9px !important;
    bottom: auto !important;
    z-index: 9 !important;
    gap: 4px !important;
  }
  .zoom-controls button { width: 32px !important; height: 32px !important; min-width: 32px; }

  /* Touch flight sticks: retain both controls but free the centre of the globe. */
  .virtual-joysticks { z-index: 10 !important; }
  .virtual-stick {
    width: 64px !important;
    height: 64px !important;
    bottom: calc(91px + env(safe-area-inset-bottom)) !important;
  }
  .virtual-stick-left { left: 9px !important; }
  .virtual-stick-right { right: 9px !important; }
  .virtual-stick-base { box-shadow: inset 0 0 0 4px rgba(122,225,235,.14), inset 0 0 13px rgba(81,231,242,.20), 0 4px 12px rgba(0,0,0,.32) !important; }
  .virtual-stick-knob { width: 27px !important; height: 27px !important; }
  .virtual-stick-direction { font-size: 6px !important; }
  .virtual-stick-direction-up { top: 4px !important; }
  .virtual-stick-direction-down { bottom: 4px !important; }
  .virtual-stick-direction-left { left: 4px !important; }
  .virtual-stick-direction-right { right: 4px !important; }

  /* Fixed, two-row playback dock. Rate entry remains in the full TIME dialog. */
  .simulation-playback-dock {
    position: absolute !important;
    z-index: 50 !important;
    left: 50% !important;
    right: auto !important;
    bottom: max(5px, env(safe-area-inset-bottom)) !important;
    transform: translateX(-50%) !important;
    display: grid !important;
    grid-template-columns: auto minmax(0, 1fr) auto;
    grid-template-areas: "clock clock clock" "transport presets calendar";
    align-items: center !important;
    justify-content: stretch !important;
    flex-wrap: nowrap !important;
    gap: 5px 4px !important;
    width: calc(100vw - 12px) !important;
    max-width: calc(100vw - 12px) !important;
    min-width: 0 !important;
    padding: 6px !important;
    border-radius: 9px !important;
    box-sizing: border-box !important;
  }
  .simulation-playback-clock {
    grid-area: clock !important;
    width: 100%;
    max-width: none !important;
    text-align: center !important;
    font-size: 8px !important;
    line-height: 1.25;
  }
  .simulation-playback-transport { grid-area: transport !important; gap: 3px !important; }
  .simulation-playback-rate { display: none !important; }
  .simulation-playback-presets {
    grid-area: presets !important;
    display: flex !important;
    flex-wrap: nowrap !important;
    min-width: 0 !important;
    justify-content: center !important;
    gap: 2px !important;
  }
  .simulation-playback-calendar {
    grid-area: calendar !important;
    min-width: 43px !important;
  }
  .simulation-playback-dock button {
    min-width: 0 !important;
    min-height: 32px !important;
    padding: 5px 5px !important;
    font-size: 8px !important;
    border-radius: 6px !important;
    touch-action: manipulation;
  }
  .simulation-playback-transport button { min-width: 30px !important; }
  .simulation-playback-presets button { flex: 1 1 0 !important; min-width: 0 !important; padding-right: 2px !important; padding-left: 2px !important; }

  /* Remove desktop keyboard hints and tiny status text from the touch canvas. */
  .bottom-hints, .scene-status { display: none !important; }
  .scene-notice {
    top: 96px !important;
    left: 8px !important;
    right: 52px !important;
    bottom: auto !important;
    width: auto !important;
    max-width: none !important;
    font-size: 8px !important;
  }

  /* Full-screen panels respect safe areas and remain scrollable. */
  .main-menu-panel {
    top: 55px !important;
    left: 8px !important;
    bottom: calc(8px + env(safe-area-inset-bottom)) !important;
    width: min(340px, calc(100vw - 16px)) !important;
    max-height: calc(100dvh - 70px) !important;
    z-index: 90 !important;
  }
  .eclipse-panel {
    top: 55px !important;
    left: 8px !important;
    right: 8px !important;
    bottom: calc(82px + env(safe-area-inset-bottom)) !important;
    width: auto !important;
    max-width: none !important;
    padding: 12px !important;
    z-index: 30 !important;
  }
  .time-control-panel, .optics-panel, .video-export-panel,
  .camera-perspectives-panel, .local-circumstances-panel,
  .astronomical-telemetry-panel, .simulator-settings-panel {
    max-width: calc(100vw - 12px) !important;
    max-height: calc(100dvh - 12px - env(safe-area-inset-top) - env(safe-area-inset-bottom)) !important;
  }
  .eclipse-contact-timeline {
    left: 6px !important;
    right: 6px !important;
    bottom: calc(88px + env(safe-area-inset-bottom)) !important;
    width: auto !important;
    max-width: none !important;
    transform: none !important;
  }
}

/* Compact portrait phones: no clipped toolbar, larger thumb targets, no overlap. */
@media screen and (max-width: 480px) and (orientation: portrait) {
  .top-controls-row { height: 43px !important; }
  .main-menu-toggle {
    flex-basis: 46px !important;
    width: 46px !important;
    min-width: 46px !important;
    height: 38px !important;
    font-size: 8px !important;
  }
  .simulator-shell > .top-controls-row > nav.toolbar { height: 41px !important; }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-button {
    flex-basis: 40px !important;
    width: 40px !important;
    min-width: 40px !important;
    height: 34px !important;
  }
  .flight-hud { top: 53px !important; max-width: calc(100vw - 86px) !important; }
  .compass-widget { top: 54px !important; }
  .zoom-controls { top: 105px !important; }
  .virtual-stick {
    width: 60px !important;
    height: 60px !important;
    bottom: calc(88px + env(safe-area-inset-bottom)) !important;
  }
  .simulation-playback-dock { gap: 4px 3px !important; padding: 5px !important; }
  .simulation-playback-dock button { min-height: 34px !important; font-size: 7px !important; }
  .simulation-playback-clock { font-size: 7px !important; }
  .simulation-playback-calendar { min-width: 39px !important; }
}

/* Short landscape phones: make the playback dock one slim row and keep the scene visible. */
@media screen and (max-width: 900px) and (max-height: 520px) and (orientation: landscape) {
  .top-controls-row { top: max(3px, env(safe-area-inset-top)) !important; height: 39px !important; }
  .main-menu-toggle { height: 34px !important; }
  .simulator-shell > .top-controls-row > nav.toolbar { height: 37px !important; }
  .simulator-shell > .top-controls-row > nav.toolbar .tool-button { height: 31px !important; }
  .flight-hud, .compass-widget, .bottom-hints, .scene-status { display: none !important; }
  .zoom-controls { top: 48px !important; right: 8px !important; }
  .virtual-stick { width: 54px !important; height: 54px !important; bottom: calc(53px + env(safe-area-inset-bottom)) !important; }
  .simulation-playback-dock {
    display: flex !important;
    flex-wrap: nowrap !important;
    justify-content: space-between !important;
    gap: 4px !important;
    width: calc(100vw - 12px) !important;
    max-width: calc(100vw - 12px) !important;
    bottom: max(3px, env(safe-area-inset-bottom)) !important;
    padding: 4px !important;
  }
  .simulation-playback-clock { flex: 0 1 120px !important; max-width: 120px !important; font-size: 7px !important; }
  .simulation-playback-transport { flex: 0 0 auto; }
  .simulation-playback-presets { flex: 1 1 auto; min-width: 0; }
  .simulation-playback-dock button { min-height: 29px !important; padding: 4px 4px !important; font-size: 7px !important; }
  .simulation-playback-calendar { flex: 0 0 39px; }
  .eclipse-contact-timeline { bottom: calc(43px + env(safe-area-inset-bottom)) !important; }
}
CSS

# Add patch once to the editable source stylesheet.
if ! grep -q "$MARKER" "$SRC_CSS"; then
  printf '%s\n' "$PATCH" >> "$SRC_CSS"
  echo "OK: override adaugat in src/style.css"
else
  echo "INFO: override-ul exista deja in src/style.css; nu il dublez."
fi

# Append to every CSS asset referenced by the current Vite index, so the live
# static server updates immediately without rebuilding JS or re-embedding tokens.
python3 - "$HTML" "$PATCH" "$MARKER" "$STAMP" "$BACKUP_DIR" <<'PY'
from pathlib import Path
import re, shutil, sys
html_path, patch, marker, stamp, backup_dir = sys.argv[1:]
html_file = Path(html_path)
dist_dir = html_file.parent
html = html_file.read_text()
css_urls = re.findall(r'''(?:href|src)=["']([^"']+\.css(?:\?[^"']*)?)["']''', html)
css_urls = [u for u in css_urls if not u.startswith(('http://', 'https://', '//'))]
if not css_urls:
    raise SystemExit('EROARE: Nu am gasit niciun fisier CSS local in dist/index.html.')

seen = set()
for url in css_urls:
    clean_url = url.split('?', 1)[0].lstrip('/')
    css_file = (dist_dir / clean_url).resolve()
    if css_file in seen:
        continue
    seen.add(css_file)
    if not css_file.is_file():
        raise SystemExit(f'EROARE: Fisier CSS lipsa: {css_file}')
    shutil.copy2(css_file, Path(backup_dir) / css_file.name)
    content = css_file.read_text()
    if marker not in content:
        with css_file.open('a') as f:
            f.write('\n' + patch + '\n')
        print(f'OK: override adaugat in dist/{clean_url}')
    else:
        print(f'INFO: override deja prezent in dist/{clean_url}')

# Cache-bust every linked CSS URL, preserving the original Vite asset filename.
def bust(match):
    url = match.group(2)
    if not url.endswith('.css'):
        return match.group(0)
    return f'{match.group(1)}{url}?mobile-layout={stamp}{match.group(3)}'
html2 = re.sub(r'''((?:href|src)=["'])([^"']+\.css)(["'])''', bust, html)
if html2 == html:
    # It may already include a query parameter or use an unusual attribute order.
    html2 = re.sub(r'''((?:href|src)=["'])([^"']+\.css)(?:\?[^"']*)?(["'])''', bust, html)
html_file.write_text(html2)
print('OK: index.html actualizat pentru cache-busting CSS')
PY

printf '\nPATCH MOBIL APLICAT.\n'
printf 'Backup: %s\n' "$BACKUP_DIR"
printf '\nUrmatorul pas: deschide versiunea curenta a aplicatiei si fa refresh complet (Ctrl+Shift+R). Pe telefon, inchide tab-ul si redeschide linkul.\n'
printf 'Nota: pentru urmatoarele build-uri Vite, override-ul ramane in src/style.css.\n'
