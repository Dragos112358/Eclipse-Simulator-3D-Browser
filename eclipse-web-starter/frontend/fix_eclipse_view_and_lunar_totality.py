#!/usr/bin/env python3
"""Install the eclipse-catalogue VIEW and lunar-totality-duration fixes.

Run from eclipse-web-starter/frontend:
    python fix_eclipse_view_and_lunar_totality.py

The installer modifies only the frontend App/catalogue files and the backend
catalogue formatter. Every modified file receives a timestamped backup.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import ast
import re
import shutil
import sys

APP_MARKER = "ECLIPSE_CATALOG_VIEW_MAXIMUM_V2"
CATALOG_MARKER = "LUNAR_TOTALITY_DURATION_V1"


def locate_frontend() -> Path:
    candidates = [Path.cwd(), Path(__file__).resolve().parent]
    for candidate in candidates:
        if (candidate / "src" / "App.tsx").is_file() and (candidate / "src" / "components" / "eclipse-catalog").is_dir():
            return candidate.resolve()
    raise FileNotFoundError(
        "Nu găsesc frontend/src/App.tsx. Pune scriptul în eclipse-web-starter/frontend/ "
        "și rulează-l din acel director."
    )


def backup(path: Path, stamp: str) -> Path:
    backup_path = path.with_name(f"{path.name}.backup-eclipse-view-{stamp}")
    shutil.copy2(path, backup_path)
    return backup_path


def replace_exact(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one matching source block, found {count}.")
    return text.replace(old, new, 1)


def patch_app(app: str) -> str:
    if APP_MARKER in app:
        return app

    # The old VIEW handler changed only the clock. It did not move the observer
    # to the catalogue's global maximum (solar GE / lunar sub-lunar point).
    start = app.find("  const handleCatalogView = useCallback((event: EclipseCatalogEvent) => {")
    if start < 0:
        raise RuntimeError("VIEW handler anchor not found in App.tsx.")
    end = app.find("\n\n  const handleCityTeleport = useCallback(", start)
    if end < 0:
        raise RuntimeError("handleCityTeleport anchor not found after the old VIEW handler.")
    app = app[:start] + app[end + 2:]

    old_camera_block = """    // Switch to the chase camera and aim it at the Sun at this city's local maximum.
    orbitalMotionRef.current = null;
    cameraModeRef.current = 'ground';
    setCameraMode('ground');
    if (event.kind === 'solar') {
      const sun = solarHorizontalPosition(eventDate, lat, lon);
      state.heading = sun.azimuth;
      state.pitch = clamp(
        sun.elevation - CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG),
        DRONE_LOOK_PITCH_MIN_RAD,
        DRONE_LOOK_PITCH_MAX_RAD,
      );
    }

    const shownElevation = groundFallback.toFixed(1);"""

    new_camera_block = """    // Point the observation camera at the eclipsed body. For lunar events,
    // use the same DE440 topocentric solution as the live celestial engine.
    orbitalMotionRef.current = null;
    cameraModeRef.current = 'ground';
    setCameraMode('ground');
    if (event.kind === 'solar') {
      const sun = solarHorizontalPosition(eventDate, lat, lon);
      state.heading = sun.azimuth;
      state.pitch = clamp(
        sun.elevation - CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG),
        DRONE_LOOK_PITCH_MIN_RAD,
        DRONE_LOOK_PITCH_MAX_RAD,
      );
    } else if (event.year >= 1550 && event.year <= 2650) {
      void calculateCelestialPositions({
        year: event.year,
        month: event.month,
        day: event.day,
        hour: utcHour,
        minute: utcMinute,
        second: utcSecond,
        latitude: lat,
        longitude: lon,
        elevation_m: groundFallback,
      }).then((positions) => {
        const moon = positions.bodies.Moon;
        const liveState = droneStateRef.current;
        if (
          ticket !== cityTeleportRequestIdRef.current ||
          viewerRef.current !== currentViewer ||
          currentViewer.isDestroyed() ||
          !liveState ||
          !moon ||
          !Number.isFinite(moon.azimuth_deg) ||
          !Number.isFinite(moon.altitude_deg)
        ) return;
        liveState.heading = CesiumMath.toRadians(moon.azimuth_deg);
        liveState.pitch = clamp(
          CesiumMath.toRadians(moon.altitude_deg) - CesiumMath.toRadians(GROUND_CAMERA_PITCH_DEG),
          DRONE_LOOK_PITCH_MIN_RAD,
          DRONE_LOOK_PITCH_MAX_RAD,
        );
        setDroneTelemetry((current) => ({
          ...current,
          heading: (Math.round(CesiumMath.toDegrees(liveState.heading)) + 360) % 360,
        }));
        setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC · camera aimed at the eclipsed Moon.`);
        currentViewer.scene.requestRender();
      }).catch((directionError) => {
        console.warn('[Eclipse] Could not resolve the Moon camera direction:', directionError);
        if (ticket === cityTeleportRequestIdRef.current) {
          setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC. Moon direction could not be calculated; the observer was moved to the sub-lunar point.`);
        }
      });
    }

    const shownElevation = groundFallback.toFixed(1);"""
    app = replace_exact(app, old_camera_block, new_camera_block, "Aim camera at eclipsed body")

    old_notice = """    setMapNotice(`Teleported to ${city.city}, ${city.country}. Simulation set to local maximum at ${utcLabel} UTC; camera aimed at the Sun.`);"""
    new_notice = """    setMapNotice(event.kind === 'solar'
      ? `Teleported to ${city.city}, ${city.country}. Simulation set to global maximum at ${utcLabel} UTC; camera aimed at the Sun.`
      : `Teleported to ${city.city}, ${city.country}. Simulation set to lunar maximum at ${utcLabel} UTC; resolving the Moon camera direction…`);"""
    app = replace_exact(app, old_notice, new_notice, "Initial VIEW/teleport notice")

    old_terrain_notice = """        setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC · terrain ${groundHeight.toFixed(1)} m WGS84. Camera is aimed at the Sun.`);"""
    new_terrain_notice = """        if (event.kind === 'solar') {
          setMapNotice(`At ${city.city}, ${city.country} · ${utcLabel} UTC · terrain ${groundHeight.toFixed(1)} m WGS84. Camera is aimed at the Sun.`);
        }"""
    app = replace_exact(app, old_terrain_notice, new_terrain_notice, "Terrain refinement notice")

    # Recreate VIEW after handleCityTeleport so the shared callback is already
    # initialized. VIEW and GO TO now use the same terrain-safe teleport path.
    anchor = """  }, []);

  const handleApplyLocationPlacement = useCallback((location: { latitude: number; longitude: number; elevation_m: number }) => {"""
    view_block = """  }, []);

  // ECLIPSE_CATALOG_VIEW_MAXIMUM_V2
  // VIEW moves to the catalogue's global eclipse maximum: the central solar
  // maximum point or the sub-lunar point for a lunar eclipse.
  const handleCatalogView = useCallback((event: EclipseCatalogEvent) => {
    const latitude = Number(event.latitude);
    const longitude = Number(event.longitude);
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90 || !Number.isFinite(longitude)) {
      setMapNotice(`Cannot view ${event.name}: the catalogue's global maximum coordinates are invalid.`);
      return;
    }

    const isTotalLunar = event.kind === 'lunar' && (event.type_number ?? 0) >= 4;
    const isTotalSolar = event.kind === 'solar' && event.eclipse_type === 'total';
    const syntheticCity: EclipseCityRow = {
      rank: 1,
      city: event.kind === 'solar' ? 'Greatest eclipse' : 'Sub-lunar point',
      country: 'Global maximum',
      latitude,
      longitude: wrapLongitude(longitude),
      altitude_m: 0,
      magnitude: event.magnitude,
      offset_minutes: 0,
      max_utc_hour: event.hour_decimal_utc,
      flags: (isTotalLunar || isTotalSolar) ? 2 : 1,
      central: true,
      total: isTotalLunar || isTotalSolar,
    };
    handleCityTeleport(event, syntheticCity);
  }, [handleCityTeleport]);

  const handleApplyLocationPlacement = useCallback((location: { latitude: number; longitude: number; elevation_m: number }) => {"""
    app = replace_exact(app, anchor, view_block, "Reinsert VIEW callback after teleport handler")

    return app


def patch_types(types: str) -> str:
    if "totality_duration_minutes?:" in types:
        return types
    old = """  longitude: number;
  delta_t_seconds: number;"""
    new = """  longitude: number;
  /** Original lunar-catalogue U3-U2 duration, in minutes (totality only). */
  totality_duration_minutes?: number | null;
  delta_t_seconds: number;"""
    return replace_exact(types, old, new, "EclipseCatalogEvent totality duration type")


def patch_catalog_component(component: str) -> str:
    if "event.totality_duration_minutes" in component:
        return component
    old = """<div className=\"lunar-magnitude-cell\"><strong>{formatMagnitude(event)}</strong><small>MAGNITUDE</small></div>"""
    new = """<div className=\"lunar-magnitude-cell\">
                      <strong>{formatMagnitude(event)}</strong>
                      <small>MAGNITUDE</small>
                      {event.totality_duration_minutes != null && Number.isFinite(event.totality_duration_minutes) && (
                        <small className=\"lunar-totality-duration\">TOTALITY · {event.totality_duration_minutes.toFixed(1)} MIN</small>
                      )}
                    </div>"""
    return replace_exact(component, old, new, "Lunar catalogue row totality duration")


def patch_catalog_css(css: str) -> str:
    if ".lunar-totality-duration" in css:
        return css
    old = ".lunar-magnitude-cell small { display: block; margin-top: 4px; color: #75828c; font: 8px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; letter-spacing: .1em; }"
    new = old + "\n.lunar-magnitude-cell small.lunar-totality-duration { margin-top: 6px; color: #f08a7f; font-weight: 800; letter-spacing: .055em; }"
    return replace_exact(css, old, new, "Lunar totality duration styling")


def patch_python_catalog(catalog: str) -> str:
    if CATALOG_MARKER in catalog:
        return catalog

    old_parse = '        "dur_u3u2": _placeholder_float(parts[12]),'
    new_parse = '''        "dur_u3u2": _placeholder_float(parts[12]),
        # U3-U2 is the total lunar phase duration, in minutes, in the source catalogue.
        "totality_duration_minutes": _placeholder_float(parts[12]),'''
    catalog = replace_exact(catalog, old_parse, new_parse, "Expose lunar U3-U2 duration")

    old_details = '''def _format_lunar_details(event: dict[str, Any]) -> dict[str, Any]:
    mag = event["pmag"] if event["type_number"] <= 2 else event["umag"]
    mag_label = "Pmag" if event["type_number"] <= 2 else "Umag"
    return {
        "title": event["name"],
        "kind": "lunar",
        "eclipse_type": event["type_label"],
        "date": event["date_label"],
        "time_utc": event["utc_label"],
        "stats": [
            {"label": "DATE", "value": event["date_label"], "accent": "blue"},
            {"label": "ECLIPSE TYPE", "value": event["type_label"], "accent": "red"},
            {"label": "MAGNITUDE", "value": f"{mag_label} {mag:.4f}", "accent": "cyan"},
            {"label": "SAROS CYCLE", "value": str(event["saros"]), "accent": "purple"},
            {"label": "MAX LATITUDE (GE)", "value": f"{event['latitude']:.3f}°", "accent": "green"},
            {"label": "MAX LONGITUDE (GE)", "value": f"{event['longitude']:.3f}°", "accent": "green"},
            {"label": "DELTA T", "value": f"{event['delta_t_details_seconds']:.2f} s", "accent": "cyan"},
        ],
        "visibility_note": "A lunar eclipse is visible from the night hemisphere of Earth, wherever the Moon is above the horizon.",
        "cities_available": False,
        "cities_note": "The original desktop widget obtains the city visibility table through its legacy UDP city service. The current FastAPI adapter does not expose that service yet, so no city rows are fabricated.",
    }'''

    new_details = '''def _format_lunar_details(event: dict[str, Any]) -> dict[str, Any]:
    # LUNAR_TOTALITY_DURATION_V1: the source catalogue defines U3-U2 in minutes.
    mag = event["pmag"] if event["type_number"] <= 2 else event["umag"]
    mag_label = "Pmag" if event["type_number"] <= 2 else "Umag"
    stats = [
        {"label": "DATE", "value": event["date_label"], "accent": "blue"},
        {"label": "ECLIPSE TYPE", "value": event["type_label"], "accent": "red"},
        {"label": "MAGNITUDE", "value": f"{mag_label} {mag:.4f}", "accent": "cyan"},
        {"label": "SAROS CYCLE", "value": str(event["saros"]), "accent": "purple"},
        {"label": "MAX LATITUDE (GE)", "value": f"{event['latitude']:.3f}°", "accent": "green"},
        {"label": "MAX LONGITUDE (GE)", "value": f"{event['longitude']:.3f}°", "accent": "green"},
        {"label": "DELTA T", "value": f"{event['delta_t_details_seconds']:.2f} s", "accent": "cyan"},
    ]
    totality_minutes = event.get("totality_duration_minutes", event.get("dur_u3u2"))
    if event["type_number"] in (4, 5) and totality_minutes is not None:
        stats.insert(3, {
            "label": "TOTALITY DURATION (U2-U3)",
            "value": f"{float(totality_minutes):.1f} min",
            "accent": "red",
        })
    return {
        "title": event["name"],
        "kind": "lunar",
        "eclipse_type": event["type_label"],
        "date": event["date_label"],
        "time_utc": event["utc_label"],
        "stats": stats,
        "visibility_note": "A lunar eclipse is visible from the night hemisphere of Earth, wherever the Moon is above the horizon.",
        "cities_available": False,
        "cities_note": "The original desktop widget obtains the city visibility table through its legacy UDP city service. The current FastAPI adapter does not expose that service yet, so no city rows are fabricated.",
    }'''
    catalog = replace_exact(catalog, old_details, new_details, "Lunar details totality-duration stat")
    catalog = catalog.replace("def _format_lunar_details(event: dict[str, Any]) -> dict[str, Any]:", f"# {CATALOG_MARKER}\ndef _format_lunar_details(event: dict[str, Any]) -> dict[str, Any]:", 1)
    return catalog


def main() -> int:
    frontend = locate_frontend()
    starter_root = frontend.parent
    targets = {
        "App.tsx": frontend / "src" / "App.tsx",
        "types.ts": frontend / "src" / "components" / "eclipse-catalog" / "types.ts",
        "EclipseCatalog.tsx": frontend / "src" / "components" / "eclipse-catalog" / "EclipseCatalog.tsx",
        "eclipse-catalog.css": frontend / "src" / "components" / "eclipse-catalog" / "eclipse-catalog.css",
        "catalog.py": starter_root / "backend" / "app" / "catalog.py",
    }
    missing = [str(path) for path in targets.values() if not path.is_file()]
    if missing:
        print("Nu găsesc toate fișierele necesare; nu am modificat nimic:", file=sys.stderr)
        for path in missing:
            print(f"  - {path}", file=sys.stderr)
        return 2

    try:
        updated = {
            "App.tsx": patch_app(targets["App.tsx"].read_text(encoding="utf-8")),
            "types.ts": patch_types(targets["types.ts"].read_text(encoding="utf-8")),
            "EclipseCatalog.tsx": patch_catalog_component(targets["EclipseCatalog.tsx"].read_text(encoding="utf-8")),
            "eclipse-catalog.css": patch_catalog_css(targets["eclipse-catalog.css"].read_text(encoding="utf-8")),
            "catalog.py": patch_python_catalog(targets["catalog.py"].read_text(encoding="utf-8")),
        }
        # Parse the patched Python module before writing any file.
        ast.parse(updated["catalog.py"], filename=str(targets["catalog.py"]))
    except Exception as exc:
        print(f"Patch-ul s-a oprit fără să modifice fișierele: {exc}", file=sys.stderr)
        return 3

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[Path] = []
    for key, path in targets.items():
        if updated[key] == path.read_text(encoding="utf-8"):
            continue
        backups.append(backup(path, stamp))
        path.write_text(updated[key], encoding="utf-8", newline="\n")

    print("Eclipse VIEW + lunar totality fixes installed.")
    print(f"Frontend: {frontend}")
    print(f"Backend:  {targets['catalog.py']}")
    print("Changes:")
    print("  - VIEW now moves to the catalogue global maximum and pauses at the exact event time.")
    print("  - Solar VIEW aims at the Sun; lunar VIEW resolves the DE440 Moon direction and aims at the Moon.")
    print("  - U3-U2 total lunar phase duration is shown in event rows and lunar details (minutes from source catalogue).")
    if backups:
        print("Backups:")
        for item in backups:
            print(f"  - {item}")
    else:
        print("All changes were already installed; no files needed updating.")
    print("\nNext checks:")
    print("  npm run build")
    print("  cd ../backend && python -m pytest -q")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
