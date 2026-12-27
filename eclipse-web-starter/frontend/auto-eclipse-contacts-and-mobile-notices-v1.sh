#!/usr/bin/env bash
set -euo pipefail

FRONTEND_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_TSX="${FRONTEND_DIR}/src/App.tsx"
APP_CSS="${FRONTEND_DIR}/src/style.css"

for file in "$APP_TSX" "$APP_CSS"; do
  if [[ ! -f "$file" ]]; then
    echo "EROARE: Lipseste fisierul $file" >&2
    exit 1
  fi
done

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${FRONTEND_DIR}/.auto-eclipse-contacts-backups/${STAMP}"
mkdir -p "$BACKUP_DIR"
cp -p "$APP_TSX" "$BACKUP_DIR/App.tsx"
cp -p "$APP_CSS" "$BACKUP_DIR/style.css"

python3 - "$APP_TSX" "$APP_CSS" <<'PY'
from pathlib import Path
import sys

tsx_path = Path(sys.argv[1])
css_path = Path(sys.argv[2])

tsx = tsx_path.read_text(encoding="utf-8")
css = css_path.read_text(encoding="utf-8")

marker = "AUTO_LOCAL_ECLIPSE_CONTACTS_ON_SPAWN_AND_MOVE_V1"
if marker in tsx:
    tsx_result = "ALREADY_PRESENT"
else:
    ref_anchor = "  const cityTeleportRequestIdRef = useRef(0);\n"
    if tsx.count(ref_anchor) != 1:
        raise SystemExit("EROARE: Nu am gasit ancora unica pentru ref-ul de teleport. App.tsx nu a fost modificat.")

    ref_block = """  const cityTeleportRequestIdRef = useRef(0);
  // AUTO_LOCAL_ECLIPSE_CONTACTS_ON_SPAWN_AND_MOVE_V1
  // Debounced observer-local eclipse scan. Position updates arrive several
  // times per second, so only meaningful moves or a changed simulation day
  // trigger a Skyfield request.
  const autoLocalEclipseRef = useRef<{
    timer: number | null;
    requestId: number;
    pending: boolean;
    lastRequestedAt: number;
    lastLatitude: number;
    lastLongitude: number;
    lastDate: string;
    latest: { latitude: number; longitude: number; date: string; elevationM: number };
  }>({
    timer: null,
    requestId: 0,
    pending: false,
    lastRequestedAt: 0,
    lastLatitude: Number.NaN,
    lastLongitude: Number.NaN,
    lastDate: '',
    latest: { latitude: Number.NaN, longitude: Number.NaN, date: '', elevationM: 0 },
  });
"""
    tsx = tsx.replace(ref_anchor, ref_block, 1)

    effect_anchor = "  const [terrainStatus, setTerrainStatus] = useState('LOADING TERRAIN');\n"
    if tsx.count(effect_anchor) != 1:
        raise SystemExit("EROARE: Nu am gasit ancora unica dupa starea terrainStatus. App.tsx nu a fost modificat.")

    effect_block = r"""  const [terrainStatus, setTerrainStatus] = useState('LOADING TERRAIN');

  // AUTO_LOCAL_ECLIPSE_CONTACTS_ON_SPAWN_AND_MOVE_V1
  // Calculate the local solar contacts automatically at startup, after a
  // meaningful observer move/teleport, or when the simulation crosses to a
  // different day. The backend scans +/-12 hours around UTC noon, covering
  // the selected UTC calendar day without requiring the user to open the
  // eclipse calculator.
  useEffect(() => {
    if (!globeReady) return;

    const tracker = autoLocalEclipseRef.current;
    const currentLatitude = droneTelemetry.latitude;
    const currentLongitude = droneTelemetry.longitude;
    const currentDate = (simulationTime.split(/\s+/)[0] ?? '').trim();
    const dateMatch = /^([+-]?\d{1,6})-(\d{2})-(\d{2})$/.exec(currentDate);

    tracker.latest = {
      latitude: currentLatitude,
      longitude: currentLongitude,
      date: currentDate,
      elevationM: Number.isFinite(droneTelemetry.absoluteAltitude) ? droneTelemetry.absoluteAltitude : 0,
    };

    if (
      !Number.isFinite(currentLatitude) || currentLatitude < -90 || currentLatitude > 90 ||
      !Number.isFinite(currentLongitude) || currentLongitude < -180 || currentLongitude > 180 ||
      !dateMatch
    ) return;

    const year = Number(dateMatch[1]);
    const month = Number(dateMatch[2]);
    const day = Number(dateMatch[3]);
    if (!Number.isInteger(year) || month < 1 || month > 12 || day < 1 || day > 31) return;

    const distanceMeters = (lat1: number, lon1: number, lat2: number, lon2: number) => {
      const radians = Math.PI / 180;
      const phi1 = lat1 * radians;
      const phi2 = lat2 * radians;
      const deltaPhi = (lat2 - lat1) * radians;
      const deltaLambda = (lon2 - lon1) * radians;
      const a = Math.sin(deltaPhi / 2) ** 2 +
        Math.cos(phi1) * Math.cos(phi2) * Math.sin(deltaLambda / 2) ** 2;
      return 6_371_008.8 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
    };

    const dateChanged = tracker.lastDate !== currentDate;
    const movedMeters = Number.isFinite(tracker.lastLatitude) && Number.isFinite(tracker.lastLongitude)
      ? distanceMeters(tracker.lastLatitude, tracker.lastLongitude, currentLatitude, currentLongitude)
      : Number.POSITIVE_INFINITY;

    // Ignore normal telemetry refreshes. A 2.5 km move is enough to refresh
    // local contacts; a 12-second cooldown prevents repeated calls while flying.
    if (!dateChanged && movedMeters < 2_500) return;
    if (tracker.pending || tracker.timer !== null) return;

    const observerTeleported = movedMeters > 10_000;
    const cooldownMs = tracker.lastRequestedAt > 0
      ? Math.max(0, 12_000 - (Date.now() - tracker.lastRequestedAt))
      : 0;
    // Large location jumps (city search / observer placement) recalculate
    // promptly; continuous joystick flight remains rate-limited.
    const delayMs = dateChanged || tracker.lastRequestedAt === 0 || observerTeleported
      ? 700
      : Math.max(700, cooldownMs);

    tracker.timer = window.setTimeout(() => {
      tracker.timer = null;
      if (tracker.pending) return;

      const request = { ...tracker.latest };
      const requestMatch = /^([+-]?\d{1,6})-(\d{2})-(\d{2})$/.exec(request.date);
      if (!requestMatch) return;

      tracker.pending = true;
      const requestId = ++tracker.requestId;
      tracker.lastRequestedAt = Date.now();
      tracker.lastLatitude = request.latitude;
      tracker.lastLongitude = request.longitude;
      tracker.lastDate = request.date;

      void calculateLocal({
        date: request.date,
        latitude: request.latitude,
        longitude: request.longitude,
        elevation_m: request.elevationM,
        hour: 12,
        minute: 0,
        second: 0,
        language: 'English',
      }).then((localResult) => {
        if (tracker.requestId !== requestId) return;

        // Discard a result if the drone moved to another area while the
        // request was in flight. The next telemetry update will schedule
        // a fresh calculation for the new observer position.
        const movedDuringRequest = distanceMeters(
          request.latitude,
          request.longitude,
          tracker.latest.latitude,
          tracker.latest.longitude,
        );
        if (tracker.latest.date !== request.date || movedDuringRequest > 2_500) return;

        if (!localResult.eclipse_visible) {
          // Do not erase a catalogue-selected lunar contact timeline.
          setEclipseTimeline((current) => current?.kind === 'lunar' ? current : null);
          return;
        }

        const markers: Array<{ key: string; label: string; utcLabel: string; julianDayUt: number }> = [];
        const addMarker = (key: string, label: string, instant: string | null | undefined) => {
          const julianDayUt = eclipseIsoUtcToJulianDay(instant);
          if (julianDayUt === null || !Number.isFinite(julianDayUt)) return;
          markers.push({
            key,
            label,
            utcLabel: formatEclipseTimelineUtc(julianDayUt),
            julianDayUt,
          });
        };

        addMarker('C1', 'Partial phase begins', localResult.contacts_utc?.C1);
        addMarker('C2', 'Central phase begins', localResult.contacts_utc?.C2);
        addMarker('MAX', 'Greatest eclipse', localResult.maximum_utc);
        addMarker('C3', 'Central phase ends', localResult.contacts_utc?.C3);
        addMarker('C4', 'Partial phase ends', localResult.contacts_utc?.C4);
        markers.sort((a, b) => a.julianDayUt - b.julianDayUt);

        setEclipseTimeline(markers.length > 1
          ? { title: 'LOCAL SOLAR ECLIPSE CONTACTS', kind: 'solar', markers }
          : null);
      }).catch((calculationError: unknown) => {
        console.warn('[Auto eclipse contacts] Local calculation failed:', calculationError);
      }).finally(() => {
        if (tracker.requestId === requestId) tracker.pending = false;
      });
    }, delayMs);
  }, [
    globeReady,
    droneTelemetry.latitude,
    droneTelemetry.longitude,
    droneTelemetry.absoluteAltitude,
    simulationTime,
  ]);

  useEffect(() => () => {
    const tracker = autoLocalEclipseRef.current;
    if (tracker.timer !== null) window.clearTimeout(tracker.timer);
    tracker.requestId += 1;
    tracker.pending = false;
  }, []);
"""
    tsx = tsx.replace(effect_anchor, effect_block, 1)
    tsx_result = "ADDED"

