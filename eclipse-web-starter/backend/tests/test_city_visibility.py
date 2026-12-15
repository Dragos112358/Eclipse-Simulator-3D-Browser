from __future__ import annotations

import csv
import hashlib
from pathlib import Path
from types import SimpleNamespace

from app.city_visibility import CityVisibilityService


ROOT = Path(__file__).resolve().parents[2]
COUNTRY_POINTS = ROOT / "backend" / "original" / "Content" / "Encoder" / "CountryPoints.csv"
EXPECTED_COUNTRY_POINTS_BLOB = "2ad8fa276b3c6243bc8c08e4afee435f4a393528"


def test_country_points_is_the_pinned_original_dataset():
    data = COUNTRY_POINTS.read_bytes()
    git_blob_sha = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
    assert git_blob_sha == EXPECTED_COUNTRY_POINTS_BLOB
    with COUNTRY_POINTS.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 8133
    assert set(rows[0]) == {"Country", "City", "Latitude", "Longitude", "Elevation_m"}
    assert rows[0]["Country"] == "Andorra"
    assert rows[-1]["Country"] == "Zimbabwe"


def test_city_visibility_service_uses_original_city_index_and_search():
    points = [
        {"name": "Zaragoza", "country": "Spain", "lat": 41.6488, "lon": -0.8891, "alt": 243.0},
        {"name": "Madrid", "country": "Spain", "lat": 40.4168, "lon": -3.7038, "alt": 667.0},
        {"name": "Lisbon", "country": "Portugal", "lat": 38.7223, "lon": -9.1393, "alt": 20.0},
    ]

    def load_points(_filename: str) -> None:
        fake_module.cities_db = points
        fake_module.cities_ecef = [object(), object(), object()]
        fake_module.cities_up = [object(), object(), object()]

    def solve_solar(_jd_tt: float):
        return [
            {"city_idx": 1, "mag": 0.41, "offset_min": 3.2, "utc_hour": 10.25, "flags": 0},
            {"city_idx": 0, "mag": 1.02, "offset_min": -1.5, "utc_hour": 10.18, "flags": 2},
        ]

    fake_module = SimpleNamespace(
        cities_db=[], cities_ecef=None, cities_up=None,
        init_cities_cache=load_points,
        solve_cities_for_eclipse=solve_solar,
        solve_cities_for_lunar_eclipse=lambda _jd_tt: [],
    )
    service = CityVisibilityService()
    service.initialize(fake_module, COUNTRY_POINTS)

    assert service.available is True
    assert service.point_count == 3
    assert service.country_count == 2

    page = service.list_cities(event_id="solar-10", kind="solar", jd_tt=2461264.5, limit=1)
    assert page["total"] == 2
    assert page["has_more"] is True
    assert page["cities"][0]["city"] == "Madrid"
    assert page["cities"][0]["total"] is False

    searched = service.list_cities(
        event_id="solar-10", kind="solar", jd_tt=2461264.5, search="zaragoza", limit=10
    )
    assert searched["filtered_total"] == 1
    assert searched["cities"][0]["city"] == "Zaragoza"
    assert searched["cities"][0]["max_utc_hour"] == 10.18
