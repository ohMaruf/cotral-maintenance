from datetime import UTC, datetime

import pytest

from cotral_maintenance import google_usage
from cotral_maintenance.caches import BudgetExhausted, UsageLedger, key_id
from cotral_maintenance.errors import ConfigError


def test_only_billed_methods_of_the_pipeline_apis_count():
    assert google_usage.billed_api("street-view-image-backend.googleapis.com", "google.maps.StreetViewImage.GetImage") == "static"
    assert google_usage.billed_api("street-view-image-backend.googleapis.com", "google.maps.StreetViewImage.GetMetadata") is None
    assert google_usage.billed_api("tile.googleapis.com", "google.maps.tile.v1.StreetViewTiles.GetTile") == "tiles"
    assert google_usage.billed_api("tile.googleapis.com", "google.maps.tile.v1.CreateSession") is None
    assert google_usage.billed_api("street-view-image-backend.googleapis.com", "google.maps.StreetView.Http") == "static"
    assert google_usage.billed_api("street-view-image-backend.googleapis.com", "google.maps.StreetViewMetadata.Http") is None
    assert google_usage.billed_api("tile.googleapis.com", "maps_api.tas.StreetviewService.GetTileMedia") == "tiles"
    assert google_usage.billed_api("tile.googleapis.com", "maps_api.tas.StreetviewService.GetMetadata") is None
    assert google_usage.billed_api("tile.googleapis.com", "maps_api.tas.BootstrapService.Bootstrap") is None
    assert google_usage.billed_api("places.googleapis.com", "google.maps.places.v1.Places.SearchNearby") == "places"
    assert google_usage.billed_api("geocoding-backend.googleapis.com", "Geocode") is None


def test_the_month_starts_at_midnight_pacific():
    start = google_usage.month_start(datetime(2026, 12, 1, 5, tzinfo=UTC))
    assert (start.month, start.day, start.hour) == (11, 1, 0)
    assert google_usage.month_start(datetime(2026, 12, 10, tzinfo=UTC)).astimezone(UTC) == datetime(2026, 12, 1, 8, tzinfo=UTC)


def test_requests_made_elsewhere_count_against_the_cap(tmp_path):
    ledger = UsageLedger(tmp_path / "u.sqlite", {"static": 100})
    k = key_id("secret")
    ledger.record(k, "static", 30)
    assert ledger.account_for(k, {"static": 80, "tiles": 5}) == {"static": 50, "tiles": 5}
    assert ledger.used(k)["static"] == 80
    ledger.record(k, "static", 4)
    assert ledger.used(k)["static"] == 84
    with pytest.raises(BudgetExhausted):
        ledger.reserve(k, {"static": 17})
    assert ledger.account_for(k, {"static": 10}) == {"static": 0}


class FakeSession:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append(dict(params))
        page = self.pages[len(self.calls) - 1]

        class R:
            status_code = 200

            def json(self):
                return page
        return R()


def series(service, method, *counts):
    return {"resource": {"labels": {"service": service, "method": method}},
            "points": [{"value": {"int64Value": str(c)}} for c in counts]}


def test_fetch_sums_every_page_by_api(monkeypatch, tmp_path):
    session = FakeSession([
        {"timeSeries": [series("street-view-image-backend.googleapis.com", "GetImage", 40, 2),
                        series("street-view-image-backend.googleapis.com", "GetMetadata", 900)],
         "nextPageToken": "p2"},
        {"timeSeries": [series("tile.googleapis.com", "GetTile", 700),
                        series("places.googleapis.com", "SearchNearby", 3)]}])
    monkeypatch.setenv(google_usage.CREDENTIALS_ENV, str(tmp_path / "sa.json"))
    monkeypatch.setattr(google_usage, "_session", lambda path: (session, "maps-project"))
    usage = google_usage.fetch(datetime(2026, 12, 10, 12, tzinfo=UTC))
    assert usage.used == {"places": 3, "static": 42, "tiles": 700}
    assert usage.project == "maps-project"
    assert session.calls[0]["interval.startTime"] == "2026-12-01T08:00:00Z"
    assert session.calls[1]["pageToken"] == "p2"


def test_fetch_needs_credentials(monkeypatch):
    monkeypatch.delenv(google_usage.CREDENTIALS_ENV, raising=False)
    with pytest.raises(ConfigError):
        google_usage.fetch()
