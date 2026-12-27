#!/usr/bin/env bash
set -euo pipefail

FRONTEND_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_TSX="${FRONTEND_DIR}/src/App.tsx"

if [[ ! -f "$APP_TSX" ]]; then
  echo "EROARE: Nu gasesc $APP_TSX" >&2
  exit 1
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${FRONTEND_DIR}/.eclipse-band-timejump-backups/${STAMP}"
mkdir -p "$BACKUP_DIR"
cp -p "$APP_TSX" "$BACKUP_DIR/App.tsx"

python3 - "$APP_TSX" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
content = path.read_text(encoding="utf-8")
marker = "ECLIPSE_PATH_CAMERA_VISIBILITY_MODES_V1"

if marker in content:
    print("INFO: Patch-ul exista deja; nu dublez modificarile.")
    raise SystemExit(0)

replacements = [
    (
'''      if (viewer.isDestroyed()) return;
      await viewer.dataSources.add(source);
      eclipsePathDataSourceRef.current = source;
      setShowEclipsePathOnGlobe(true);
''',
'''      if (viewer.isDestroyed()) return;
      // Show the 3D corridor only from map/orbital camera modes.
      source.show = ['overhead', 'leo', 'geo'].includes(cameraModeRef.current);
      await viewer.dataSources.add(source);
      eclipsePathDataSourceRef.current = source;
      setShowEclipsePathOnGlobe(true);
'''
    ),
    (
'''  }, [eclipsePathData, showEclipseBand, showEclipseAxis]);

  // BOOKMARK_MANAGER_WEB_V1: capture and restore a complete astronomical observation frame.
''',
'''  }, [eclipsePathData, showEclipseBand, showEclipseAxis]);

  // ECLIPSE_PATH_CAMERA_VISIBILITY_MODES_V1
  // The surface corridor is visible only in TOP VIEW / SATELLITE, LEO and GEO.
  // Ground, FPV and cinematic Orbit hide it so the clamped polygon cannot tint
  // the entire near-field terrain view. The 2D path map is unaffected.
  useEffect(() => {
    const source = eclipsePathDataSourceRef.current;
    const viewer = viewerRef.current;
    if (!source || !viewer || viewer.isDestroyed()) return;

    const allowed = cameraMode === 'overhead' || cameraMode === 'leo' || cameraMode === 'geo';
    source.show = allowed;
    viewer.scene.requestRender();
  }, [cameraMode, showEclipsePathOnGlobe]);

  // BOOKMARK_MANAGER_WEB_V1: capture and restore a complete astronomical observation frame.
'''
    ),
    (
'''            if (requestId === requestIdRef.current && !viewer.isDestroyed()) { await viewer.dataSources.add(source); eclipsePathDataSourceRef.current = source; }
''',
'''            if (requestId === requestIdRef.current && !viewer.isDestroyed()) {
              // Automatically generated local eclipse path follows the same camera rule.
              source.show = ['overhead', 'leo', 'geo'].includes(cameraModeRef.current);
              await viewer.dataSources.add(source);
              eclipsePathDataSourceRef.current = source;
            }
'''
    ),
    (
'''            {eclipseTimeline.markers.map((marker, index) => (
              <button type="button" className={`eclipse-contact-marker${marker.key === 'MAX' ? ' is-maximum' : ''}`} key={`${marker.key}-${marker.julianDayUt}`} onClick={() => {
''',
'''            {eclipseTimeline.markers.map((marker) => (
              <button
                type="button"
                className={`eclipse-contact-marker${marker.key === 'MAX' ? ' is-maximum' : ''}`}
                key={`${marker.key}-${marker.julianDayUt}`}
                aria-label={`Jump simulation to ${marker.key}, ${marker.label}, at ${marker.utcLabel} UTC`}
                onClick={() => {
'''
    ),
]

for old, new in replacements:
    count = content.count(old)
    if count != 1:
        raise SystemExit(
            "EROARE: Sectiune asteptata gasita de "
            f"{count} ori (asteptam exact o aparitie). Fisierul nu a fost modificat."
        )
    content = content.replace(old, new, 1)

# Explicitly verify that the existing exact-UTC contact timeline remains intact.
required = [
    "addLocalMarker('C1'",
    "addLocalMarker('C2'",
    "addLocalMarker('MAX'",
    "addLocalMarker('C3'",
    "addLocalMarker('C4'",
    "viewer.clock.currentTime = cesiumJulianDateFromUt(marker.julianDayUt);",
]
missing = [item for item in required if item not in content]
if missing:
    raise SystemExit(
        "EROARE: Nu am gasit mecanismul existent de contacte UTC: " + ", ".join(missing)
    )

path.write_text(content, encoding="utf-8")
print("OK: banda 3D limitata la TOP VIEW / LEO / GEO.")
print("OK: banda ascunsa automat in GROUND / FPV / ORBIT.")
print("OK: butoanele C1/C2/MAX/C3/C4 pastreaza saltul la UTC exact.")
print("OK: butoanele au acum etichete accesibile pentru actiunea de salt in timp.")
PY

echo
echo "PATCH APLICAT."
echo "Backup: $BACKUP_DIR"
echo "Urmatorul pas: npm run build (sau npm run dev pentru test local)."
echo "Nu transfera pe cluster pana nu verifici toate modurile de camera."
