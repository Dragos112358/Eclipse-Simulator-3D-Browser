#!/usr/bin/env bash
set -euo pipefail

FRONTEND_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_CSS="${FRONTEND_DIR}/src/style.css"
PATH_CSS="${FRONTEND_DIR}/src/eclipse-path-map.css"

for file in "$APP_CSS" "$PATH_CSS"; do
  if [[ ! -f "$file" ]]; then
    echo "EROARE: Lipseste fisierul $file" >&2
    exit 1
  fi
done

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${FRONTEND_DIR}/.mobile-touch-fix-backups/${STAMP}"
mkdir -p "$BACKUP_DIR"
cp -p "$APP_CSS" "$BACKUP_DIR/style.css"
cp -p "$PATH_CSS" "$BACKUP_DIR/eclipse-path-map.css"

python3 - "$APP_CSS" "$PATH_CSS" <<'PY'
from pathlib import Path
import sys

app_path = Path(sys.argv[1])
path_path = Path(sys.argv[2])

app_css = r"""

/* MOBILE_TOUCH_ZONE_AND_ECLIPSE_TIMELINE_V4
   Put eclipse contacts above the scene, not over the lower thumb-control area.
   Desktop timeline positioning is untouched. */
@media screen and (max-width: 900px) and (orientation: portrait) {
  .eclipse-contact-timeline {
    top: 104px !important;
    bottom: auto !important;
    left: 8px !important;
    right: 48px !important;
    width: auto !important;
    max-width: none !important;
    max-height: 66px !important;
    padding: 4px 6px !important;
    transform: none !important;
    z-index: 18 !important;
    border-radius: 7px !important;
    overflow: hidden !important;
  }
  .eclipse-contact-timeline-heading {
    min-height: 15px !important;
    gap: 5px !important;
    margin-bottom: 3px !important;
  }
  .eclipse-contact-timeline-heading > span {
    font-size: 7px !important;
    letter-spacing: .045em !important;
  }
  .eclipse-contact-timeline-heading small { display: none !important; }
  .eclipse-contact-timeline-heading > button {
    flex: 0 0 17px !important;
    width: 17px !important;
    height: 17px !important;
    font-size: 13px !important;
  }
  .eclipse-contact-timeline-track {
    gap: 4px !important;
    padding: 0 0 2px !important;
  }
  .eclipse-contact-marker {
    flex: 0 0 112px !important;
    min-width: 112px !important;
    gap: 2px !important;
    padding: 4px 5px !important;
    border-radius: 4px !important;
  }
  .eclipse-contact-marker-key { font-size: 8px !important; }
  .eclipse-contact-marker-label { font-size: 6px !important; }
  .eclipse-contact-marker strong { font-size: 7px !important; }

  /* Preserve a clear gap between the two sticks and the playback dock. */
  .virtual-stick {
    bottom: calc(86px + env(safe-area-inset-bottom)) !important;
  }
  .simulation-playback-dock {
    bottom: max(4px, env(safe-area-inset-bottom)) !important;
  }
}

@media screen and (max-width: 1100px) and (max-height: 620px) and (orientation: landscape) {
  .eclipse-contact-timeline {
    top: max(43px, calc(env(safe-area-inset-top) + 40px)) !important;
    bottom: auto !important;
    left: 61px !important;
    right: 48px !important;
    width: auto !important;
    max-width: none !important;
    max-height: 62px !important;
    padding: 3px 5px !important;
    transform: none !important;
    z-index: 18 !important;
    border-radius: 6px !important;
    overflow: hidden !important;
  }
  .eclipse-contact-timeline-heading {
    min-height: 13px !important;
    gap: 4px !important;
    margin-bottom: 2px !important;
  }
  .eclipse-contact-timeline-heading > span {
    font-size: 6px !important;
    letter-spacing: .035em !important;
  }
  .eclipse-contact-timeline-heading small { display: none !important; }
  .eclipse-contact-timeline-heading > button {
    flex: 0 0 16px !important;
    width: 16px !important;
    height: 16px !important;
    font-size: 12px !important;
  }
  .eclipse-contact-timeline-track {
    gap: 3px !important;
    padding: 0 0 1px !important;
  }
  .eclipse-contact-marker {
    flex: 0 0 104px !important;
    min-width: 104px !important;
    gap: 1px !important;
    padding: 3px 4px !important;
    border-radius: 4px !important;
  }
  .eclipse-contact-marker-key { font-size: 7px !important; }
  .eclipse-contact-marker-label { font-size: 5px !important; }
  .eclipse-contact-marker strong { font-size: 6px !important; }

  /* Keep the touch controls above the lower edge and entirely above the dock. */
  .virtual-stick {
    width: 54px !important;
    height: 54px !important;
    bottom: calc(48px + env(safe-area-inset-bottom)) !important;
  }
  .virtual-stick-left { left: 8px !important; }
  .virtual-stick-right { right: 8px !important; }
  .simulation-playback-dock {
    bottom: max(3px, env(safe-area-inset-bottom)) !important;
    min-height: 36px !important;
  }
}

/* Tablet-sized touch landscape: apply the compact touch layout even when
   the CSS viewport is wider than a typical phone. */
@media (pointer: coarse) and (orientation: landscape) {
  .eclipse-contact-timeline {
    top: max(44px, calc(env(safe-area-inset-top) + 40px)) !important;
    bottom: auto !important;
    left: 62px !important;
    right: 48px !important;
    width: auto !important;
    max-width: none !important;
    transform: none !important;
  }
}
"""

