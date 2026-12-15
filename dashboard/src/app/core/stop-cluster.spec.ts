import {
  CLUSTER_MAX_ZOOM,
  buildIndex,
  clusterLabel,
  clusterSize,
  expansionZoom,
  isCluster,
  paddedBounds,
  viewportFeatures,
} from './stop-cluster';
import { MapStop } from './stop-state';

const stops: MapStop[] = Array.from({ length: 2000 }, (_, i) => ({
  id: `s${i}`,
  name: `Stop ${i}`,
  lat: 41.3 + (i % 50) * 0.004,
  lon: 12.7 + Math.floor(i / 50) * 0.004,
  state: 'unexplored' as const,
}));

describe('stop clusters', () => {
  const index = buildIndex(stops);

  it('groups many stops at a low zoom and keeps the total', () => {
    const features = viewportFeatures(index, [12.0, 41.0, 13.5, 41.8], 8);
    const total = features.reduce((n, f) => n + (isCluster(f) ? f.properties.point_count : 1), 0);
    expect(features.length).toBeLessThan(100);
    expect(total).toBe(stops.length);
  });

  it('returns single stops when zoomed in past the cluster zoom', () => {
    const features = viewportFeatures(index, [12.7, 41.3, 12.71, 41.31], CLUSTER_MAX_ZOOM + 1);
    expect(features.length).toBeGreaterThan(0);
    expect(features.every((f) => !isCluster(f))).toBe(true);
  });

  it('only returns what is in the padded viewport', () => {
    const small = viewportFeatures(index, [12.7, 41.3, 12.72, 41.32], 14, 0);
    const all = viewportFeatures(index, [12.0, 41.0, 13.5, 41.8], 14, 0);
    expect(small.length).toBeLessThan(all.length);
    expect(small.length).toBeGreaterThan(0);
  });

  it('pads the bounds by a fraction of their size', () => {
    expect(paddedBounds([10, 40, 12, 42], 0.2)).toEqual([9.6, 39.6, 12.4, 42.4]);
  });

  it('expands a cluster to a deeper zoom', () => {
    const cluster = viewportFeatures(index, [12.0, 41.0, 13.5, 41.8], 8).find(isCluster)!;
    expect(expansionZoom(index, cluster)).toBeGreaterThan(8);
  });

  it('sizes and labels clusters', () => {
    expect(clusterSize(1000)).toBeGreaterThan(clusterSize(2));
    expect(clusterLabel(12)).toBe('12');
    expect(clusterLabel(1500)).toBe('1.5k');
    expect(clusterLabel(13000)).toBe('13k');
  });
});
