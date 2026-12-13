import pytest

from cotral_maintenance.browser.lookup import parse_search, search_body
from cotral_maintenance.errors import ApiError, NoImageryError

PANO = "hhLzRL9nCkAWn0twrVytZA"


def response(lat: float = 41.4542087725708, lon: float = 12.622888417722276, date=(2025, 8)) -> list:
    return [[0], [[1], [2, PANO], [2, 2, [8192, 16384], [], [512, 512]], [None, None, [["1 Via Santa Teresa", "it"]]],
                  [[[["© 2026 Google"]]]],
                  [[[1], [[None, None, lat, lon], [33.6, None, 81.6], [143.3, 89.8, 0.8], None, "IT"]]],
                  [3, 4, 1, None, None, [None, None, "launch", [6]], None, list(date) if date else None]]]


def test_a_found_panorama_has_its_id_position_month_and_google_copyright():
    m = parse_search(response(), 41.4542596259, 12.6229963962, 15)

    assert (m.pano_id, m.date, m.copyright) == (PANO, "2025-08", "© 2026 Google")
    assert (m.lat, m.lon) == (41.4542087725708, 12.622888417722276)
    assert m.is_google


def test_no_images_is_no_imagery():
    with pytest.raises(NoImageryError):
        parse_search([[5, "generic", "Search returned no images."]], 41.0, 12.0, 15)


def test_a_panorama_beyond_the_radius_is_no_imagery():
    with pytest.raises(NoImageryError):
        parse_search(response(lat=41.4545), 41.4542596259, 12.6229963962, 15)


def test_an_undated_panorama_has_no_date():
    assert parse_search(response(date=None), 41.4542596259, 12.6229963962, 15).date is None


def test_other_errors_are_api_errors():
    with pytest.raises(ApiError):
        parse_search([[3, "invalid"]], 41.0, 12.0, 15)


def test_the_search_asks_for_official_panoramas_around_the_point():
    body = search_body(41.45, 12.62, 15)

    assert body[1] == [[None, None, 41.45, 12.62], 15.0]
    assert body[2][8] == [2]
