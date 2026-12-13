import json
import math
from typing import Self

from ..errors import ApiError, NoImageryError
from ..models import PanoMetadata
from ..transport import build_session, parse_json, send

SEARCH_URL = ("https://maps.googleapis.com/$rpc/google.internal.maps.mapsjs.v1.MapsJsInternalService/"
              "SingleImageSearch")
HEADERS = {"Content-Type": "application/json+protobuf", "Origin": "https://www.google.com",
           "Referer": "https://www.google.com/"}
NO_IMAGES = 5
EARTH_M = 6371008.8


def search_body(lat: float, lon: float, radius_m: float) -> list:
    return [["apiv3", None, None, None, "IT"], [[None, None, lat, lon], float(radius_m)],
            [None, ["it", "it"], None, None, None, None, None, None, [2], None, [[[2, True, 2]]]],
            [[1, 2, 3, 4, 6, 8, 12], None, None, None, [], []]]


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return EARTH_M * math.hypot(dlat, dlon)


def parse_search(data: list, lat: float, lon: float, radius_m: float) -> PanoMetadata:
    code = data[0][0] if data and data[0] else None
    if code == NO_IMAGES:
        raise NoImageryError(f"No panorama within {radius_m:.0f} m of {lat},{lon}")
    if code != 0:
        raise ApiError("WEBSITE_SEARCH", json.dumps(data[0])[:200])
    msg = data[1]
    pano_lat, pano_lon = msg[5][0][1][0][2], msg[5][0][1][0][3]
    if _distance_m(lat, lon, pano_lat, pano_lon) > radius_m + 1.0:
        raise NoImageryError(f"No panorama within {radius_m:.0f} m of {lat},{lon}")
    date = msg[6][7] if len(msg) > 6 and msg[6] and len(msg[6]) > 7 and msg[6][7] else None
    copyright_ = msg[4][0][0][0][0] if msg[4] else ""
    return PanoMetadata(
        pano_id=msg[1][1],
        lat=pano_lat,
        lon=pano_lon,
        date=f"{date[0]:04d}-{date[1]:02d}" if date else None,
        copyright=copyright_,
    )


class WebsitePanoLookup:
    def __init__(self, timeout_s: float = 20.0) -> None:
        self._timeout_s = timeout_s
        self._session = build_session()
        self._session.headers.update(HEADERS)
        self.requests = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._session.close()

    def get_metadata(self, lat: float, lon: float, radius_m: float) -> PanoMetadata:
        self.requests += 1
        response = send(self._session, "POST", SEARCH_URL, self._timeout_s,
                        data=json.dumps(search_body(lat, lon, radius_m)))
        return parse_search(parse_json(response), lat, lon, radius_m)
