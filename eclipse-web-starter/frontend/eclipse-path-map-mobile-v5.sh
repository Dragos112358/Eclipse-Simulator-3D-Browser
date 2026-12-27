#!/usr/bin/env bash
set -euo pipefail

FRONTEND_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CSS="${FRONTEND_DIR}/src/eclipse-path-map.css"

if [[ ! -f "$CSS" ]]; then
  echo "EROARE: Nu gasesc $CSS" >&2
  exit 1
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${FRONTEND_DIR}/.mobile-map-backups/${STAMP}"
mkdir -p "$BACKUP_DIR"
cp -p "$CSS" "$BACKUP_DIR/eclipse-path-map.css"

python3 - "$CSS" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
marker = "ECLIPSE_PATH_MAP_ASPECT_RATIO_POLISH_V5"

content = path.read_text(encoding="utf-8")
if marker in content:
    print("INFO: V5 este deja prezent; nu dublez regulile.")
    raise SystemExit(0)

block = r"""

/* ECLIPSE_PATH_MAP_ASPECT_RATIO_POLISH_V5
   Keep the equirectangular world map at its native 1200:560 ratio.
   Landscape touch layout uses a map column + a compact controls column;
   portrait uses a natural-ratio map with a scrollable controls area.
   Desktop styles remain unchanged. */

/* Mobile portrait */
@media screen and (max-width: 760px) and (orientation: portrait),
       screen and (pointer: coarse) and (orientation: portrait) {
  .eclipse-path-overlay {
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    padding: max(5px, env(safe-area-inset-top)) 5px max(5px, env(safe-area-inset-bottom)) !important;
    overflow: hidden !important;
  }
  .eclipse-path-window {
    display: grid !important;
    grid-template-columns: minmax(0, 1fr) !important;
    grid-template-rows: auto auto minmax(0, 1fr) auto !important;
    grid-template-areas:
      "header"
      "map"
      "controls"
      "footer" !important;
    width: 100% !important;
    height: calc(100dvh - 10px - env(safe-area-inset-top) - env(safe-area-inset-bottom)) !important;
    max-height: calc(100dvh - 10px - env(safe-area-inset-top) - env(safe-area-inset-bottom)) !important;
    min-height: 0 !important;
    border-radius: 8px !important;
  }
  .eclipse-path-header { grid-area: header !important; min-height: 42px !important; padding: 5px 8px !important; }
  .eclipse-path-header h2 { font-size: 11px !important; }
  .eclipse-path-kicker { font-size: 5px !important; }
  .eclipse-path-close { flex: 0 0 27px !important; width: 27px !important; height: 27px !important; font-size: 18px !important; }

  .eclipse-path-map-wrap {
    grid-area: map !important;
    display: block !important;
    width: 100% !important;
    min-width: 0 !important;
    padding: 5px 6px 3px !important;
    background: #080c2a !important;
  }
  .eclipse-path-world {
    width: 100% !important;
    height: auto !important;
    aspect-ratio: 1200 / 560 !important;
    min-height: 0 !important;
    max-height: 32dvh !important;
    overflow: hidden !important;
    background-size: cover !important;
    background-position: center !important;
  }
  .eclipse-path-world svg {
    width: 100% !important;
    height: 100% !important;
  }
  .eclipse-path-map-caption { padding-top: 3px !important; font-size: 5px !important; }

  .eclipse-path-controls {
    grid-area: controls !important;
    display: grid !important;
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
    align-content: start !important;
    align-items: start !important;
    min-height: 0 !important;
    padding: 6px !important;
    gap: 6px !important;
    overflow-x: hidden !important;
    overflow-y: auto !important;
    overscroll-behavior: contain !important;
    -webkit-overflow-scrolling: touch !important;
  }
  .eclipse-path-options, .eclipse-path-actions {
    min-width: 0 !important;
    padding: 7px !important;
    border-radius: 6px !important;
  }
  .eclipse-path-controls h3 { margin: 0 0 5px !important; font-size: 7px !important; }
  .eclipse-path-options label { margin: 5px 0 !important; font-size: 9px !important; line-height: 1.25 !important; }
  .eclipse-path-options input { flex: 0 0 14px !important; width: 14px !important; height: 14px !important; margin: 0 !important; }
  .eclipse-path-primary, .eclipse-path-toggle {
    min-height: 31px !important;
    margin-top: 5px !important;
    padding: 5px 6px !important;
    font-size: 7px !important;
    line-height: 1.2 !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
  }
  .eclipse-path-actions p { margin: 5px 0 0 !important; font-size: 8px !important; line-height: 1.35 !important; }

  .eclipse-path-footer {
    grid-area: footer !important;
    min-height: 35px !important;
    padding: 4px 7px !important;
    gap: 6px !important;
  }
  .eclipse-path-status { min-width: 0 !important; font-size: 5px !important; overflow-wrap: anywhere !important; }
  .eclipse-path-footer-actions button { min-width: 55px !important; min-height: 26px !important; font-size: 7px !important; }
}

/* Mobile landscape and touch landscape tablets.
   Map column has a 1200:560 aspect ratio; controls occupy the right column. */
@media screen and (max-width: 1100px) and (max-height: 700px) and (orientation: landscape),
       screen and (pointer: coarse) and (max-height: 820px) and (orientation: landscape) {
  .eclipse-path-overlay {
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    padding: max(4px, env(safe-area-inset-top)) 6px max(4px, env(safe-area-inset-bottom)) !important;
    overflow: hidden !important;
  }
  .eclipse-path-window {
    display: grid !important;
    grid-template-columns: minmax(0, 1.55fr) minmax(220px, 1fr) !important;
    grid-template-rows: auto minmax(0, auto) auto !important;
    grid-template-areas:
      "header header"
      "map controls"
      "footer footer" !important;
    align-items: stretch !important;
    width: 100% !important;
    height: auto !important;
    max-height: calc(100dvh - 8px - env(safe-area-inset-top) - env(safe-area-inset-bottom)) !important;
    min-height: 0 !important;
    margin: 0 !important;
    border-radius: 8px !important;
  }
  .eclipse-path-header {
    grid-area: header !important;
    min-height: 39px !important;
    padding: 4px 8px !important;
    gap: 7px !important;
  }
  .eclipse-path-kicker { display: none !important; }
  .eclipse-path-header h2 { margin: 0 !important; font-size: 10px !important; line-height: 1.15 !important; }
  .eclipse-path-close { flex: 0 0 26px !important; width: 26px !important; height: 26px !important; font-size: 18px !important; }

  .eclipse-path-map-wrap {
    grid-area: map !important;
    align-self: center !important;
    display: block !important;
    width: 100% !important;
    min-width: 0 !important;
    margin: 0 !important;
    padding: 5px !important;
    background: #080c2a !important;
  }
  .eclipse-path-world {
    display: block !important;
    width: 100% !important;
    height: auto !important;
    aspect-ratio: 1200 / 560 !important;
    min-height: 0 !important;
    max-height: none !important;
    overflow: hidden !important;
    background-size: cover !important;
    background-position: center !important;
    background-repeat: no-repeat !important;
  }
  .eclipse-path-world svg { width: 100% !important; height: 100% !important; }
  .eclipse-path-map-caption {
    padding-top: 3px !important;
    font-size: 5px !important;
    letter-spacing: .025em !important;
    line-height: 1.2 !important;
  }

  .eclipse-path-controls {
    grid-area: controls !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: center !important;
    align-items: stretch !important;
    align-self: stretch !important;
    min-width: 0 !important;
    min-height: 0 !important;
    padding: 6px !important;
    gap: 6px !important;
    overflow-x: hidden !important;
    overflow-y: auto !important;
    overscroll-behavior: contain !important;
    -webkit-overflow-scrolling: touch !important;
  }
  .eclipse-path-options, .eclipse-path-actions {
    flex: 0 0 auto !important;
    min-width: 0 !important;
    padding: 7px !important;
    border-radius: 6px !important;
  }
  .eclipse-path-controls h3 {
    margin: 0 0 5px !important;
    font-size: 6px !important;
    line-height: 1.2 !important;
    letter-spacing: .045em !important;
  }
  .eclipse-path-options label {
    display: flex !important;
    align-items: center !important;
    gap: 5px !important;
    margin: 4px 0 !important;
    font-size: 8px !important;
    line-height: 1.2 !important;
  }
  .eclipse-path-options input {
    flex: 0 0 13px !important;
    width: 13px !important;
    height: 13px !important;
    margin: 0 !important;
  }
  .eclipse-path-primary, .eclipse-path-toggle {
    min-height: 29px !important;
    margin-top: 4px !important;
    padding: 4px 5px !important;
    font-size: 6px !important;
    line-height: 1.2 !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
  }
  .eclipse-path-actions p {
    margin: 4px 0 0 !important;
    font-size: 7px !important;
    line-height: 1.3 !important;
  }

  .eclipse-path-footer {
    grid-area: footer !important;
    min-height: 34px !important;
    padding: 3px 7px !important;
    display: flex !important;
    align-items: center !important;
    justify-content: space-between !important;
    gap: 6px !important;
  }
  .eclipse-path-status {
    min-width: 0 !important;
    flex: 1 1 auto !important;
    font-size: 5px !important;
    line-height: 1.2 !important;
    overflow-wrap: anywhere !important;
  }
  .eclipse-path-footer-actions { flex: 0 0 auto !important; }
  .eclipse-path-footer-actions button {
    min-width: 52px !important;
    min-height: 25px !important;
    padding: 3px 6px !important;
    font-size: 7px !important;
  }
}

/* Very narrow landscape devices: allow the controls column to scroll instead
   of squeezing the map into a panoramic strip. */
@media screen and (max-width: 700px) and (orientation: landscape) {
  .eclipse-path-window { grid-template-columns: minmax(0, 1.25fr) minmax(185px, .9fr) !important; }
  .eclipse-path-controls { padding: 4px !important; gap: 4px !important; }
  .eclipse-path-options, .eclipse-path-actions { padding: 5px !important; }
  .eclipse-path-actions p { display: none !important; }
}
"""

path.write_text(content.rstrip() + "\n\n" + block.lstrip() + "\n", encoding="utf-8")
print("Mobile map aspect-ratio V5 added.")
PY

echo
echo "PATCH V5 APLICAT."
echo "Backup: $BACKUP_DIR"
echo "Testeaza in Chrome DevTools la 852x393 si 393x852."
echo "Nu este necesar un rebuild: Vite reincarca CSS-ul automat."
echo "Nu transfera pe cluster pana nu verifici local."
