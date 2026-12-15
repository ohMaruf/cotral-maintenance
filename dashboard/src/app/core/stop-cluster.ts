import Supercluster, {
  AnyProps,
  ClusterFeature as ScCluster,
  PointFeature as ScPoint,
} from 'supercluster';
import { MapStop } from './stop-state';

export interface StopProps {
  id: string;
  name: string;
}

export type StopIndex = Supercluster<StopProps>;
export type ClusterFeature = ScCluster<AnyProps>;
export type PointFeature = ScPoint<StopProps>;
export type ViewFeature = ClusterFeature | PointFeature;

export const CLUSTER_MAX_ZOOM = 16;
export type Bounds = [west: number, south: number, east: number, north: number];

export function buildIndex(stops: readonly MapStop[]): StopIndex {
  const index = new Supercluster<StopProps>({
    radius: 64,
    maxZoom: CLUSTER_MAX_ZOOM,
    minPoints: 2,
  });
  index.load(
    stops.map((s) => ({
      type: 'Feature' as const,
      properties: { id: s.id, name: s.name },
      geometry: { type: 'Point' as const, coordinates: [s.lon, s.lat] },
    })),
  );
  return index;
}

export function paddedBounds(bounds: Bounds, pad = 0.2): Bounds {
  const [w, s, e, n] = bounds;
  const dx = (e - w) * pad;
  const dy = (n - s) * pad;
  return [
    Math.max(-180, w - dx),
    Math.max(-85, s - dy),
    Math.min(180, e + dx),
    Math.min(85, n + dy),
  ];
}

export function viewportFeatures(
  index: StopIndex,
  bounds: Bounds,
  zoom: number,
  pad = 0.2,
): ViewFeature[] {
  return index.getClusters(paddedBounds(bounds, pad), Math.max(0, Math.min(20, Math.round(zoom))));
}

export function isCluster(feature: ViewFeature): feature is ClusterFeature {
  return (feature.properties as { cluster?: boolean }).cluster === true;
}

export function clusterId(feature: ClusterFeature): number {
  return feature.properties.cluster_id;
}

export function expansionZoom(index: StopIndex, feature: ClusterFeature, max = 19): number {
  return Math.min(index.getClusterExpansionZoom(clusterId(feature)), max);
}

export function clusterSize(count: number): number {
  return Math.round(20 + Math.min(14, Math.log10(count) * 6));
}

export function clusterLabel(count: number): string {
  return count >= 10000
    ? `${Math.round(count / 1000)}k`
    : count >= 1000
      ? `${(count / 1000).toFixed(1)}k`
      : String(count);
}
