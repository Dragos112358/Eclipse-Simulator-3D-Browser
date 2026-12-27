#!/usr/bin/env bash
set -euo pipefail

FRONTEND_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CATALOG_CSS="${FRONTEND_DIR}/src/components/eclipse-catalog/eclipse-catalog.css"
APP_CSS="${FRONTEND_DIR}/src/style.css"

for file in "$CATALOG_CSS" "$APP_CSS"; do
  if [[ ! -f "$file" ]]; then
    echo "EROARE: Nu gasesc fisierul: $file" >&2
    exit 1
  fi
done

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${FRONTEND_DIR}/.mobile-ui-backups/${STAMP}"
mkdir -p "$BACKUP_DIR"
cp -p "$CATALOG_CSS" "$BACKUP_DIR/eclipse-catalog.css"
cp -p "$APP_CSS" "$BACKUP_DIR/style.css"

python3 - "$CATALOG_CSS" "$APP_CSS" <<'PY'
from pathlib import Path
import sys

catalog_path = Path(sys.argv[1])
app_path = Path(sys.argv[2])

catalog_css = r"""

/* ECLIPSE_CATALOG_MOBILE_POLISH_V3
   Phone-first catalogue layout: compact filters, event cards, readable details.
   Desktop rules above this block remain unchanged. */
@media screen and (max-width: 760px), screen and (max-width: 900px) and (max-height: 560px) and (orientation: landscape) {
  .eclipse-catalog-overlay {
    display: block !important;
    padding: 0 !important;
    overflow: hidden !important;
    background: rgba(3, 7, 11, .96) !important;
    backdrop-filter: blur(8px) !important;
  }

  .eclipse-catalog-window {
    display: flex !important;
    flex-direction: column !important;
    width: 100vw !important;
    max-width: 100vw !important;
    height: 100dvh !important;
    max-height: 100dvh !important;
    min-height: 0 !important;
    margin: 0 !important;
    border: 0 !important;
    border-radius: 0 !important;
    box-shadow: none !important;
  }

  .eclipse-catalog-header {
    min-height: 54px !important;
    padding: 7px 9px !important;
    display: grid !important;
    grid-template-columns: minmax(0, 1fr) auto !important;
    align-items: center !important;
    gap: 7px !important;
  }
  .eclipse-catalog-title-wrap {
    min-width: 0 !important;
    gap: 7px !important;
  }
  .eclipse-catalog-title-block { min-width: 0 !important; }
  .eclipse-catalog-kicker {
    margin-bottom: 3px !important;
    font-size: 6px !important;
    letter-spacing: .12em !important;
    line-height: 1.15 !important;
  }
  .eclipse-catalog-title-block h2 {
    overflow: hidden !important;
    font-size: 13px !important;
    line-height: 1.1 !important;
    letter-spacing: .055em !important;
    text-overflow: ellipsis !important;
    white-space: nowrap !important;
  }
  .eclipse-catalog-header-actions {
    min-width: 0 !important;
    display: flex !important;
    align-items: center !important;
    gap: 5px !important;
  }
  .eclipse-catalog-secondary { display: none !important; }
  .eclipse-catalog-tabs {
    gap: 2px !important;
    padding: 2px !important;
    border-radius: 6px !important;
  }
  .eclipse-catalog-tabs button {
    min-height: 30px !important;
    padding: 0 8px !important;
    border-radius: 4px !important;
    font-size: 8px !important;
    letter-spacing: .025em !important;
    white-space: nowrap !important;
  }
  .eclipse-catalog-close {
    flex: 0 0 30px !important;
    width: 30px !important;
    height: 30px !important;
    border-radius: 6px !important;
    font-size: 21px !important;
  }
  .eclipse-catalog-back {
    min-height: 29px !important;
    padding: 0 7px !important;
    font-size: 8px !important;
  }

  .eclipse-catalog-filterbar {
    display: grid !important;
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
    align-items: end !important;
    gap: 7px !important;
    padding: 8px 9px !important;
  }
  .catalog-field {
    width: auto !important;
    min-width: 0 !important;
    gap: 4px !important;
    font-size: 7px !important;
    letter-spacing: .045em !important;
  }
  .catalog-field select,
  .catalog-field input,
  .catalog-filter-trigger {
    width: 100% !important;
    min-width: 0 !important;
    height: 34px !important;
    padding: 0 8px !important;
    border-radius: 5px !important;
    font-size: 11px !important;
  }
  .catalog-sort-field,
  .catalog-filter-menu-wrap,
  .catalog-location-field,
  .catalog-country-field {
    width: auto !important;
    min-width: 0 !important;
  }
  .catalog-filter-menu-wrap {
    position: relative !important;
    gap: 4px !important;
  }
  .catalog-filter-trigger {
    display: flex !important;
    align-items: center !important;
    justify-content: space-between !important;
    gap: 5px !important;
  }
  .catalog-filter-trigger span {
    min-width: 0 !important;
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    white-space: nowrap !important;
  }
  .catalog-year-fields {
    grid-column: 1 / -1 !important;
    display: grid !important;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 76px !important;
    align-items: end !important;
    gap: 6px !important;
    width: 100% !important;
  }
  .catalog-year-fields .catalog-field {
    width: auto !important;
    min-width: 0 !important;
  }
  .catalog-search-button {
    width: 100% !important;
    min-width: 0 !important;
    height: 34px !important;
    padding: 0 5px !important;
    border-radius: 5px !important;
    font-size: 8px !important;
    letter-spacing: .025em !important;
  }
  .catalog-filter-dropdown,
  .catalog-filter-dropdown.lunar {
    position: absolute !important;
    top: calc(100% + 5px) !important;
    left: 0 !important;
    right: auto !important;
    width: min(330px, calc(100vw - 20px)) !important;
    min-width: 0 !important;
    max-width: calc(100vw - 20px) !important;
    max-height: min(42dvh, 230px) !important;
    overflow-y: auto !important;
    display: grid !important;
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
    gap: 5px !important;
    padding: 7px !important;
    border-radius: 7px !important;
  }
  .catalog-type-toggle {
    min-width: 0 !important;
    min-height: 32px !important;
    justify-content: flex-start !important;
    padding: 4px 6px !important;
    gap: 5px !important;
    font-size: 8px !important;
    line-height: 1.15 !important;
    white-space: normal !important;
    text-align: left !important;
  }
  .catalog-toggle-check {
    flex: 0 0 14px !important;
    width: 14px !important;
    height: 14px !important;
  }

  .eclipse-catalog-list-head {
    min-height: 38px !important;
    padding: 6px 9px !important;
    display: flex !important;
    flex-wrap: wrap !important;
    align-items: center !important;
    justify-content: space-between !important;
    gap: 3px 8px !important;
    font-size: 7px !important;
    letter-spacing: .035em !important;
  }
  .eclipse-catalog-list-head > div {
    min-width: 0 !important;
    display: flex !important;
    flex-wrap: wrap !important;
    align-items: baseline !important;
    gap: 3px 8px !important;
  }
  .eclipse-catalog-list-head strong { font-size: 8px !important; }
  .eclipse-catalog-list-head span {
    font-size: 7px !important;
    white-space: normal !important;
  }
  .catalog-saros-banner {
    flex-wrap: wrap !important;
    gap: 5px !important;
    padding: 6px 9px !important;
    font-size: 8px !important;
  }
  .catalog-saros-banner strong { font-size: 10px !important; }

  .eclipse-catalog-list {
    min-height: 0 !important;
    overflow-x: hidden !important;
    overflow-y: auto !important;
    -webkit-overflow-scrolling: touch !important;
    overscroll-behavior: contain !important;
  }
  .solar-list-header { display: none !important; }
  .solar-eclipse-row {
    display: grid !important;
    grid-template-columns: minmax(0, 1fr) auto !important;
    grid-template-areas:
      "date badge"
      "name coverage"
      "actions actions" !important;
    align-items: center !important;
    gap: 5px 8px !important;
    min-width: 0 !important;
    min-height: 0 !important;
    margin: 6px 8px !important;
    padding: 9px !important;
    border: 1px solid #29333c !important;
    border-radius: 7px !important;
    background: linear-gradient(145deg, #171d22, #111518) !important;
  }
  .solar-eclipse-row:nth-child(odd) { background: linear-gradient(145deg, #171d22, #111518) !important; }
  .solar-date-cell { grid-area: date !important; min-width: 0 !important; }
  .solar-name-cell { grid-area: name !important; min-width: 0 !important; }
  .solar-eclipse-row > div:nth-child(3) { grid-area: badge !important; justify-self: end !important; }
  .solar-eclipse-row > div:nth-child(4) { grid-area: coverage !important; justify-self: end !important; text-align: right !important; }
  .solar-eclipse-row .catalog-row-actions { grid-area: actions !important; }
  .solar-date-cell strong,
  .solar-name-cell strong,
  .lunar-date-cell strong {
    font-size: 10px !important;
    line-height: 1.25 !important;
  }
  .solar-name-cell strong {
    display: -webkit-box !important;
    overflow: hidden !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
    -webkit-box-orient: vertical !important;
    -webkit-line-clamp: 2 !important;
  }
  .solar-date-cell small,
  .solar-name-cell small,
  .lunar-date-cell small,
  .lunar-type-cell small {
    margin-top: 2px !important;
    font-size: 7px !important;
  }
  .eclipse-type-badge {
    max-width: 100% !important;
    padding: 4px 6px !important;
    border-radius: 4px !important;
    font-size: 7px !important;
    letter-spacing: .025em !important;
    white-space: normal !important;
    text-align: center !important;
  }
  .solar-coverage-cell {
    font-size: 11px !important;
    line-height: 1.2 !important;
    white-space: nowrap !important;
  }
  .lunar-eclipse-row {
    display: grid !important;
    grid-template-columns: 4px minmax(0, 1fr) auto !important;
    grid-template-areas:
      "accent date type"
      "accent magnitude magnitude"
      "accent actions actions" !important;
    align-items: center !important;
    gap: 5px 8px !important;
    min-width: 0 !important;
    min-height: 0 !important;
    margin: 6px 8px !important;
    padding: 9px !important;
    border: 1px solid #29333c !important;
    border-radius: 7px !important;
    background: linear-gradient(145deg, #171d22, #111518) !important;
  }
  .lunar-row-accent { grid-area: accent !important; width: 3px !important; height: 100% !important; min-height: 40px !important; }
  .lunar-date-cell { grid-area: date !important; min-width: 0 !important; }
  .lunar-type-cell { grid-area: type !important; justify-self: end !important; min-width: 0 !important; }
  .lunar-magnitude-cell { grid-area: magnitude !important; min-width: 0 !important; text-align: left !important; }
  .lunar-magnitude-cell strong { font-size: 11px !important; }
  .lunar-magnitude-cell small { display: inline-block !important; margin-left: 5px !important; font-size: 7px !important; }
  .lunar-eclipse-row .catalog-row-actions { grid-area: actions !important; }
  .catalog-row-actions {
    display: grid !important;
    grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
    align-items: stretch !important;
    gap: 5px !important;
    min-width: 0 !important;
    width: 100% !important;
    margin-top: 2px !important;
  }
  .catalog-row-actions button {
    min-width: 0 !important;
    min-height: 32px !important;
    height: auto !important;
    padding: 4px 3px !important;
    border-radius: 5px !important;
    font-size: 7px !important;
    line-height: 1.15 !important;
    letter-spacing: 0 !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
    text-align: center !important;
  }

  .catalog-state { min-height: 120px !important; padding: 18px 12px !important; font-size: 8px !important; }
  .catalog-state strong { font-size: 10px !important; }
  .catalog-state p { font-size: 10px !important; line-height: 1.45 !important; }
  .catalog-error { padding: 7px 9px !important; font-size: 9px !important; }
  .eclipse-catalog-footer {
    min-height: 43px !important;
    padding: 6px 9px !important;
    display: flex !important;
    align-items: center !important;
    gap: 7px !important;
  }
  .eclipse-catalog-footer > div { display: none !important; }
  .catalog-load-more {
    min-width: 0 !important;
    width: 100% !important;
    min-height: 32px !important;
    padding: 0 10px !important;
    border-radius: 5px !important;
    font-size: 8px !important;
  }

  /* Details view: every statistic and city record is readable without a
     900px-wide table. City rows become two-column cards with field labels. */
  .eclipse-catalog-details-page {
    min-height: 0 !important;
    padding: 10px !important;
    overflow-x: hidden !important;
    overflow-y: auto !important;
    -webkit-overflow-scrolling: touch !important;
  }
  .catalog-details-heading {
    align-items: flex-start !important;
    gap: 8px !important;
    padding-bottom: 10px !important;
  }
  .catalog-details-heading h3 {
    font-size: 15px !important;
    line-height: 1.2 !important;
    overflow-wrap: anywhere !important;
  }
  .catalog-stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
    gap: 6px !important;
    margin: 10px 0 12px !important;
  }
  .catalog-stat-card {
    min-width: 0 !important;
    min-height: 62px !important;
    gap: 5px !important;
    padding: 8px !important;
    border-radius: 6px !important;
  }
  .catalog-stat-card i { width: 22px !important; height: 2px !important; }
  .catalog-stat-card span { font-size: 7px !important; }
  .catalog-stat-card strong { font-size: 12px !important; overflow-wrap: anywhere !important; }
  .catalog-visibility-note { padding: 8px 9px !important; font-size: 10px !important; line-height: 1.4 !important; }
  .catalog-cities-header {
    align-items: flex-start !important;
    flex-direction: column !important;
    gap: 8px !important;
    margin-top: 13px !important;
  }
  .catalog-cities-header h4 { font-size: 10px !important; line-height: 1.3 !important; }
  .catalog-cities-header span { font-size: 7px !important; line-height: 1.35 !important; }
  .catalog-export-actions { display: grid !important; grid-template-columns: repeat(2, minmax(0, 1fr)) !important; width: 100% !important; gap: 6px !important; }
  .catalog-export-actions button { min-height: 34px !important; padding: 4px 6px !important; font-size: 8px !important; }
  .catalog-cities-search { height: 36px !important; margin-top: 8px !important; }
  .catalog-cities-search input { min-width: 0 !important; font-size: 12px !important; }
  .catalog-cities-empty { min-height: 90px !important; padding: 12px !important; }
  .catalog-cities-empty strong { font-size: 8px !important; }
  .catalog-cities-empty p { font-size: 10px !important; overflow-wrap: anywhere !important; }

  .catalog-city-table-wrap {
    max-height: none !important;
    overflow: visible !important;
    margin-top: 8px !important;
    border: 0 !important;
    background: transparent !important;
  }
  .catalog-city-table,
  .catalog-city-table.lunar {
    display: block !important;
    width: 100% !important;
    min-width: 0 !important;
    border: 0 !important;
    font-size: 9px !important;
  }
  .catalog-city-table thead { display: none !important; }
  .catalog-city-table tbody { display: grid !important; gap: 7px !important; }
  .catalog-city-table tr {
    display: grid !important;
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
    gap: 1px 6px !important;
    min-width: 0 !important;
    padding: 7px !important;
    border: 1px solid #2c3944 !important;
    border-radius: 6px !important;
    background: #141a1f !important;
  }
  .catalog-city-table td {
    min-width: 0 !important;
    display: flex !important;
    flex-direction: column !important;
    gap: 2px !important;
    padding: 5px 4px !important;
    border: 0 !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
    font-size: 9px !important;
    line-height: 1.25 !important;
  }
  .catalog-city-table td::before {
    color: #788b9a !important;
    font: 700 6px/1.2 ui-monospace, monospace !important;
    letter-spacing: .06em !important;
    text-transform: uppercase !important;
  }
  .catalog-city-table td:nth-child(1)::before { content: "RANK"; }
  .catalog-city-table td:nth-child(2)::before { content: "CITY"; }
  .catalog-city-table td:nth-child(3)::before { content: "COUNTRY"; }
  .catalog-city-table td:nth-child(4)::before { content: "LATITUDE"; }
  .catalog-city-table td:nth-child(5)::before { content: "LONGITUDE"; }
  .catalog-city-table td:nth-child(6)::before { content: "ALTITUDE"; }
  .catalog-city-table.solar td:nth-child(7)::before { content: "LOCAL MAGNITUDE"; }
  .catalog-city-table.solar td:nth-child(8)::before { content: "OFFSET · MIN"; }
  .catalog-city-table.solar td:nth-child(9)::before { content: "MAX UTC"; }
  .catalog-city-table.solar td:nth-child(10)::before { content: "VISIBILITY"; }
  .catalog-city-table.solar td:nth-child(11)::before { content: "ACTION"; }
  .catalog-city-table.lunar td:nth-child(7)::before { content: "MAX UTC"; }
  .catalog-city-table.lunar td:nth-child(8)::before { content: "VISIBILITY"; }
  .catalog-city-table.lunar td:nth-child(9)::before { content: "ACTION"; }
  .catalog-city-table td:nth-child(2) { grid-column: 1 / -1 !important; }
  .catalog-city-table .city-action-cell {
    grid-column: 1 / -1 !important;
    align-items: stretch !important;
    text-align: left !important;
  }
  .catalog-city-table .city-name { font-size: 11px !important; }
  .city-visibility-badge { width: fit-content !important; min-width: 0 !important; }
  .city-teleport-button { min-height: 32px !important; width: 100% !important; font-size: 8px !important; }
  .catalog-city-pagination {
    align-items: stretch !important;
    flex-direction: column !important;
    gap: 7px !important;
    padding: 8px !important;
  }
  .catalog-city-pagination span { font-size: 7px !important; line-height: 1.35 !important; }
  .catalog-city-pagination button { width: 100% !important; min-height: 33px !important; font-size: 8px !important; }
}

/* Real phone landscape is often 800–950 CSS pixels wide, so max-width-only
   breakpoints miss it. Use short viewport height as the second signal. */
@media screen and (max-width: 1100px) and (max-height: 560px) and (orientation: landscape) {
  .eclipse-catalog-header { min-height: 43px !important; padding: 4px 8px !important; }
  .eclipse-catalog-kicker { display: none !important; }
  .eclipse-catalog-title-block h2 { font-size: 11px !important; }
  .eclipse-catalog-tabs button { min-height: 27px !important; padding: 0 7px !important; font-size: 7px !important; }
  .eclipse-catalog-close { flex-basis: 27px !important; width: 27px !important; height: 27px !important; }
  .eclipse-catalog-filterbar {
    grid-template-columns: repeat(4, minmax(0, 1fr)) !important;
    gap: 5px !important;
    padding: 5px 8px !important;
  }
  .catalog-field { gap: 2px !important; font-size: 6px !important; }
  .catalog-field select, .catalog-field input, .catalog-filter-trigger { height: 29px !important; font-size: 9px !important; }
  .catalog-year-fields { grid-column: span 2 !important; grid-template-columns: minmax(0,1fr) minmax(0,1fr) 65px !important; gap: 4px !important; }
  .catalog-search-button { height: 29px !important; font-size: 7px !important; }
  .catalog-location-field, .catalog-country-field { grid-column: span 1 !important; }
  .eclipse-catalog-list-head { min-height: 29px !important; padding: 4px 8px !important; font-size: 6px !important; }
  .eclipse-catalog-list-head strong { font-size: 7px !important; }
  .solar-eclipse-row, .lunar-eclipse-row { margin: 4px 7px !important; padding: 6px 8px !important; gap: 4px 7px !important; }
  .solar-date-cell strong, .solar-name-cell strong, .lunar-date-cell strong { font-size: 9px !important; }
  .eclipse-catalog-footer { min-height: 36px !important; padding: 4px 8px !important; }
  .catalog-load-more { min-height: 28px !important; }
  .eclipse-catalog-details-page { padding: 8px !important; }
  .catalog-stat-card { min-height: 52px !important; padding: 6px !important; }
  .catalog-cities-header { margin-top: 9px !important; }
}

/* Tiny screens: keep the filters in a compact two-column form. */
@media screen and (max-width: 380px) and (orientation: portrait) {
  .eclipse-catalog-header { grid-template-columns: minmax(0,1fr) auto !important; }
  .eclipse-catalog-title-block h2 { font-size: 11px !important; }
  .eclipse-catalog-tabs button { padding: 0 5px !important; font-size: 7px !important; }
  .catalog-year-fields { grid-template-columns: minmax(0,1fr) minmax(0,1fr) 66px !important; }
  .catalog-row-actions button { font-size: 6px !important; }
}
"""

