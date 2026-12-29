from __future__ import annotations

from pathlib import Path

from app.catalog import (
    EclipseCatalog,
    calendar_to_jd,
    delta_t_lunar_seconds,
    delta_t_solar_seconds,
    julian_to_calendar,
    parse_lunar_line,
    parse_solar_line,
)


def _solar_line(year: int = 2026, month: int = 8, day: int = 12, saros: int = 126) -> str:
    parts = ["0"] * 47
    parts[0] = f"{year}-Aug-{day:02d}"
    parts[6] = str(saros)
    jd_tt = calendar_to_jd(year, month, day, 17.0) + delta_t_solar_seconds(year, month) / 86400.0
    parts[10] = f"{jd_tt:.9f}"
    # A simple total-eclipse geometry with a central axis close to the equator.
    parts[11:15] = ["0", "0", "0", "0"]
    parts[15:19] = ["0.1", "0", "0", "0"]
    parts[23:27] = ["0", "0", "0", "0"]
    parts[27:31] = ["0", "0", "0", "0"]
    parts[31:35] = ["0.5", "0", "0", "0"]
    parts[35:39] = ["-0.1", "0", "0", "0"]
    parts[43:47] = ["0", "0", "0", "0"]
    return " ".join(parts)


def _lunar_line(year: int = 2026, month: int = 8, day: int = 28, type_number: int = 4, saros: int = 128) -> str:
    parts = ["0"] * 22
    parts[0] = f"{year}-Aug-{day:02d}"
    parts[1] = "18:12:34.000"
    parts[2] = "T"
    parts[3] = str(type_number)
    parts[4] = "0.1234"
    parts[5] = "0.123"
    parts[6] = "1.234"
    parts[7] = "100"
    parts[8] = str(saros)
    parts[9] = "50"
    parts[10:19] = ["-", "-", "-", "-", "-", "-", "-", "-", "-"]
    parts[19] = "25.0"  # positive west longitude, as in the source catalogue
    parts[20] = "12.5"
    parts[21] = "0.0"
    return " ".join(parts)


def test_julian_date_round_trip_modern_calendar() -> None:
    jd = calendar_to_jd(2026, 8, 12, 17.25)
    year, month, day, hour = julian_to_calendar(jd)
    assert (year, month, day) == (2026, 8, 12)
    assert abs(hour - 17.25) < 1e-7


def test_solar_parser_uses_original_besselian_columns() -> None:
    event = parse_solar_line(_solar_line(), 17)
    assert event is not None
    assert event["id"] == "solar-17"
    assert (event["year"], event["month"], event["day"]) == (2026, 8, 12)
    assert event["eclipse_type"] == "total"
    assert event["coverage"] == 1.0
    assert event["saros"] == 126
    assert -90 <= event["latitude"] <= 90
    assert -180 <= event["longitude"] <= 180


def test_lunar_parser_keeps_pmag_umag_and_saros_fields() -> None:
    line = _lunar_line()
    event = parse_lunar_line(line, 22)
    assert event is not None
    assert event["id"] == "lunar-22"
    assert event["type_number"] == 4
    assert event["eclipse_type"] == "Umbral Total"
    assert event["magnitude_label"] == "Umag"
    assert event["magnitude"] == event["umag"] == 1.234
    assert event["saros"] == 128
    assert event["latitude"] == 12.5
    assert -180 <= event["longitude"] <= 180


def test_catalog_filters_sorts_and_paginates(tmp_path: Path) -> None:
    solar_file = tmp_path / "Eclipse_de_soare.txt"
    lunar_file = tmp_path / "Eclipse_de_luna.txt"
    solar_file.write_text(_solar_line(2026, 8, 12, 126) + "\n" + _solar_line(2027, 8, 2, 127) + "\n", encoding="utf-8")
    lunar_file.write_text(_lunar_line(2026, 8, 28, 4, 128) + "\n", encoding="utf-8")

    catalog = EclipseCatalog(tmp_path)
    solar = catalog.list_events(
        kind="solar", min_year=2026, max_year=2027, sort="date_desc", types={"total"},
        saros=None, offset=0, limit=1, location="all", latitude=None, longitude=None,
        elevation_m=0, country=None,
    )
    assert solar["catalog_available"] is True
    assert solar["total"] == 2
    assert solar["has_more"] is True
    assert solar["events"][0]["year"] == 2027

    lunar = catalog.list_events(
        kind="lunar", min_year=2026, max_year=2026, sort="magnitude_desc", types={"umbral_total"},
        saros=128, offset=0, limit=50, location="all", latitude=None, longitude=None,
        elevation_m=0, country=None,
    )
    assert lunar["total"] == 1
    assert lunar["events"][0]["saros"] == 128


def test_catalog_reports_missing_original_data_without_fake_rows(tmp_path: Path) -> None:
    response = EclipseCatalog(tmp_path).list_events(
        kind="solar", min_year=-13000, max_year=17000, sort="date_asc", types={"total"},
        saros=None, offset=0, limit=50, location="all", latitude=None, longitude=None,
        elevation_m=0, country=None,
    )
    assert response["catalog_available"] is False
    assert response["events"] == []
    assert "fetch-upstream-catalogs.sh" in response["message"]

# DELTA_T_IERS_CATALOG_TESTS_V1
class _FakeCatalogSkyfieldTime:
    delta_t = 69.1710


class _FakeCatalogTimescale:
    def tt_jd(self, jd_tt: float):
        return _FakeCatalogSkyfieldTime()


def test_solar_catalogue_uses_iers_delta_t_when_timescale_is_available() -> None:
    event = parse_solar_line(_solar_line(), 17, timescale=_FakeCatalogTimescale())
    assert event is not None
    assert abs(event["delta_t_seconds"] - 69.1710) < 1e-9
    assert event["delta_t_details_seconds"] == event["delta_t_seconds"]
    assert event["delta_t_source"].startswith("IERS")


def test_lunar_catalogue_uses_iers_delta_t_when_timescale_is_available() -> None:
    event = parse_lunar_line(_lunar_line(), 22, timescale=_FakeCatalogTimescale())
    assert event is not None
    assert abs(event["delta_t_seconds"] - 69.1710) < 1e-9
    assert event["delta_t_details_seconds"] == event["delta_t_seconds"]
    assert event["delta_t_source"].startswith("IERS")