path_css = r"""

/* ECLIPSE_PATH_MAP_MOBILE_FIT_V4
   Keep the totality/annularity checkbox and globe-overlay actions inside the
   viewport on portrait and short landscape screens. */
@media screen and (max-width: 900px), screen and (max-width: 1100px) and (max-height: 620px) and (orientation: landscape) {
  .eclipse-path-overlay {
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    padding: max(6px, env(safe-area-inset-top)) 6px max(6px, env(safe-area-inset-bottom)) !important;
    overflow: hidden !important;
  }
  .eclipse-path-window {
    width: 100% !important;
    max-width: 100% !important;
    height: calc(100dvh - 12px - env(safe-area-inset-top) - env(safe-area-inset-bottom)) !important;
    max-height: calc(100dvh - 12px - env(safe-area-inset-top) - env(safe-area-inset-bottom)) !important;
    min-height: 0 !important;
    display: flex !important;
    flex-direction: column !important;
    overflow: hidden !important;
    border-radius: 8px !important;
  }
  .eclipse-path-header {
    flex: 0 0 auto !important;
    min-height: 43px !important;
    padding: 6px 9px !important;
    gap: 8px !important;
  }
  .eclipse-path-kicker {
    font-size: 6px !important;
    letter-spacing: .08em !important;
  }
  .eclipse-path-header h2 {
    margin-top: 2px !important;
    font-size: 12px !important;
    line-height: 1.15 !important;
  }
  .eclipse-path-close {
    flex: 0 0 28px !important;
    width: 28px !important;
    height: 28px !important;
    font-size: 19px !important;
  }
  .eclipse-path-map-wrap {
    flex: 0 0 auto !important;
    min-height: 0 !important;
    padding: 6px 7px 3px !important;
    background: #252536 !important;
  }
  .eclipse-path-world {
    width: 100% !important;
    height: clamp(145px, 29dvh, 280px) !important;
    min-height: 125px !important;
    max-height: 32dvh !important;
  }
  .eclipse-path-map-caption {
    padding-top: 3px !important;
    font-size: 5px !important;
    letter-spacing: .035em !important;
  }
  .eclipse-path-controls {
    flex: 1 1 auto !important;
    min-height: 0 !important;
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
    align-items: stretch !important;
    gap: 6px !important;
    padding: 6px 7px !important;
    overflow-y: auto !important;
    overscroll-behavior: contain !important;
    -webkit-overflow-scrolling: touch !important;
  }
  .eclipse-path-options,
  .eclipse-path-actions {
    min-width: 0 !important;
    padding: 7px !important;
    border-radius: 5px !important;
  }
  .eclipse-path-controls h3 {
    margin: 0 0 5px !important;
    font-size: 7px !important;
    letter-spacing: .045em !important;
  }
  .eclipse-path-options label {
    align-items: flex-start !important;
    gap: 6px !important;
    margin: 5px 0 !important;
    font-size: 9px !important;
    line-height: 1.25 !important;
  }
  .eclipse-path-options input {
    flex: 0 0 14px !important;
    width: 14px !important;
    height: 14px !important;
    margin: 0 !important;
  }
  .eclipse-path-primary,
  .eclipse-path-toggle {
    min-height: 30px !important;
    margin-top: 5px !important;
    padding: 5px 6px !important;
    border-radius: 5px !important;
    font-size: 7px !important;
    line-height: 1.2 !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
  }
  .eclipse-path-actions p {
    margin-top: 5px !important;
    font-size: 8px !important;
    line-height: 1.35 !important;
  }
  .eclipse-path-footer {
    flex: 0 0 auto !important;
    min-height: 38px !important;
    padding: 5px 8px !important;
    display: flex !important;
    flex-direction: row !important;
    align-items: center !important;
    justify-content: space-between !important;
    gap: 7px !important;
  }
  .eclipse-path-status {
    min-width: 0 !important;
    flex: 1 1 auto !important;
    font-size: 6px !important;
    line-height: 1.25 !important;
    overflow-wrap: anywhere !important;
  }
  .eclipse-path-footer-actions { flex: 0 0 auto !important; }
  .eclipse-path-footer-actions button {
    min-width: 58px !important;
    min-height: 27px !important;
    padding: 3px 7px !important;
    font-size: 7px !important;
  }
}

/* Landscape phones: deliberately short map and two compact control columns.
   The controls area scrolls internally if device/browser chrome reduces height. */
@media screen and (max-width: 1100px) and (max-height: 620px) and (orientation: landscape) {
  .eclipse-path-overlay {
    padding: max(4px, env(safe-area-inset-top)) 6px max(4px, env(safe-area-inset-bottom)) !important;
  }
  .eclipse-path-window {
    height: calc(100dvh - 8px - env(safe-area-inset-top) - env(safe-area-inset-bottom)) !important;
    max-height: calc(100dvh - 8px - env(safe-area-inset-top) - env(safe-area-inset-bottom)) !important;
  }
  .eclipse-path-header { min-height: 37px !important; padding: 4px 8px !important; }
  .eclipse-path-kicker { display: none !important; }
  .eclipse-path-header h2 { font-size: 10px !important; }
  .eclipse-path-close { width: 25px !important; height: 25px !important; flex-basis: 25px !important; }
  .eclipse-path-map-wrap { padding: 4px 6px 2px !important; }
  .eclipse-path-world {
    height: clamp(96px, 27dvh, 155px) !important;
    min-height: 96px !important;
    max-height: 155px !important;
  }
  .eclipse-path-map-caption { display: none !important; }
  .eclipse-path-controls {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) !important;
    gap: 5px !important;
    padding: 5px 6px !important;
  }
  .eclipse-path-options,
  .eclipse-path-actions { padding: 5px 6px !important; }
  .eclipse-path-controls h3 { margin-bottom: 3px !important; font-size: 6px !important; }
  .eclipse-path-options label { margin: 3px 0 !important; font-size: 8px !important; }
  .eclipse-path-primary,
  .eclipse-path-toggle { min-height: 26px !important; margin-top: 3px !important; font-size: 6px !important; }
  .eclipse-path-actions p { display: none !important; }
  .eclipse-path-footer { min-height: 33px !important; padding: 3px 6px !important; }
  .eclipse-path-footer-actions button { min-height: 24px !important; min-width: 52px !important; }
}
"""

def add_once(path: Path, marker: str, block: str) -> str:
    content = path.read_text(encoding="utf-8")
    if marker in content:
        return "ALREADY_PRESENT"
    path.write_text(content.rstrip() + "\n\n" + block.lstrip() + "\n", encoding="utf-8")
    return "ADDED"

app_result = add_once(app_path, "MOBILE_TOUCH_ZONE_AND_ECLIPSE_TIMELINE_V4", app_css)
path_result = add_once(path_path, "ECLIPSE_PATH_MAP_MOBILE_FIT_V4", path_css)

print(f"style.css: {app_result}")
print(f"eclipse-path-map.css: {path_result}")
PY

echo
echo "PATCH V4 APLICAT CU SUCCES."
echo "Backup: $BACKUP_DIR"
echo "Vite ar trebui sa reincarce automat cele doua fisiere CSS."
echo "Testeaza local; nu transfera inca pe cluster."
