import {
  ApplicationRef,
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  EnvironmentInjector,
  afterNextRender,
  computed,
  createComponent,
  effect,
  inject,
  untracked,
  viewChild,
} from '@angular/core';
import * as L from 'leaflet';
import { DashboardStore } from '../../core/dashboard.store';
import {
  Bounds,
  StopIndex,
  buildIndex,
  clusterLabel,
  clusterSize,
  expansionZoom,
  isCluster,
  viewportFeatures,
} from '../../core/stop-cluster';
import { MapStop, sameMapStops } from '../../core/stop-state';
import { StopPopup } from './stop-popup';

function color(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888';
}

type StopOptions = L.CircleMarkerOptions & { stopId?: string };

@Component({
  selector: 'app-stop-map',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section aria-label="Map of stops">
      <div #host class="map"></div>
      <ul class="legend" aria-label="Legend">
        <li><i class="ring"></i>running, 500 m ring</li>
        <li><i class="dot queued"></i>queued</li>
        <li><i class="dot found"></i>found</li>
        <li><i class="dot not_found"></i>not found</li>
        <li><i class="dot no_imagery"></i>no imagery</li>
        <li><i class="dot error"></i>error</li>
        <li><i class="dot hollow"></i>failed or cancelled</li>
        <li><i class="dot grey"></i>not explored</li>
        <li><i class="dot cl"></i>group of stops, click to zoom</li>
      </ul>
    </section>
  `,
  styles: `
    section {
      position: relative;
      isolation: isolate;
      border: 1px solid var(--line);
      border-radius: var(--radius-lg);
      overflow: hidden;
      flex: 1 0 340px;
      display: flex;
      flex-direction: column;
      background: var(--surface);
    }
    .map {
      flex: 1;
      min-height: 340px;
    }
    .legend {
      position: absolute;
      z-index: 500;
      left: 8px;
      bottom: 8px;
      display: flex;
      flex-wrap: wrap;
      gap: 4px 12px;
      padding: 4px 8px;
      border: 1px solid var(--line);
      border-radius: var(--radius);
      background: var(--surface);
      font-size: 12px;
      max-width: calc(100% - 16px);
    }
    li {
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }
    i {
      display: inline-block;
      width: 10px;
      height: 10px;
      border-radius: 50%;
    }
    .ring {
      border: 2px dashed var(--accent);
      width: 12px;
      height: 12px;
    }
    .queued {
      background: var(--accent);
      width: 7px;
      height: 7px;
    }
    .found {
      background: var(--found);
    }
    .not_found {
      background: var(--notfound);
    }
    .no_imagery {
      background: var(--noimagery);
    }
    .error {
      background: var(--error);
    }
    .grey {
      background: var(--ink-3);
      opacity: 0.6;
      width: 6px;
      height: 6px;
    }
    .hollow {
      background: transparent;
      border: 2px solid var(--error);
      width: 10px;
      height: 10px;
    }
    .cl {
      border: 2px solid var(--ink-3);
      background: var(--surface);
      width: 12px;
      height: 12px;
    }
  `,
})
export class StopMap {
  private readonly store = inject(DashboardStore);
  private readonly injector = inject(EnvironmentInjector);
  private readonly appRef = inject(ApplicationRef);
  private readonly host = viewChild.required<ElementRef<HTMLElement>>('host');
  private map: L.Map | null = null;
  private index: StopIndex | null = null;
  private frame = 0;
  private fitStage = 0;
  private popupCleanup: (() => void) | null = null;
  private readonly canvas = L.canvas({ padding: 0.4, tolerance: 3 });
  private readonly clusterLayer = L.layerGroup();
  private readonly marks = L.featureGroup();
  private readonly runningLayer = L.featureGroup();
  private readonly tip = L.tooltip({ direction: 'top', offset: [0, -6], opacity: 0.95 });

  private readonly unexplored = computed(
    () => this.store.mapStops().filter((s) => s.state === 'unexplored'),
    { equal: sameMapStops },
  );
  private readonly marked = computed(
    () => this.store.mapStops().filter((s) => s.state !== 'unexplored' && s.state !== 'running'),
    { equal: sameMapStops },
  );
  private readonly runningKey = computed(() =>
    this.store
      .running()
      .map((r) => `${r.stop_id}@${r.lat},${r.lon}`)
      .join('|'),
  );

  constructor() {
    afterNextRender(() => {
      const map = L.map(this.host().nativeElement, { zoomControl: true, attributionControl: true });
      this.map = map;
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors',
      }).addTo(map);
      this.clusterLayer.addTo(map);
      this.marks.addTo(map);
      this.runningLayer.addTo(map);
      map.setView([41.46, 12.9], 11);
      map.on('moveend', () => this.schedule());
      this.rebuildIndex();
      this.redrawMarks();
      this.redrawRunning();
    });
    effect(() => {
      this.unexplored();
      untracked(() => this.rebuildIndex());
    });
    effect(() => {
      this.marked();
      untracked(() => this.redrawMarks());
    });
    effect(() => {
      this.runningKey();
      untracked(() => this.redrawRunning());
    });
    inject(DestroyRef).onDestroy(() => {
      cancelAnimationFrame(this.frame);
      this.popupCleanup?.();
      this.map?.remove();
    });
  }

  private rebuildIndex(): void {
    if (!this.map) return;
    const stops = this.unexplored();
    this.index = stops.length > 0 ? buildIndex(stops) : null;
    this.fit();
    this.schedule();
  }

  private schedule(): void {
    if (this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.redrawClusters();
    });
  }

  private redrawClusters(): void {
    const map = this.map;
    if (!map) return;
    this.clusterLayer.clearLayers();
    const index = this.index;
    if (!index) return;
    const b = map.getBounds();
    const bounds: Bounds = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
    const grey = color('--ink-3');
    for (const feature of viewportFeatures(index, bounds, map.getZoom())) {
      const [lon, lat] = feature.geometry.coordinates;
      if (isCluster(feature)) {
        const count = feature.properties.point_count;
        const size = clusterSize(count);
        const el = document.createElement('div');
        el.className = 'stop-cluster';
        el.style.width = `${size}px`;
        el.style.height = `${size}px`;
        el.textContent = clusterLabel(count);
        const marker = L.marker([lat, lon], {
          icon: L.divIcon({ html: el, className: '', iconSize: [size, size] }),
          keyboard: false,
          zIndexOffset: 0,
        });
        marker.on('click', () => map.setView([lat, lon], expansionZoom(index, feature)));
        marker.addTo(this.clusterLayer);
      } else {
        const options: StopOptions = {
          radius: 3.5,
          weight: 0,
          fillColor: grey,
          fillOpacity: 0.6,
          renderer: this.canvas,
          bubblingMouseEvents: false,
          stopId: feature.properties.id,
        };
        const marker = L.circleMarker([lat, lon], options);
        this.bind(marker, feature.properties.id, feature.properties.name);
        marker.addTo(this.clusterLayer);
      }
    }
  }

  private bind(marker: L.Marker | L.CircleMarker, id: string, name: string): void {
    marker.on('mouseover', () => {
      const el = document.createElement('span');
      el.textContent = `${name} (${id})`;
      this.tip.setContent(el);
      this.tip.setLatLng(marker.getLatLng());
      this.map?.openTooltip(this.tip);
    });
    marker.on('mouseout', () => this.map?.closeTooltip(this.tip));
    marker.on('click', () => this.showPopup(id));
  }

  private showPopup(id: string): void {
    const map = this.map;
    const stop = this.store.stopsById().get(id);
    if (!map || !stop) return;
    map.closeTooltip(this.tip);
    this.popupCleanup?.();
    const el = document.createElement('div');
    const ref = createComponent(StopPopup, { environmentInjector: this.injector, hostElement: el });
    ref.setInput('stopId', id);
    this.appRef.attachView(ref.hostView);
    const popup = L.popup({ minWidth: 230, maxWidth: 340, autoPanPadding: [24, 24] })
      .setLatLng([stop.lat, stop.lon])
      .setContent(el);
    const observer = new ResizeObserver(() => popup.update());
    observer.observe(el);
    L.DomEvent.disableClickPropagation(el);
    ref.instance.closed.subscribe(() => map.closePopup(popup));
    let done = false;
    const cleanup = () => {
      if (done) return;
      done = true;
      observer.disconnect();
      this.appRef.detachView(ref.hostView);
      ref.destroy();
      this.popupCleanup = null;
    };
    popup.on('remove', cleanup);
    this.popupCleanup = () => map.closePopup(popup);
    popup.openOn(map);
  }

  private redrawMarks(): void {
    if (!this.map) return;
    this.marks.clearLayers();
    for (const s of this.marked()) this.addState(s, this.marks);
    this.fit();
  }

  private redrawRunning(): void {
    if (!this.map) return;
    this.runningLayer.clearLayers();
    const accent = color('--accent');
    for (const r of this.store.running()) {
      L.circle([r.lat, r.lon], {
        radius: 500,
        color: accent,
        weight: 1.5,
        dashArray: '5 5',
        fillColor: accent,
        fillOpacity: 0.07,
        interactive: false,
        renderer: this.canvas,
      }).addTo(this.runningLayer);
      const stop = this.store.stopsById().get(r.stop_id);
      this.addState(
        stop ?? { id: r.stop_id, name: r.name, lat: r.lat, lon: r.lon, state: 'running' },
        this.runningLayer,
      );
    }
  }

  private addState(s: MapStop, group: L.FeatureGroup): void {
    const size = s.state === 'running' ? 18 : s.state === 'queued' ? 10 : 12;
    const el = document.createElement('span');
    el.className = `stop-dot ${s.state}`;
    const marker = L.marker([s.lat, s.lon], {
      icon: L.divIcon({ html: el, className: '', iconSize: [size, size] }),
      zIndexOffset: s.state === 'running' ? 2000 : 1000,
      alt: `${s.name} ${s.id}`,
    });
    this.bind(marker, s.id, s.name);
    marker.addTo(group);
  }

  private fit(): void {
    const map = this.map;
    if (!map) return;
    const marked = this.marked();
    if (marked.length > 0 && this.fitStage < 2) {
      this.fitStage = 2;
      map.fitBounds(L.latLngBounds(marked.map((s) => [s.lat, s.lon] as L.LatLngTuple)), {
        padding: [24, 24],
        maxZoom: 14,
      });
    } else if (this.fitStage === 0 && this.unexplored().length > 0) {
      this.fitStage = 1;
      map.fitBounds(L.latLngBounds(this.unexplored().map((s) => [s.lat, s.lon] as L.LatLngTuple)), {
        padding: [24, 24],
        maxZoom: 12,
      });
    }
  }
}
