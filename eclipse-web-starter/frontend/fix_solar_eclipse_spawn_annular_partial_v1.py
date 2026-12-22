#!/usr/bin/env python3
"""Fix catalogue VIEW spawn for annular and partial solar eclipses.

The existing DE441 central-shadow path is retained for total eclipses and as
an annular fallback. Annular VIEW first selects a real local antumbra observer
from the existing CountryPoints/Server.py solver. Partial VIEW selects the
best local penumbral observer from that same solver because partial-only
eclipses have no central axis/central-shadow band on Earth.

Only frontend/src/App.tsx is modified. A timestamped backup is created.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
import tempfile
from pathlib import Path

IMPORT_ANCHOR = "import { EclipseCatalog } from './components/eclipse-catalog/EclipseCatalog';"
IMPORT_LINE = "import { fetchEclipseCities } from './components/eclipse-catalog/catalog-api';"
FUNCTION_START = "  const handleCatalogView = useCallback(async (event: EclipseCatalogEvent) => {"
FUNCTION_END = "  }, [handleCityTeleport]);"
PATCH_MARKER = "CATALOG_SOLAR_ANNULAR_PARTIAL_LOCAL_MAXIMUM_SPAWN_V1"

NEW_FUNCTION = r'''  // CATALOG_SOLAR_ANNULAR_PARTIAL_LOCAL_MAXIMUM_SPAWN_V1
  // Total eclipses keep the established DE441 central-path VIEW behaviour.
  // Annular VIEW prefers a real city/local point inside the antumbra
  // (central && !total). Partial-only eclipses have no central axis on Earth,
  // so VIEW must use the strongest verified local penumbral observation.
  const handleCatalogView = useCallback(async (event: EclipseCatalogEvent) => {
    const solarType = String(event.eclipse_type ?? '').trim().toLowerCase();

    if (event.kind === 'solar' && (solarType === 'annular' || solarType === 'partial')) {
      const targetDescription = solarType === 'annular'
        ? 'the annularity band'
        : 'the strongest partial-eclipse visibility area';
      setMapNotice(`Finding a verified ground location inside ${targetDescription} for ${event.name}…`);

      try {
        // The original Server.py solver evaluates all 8,133 CountryPoints
        // locations over the local eclipse window, then refines each local
        // maximum. Fetch the full result set so a narrow annularity corridor
        // is not missed just because its cities are not in the first page.
        const visibility = await fetchEclipseCities(event.id, '', 0, 10000);
        const validRows = visibility.cities.filter((row) =>
          Number.isFinite(row.latitude) && row.latitude >= -90 && row.latitude <= 90 &&
          Number.isFinite(row.longitude) && Number.isFinite(row.offset_minutes) &&
          Number.isFinite(row.magnitude) && row.magnitude > 0.001,
        );

        const candidates = solarType === 'annular'
          ? validRows.filter((row) => row.central && !row.total)
          : validRows.filter((row) => !row.central);
        candidates.sort((a, b) => b.magnitude - a.magnitude);

        const bestLocalObservation = candidates[0];
        if (bestLocalObservation) {
          // offset_minutes is measured on the solver's TT axis; max_utc_hour
          // is the solver's correctly Delta-T-adjusted UTC hour. Use the TT
          // offset to choose the correct adjacent UTC day, then use the exact
          // returned UTC hour so ancient-date Delta-T model differences do not
          // shift the spawn time away from the local maximum.
          const eventJdUt = Number.isFinite(event.jd_ut)
            ? Number(event.jd_ut)
            : calendarDateToJulianDay(event.year, event.month, event.day, event.hour_decimal_utc);
          const estimatedLocalJdUt = eventJdUt + bestLocalObservation.offset_minutes / 1440;
          const localUtcHour = ((bestLocalObservation.max_utc_hour % 24) + 24) % 24;
          const estimatedDayStart = Math.floor(estimatedLocalJdUt + 0.5) - 0.5;
          const utcDayCandidates = [-1, 0, 1].map((dayOffset) =>
            estimatedDayStart + dayOffset + localUtcHour / 24,
          );
          const exactLocalJdUt = utcDayCandidates.reduce((best, candidate) =>
            Math.abs(candidate - estimatedLocalJdUt) < Math.abs(best - estimatedLocalJdUt)
              ? candidate
              : best,
          );
          console.info(
            `[Eclipse VIEW] ${solarType}: selected ${bestLocalObservation.city}, ` +
            `${bestLocalObservation.country}; local magnitude ${bestLocalObservation.magnitude.toFixed(4)}; ` +
            `central=${bestLocalObservation.central}; total=${bestLocalObservation.total}; ` +
            `offset=${bestLocalObservation.offset_minutes.toFixed(2)} min.`,
          );
          handleCityTeleport(event, bestLocalObservation, exactLocalJdUt);
          setMapNotice(
            solarType === 'annular'
              ? `Viewing annularity from ${bestLocalObservation.city}, ${bestLocalObservation.country} ` +
                `(${(bestLocalObservation.magnitude * 100).toFixed(1)}% local magnitude).`
              : `Viewing the strongest available partial eclipse from ${bestLocalObservation.city}, ` +
                `${bestLocalObservation.country} (${(bestLocalObservation.magnitude * 100).toFixed(1)}% local magnitude).`,
          );
          return;
        }

        console.warn(
          `[Eclipse VIEW] No verified ${solarType} CountryPoints location for ${event.name}; ` +
          'falling back to the DE441/catalogue geometric target.',
        );
      } catch (visibilityError) {
        console.warn(
          `[Eclipse VIEW] Could not query local ${solarType} observations for ${event.name}:`,
          visibilityError,
        );
        setMapNotice(
          `Local ${solarType} locations could not be loaded. Trying the DE441/catalogue geometric fallback…`,
        );
      }
    }

    let latitude = Number(event.latitude);
    let longitude = Number(event.longitude);
    let targetJdUt = Number.isFinite(event.jd_ut)
      ? Number(event.jd_ut)
      : calendarDateToJulianDay(event.year, event.month, event.day, event.hour_decimal_utc);

    // Total VIEW remains unchanged. Annular VIEW uses the DE441 centreline
    // only as a fallback when no sampled city is inside the antumbra.
    // Partial-only events deliberately do not pretend that a central path
    // exists; their preferred target comes from verified local visibility.
    if (
      event.kind === 'solar' &&
      solarType !== 'partial' &&
      Number.isFinite(event.jd_tt)
    ) {
      setMapNotice(`Resolving the exact DE441 greatest-eclipse point for ${event.name}…`);
      try {
        const exactPath = await calculatePath({
          jd_tt: Number(event.jd_tt),
          ref_year: event.year,
          ref_month: event.month,
        });
        const properties = exactPath.properties;
        const pathType = String(properties?.eclipse_type ?? '').toLowerCase();
        const exactLatitude = Number(properties?.greatest_eclipse_latitude);
        const exactLongitude = Number(properties?.greatest_eclipse_longitude);
        const exactUtJd = Number(properties?.maximum_ut_jd);
        const hasCentralBand = exactPath.features.some((feature) =>
          String(feature.properties?.kind ?? '') === 'central_shadow_band',
        );
        // Preserve the established total-eclipse acceptance path exactly;
        // only annular fallback is required to prove it is an antumbra band.
        const matchingPathType = solarType === 'annular'
          ? pathType === 'annular'
          : solarType === 'total'
            ? true
            : pathType === 'total' || pathType === 'annular' || pathType === 'hybrid';
        const hasRequiredGeometry = solarType === 'total' ? true : hasCentralBand;

        if (
          hasRequiredGeometry && matchingPathType &&
          Number.isFinite(exactLatitude) && exactLatitude >= -90 && exactLatitude <= 90 &&
          Number.isFinite(exactLongitude) && Number.isFinite(exactUtJd)
        ) {
          latitude = exactLatitude;
          longitude = exactLongitude;
          targetJdUt = exactUtJd;
        } else {
          setMapNotice(
            `DE441 did not return a matching ${solarType} central band for ${event.name}; ` +
            'using the best available catalogue reference point.',
          );
        }
      } catch (pathError) {
        setMapNotice(
          `Could not refine ${event.name} against the DE441 ground path: ${errorMessage(pathError)}. ` +
          'Using the catalogue reference point.',
        );
      }
    }

    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90 || !Number.isFinite(longitude)) {
      setMapNotice(`Cannot view ${event.name}: the global maximum coordinates are invalid.`);
      return;
    }

    const isTotalLunar = event.kind === 'lunar' && (event.type_number ?? 0) >= 4;
    const isTotalSolar = event.kind === 'solar' && solarType === 'total';
    const isCentralSolar = event.kind === 'solar' && solarType !== 'partial';
    const syntheticCity: EclipseCityRow = {
      rank: 1,
      city: event.kind === 'solar' ? 'DE441 greatest-eclipse reference' : 'Sub-lunar point',
      country: 'Global maximum',
      latitude,
      longitude: wrapLongitude(longitude),
      altitude_m: 0,
      magnitude: event.magnitude,
      offset_minutes: 0,
      max_utc_hour: event.hour_decimal_utc,
      flags: (isTotalLunar || isTotalSolar) ? 2 : isCentralSolar ? 1 : 0,
      central: isTotalLunar || isCentralSolar,
      total: isTotalLunar || isTotalSolar,
    };
    handleCityTeleport(event, syntheticCity, targetJdUt);
  }, [handleCityTeleport]);'''


def find_project_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "frontend/src/App.tsx").is_file():
            return root
        raise FileNotFoundError(f"frontend/src/App.tsx not found under {root}")

    cwd = Path.cwd().resolve()
    candidates: list[Path] = []
    for base in (cwd, *cwd.parents):
        candidates.extend((base, base / "eclipse-web-starter"))
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "frontend/src/App.tsx").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate eclipse-web-starter. Run from the project root, "
        "repository root, or frontend/ folder."
    )


def replace_view_handler(source: str) -> str:
    if PATCH_MARKER in source:
        return source

    start_count = source.count(FUNCTION_START)
    if start_count != 1:
        raise RuntimeError(
            f"Preflight failed: expected exactly one handleCatalogView start, found {start_count}. "
            "No files were changed."
        )
    start = source.index(FUNCTION_START)
    end = source.find(FUNCTION_END, start)
    if end < 0:
        raise RuntimeError(
            "Preflight failed: could not locate the end of handleCatalogView. No files were changed."
        )
    end += len(FUNCTION_END)
    if source.find(FUNCTION_START, start + 1) >= 0:
        raise RuntimeError("Preflight failed: duplicate handleCatalogView blocks found. No files were changed.")
    return source[:start] + NEW_FUNCTION + source[end:]


def patch(source: str) -> str:
    if PATCH_MARKER in source:
        if "fetchEclipseCities" not in source:
            raise RuntimeError("Patch marker exists but fetchEclipseCities import is missing; refusing partial state.")
        return source

    if IMPORT_LINE not in source:
        if source.count(IMPORT_ANCHOR) != 1:
            raise RuntimeError(
                "Preflight failed: could not identify the EclipseCatalog import exactly once. "
                "No files were changed."
            )
        source = source.replace(IMPORT_ANCHOR, IMPORT_ANCHOR + "\n" + IMPORT_LINE, 1)

    source = replace_view_handler(source)

    required = (
        PATCH_MARKER,
        "fetchEclipseCities(event.id, '', 0, 10000)",
        "row.central && !row.total",
        "validRows.filter((row) => !row.central)",
        "hasRequiredGeometry && matchingPathType",
    )
    missing = [marker for marker in required if marker not in source]
    if missing:
        raise RuntimeError("Post-check failed: " + ", ".join(missing) + ". No files were changed.")
    return source


def self_test() -> None:
    fixture = "\n".join([
        "import { EclipseCatalog } from './components/eclipse-catalog/EclipseCatalog';",
        "  const handleCityTeleport = useCallback(() => {}, []);",
        "  // CATALOG_VIEW_USE_DE441_MAXIMUM_V1",
        FUNCTION_START,
        "    let latitude = Number(event.latitude);",
        "    let longitude = Number(event.longitude);",
        "    let targetJdUt = Number(event.jd_ut);",
        "    handleCityTeleport(event, syntheticCity, targetJdUt);",
        FUNCTION_END,
        "",
    ])
    result = patch(fixture)
    assert IMPORT_LINE in result
    assert PATCH_MARKER in result
    assert "fetchEclipseCities(event.id, '', 0, 10000)" in result
    assert "row.central && !row.total" in result
    assert "validRows.filter((row) => !row.central)" in result
    assert "exactLocalJdUt" in result
    assert "bestLocalObservation.max_utc_hour" in result
    assert "hasRequiredGeometry && matchingPathType" in result
    assert "const hasRequiredGeometry = solarType === 'total' ? true : hasCentralBand;" in result
    assert patch(result) == result

    def select(rows: list[dict[str, object]], kind: str) -> dict[str, object] | None:
        eligible = [r for r in rows if float(r["magnitude"]) > 0.001 and (
            (kind == "annular" and bool(r["central"]) and not bool(r["total"])) or
            (kind == "partial" and not bool(r["central"]))
        )]
        return max(eligible, key=lambda row: float(row["magnitude"])) if eligible else None

    rows = [
        {"city": "Partial A", "central": False, "total": False, "magnitude": 0.42},
        {"city": "Annular B", "central": True, "total": False, "magnitude": 0.91},
        {"city": "Total C", "central": True, "total": True, "magnitude": 0.99},
        {"city": "Partial D", "central": False, "total": False, "magnitude": 0.57},
    ]
    assert select(rows, "partial")["city"] == "Partial D"  # type: ignore[index]
    assert select(rows, "annular")["city"] == "Annular B"  # type: ignore[index]
    print("Self-test passed: partial penumbral best-site selection, annular antumbra-only selection, DE441 central-band validation, idempotency.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Optional eclipse-web-starter project root")
    parser.add_argument("--self-test", action="store_true", help="Run tests without modifying the project")
    parser.add_argument("--dry-run", action="store_true", help="Validate and show the planned changes only")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return 0

    root = find_project_root(args.root)
    app_path = root / "frontend/src/App.tsx"
    original = app_path.read_text(encoding="utf-8")
    updated = patch(original)

    if updated == original:
        print("Already applied: annular/partial solar VIEW spawn logic is present.")
        self_test()
        return 0

    if args.dry_run:
        print("DRY RUN OK. The following file would be updated:")
        print("  - frontend/src/App.tsx")
        self_test()
        return 0

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = app_path.with_name(f"App.tsx.bak-annular-partial-spawn-{timestamp}")
    shutil.copy2(app_path, backup)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=app_path.parent, delete=False) as handle:
        handle.write(updated)
        temp_name = handle.name
    Path(temp_name).replace(app_path)

    print(f"Project: {root}")
    print("Updated: frontend/src/App.tsx")
    print(f"Backup: {backup.name}")
    print("Annular VIEW now prefers a verified central antumbra location; partial VIEW uses the strongest verified local penumbral location.")
    print("Total-eclipse DE441 path selection is retained; non-matching central paths are rejected.")
    self_test()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
