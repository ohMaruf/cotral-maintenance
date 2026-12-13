import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import { LucideChevronRight } from '@lucide/angular';
import { Exploration, LatLon } from '../../core/api/api.types';
import { GeoMap } from '../../shared/geo-map/geo-map';
import { OSM_LEGEND, loadShowFeatures, saveShowFeatures } from '../../shared/geo-map/osm-features';
import {
  PIN_LETTERS,
  buildExploreLayers,
  exploreBounds,
  photoIndexOfLayer,
} from './explore-layers';

const LEGEND = (
  [
    ['gtfs', 'GTFS'],
    ['places', 'Places'],
    ['verified', 'Verified'],
    ['estimate', 'Submitted position'],
  ] as const
).map(([kind, label]) => ({ kind, label, letter: PIN_LETTERS[kind] }));

const CANDIDATE_LEGEND = [
  { status: 'spotted', label: 'spotted' },
  { status: 'awaiting_checklist', label: 'awaiting checklist' },
  { status: 'confirmed', label: 'confirmed' },
  { status: 'rejected', label: 'rejected' },
];

const FEATURES_KEY = 'explore.osmFeatures';

export function sameBounds(a: LatLon[] | null, b: LatLon[] | null): boolean {
  if (a === null || b === null) return a === b;
  return a.length === b.length && a.every((p, i) => p[0] === b[i][0] && p[1] === b[i][1]);
}

@Component({
  selector: 'app-map-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [GeoMap, LucideChevronRight],
  templateUrl: './map-panel.html',
  styleUrl: './map-panel.scss',
})
export class MapPanel {
  readonly run = input.required<Exploration>();
  readonly photosUsed = input(0);
  readonly highlight = input<number[]>([]);

  readonly photoClick = output<number>();

  protected readonly legend = LEGEND;
  protected readonly candidateLegend = CANDIDATE_LEGEND;
  protected readonly osmLegend = OSM_LEGEND;
  protected readonly showFeatures = signal(loadShowFeatures(FEATURES_KEY));

  protected readonly layers = computed(() =>
    buildExploreLayers(this.run(), {
      photosUsed: this.photosUsed(),
      currentPhotos: this.highlight(),
      showOsmFeatures: this.showFeatures(),
    }),
  );
  protected readonly bounds = computed(() => exploreBounds(this.run()), { equal: sameBounds });

  protected toggleFeatures(): void {
    this.showFeatures.update((v) => !v);
    saveShowFeatures(FEATURES_KEY, this.showFeatures());
  }

  protected onLayerClick(id: string): void {
    const index = photoIndexOfLayer(id);
    if (index !== null) this.photoClick.emit(index);
  }
}
