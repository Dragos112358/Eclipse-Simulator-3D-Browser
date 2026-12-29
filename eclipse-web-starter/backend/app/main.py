from __future__ import annotations

import csv
import os
import re
from functools import lru_cache
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .engine import EngineNotReady, engine
from .celestial import calculate_celestial_positions
from .catalog import EclipseCatalog, get_catalog_directory
from .city_visibility import CityVisibilityUnavailable, CityVisibilityService
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim
from .settings import get_settings

settings = get_settings()
STATIC_DIR = Path(os.getenv("ECLIPSE_FRONTEND_DIR", "./static")).expanduser().resolve()
catalog = EclipseCatalog(get_catalog_directory())
city_visibility = CityVisibilityService(calculation_lock=engine._lock)

# HUD_REVERSE_GEOCODING_V1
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




class EclipseRequest(BaseModel):
    date: str = Field(min_length=10, max_length=13)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    elevation_m: float = Field(default=0.0, ge=-500, le=10000)
    hour: int = Field(default=12, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    second: float = Field(default=0.0, ge=0, lt=60)
    language: str = Field(default="English", pattern="^(English|Romana)$")


class PathRequest(BaseModel):
    # CATALOG_DE441_MAXIMUM_PATHREQUEST_V1
    # Existing date/hour requests remain supported; catalogue VIEW can send JD(TT) directly.
    date: str | None = Field(default=None, min_length=10, max_length=13)
    jd_tt: float | None = None
    ref_year: int | None = Field(default=None, ge=-13200, le=17191)
    ref_month: int | None = Field(default=None, ge=1, le=12)
    # SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3_PATHREQUEST
    spawn_mode: str | None = Field(default=None, pattern="^(annular|partial)$")
    seed_latitude: float | None = Field(default=None, ge=-90, le=90)
    seed_longitude: float | None = Field(default=None, ge=-180, le=180)
    seed_offset_minutes: float = Field(default=0.0, ge=-480, le=480)
    hour: int = Field(default=12, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    second: float = Field(default=0.0, ge=0, lt=60)


def parse_astronomical_date(value: str) -> tuple[int, int, int]:
    """Parse YYYY-MM-DD or signed extended astronomical years such as -013000-MM-DD."""
    match = re.fullmatch(r"([+-]?\d{1,6})-(\d{2})-(\d{2})", value.strip())
    if not match:
        raise ValueError(f"Invalid astronomical date {value!r}; expected YYYY-MM-DD or ±YYYYYY-MM-DD.")
    year, month, day = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    if not (-13200 <= year <= 17191):
        raise ValueError("Date is outside the supported astronomical range (-13200 to +17191).")
    if not (1 <= month <= 12):
        raise ValueError("Month must be between 01 and 12.")

    # Match the original Server.py convention: Julian through all of 1582,
    # Gregorian from 1583 onward.
    gregorian = year > 1582
    leap = (year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)) if gregorian else (year % 4 == 0)
    days_per_month = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if not (1 <= day <= days_per_month[month - 1]):
        raise ValueError(f"Day {day:02d} is invalid for {year:+d}-{month:02d}.")
    return year, month, day


class CelestialPositionsRequest(BaseModel):
    # JPL DE441 coverage in astronomical year numbering (year 0 = 1 BCE).
    year: int = Field(ge=-13200, le=17191)
    month: int = Field(ge=1, le=12)
    day: int = Field(ge=1, le=31)
    hour: int = Field(default=12, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    second: float = Field(default=0.0, ge=0, lt=60)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    elevation_m: float = Field(default=0.0, ge=-500, le=100000)
    sample_step_seconds: float = Field(default=3600.0, ge=3600.0, le=360000.0)


def resolve_original_server_path() -> Path:
    """Resolve Server.py relative to backend/, independent of the launch CWD."""
    backend_dir = Path(__file__).resolve().parents[1]
    configured = os.getenv("ECLIPSE_ORIGINAL_SERVER", "").strip()
    if not configured:
        return (backend_dir / "original" / "Server.py").resolve()

    candidate = Path(configured).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()

    # Support both older project-root-relative settings and backend-relative settings.
    candidates = ((Path.cwd() / candidate).resolve(), (backend_dir / candidate).resolve())
    for path in candidates:
        if path.is_file():
            return path
    return candidates[1]


@asynccontextmanager
async def lifespan(app: FastAPI):
    original = resolve_original_server_path()
    try:
        engine.initialize(
            original_server_py=original,
            data_dir=settings.data_dir,
            ephemeris_name=settings.ephemeris,
            finals_file=settings.finals_file,
            allow_download=settings.allow_ephemeris_download,
        )
    except Exception as exc:
        # Health endpoint remains available and explains the issue. This is
        # useful on clusters where static data is mounted after container start.
        app.state.startup_error = str(exc)
    else:
        app.state.startup_error = None
        # Match the catalogue's modern TT-UT1 values to the same IERS table
        # already used by the astronomy engine for 1900-2100.
        with engine._lock:
            catalog.set_timescale(engine._get_module().ts)
        try:
            # This invokes the same CSV cache loader used by the original Server.py.
            # The web backend calls its city solvers directly instead of opening UDP.
            city_visibility.initialize(engine.module, catalog.paths.countries)
            app.state.city_startup_error = city_visibility.message or None
        except Exception as city_exc:
            app.state.city_startup_error = str(city_exc)
    yield


app = FastAPI(title="Eclipse Simulator API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health/live")
def live():
    return {"status": "alive"}


@app.get("/health/ready")
def ready():
    if not engine.ready:
        raise HTTPException(status_code=503, detail=getattr(app.state, "startup_error", "Engine not initialized"))
    return {"status": "ready", "ephemeris": engine.ephemeris_name}


@app.get("/")
def root():
    index_file = STATIC_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return {"name": "Eclipse Simulator API", "docs": "/docs", "health": "/health/ready"}


@app.post("/api/v1/eclipse/local")
def calculate_local(payload: EclipseRequest):
    if not engine.ready:
        raise HTTPException(status_code=503, detail=getattr(app.state, "startup_error", "Engine not initialized"))
    try:
        year, month, day = parse_astronomical_date(payload.date)
        return engine.calculate_local(
            year=year, month=month, day=day,
            hour=payload.hour, minute=payload.minute, second=payload.second,
            lat=payload.latitude, lon=payload.longitude,
            elevation_m=payload.elevation_m, language=payload.language,
        )
    except EngineNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Calculation failed: {exc}") from exc


@app.post("/api/v1/eclipse/path")
def calculate_path(payload: PathRequest):
    if not engine.ready:
        raise HTTPException(status_code=503, detail=getattr(app.state, "startup_error", "Engine not initialized"))
    try:
        # CATALOG_DE441_MAXIMUM_API_ROUTE_V1
        if payload.jd_tt is not None:
            if payload.ref_year is None or payload.ref_month is None:
                raise ValueError("ref_year and ref_month are required with jd_tt.")
            # SOLAR_ECLIPSE_CONTINUOUS_SURFACE_MAXIMUM_V3_ROUTE
            return engine.calculate_path(
                jd_tt=payload.jd_tt,
                ref_year=payload.ref_year,
                ref_month=payload.ref_month,
                spawn_mode=payload.spawn_mode,
                seed_latitude=payload.seed_latitude,
                seed_longitude=payload.seed_longitude,
                seed_offset_minutes=payload.seed_offset_minutes,
            )
        if payload.date is None:
            raise ValueError("Supply date or jd_tt.")
        year, month, day = parse_astronomical_date(payload.date)
        return engine.calculate_path(
            year=year, month=month, day=day,
            hour=payload.hour, minute=payload.minute, second=payload.second,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Path calculation failed: {exc}") from exc



@app.post("/api/v1/celestial/positions")
def celestial_positions(payload: CelestialPositionsRequest):
    if not engine.ready:
        raise HTTPException(
            status_code=503,
            detail=getattr(app.state, "startup_error", "Astronomy engine not initialized"),
        )
    try:
        # The eclipse engine already serializes all access to its Skyfield kernel.
        with engine._lock:
            module = engine._get_module()
            return calculate_celestial_positions(
                module,
                year=payload.year,
                month=payload.month,
                day=payload.day,
                hour=payload.hour,
                minute=payload.minute,
                second=payload.second,
                latitude=payload.latitude,
                longitude=payload.longitude,
                elevation_m=payload.elevation_m,
                sample_step_seconds=payload.sample_step_seconds,
                ephemeris_name=engine.ephemeris_name,
            )
    except EngineNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Celestial position calculation failed: {exc}") from exc


# The historical catalogues and CountryPoints.csv are read server-side;
# the multi-thousand-row location dataset is never bundled into the browser.




@lru_cache(maxsize=1)
def _load_location_search_index(csv_path: str) -> tuple[dict[str, object], ...]:
    """Load the complete CountryPoints city dataset once for location autocomplete."""
    rows: list[dict[str, object]] = []
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        for row in reader:
            try:
                city = (row.get("City") or "").strip()
                country = (row.get("Country") or "").strip()
                latitude = float(row.get("Latitude", ""))
                longitude = float(row.get("Longitude", ""))
                altitude_m = float(row.get("Elevation_m") or 0.0)
                if not city or not country:
                    continue
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    continue
                rows.append({
                    "city": city,
                    "country": country,
                    "latitude": latitude,
                    "longitude": longitude,
                    "altitude_m": altitude_m,
                })
            except (TypeError, ValueError, OverflowError):
                continue
    return tuple(rows)


@app.get("/api/v1/location/search")
def search_location_cities(
    q: str = Query(min_length=2, max_length=100),
    limit: int = Query(default=12, ge=1, le=30),
):
    """Search all entries in CountryPoints.csv, independently of eclipse visibility."""
    csv_path = catalog.paths.countries
    if not csv_path.is_file():
        raise HTTPException(status_code=503, detail=f"CountryPoints.csv was not found: {csv_path}")
    try:
        rows = _load_location_search_index(str(csv_path.resolve()))
    except (OSError, csv.Error) as exc:
        raise HTTPException(status_code=503, detail=f"Could not load the city database: {exc}") from exc

    needle = q.strip().casefold()
    if len(needle) < 2:
        return {"query": q, "total": 0, "results": []}

    matches: list[tuple[int, str, str, dict[str, object]]] = []
    for row in rows:
        city = str(row["city"])
        country = str(row["country"])
        city_key = city.casefold()
        country_key = country.casefold()
        if needle not in city_key and needle not in country_key:
            continue
        if city_key == needle:
            rank = 0
        elif city_key.startswith(needle):
            rank = 1
        elif country_key.startswith(needle):
            rank = 2
        elif needle in city_key:
            rank = 3
        else:
            rank = 4
        matches.append((rank, city_key, country_key, row))

    matches.sort(key=lambda item: (item[0], item[1], item[2]))
    return {
        "query": q,
        "total": len(matches),
        "results": [item[3] for item in matches[:limit]],
    }


@app.get("/api/v1/location/reverse")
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


@app.get("/api/v1/eclipse/catalog")
def list_eclipse_catalog(
    kind: str = Query(default="solar", pattern="^(solar|lunar)$"),
    min_year: int = Query(default=-13000, ge=-13000, le=17000),
    max_year: int = Query(default=17000, ge=-13000, le=17000),
    sort: str = Query(default="date_asc", pattern="^(date_asc|date_desc|coverage_desc|magnitude_desc)$"),
    types: str | None = None,
    saros: int | None = Query(default=None, ge=1, le=300),
    offset: int = Query(default=0, ge=0, le=1000000),
    limit: int = Query(default=50, ge=1, le=200),
    location: str = Query(default="all", pattern="^(all|drone|country)$"),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    elevation_m: float = Query(default=0.0, ge=-500, le=100000),
    country: str | None = None,
):
    if min_year > max_year:
        min_year, max_year = max_year, min_year
    if kind == "solar":
        allowed = {"total", "partial", "annular", "hybrid"}
        default_types = allowed
    else:
        allowed = {"penumbral_partial", "penumbral_total", "umbral_partial", "umbral_total", "umbral_central"}
        default_types = allowed
    requested_types = {item.strip().lower() for item in types.split(",") if item.strip()} if types is not None else set(default_types)
    selected_types = requested_types & allowed
    return catalog.list_events(
        kind=kind, min_year=min_year, max_year=max_year, sort=sort, types=selected_types,
        saros=saros, offset=offset, limit=limit, location=location, latitude=latitude,
        longitude=longitude, elevation_m=elevation_m, country=country,
    )


@app.get("/api/v1/eclipse/catalog/countries")
def list_catalog_countries():
    return {"countries": catalog.get_countries()}


@app.get("/api/v1/eclipse/catalog/{event_id}/details")
def eclipse_catalog_details(event_id: str):
    details = catalog.get_event(event_id)
    source_event = catalog.get_event_source(event_id)
    if details is None or source_event is None:
        kind = "solar" if event_id.startswith("solar-") else "lunar" if event_id.startswith("lunar-") else None
        if kind is None:
            raise HTTPException(status_code=404, detail="Unknown eclipse catalogue event id.")
        available, message = catalog.status(kind)
        if not available:
            raise HTTPException(status_code=503, detail=message)
        raise HTTPException(status_code=404, detail="Eclipse catalogue event not found.")

    if city_visibility.available:
        try:
            summary = city_visibility.summary(kind=source_event["kind"], jd_tt=source_event["jd_tt"])
            details.update({
                "cities_available": True,
                "cities_total": summary["total"],
                "cities_country_count": summary["countries_count"],
                "cities_dataset_points": summary["dataset_points"],
                "cities_dataset_countries": summary["dataset_countries"],
                "cities_note": None,
            })
        except Exception as exc:
            details.update({
                "cities_available": False,
                "cities_note": f"The original city-visibility calculation failed: {exc}",
            })
    else:
        details.update({
            "cities_available": False,
            "cities_note": getattr(app.state, "startup_error", None) or city_visibility.message or getattr(app.state, "city_startup_error", None) or "City visibility data is unavailable.",
        })
    return details


@app.get("/api/v1/eclipse/catalog/{event_id}/cities")
def eclipse_catalog_cities(
    event_id: str,
    search: str = Query(default="", max_length=160),
    offset: int = Query(default=0, ge=0, le=100000),
    limit: int = Query(default=250, ge=1, le=10000),
):
    source_event = catalog.get_event_source(event_id)
    if source_event is None:
        kind = "solar" if event_id.startswith("solar-") else "lunar" if event_id.startswith("lunar-") else None
        if kind is None:
            raise HTTPException(status_code=404, detail="Unknown eclipse catalogue event id.")
        available, message = catalog.status(kind)
        if not available:
            raise HTTPException(status_code=503, detail=message)
        raise HTTPException(status_code=404, detail="Eclipse catalogue event not found.")
    if not city_visibility.available:
        raise HTTPException(
            status_code=503,
            detail=city_visibility.message or "CountryPoints.csv is not loaded by the original astronomy engine.",
        )
    try:
        return city_visibility.list_cities(
            event_id=event_id,
            kind=source_event["kind"],
            jd_tt=source_event["jd_tt"],
            search=search,
            offset=offset,
            limit=limit,
        )
    except CityVisibilityUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"City visibility calculation failed: {exc}") from exc


# In the single-container deployment, FastAPI also serves the built React app.
# API/health/docs routes above take precedence over this static mount.
if STATIC_DIR.is_dir() and (STATIC_DIR / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="frontend")