mobile_css_marker = "HIDE_TRANSIENT_ORANGE_SCENE_NOTICES_ON_PHONES_V1"
if mobile_css_marker in css:
    css_result = "ALREADY_PRESENT"
else:
    css_block = r"""

/* HIDE_TRANSIENT_ORANGE_SCENE_NOTICES_ON_PHONES_V1
   The transient amber scene notices are redundant on small touch screens.
   Keep the same notices on desktop and tablets with roomy viewports. */
@media screen and (max-width: 760px),
       screen and (max-width: 1100px) and (max-height: 620px) and (orientation: landscape) {
  .scene-notice {
    display: none !important;
  }
}
"""
    css = css.rstrip() + "\n\n" + css_block.lstrip() + "\n"
    css_result = "ADDED"

tsx_path.write_text(tsx, encoding="utf-8")
css_path.write_text(css, encoding="utf-8")

print(f"App.tsx: {tsx_result}")
print(f"style.css: {css_result}")
print("Auto contacts: initial spawn + changed simulation day + observer moves >= 2.5 km.")
print("Rate limit: at most one automatic calculation every 12 seconds while moving.")
print("Orange scene notices: hidden only on phone-sized viewports.")
PY

echo
echo "PATCH APLICAT."
echo "Backup: $BACKUP_DIR"
echo "Vite va reincarca automat modificarile."
echo "Testeaza local inainte de build/deploy."
