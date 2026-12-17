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
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { LucideSquareDashedMousePointer } from '@lucide/angular';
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
import { isStateVisible, modeFor, stopsInBounds } from '../../core/selection';
import { SelectionService } from '../../core/selection.service';
import { MapStop, sameMapStops } from '../../core/stop-state';
import { MapLegend } from './map-legend';
import { SelectionPanel } from './selection-panel';
import { StopPopup } from './stop-popup';

function color(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888';
}

type StopOptions = L.CircleMarkerOptions & { stopId?: string };

@Component({
  selector: 'app-stop-map',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideSquareDashedMousePointer, MapLegend, SelectionPanel],
  template: `
    <section aria-label="Map of stops">
      <div #host class="map"></div>
      <button
        type="button"
        class="tool"
        [class.on]="selection.tool()"
        [attr.aria-pressed]="selection.tool()"
        aria-keyshortcuts="s"
        title="Select area (s). Or hold Shift and drag. Shift adds, Alt removes."
        (click)="selection.toggleTool()"
      >
        <svg lucideSquareDashedMousePointer size="16" aria-hidden="true"></svg>
        <span>Select area</span>
      </button>
      @if (selection.tool()) {
        <p class="hint" role="status">Drag a box. Shift adds, Alt removes, Esc clears.</p>
      }
      <app-map-legend [clusters]="clusterCount()" />
      <app-selection-panel />
    </section>
  `,
  styles: `
    section {
      position: relative;
      isolation: isolate;
      border: 1px solid var(--line);
      border-radius: var(--radius-lg);
      overflow: hidden;
      flex: 1 0 460px;
      display: flex;
      flex-direction: column;
      background: var(--surface);
    }
    .map {
      flex: 1;
      min-height: 460px;
    }
    .tool {
      position: absolute;
      z-index: 510;
      top: 84px;
      left: 10px;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      height: 30px;
      padding: 0 9px 0 8px;
      border: 1px solid var(--line-strong);
      border-radius: var(--radius);
      background: var(--surface);
      font-weight: 500;
      cursor: pointer;

      &:hover {
        background: var(--surface-3);
      }

      &.on {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--accent-ink);
      }
    }
    .hint {
      position: absolute;
      z-index: 510;
      top: 120px;
      left: 10px;
      margin: 0;
      padding: 3px 8px;
      border-radius: var(--radius);
      background: var(--surface);
      border: 1px solid var(--line);
      font-size: 12px;
    }
  `,
})
export class StopMap {
  private readonly store = inject(DashboardStore);
  private readonly injector = inject(EnvironmentInjector);
  private readonly appRef = inject(ApplicationRef);
  protected readonly selection = inject(SelectionService);
  protected readonly clusterCount = signal(0);
  private readonly host = viewChild.required<ElementRef<HTMLElement>>('host');
  private map: L.Map | null = null;
  private index: StopIndex | null = null;
  private frame = 0;
  private fitStage = 0;
  private popupCleanup: (() => void) | null = null;
  private readonly canvas = L.canvas({ padding: 0.4, tolerance: 3 });
  private readonly clusterLayer = L.layerGroup();
  private readonly marks = L.featureGroup();
  private readonly selLayer = L.layerGroup();
  private drag: {
    x: number;
    y: number;
    el: HTMLElement;
    frame: number;
    cx: number;
    cy: number;
  } | null = null;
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
      const map = L.map(this.host().nativeElement, {
        zoomControl: true,
        attributionControl: true,
        boxZoom: false,
      });
      this.map = map;
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors',
      }).addTo(map);
      this.clusterLayer.addTo(map);
      this.selLayer.addTo(map);
      this.marks.addTo(map);
      this.runningLayer.addTo(map);
      map.setView([41.46, 12.9], 11);
      map.on('moveend', () => this.schedule());
      map.getContainer().addEventListener('mousedown', this.onDown, true);
      this.rebuildIndex();
      this.redrawMarks();
      this.redrawRunning();
      this.redrawSelection();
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
    effect(() => {
      this.selection.hidden();
      untracked(() => {
        this.schedule();
        this.redrawMarks();
        this.redrawRunning();
      });
    });
    effect(() => {
      this.selection.ids();
      this.store.stopsById();
      untracked(() => this.redrawSelection());
    });
    effect(() => {
      const on = this.selection.tool();
      untracked(() => this.map?.getContainer().classList.toggle('selecting', on));
    });
    inject(DestroyRef).onDestroy(() => {
      this.endDrag();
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
    const hidden = this.selection.hidden();
    if (!index || hidden.has('unexplored')) {
      this.clusterCount.set(0);
      return;
    }
    const b = map.getBounds();
    const grey = color('--ink-2');
    const outline = color('--surface');
    const dot = (lat: number, lon: number, id: string, name: string) => {
      const options: StopOptions = {
        radius: 5,
        weight: 1.5,
        color: outline,
        opacity: 1,
        fillColor: grey,
        fillOpacity: 0.95,
        renderer: this.canvas,
        bubblingMouseEvents: false,
        stopId: id,
      };
      const marker = L.circleMarker([lat, lon], options);
      this.bind(marker, id, name);
      marker.addTo(this.clusterLayer);
    };
    if (hidden.has('cluster')) {
      for (const s of this.unexplored()) {
        if (b.contains([s.lat, s.lon])) dot(s.lat, s.lon, s.id, s.name);
      }
      this.clusterCount.set(0);
      return;
    }
    let clusters = 0;
    const bounds: Bounds = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
    for (const feature of viewportFeatures(index, bounds, map.getZoom())) {
      const [lon, lat] = feature.geometry.coordinates;
      if (isCluster(feature)) {
        clusters += 1;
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
        dot(lat, lon, feature.properties.id, feature.properties.name);
      }
    }
    this.clusterCount.set(clusters);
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
    const hidden = this.selection.hidden();
    for (const s of this.marked())
      if (isStateVisible(s.state, hidden)) this.addState(s, this.marks);
    this.fit();
  }

  private redrawRunning(): void {
    if (!this.map) return;
    this.runningLayer.clearLayers();
    if (this.selection.hidden().has('running')) return;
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

  private redrawSelection(): void {
    if (!this.map) return;
    this.selLayer.clearLayers();
    const byId = this.store.stopsById();
    const ring = color('--select');
    for (const id of this.selection.ids()) {
      const s = byId.get(id);
      if (!s) continue;
      L.circleMarker([s.lat, s.lon], {
        radius: 8,
        color: ring,
        weight: 2.5,
        fill: false,
        renderer: this.canvas,
        interactive: false,
      }).addTo(this.selLayer);
    }
  }

  private readonly onDown = (event: MouseEvent): void => {
    const map = this.map;
    if (!map || event.button !== 0) return;
    if (!(this.selection.tool() || event.shiftKey || event.altKey)) return;
    if ((event.target as HTMLElement).closest('.leaflet-control, .leaflet-popup')) return;
    event.preventDefault();
    event.stopPropagation();
    const container = map.getContainer();
    const point = map.mouseEventToContainerPoint(event);
    const el = document.createElement('div');
    el.className = 'marquee';
    container.appendChild(el);
    this.drag = { x: point.x, y: point.y, el, frame: 0, cx: point.x, cy: point.y };
    document.addEventListener('mousemove', this.onMove);
    document.addEventListener('mouseup', this.onUp);
    document.addEventListener('keydown', this.onDragKey, true);
  };

  private readonly onMove = (event: MouseEvent): void => {
    const drag = this.drag;
    if (!drag || !this.map) return;
    const p = this.map.mouseEventToContainerPoint(event);
    drag.cx = p.x;
    drag.cy = p.y;
    if (drag.frame) return;
    drag.frame = requestAnimationFrame(() => {
      drag.frame = 0;
      const left = Math.min(drag.x, drag.cx);
      const top = Math.min(drag.y, drag.cy);
      drag.el.style.transform = `translate(${left}px, ${top}px)`;
      drag.el.style.width = `${Math.abs(drag.cx - drag.x)}px`;
      drag.el.style.height = `${Math.abs(drag.cy - drag.y)}px`;
    });
  };

  private readonly onUp = (event: MouseEvent): void => {
    const drag = this.drag;
    const map = this.map;
    if (!drag || !map) return;
    const p = map.mouseEventToContainerPoint(event);
    const moved = Math.abs(p.x - drag.x) > 4 || Math.abs(p.y - drag.y) > 4;
    this.endDrag();
    if (!moved) return;
    const sw = map.containerPointToLatLng([Math.min(p.x, drag.x), Math.max(p.y, drag.y)]);
    const ne = map.containerPointToLatLng([Math.max(p.x, drag.x), Math.min(p.y, drag.y)]);
    const hidden = this.selection.hidden();
    const found = stopsInBounds(this.store.mapStops(), [sw.lng, sw.lat, ne.lng, ne.lat], (s) =>
      isStateVisible(s.state, hidden),
    );
    this.selection.select(
      found.map((s) => s.id),
      modeFor(event),
    );
  };

  private readonly onDragKey = (event: KeyboardEvent): void => {
    if (event.key !== 'Escape') return;
    event.stopPropagation();
    this.endDrag();
  };

  private endDrag(): void {
    const drag = this.drag;
    document.removeEventListener('mousemove', this.onMove);
    document.removeEventListener('mouseup', this.onUp);
    document.removeEventListener('keydown', this.onDragKey, true);
    if (!drag) return;
    cancelAnimationFrame(drag.frame);
    drag.el.remove();
    this.drag = null;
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
