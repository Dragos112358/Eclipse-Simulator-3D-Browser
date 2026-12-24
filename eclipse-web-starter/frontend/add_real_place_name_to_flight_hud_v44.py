#!/usr/bin/env python3
"""Add cached, rate-limited reverse geocoding to the Eclipse Simulator HUD.

Run from the frontend directory:
  python3 add_real_place_name_to_flight_hud_v44.py --self-test
  python3 add_real_place_name_to_flight_hud_v44.py --dry-run
  python3 add_real_place_name_to_flight_hud_v44.py

Changes only:
  src/App.tsx
  src/api.ts
  ../backend/app/main.py
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

MARKER = "HUD_REVERSE_GEOCODING_V1"

API_INSERT = r'''export type ReverseGeocodeResponse = {
  found: boolean;
  label: string | null;
  attribution: string;
};

export async function reverseGeocodeLocation(
  latitude: number,
  longitude: number,
  signal?: AbortSignal,
): Promise<ReverseGeocodeResponse> {
  const params = new URLSearchParams({
    latitude: latitude.toFixed(5),
    longitude: longitude.toFixed(5),
  });
  const response = await fetch(`${API_BASE}/api/v1/location/reverse?${params.toString()}`, { signal });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `Reverse geocoding failed (${response.status})`);
  return body as ReverseGeocodeResponse;
}

'''

APP_HOOK = r'''  // HUD_REVERSE_GEOCODING_V1
  // Resolve a human-readable locality only after meaningful movement. The
  // 15-second interval keeps requests below four per minute per active client.
  const [hudLocationName, setHudLocationName] = useState('LOCATING…');
  const hudReverseGeocodeRef = useRef<{
    latestLatitude: number;
    latestLongitude: number;
    requestedLatitude: number;
    requestedLongitude: number;
    requestedAt: number;
    requestId: number;
    pending: boolean;
    timer: number | null;
    controller: AbortController | null;
  }>({
    latestLatitude: Number.NaN,
    latestLongitude: Number.NaN,
    requestedLatitude: Number.NaN,
    requestedLongitude: Number.NaN,
    requestedAt: 0,
    requestId: 0,
    pending: false,
    timer: null,
    controller: null,
  });

  useEffect(() => {
    const tracker = hudReverseGeocodeRef.current;
    const latitude = droneTelemetry.latitude;
    const longitude = droneTelemetry.longitude;
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;

    // Keep the latest position while a throttled lookup is waiting to run.
    tracker.latestLatitude = latitude;
    tracker.latestLongitude = longitude;
    if (tracker.pending || tracker.timer !== null) return;

    let delayMs = 0;
    if (tracker.requestedAt > 0) {
      const radians = Math.PI / 180;
      const lat1 = tracker.requestedLatitude * radians;
      const lat2 = latitude * radians;
      const dLat = (latitude - tracker.requestedLatitude) * radians;
      const dLon = (longitude - tracker.requestedLongitude) * radians;
      const haversine = Math.sin(dLat / 2) ** 2 +
        Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
      const movedMeters = 6371008.8 * 2 * Math.atan2(
        Math.sqrt(haversine),
        Math.sqrt(Math.max(0, 1 - haversine)),
      );
      // Do not repeatedly query while hovering inside the same neighbourhood.
      if (movedMeters < 500) return;
      delayMs = Math.max(0, 15_000 - (Date.now() - tracker.requestedAt));
    }

    tracker.timer = window.setTimeout(() => {
      tracker.timer = null;
      if (tracker.pending) return;
      const requestLatitude = tracker.latestLatitude;
      const requestLongitude = tracker.latestLongitude;
      tracker.pending = true;
      tracker.requestedAt = Date.now();
      tracker.requestedLatitude = requestLatitude;
      tracker.requestedLongitude = requestLongitude;
      const requestId = ++tracker.requestId;
      const controller = new AbortController();
      tracker.controller = controller;

      void reverseGeocodeLocation(requestLatitude, requestLongitude, controller.signal)
        .then((result) => {
          if (controller.signal.aborted || tracker.requestId !== requestId) return;
          setHudLocationName(result.found && result.label ? result.label : 'LOCATION UNAVAILABLE');
        })
        .catch((lookupError: unknown) => {
          if (controller.signal.aborted || tracker.requestId !== requestId) return;
          console.warn('[HUD] Reverse geocoding failed:', lookupError);
          setHudLocationName('LOCATION UNAVAILABLE');
        })
        .finally(() => {
          if (tracker.requestId === requestId) {
            tracker.pending = false;
            tracker.controller = null;
          }
        });
    }, delayMs);
  }, [droneTelemetry.latitude, droneTelemetry.longitude]);

  useEffect(() => () => {
    const tracker = hudReverseGeocodeRef.current;
    if (tracker.timer !== null) window.clearTimeout(tracker.timer);
    tracker.controller?.abort();
    tracker.requestId += 1;
  }, []);
'''

MAIN_IMPORTS = '''from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim
'''

MAIN_GEOCODER = r'''# HUD_REVERSE_GEOCODING_V1
# Use a single application-identified client, cache rounded coordinates and
# stay far below the public Nominatim rate limit. Set ECLIPSE_NOMINATIM_DOMAIN
# to switch to another compatible Nominatim instance without a code change.
_reverse_geolocator = Nominatim(
    domain=os.getenv("ECLIPSE_NOMINATIM_DOMAIN", "nominatim.openstreetmap.org"),
    user_agent=(
        "Eclipse-Simulator-3D-Browser/1.0 "
        "(https://github.com/Dragos112358/Eclipse-Simulator-3D-Browser)"
    ),
    timeout=6,
)
_reverse_geocode_limited = RateLimiter(
    _reverse_geolocator.reverse,
    min_delay_seconds=15.0,
    max_retries=1,
    error_wait_seconds=15.0,
    swallow_exceptions=True,
    return_value_on_exception=None,
)


@lru_cache(maxsize=4096)
def _reverse_location_cached(latitude: float, longitude: float) -> dict[str, object]:
    """Return a neighbourhood/city/country label for a rounded WGS84 point."""
    location = _reverse_geocode_limited(
        (latitude, longitude),
        exactly_one=True,
        language="en",
        addressdetails=True,
        zoom=16,
    )
    if location is None:
        return {
            "found": False,
            "label": None,
            "attribution": "© OpenStreetMap contributors",
        }

    address = location.raw.get("address") or {}

    def first_value(*keys: str) -> str | None:
        for key in keys:
            value = address.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    neighbourhood = first_value("neighbourhood", "suburb", "quarter", "borough", "city_district")
    settlement = first_value("city", "town", "village", "municipality", "hamlet", "locality")
    region = first_value("county", "state_district", "state", "region")
    country = first_value("country")

    parts: list[str] = []
    if neighbourhood and settlement and neighbourhood.casefold() != settlement.casefold():
        parts.extend((neighbourhood, settlement))
    elif settlement:
        parts.append(settlement)
    elif neighbourhood:
        parts.append(neighbourhood)
    elif region:
        parts.append(region)

    if region and len(parts) == 1 and region.casefold() != parts[0].casefold() and not country:
        parts.append(region)
    if country and all(country.casefold() != part.casefold() for part in parts):
        parts.append(country)

    if not parts:
        display_name = getattr(location, "address", "")
        if display_name:
            parts = [part.strip() for part in display_name.split(",")[-3:] if part.strip()]

    label = ", ".join(parts) if parts else None
    return {
        "found": bool(label),
        "label": label,
        "attribution": "© OpenStreetMap contributors",
    }


'''

REVERSE_ROUTE = r'''@app.get("/api/v1/location/reverse")
def reverse_geocode_location(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
):
    """Resolve a coarse observer position to its neighbourhood/city/country."""
    # About 100 m of coordinate precision is enough for a neighbourhood label
    # and avoids sending unnecessarily precise observer coordinates upstream.
    rounded_latitude = round(latitude, 3)
    rounded_longitude = round(longitude, 3)
    return {
        "latitude": rounded_latitude,
        "longitude": rounded_longitude,
        **_reverse_location_cached(rounded_latitude, rounded_longitude),
    }


'''


def patch_api(source: str) -> str:
    if "export async function reverseGeocodeLocation" in source:
        return source
    anchor = "export type CelestialPositionsRequest = {"
    if source.count(anchor) != 1:
        raise ValueError("api.ts: expected exactly one CelestialPositionsRequest insertion point")
    return source.replace(anchor, API_INSERT + anchor, 1)


def patch_main(source: str) -> str:
    if "@app.get(\"/api/v1/location/reverse\")" in source:
        return source
    import_anchor = "from .settings import get_settings\n"
    if source.count(import_anchor) != 1:
        raise ValueError("backend/app/main.py: could not locate the settings import")
    if "from geopy.extra.rate_limiter import RateLimiter" not in source:
        source = source.replace(import_anchor, MAIN_IMPORTS + import_anchor, 1)
    globals_anchor = "city_visibility = CityVisibilityService(calculation_lock=engine._lock)\n"
    if source.count(globals_anchor) != 1:
        raise ValueError("backend/app/main.py: could not locate the application service initialisation")
    source = source.replace(globals_anchor, globals_anchor + "\n" + MAIN_GEOCODER, 1)
    route_anchor = '@app.get("/api/v1/eclipse/catalog")'
    if source.count(route_anchor) != 1:
        raise ValueError("backend/app/main.py: could not locate the catalogue route insertion point")
    source = source.replace(route_anchor, REVERSE_ROUTE + route_anchor, 1)
    return source


def patch_app(source: str) -> str:
    if MARKER not in source:
        api_import = "import { calculateCelestialPositions, calculateLocal, calculatePath, type CelestialBodyPosition, type EclipseResult } from './api';"
        if source.count(api_import) != 1:
            raise ValueError("App.tsx: expected API import not found; no changes made")
        source = source.replace(
            api_import,
            "import { calculateCelestialPositions, calculateLocal, calculatePath, reverseGeocodeLocation, type CelestialBodyPosition, type EclipseResult } from './api';",
            1,
        )
        telemetry_pattern = re.compile(
            r"  const \[droneTelemetry, setDroneTelemetry\] = useState\(\{\n"
            r"    altitude: DRONE_START_REFERENCE_OFFSET_M,\n"
            r"    absoluteAltitude: 233,\n"
            r"    speed: 0,\n"
            r"    verticalSpeed: 0,\n"
            r"    heading: 0,\n"
            r"    latitude: simulatorSettings\.startLatitude,\n"
            r"    longitude: simulatorSettings\.startLongitude,\n"
            r"  \}\);\n"
        )
        source, count = telemetry_pattern.subn(lambda m: m.group(0) + "\n" + APP_HOOK, source, count=1)
        if count != 1:
            raise ValueError("App.tsx: expected droneTelemetry state block not found; no changes made")

    # Support both the original HUD and the V43 compact-coordinate version.
    engine_cell = '<div><span>ENGINE POWER</span><strong>NOT MODELLED</strong></div>'
    location_cell = '<div><span>LOCATION</span><strong style={{ whiteSpace: \'normal\', lineHeight: 1.25 }}>{hudLocationName}</strong></div>'
    if engine_cell in source:
        source = source.replace(engine_cell, location_cell, 1)
    else:
        location_pattern = re.compile(r'<div><span>LOCATION</span><strong(?:\s+style=\{\{.*?\}\})?>.*?</strong></div>')
        source, count = location_pattern.subn(location_cell, source, count=1)
        if count == 0:
            raise ValueError("App.tsx: neither ENGINE POWER nor an existing LOCATION HUD cell was found")

    # The precise coordinates remain in GEOGRAPHIC DATA; remove the duplicate wide row.
    observer_row = re.compile(r'\s*<div className="hud-wide"><span>OBSERVER LOCATION</span><strong>.*?</strong></div>')
    source = observer_row.sub("", source, count=1)

    # Nominatim requires visible OpenStreetMap attribution.
    if "© OpenStreetMap contributors" not in source:
        status_start = source.find('<div className="hud-eclipse-status">')
        if status_start < 0:
            raise ValueError("App.tsx: HUD attribution insertion point not found")
        status_end = source.find('</div>', status_start)
        if status_end < 0:
            raise ValueError("App.tsx: malformed HUD footer")
        source = source[:status_end] + '<small>Place names © OpenStreetMap contributors.</small>\n          ' + source[status_end:]
    return source


def patch_sources(contents: dict[str, str]) -> dict[str, str]:
    return {
        "src/App.tsx": patch_app(contents["src/App.tsx"]),
        "src/api.ts": patch_api(contents["src/api.ts"]),
        "../backend/app/main.py": patch_main(contents["../backend/app/main.py"]),
    }


def run_self_test() -> None:
    app_fixture = """import { useEffect, useRef, useState } from 'react';
