import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  afterNextRender,
  effect,
  inject,
  viewChild,
} from '@angular/core';
import { Router } from '@angular/router';
import * as L from 'leaflet';
import { DashboardStore } from '../../core/dashboard.store';

function color(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888';
}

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
  `,
})
export class StopMap {
  private readonly store = inject(DashboardStore);
  private readonly router = inject(Router);
  private readonly host = viewChild.required<ElementRef<HTMLElement>>('host');
  private map: L.Map | null = null;
  private fitted = false;
  private readonly runningLayer = L.layerGroup();
  private readonly staticLayer = L.layerGroup();

  constructor() {
    afterNextRender(() => {
      this.map = L.map(this.host().nativeElement, { zoomControl: true, attributionControl: true });
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors',
      }).addTo(this.map);
      this.runningLayer.addTo(this.map);
      this.staticLayer.addTo(this.map);
      this.map.setView([41.46, 12.9], 11);
      this.redrawStatic();
      this.redrawRunning();
    });
    effect(() => {
      this.store.queued();
      this.store.explorations();
      this.redrawStatic();
    });
    effect(() => {
      this.store.running();
      this.redrawRunning();
    });
    inject(DestroyRef).onDestroy(() => this.map?.remove());
  }

  private open(id: string): void {
    void this.router.navigate(['/stops', id]);
  }

  private redrawStatic(): void {
    if (!this.map) return;
    this.staticLayer.clearLayers();
    const points: L.LatLngExpression[] = [];
    const add = (
      id: string,
      name: string,
      lat: number,
      lon: number,
      fill: string,
      radius: number,
    ) => {
      const marker = L.circleMarker([lat, lon], {
        radius,
        color: color('--surface'),
        weight: 1.5,
        fillColor: fill,
        fillOpacity: 0.95,
      });
      marker.bindTooltip(`${name} (${id})`);
      marker.on('click', () => this.open(id));
      marker.addTo(this.staticLayer);
      points.push([lat, lon]);
    };
    for (const e of this.store.explorations()) {
      const fill = color(
        `--${e.status === 'not_found' ? 'notfound' : e.status === 'no_imagery' ? 'noimagery' : e.status}`,
      );
      add(e.stop_id, e.name, e.lat ?? e.gtfs_lat, e.lon ?? e.gtfs_lon, fill, 5);
    }
    for (const q of this.store.queued()) add(q.stop_id, q.name, q.lat, q.lon, color('--accent'), 4);
    if (!this.fitted && points.length > 0) {
      this.map.fitBounds(L.latLngBounds(points), { padding: [24, 24], maxZoom: 14 });
      this.fitted = true;
    }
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
      }).addTo(this.runningLayer);
      const marker = L.circleMarker([r.lat, r.lon], {
        radius: 8,
        color: color('--surface'),
        weight: 2,
        fillColor: accent,
        fillOpacity: 1,
      });
      marker.bindTooltip(`${r.name} (${r.stop_id}), running`, { permanent: false });
      marker.on('click', () => this.open(r.stop_id));
      marker.addTo(this.runningLayer);
    }
  }
}
