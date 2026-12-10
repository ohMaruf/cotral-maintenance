import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from .errors import ConfigError
from .settings import ROOT

CREDENTIALS_ENV = "GOOGLE_USAGE_CREDENTIALS"
PROJECT_ENV = "GOOGLE_USAGE_PROJECT"
SCOPE = "https://www.googleapis.com/auth/monitoring.read"
METRIC = "serviceruntime.googleapis.com/api/request_count"
BILLING_TZ = ZoneInfo("America/Los_Angeles")
SERVICES = {"street-view-image-backend.googleapis.com": "static", "tile.googleapis.com": "tiles",
            "places.googleapis.com": "places"}
FREE_METHOD_WORDS = ("metadata", "session", "bootstrap")


@dataclass(frozen=True)
class GoogleUsage:
    project: str
    since: datetime
    used: dict[str, int]
    methods: dict[tuple[str, str], int]


def configured() -> bool:
    return bool(os.environ.get(CREDENTIALS_ENV))


def billed_api(service: str, method: str) -> str | None:
    api = SERVICES.get(service)
    if api is None or any(word in method.lower() for word in FREE_METHOD_WORDS):
        return None
    return api


def month_start(now: datetime) -> datetime:
    local = now.astimezone(BILLING_TZ)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _session(path: Path) -> tuple[requests.Session, str]:
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    if not path.is_file():
        raise ConfigError(f"{CREDENTIALS_ENV}: no service account file at {path}")
    credentials = service_account.Credentials.from_service_account_file(str(path), scopes=[SCOPE])
    project = os.environ.get(PROJECT_ENV) or credentials.project_id
    if not project:
        raise ConfigError(f"no Google Cloud project: set {PROJECT_ENV}")
    return AuthorizedSession(credentials), project


def fetch(now: datetime | None = None) -> GoogleUsage:
    if not configured():
        raise ConfigError(f"{CREDENTIALS_ENV} is not set: the path of a service account JSON with the Monitoring "
                          f"Viewer role on the Maps project (or pass --local-usage to trust this machine's count)")
    path = Path(os.environ[CREDENTIALS_ENV]).expanduser()
    session, project = _session(path if path.is_absolute() else ROOT / path)
    end = (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    start = month_start(end).astimezone(UTC)
    params = {"filter": f'metric.type="{METRIC}" AND resource.type="consumed_api"',
              "interval.startTime": start.isoformat().replace("+00:00", "Z"),
              "interval.endTime": end.isoformat().replace("+00:00", "Z"),
              "aggregation.alignmentPeriod": f"{max(int((end - start).total_seconds()), 60)}s",
              "aggregation.perSeriesAligner": "ALIGN_SUM",
              "aggregation.crossSeriesReducer": "REDUCE_SUM",
              "aggregation.groupByFields": ["resource.label.service", "resource.label.method"]}
    methods: dict[tuple[str, str], int] = {}
    url = f"https://monitoring.googleapis.com/v3/projects/{project}/timeSeries"
    while True:
        r = session.get(url, params=params, timeout=30)
        if r.status_code != 200:
            raise ConfigError(f"Cloud Monitoring answered {r.status_code}: {r.text[:500]}")
        body = r.json()
        for series in body.get("timeSeries", []):
            labels = series.get("resource", {}).get("labels", {})
            key = (labels.get("service", ""), labels.get("method", ""))
            methods[key] = methods.get(key, 0) + sum(int(p["value"].get("int64Value", 0))
                                                     for p in series.get("points", []))
        if not body.get("nextPageToken"):
            break
        params["pageToken"] = body["nextPageToken"]
    used = {api: 0 for api in sorted(set(SERVICES.values()))}
    for (service, method), n in methods.items():
        api = billed_api(service, method)
        if api:
            used[api] += n
    return GoogleUsage(project, start, used, methods)
