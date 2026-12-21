import logging
import re
import time
from pathlib import Path

import requests

from .dataset import Source, sha256_file
from .osm_store import (NoStopPoint, OsmStore, Road, StopFeature, bus_road, point_no_stop, road_no_stop,
                        stop_kind)
from .provenance import utc_now
from .stops import load_stops

BUILD_VERSION = 3
REGION_MARGIN_DEG = 0.05
BATCH = 20_000
TAG_KEYS = ("highway", "public_transport", "amenity", "railway", "barrier")

logger = logging.getLogger(__name__)


def network_region(stops_file: Path) -> tuple[float, float, float, float]:
    stops = [s for s in load_stops(stops_file) if re.fullmatch(r"f\d+", s.stop_id)]
    lats, lons = [s.lat for s in stops], [s.lon for s in stops]
    m = REGION_MARGIN_DEG
    return min(lats) - m, min(lons) - m, max(lats) + m, max(lons) + m


def inside(lat: float, lon: float, region) -> bool:
    south, west, north, east = region
    return south <= lat <= north and west <= lon <= east


def stop_feature(osm_id: str, kind: str, lat: float, lon: float, tags: dict[str, str]) -> StopFeature:
    return StopFeature(osm_id=osm_id, kind=kind, lat=lat, lon=lon, ref=tags.get("ref", ""),
                       name=tags.get("name", ""), operator=tags.get("operator", ""), tags=tags)


def read_extract(path: Path, store: OsmStore, region) -> tuple[int, int]:
    roads: list[Road] = []
    stops: list[StopFeature] = []
    points: list[NoStopPoint] = []
    n_roads = n_stops = 0
    import osmium

    processor = (osmium.FileProcessor(path).with_locations()
                 .with_areas(osmium.filter.KeyFilter(*TAG_KEYS))
                 .with_filter(osmium.filter.KeyFilter(*TAG_KEYS)))
    for obj in processor:
        tags = dict(obj.tags)
        if obj.is_node():
            kind = stop_kind(tags)
            if kind and inside(obj.location.lat, obj.location.lon, region):
                stops.append(stop_feature(f"n{obj.id}", kind, obj.location.lat, obj.location.lon, tags))
            reason = point_no_stop(tags)
            if reason and inside(obj.location.lat, obj.location.lon, region):
                points.append(NoStopPoint(obj.id, reason, obj.location.lat, obj.location.lon))
        elif obj.is_way():
            nodes = [(n.ref, n.lat, n.lon) for n in obj.nodes if n.location.valid()]
            if len(nodes) < 2 or not any(inside(lat, lon, region) for _, lat, lon in nodes):
                continue
            road = bus_road(tags)
            if road:
                highway, oneway = road
                roads.append(Road(way_id=obj.id, highway=highway, name=tags.get("name", ""), oneway=oneway,
                                  node_ids=tuple(n[0] for n in nodes),
                                  coords=tuple((lat, lon) for _, lat, lon in nodes), no_stop=road_no_stop(tags)))
            kind = stop_kind(tags)
            if kind:
                ring = nodes[:-1] if nodes[0][0] == nodes[-1][0] else nodes
                lat = sum(n[1] for n in ring) / len(ring)
                lon = sum(n[2] for n in ring) / len(ring)
                stops.append(stop_feature(f"w{obj.id}", kind, lat, lon, tags))
        elif obj.is_area() and not obj.from_way():
            kind = stop_kind(tags)
            ring = [(n.lat, n.lon) for outer in obj.outer_rings() for n in outer if n.location.valid()]
            if kind and ring:
                lat = sum(p[0] for p in ring) / len(ring)
                lon = sum(p[1] for p in ring) / len(ring)
                if inside(lat, lon, region):
                    stops.append(stop_feature(f"r{obj.orig_id()}", kind, lat, lon, tags))
        if len(roads) >= BATCH:
            n_roads += store.add_roads(roads)
            roads.clear()
    n_roads += store.add_roads(roads)
    n_stops += store.add_stops(stops)
    store.add_no_stop_points(points)
    return n_roads, n_stops


def download(sources: list[Source]) -> list[dict]:
    out = []
    for source in sources:
        if not source.url:
            raise ValueError(f"{source.file} has no url")
        tmp = source.path.with_name(source.path.name + ".part")
        source.path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Downloading %s", source.url)
        with requests.get(source.url, stream=True, timeout=60) as r:
            r.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        tmp.replace(source.path)
        out.append({"file": source.file, "sha256": sha256_file(source.path), "retrieved": utc_now()[:10]})
    return out


def build(sources: list[Source], store_path: Path, stops_file: Path) -> dict:
    import osmium  # noqa: F401  (the "osm" extra; checked before the store is emptied)

    if not sources:
        raise ValueError("the dataset has no osm source")
    bad = {s.file: state for s in sources if (state := s.state()) != "ok"}
    if bad:
        raise ValueError(f"OSM extracts not usable: {bad} (`cotral inputs fetch`; Git LFS pointers need `git lfs pull`)")
    extracts = [s.path for s in sources]
    region = network_region(stops_file)
    partial = store_path.with_name(store_path.name + ".partial")
    store = OsmStore(partial)
    store.create()
    totals = {"roads": 0, "stops": 0}
    for path in extracts:
        start = time.monotonic()
        n_roads, n_stops = read_extract(path, store, region)
        totals["roads"] += n_roads
        totals["stops"] += n_stops
        logger.info("%s: %d roads, %d stop-like objects in %.0f s", path.name, n_roads, n_stops,
                    time.monotonic() - start)
    store.set_meta({
        "built_at": utc_now(), "build_version": str(BUILD_VERSION), "region": ",".join(f"{v:.4f}" for v in region),
        "extracts": ",".join(p.name for p in extracts),
        "extracts_sha256": ",".join(s.sha256 for s in sources),
    })
    partial.replace(store_path)
    return totals