app_css = r"""

/* ECLIPSE_TELEMETRY_TOUCH_SAFE_V3
   Telemetry becomes a small scrollable side panel on phones and never sits
   in the lower thumb-control zone. Landscape uses short height, not width. */
@media screen and (max-width: 900px) and (orientation: portrait) {
  .astronomical-telemetry-panel {
    top: 104px !important;
    right: 8px !important;
    left: auto !important;
    bottom: auto !important;
    width: min(292px, calc(100vw - 24px)) !important;
    max-width: calc(100vw - 16px) !important;
    max-height: min(36dvh, 300px) !important;
    transform: none !important;
    padding: 9px 10px !important;
    overflow-x: hidden !important;
    overflow-y: auto !important;
    border-radius: 9px !important;
    z-index: 24 !important;
    overscroll-behavior: contain !important;
    -webkit-overflow-scrolling: touch !important;
  }
  .astronomical-telemetry-header { min-height: 28px !important; gap: 7px !important; }
  .astronomical-telemetry-header h2 { font-size: 10px !important; }
  .astronomical-telemetry-kicker { font-size: 6px !important; }
  .astronomical-telemetry-close { width: 30px !important; min-width: 30px !important; height: 28px !important; font-size: 19px !important; }
  .astronomical-telemetry-rule { height: 2px !important; margin: 7px 0 !important; }
  .astronomical-telemetry-target { padding: 2px 3px 7px !important; }
  .astronomical-telemetry-target span { font-size: 6px !important; }
  .astronomical-telemetry-target strong { font-size: 15px !important; }
  .astronomical-telemetry-target small { font-size: 6px !important; }
  .astronomical-telemetry-grid { padding: 4px 1px !important; }
  .astronomical-telemetry-grid > div { min-height: 24px !important; gap: 7px !important; padding: 4px 2px !important; }
  .astronomical-telemetry-grid > div span,
  .astronomical-telemetry-grid > div strong { font-size: 8px !important; }
  .astronomical-telemetry-footnote { padding: 6px 2px 1px !important; font-size: 5px !important; }
}

@media screen and (max-width: 1100px) and (max-height: 560px) and (orientation: landscape) {
  .astronomical-telemetry-panel {
    top: 46px !important;
    right: 48px !important;
    left: auto !important;
    bottom: auto !important;
    width: min(310px, 39vw) !important;
    max-width: calc(100vw - 64px) !important;
    max-height: min(46dvh, 190px) !important;
    transform: none !important;
    padding: 7px 8px !important;
    overflow-x: hidden !important;
    overflow-y: auto !important;
    border-radius: 8px !important;
    z-index: 24 !important;
    overscroll-behavior: contain !important;
    -webkit-overflow-scrolling: touch !important;
  }
  .astronomical-telemetry-header { min-height: 25px !important; gap: 6px !important; }
  .astronomical-telemetry-header h2 { font-size: 9px !important; }
  .astronomical-telemetry-kicker { font-size: 5px !important; }
  .astronomical-telemetry-close { width: 25px !important; min-width: 25px !important; height: 24px !important; font-size: 17px !important; }
  .astronomical-telemetry-rule { height: 2px !important; margin: 5px 0 !important; }
  .astronomical-telemetry-target { padding: 1px 2px 5px !important; }
  .astronomical-telemetry-target span { font-size: 5px !important; }
  .astronomical-telemetry-target strong { font-size: 12px !important; }
  .astronomical-telemetry-target small { font-size: 5px !important; }
  .astronomical-telemetry-grid { padding: 2px 0 !important; }
  .astronomical-telemetry-grid > div { min-height: 20px !important; gap: 5px !important; padding: 3px 1px !important; }
  .astronomical-telemetry-grid > div span,
  .astronomical-telemetry-grid > div strong { font-size: 7px !important; }
  .astronomical-telemetry-footnote { display: none !important; }
}
"""

def append_once(path: Path, marker: str, css: str) -> str:
    current = path.read_text(encoding="utf-8")
    if marker in current:
        return "ALREADY_PRESENT"
    if not current.endswith("\n"):
        current += "\n"
    path.write_text(current + css, encoding="utf-8")
    return "ADDED"

catalog_result = append_once(catalog_path, "ECLIPSE_CATALOG_MOBILE_POLISH_V3", catalog_css)
app_result = append_once(app_path, "ECLIPSE_TELEMETRY_TOUCH_SAFE_V3", app_css)

print(f"Catalog CSS: {catalog_result}")
print(f"Telemetry CSS: {app_result}")
PY

echo
echo "PATCH MOBIL CATALOG + TELEMETRIE APLICAT."
echo "Backup: $BACKUP_DIR"
echo "Urmatorul pas: lasa Vite sa reincarce CSS-ul sau reporneste npm run dev."
echo "Nu modifica desktop-ul si nu transfera patch-ul pe cluster pana nu verifici local."