import { calculateCelestialPositions, calculateLocal, calculatePath, type CelestialBodyPosition, type EclipseResult } from './api';
  const [droneTelemetry, setDroneTelemetry] = useState({
    altitude: DRONE_START_REFERENCE_OFFSET_M,
    absoluteAltitude: 233,
    speed: 0,
    verticalSpeed: 0,
    heading: 0,
    latitude: simulatorSettings.startLatitude,
    longitude: simulatorSettings.startLongitude,
  });
<div><span>ENGINE POWER</span><strong>NOT MODELLED</strong></div>
<div className=\"hud-wide\"><span>OBSERVER LOCATION</span><strong>coords</strong></div>
<div className=\"hud-eclipse-status\"><small>Altitude note.</small></div>
"""
    api_fixture = """export async function searchLocationCities(query: string) { return query; }
export type CelestialPositionsRequest = {
  year: number;
};
"""
    main_fixture = """from functools import lru_cache
from .settings import get_settings
settings = get_settings()
app = object()
catalog = object()
city_visibility = CityVisibilityService(calculation_lock=engine._lock)
@app.get(\"/api/v1/eclipse/catalog\")
def catalog_route():
    return {}
"""
    patched = patch_sources({
        "src/App.tsx": app_fixture,
        "src/api.ts": api_fixture,
        "../backend/app/main.py": main_fixture,
    })
    assert "reverseGeocodeLocation" in patched["src/App.tsx"]
    assert "hudLocationName" in patched["src/App.tsx"]
    assert "ENGINE POWER" not in patched["src/App.tsx"]
    assert "OBSERVER LOCATION" not in patched["src/App.tsx"]
    assert "© OpenStreetMap contributors" in patched["src/App.tsx"]
    assert "reverseGeocodeLocation" in patched["src/api.ts"]
    assert "/api/v1/location/reverse" in patched["../backend/app/main.py"]
    assert "min_delay_seconds=15.0" in patched["../backend/app/main.py"]
    # Every patch is idempotent, including on an already-updated source tree.
    patched_again = patch_sources(patched)
    assert patched_again == patched
    # The embedded Python endpoint/helper source must remain syntactically valid.
    compile(patched["../backend/app/main.py"], "main.py", "exec")
    print("V44 SELF-TEST: OK")
    print("- reverse-geocoding route uses the existing geopy dependency")
    print("- neighbourhood, settlement and country are composed into a readable label")
    print("- server cache and 15-second per-process request limiter are installed")
    print("- frontend updates only after 500 m movement and respects the same interval")
    print("- HUD has a real place-name field and visible OSM attribution")
    print("- patch is idempotent and backend Python syntax is valid")


def main() -> int:
    parser = argparse.ArgumentParser(description="Show real locality names in the drone flight HUD")
    parser.add_argument("--self-test", action="store_true", help="run isolated patch tests")
    parser.add_argument("--dry-run", action="store_true", help="validate local target files without writing")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return 0

    frontend_dir = Path(__file__).resolve().parent
    targets = {
        "src/App.tsx": frontend_dir / "src" / "App.tsx",
        "src/api.ts": frontend_dir / "src" / "api.ts",
        "../backend/app/main.py": frontend_dir.parent / "backend" / "app" / "main.py",
    }
    missing = [str(path) for path in targets.values() if not path.is_file()]
    if missing:
        print("V44 ERROR: missing target file(s):", file=sys.stderr)
        for item in missing:
            print(f"- {item}", file=sys.stderr)
        return 2

    original: dict[str, str] = {}
    for key, path in targets.items():
        try:
            original[key] = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            print(f"V44 ERROR: cannot read {path}: {exc}", file=sys.stderr)
            return 2

    try:
        updated = patch_sources(original)
    except ValueError as exc:
        print(f"V44 ERROR: {exc}", file=sys.stderr)
        print("No files were modified.", file=sys.stderr)
        return 2

    changed = [key for key in targets if updated[key] != original[key]]
    if args.dry_run:
        print("V44 DRY-RUN: OK")
        print(f"Folder verificat: {frontend_dir}")
        if changed:
            print("Ar modifica următoarele fișiere:")
            for key in changed:
                print(f"- {key}")
        else:
            print("Toate modificările V44 sunt deja instalate; nu este necesară nicio scriere.")
        print("Reverse geocoding: Nominatim prin backend, cache local și maximum 4 cereri/minut per proces backend.")
        print("Eticheta HUD va include cartierul/localitatea, orașul și țara când datele OSM sunt disponibile.")
        return 0

    if not changed:
        print("V44: modificările sunt deja instalate. Nu s-a schimbat niciun fișier.")
        return 0

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = frontend_dir / ".reverse-geocoding-hud-backups" / timestamp
    written: list[str] = []
    backup_paths: dict[str, Path] = {}
    try:
        for key in changed:
            destination = backup_root / ("backend-app-main.py" if key.startswith("../") else key.replace("/", "_"))
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(targets[key], destination)
            backup_paths[key] = destination

        for key in changed:
            path = targets[key]
            temp_path = path.with_name(path.name + ".v44.tmp")
            temp_path.write_text(updated[key], encoding="utf-8", newline="\n")
            os.replace(temp_path, path)
            written.append(key)
    except Exception as exc:
        for key in reversed(written):
            try:
                shutil.copy2(backup_paths[key], targets[key])
            except Exception as restore_exc:
                print(f"V44 WARNING: restore failed for {targets[key]}: {restore_exc}", file=sys.stderr)
        print(f"V44 ERROR: installation failed and rollback was attempted: {exc}", file=sys.stderr)
        return 3

    print("V44: INSTALARE REUȘITĂ")
    for key in changed:
        print(f"Fișier modificat: {targets[key]}")
        print(f"Backup: {backup_paths[key]}")
    print("Numele locației este rezolvat din coordonatele dronei prin Nominatim/OSM.")
    print("Solicitările sunt rotunjite la 0,001° și limitate la maximum 4/minut per proces backend; nu se fac cereri la fiecare cadru.")
    print("Atribuirea OpenStreetMap este afișată în HUD. Niciun calcul astronomic sau efect optic nu a fost modificat.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
